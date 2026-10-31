"""Unpruned full scan with independent observation specifications.

This intentionally does not use pruning, refinement facts, engine.search, or the
plugins' references. It visits every case of every plan, including after failure.
"""
import hashlib
import itertools
import json
from core import engine
from core.strict import Refusal

GOALS = ('membership', 'first-original-index', 'batch-lower-bounds', 'graph-reachability')

def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False)

def reference(goal, case):
    if goal == 'membership':
        values, key = case
        return key in values
    if goal == 'first-original-index':
        values, key = case
        return list(values).index(key) if key in values else -1
    if goal == 'batch-lower-bounds':
        # Insertion position specified via the augmented sorted sequence.
        out = []
        for query in case['queries']:
            tagged = [(x, 1) for x in case['values']] + [(query, 0)]
            out.append(sorted(tagged).index((query, 0)))
        return out
    if goal == 'graph-reachability':
        # Relational fixed point, distinct from production BFS and bitset paths.
        relation = {(v, v) for v in range(case['n'])} | {tuple(e) for e in case['edges']}
        while True:
            expanded = relation | {(a, d) for a, b in relation for c, d in relation if b == c}
            if expanded == relation:
                break
            relation = expanded
        return [tuple(query) in relation for query in case['queries']]
    raise ValueError(goal)

def full_check(goal, depth=None):
    provider = engine._provider(goal)
    cases = list(engine.cases() if provider is None else provider.cases())
    plans = [p for p in engine.plans(goal) if depth is None or len(p) <= depth]
    expected = [reference(goal, case) for case in cases]
    rows = []
    trace = hashlib.sha256()
    for steps in plans:
        first = None
        matches = refused = mismatches = 0
        for number, (case, want) in enumerate(zip(cases, expected)):
            try:
                got = engine.evaluate(steps, *case) if provider is None else provider.evaluate(steps, case)
                good = canonical(got) == canonical(want)
                status = 'match' if good else 'refuted'
                matches += int(good)
                mismatches += int(not good)
            except Refusal:
                got, status = None, 'refused'
                refused += 1
            if status != 'match' and first is None:
                first = {'case_index': number, 'case': case, 'expected': want, 'actual': got, 'status': status}
            trace.update(canonical([list(steps), number, status, got]).encode())
        rows.append({'id': '>'.join(steps), 'status': 'equivalent' if first is None else first['status'],
                     'matches': matches, 'refused_cases': refused, 'mismatched_cases': mismatches,
                     'first_failure': first})
    return {'goal': goal, 'domain_cases': len(cases), 'typed_plans': len(plans),
            'qualified_candidate_ids': sorted(r['id'] for r in rows if r['status'] == 'equivalent'),
            'work': {'complete_candidate_checks': len(plans), 'case_evaluations': len(plans)*len(cases),
                     'independent_reference_evaluations': len(cases)},
            'trace_sha256': trace.hexdigest(), 'plans': rows}
