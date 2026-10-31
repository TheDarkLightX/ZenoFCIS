import copy
import json
import unittest
from dataclasses import replace
from unittest.mock import patch
from core import engine
from core.pruning import context, learn, replay
from core.strict import Refusal, canonical


class FinitePrefixCertificates(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.goal = 'first-original-index'
        cls.prefix = ['sort_values']
        cls.learned = learn(cls.goal, cls.prefix)
        cls.cert = cls.learned['certificate']
        if cls.cert is None:
            raise RuntimeError('expected actual bad-prefix certificate')

    def fresh(self):
        return copy.deepcopy(self.cert)

    def test_all_completions_covered_and_reexecuted(self):
        result = replay(self.cert, goal=self.goal, prefix=self.prefix, depth_bound=4)
        expected = ['>'.join(p) for p in engine.plans(self.goal) if p[0] == 'sort_values']
        self.assertEqual(result['excluded_candidate_ids'], expected)
        self.assertEqual(result['work']['witness_reexecutions'], len(expected))
        self.assertEqual(result['work']['case_evaluations'], len(expected))
        self.assertGreaterEqual(result['work']['domain_cases_enumerated'], 120)
        self.assertGreater(self.learned['work']['case_evaluations'], len(expected))

    def test_overbroad_indexed_sort_prefix_not_excluded(self):
        result = learn('batch-lower-bounds', ['batch_attach_positions', 'batch_stable_sort'])
        self.assertIsNone(result['certificate'])
        self.assertIn('batch_scatter', result['qualifying_completion_id'])
        self.assertEqual(result['work']['complete_candidates_checked'], 1)
        self.assertGreaterEqual(result['work']['case_evaluations'], 800)

    def test_original_index_preserving_sort_not_excluded(self):
        result = learn(self.goal, ['enumerate_items', 'stable_sort_pairs'])
        self.assertIsNone(result['certificate'])
        self.assertIn('project_original_index', result['qualifying_completion_id'])

    def test_missing_completion(self):
        cert = self.fresh()
        cert['completions'].pop()
        with self.assertRaises(Refusal): replay(cert)

    def test_duplicate_completion(self):
        cert = self.fresh()
        cert['completions'].append(copy.deepcopy(cert['completions'][0]))
        with self.assertRaises(Refusal): replay(cert)

    def test_forged_actual(self):
        cert = self.fresh()
        cert['completions'][0]['witness']['actual'] = 999
        with self.assertRaises(Refusal): replay(cert)

    def test_out_of_domain_witness(self):
        cert = self.fresh()
        cert['completions'][0]['witness']['input']['values'] = [1000, -1000]
        with self.assertRaises(Refusal): replay(cert)

    def test_bool_ordinal(self):
        cert = self.fresh()
        cert['completions'][0]['witness']['case_index'] = True
        with self.assertRaises(Refusal): replay(cert)

    def test_float_transport(self):
        cert = self.fresh()
        cert['completions'][0]['witness']['case_index'] = 1.0
        with self.assertRaises(Refusal): replay(cert)
        with self.assertRaises(Refusal): replay(json.dumps(cert).encode())

    def test_duplicate_key_transport(self):
        data = canonical(self.cert)
        data = b'{"schema":"forged",' + data[1:]
        with self.assertRaises(Refusal): replay(data)

    def test_depth_change(self):
        with self.assertRaises(Refusal): replay(self.cert, depth_bound=3)
        with self.assertRaises(Refusal): replay(self.cert, depth_bound=5)
        with self.assertRaises(Refusal): learn(self.goal, self.prefix, depth_bound=5)
        cert = self.fresh()
        cert['context']['depth_bound'] = 3
        with self.assertRaises(Refusal): replay(cert)

    def test_goal_and_prefix_change(self):
        with self.assertRaises(Refusal): replay(self.cert, goal='membership')
        with self.assertRaises(Refusal): replay(self.cert, prefix=[])

    def test_source_change(self):
        original = engine.source_identity
        def changed():
            identity = original()
            identity['attestation'] += ' changed'
            return identity
        with patch.object(engine, 'source_identity', changed):
            with self.assertRaises(Refusal): replay(self.cert)

    def test_domain_change(self):
        with patch.dict(engine.DOMAIN, {'keys': [0, 1]}):
            with self.assertRaises(Refusal): replay(self.cert)

    def test_operator_change(self):
        changed = dict(engine.OP_BY_ID)
        changed['sort_values'] = replace(changed['sort_values'], ensures=('new operator semantics',))
        with patch.object(engine, 'OP_BY_ID', changed):
            with self.assertRaises(Refusal): replay(self.cert)

    def test_added_operator(self):
        changed = dict(engine.OP_BY_ID)
        changed['new_form'] = replace(changed['sort_values'], id='new_form')
        with patch.object(engine, 'OP_BY_ID', changed):
            with self.assertRaises(Refusal): replay(self.cert)

    def test_plan_space_change(self):
        original = engine.plans
        def changed(goal):
            result = original(goal)
            return result[:-1] if goal == self.goal else result
        with patch.object(engine, 'plans', changed):
            with self.assertRaises(Refusal): replay(self.cert)

    def test_budget_unknown_not_prunable(self):
        result = learn(self.goal, self.prefix, max_case_checks=0)
        self.assertIsNone(result['certificate'])
        self.assertEqual(result['work']['case_evaluations'], 0)
        self.assertIn('unknown', result['reason'])

    def test_empty_completion_not_a_semantic_certificate(self):
        self.assertIsNone(learn(self.goal, ['not-an-operator'])['certificate'])

    def test_premise_refusal_reexecuted(self):
        result = learn('membership', ['binary_contains'])
        self.assertEqual(result['certificate']['completions'][0]['witness']['outcome'], 'premise-refused')
        self.assertEqual(replay(result['certificate'])['excluded_candidate_ids'], ['binary_contains'])

    def test_forged_overbroad_prefix_with_full_coverage(self):
        goal = 'batch-lower-bounds'
        prefix = ['batch_attach_positions', 'batch_stable_sort']
        ctx = context(goal)
        # Proper real grammar coverage, not an unknown-operator/schema test.
        plans = [p for p in ctx['plans'] if p[:2] == prefix]
        cert = dict(schema=self.cert['schema'], context=ctx, prefix=prefix,
                    completions=[dict(steps=p, witness=dict(case_index=0,
                         input={'values': [], 'queries': []}, expected=[], actual=[999],
                         outcome='refuted', reason='observation mismatch')) for p in plans])
        with self.assertRaisesRegex(Refusal, 'witness does not establish'):
            replay(cert)

if __name__ == '__main__': unittest.main()
