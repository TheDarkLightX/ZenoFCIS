"""Third implementation of finite observations and independent typed DFS enumeration."""
import itertools
import unittest
import zal_adapter
from core import engine, refinement_search
from core.strict import Refusal, canonical


def oracle(goal, case):
    if goal == 'membership':
        return sum(x == case['key'] for x in case['values']) != 0
    if goal == 'first-original-index':
        for i,x in enumerate(case['values']):
            if x == case['key']:
                return i
        return -1
    if goal == 'batch-lower-bounds':
        return [sum(x < q for x in case['values']) for q in case['queries']]
    edges = {tuple(e) for e in case['edges']}
    # Any reachable pair has a simple path; enumerate vertex sequences rather
    # than sharing BFS, SCC, bitset, or reference fixed-point implementation.
    def reaches(u,v):
        if u == v:
            return True
        others = set(range(case['n'])) - {u,v}
        for count in range(len(others)+1):
            for middle in itertools.permutations(others, count):
                path = (u, *middle, v)
                if all((a,b) in edges for a,b in zip(path,path[1:])):
                    return True
        return False
    return [reaches(u,v) for u,v in case['queries']]


def independently_enumerated_plans(goal):
    provider = engine._provider(goal)
    ops = engine.OPERATORS if provider is None else provider.OPERATORS
    start, end, limit = {
        'membership': ('values','bool',4),
        'first-original-index': ('values','index',4),
        'batch-lower-bounds': ('batch','ranks',4),
        'graph-reachability': ('graph_queries','reachability_answers',5),
    }[goal]
    def visit(kind, path):
        if kind == end:
            yield path
            return
        if len(path) == limit:
            return
        for op in ops:
            if op.input_type == kind and op.id not in path:
                yield from visit(op.output_type,path+(op.id,))
    return set(visit(start,()))


def independent_qualified(goal):
    provider = engine._provider(goal)
    inputs = list(provider.cases()) if provider else [dict(values=list(v),key=k) for v,k in engine.cases()]
    expected = [oracle(goal,c) for c in inputs]
    qualified = set()
    for p in independently_enumerated_plans(goal):
        good = True
        for c,want in zip(inputs,expected):
            try:
                got = provider.evaluate(p,c) if provider else engine.evaluate(p,c['values'],c['key'])
                good &= canonical(got) == canonical(want)
            except Refusal:
                good = False
        if good:
            qualified.add('>'.join(p))
    return qualified


class SemanticReview(unittest.TestCase):
    def test_all_modes_preserve_exact_independent_valid_set(self):
        total = count = 0
        for goal,nvalid,nplans in [('membership',3,4),('first-original-index',2,7),('batch-lower-bounds',4,19),('graph-reachability',4,5)]:
            with self.subTest(goal=goal):
                independent = independently_enumerated_plans(goal)
                self.assertEqual(independent,set(engine.plans(goal)))
                self.assertEqual(len(independent),nplans)
                wanted = independent_qualified(goal)
                self.assertEqual(len(wanted),nvalid)
                fixture = next(e for e in zal_adapter.examples() if e['id'] == goal)
                result = refinement_search.compare(dict(example_id=goal,zal_source=fixture['zal_source'],max_depth=max(map(len,independent))))
                for mode in result['modes']:
                    self.assertEqual(set(mode['qualified_candidate_ids']),wanted)
                total += len(independent)
                count += len(wanted)
        self.assertEqual((total,count),(35,13))

    def test_direct_checker_matches_registered_trace_and_counts(self):
        for goal in engine.GOALS:
            fixture = next(e for e in zal_adapter.examples() if e['id'] == goal)
            request = dict(example_id=goal,zal_source=fixture['zal_source'],max_depth=max(map(len,engine.plans(goal))))
            for plan in engine.plans(goal):
                direct,work = refinement_search._check(request,plan,lambda: False)
                existing = engine.run_request(dict(example_id=goal,zal_source=request['zal_source'],candidate_id='>'.join(plan),max_candidates=32))['candidates'][0]
                with self.subTest(goal=goal,plan=plan):
                    for field in ('id','outcome','checked_cases','checked_trace_sha256'):
                        self.assertEqual(direct[field],existing[field])
                    self.assertEqual(work['case_evaluations'],direct['checked_cases']+(direct['outcome']=='refused'))
                    self.assertEqual(work['reference_evaluations'],work['case_evaluations'])
                    self.assertEqual(work['domain_cases_enumerated'],work['case_evaluations'])

    def test_all_supported_depths_preserve_restricted_valid_set(self):
        for goal in engine.GOALS:
            fixture = next(e for e in zal_adapter.examples() if e['id'] == goal)
            wanted = independent_qualified(goal)
            for depth in range(1,refinement_search.maximum_depths()[goal]+1):
                request = dict(example_id=goal,zal_source=fixture['zal_source'],max_depth=depth)
                restricted = {p for p in wanted if len(p.split('>')) <= depth}
                grammar = [p for p in independently_enumerated_plans(goal) if len(p)<=depth]
                with self.subTest(goal=goal,depth=depth):
                    if not grammar:
                        with self.assertRaises(Refusal):refinement_search.compare(request)
                        continue
                    result = refinement_search.compare(request)
                    self.assertEqual(result['available_candidates'],len(grammar))
                    for mode in result['modes']:
                        self.assertEqual(set(mode['qualified_candidate_ids']),restricted)

    def test_unknown_ontology_facts_are_not_false(self):
        state = refinement_search.partial_state('membership',())
        self.assertEqual(state['facts']['values_sorted'],'unknown')
        self.assertIn('not proof',state['authority'])

if __name__ == '__main__':
    unittest.main()
