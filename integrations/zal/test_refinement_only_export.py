"""Refinement-only export of one-state profile 2 machines (lane opus-28-zal-readings-1).

The factory-bound export keeps its two-state refusal; the opt-in refinement-only export
admits one control state and marks its source map as not factory-qualified.
"""
import json
import unittest

import behavior2
from behavior import Refusal
from factory import lower, lower_machine

ONE_STATE = """zal 2;
machine fee_quote;
states ready;
events request;
context flag;
input amount in 0..=2;
var last in 0..=2 initially 0;
initial ready;
step atomic; frame control_and_variables;
default reject r200_refused unchanged;
rule quote: ready + request [true] -> accept ready, last = amount;
"""

TWO_STATE = ONE_STATE.replace("states ready;", "states ready, done;")


class RefinementOnlyExportTests(unittest.TestCase):
    def test_factory_export_still_refuses_one_state(self):
        model = behavior2.parse(ONE_STATE)
        with self.assertRaisesRegex(Refusal, "at least two states"):
            lower(model)

    def test_refinement_only_export_admits_one_state_and_marks_it(self):
        model = behavior2.parse(ONE_STATE)
        files = lower(model, refinement_only=True)
        mapping = json.loads(files["zal-source-map.json"])
        self.assertIn("refinement-only", mapping["export_use"])
        self.assertEqual(mapping["states"], {"ready": 150})
        self.assertIn("variant 150 105 state_ready none;", files["project.zeno"])
        policy = json.loads(files["v2/policy.json"])
        self.assertEqual(policy["genesis"], {"110": 150, "170": 0})
        self.assertEqual(policy["cases"][0]["post"], {"110": 150, "170": "context.102.164"})

    def test_refinement_only_does_not_change_a_two_state_export(self):
        model = behavior2.parse(TWO_STATE)
        plain = lower(model)
        marked = lower(model, refinement_only=True)
        for name in plain:
            if name != "zal-source-map.json":
                self.assertEqual(plain[name], marked[name], name)
        self.assertNotIn("export_use", json.loads(plain["zal-source-map.json"]))

    def test_refinement_only_never_applies_to_app_bindings(self):
        model = behavior2.parse(ONE_STATE)
        with self.assertRaisesRegex(Refusal, "at least two states"):
            lower_machine(model, _bindings={"flag": "context", "amount": "command"}, refinement_only=True)


if __name__ == "__main__":
    unittest.main()
