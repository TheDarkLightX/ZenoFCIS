"""The mechanical reading generator (lane opus-28-zal-readings-1): proposals only; tools judge."""
import json
import unittest
from pathlib import Path

import behavior2
from behavior import Refusal
from lift_reading import propose

ROOT = Path(__file__).resolve().parents[2]


class LiftReadingTests(unittest.TestCase):
    def test_one_phase_counter_reads_as_one_state_with_events(self):
        text, tie = propose(ROOT / "examples/guide-counter")
        model = behavior2.parse(text)
        self.assertEqual(model.states, ("ready",))
        self.assertEqual(set(model.events), {"inc", "dec"})
        self.assertEqual(tie["export"], "refinement-only")
        self.assertEqual(behavior2.check(model)["status"], "pass-with-scope")

    def test_boolean_state_field_becomes_the_control_state(self):
        contract = ROOT / "core-apps/reliable-jobs/components/retry"
        if not contract.exists():
            self.skipTest("core-apps not in this tree")
        text, tie = propose(contract)
        model = behavior2.parse(text)
        self.assertEqual(set(model.states), {"closed", "not_closed"})
        self.assertEqual(tie["state"]["state"], "'closed' if closed else 'not_closed'")
        self.assertIn("r202_retries_exhausted", text)
        self.assertEqual(behavior2.check(model)["status"], "pass-with-scope")

    def test_channels_refuse_by_name(self):
        contract = ROOT / "examples/apps/task-status"
        with self.assertRaisesRegex(Refusal, "delivery channels"):
            propose(contract)


if __name__ == "__main__":
    unittest.main()
