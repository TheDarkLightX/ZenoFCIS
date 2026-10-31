"""Independent bounded behavioral, accounting, and premise tests."""
import unittest
from itertools import product
from core.plugins import batch_search as b
from core.strict import Refusal


def route(method='cursor', prepare='stable_sort', finish='scatter'):
    return ('batch_attach_positions', 'batch_' + prepare, 'batch_' + method, 'batch_' + finish)


class BatchPluginTests(unittest.TestCase):
    def test_domain_count(self):
        self.assertEqual(len(list(b.cases())), 800)

    def test_domain_unique(self):
        cases = [(tuple(c['values']), tuple(c['queries'])) for c in b.cases()]
        self.assertEqual(len(cases), len(set(cases)))

    def test_enumeration_not_whole_plan_list(self):
        self.assertEqual(len(b.plans()), 19)
        self.assertEqual(len(b.OPERATORS), 10)
        for plan in b.plans():
            kind = 'batch'
            for name in plan:
                self.assertEqual(b.OP_BY_ID[name].input_type, kind)
                kind = b.OP_BY_ID[name].output_type
            self.assertEqual(kind, 'ranks')

    def check_all(self, plan):
        for case in b.cases():
            expected = [next((i for i, x in enumerate(case['values']) if x >= q), len(case['values'])) for q in case['queries']]
            self.assertEqual(b.evaluate(plan, case), expected, (plan, case))

    def test_direct_exhaustive(self): self.check_all(('batch_direct_binary',))
    def test_cursor_exhaustive(self): self.check_all(route('cursor'))
    def test_gallop_exhaustive(self): self.check_all(route('gallop'))
    def test_finger_exhaustive(self): self.check_all(route('finger_binary'))

    def test_ordered_routes_exhaustive(self):
        for case in b.cases():
            if case['queries'] == sorted(case['queries']):
                for method in ('cursor', 'gallop', 'finger_binary'):
                    self.assertEqual(b.evaluate(route(method, 'require_order'), case), b.reference(case))

    def test_wrong_query_order_refused(self):
        for method in ('cursor', 'gallop', 'finger_binary'):
            with self.assertRaises(Refusal):
                b.evaluate(route(method, 'require_order'), {'values': [0, 1], 'queries': [1, 0]})

    def test_lost_permutation_witness(self):
        case = {'values': [0, 1], 'queries': [1, 0]}
        self.assertEqual(b.reference(case), [1, 0])
        self.assertEqual(b.evaluate(route(finish='drop_positions_control'), case), [0, 1])

    def test_missing_duplicate_expansion_witness(self):
        case = {'values': [0, 1], 'queries': [0, 0]}
        self.assertEqual(b.reference(case), [0, 0])
        self.assertEqual(b.evaluate(route(finish='collapse_duplicates_control'), case), [0])

    def test_large_workloads_all_correct(self):
        for w in b.workloads():
            case = {k: w[k] for k in ('values', 'queries')}
            expected = b.reference(case)
            for plan in [('batch_direct_binary',), route(), route('gallop'), route('finger_binary')]:
                self.assertEqual(b.evaluate(plan, case), expected, (w['id'], plan))

    def test_six_workload_families(self):
        self.assertEqual(len({w['id'] for w in b.workloads()}), 6)

    def test_large_duplicate_arrays(self):
        for v in ([], [2] * 500, list(range(-500, 500)), [-10] * 500 + [10] * 500):
            case = {'values': v, 'queries': [10, -10, 0, 10, 11, -11, 500, -500]}
            for method in ('cursor', 'gallop', 'finger_binary'):
                self.assertEqual(b.evaluate(route(method), case), b.reference(case))

    def test_signed_extremes(self):
        case = {'values': [-(1 << 63), 0, (1 << 63)-1], 'queries': [(1 << 63)-1, -(1 << 63), 1]}
        self.assertEqual(b.evaluate(route('gallop'), case), [2, 0, 2])

    def test_bool_rejected(self):
        with self.assertRaises(Refusal): b.evaluate(('batch_direct_binary',), {'values': [False], 'queries': [0]})

    def test_float_rejected(self):
        with self.assertRaises(Refusal): b.evaluate(('batch_direct_binary',), {'values': [0], 'queries': [0.0]})

    def test_integer_bound(self):
        for x in (1 << 63, -(1 << 63)-1):
            with self.assertRaises(Refusal): b.evaluate(('batch_direct_binary',), {'values': [], 'queries': [x]})

    def test_list_bound(self):
        with self.assertRaises(Refusal): b.evaluate(('batch_direct_binary',), {'values': [], 'queries': [0] * (b.MAX_ITEMS+1)})

    def test_container_types(self):
        for case in ({'values': (), 'queries': []}, {'values': [], 'queries': None}, [], {'values': []}):
            with self.assertRaises(Refusal): b.evaluate(('batch_direct_binary',), case)

    def test_extra_keys(self):
        with self.assertRaises(Refusal): b.evaluate(('batch_direct_binary',), {'values': [], 'queries': [], 'trusted': True})

    def test_unsorted_array(self):
        with self.assertRaises(Refusal): b.evaluate(route(), {'values': [1, 0], 'queries': [0]})

    def test_unknown_operator(self):
        with self.assertRaises(Refusal): b.evaluate(('execute_arbitrary_python',), {'values': [], 'queries': []})

    def test_bad_plan_container(self):
        with self.assertRaises(Refusal): b.evaluate('batch_direct_binary', {'values': [], 'queries': []})

    def test_type_transition(self):
        with self.assertRaises(Refusal): b.evaluate(('batch_cursor',), {'values': [], 'queries': []})

    def test_incomplete_plan(self):
        with self.assertRaises(Refusal): b.evaluate(('batch_attach_positions',), {'values': [], 'queries': []})

    def test_cost_separation(self):
        case = {'values': [0, 2, 4], 'queries': [3, 1]}
        result, counts = b.evaluate_with_counts(route(), case)
        self.assertEqual(result, [2, 1])
        self.assertEqual(counts['validation_items'], 5)
        self.assertEqual(counts['validation_comparisons'], 2)
        self.assertEqual(counts['sort_comparisons'], 1)
        self.assertEqual(counts['sort_moves'], 2)
        self.assertEqual(counts['mapping_writes'], 4)
        self.assertEqual(counts['scatter_writes'], 2)
        self.assertEqual(counts['search_comparisons'], 4)
        self.assertEqual(counts['intermediate_validation_visits'], 4)
        self.assertEqual(counts['intermediate_validation_checks'], 10)
        self.assertTrue(all(type(x) is int and x >= 0 for x in counts.values()))

    def test_direct_has_same_validation(self):
        case = {'values': [0, 2, 4], 'queries': [3, 1]}
        _, direct = b.evaluate_with_counts(('batch_direct_binary',), case)
        _, offline = b.evaluate_with_counts(route(), case)
        for key in ('validation_items', 'validation_comparisons', 'scatter_writes'):
            self.assertEqual(direct[key], offline[key])
        self.assertEqual(direct['sort_comparisons'], 0)
        self.assertEqual(direct['mapping_writes'], 0)

    def test_ordered_validation_counters(self):
        case = {'values': [0, 2, 4], 'queries': [1, 3]}
        _, counts = b.evaluate_with_counts(route(prepare='require_order'), case)
        self.assertEqual(counts['validation_comparisons'], 3)
        self.assertEqual(counts['intermediate_validation_visits'], 5)
        self.assertEqual(counts['intermediate_validation_checks'], 11)

    def test_stable_sort_preserves_positions(self):
        counts = b._counts()
        self.assertEqual(b._merge_sort([(1, 0), (0, 1), (1, 2)], counts), [(0, 1), (1, 0), (1, 2)])

    def test_determinism(self):
        case = {'values': [-2, 0, 4, 5], 'queries': [6, 1, -3, 6]}
        self.assertEqual(b.evaluate_with_counts(route('gallop'), case), b.evaluate_with_counts(route('gallop'), case))

    def test_input_not_mutated(self):
        case = {'values': [0, 1], 'queries': [1, 0]}
        b.evaluate(route(), case)
        self.assertEqual(case, {'values': [0, 1], 'queries': [1, 0]})

if __name__ == '__main__':
    unittest.main()
