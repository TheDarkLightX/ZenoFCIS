"""Fresh V2 integration audit; independent bounded tests, not universal proof."""
import copy
import hashlib
import random
import unittest
from core import engine
from core.strict import Refusal, canonical
from core.plugins import batch_search as batch, graph_reachability as graph
import zal_adapter


def request(goal, budget=32):
    fixture = next(x for x in zal_adapter.examples() if x['id'] == goal)
    return dict(example_id=goal, zal_source=fixture['zal_source'], candidate_id=None, max_candidates=budget)


def matrix_oracle(case):
    n = case['n']
    rows = [[u == v for v in range(n)] for u in range(n)]
    for u, v in case['edges']: rows[u][v] = True
    for k in range(n):
        for u in range(n):
            for v in range(n): rows[u][v] = rows[u][v] or (rows[u][k] and rows[k][v])
    return [rows[u][v] for u, v in case['queries']]


class FreshSemanticReview(unittest.TestCase):
    def test_larger_graphs_loops_parallel_edges_query_identity(self):
        rng = random.Random(31917)
        positive = [p for p in graph.plans() if not any(x.endswith('_control') for x in p)]
        self.assertGreaterEqual(len(positive), 4)
        for n in (1, 4, 9, 17):
            for density in (0, .12, .65, 1):
                edges = [[u,v] for u in range(n) for v in range(n) if rng.random() < density]
                edges += edges[:5]
                queries = [[u,v] for u in reversed(range(n)) for v in range(n)]
                queries += queries[:7]
                case = dict(n=n, edges=edges, queries=queries)
                untouched = copy.deepcopy(case)
                expected = matrix_oracle(case)
                for p in positive:
                    with self.subTest(n=n, density=density, plan=p):
                        self.assertEqual(graph.evaluate(p, case), expected)
                        self.assertEqual(case, untouched)

    def test_batch_extremes_duplicates_empty_and_original_order(self):
        rng = random.Random(84193)
        positive = [p for p in batch.plans() if not any(x.endswith('_control') for x in p) and 'batch_require_order' not in p]
        self.assertEqual(len(positive), 4)
        cases = [dict(values=[], queries=[]), dict(values=[], queries=[0, -1, 1]),
                 dict(values=[-(1<<63),0,0,(1<<63)-1], queries=[(1<<63)-1,0,-(1<<63),0])]
        for n in (4, 31, 129):
            values = sorted(rng.randint(-50, 50) for _ in range(n))
            queries = [rng.randint(-80,80) for _ in range(2*n)]
            cases.append(dict(values=values, queries=queries))
        for case in cases:
            expected = [len([x for x in case['values'] if x < q]) for q in case['queries']]
            for p in positive:
                original = copy.deepcopy(case)
                self.assertEqual(batch.evaluate(p, case), expected)
                self.assertEqual(case, original)

    def test_negative_controls_have_fresh_counterexamples(self):
        for provider in (batch, graph):
            controls = [p for p in provider.plans() if any(x.endswith('_control') for x in p)]
            self.assertTrue(controls)
            for p in controls:
                differs = False
                refused = False
                for case in provider.cases():
                    try: actual = provider.evaluate(p, case)
                    except Refusal:
                        refused = True
                        continue
                    if actual != provider.reference(case):
                        differs = True
                        break
                self.assertTrue(differs or refused, p)

    def test_cancellation_is_observed_inside_every_goal(self):
        for goal in engine.GOALS:
            calls = []
            def cancel():
                calls.append(1)
                return len(calls) == 9
            with self.assertRaises(engine.Cancelled): engine.run_request(request(goal), cancel)
            self.assertEqual(len(calls), 9)

    def test_rehashed_semantic_evidence_forgeries_all_goals(self):
        for goal in engine.GOALS:
            req = request(goal, 1)
            doc = engine.receipt(req, engine.run_request(req))
            # A correctly rehashed receipt cannot upgrade finite scope or hide incomplete enumeration.
            doc['result']['counts']['available'] += 1
            doc['receipt_sha256'] = hashlib.sha256(canonical({k:v for k,v in doc.items() if k != 'receipt_sha256'})).hexdigest()
            with self.assertRaisesRegex(Refusal, 'semantic replay'): engine.replay(doc)

    def test_goal_contract_substitution_and_invalid_budgets(self):
        fixtures = {x['id']:x for x in zal_adapter.examples()}
        for a in engine.GOALS:
            for b in engine.GOALS:
                if a == b: continue
                req = request(a, 1)
                req['zal_source'] = fixtures[b]['zal_source']
                self.assertEqual(engine.run_request(req)['outcome'], 'refused')
        for budget in (0,33,True,1.0,'1',None):
            with self.assertRaises(Refusal): engine.validate_request(request('membership',budget))

    def test_raw_plugin_inputs_do_not_coerce_booleans_or_accept_extra_fields(self):
        for case in [dict(values=[False],queries=[0]),dict(values=[1,0],queries=[]),dict(values=[],queries=[],extra=1)]:
            with self.assertRaises(Refusal): batch.evaluate(batch.plans()[0],case)
        for case in [dict(n=True,edges=[],queries=[]),dict(n=2,edges=[[0,False]],queries=[]),dict(n=1,edges=[],queries=[[0,1]])]:
            with self.assertRaises(Refusal): graph.evaluate(graph.plans()[0],case)

if __name__ == '__main__': unittest.main()
