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
# Below the C decoder's limit (9,997 levels on CPython 3.12.3, review F1) and above every measured walker limit
# (shared.WALKER_DEPTH, ladder.WALKER_DEPTH), so only a schema depth bound refuses it before a walker runs.
RIGHT_SHAPE_DEPTH = 2_000
# One minute is a harness watchdog for a refusal that precedes model checking.
WATCHDOG_SECONDS = 60


def nested_value(depth):
    value = []
    for _ in range(depth - 1):
        value = [value]
    return value


def deep_evidence_workspace():
    """A valid shared workspace (examples/order2.zal) whose checker evidence nests to RIGHT_SHAPE_DEPTH."""
    from shared import SharedWorkspace

    with tempfile.TemporaryDirectory(prefix='zal-json-workspace-') as scratch:
        path = Path(scratch) / 'workspace.json'
        SharedWorkspace(path).initialize((ZAL / 'examples/order2.zal').read_text(encoding='ascii'),
                                         base=ZAL / 'examples')
        saved = json.loads(path.read_text(encoding='ascii'))
    # $ > session > evidence > detail: the detail value starts at level 4.
    saved['session']['evidence']['detail'] = nested_value(RIGHT_SHAPE_DEPTH - 3)
    return json.dumps(saved).encode('ascii')


# Each fixture replaces the nested bytes in every registered input: deep, object, deep_jsonl and the sidecar files.
FIXTURES = {
    'deep-30000': lambda: (NESTED, b'{"value":' + NESTED + b'}'),
    'right-shape-2000': lambda: (b'{"value":' + b'[' * (RIGHT_SHAPE_DEPTH - 1) + b']' * (RIGHT_SHAPE_DEPTH - 1) + b'}',) * 2,
    'deep-evidence-workspace': lambda: (deep_evidence_workspace(),) * 2,
    'wrong-top-level': lambda: (b'[]',) * 2,
}
# Rows whose reader checks an allowlist schema and prints the refusal's text: on the wrong top-level type the
# schema itself must refuse, so the refusal names it, before any later check or native call could. (Capture prints
# reason codes only; its row is checked by exit, output and the absence of a traceback.)
SCHEMA_REFUSAL = 'expected object, got array'
SCHEMA_ROWS = frozenset({
    'effect-app-plan', 'effect-app-export', 'app-effects-plan', 'app-effects-export', 'app-profile', 'coverage-policy',
    'lift-policy', 'lift-reading-policy', 'ui-workspace', 'ladder-render', 'ladder-lower', 'ladder-parse-context',
    'ladder-same-left', 'ladder-same-right', 'ladder-find-subject', 'ladder-find-corpus', 'terminal-review-workspace', 'workspace-export', 'workspace-verify', 'mcp-workspace', 'server-workspace',
    'terminal-loop-policy', 'observations-game', 'observations-relational',
    'relational-observation', 'observation-diagrams-game', 'observation-diagrams-relational'})
# Fixtures whose workspace rows are refused for depth; the right-shape value is first refused for its unknown key.
DEPTH_FIXTURES = {'deep-30000', 'deep-evidence-workspace'}
NON_DEPTH = ('right-shape-2000', 'deep-evidence-workspace', 'wrong-top-level')
# Rows whose fixture is a legitimate or a recorded input for that route, with the outcome its documentation names.
# accepted: exit 0, no refusal; recorded: the route's refusal exit, and its own attempt record is written;
# verdict: exit 0 with a negative verification verdict and no writes.
OUTCOMES = {
    ('wrong-top-level', 'story-trace'): (0, 'accepted', 'an empty trace is narrated from the initial state'),
    ('wrong-top-level', 'coverage-idioms'): (0, 'accepted', 'an empty idiom list adds no candidate'),
    ('wrong-top-level', 'language-revise-candidate-file'): (
        2, 'recorded', 'a malformed fresh candidate spends its recorded attempt; depth refusals spend none'),
    **{(fixture, 'category-provider-verify'): (
        0, 'verdict', 'a decodable packet that does not match recomputation is a negative verdict')
       for fixture in NON_DEPTH},
}


class Inputs(dict):
    def __init__(self, scratch, native, fixture='deep-30000', payload=None):
        self.scratch = scratch
        self.fixture = fixture
        nested, wrapped = payload or FIXTURES[fixture]()
        self.nested = nested
        self.update(python=sys.executable, native=native, out=scratch / 'out',
                    session_out=scratch / 'session-out', revision='0' * 64, repo=ROOT,
                    deep_sha=hashlib.sha256(nested).hexdigest(),
                    deep=self.file('deep.json', nested), object=self.file('object.json', wrapped),
                    deep_jsonl=self.file('deep.jsonl', nested + b'\n'),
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
                    self.file(f'{key}/{file}', self.nested)
            case 'source_sidecar':
                self[key] = self.file('sidecar.zal', (ZAL / 'examples/order2.zal').read_bytes())
                self.file('sidecar.zal.source-map.json', self.nested)
            case 'deep_corpus' | 'setup_settings' | 'setup_workspace' | 'observation_bundle' | 'lens_packet' | 'ontology_packet':
                filename = {'deep_corpus': 'deep.json', 'setup_settings': '.mcp.json',
                            'setup_workspace': '.zeno-fcis/zal/workspace.json', 'observation_bundle': 'binding.json',
                            'lens_packet': 'request.json', 'ontology_packet': 'ontology.json'}[key]
                self.file(f'{key}/{filename}', self.nested)
                self[key] = self.scratch / key
            case 'program_source':
                from test_program_synthesis import SOURCE

                self[key] = self.file('program.zal', SOURCE)
            case 'category_call':
                self[key] = self.file('category-call.json', b'{"tool":"toolkit","arguments":{}}')
            case 'word_bad_binding':
                self[key] = self.scratch / key
                self.file(f'{key}/binding.json', self.nested)
                self.file(f'{key}/source.zal', b'')
                (self[key] / 'machine').mkdir()
            case 'word_session' | 'word_revision' | 'word_bad_problem' | 'word_bad_manifest':
                if 'word_session' not in self:
                    self.word_session()
                if key.startswith('word_bad_'):
                    self[key] = self.scratch / key
                    shutil.copytree(self['word_session'], self[key])
                    filename = 'machine/problem.json' if key == 'word_bad_problem' else 'manifest.json'
                    (self[key] / filename).write_bytes(self.nested)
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
                self.file(f'{key}/state.json', self.nested)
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


def refusal_output(name, stdout, stderr, fixture='deep-30000'):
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
        # A depth fixture keeps the MCP wording clients read; any other refused workspace is still a tool error.
        wording = 'nested too deeply' if fixture in DEPTH_FIXTURES else ''
        return (packet.get('id') == 1 and error.get('isError') is True
                and any(wording in item.get('text', '') for item in error.get('content', [])))
    if name == 'refine-policy' and isinstance(packet.get('contract_check'), dict):
        return True  # The pinned native refusal is nested in the refinement envelope.
    from language_revise import REFUSALS as LANGUAGE_REFUSALS  # language_revise's documented refusal statuses.

    return str(packet.get('status', '')).lower() in {
        'refused', 'unknown', 'invalid', 'malformed', 'no-verdict', 'error', 'incomplete', 'unsupported',
        *LANGUAGE_REFUSALS,
    }


def check_route(name, expected, arguments, native, fixture='deep-30000', payload=None):
    with tempfile.TemporaryDirectory(prefix=f'zal-json-{name}-') as scratch:
        directory = Path(scratch)
        inputs = Inputs(directory, native, fixture, payload)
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
        expected, outcome, _ = OUTCOMES.get((fixture, name), (expected, 'refused', None))
        if process.returncode != expected:
            failures.append(f'expected exit {expected}, got {process.returncode}')
        if 'Traceback (most recent call last)' in diagnostics:
            failures.append('traceback')
        if changes and outcome not in {'accepted', 'recorded'}:
            failures.append('changed paths: ' + ', '.join(changes))
        if outcome == 'verdict':
            try:
                verdict = json.loads(process.stdout).get('matches_recomputation')
            except (ValueError, AttributeError):
                verdict = None
            if verdict is not False:
                failures.append('missing negative verdict')
        elif outcome != 'accepted' and not refusal_output(name, process.stdout, process.stderr, fixture):
            failures.append('missing refusal output')
        if fixture == 'wrong-top-level' and name in SCHEMA_ROWS and SCHEMA_REFUSAL not in diagnostics:
            failures.append('refusal does not come from the schema')
        return {'route': name, 'fixture': fixture, 'outcome': outcome, 'argv': arguments,
                'actual_exit': process.returncode, 'failures': failures, 'stdout': process.stdout,
                'stderr': process.stderr}


def registered_routes():
    routes = [shlex.split(line) for line in ROUTES.read_text().splitlines() if line and not line.startswith('#')]
    if len({row[0] for row in routes}) != len(routes):
        raise ValueError('route names must be unique')
    return routes


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--native', type=Path, required=True, help='pinned CLI for native policy/capture routes')
    parser.add_argument('--output', type=Path, required=True, help='new JSONL log on the build drive')
    parser.add_argument('--route', action='append', help='named route to replay, repeatable')
    parser.add_argument('--fixture', action='append', choices=sorted(FIXTURES),
                        help='fixture to feed every route, repeatable (default: deep-30000)')
    options = parser.parse_args()
    try:
        routes = registered_routes()
    except ValueError as error:
        parser.error(str(error))
    names = {row[0] for row in routes}
    if options.route and not set(options.route) <= names:
        parser.error('selected route names must exist')
    sys.path.insert(0, str(ZAL))
    sys.path.insert(1, str(ROOT))
    failed = []
    count = 0
    with options.output.open('x', encoding='utf-8') as log:
        for fixture in options.fixture or ['deep-30000']:
            payload = FIXTURES[fixture]()  # One payload per fixture; every route reads the same bytes.
            for name, code, *arguments in routes:
                if options.route and name not in options.route:
                    continue
                count += 1
                try:
                    row = check_route(name, int(code), arguments, options.native.resolve(strict=True), fixture, payload)
                except (ValueError, OSError, subprocess.TimeoutExpired) as error:
                    row = {'route': name, 'fixture': fixture, 'argv': arguments,
                           'failures': [f'driver: {type(error).__name__}: {error}']}
                log.write(json.dumps(row) + '\n')
                log.flush()
                if row['failures']:
                    failed.append(f'{fixture}/{name}')
                    print(f"{fixture}/{name}: {', '.join(row['failures'])}", flush=True)
    assert not failed, f'{len(failed)}/{count} route rows failed; see {options.output}'
    print(f'{count} route rows refused without writes or tracebacks')


if __name__ == '__main__':
    main()
