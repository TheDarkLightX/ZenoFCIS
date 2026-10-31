"""Closed finite composition grammar and independently specified observations.

ZAL supplies replayed ontology routing. It does not supply a behavioral proof.
Every complete pipeline is evaluated against a separate finite host reference.
"""
from __future__ import annotations
import hashlib
import itertools
import json
import importlib
from pathlib import Path
from dataclasses import dataclass
import zal_adapter
from .strict import Refusal, exact_keys, canonical, MAX_BODY

ROOT = Path(__file__).resolve().parent
DOMAIN = {'values': [-1, 0, 1], 'lengths': [0, 1, 2, 3], 'keys': [-1, 0, 1], 'case_count': 120}
SCOPE = [
    'Exhaustive equivalence only for the goal-specific finite host domain listed in contract.domain.',
    'The real ZAL ontology parser/classifier/replay supplies routing evidence, not behavioral correctness.',
    'Closed typed composition grammar; not arbitrary Python, unrestricted synthesis, ZenoFCIS factory admission, or machine lowering.',
    'Pipeline-step cost is not measured speed or global optimality.',
    'Historical catalogue evidence is descriptive and does not qualify these prototype operators.',
]

@dataclass(frozen=True)
class Operator:
    id: str
    input_type: str
    output_type: str
    requires: tuple[str, ...]
    ensures: tuple[str, ...]

OPERATORS = (
    Operator('binary_contains', 'values', 'bool', ('ascending values',), ('membership in current values',)),
    Operator('binary_index', 'values', 'index', ('ascending values',), ('first equal index in current values or -1',)),
    Operator('linear_contains', 'values', 'bool', (), ('membership in current values',)),
    Operator('linear_first_index', 'values', 'index', (), ('first equal index in current values or -1',)),
    Operator('sort_values', 'values', 'values', (), ('ascending values', 'multiset preserved; original positions not preserved')),
    Operator('enumerate_items', 'values', 'pairs', (), ('pairs carry current input positions',)),
    Operator('stable_sort_pairs', 'pairs', 'pairs', (), ('ascending values; equal items retain order and attached positions',)),
    Operator('binary_find_pair', 'pairs', 'optional_pair', ('ascending pair values',), ('first equal pair or no pair',)),
    Operator('project_original_index', 'optional_pair', 'index', (), ('attached position or -1; origin must be checked end to end',)),
)
OP_BY_ID = {x.id: x for x in OPERATORS}


def _file_pins():
    paths = sorted(ROOT.rglob('*.py')) + [ROOT / 'catalogue_snapshot.json', ROOT.parent / 'server.py']
    return {str(p.relative_to(ROOT)) if p.is_relative_to(ROOT) else '../' + p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}

_INITIAL_PINS = _file_pins()


def source_identity():
    pins = _file_pins()
    if pins != _INITIAL_PINS:
        raise Refusal('Core source changed since import; restart and review before use')
    return {'schema': 'zenofcis-workbench/source-identity/1', 'core_files_sha256': pins,
            'zal_adapter': zal_adapter.identity(), 'attestation': 'source-file binding, not hostile-process attestation'}


def catalogue():
    source_identity()
    data = json.loads((ROOT / 'catalogue_snapshot.json').read_text())
    if data.get('authority') != 'none' or len(data.get('entries', [])) != 24:
        raise Refusal('catalogue snapshot identity invalid')
    return data['entries']


def cases():
    for length in DOMAIN['lengths']:
        for values in itertools.product(DOMAIN['values'], repeat=length):
            for key in DOMAIN['keys']:
                yield values, key


def reference(example_id, values, key):
    # Host requirement: first matching ORIGINAL position. Does not sort.
    matching_positions = [i for i, item in enumerate(values) if item == key]
    if example_id == 'membership':
        return len(matching_positions) != 0
    return min(matching_positions) if matching_positions else -1


def _lower_bound(values, key):
    lo, hi = 0, len(values)
    while lo < hi:
        mid = (lo + hi) // 2
        if values[mid] < key:
            lo = mid + 1
        else:
            hi = mid
    return lo


def evaluate(steps, values, key):
    state = tuple(values)
    for name in steps:
        if name in ('binary_contains', 'binary_index'):
            if any(state[i] > state[i + 1] for i in range(len(state) - 1)):
                raise Refusal(name + ' requires ascending values at this step')
            p = _lower_bound(state, key)
            found = p < len(state) and state[p] == key
            state = found if name == 'binary_contains' else (p if found else -1)
        elif name == 'linear_contains':
            state = any(item == key for item in state)
        elif name == 'linear_first_index':
            state = next((i for i, item in enumerate(state) if item == key), -1)
        elif name == 'sort_values':
            state = tuple(sorted(state))
        elif name == 'enumerate_items':
            state = tuple((item, i) for i, item in enumerate(state))
        elif name == 'stable_sort_pairs':
            state = tuple(sorted(state, key=lambda p: p[0]))
        elif name == 'binary_find_pair':
            if any(state[i][0] > state[i + 1][0] for i in range(len(state) - 1)):
                raise Refusal(name + ' requires ascending pair values at this step')
            p = _lower_bound(tuple(item[0] for item in state), key)
            state = state[p] if p < len(state) and state[p][0] == key else None
        elif name == 'project_original_index':
            state = -1 if state is None else state[1]
        else:
            raise Refusal('operator outside closed grammar')
    return state


def plans(example_id):
    provider = _provider(example_id)
    if provider is not None:
        result = provider.plans()
        if not result or len(result) > 32 or len(set(result)) != len(result):
            raise Refusal('plugin grammar must contain 1..32 distinct plans')
        return result
    if example_id not in ('membership', 'first-original-index'):
        raise Refusal('unknown host contract')
    wanted = 'bool' if example_id == 'membership' else 'index'
    queue = [((), 'values')]
    found = []
    while queue:
        steps, kind = queue.pop(0)
        if kind == wanted:
            found.append(steps)
            continue
        if len(steps) >= 4:
            continue
        for operator in OPERATORS:
            if operator.input_type == kind and operator.id not in steps:
                queue.append((steps + (operator.id,), operator.output_type))
    return sorted(found, key=lambda p: (len(p), p))


def candidate_description(steps):
    operators = _operators()
    return {'id': '>'.join(steps), 'title': ' → '.join(x.replace('_', ' ') for x in steps),
            'description': 'Closed finite prototype pipeline; candidate status does not establish correctness.',
            'steps': list(steps), 'cost': {'pipeline_steps': len(steps)},
            'composition': [{'operator': name, 'requires': list(operators[name].requires),
                             'ensures': list(operators[name].ensures),
                             'input_type': operators[name].input_type, 'output_type': operators[name].output_type,
                             'arithmetic': 'exact integer comparisons and positions',
                             'effects': 'pure; fresh immutable state; no IO, aliasing or external mutation'} for name in steps]}


PLUGIN_MODULES = {'batch-lower-bounds': 'batch_search', 'graph-reachability': 'graph_reachability'}
GOALS = ('membership', 'first-original-index', *PLUGIN_MODULES)


def _provider(goal):
    name = PLUGIN_MODULES.get(goal)
    if name is None:
        return None
    if _file_pins() != _INITIAL_PINS:
        raise Refusal('Core source changed before plugin import; restart and review before use')
    provider = importlib.import_module('.plugins.' + name, __package__)
    if provider.GOAL != goal:
        raise Refusal('plugin goal binding mismatch')
    return provider


def domains():
    return {goal: (DOMAIN if _provider(goal) is None else _provider(goal).DOMAIN) for goal in GOALS}


def _operators():
    result = dict(OP_BY_ID)
    for goal in PLUGIN_MODULES:
        for operator in _provider(goal).OPERATORS:
            if operator.id in result:
                raise Refusal('operator ID collision')
            result[operator.id] = operator
    return result


def executable_library():
    result = []
    for name, operator in _operators().items():
        goals = [goal for goal in GOALS if any(name in p for p in plans(goal))]
        result.append({'id': name, 'title': name.replace('_', ' '),
                       'input_type': operator.input_type, 'output_type': operator.output_type,
                       'requires': list(operator.requires), 'ensures': list(operator.ensures),
                       'example_ids': goals, 'executable_in_prototype': True,
                       'status': 'executable component; whole-plan admission checked separately',
                       'negative_control': name.endswith('_control'),
                       'authority': 'none'})
    return result


def candidates():
    by_goal = {goal: plans(goal) for goal in GOALS}
    all_plans = sorted(set(p for group in by_goal.values() for p in group), key=lambda p: (len(p), p))
    return [dict(candidate_description(p), example_ids=[goal for goal, group in by_goal.items() if p in group]) for p in all_plans]



def validate_request(request):
    exact_keys(request, ('example_id', 'zal_source', 'max_candidates', 'candidate_id'))
    if type(request['example_id']) is not str or request['example_id'] not in GOALS:
        raise Refusal('unsupported example_id')
    if type(request['zal_source']) is not str or not 0 < len(request['zal_source'].encode('utf-8')) <= 16384:
        raise Refusal('ZAL source must be 1..16384 UTF-8 bytes')
    if type(request['max_candidates']) is not int or not 1 <= request['max_candidates'] <= 32:
        raise Refusal('max_candidates must be an integer in 1..32')
    candidate_id = request['candidate_id']
    available = {'>'.join(p) for p in plans(request['example_id'])}
    if candidate_id is not None and (type(candidate_id) is not str or candidate_id not in available):
        raise Refusal('candidate is not in this goal-specific closed grammar')
    return json.loads(canonical(request))


class Cancelled(Exception):
    pass


def run_request(request, cancelled=lambda: False, progress=lambda checked, total: None):
    request = validate_request(request)
    identity = source_identity()
    provider = _provider(request['example_id'])
    domain = DOMAIN if provider is None else provider.DOMAIN
    if type(domain.get('case_count')) is not int or not 0 < domain['case_count'] <= 100000:
        raise Refusal('invalid finite domain case bound')
    if cancelled():
        raise Cancelled()
    try:
        zal = zal_adapter.parse_contract(request['zal_source'], request['example_id'])
    except zal_adapter.AdapterError as error:
        return {'outcome': 'refused', 'reason': 'ZAL routing refused: ' + str(error), 'candidates': [],
                'selected_candidate_id': None, 'source_identity': identity, 'scope': SCOPE, 'contract': {'example_id': request['example_id'], 'domain': domain},
                'counts': {'checked': 0, 'available': 0, 'search_complete': False}, 'zal': None}
    available = plans(request['example_id'])
    if request['candidate_id'] is not None:
        available = [p for p in available if '>'.join(p) == request['candidate_id']]
    selected_plans = available[:request['max_candidates']]
    results = []
    progress(0, len(selected_plans))
    for steps in selected_plans:
        item = candidate_description(steps)
        item.update(outcome='equivalent', checked_cases=0, total_cases=domain['case_count'], counterexample=None, reason='')
        trace = hashlib.sha256()
        inputs_iter = ({'values': list(values), 'key': key} for values, key in cases()) if provider is None else provider.cases()
        exhausted = True
        for index, inputs in enumerate(inputs_iter):
            if cancelled():
                raise Cancelled()
            if index >= domain['case_count']:
                raise Refusal('domain enumerator exceeds declared case count')
            canonical(inputs)  # Case transport is closed JSON, never arbitrary objects.
            expected = reference(request['example_id'], inputs['values'], inputs['key']) if provider is None else provider.reference(inputs)
            try:
                actual = evaluate(steps, inputs['values'], inputs['key']) if provider is None else provider.evaluate(steps, inputs)
            except Refusal as error:
                exhausted = False
                item.update(outcome='refused', reason=str(error), counterexample={'input': inputs, 'expected': expected,
                            'actual': None, 'reason': 'component precondition not established for this admitted input'})
                break
            item['checked_cases'] += 1
            trace.update(canonical({'input': inputs, 'expected': expected, 'actual': actual}) + b'\n')
            if type(actual) is not type(expected) or canonical(actual) != canonical(expected):
                exhausted = False
                item.update(outcome='refuted', reason='whole-pipeline observation differs from host contract',
                            counterexample={'input': inputs, 'expected': expected, 'actual': actual,
                                            'reason': 'required observation was not preserved'})
                break
        if exhausted and item['checked_cases'] != domain['case_count']:
            raise Refusal('domain enumerator shorter than declared case count')
        item['checked_trace_sha256'] = trace.hexdigest()
        results.append(item)
        progress(len(results), len(selected_plans))
    if cancelled():
        raise Cancelled()
    if source_identity() != identity:
        raise Refusal('source identity changed during search')
    winners = [x for x in results if x['outcome'] == 'equivalent']
    complete = len(results) == len(available)
    outcome = 'equivalent' if winners else ('unknown' if not complete else ('refuted' if any(x['outcome'] == 'refuted' for x in results) else 'refused'))
    return {'outcome': outcome, 'reason': 'finite checked candidate found' if winners else ('candidate budget exhausted' if not complete else 'no valid candidate among checked plans'),
            'selected_candidate_id': winners[0]['id'] if winners and provider is None else None,
            'qualified_candidate_ids': [item['id'] for item in winners],
            'selection_scope': 'pipeline-step-enumeration-order' if provider is None else 'unranked-qualified-candidates',
            'selection_reason': 'First finite witness in enumeration order; not runtime optimality.' if provider is None else 'Finite qualification does not choose the strongest algorithm. Compare workload operation vectors and their Pareto frontiers; pipeline steps are not a speed objective.',
            'candidates': results,
            'contract': {'example_id': request['example_id'], 'domain': domain,
                         'arithmetic': 'exact integers in listed finite domain',
                         'reference_semantics': ('membership' if request['example_id'] == 'membership' else 'first original index or -1') if provider is None else getattr(provider, 'REFERENCE_SEMANTICS', request['example_id'])},
            'zal': zal, 'source_identity': identity, 'scope': SCOPE,
            'counts': {'checked': len(results), 'available': len(available), 'search_complete': complete}}


def receipt(request, result):
    body = {'schema': 'zenofcis-workbench/finite-evidence/1', 'authority': 'none',
            'request': validate_request(request), 'source_identity': source_identity(), 'result': result}
    document = dict(body, receipt_sha256=hashlib.sha256(canonical(body)).hexdigest())
    if len(canonical({'receipt': document})) > MAX_BODY:
        raise Refusal('receipt cannot fit replay request limit')
    return document


def replay(document):
    if len(canonical({'receipt': document})) > MAX_BODY:
        raise Refusal('receipt exceeds replay request limit')
    exact_keys(document, ('schema', 'authority', 'request', 'source_identity', 'result', 'receipt_sha256'))
    if document['schema'] != 'zenofcis-workbench/finite-evidence/1' or document['authority'] != 'none':
        raise Refusal('unsupported evidence schema or authority')
    body = {k: v for k, v in document.items() if k != 'receipt_sha256'}
    if type(document['receipt_sha256']) is not str or hashlib.sha256(canonical(body)).hexdigest() != document['receipt_sha256']:
        raise Refusal('receipt content digest mismatch')
    if canonical(document['source_identity']) != canonical(source_identity()):
        raise Refusal('receipt source identity differs from current checker')
    expected = run_request(document['request'])
    if canonical(expected) != canonical(document['result']):
        raise Refusal('semantic replay mismatch: receipt is not the current checker result')
    return {'outcome': 'replayed', 'authority': 'none', 'checked_candidates': expected['counts']['checked'],
            'scope': SCOPE, 'receipt_sha256': document['receipt_sha256']}
