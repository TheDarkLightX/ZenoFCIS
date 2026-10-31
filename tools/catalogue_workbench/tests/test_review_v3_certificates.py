"""Independent adversarial tests: certificates are universal over finite completions."""
import copy
import json
import unittest
from core import engine, pruning
from core.strict import Refusal, canonical

class CertificateReview(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.goal = 'first-original-index'
        cls.cert = pruning.learn(cls.goal, ['sort_values'])['certificate']
        if cls.cert is None:
            raise RuntimeError('review fixture must exclude all plain-sort index completions')

    def rejected(self, mutate):
        cert = copy.deepcopy(self.cert)
        mutate(cert)
        with self.assertRaises(Refusal):
            pruning.replay(cert)

    def test_genuine_complete_prefix(self):
        got = pruning.replay(self.cert)
        expected = ['>'.join(p) for p in engine.plans(self.goal) if p[0] == 'sort_values']
        self.assertEqual(got['excluded_candidate_ids'], expected)
        self.assertEqual(got['work']['witness_reexecutions'], len(expected))

    def test_missing_completion(self):
        self.rejected(lambda c: c['completions'].pop())

    def test_duplicate_completion(self):
        self.rejected(lambda c: c['completions'].__setitem__(-1, copy.deepcopy(c['completions'][0])))

    def test_added_completion(self):
        self.rejected(lambda c: c['completions'].append(copy.deepcopy(c['completions'][0])))

    def test_order_tampering(self):
        self.rejected(lambda c: c['completions'].reverse())

    def test_forged_output(self):
        self.rejected(lambda c: c['completions'][0]['witness'].__setitem__('actual', 199))

    def test_forged_expected(self):
        self.rejected(lambda c: c['completions'][0]['witness'].__setitem__('expected', 199))

    def test_wrong_domain_member(self):
        self.rejected(lambda c: c['completions'][0]['witness'].__setitem__('input', {'values':[999], 'key':999}))

    def test_wrong_in_domain_ordinal(self):
        self.rejected(lambda c: c['completions'][0]['witness'].__setitem__('case_index', 0))

    def test_boolean_ordinal_not_integer(self):
        self.rejected(lambda c: c['completions'][0]['witness'].__setitem__('case_index', True))

    def test_float_ordinal(self):
        self.rejected(lambda c: c['completions'][0]['witness'].__setitem__('case_index', 1.0))

    def test_boolean_expected_not_integer(self):
        self.rejected(lambda c: c['completions'][0]['witness'].__setitem__('expected', False))

    def test_changed_depth(self):
        with self.assertRaises(Refusal):
            pruning.replay(self.cert, depth_bound=3)

    def test_changed_goal(self):
        with self.assertRaises(Refusal):
            pruning.replay(self.cert, goal='membership')

    def test_context_domain_tampered(self):
        self.rejected(lambda c: c['context']['domain'].__setitem__('case_count', 119))

    def test_context_grammar_tampered(self):
        self.rejected(lambda c: c['context']['plans'].pop())

    def test_duplicate_json_key(self):
        data = canonical(self.cert)
        data = b'{"schema":"forged",'+data[1:]
        with self.assertRaises(Refusal):
            pruning.replay(data)

    def test_unsound_all_sorting_generalization(self):
        # Indexed stable sorting is valid; an ordinary values-sort failure is not
        # a theorem that sorting in general loses origin information.
        learned = pruning.learn(self.goal, ['enumerate_items','stable_sort_pairs'])
        self.assertIsNone(learned['certificate'])
        self.assertIn('project_original_index', learned['qualifying_completion_id'])
        self.rejected(lambda c: c.__setitem__('prefix', ['enumerate_items']))

    def test_root_prefix_cannot_exclude_valid_plans(self):
        self.assertIsNone(pruning.learn(self.goal, [])['certificate'])

    def test_budget_exhaustion_is_unknown(self):
        learned = pruning.learn(self.goal, ['sort_values'], max_case_checks=0)
        self.assertIsNone(learned['certificate'])
        self.assertIn('unknown', learned['reason'])

    def test_empty_completion_is_not_proof(self):
        self.assertIsNone(pruning.learn(self.goal, ['not_an_operator'])['certificate'])

    def test_cancelled_learning_cannot_publish(self):
        with self.assertRaises(Refusal):
            pruning.learn(self.goal, ['sort_values'], cancelled=lambda: True)

if __name__ == '__main__':
    unittest.main()
