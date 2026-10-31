"""Versioned, finite refinement-guided search experiment.

Facts propose obligations, not proofs. Only replayed exhaustive-completion
certificates may remove a prefix. Existing engine receipts remain unchanged.
"""
from __future__ import annotations
import hashlib
from . import engine
from .strict import Refusal, exact_keys, canonical, MAX_BODY
import zal_adapter

SCHEMA = 'zenofcis-workbench/search-comparison/1'
MODES = ('basic-types', 'refinements', 'pruning-lemmas')
SCOPE = [
    'Same closed finite grammar and domain in every arm; not unrestricted synthesis.',
    'Transfer facts are advisory abstractions, not behavioral proofs; unknown does not mean false.',
    'A prefix is pruned only after every permitted completion has a replayed concrete failing witness.',
    'Learning and warm certificate replay are separately charged; cache reuse is run-local, not durable.',
    'Counts describe this synthesis experiment, not generated algorithm speed or novelty.',
]
FACT_KEYS = ('values_sorted', 'original_positions', 'query_positions', 'query_order_restored', 'dag', 'vertex_mapping')


def maximum_depths():
    return {goal: (5 if goal == 'graph-reachability' else 4) for goal in engine.GOALS}


def default_depths():
    return {goal: max(map(len, engine.plans(goal))) for goal in engine.GOALS}


def validate_request(request):
    exact_keys(request, ('example_id', 'zal_source', 'max_depth'))
    engine.validate_request(dict(example_id=request['example_id'], zal_source=request['zal_source'], max_candidates=32, candidate_id=None))
    if type(request['max_depth']) is not int or not 1 <= request['max_depth'] <= maximum_depths()[request['example_id']]:
        raise Refusal('max_depth must be an integer within the goal-specific grammar ceiling')
    return __import__('json').loads(canonical(request))


def partial_state(goal, prefix):
    """Explicit conservative transfer model. Never used as an exclusion oracle."""
    facts = dict.fromkeys(FACT_KEYS, 'unknown')
    if goal in ('membership', 'first-original-index'):
        facts['original_positions'] = 'current-is-original'
    elif goal == 'batch-lower-bounds':
        facts['values_sorted'] = 'domain-assumption'
        facts['query_order_restored'] = 'original-order'
    kind = 'values' if goal in ('membership', 'first-original-index') else ('batch' if goal == 'batch-lower-bounds' else 'graph_queries')
    obligations = []
    operators = engine._operators()
    for op in prefix:
        operator = operators[op]
        if operator.input_type != kind:
            raise Refusal('partial state is not type compatible')
        kind = operator.output_type
        if op == 'sort_values':
            facts.update(values_sorted='derived-sorted', original_positions='not-carried')
        elif op == 'enumerate_items':
            facts['original_positions'] = 'attached-original' if facts['original_positions'] == 'current-is-original' else 'attached-current-only'
        elif op == 'stable_sort_pairs':
            facts['values_sorted'] = 'derived-sorted'
        elif op == 'batch_attach_positions':
            facts['query_positions'] = 'attached-permutation'
        elif op in ('batch_stable_sort', 'batch_require_order'):
            facts['query_order_restored'] = 'not-yet-restored'
        elif op == 'batch_scatter':
            facts['query_order_restored'] = 'derived-original-order'
        elif op == 'batch_drop_positions_control':
            facts['query_positions'] = 'not-carried'
        elif op == 'graph_adjacency':
            facts['vertex_mapping'] = 'original-vertices'
            facts['query_positions'] = 'attached-slots'
        elif op == 'graph_scc_condense':
            facts['dag'] = 'derived-acyclic-quotient'
            facts['vertex_mapping'] = 'original-to-component'
        elif op == 'graph_restore_query_order':
            facts['query_order_restored'] = 'derived-original-order'
        if op in ('binary_contains', 'binary_index', 'binary_find_pair') and facts['values_sorted'] == 'unknown':
            obligations.append('sortedness not established; investigate actual admitted inputs')
        if op == 'batch_require_order':
            obligations.append('input query order is not a domain assumption')
        if goal == 'first-original-index' and 'sort' in op:
            obligations.append('original-index preservation must survive this sort and every completion')
        if op.endswith('_control'):
            obligations.append('negative-control observation requires independent validation')
    return {'prefix': list(prefix), 'type': kind, 'facts': facts, 'obligations': sorted(set(obligations)),
            'authority': 'advisory-transfer-model; not proof'}


def _zero():
    return {'candidate_evaluations': 0, 'case_evaluations': 0, 'domain_cases_enumerated': 0, 'witness_replays': 0}


def _add(target, work):
    for key, value in work.items():
        if type(value) is int:
            target[key] = target.get(key, 0) + value


def _check(request, plan, cancelled):
    # Same registered behavioral reference/evaluator as ordinary jobs; explicit
    # case accounting here avoids hidden re-enumeration of grammar per candidate.
    goal = request['example_id']
    provider = engine._provider(goal)
    domain = engine.DOMAIN if provider is None else provider.DOMAIN
    inputs = ({'values': list(v), 'key': k} for v, k in engine.cases()) if provider is None else provider.cases()
    work = _zero()
    work.update(candidate_evaluations=1, reference_evaluations=0)
    checked, outcome, trace = 0, 'equivalent', hashlib.sha256()
    for index, case in enumerate(inputs):
        if cancelled():
            raise engine.Cancelled()
        if index >= domain['case_count']:
            raise Refusal('domain exceeds declared bound')
        canonical(case)
        work['domain_cases_enumerated'] += 1
        work['reference_evaluations'] += 1
        expected = engine.reference(goal, case['values'], case['key']) if provider is None else provider.reference(case)
        work['case_evaluations'] += 1
        try:
            actual = engine.evaluate(plan, case['values'], case['key']) if provider is None else provider.evaluate(plan, case)
        except Refusal:
            outcome = 'refused'
            break
        checked += 1
        trace.update(canonical({'input': case, 'expected': expected, 'actual': actual}) + b'\n')
        if type(actual) is not type(expected) or canonical(actual) != canonical(expected):
            outcome = 'refuted'
            break
    if outcome == 'equivalent' and checked != domain['case_count']:
        raise Refusal('domain shorter than declared bound')
    return {'id': '>'.join(plan), 'outcome': outcome, 'checked_cases': checked,
            'checked_trace_sha256': trace.hexdigest()}, work


def _search(request, grammar, mode, cancelled, cache=None):
    from . import pruning
    results, pruned, states = [], [], []
    learning, replay_work, checking = _zero(), _zero(), _zero()
    certificates = {} if cache is None else cache
    queue = [()]
    while queue:
        if cancelled():
            raise engine.Cancelled()
        prefix = queue.pop(0)
        state = partial_state(request['example_id'], prefix)
        states.append(state)
        matching = [p for p in grammar if p[:len(prefix)] == prefix]
        cert = None
        if mode != 'basic-types' and prefix and state['obligations']:
            if cache is None:
                learned = pruning.learn(request['example_id'], prefix, depth_bound=request['max_depth'], cancelled=cancelled)
                _add(learning, learned['work'])
                cert = learned['certificate']
                if cert is not None:
                    certificates[prefix] = cert
            else:
                cert = certificates.get(prefix)
            if cert is not None:
                replayed = pruning.replay(cert, goal=request['example_id'], prefix=prefix, depth_bound=request['max_depth'])
                _add(replay_work, replayed.get('work', replayed))
                excluded = replayed.get('excluded_candidate_ids')
                if set(excluded or []) != {'>'.join(p) for p in matching}:
                    raise Refusal('certificate completion set differs from search subtree')
                replay_work['witness_replays'] += len(excluded)
                pruned.append({'prefix': list(prefix), 'outcome': 'certified-pruned', 'excluded_candidate_ids': sorted(excluded),
                               'certificate_sha256': hashlib.sha256(canonical(cert)).hexdigest(), 'witness_count': len(excluded),
                               'guard': {'goal': request['example_id'], 'max_depth': request['max_depth'], 'prefix': list(prefix)},
                               'representative_witness': cert['completions'][0]['witness'],
                               'witness_scope': 'Illustrative witness only; replay checks every covered completion.'})
                continue
        if prefix in grammar:
            result, work = _check(request, prefix, cancelled)
            results.append(result)
            _add(checking, work)
        next_names = sorted({p[len(prefix)] for p in matching if len(p) > len(prefix)})
        queue.extend(prefix + (name,) for name in next_names)
    return {'mode': mode, 'qualified_candidate_ids': sorted(x['id'] for x in results if x['outcome'] == 'equivalent'),
            'candidates': results, 'pruned_prefixes': pruned, 'partial_states': states,
            'counts': {'expanded_prefix_states': len(states), 'complete_candidates_checked': len(results),
                       'pruned_candidates': sum(len(x['excluded_candidate_ids']) for x in pruned),
                       'checking': checking, 'cold_learning': learning, 'warm_replay': replay_work}}, certificates


def compare(request, cancelled=lambda: False, progress=lambda checked, total: None):
    from . import pruning
    request = validate_request(request)
    identity = engine.source_identity()
    try:
        zal = zal_adapter.parse_contract(request['zal_source'], request['example_id'])
    except zal_adapter.AdapterError as error:
        raise Refusal('ZAL routing refused: ' + str(error)) from error
    grammar = tuple(p for p in engine.plans(request['example_id']) if len(p) <= request['max_depth'])
    if not grammar:
        raise Refusal('No complete candidate within this depth bound')
    context_work = {}
    context = pruning.context(request['example_id'], depth_bound=request['max_depth'], work=context_work)
    modes = []
    progress(0, 3)
    basic, _ = _search(request, grammar, 'basic-types', cancelled)
    modes.append(basic)
    progress(1, 3)
    refined, _ = _search(request, grammar, 'refinements', cancelled)
    modes.append(refined)
    progress(2, 3)
    # A separately charged cold run builds the run-local cache; warm traversal
    # replays every witness and checks remaining complete candidates again.
    cold, cache = _search(request, grammar, 'pruning-lemmas', cancelled)
    warm, _ = _search(request, grammar, 'pruning-lemmas', cancelled, cache=cache)
    warm['counts']['cold_learning'] = cold['counts']['cold_learning']
    warm['counts']['cold_search'] = {k: v for k, v in cold['counts'].items() if k != 'cold_learning'}
    modes.append(warm)
    for mode in modes:
        counts = mode['counts']
        total = _zero()
        for phase in ('checking', 'cold_learning', 'warm_replay'):
            _add(total, counts[phase])
        if 'cold_search' in counts:
            for phase in ('checking', 'warm_replay'):
                _add(total, counts['cold_search'][phase])
        counts['total_instrumented_work'] = total
        counts['total_search_prefix_visits'] = counts['expanded_prefix_states'] + counts.get('cold_search', {}).get('expanded_prefix_states', 0)
    progress(3, 3)
    if cancelled():
        raise engine.Cancelled()
    if engine.source_identity() != identity:
        raise Refusal('source identity changed during comparison')
    preserved = all(m['qualified_candidate_ids'] == basic['qualified_candidate_ids'] for m in modes)
    if not preserved:
        raise Refusal('refinement search lost baseline valid solutions')
    return {'schema': SCHEMA, 'authority': 'none', 'outcome': 'compared', 'reason': 'same bounded grammar compared; valid set preserved', 'goal': request['example_id'], 'max_depth': request['max_depth'],
            'context': context, 'context_work': context_work, 'zal': zal, 'modes': modes, 'valid_set_preserved': preserved,
            'available_candidates': len(grammar), 'cache_lifetime': 'run-local cold build followed by warm replay', 'scope': SCOPE}


def receipt(request, result):
    # Refuse publication after any core, adapter or ZAL source change since import, exactly as the finite receipt
    # does: engine.source_identity() raises Refusal for core edits and the adapter's identity() for ZAL edits.
    engine.source_identity()
    body = {'schema': 'zenofcis-workbench/search-evidence/1', 'authority': 'none',
            'request': validate_request(request), 'result': result}
    document = dict(body, receipt_sha256=hashlib.sha256(canonical(body)).hexdigest())
    if len(canonical({'receipt': document})) > MAX_BODY:
        raise Refusal('search receipt exceeds replay request limit')
    return document


def replay(document):
    if len(canonical({'receipt': document})) > MAX_BODY:
        raise Refusal('search receipt exceeds replay request limit')
    exact_keys(document, ('schema', 'authority', 'request', 'result', 'receipt_sha256'))
    if document['schema'] != 'zenofcis-workbench/search-evidence/1' or document['authority'] != 'none':
        raise Refusal('unsupported search evidence schema')
    body = {k: v for k, v in document.items() if k != 'receipt_sha256'}
    if hashlib.sha256(canonical(body)).hexdigest() != document['receipt_sha256']:
        raise Refusal('search receipt digest mismatch')
    expected = compare(document['request'])
    if canonical(expected) != canonical(document['result']):
        raise Refusal('search semantic replay mismatch')
    return {'outcome': 'replayed', 'authority': 'none', 'valid_set_preserved': True, 'scope': SCOPE,
            'receipt_sha256': document['receipt_sha256']}
