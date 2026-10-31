"""Independent, prespecified operation-vector experiment. Never measures time."""
from __future__ import annotations
import bisect
import copy
import hashlib
import importlib
import json
from pathlib import Path
import random
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
PLAN_PATH = Path(__file__).with_name('PLAN.json')
GRAPH_COST_FIELDS = tuple(
    f'{stage}.{name}'
    for stage, names in {
        'validation': ('schema_checks', 'edges', 'queries', 'intermediate_checks'),
        'preprocessing': ('bitset_tests', 'bitset_updates', 'component_assignments', 'edge_visits', 'query_remaps', 'vertex_initializations', 'vertex_visits'),
        'queries': ('answer_projections', 'bitset_tests', 'edge_visits', 'query_probes', 'vertex_visits', 'identity_tests'),
    }.items() for name in names)
PLAN_SHA256 = '35501000106c92d18b77eb7879ef23c457899ccad06977704cd15e6575d19098'


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False)


def case_digest(case):
    return hashlib.sha256(canonical(case).encode()).hexdigest()


def load_plan():
    if digest(PLAN_PATH) != PLAN_SHA256:
        raise ValueError('prespecified plan changed')
    return json.loads(PLAN_PATH.read_text())


def batch_cases(plan):
    rng = random.Random(plan['seed'])
    config = plan['batch']
    for n in config['sizes']:
        for regime in config['regimes']:
            for rep in range(config['replications']):
                values = sorted(rng.randrange(-2*n, 2*n+1) for _ in range(n))
                if regime == 'dense_ordered':
                    queries = sorted(rng.randrange(-2*n-1, 2*n+2) for _ in range(n))
                elif regime == 'sparse_ordered':
                    queries = sorted(rng.randrange(-2*n-1, 2*n+2) for _ in range(17))
                elif regime == 'skew_ordered':
                    queries = sorted(rng.randrange(-2*n-1, -2*n+18) for _ in range(n))
                else:
                    keys = [rng.randrange(-2*n-1, 2*n+2) for _ in range(17)]
                    queries = [rng.choice(keys) for _ in range(n)]
                    rng.shuffle(queries)
                yield f'batch/{n}/{regime}/{rep}', {'values': values, 'queries': queries}


def graph_cases(plan):
    rng = random.Random(plan['seed'] ^ 0xA561)
    config = plan['graph']
    for n in config['sizes']:
        for regime in config['regimes']:
            for count in config['query_counts']:
                for rep in range(config['replications']):
                    edges = set()
                    if regime == 'scc_heavy':
                        for start in range(0, n, 8):
                            block = list(range(start, min(start+8, n)))
                            if len(block) > 1:
                                edges.update(zip(block, block[1:]+block[:1]))
                            if start+8 < n:
                                edges.add((block[-1], start+8))
                            for u in block:
                                for v in block:
                                    if u != v and rng.random() < .12:
                                        edges.add((u, v))
                    elif regime == 'dag':
                        for u in range(n):
                            for v in range(u+1, n):
                                if rng.random() < .08:
                                    edges.add((u, v))
                    elif regime == 'sparse':
                        for u in range(n):
                            for _ in range(3):
                                v = rng.randrange(n)
                                if u != v:
                                    edges.add((u, v))
                    else:
                        for u in range(n):
                            for v in range(n):
                                if u != v and (u < n//2) == (v < n//2) and rng.random() < .12:
                                    edges.add((u, v))
                    queries = [[rng.randrange(n), rng.randrange(n)] for _ in range(count)]
                    yield f'graph/{n}/{regime}/q{count}/{rep}', {
                        'n': n, 'edges': [list(e) for e in sorted(edges)], 'queries': queries}


def batch_oracle(case):
    # Standard-library implementation is independent of candidate helpers.
    return [bisect.bisect_left(case['values'], q) for q in case['queries']]


def graph_oracle(case):
    # Cache reachable sets only inside the reference; reference costs are not ranked.
    adjacency = [[] for _ in range(case['n'])]
    for u, v in case['edges']:
        adjacency[u].append(v)
    seen_by_source = {}
    for source, _ in case['queries']:
        if source in seen_by_source:
            continue
        visited, pending = {source}, [source]
        while pending:
            u = pending.pop()
            for v in adjacency[u]:
                if v not in visited:
                    visited.add(v)
                    pending.append(v)
        seen_by_source[source] = visited
    return [v in seen_by_source[u] for u, v in case['queries']]


def exact_equal(actual, expected):
    return type(actual) is list and len(actual) == len(expected) and all(
        type(a) is type(e) and a == e for a, e in zip(actual, expected))


def flatten_costs(costs, prefix=''):
    if type(costs) is not dict or not costs:
        raise ValueError('cost object must be nonempty dictionary')
    flattened = {}
    for key, value in costs.items():
        if type(key) is not str or not key:
            raise ValueError('cost key must be string')
        name = prefix + key
        if type(value) is dict:
            flattened.update(flatten_costs(value, name + '.'))
        elif type(value) is int and value >= 0:
            flattened[name] = value
        else:
            raise ValueError('cost must be exact nonnegative integer')
    return flattened


def dominates(left, right):
    return left.keys() == right.keys() and all(left[k] <= right[k] for k in left) and any(
        left[k] < right[k] for k in left)


def run_family(module, specimens, oracle):
    from core.strict import Refusal
    plans = module.plans()
    result = []
    for case_id, case in specimens:
        original_digest = case_digest(case)
        expected = oracle(case)
        runs = []
        for steps in plans:
            is_control = any('control' in op for op in steps)
            ordered = 'batch_require_order' in steps
            premise_false = ordered and any(a > b for a, b in zip(case['queries'], case['queries'][1:]))
            run = {'steps': list(steps), 'negative_control': is_control}
            candidate_input = copy.deepcopy(case)
            try:
                actual, costs = module.evaluate_with_counts(steps, candidate_input)
                run['costs'] = flatten_costs(costs)
                if getattr(module, 'GOAL', None) == 'graph-reachability':
                    # Meter.add emits a sparse map; these are explicit instrumented
                    # dimensions, not an assumption that uninstrumented work is zero.
                    for field in GRAPH_COST_FIELDS:
                        run['costs'].setdefault(field, 0)
                run['output_sha256'] = case_digest(actual)
                matched = exact_equal(actual, expected)
                run['status'] = 'match' if matched else ('control_refuted' if is_control else 'MISMATCH')
                if premise_false:
                    run['status'] = 'PREMISE_NOT_ENFORCED'
                if not matched:
                    first = next((i for i, (a, e) in enumerate(zip(actual, expected)) if type(a) is not type(e) or a != e), min(len(actual), len(expected)))
                    run['witness'] = {'first_mismatch': first, 'actual_length': len(actual), 'expected_length': len(expected),
                                      'actual': actual[first] if first < len(actual) else None,
                                      'expected': expected[first] if first < len(expected) else None}
            except Refusal as exc:
                run.update(status='inapplicable' if premise_false else 'UNEXPECTED_REFUSAL', error=str(exc))
            except Exception as exc:
                run.update(status='ERROR', error=f'{type(exc).__name__}: {exc}')
            if case_digest(candidate_input) != original_digest:
                run['status'] = 'INPUT_MUTATED'
            runs.append(run)
        qualified = [r for r in runs if r['status'] == 'match' and not r['negative_control']]
        pareto = [r['steps'] for r in qualified if not any(dominates(other['costs'], r['costs']) for other in qualified)]
        result.append({'case_id': case_id, 'input_sha256': original_digest, 'expected_sha256': case_digest(expected),
                       'shape': {'n': len(case['values']) if 'values' in case else case['n'],
                                 'queries': len(case['queries']), 'edges': len(case.get('edges', []))},
                       'runs': runs, 'componentwise_pareto': pareto})
    return result


def check_baselines(batch, graph):
    batch_ops = {op for steps in batch.plans() for op in steps}
    graph_ops = {op for steps in graph.plans() for op in steps}
    required_batch = {'batch_direct_binary', 'batch_finger_binary', 'batch_cursor', 'batch_gallop'}
    required_graph = {'graph_repeated_bfs', 'graph_warshall_bitsets'}
    missing = sorted((required_batch - batch_ops) | (required_graph - graph_ops))
    if missing:
        raise ValueError('required strong baseline operators missing: ' + ', '.join(missing))
    return {'batch': sorted(required_batch), 'graph': sorted(required_graph)}


def main():
    plan = load_plan()
    modules = [importlib.import_module('core.plugins.' + name) for name in ('batch_search', 'graph_reachability')]
    baseline_coverage = check_baselines(*modules)
    files = [Path(m.__file__) for m in modules] + [ROOT/'core/strict.py', Path(__file__), PLAN_PATH]
    before = {str(path.relative_to(ROOT)): digest(path) for path in files}
    results = run_family(modules[0], batch_cases(plan), batch_oracle) + run_family(modules[1], graph_cases(plan), graph_oracle)
    after = {str(path.relative_to(ROOT)): digest(path) for path in files}
    if before != after:
        raise RuntimeError('source changed during experiment; no publishable result')
    statuses = {}
    for case in results:
        for run in case['runs']:
            statuses[run['status']] = statuses.get(run['status'], 0) + 1
    output = {'schema': 'zenofcis-independent-operation-evaluation-v1', 'source_identities': before,
              'python': sys.version, 'plan_sha256': PLAN_SHA256, 'timing': 'NOT RUN',
              'cost_scope': 'Declared logical operation counters, not exhaustive instruction costs or runtime',
              'baseline_coverage': baseline_coverage, 'case_count': len(results), 'status_counts': statuses, 'results': results}
    path = Path(__file__).with_name('RESULTS.json')
    path.write_text(json.dumps(output, indent=2, sort_keys=True) + '\n')
    print(canonical({'cases': len(results), 'statuses': statuses, 'result_sha256': digest(path)}))
    return int(any(key.isupper() for key in statuses))

if __name__ == '__main__':
    raise SystemExit(main())
