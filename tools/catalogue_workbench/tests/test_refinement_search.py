import hashlib
import unittest
from core import engine, refinement_search as search
from core.strict import Refusal, canonical, MAX_BODY
import zal_adapter


def request(goal='first-original-index', depth=None):
    example = next(x for x in zal_adapter.examples() if x['id'] == goal)
    return dict(example_id=goal, zal_source=example['zal_source'], max_depth=depth or search.default_depths()[goal])


class RefinementSearchTests(unittest.TestCase):
    def test_schema_strict(self):
        for value in (True, False, 0, 5, 1.0, '1', None):
            req = request(); req['max_depth'] = value
            with self.assertRaises(Refusal): search.validate_request(req)
        req = request(); req['candidate_id'] = None
        with self.assertRaises(Refusal): search.validate_request(req)

    def test_unknown_is_not_false(self):
        state = search.partial_state('membership', ())
        self.assertEqual(state['facts']['values_sorted'], 'unknown')
        self.assertEqual(state['obligations'], [])

    def test_identity_after_indexed_sort(self):
        good = search.partial_state('first-original-index', ('enumerate_items','stable_sort_pairs'))
        bad = search.partial_state('first-original-index', ('sort_values','enumerate_items'))
        self.assertEqual(good['facts']['original_positions'], 'attached-original')
        self.assertEqual(bad['facts']['original_positions'], 'attached-current-only')
        self.assertTrue(good['obligations'])  # suspicion does not imply rejection

    def test_graph_refinement_is_quotient_not_isomorphism(self):
        state = search.partial_state('graph-reachability', ('graph_adjacency','graph_scc_condense'))
        self.assertEqual(state['facts']['vertex_mapping'], 'original-to-component')
        self.assertEqual(state['facts']['dag'], 'derived-acyclic-quotient')

    def test_original_index_modes_keep_every_winner(self):
        result = search.compare(request())
        self.assertTrue(result['valid_set_preserved'])
        for mode in result['modes']:
            self.assertEqual(len(mode['qualified_candidate_ids']), 2)
            self.assertIn('enumerate_items>stable_sort_pairs>binary_find_pair>project_original_index',mode['qualified_candidate_ids'])
        self.assertEqual(result['modes'][1]['counts']['pruned_candidates'],5)
        self.assertGreater(result['modes'][2]['counts']['cold_learning']['case_evaluations'],0)
        self.assertGreater(result['modes'][2]['counts']['warm_replay']['case_evaluations'],0)

    def test_checker_matches_existing_trace_and_status(self):
        req = request('membership')
        baseline = engine.run_request(dict(example_id=req['example_id'],zal_source=req['zal_source'],max_candidates=32,candidate_id=None))
        observed = search.compare(req)['modes'][0]['candidates']
        expected = {x['id']:x for x in baseline['candidates']}
        for item in observed:
            for field in ('outcome','checked_cases','checked_trace_sha256'):
                self.assertEqual(item[field],expected[item['id']][field])

    def test_receipt_replays_and_rehashed_forgery_fails(self):
        req = request('membership')
        document = search.receipt(req,search.compare(req))
        self.assertLessEqual(len(canonical({'receipt':document})),MAX_BODY)
        self.assertEqual(search.replay(document)['outcome'],'replayed')
        document['result']['valid_set_preserved'] = False
        body = {k:v for k,v in document.items() if k != 'receipt_sha256'}
        document['receipt_sha256'] = hashlib.sha256(canonical(body)).hexdigest()
        with self.assertRaises(Refusal): search.replay(document)

    def test_cancel_and_mismatched_zal(self):
        with self.assertRaises(engine.Cancelled): search.compare(request(),lambda:True)
        req = request();req['example_id'] = 'membership'
        with self.assertRaises(Refusal): search.compare(req)

    def test_reduced_depth_has_same_grammar_all_modes(self):
        result = search.compare(request('first-original-index',1))
        self.assertEqual(result['available_candidates'],2)
        self.assertTrue(result['valid_set_preserved'])
        self.assertEqual([len(x['qualified_candidate_ids']) for x in result['modes']],[1,1,1])

if __name__ == '__main__': unittest.main()
