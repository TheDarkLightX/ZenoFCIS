"""Integration checks for source-bound multi-goal finite composition, not speed tests."""
import copy
import hashlib
import unittest
from unittest.mock import patch
from core import engine
from core.strict import Refusal, canonical, loads, MAX_BODY
import zal_adapter


def request(goal, candidate=None, budget=32):
    item = next(x for x in zal_adapter.examples() if x['id'] == goal)
    return dict(example_id=goal, zal_source=item['zal_source'], candidate_id=candidate,
                max_candidates=budget)


class V2IntegrationTests(unittest.TestCase):
    def test_all_domains_and_dynamic_grammar(self):
        self.assertEqual(set(engine.domains()), set(engine.GOALS))
        for goal in engine.PLUGIN_MODULES:
            provider = engine._provider(goal)
            cases = list(provider.cases())
            self.assertEqual(len(cases), provider.DOMAIN['case_count'])
            self.assertEqual(len({canonical(case) for case in cases}), len(cases))
            self.assertTrue(1 <= len(engine.plans(goal)) <= 32)
            for plan in engine.plans(goal):
                self.assertTrue(all(name.startswith('batch_' if goal.startswith('batch') else 'graph_') for name in plan))
        self.assertEqual(engine.domains()['batch-lower-bounds']['case_count'], 800)
        self.assertEqual(engine.domains()['graph-reachability']['case_count'], 5980)

    def test_all_goal_receipts_fit_reader_and_replay(self):
        for goal in engine.GOALS:
            req = request(goal)
            result = engine.run_request(req)
            self.assertEqual(result['outcome'], 'equivalent')
            self.assertTrue(result['counts']['search_complete'])
            if goal in engine.PLUGIN_MODULES:
                self.assertIsNone(result['selected_candidate_id'])
                self.assertTrue(result['qualified_candidate_ids'])
                self.assertEqual(result['selection_scope'], 'unranked-qualified-candidates')
            self.assertEqual(result['contract']['domain'], engine.domains()[goal])
            for row in result['candidates']:
                if row['outcome'] == 'equivalent':
                    self.assertEqual(row['checked_cases'], row['total_cases'])
            document = engine.receipt(req, result)
            wire = canonical({'receipt': document})
            self.assertLessEqual(len(wire), MAX_BODY)
            received = loads(wire)['receipt']
            self.assertEqual(engine.replay(received)['outcome'], 'replayed')

    def test_source_identity_pins_plugins_and_service(self):
        pins = engine.source_identity()['core_files_sha256']
        self.assertIn('plugins/batch_search.py', pins)
        self.assertIn('plugins/graph_reachability.py', pins)
        self.assertIn('../server.py', pins)
        with patch.object(engine, '_file_pins', return_value={}):
            with patch.object(engine.importlib, 'import_module') as importer:
                with self.assertRaises(Refusal): engine._provider('batch-lower-bounds')
                importer.assert_not_called()

    def test_new_goal_semantic_replay_not_self_asserted_hash(self):
        req = request('batch-lower-bounds')
        doc = engine.receipt(req, engine.run_request(req))
        bad = next(row for row in doc['result']['candidates'] if row['outcome'] == 'refuted')
        bad['outcome'] = 'equivalent'
        doc['receipt_sha256'] = hashlib.sha256(canonical({k:v for k,v in doc.items() if k != 'receipt_sha256'})).hexdigest()
        with self.assertRaisesRegex(Refusal, 'semantic replay mismatch'): engine.replay(doc)

    def test_case_count_is_enforced_not_trusted(self):
        provider = engine._provider('batch-lower-bounds')
        req = request(provider.GOAL, 'batch_direct_binary')
        with patch.object(provider, 'cases', return_value=iter(())):
            with self.assertRaisesRegex(Refusal, 'shorter'): engine.run_request(req)
        two = [{'values': [], 'queries': []}, {'values': [], 'queries': [0]}]
        with patch.object(provider, 'DOMAIN', dict(provider.DOMAIN, case_count=1)):
            with patch.object(provider, 'cases', return_value=iter(two)):
                with self.assertRaisesRegex(Refusal, 'exceeds'): engine.run_request(req)

    def test_budget_witness_not_complete_enumeration(self):
        result = engine.run_request(request('batch-lower-bounds', budget=1))
        self.assertEqual(result['outcome'], 'equivalent')
        self.assertFalse(result['counts']['search_complete'])
        self.assertEqual(result['counts']['checked'], 1)
        self.assertGreater(result['counts']['available'], 1)

    def test_cross_goal_pipeline_and_routing_rejected(self):
        req = request('graph-reachability', 'batch_direct_binary')
        with self.assertRaises(Refusal): engine.validate_request(req)
        req = request('batch-lower-bounds')
        req['zal_source'] = request('graph-reachability')['zal_source']
        self.assertEqual(engine.run_request(req)['outcome'], 'refused')

    def test_library_distinguishes_components_and_controls(self):
        library = engine.executable_library()
        self.assertGreater(len(library), 24)
        self.assertEqual(len({row['id'] for row in library}), len(library))
        self.assertTrue(any(row['negative_control'] for row in library))
        self.assertTrue(all(row['authority'] == 'none' for row in library))
        self.assertTrue(all(not row['executable_in_prototype'] for row in engine.catalogue()))

    def test_writer_reader_share_envelope_limit(self):
        req = request('membership')
        result = engine.run_request(req)
        # Individually valid strings, but an envelope larger than the shared byte cap.
        result['padding'] = ['x' * 30000] * 5
        with self.assertRaisesRegex(Refusal, 'replay request limit'): engine.receipt(req, result)

    def test_cancel_during_plugin_case_loop(self):
        checks = [0]
        def cancelled():
            checks[0] += 1
            return checks[0] >= 15
        with self.assertRaises(engine.Cancelled):
            engine.run_request(request('graph-reachability'), cancelled)
        self.assertEqual(checks[0], 15)


if __name__ == '__main__': unittest.main()
