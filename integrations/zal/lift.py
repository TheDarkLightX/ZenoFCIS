"""Finite scalar contract readings with source-layout native refinement.

Preparation reads bounded snapshots. The immutable ZAL machine decides its own
steps; the native Authority compares a regenerated policy with the original.
Neither a source map nor Python's comparison supplies a native verdict.
"""
import json
import json_numbers
import hashlib
import math
from pathlib import Path
import re
import subprocess
import tempfile

import behavior2 as B
import input_schema as S
import model_work
from behavior import Refusal
from finite_evidence import card, read_bytes, read_json, sha, write_json
from workflow import checker_identity
from zal_notation.core import digest, need
from shared import WALKER_DEPTH as SNAPSHOT_DEPTH

SCHEMA = 'zal/contract-reading/1'
# Native contract/refinement.rs MAX_SOURCE_BYTES; source format admission limit.
NATIVE_SOURCE_BYTES = 1 << 20
_SOURCES = ('lift.py', 'loop_workspace.py', 'input_schema.py', 'json_numbers.py', 'finite_evidence.py', 'zal_notation/core.py')
_LOADED = {name: sha(read_bytes(Path(__file__).parent / name)) for name in _SOURCES}

# The optional source-map sidecar is a closed envelope. The retained result's checker records
# are bounded display data. Replay only uses the mapping after comparing it with fresh interpretation.
_TEXTS = S.array(S.STRING)
_RETAINED = S.mapping({"type": "json", "max_depth": SNAPSHOT_DEPTH})
SOURCE_MAP_SCHEMA = S.check_schema(S.obj({
    'mapping': S.obj({
        'schema': S.enum(SCHEMA), 'checker': S.SHA256, 'model_revision': S.SHA256,
        'source_sha256': S.obj({'project.zeno': S.SHA256, 'v2/policy.json': S.SHA256}),
        'fields': S.mapping(S.obj({'source': S.STRING, 'kind': S.enum('Bool', 'Int'), 'path': S.STRING,
                                  'range': {'type': 'tuple', 'items': [S.INTEGER, S.INTEGER]}})),
        'paths': S.mapping(S.STRING), 'state_fields': S.mapping(S.STRING), 'reason_ids': S.mapping(S.INTEGER),
        'laws': S.array(S.obj({'id': S.INTEGER, 'scope': _TEXTS, 'zal': S.STRING})),
        'not_lifted': _TEXTS, 'retained_native': _TEXTS,
    }),
    'source_sha256': S.SHA256,
    'native_seconds': {'type': 'number'},
    'result': S.obj({'schema': S.enum(SCHEMA), 'status': S.enum('refines'), 'revision': S.SHA256,
                     'authority': S.enum('none'), 'scope': S.STRING, 'contract_check': _RETAINED, 'card': _RETAINED}),
}))


def identity():
    need({name: sha(read_bytes(Path(__file__).parent / name)) for name in _SOURCES} == _LOADED,
         'lift: checker source changed; restart')
    return digest({'sources': _LOADED, 'interpreter': checker_identity()})


def binary_digest(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def snapshot(contract):
    contract = Path(contract)
    raw = {name: read_bytes(contract / name, NATIVE_SOURCE_BYTES) for name in ('project.zeno', 'v2/policy.json')}
    return raw


def interpret(raw):
    """Return an owned immutable model and an owned JSON source-layout map."""
    from loop_workspace import fields_of
    from factory import write_new
    project = raw['project.zeno'].decode('ascii')
    need(not re.search(r'\bchannel\b', project), 'lift: delivery channels are unsupported')
    with tempfile.TemporaryDirectory(prefix='zal-lift-parse-') as tmp:
        write_new({name: value.decode('ascii') for name, value in raw.items()}, Path(tmp))
        info = fields_of(Path(tmp))
    need(len(re.findall(r'^law\s', project, re.M)) == len(info['laws']), 'lift: law declarations must each occupy one complete line')
    policy = info['policy']
    need(policy.get('schema') == 'zeno-fcis/template-declarative-policy/2', 'lift: declarative policy/2 required')
    need(set(policy) <= {'schema', 'template', 'roots', 'leaf_bindings', 'variables', 'cases', 'genesis', 'law_kinds'}, 'lift: unsupported policy fields')
    bool_types = set(re.findall(r'^type ([0-9]+) bool \S+;', project, re.M))
    need(all(tid in bool_types and binding == ['Bool'] for tid, binding in policy.get('leaf_bindings', {}).items()),
         'lift: only declared Boolean leaf bindings supported')
    need(all(line.split('//')[0].strip().endswith(' none;') for line in project.splitlines() if line.lstrip().startswith('variant ')),
         'lift: variant payloads require a typed reading')
    need(len(set(info['names'])) == len(info['names']), 'lift: duplicate field names')
    need(info['state'] and info['reasons'], 'lift: state record and declared reject reason required')
    need(all(case.get('outbox') == [] for case in info['cases']), 'lift: delivery effects are unsupported')
    for name, variants in info['variants'].items():
        values = sorted(variants.values())
        need(values == list(range(values[0], values[-1] + 1)), 'lift: noncontiguous variants: ' + name)
    # Only record roots with scalar leaves: no invented input discriminator.
    paths = {path: name for path, name in info['paths'].items() if not path.startswith('post.')}
    need(all(path.count('.') == 2 for path in paths), 'lift: scalar record roots required')
    fields, translate, reverse, state_fields = {}, {}, {}, {}
    lines = ['zal 2;', 'machine contract_reading;', 'states ready;', 'events tick;']
    facts = []
    for name, kind, span in zip(info['names'], info['kinds'], info['ranges'], strict=True):
        path = next(p for p, n in paths.items() if n == name)
        is_state = name in info['state']
        zal = ('s_' if is_state else 'c_' if kind == 'Bool' else 'i_') + name
        translate[path] = zal; reverse[zal] = path
        if is_state:
            need(kind != 'Bool', 'lift: Boolean state fields require a typed reading')
            fid = path.rsplit('.', 1)[1]; state_fields[zal] = fid
            initial = policy['genesis'].get(fid)
            need(type(initial) is int, 'lift: integer scalar genesis required for ' + name)
            lines.append(f'var {zal} in {span[0]}..={span[1]} initially {initial};')
            translate[path.replace('pre.', 'post.', 1)] = zal + "'"
        elif kind == 'Bool': facts.append(zal)
        else: lines.append(f'input {zal} in {span[0]}..={span[1]};')
        fields[zal] = {'source': name, 'path': path, 'kind': kind, 'range': span}
    lines += ['context ' + (', '.join(facts) or 'none') + ';', 'initial ready;',
              'step atomic; frame control_and_variables;', f'default reject {info["reasons"][0]} unchanged;']
    need(set(policy['genesis']) == set(state_fields.values()), 'lift: genesis fields differ from scalar state')
    aliases = policy.get('variables', {})
    need(all(type(value) is str and value in translate for value in aliases.values()), 'lift: aliases must name scalar paths')

    def expression(value, invariant=False):
        if type(value) is int: return str(value)
        need(type(value) is str, 'lift: scalar expression required')
        value = re.sub(r'\b[A-Za-z_][A-Za-z_0-9]*\b', lambda m: aliases.get(m[0], m[0]), value)
        for path, zal in sorted(translate.items(), key=lambda pair: -len(pair[0])):
            value = re.sub(r'(?<![A-Za-z_0-9.])' + re.escape(path) + r'(?![A-Za-z_0-9.])', zal, value)
        for fact in facts:
            value = re.sub(r'\b' + fact + r'\s*(==|!=)\s*([01])\b',
                           lambda m: fact if (m[1] == '==') == (m[2] == '1') else '!' + fact, value)
        value = value.replace('&&', '&').replace('||', '|').replace('->', '=>')
        if invariant:
            need(not re.search(r'\bpre\.', str(value)), 'lift: state law with pre-state is unsupported')
            value = value.replace("'", '')
        return value

    previous = []
    cases = info['cases']
    need(cases and cases[-1].get('when') == 'true', 'lift: final total true case required')
    for index, case in enumerate(cases):
        need(set(case) <= {'rule', 'when', 'class', 'reason', 'post', 'outbox'}, 'lift: unsupported case fields')
        guard = expression(case['when'])
        effective = guard if not previous else f'({guard}) & !(' + ' | '.join(f'({g})' for g in previous) + ')'
        previous.append(guard)
        if case['class'] == 'Accept':
            need(case['reason'] is None and set(case['post']) <= set(state_fields.values()), 'lift: unsupported accept effect')
            updates = []
            for name, fid in state_fields.items():
                value = expression(case['post'].get(fid, reverse[name]))
                relative = re.fullmatch(re.escape(name) + r'\s*([+-])\s*(-?[0-9]+|[A-Za-z_][A-Za-z_0-9]*)', value)
                updates.append(name + (' ' + relative[1] + '= ' + relative[2] if relative else ' = ' + value))
            outcome = 'accept ready' + (', ' + ', '.join(updates) if updates else '')
        else:
            need(case['class'] == 'Reject' and not case['post'], 'lift: only unchanged rejection supported')
            reason = next((n for n, rid in info['reason_ids'].items() if rid == case['reason']), None)
            need(reason is not None, 'lift: undeclared rejection reason')
            outcome = f'reject {reason} unchanged'
        lines.append(f'rule case_{index}: ready + tick [{effective}] -> {outcome};')
    laws = []
    for law in info['laws']:
        scopes = {s.strip() for s in law['scopes'].split(',')}
        name = 'law_' + str(law['id'])
        if scopes == {'commit', 'genesis'}:
            need('pre.' not in law['text'] and 'command.' not in law['text'] and 'context.' not in law['text'],
                 'lift: state invariant must depend only on post-state: ' + name)
            lines.append(f'invariant {name}: {expression(law["text"], True)};')
        elif scopes == {'accept'}:
            lines.append(f'require {name}: accepted => ({expression(law["text"])});')
        elif scopes == {'reject'}:
            lines.append(f'require {name}: !accepted => ({expression(law["text"])});')
        else: raise Refusal('lift: unsupported law scope for ' + name + ': ' + law['scopes'])
        laws.append({'id': law['id'], 'zal': name, 'scope': sorted(scopes)})
    model = B.parse('\n'.join(lines) + '\n')
    mapping = {'schema': SCHEMA, 'source_sha256': {name: sha(data) for name, data in raw.items()},
               'fields': fields, 'state_fields': state_fields, 'paths': reverse,
               'reason_ids': info['reason_ids'], 'laws': laws, 'not_lifted': [line.strip() for line in project.splitlines() if line.lstrip().startswith('claim ')],
               'retained_native': ['declarations', 'component budgets', 'merge', 'claims', 'law definitions'],
               'model_revision': model.revision, 'checker': identity()}
    return model, mapping


def regenerate(model, raw, mapping):
    """Compile the generated ZAL policy using the source contract's layout."""
    need(model.states == ('ready',) and model.events == ('tick',), 'lift: source-layout adapter requires one control state and one event')
    paths, state_fields = mapping['paths'], mapping['state_fields']
    def term(node):
        if node.op == 'int': return str(node.args[0])
        if node.op in {'var', 'input'}: return paths[node.args[0]]
        if node.op == 'var_next': return paths[node.args[0]].replace('pre.', 'post.', 1)
        need(node.op in {'add', 'sub'}, 'lift: unsupported term ' + node.op)
        return '(' + term(node.args[0]) + (' + ' if node.op == 'add' else ' - ') + term(node.args[1]) + ')'
    def formula(node):
        if node.op in {'true', 'false'}: return node.op
        if node.op == 'fact': return paths[node.args[0]]
        if node.op == 'cmp': return '(' + term(node.args[1]) + ' ' + node.args[0] + ' ' + term(node.args[2]) + ')'
        if node.op == 'not': return '!(' + formula(node.args[0]) + ')'
        need(node.op in {'and', 'or', 'implies'}, 'lift: unsupported formula ' + node.op)
        return '(' + {'and': ' && ', 'or': ' || ', 'implies': ' -> '}[node.op].join(formula(a) for a in node.args) + ')'
    cases = []
    for rule in model.rules:
        post = {}
        if rule.target:
            post = {fid: paths[name] for name, fid in state_fields.items()}
            for update in rule.updates:
                value = term(update.term)
                if update.op != '=': value = paths[update.variable] + (' + ' if update.op == '+=' else ' - ') + value
                post[state_fields[update.variable]] = value
        cases.append({'rule': rule.id, 'when': formula(rule.guard), 'class': 'Accept' if rule.target else 'Reject',
                      'reason': None if rule.target else mapping['reason_ids'][rule.reason], 'post': post, 'outbox': []})
    cases.append({'when': 'true', 'class': 'Reject', 'reason': mapping['reason_ids'][model.default], 'post': {}, 'outbox': []})
    from loop_workspace import contract_policy
    policy = contract_policy(raw['v2/policy.json'], Refusal, 'lift policy: ')
    policy['cases'] = cases
    policy['variables'] = {}
    policy['genesis'] = {state_fields[v.name]: v.initial for v in model.variables}
    return {'project.zeno': raw['project.zeno'], 'v2/policy.json': (json.dumps(policy, indent=2) + '\n').encode('ascii')}


def law_correspondence(model):
    """Every declared step must have the lifted law observations it claims."""
    result = B.check(model, no_symmetry=True)
    need(result['status'] == 'pass-with-scope', 'lift: generated reading fails its ZAL obligations')
    count = 0
    for state, values, event, context in model.inputs_domain():
        outcome = model.outcome(state, values, event, context)
        need(outcome[0] == 'step', 'lift: overlap or range trap in generated reading')
        step = outcome[1]
        # This supported profile deliberately refuses state-law-invalid tuples;
        # it does not silently omit them from a declared-domain reading.
        probe = B._Step(state, values, event, context)
        need(all(B.holds(f, probe) for _, f in model.invariants), 'lift: law-invalid declared pre-state requires a richer reading')
        post = B._Step(step.post_state, step.post_values, event, context)
        need(all(B.holds(f, post) for _, f in model.invariants) and
             all(B.holds(f, step) for _, f in model.requirements), 'lift: a declared step fails a lifted law')
        count += 1
    return count


def check_contract(model, raw, mapping, cli, max_checks, seconds):
    need(type(max_checks) is int and max_checks > 0, 'lift: positive native max-checks required')
    need(type(seconds) in {int, float} and 0 < seconds < float('inf'), 'lift: positive finite native timeout required')
    cli = Path(cli)
    need(cli.is_file(), 'lift: native zeno-fcis runtime required: ' + str(cli))
    identity()
    before_binary = binary_digest(cli)
    abstract = regenerate(model, raw, mapping)
    states = math.prod(v.high - v.low + 1 for v in model.variables)
    pins = {'schema': 'zeno-fcis/contract-refinement/1', 'abstraction': list(range(states)), 'invalid_state_law': 0}
    for side, files in [('abstract', abstract), ('concrete', raw)]:
        pins.update({side + '_' + ('project' if name == 'project.zeno' else 'policy') + '_sha256': sha(data) for name, data in files.items()})
    with tempfile.TemporaryDirectory(prefix='zal-lift-check-') as tmp:
        root = Path(tmp)
        for side, files in [('abstract', abstract), ('concrete', raw)]:
            for name, data in files.items():
                target = root/side/name; target.parent.mkdir(parents=True, exist_ok=True); target.write_bytes(data)
        write_json(root/'abstraction.json', pins)
        command = [str(cli.resolve()), 'contract', 'refine-check', str(root/'abstract'), str(root/'concrete'),
                   '--abstraction', str(root/'abstraction.json'), '--max-checks', str(max_checks), '--format', 'json']
        try: checked = subprocess.run(command, capture_output=True, text=True, timeout=seconds)
        except subprocess.TimeoutExpired: return {'status': 'unknown', 'reason': 'native-timeout', 'authority': 'none'}, 2
    try: native = json.loads(checked.stdout, **json_numbers.hooks(json_numbers.raising(Refusal, 'native refinement: ')))
    except ValueError: raise Refusal('lift: native runtime did not return JSON: ' + checked.stderr)
    need(binary_digest(cli) == before_binary, 'lift: native binary changed during check')
    identity()
    status = native.get('verdict', native.get('status'))
    answer = 'Found' if checked.returncode == 0 and status == 'refines' else 'Refuted' if status == 'counterexample' else 'Unknown'
    # Native comparison runs first so a bad proposed guard reaches that judge.
    count = law_correspondence(model) if answer == 'Found' else None
    if answer == 'Found':
        need(native.get('raw_states') == states and native.get('checked_rows') == count,
             'lift: native and ZAL declared domains have different cardinalities')
    result = {'schema': SCHEMA, 'status': status, 'revision': model.revision, 'contract_check': native,
              'scope': 'finite checked on the declared scalar domain; class, reason, successor and empty deliveries; not Step, publication identity or execution permission',
              'card': card(problem={'source_sha256': mapping['source_sha256']}, candidate={'revision': model.revision},
                 evidence={'coverage': {'declared_inputs': count}, 'membership': {'native_binary_sha256': before_binary,
                    'checker': identity()}, 'witnesses': [native] if answer == 'Refuted' else []}, answer=answer), 'authority': 'none'}
    return result, {'Found': 0, 'Refuted': 1, 'Unknown': 2}[answer]


def replay(model, contract, map_path, cli, max_checks):
    saved = S.validate(read_json(map_path), SOURCE_MAP_SCHEMA, S.raising(Refusal, 'lift source map: '))
    raw = snapshot(contract)
    expected, mapping = interpret(raw)
    need(saved['mapping'] == mapping and expected == model, 'lift: stale or changed source-layout reading')
    return check_contract(model, raw, mapping, cli, max_checks, saved['native_seconds'])


def add_command(sub):
    p = sub.add_parser('lift', help='Generate a finite scalar contract reading and check native refinement')
    p.add_argument('contract', type=Path); p.add_argument('--out', type=Path, required=True)
    p.add_argument('--syntax', choices=['symbolic', 'english'], default='symbolic')
    p.add_argument('--cli', type=Path, required=True); p.add_argument('--max-checks', type=int, required=True)
    p.add_argument('--seconds', type=float, required=True, help='caller allowance for the serial native check')
    model_work.add_argument(p, dest="command_model_budget_work")


def main(options):
    try:
        raw = snapshot(options.contract); model, mapping = interpret(raw)
        result, code = check_contract(model, raw, mapping, options.cli, options.max_checks, options.seconds)
        if code == 0:
            text = model.render(options.syntax == 'english')
            sidecar = Path(str(options.out) + '.source-map.json')
            need(not options.out.exists() and not options.out.is_symlink() and not sidecar.exists() and not sidecar.is_symlink(), 'lift: output and source-map must be new')
            with options.out.open('x', encoding='ascii') as stream: stream.write(text)
            try: write_json(sidecar, {'mapping': mapping, 'source_sha256': sha(text.encode('ascii')), 'native_seconds': options.seconds, 'result': result})
            except Exception:
                options.out.unlink(); raise
        print(json.dumps(result, indent=2)); return code
    except (ValueError, OSError, KeyError, TypeError) as error:
        import sys
        print(json.dumps({'status': 'refused', 'reason': str(error), 'authority': 'none'}), file=sys.stderr); return 2
