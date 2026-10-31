import copy
import itertools
import json
from pathlib import Path
import unittest
from evaluation import run_evaluation as ev


class EvaluationTests(unittest.TestCase):
    def test_plan_hash(self):
        self.assertEqual(ev.load_plan()['seed'], 89734129)

    def test_batch_shapes_and_determinism(self):
        first = list(ev.batch_cases(ev.load_plan()))
        second = list(ev.batch_cases(ev.load_plan()))
        self.assertEqual(first, second)
        self.assertEqual(len(first), 24)
        self.assertEqual(len({name for name, _ in first}), 24)
        self.assertEqual(len({ev.case_digest(c) for _, c in first}), 24)
        for name, case in first:
            self.assertEqual(case['values'], sorted(case['values']))
            if 'unsorted_duplicates' in name:
                self.assertNotEqual(case['queries'], sorted(case['queries']))
                self.assertLessEqual(len(set(case['queries'])), 17)
            else:
                self.assertEqual(case['queries'], sorted(case['queries']))

    def test_graph_shapes_and_determinism(self):
        first = list(ev.graph_cases(ev.load_plan()))
        self.assertEqual(first, list(ev.graph_cases(ev.load_plan())))
        self.assertEqual(len(first), 48)
        self.assertEqual(len({name for name, _ in first}), 48)
        for name, case in first:
            self.assertTrue(all(u != v for u, v in case['edges']))
            if '/dag/' in name:
                self.assertTrue(all(u < v for u, v in case['edges']))
            if '/disconnected/' in name:
                self.assertTrue(all((u < case['n']//2) == (v < case['n']//2) for u, v in case['edges']))

    def test_batch_oracle_against_linear(self):
        for n in range(5):
            for values in itertools.combinations_with_replacement(range(-2, 3), n):
                case = {'values': list(values), 'queries': list(range(-3, 4))}
                self.assertEqual(ev.batch_oracle(case), [sum(x < q for x in values) for q in case['queries']])

    def test_graph_oracle_against_independent_matrix(self):
        for n in range(4):
            pairs = [(u, v) for u in range(n) for v in range(n) if u != v]
            for bits in range(1 << len(pairs)):
                edges = [list(edge) for i, edge in enumerate(pairs) if bits >> i & 1]
                queries = [[u, v] for u in range(n) for v in range(n)]
                matrix = [[u == v or [u, v] in edges for v in range(n)] for u in range(n)]
                for k in range(n):
                    for u in range(n):
                        for v in range(n):
                            matrix[u][v] = matrix[u][v] or (matrix[u][k] and matrix[k][v])
                self.assertEqual(ev.graph_oracle({'n': n, 'edges': edges, 'queries': queries}), [matrix[u][v] for u, v in queries])

    def test_exact_equality(self):
        self.assertFalse(ev.exact_equal([True], [1]))
        self.assertFalse(ev.exact_equal((1,), [1]))
        self.assertFalse(ev.exact_equal([1, 2], [1]))
        self.assertTrue(ev.exact_equal([False, True], [False, True]))

    def test_cost_types(self):
        for value in (True, -1, 1.0, '1', None, []):
            with self.assertRaises(ValueError):
                ev.flatten_costs({'x': value})
        self.assertEqual(ev.flatten_costs({'validation': {'items': 4}}), {'validation.items': 4})

    def test_pareto_is_componentwise_not_total(self):
        self.assertFalse(ev.dominates({'a': 1, 'b': 3}, {'a': 3, 'b': 1}))
        self.assertTrue(ev.dominates({'a': 1, 'b': 1}, {'a': 3, 'b': 1}))
        self.assertFalse(ev.dominates({'a': 1}, {'b': 3}))
        self.assertFalse(ev.dominates({'a': 1}, {'a': 1}))

    def test_faults_retained(self):
        class Faulty:
            @staticmethod
            def plans():
                return [('wrong',), ('crash',), ('badcost',)]
            @staticmethod
            def evaluate_with_counts(steps, case):
                if steps == ('crash',):
                    raise RuntimeError('deliberate')
                return [99], {'cost': True if steps == ('badcost',) else 1}
        result = ev.run_family(Faulty, [('small', {'values': [1], 'queries': [1]})], ev.batch_oracle)
        self.assertEqual([r['status'] for r in result[0]['runs']], ['MISMATCH', 'ERROR', 'ERROR'])
        self.assertEqual(result[0]['componentwise_pareto'], [])

    def test_mutating_candidate_cannot_contaminate_next(self):
        class Mutating:
            @staticmethod
            def plans():
                return [('mutate',), ('good',)]
            @staticmethod
            def evaluate_with_counts(steps, case):
                if steps == ('mutate',):
                    case['values'][0] = 999
                return ev.batch_oracle(case), {'cost': 1}
        case = {'values': [1], 'queries': [2]}
        result = ev.run_family(Mutating, [('small', case)], ev.batch_oracle)
        self.assertEqual([r['status'] for r in result[0]['runs']], ['INPUT_MUTATED', 'match'])
        self.assertEqual(case['values'], [1])

    def test_missing_strong_baseline_fails_closed(self):
        class Empty:
            @staticmethod
            def plans():
                return []
        with self.assertRaises(ValueError):
            ev.check_baselines(Empty, Empty)


    def test_all_prespecified_inputs_retained(self):
        results_path = ev.ROOT / 'evaluation/RESULTS.json'
        if not results_path.exists():
            self.skipTest('experiment has not yet been run')
        results = json.loads(results_path.read_text())
        expected = dict(ev.batch_cases(ev.load_plan())) | dict(ev.graph_cases(ev.load_plan()))
        self.assertEqual(len(expected), 72)
        self.assertEqual({case['case_id'] for case in results['results']}, set(expected))
        for case in results['results']:
            self.assertEqual(case['input_sha256'], ev.case_digest(expected[case['case_id']]))

    def test_compact_report_lossless_intended_vectors(self):
        report_path = ev.ROOT / 'evaluation/workload_summary.json'
        if not report_path.exists():
            self.skipTest('summary has not yet been generated')
        from core.strict import loads
        report = loads(report_path.read_bytes())
        self.assertLessEqual(report_path.stat().st_size, 128 * 1024)
        results = json.loads((ev.ROOT/'evaluation/RESULTS.json').read_text())
        by_id = {case['case_id']: case for case in results['results']}
        for goal in report['goals'].values():
            for case in goal['cases']:
                expected = {tuple(run['steps']): run for run in by_id[case['case_id']]['runs'] if not run['negative_control']}
                self.assertEqual(len(case['runs']), len(expected))
                for run in case['runs']:
                    steps = tuple(goal['candidates'][run['candidate']]['steps'])
                    full = expected[steps]
                    self.assertEqual(run['status'], full['status'])
                    if 'cost_vector' in run:
                        self.assertEqual(dict(zip(goal['cost_fields'], run['cost_vector'])), full['costs'])

    def test_actual_host_receipts_replayed_and_selection_unranked(self):
        path = ev.ROOT / 'evaluation/QUALIFICATION.json'
        if not path.exists():
            self.skipTest('host qualification has not yet run')
        evidence = json.loads(path.read_text())
        for goal, result in evidence['goals'].items():
            self.assertTrue(result['counts']['search_complete'])
            self.assertEqual(len(result['qualified_candidate_ids']), 4)
            self.assertIsNone(result['selected_candidate_id'])
            self.assertEqual(result['selection_scope'], 'unranked-qualified-candidates')
            self.assertEqual(evidence['replay_results'][goal]['outcome'], 'replayed')
            self.assertEqual(evidence['replay_results'][goal]['checked_candidates'], result['counts']['available'])

    def test_committed_host_receipts_replay_now(self):
        # The recorded "replayed" strings above say what happened when the evaluation ran; this replays the
        # committed receipts against the current checker, which refuses them after any source change.
        from core import engine
        for goal in ('batch-lower-bounds', 'graph-reachability'):
            path = ev.ROOT / f'evaluation/{goal}-finite-receipt.json'
            if not path.exists():
                self.skipTest('host qualification has not yet run')
            with self.subTest(goal=goal):
                result = engine.replay(json.loads(path.read_text()))
                self.assertEqual(result['outcome'], 'replayed')


if __name__ == '__main__':
    unittest.main()
