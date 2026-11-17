"""The frozen-baseline drivers compare only the historical, no-allowance route."""
import importlib
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import shift_check as judge
from test_shift_check import BUDGET, FIXTURES
sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'tools'))


class BaselineAllowanceAdapterTests(unittest.TestCase):
    def test_an_explicit_none_is_not_sent_to_historical_apis(self):
        # This legacy-shaped adapter intentionally has no new capacity keyword.
        # It tests argument transport; the full drivers load the pinned old judges.
        def legacy_path(path,*,budget_work,witness_mode='first',witnesses=None):
            return judge.check_path(path,budget_work=budget_work,witness_mode=witness_mode,witnesses=witnesses)
        old=SimpleNamespace(check=judge.check,check_path=legacy_path,candidates=judge.candidates)
        for name,checker in (('qualify_shift_witness','machine_check'),('qualify_shift_fibres','check_machine')):
            with self.subTest(driver=name):
                module=importlib.import_module(name);differential=module.Differential(old)
                differential.test='explicit-none-machine-allowance'
                with patch.object(module,checker,lambda:None):
                    result=differential.wrapper('check_path')(FIXTURES/'identity.json',budget_work=BUDGET,
                                                            witness_mode='first',machine_row_allowance=None)
                self.assertEqual(result['status'],'Found')
                self.assertTrue(differential.records)

if __name__=='__main__':unittest.main()
