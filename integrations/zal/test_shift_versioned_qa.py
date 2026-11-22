"""The admissible-model revision has its own golden and explicit comparison scope."""
from pathlib import Path
import tempfile
import unittest
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'tools'))

import shift_baseline_qa
from finite_evidence import read_json
from test_shift_check import FIXTURES
from test_shift_witness import GOLDEN
from test_withdrawal_total_template import identity


class VersionedQATests(unittest.TestCase):
    def test_new_domain_has_a_separate_byte_golden(self):
        # The adoption revision has a new identity and retains historical goldens.
        self.assertEqual(read_json(GOLDEN.parent/'shift-adoption-r5-first-bytes.json')['revision'],
                         '2.8-shift-adoption-round-5')
        self.assertEqual(read_json(GOLDEN.parent/'shift-adoption-r8-first-bytes.json')['revision'],
                         '2.8-shift-adoption-round-8')
        self.assertEqual(GOLDEN.name, 'shift-adoption-r9-first-bytes.json')
        self.assertEqual(read_json(GOLDEN)['revision'], '2.8-shift-adoption-round-9')
        self.assertEqual(read_json(GOLDEN.parent/'shift-adoption-first-bytes.json')['revision'],
                         '2.8-shift-adoption-round-2')
        self.assertEqual(read_json(GOLDEN.parent/'shift-cases-first-bytes.json')['revision'], '2.8-shift-cases')
        self.assertEqual(read_json(GOLDEN.parent/'shift-admissible-first-bytes.json')['revision'],
                         '2.8-admissible-state-domain')
        self.assertTrue((GOLDEN.parent/'shift-first-bytes.json').is_file())

    def test_frozen_comparison_scope_names_model_endpoints(self):
        self.assertTrue(hasattr(shift_baseline_qa,'uses_admissible_models'))
        self.assertFalse(shift_baseline_qa.uses_admissible_models('check_path',(FIXTURES/'T1.json',)))
        self.assertTrue(shift_baseline_qa.uses_admissible_models('check_path',(FIXTURES/'review/zal_model_vacuous_c2.json',)))
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'model.zal'; path.write_text('source-pin-only')
            self.assertTrue(shift_baseline_qa.uses_admissible_models('check',(identity(path),)))

if __name__ == '__main__': unittest.main()
