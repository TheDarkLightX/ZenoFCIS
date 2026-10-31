"""Receipts are never published after a core, adapter or ZAL source change since import (review finding 2)."""
import unittest
from unittest.mock import patch

from core import engine, refinement_search
from core.strict import Refusal
import zal_adapter


class ReceiptBinding(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        source = {item['id']: item for item in zal_adapter.examples()}['membership']['zal_source']
        cls.request = {'example_id': 'membership', 'zal_source': source,
                       'max_depth': refinement_search.default_depths()['membership']}
        cls.result = refinement_search.compare(cls.request)
        cls.finite_request = {'example_id': 'membership', 'zal_source': source, 'max_candidates': 32,
                              'candidate_id': None}
        cls.finite_result = engine.run_request(cls.finite_request)

    def test_unchanged_sources_publish_both_receipts(self):
        self.assertEqual(refinement_search.receipt(self.request, self.result)['schema'],
                         'zenofcis-workbench/search-evidence/1')
        self.assertEqual(engine.receipt(self.finite_request, self.finite_result)['schema'],
                         'zenofcis-workbench/finite-evidence/1')

    def test_a_zal_change_refuses_both_receipts(self):
        with patch.object(zal_adapter, '_INITIAL_FILES', {}):
            with self.assertRaises(zal_adapter.AdapterError):
                refinement_search.receipt(self.request, self.result)
            with self.assertRaises(zal_adapter.AdapterError):
                engine.receipt(self.finite_request, self.finite_result)

    def test_a_core_change_refuses_both_receipts(self):
        with patch.object(engine, '_INITIAL_PINS', {}):
            with self.assertRaises(Refusal):
                refinement_search.receipt(self.request, self.result)
            with self.assertRaises(Refusal):
                engine.receipt(self.finite_request, self.finite_result)


if __name__ == '__main__':
    unittest.main()
