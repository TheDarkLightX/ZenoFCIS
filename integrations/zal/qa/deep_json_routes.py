"""Run the registered ZAL file-route refusal matrix on an offline checkout.

Run with TMPDIR on the build drive. A full run fails if any route violates the
refusal contract, including routes awaiting a checker version change.
"""

import argparse
import hashlib
import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import sys
import tempfile
from unittest.mock import patch


ZAL = Path(__file__).resolve().parents[1]
ROOT = ZAL.parents[1]
ROUTES = Path(__file__).with_suffix('.txt')
# Round-12 review reproduction. A compact array at this depth is 60 KB.
DEPTH = 30_000
NESTED = b'[' * DEPTH + b']' * DEPTH
# One minute is a harness watchdog for a refusal that precedes model checking.
WATCHDOG_SECONDS = 60


class Inputs(dict):
    def __init__(self, scratch, native):
        self.scratch = scratch
        self.update(python=sys.executable, native=native, out=scratch / 'out',
                    session_out=scratch / 'session-out', revision='0' * 64, repo=ROOT,
                    deep_sha=hashlib.sha256(NESTED).hexdigest(),
                    deep=self.file('deep.json', NESTED), object=self.file('object.json', b'{"value":' + NESTED + b'}'),
                    deep_jsonl=self.file('deep.jsonl', NESTED + b'\n'),
                    empty=self.file('empty.json', b'{}'), refund=ROOT / 'examples/zal-apps/refund/model.zal',
                    ladder=ZAL / 'examples/ladders/dex_k.json', family='examples/shift-families/identity.json',
                    dev='examples/shift-families/development.json', held='examples/shift-families/held-out.json',
                    corpus=ZAL / 'examples/ladders')
        # Stateful tools take a lock beside an existing workspace. Keep the
        # lock in the fixture so the snapshot checks publication and mutations.
        self.file('deep.json.lock', b'')
        self.file('out.lock', b'')

    def file(self, name, data):
        file = self.scratch / name
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(data)
        return file

    def lower_contract(self, name):
        import behavior2
        import factory

        source = (ZAL / 'examples/order2.zal').read_text(encoding='ascii')
        factory.write_new(factory.lower(behavior2.parse(source)), self.scratch / name)
        return self.scratch / name

    def word_session(self):
        import word_kernel as w

        source = (ROOT / 'test-data/zal-word-kernel/add64-x86.zal').read_text(encoding='ascii')
        revision = w.lower(w.parse(source, 'symbolic'))['binding']['revision']
        self.update(word_session=self.scratch / 'word-session', word_revision=revision)
        w.open_session(source, 'symbolic', self['word_session'], revision)

    def __missing__(self, key):
        match key:
            case 'contract' | 'policy_contract' | 'map_contract' | 'instance_contract':
                self[key] = self.lower_contract(key)
                if key != 'contract':
                    file = {'policy_contract': 'v2/policy.json', 'map_contract': 'zal-source-map.json',
                            'instance_contract': 'core-instance.json'}[key]
                    self.file(f'{key}/{file}', NESTED)
            case 'source_sidecar':
                self[key] = self.file('sidecar.zal', (ZAL / 'examples/order2.zal').read_bytes())
                self.file('sidecar.zal.source-map.json', NESTED)
            case 'deep_corpus' | 'setup_settings' | 'setup_workspace' | 'observation_bundle' | 'lens_packet' | 'ontology_packet':
                filename = {'deep_corpus': 'deep.json', 'setup_settings': '.mcp.json',
                            'setup_workspace': '.zeno-fcis/zal/workspace.json', 'observation_bundle': 'binding.json',
                            'lens_packet': 'request.json', 'ontology_packet': 'ontology.json'}[key]
                self.file(f'{key}/{filename}', NESTED)
                self[key] = self.scratch / key
            case 'program_source':
                from test_program_synthesis import SOURCE

                self[key] = self.file('program.zal', SOURCE)
            case 'category_call':
                self[key] = self.file('category-call.json', b'{"tool":"toolkit","arguments":{}}')
            case 'word_bad_binding':
                self[key] = self.scratch / key
                self.file(f'{key}/binding.json', NESTED)
                self.file(f'{key}/source.zal', b'')
                (self[key] / 'machine').mkdir()
            case 'word_session' | 'word_revision' | 'word_bad_problem' | 'word_bad_manifest':
                if 'word_session' not in self:
                    self.word_session()
                if key.startswith('word_bad_'):
                    self[key] = self.scratch / key
                    shutil.copytree(self['word_session'], self[key])
                    filename = 'machine/problem.json' if key == 'word_bad_problem' else 'manifest.json'
                    (self[key] / filename).write_bytes(NESTED)
            case 'issue' | 'language':
                from test_language_verdict import Gate, language

                fixture = Gate()
                fixture.root = self.scratch
                self.update(issue=fixture.issue(), language=fixture.write('language.json', language()))
            case 'measure_issue':
                import test_language_verdict as fixtures

                fixture = fixtures.Gate()
                fixture.root = self.scratch
                with patch.object(fixtures, 'NATIVE', self['native']):
                    self[key], _ = fixture.triple_issue()
            case 'language_session':
                from language_revise import issue_context, open_session

                context = issue_context(self['issue'])
                self[key] = self.scratch / key
                open_session(context, self[key], context['plan']['plan_sha256'])
            case 'deep_state_session':
                self[key] = self.scratch / key
                self.file(f'{key}/lock', b'')
                self.file(f'{key}/state.json', NESTED)
            case 'review_workspace':
                from shared import SharedWorkspace

                self[key] = self.scratch / 'review.json'
                source = (ZAL / 'examples/order2.zal').read_text(encoding='ascii')
                SharedWorkspace(self[key]).initialize(source, base=ZAL / 'examples')
            case 'category_runtime':
                from category_profile.host import prepare_runtime

                self[key] = self.scratch / key
                prepare_runtime(self[key])
            case 'relational_runtime':
                from relational_profile.profile import prepare_runtime

                self[key] = self.scratch / key
                prepare_runtime(self[key])
            case _:
                raise KeyError(key)
        return self[key]


def snapshot(directory):
    return {str(path.relative_to(directory)): hashlib.sha256(path.read_bytes()).hexdigest()
            if path.is_file() else None for path in directory.rglob('*')}


def refusal_output(name, stdout, stderr):
    import json_numbers

    output = (stderr or stdout).strip()
    if output.lower().startswith(('refused:', 'refusal:')):
        return True
    try:
        packet = json.loads(output, **json_numbers.hooks(json_numbers.raising(ValueError)))
    except ValueError:
        return False
    if not isinstance(packet, dict):
        return False
    if name == 'mcp-workspace':
        error = packet.get('result', {})
        return (packet.get('id') == 1 and error.get('isError') is True
                and any('nested too deeply' in item.get('text', '') for item in error.get('content', [])))
    if name == 'refine-policy' and isinstance(packet.get('contract_check'), dict):
        return True  # The pinned native refusal is nested in the refinement envelope.
    return str(packet.get('status', '')).lower() in {
        'refused', 'unknown', 'invalid', 'malformed', 'no-verdict', 'error', 'incomplete', 'unsupported',
    }


def check_route(name, expected, arguments, native):
    with tempfile.TemporaryDirectory(prefix=f'zal-json-{name}-') as scratch:
        directory = Path(scratch)
        inputs = Inputs(directory, native)
        # Complete format-independent preparation before observing filesystem changes.
        command = [sys.executable, '-B', *(arg.format_map(inputs) for arg in arguments)]
        before = snapshot(directory)
        request = ''
        if name == 'mcp-workspace':
            request = ('{"jsonrpc":"2.0","id":1,"method":"tools/call",'
                       '"params":{"name":"zal_read","arguments":{}}}\n')
        elif name == 'terminal-review-propose':
            request = f'propose {shlex.quote(str(inputs["object"]))}\nquit\n'
        process = subprocess.run(command, cwd=ZAL, input=request, capture_output=True, text=True,
                                 env={**os.environ, 'ZENO_FCIS_BIN': str(native)}, timeout=WATCHDOG_SECONDS)
        after = snapshot(directory)
        changes = sorted(path for path in before.keys() | after.keys()
                         if path not in before or path not in after or before[path] != after[path])
        diagnostics = process.stdout + process.stderr
        failures = []
        if process.returncode != expected:
            failures.append(f'expected exit {expected}, got {process.returncode}')
        if 'Traceback (most recent call last)' in diagnostics:
            failures.append('traceback')
        if changes:
            failures.append('changed paths: ' + ', '.join(changes))
        if not refusal_output(name, process.stdout, process.stderr):
            failures.append('missing refusal output')
        return {'route': name, 'argv': arguments, 'actual_exit': process.returncode, 'failures': failures,
                'stdout': process.stdout, 'stderr': process.stderr}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--native', type=Path, required=True, help='pinned CLI for native policy/capture routes')
    parser.add_argument('--output', type=Path, required=True, help='new JSONL log on the build drive')
    parser.add_argument('--route', action='append', help='named route to replay, repeatable')
    options = parser.parse_args()
    routes = [shlex.split(line) for line in ROUTES.read_text().splitlines() if line and not line.startswith('#')]
    names = {row[0] for row in routes}
    if len(names) != len(routes) or (options.route and not set(options.route) <= names):
        parser.error('route names must be unique and selected names must exist')
    sys.path.insert(0, str(ZAL))
    sys.path.insert(1, str(ROOT))
    failed = []
    count = 0
    with options.output.open('x', encoding='utf-8') as log:
        for name, code, *arguments in routes:
            if options.route and name not in options.route:
                continue
            count += 1
            try:
                row = check_route(name, int(code), arguments, options.native.resolve(strict=True))
            except (ValueError, OSError, subprocess.TimeoutExpired) as error:
                row = {'route': name, 'argv': arguments, 'failures': [f'driver: {type(error).__name__}: {error}']}
            log.write(json.dumps(row) + '\n')
            log.flush()
            if row['failures']:
                failed.append(name)
                print(f"{name}: {', '.join(row['failures'])}", flush=True)
    assert not failed, f'{len(failed)}/{count} routes failed; see {options.output}'
    print(f'{count} routes refused without writes or tracebacks')


if __name__ == '__main__':
    main()
