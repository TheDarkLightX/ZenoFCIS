"""Review boundary regressions; production tools decide every certificate."""
from copy import deepcopy
from pathlib import Path
import tempfile
import unittest

import finite_program as program
import shift_check as judge
import shift_reason_check as checker
import shift_reason_spec as spec
import shift_reason_store as store
from test_shift_check import BUDGET, expr
from test_shift_fibres import generated
from test_shift_reasons import records, report, reseal


class Boundaries(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def test_private_remember_cannot_prune_found(self):
        doc = generated(self.root, sets=({0}, {0}), encoding=(0, 0))
        self.assertEqual(judge.check(doc, budget_work=BUDGET)['status'], 'Found')
        frozen = spec.freeze(judge.verify_endpoints(doc, '.'))
        ctx = spec.context(doc, frozen, program.Work(BUDGET))
        forged = spec.record('K3', {'input': 0, 'options': []}, doc, frozen, spec.scope(doc, frozen, ctx.target))
        with self.assertRaisesRegex(ValueError, 'K3-option-passes'):
            checker.validate(forged, budget_work=BUDGET)
        session = store.Session(self.root / 'store.jsonl', budget_work=BUDGET)
        before = deepcopy(session.__dict__)
        with self.assertRaisesRegex(ValueError, 'K3-option-passes'):
            session._remember(forged)
        self.assertEqual(session._rows, before['_rows'])
        self.assertIsNone(session.prefilter(doc, base='.', budget_work=BUDGET, enabled=True))
        self.assertEqual(session.retrieve(doc, base='.', budget_work=BUDGET)['reasons'], [])


if __name__ == '__main__':
    unittest.main()
