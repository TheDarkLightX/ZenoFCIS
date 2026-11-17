"""Found means nothing needs repair; a concrete endpoint example is usable."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import finite_program
import shift_check as judge
import shift_family
import shift_repair
from finite_evidence import read_json
from test_shift_check import BUDGET
from test_shift_witness import planted

HERE = Path(__file__).resolve().parent
FAMILIES = HERE/'examples/shift-families'


class TrialFrictionTests(unittest.TestCase):
    def test_found_default_report_needs_no_repair_work(self):
        with tempfile.TemporaryDirectory() as tmp:
            card = planted(tmp, failed=())
            first = judge.check(card, budget_work=BUDGET, witness_mode='first')
            # One is the smallest positive reporting allowance. A completed
            # Found judgment already decides that zero inputs need repair.
            meter = finite_program.Work(1)
            with patch.object(shift_repair.Repair, '_tabulate', side_effect=AssertionError('Found must not tabulate repairs')):
                result = judge.check(card, budget_work=BUDGET, _report=meter)
            detail = result['evidence_card']['evidence']
            self.assertEqual(result['status'], 'Found')
            self.assertEqual(detail['repair']['reason'], 'nothing-to-repair')
            self.assertTrue(detail['repair']['completed'])
            self.assertEqual(detail['repair']['exceptions']['count'], 0)
            self.assertEqual(meter.used, 0)
            self.assertEqual(detail['coverage']['witness_work'], 0)
            self.assertEqual(detail['coverage']['work'], first['evidence_card']['evidence']['coverage']['work'])

    def test_concrete_target_example_is_checked_by_the_family_tool(self):
        path = FAMILIES/'concrete-target.json'
        self.assertTrue(path.is_file(), 'A family example must show a concrete finite state machine target')
        card = read_json(path)
        self.assertEqual(card['target']['kind'], 'zal-model')
        self.assertEqual(card['target']['form'], 'finite-state-machine')
        allowance = read_json(FAMILIES/'concrete-target-allowance.json')
        with tempfile.TemporaryDirectory() as tmp:
            result = shift_family.check_path(path, development=FAMILIES/'development.json',
                         held_out=FAMILIES/'held-out.json', budget_work=allowance['budget_work'],
                         machine_row_allowance=allowance['machine_row_allowance'], out=Path(tmp)/'checked')
            self.assertEqual(result['status'], 'Found')
            for record in result['development']+result['held_out']:
                self.assertEqual(record['verdict'], 'Found')

    def test_documentation_defines_expression_arguments_and_endpoint_records(self):
        text = (HERE.parents[1]/'docs/zal/FINITE_SHIFTS.md').read_text()
        for literal in ('["get", object, key]', '["record", {"field": term',
                        '["let", "name", value, body]', '"variables"', '"context"',
                        '"class"', '"reason"'):
            self.assertIn(literal, text)

if __name__ == '__main__': unittest.main()
