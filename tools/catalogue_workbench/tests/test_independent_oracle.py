import copy
import unittest
from unittest.mock import patch
from independent_oracle import GOALS, full_check, reference, canonical
from core import engine, pruning
from core.strict import Refusal


class IndependentFiniteOracle(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.results = {goal: full_check(goal) for goal in GOALS}

    def test_complete_matrix(self):
        expected = {'membership': (4, 3, 120), 'first-original-index': (7, 2, 120),
                    'batch-lower-bounds': (19, 4, 800), 'graph-reachability': (5, 4, 5980)}
        for goal, (plans, qualified, cases) in expected.items():
            with self.subTest(goal=goal):
                r = self.results[goal]
                self.assertEqual((r['typed_plans'], len(r['qualified_candidate_ids']), r['domain_cases']), (plans, qualified, cases))
                self.assertEqual(r['work']['case_evaluations'], plans * cases)
                self.assertTrue(all(row['matches'] + row['refused_cases'] + row['mismatched_cases'] == cases for row in r['plans']))

    def test_independent_reference_agrees_on_all_domain_cases(self):
        for goal in GOALS:
            provider = engine._provider(goal)
            for case in provider.cases() if provider else engine.cases():
                expected = provider.reference(case) if provider else engine.reference(goal, *case)
                self.assertEqual(canonical(reference(goal, case)), canonical(expected))

    def test_indexed_sort_route_remains_qualified(self):
        ids = self.results['first-original-index']['qualified_candidate_ids']
        self.assertIn('enumerate_items>stable_sort_pairs>binary_find_pair>project_original_index', ids)
        self.assertNotIn('sort_values>binary_index', ids)


class ExclusionControls(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cert = pruning.learn('first-original-index', ('sort_values',), depth_bound=4)['certificate']
        if cls.cert is None:
            raise AssertionError('negative sorted-index prefix should have exclusion witnesses')

    def test_valid_indexed_sort_prefix_cannot_be_excluded(self):
        result = pruning.learn('first-original-index', ('enumerate_items', 'stable_sort_pairs'), depth_bound=4)
        self.assertIsNone(result['certificate'])
        self.assertEqual(result['qualifying_completion_id'], 'enumerate_items>stable_sort_pairs>binary_find_pair>project_original_index')
        self.assertGreaterEqual(result['work']['case_evaluations'], 120)

    def test_overbroad_root_exclusion_fails(self):
        forged = copy.deepcopy(self.cert)
        forged['prefix'] = []
        with self.assertRaises(Refusal):
            pruning.replay(forged)

    def test_different_requested_depth_rejected(self):
        with self.assertRaises(Refusal):
            pruning.replay(self.cert, depth_bound=3)

    def test_changed_actual_grammar_rejected(self):
        original = engine.plans
        def changed(goal):
            plans = original(goal)
            return plans[:-1] if goal == 'first-original-index' else plans
        with patch.object(engine, 'plans', changed):
            with self.assertRaises(Refusal):
                pruning.replay(self.cert)

    def test_changed_context_pins_rejected(self):
        for field in ('source_identity', 'domain', 'operators', 'plans', 'domain_cases_sha256'):
            with self.subTest(field=field):
                forged = copy.deepcopy(self.cert)
                forged['context'][field] = {} if field in ('source_identity', 'domain') else [] if field in ('operators', 'plans') else '0'*64
                with self.assertRaises(Refusal):
                    pruning.replay(forged)

    def test_warm_replay_accounts_domain_coverage_and_witnesses(self):
        result = pruning.replay(self.cert)
        work = result['work']
        self.assertGreaterEqual(work['domain_cases_enumerated'], 120)
        self.assertEqual(work['completion_coverage_enumerated'], 7)
        self.assertEqual(work['witness_reexecutions'], len(result['excluded_candidate_ids']))
        self.assertEqual(work['case_evaluations'], work['witness_reexecutions'])


if __name__ == '__main__':
    unittest.main()
