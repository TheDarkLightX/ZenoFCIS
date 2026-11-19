"""Regression controls for the scope, arithmetic and registered settings in the shift guides."""
from pathlib import Path
import unittest

import shift_witness


DOCS = Path(__file__).resolve().parents[2] / 'docs/zal'


class ShiftGuideTests(unittest.TestCase):
    def test_slot_argument_reports_its_sampling_scope(self):
        text = (DOCS/'SHIFT_SEARCH.md').read_text()
        self.assertIn('No proof assistant checked this argument', text)
        self.assertIn('4,000 generated', text)
        self.assertIn('20261117', text)
        self.assertNotIn('∎', text)
        self.assertIn(f'{(6972 + 1219) / 10:.1f} s subtotal', text)
        self.assertNotIn('820.5 s', text)
        self.assertIn('dead_case_stop.enabled', text)
        self.assertIn('default is off', text)

    def test_finite_scope_and_registered_default(self):
        for name in ['SHIFT_SYNTHESIS.md', 'SHIFT_FAMILIES.md']:
            text = (DOCS/name).read_text()
            with self.subTest(guide=name):
                self.assertIn('every admissible source state', text)
                self.assertIn('every declared input', text)
                self.assertIn('H1d', text)
                self.assertIn('H1e', text)
                self.assertRegex(text, rf'K\s*=\s*{shift_witness.DEFAULT_REPAIR_WITNESSES}\b')

    def test_joint_work_and_negative_memory_scope(self):
        text = (DOCS/'SHIFT_JOINT_SEARCH.md').read_text()
        self.assertIn('shared-work-differs-between-probes', text)
        self.assertIn('at runtime', text)
        self.assertIn('negatives.jsonl', text)
        self.assertIn('cross-request negative memory', text)

    def test_literal_verification_and_measurement_provenance(self):
        expected = {
            'SHIFT_SEARCH.md': ['Argument for slot attribution (not machine-checked)', 'e68c836e',
                                'allowance.json', 'canonical structure', 'four planted defects'],
            'SHIFT_FAMILIES.md': ['two Boolean context names', '36,870', 'numerical calibration'],
            'SHIFT_JOINT_SEARCH.md': ['96 versus 24', 'd2711338', 'literal enumeration'],
            'SHIFT_SYNTHESIS.md': ['83b89502', '54 byte-identical', 'five rows', 'one enumeration pass',
                                   'C1 and nonvacuity', 'Python 3.11', '2,000,000'],
        }
        for file, phrases in expected.items():
            source = (DOCS/file).read_text()
            for phrase in phrases:
                with self.subTest(guide=file, claim=phrase):
                    self.assertIn(phrase, source)
