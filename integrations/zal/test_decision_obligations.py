"""Determinacy and existence as named obligations before ZAL lowers a behaviour (plan row RW2).

Every finite-profile check reports the pair over its declared finite domain:
determinacy (at most one rule is enabled, so the statement admits at most one
decision) and existence (at least one decision: an enabled rule whose outcome
stays in range, or the explicit default). Lowering refuses a statement whose
pair does not hold and names the obligation. Finite checked on the declared
domain; never a proof.
"""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import behavior
import behavior2
import factory

HERE = Path(__file__).resolve().parent
RUN = [sys.executable, "-B", str(HERE / "run.py")]

P1_OVERLAP = """zal 1;
finite state machine overlap_probe;
states draft, pending, approved;
events submit, approve;
context authorized;
initial draft;
step atomic; frame control_only;
default reject not_enabled unchanged;
rule submit_order: draft + submit [true] -> accept pending;
rule approve_order: pending + approve [authorized] -> accept approved;
rule refuse_order: pending + approve [true] -> reject not_now unchanged;
"""

P1_SAME_OUTCOME = """zal 1;
finite state machine overlap_same_probe;
states draft, pending;
events submit;
context authorized;
initial draft;
step atomic; frame control_only;
default reject not_enabled unchanged;
rule submit_a: draft + submit [authorized] -> accept pending;
rule submit_b: draft + submit [true] -> accept pending;
"""

P2_OVERLAP = """zal 2;
finite state machine overlap2_probe;
states idle, running;
events start, tick;
context none;
var count in 0..=2 initially 0;
initial idle;
step atomic; frame control_and_variables;
default reject not_enabled unchanged;
rule start_counter: idle + start [true] -> accept running;
rule tick_counter: running + tick [count < 2] -> accept running, count += 1;
rule tick_stop: running + tick [count >= 1] -> accept idle;
"""

# The only trap is idle, count 2, tick: admissible (count <= 2 holds) but unreachable.
P2_TRAP_ADMISSIBLE = """zal 2;
finite state machine trap_probe;
states idle, running;
events start, tick;
context none;
var count in 0..=2 initially 0;
initial idle;
step atomic; frame control_and_variables;
default reject not_enabled unchanged;
rule start_counter: idle + start [true] -> accept running;
rule tick_counter: running + tick [count < 2] -> accept running, count += 1;
rule idle_tick: idle + tick [count >= 1] -> accept idle, count += 1;
invariant small: count <= 2;
"""

# The same trap, but the invariant excludes idle with count 2: outside the domain
# a lowered contract can hold, so existence holds and the check passes.
P2_TRAP_INADMISSIBLE = P2_TRAP_ADMISSIBLE.replace(
    "invariant small: count <= 2;", "invariant idle_is_zero: state == running | count == 0;").replace(
    "trap_probe", "trap_outside_probe")

# An overlap and, independently, an admissible trap: both obligations refuted.
P2_BOTH = P2_TRAP_ADMISSIBLE.replace(
    "rule tick_counter: running + tick [count < 2] -> accept running, count += 1;",
    "rule tick_counter: running + tick [count < 2] -> accept running, count += 1;\n"
    "rule tick_stop: running + tick [count >= 1] -> accept idle;").replace("trap_probe", "both_probe")

# The only trap is an overlap at idle, count 2, tick where both enabled rules leave the range:
# the statement admits no decision there, so both obligations are refuted at one input.
P2_OVERLAP_ALL_TRAP = (P2_TRAP_ADMISSIBLE.replace("trap_probe", "overlap_trap_probe")
                       + "rule idle_jump: idle + tick [count >= 2] -> accept running, count += 1;\n")


def p1(source):
    return behavior.parse(source)


def p2(source):
    return behavior2.parse(source)


def replay_enabled(model, witness):
    """Rule IDs the model itself enables at a witness input; independent of the report's lists."""
    if isinstance(model, behavior2.Machine):
        step = behavior2._Step(witness["state"], dict(witness["variables"]), witness["event"], dict(witness["context"]))
        return sorted(r.id for r in model.rules
                      if r.source == witness["state"] and r.event == witness["event"] and behavior2.holds(r.guard, step))
    return sorted(r.id for r in model.enabled(witness["state"], witness["event"], dict(witness["context"])))


class DeterminacyTests(unittest.TestCase):
    def test_profile1_overlap_is_refuted_with_competing_decisions(self):
        report = behavior.check(p1(P1_OVERLAP))
        self.assertEqual((report["status"], report.get("obligation")), ("counterexample", "determinism"))
        record = report["obligations"]["determinacy"]
        self.assertEqual(record["status"], "refuted")
        self.assertEqual(record["witness"], {"state": "pending", "event": "approve", "context": {"authorized": True}})
        self.assertEqual(record["decisions"], [
            {"rule": "approve_order", "outcome": {"class": "Accept", "state": "approved", "reason": None}},
            {"rule": "refuse_order", "outcome": {"class": "Reject", "state": "pending", "reason": "not_now"}}])
        self.assertEqual(record["distinct_outcomes"], 2)
        self.assertEqual(record["domain"], "every declared state, event and context")
        self.assertEqual(record["inputs"], 3 * 2 * 2)

    def test_same_outcome_overlap_is_still_refuted_and_says_so(self):
        record = behavior.check(p1(P1_SAME_OUTCOME))["obligations"]["determinacy"]
        self.assertEqual(record["status"], "refuted")
        self.assertEqual([d["rule"] for d in record["decisions"]], ["submit_a", "submit_b"])
        self.assertEqual(record["distinct_outcomes"], 1)

    def test_profile2_overlap_is_refuted_with_competing_decisions(self):
        report = behavior2.check(p2(P2_OVERLAP))
        self.assertEqual((report["status"], report.get("obligation")), ("counterexample", "determinism"))
        record = report["obligations"]["determinacy"]
        self.assertEqual(record["status"], "refuted")
        self.assertEqual(record["witness"], {"state": "running", "variables": {"count": 1}, "event": "tick", "context": {}})
        self.assertEqual(record["decisions"], [
            {"rule": "tick_counter", "outcome": {"class": "Accept", "state": "running", "variables": {"count": 2}, "reason": None}},
            {"rule": "tick_stop", "outcome": {"class": "Accept", "state": "idle", "variables": {"count": 1}, "reason": None}}])
        self.assertEqual(record["domain"], "every declared configuration, event and context")
        self.assertEqual(record["inputs"], 2 * 3 * 2)

    def test_profile3_reports_the_same_pair(self):
        model = p2(P2_OVERLAP.replace("zal 2;", "zal 3;"))
        self.assertEqual(model.profile, behavior2.PROFILE_3)
        self.assertEqual(behavior2.check(model)["obligations"]["determinacy"]["status"], "refuted")

    def test_passing_models_report_holds_on_their_whole_domain(self):
        report = behavior.check(p1((HERE / "examples/order.zal").read_text()))
        self.assertEqual(report["obligations"]["determinacy"], {
            "status": "holds", "domain": "every declared state, event and context", "inputs": 24,
            "meaning": behavior.DETERMINACY_MEANING})
        self.assertEqual(report["obligations"]["existence"]["status"], "holds")
        self.assertEqual(report["obligations"]["existence"]["inputs"], 24)
        self.assertEqual(report["obligations"]["scope"], "finite checked on the declared domain")
        report = behavior2.check(p2((HERE / "examples/context_free2.zal").read_text()))
        self.assertEqual(report["status"], "pass-with-scope")
        self.assertEqual({k: report["obligations"][k]["status"] for k in ("determinacy", "existence")},
                         {"determinacy": "holds", "existence": "holds"})

    def test_witness_reproduces_through_the_model(self):
        for model in [p1(P1_OVERLAP), p1(P1_SAME_OUTCOME), p2(P2_OVERLAP), p2(P2_BOTH)]:
            with self.subTest(model=model.name):
                checker = behavior2 if isinstance(model, behavior2.Machine) else behavior
                record = checker.check(model)["obligations"]["determinacy"]
                enabled = replay_enabled(model, record["witness"])
                self.assertGreater(len(enabled), 1)
                self.assertEqual(enabled, [d["rule"] for d in record["decisions"]])


class ExistenceTests(unittest.TestCase):
    def test_admissible_unreachable_trap_refutes_existence(self):
        report = behavior2.check(p2(P2_TRAP_ADMISSIBLE))
        self.assertEqual((report["status"], report.get("obligation")), ("counterexample", "range"))
        self.assertEqual(report["obligations"]["determinacy"]["status"], "holds")
        record = report["obligations"]["existence"]
        self.assertEqual(record["status"], "refuted")
        self.assertEqual(record["witness"], {"state": "idle", "variables": {"count": 2}, "event": "tick", "context": {}})
        self.assertEqual(record["decisions"], [])
        self.assertEqual(record["rules"], [
            {"rule": "idle_tick", "outcome": {"class": "Trap", "variable": "count", "value": 3, "range": [0, 2]}}])
        self.assertEqual(record["domain"], "every admissible configuration (each invariant holds), event and context")
        self.assertEqual(record["inputs"], 2 * 3 * 2)

    def test_trap_outside_the_admissible_domain_keeps_existence(self):
        report = behavior2.check(p2(P2_TRAP_INADMISSIBLE))
        self.assertEqual(report["status"], "pass-with-scope")
        record = report["obligations"]["existence"]
        self.assertEqual(record["status"], "holds")
        # Admissible: running with count 0, 1 or 2, and idle with count 0; two events; no context.
        self.assertEqual(record["inputs"], 4 * 2)

    def test_existence_witness_reproduces_through_the_model(self):
        model = p2(P2_TRAP_ADMISSIBLE)
        witness = behavior2.check(model)["obligations"]["existence"]["witness"]
        self.assertIsNone(behavior2.configuration_invariant_failure(model, witness["state"], witness["variables"]))
        result = model.outcome(witness["state"], dict(witness["variables"]), witness["event"], dict(witness["context"]))
        self.assertEqual(result[0], "trap")

    def test_both_obligations_are_reported_when_both_fail(self):
        obligations = behavior2.check(p2(P2_BOTH))["obligations"]
        self.assertEqual(obligations["determinacy"]["status"], "refuted")
        self.assertEqual(obligations["existence"]["status"], "refuted")
        self.assertEqual(obligations["existence"]["witness"]["state"], "idle")

    def test_overlap_where_every_enabled_rule_traps_refutes_existence(self):
        obligations = behavior2.check(p2(P2_OVERLAP_ALL_TRAP))["obligations"]
        trap = {"class": "Trap", "variable": "count", "value": 3, "range": [0, 2]}
        witness = {"state": "idle", "variables": {"count": 2}, "event": "tick", "context": {}}
        self.assertEqual(obligations["existence"]["status"], "refuted")
        self.assertEqual(obligations["existence"]["witness"], witness)
        self.assertEqual(obligations["existence"]["rules"], [{"rule": "idle_jump", "outcome": trap},
                                                             {"rule": "idle_tick", "outcome": trap}])
        self.assertEqual(obligations["determinacy"]["witness"], witness)
        # Neither competing rule decides, so no decision outcome is counted.
        self.assertEqual(obligations["determinacy"]["distinct_outcomes"], 0)

    def test_profile1_existence_holds_by_the_explicit_default(self):
        record = behavior.check(p1(P1_OVERLAP))["obligations"]["existence"]
        self.assertEqual(record["status"], "holds")
        self.assertEqual(record["domain"], "every declared state, event and context")


class LoweringRefusalTests(unittest.TestCase):
    def refused(self, command, source):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "model.zal"
            path.write_text(source)
            done = subprocess.run(RUN + [command, str(path), "--out", str(Path(tmp) / "out")],
                                  capture_output=True, text=True, check=False)
            self.assertEqual(done.returncode, 2, done.stdout)
            self.assertFalse((Path(tmp) / "out").exists())
            return json.loads(done.stderr)

    def test_export_and_lower_refuse_by_obligation_name(self):
        for command in ["export", "lower"]:
            for source, name, rules in [(P1_OVERLAP, "determinacy", "approve_order, refuse_order"),
                                        (P2_OVERLAP, "determinacy", "tick_counter, tick_stop"),
                                        (P2_TRAP_ADMISSIBLE, "existence", "idle_tick")]:
                with self.subTest(command=command, obligation=name, rules=rules):
                    refusal = self.refused(command, source)
                    # .get keeps a missing field an assertion failure, never an error.
                    self.assertEqual(refusal.get("status"), "refused")
                    self.assertEqual(refusal.get("obligation"), name)
                    self.assertTrue(refusal.get("diagnostic", "").startswith(f"Lowering refused: {name} refuted at "),
                                    refusal.get("diagnostic"))
                    self.assertIn(rules, refusal.get("diagnostic", ""))
                    self.assertEqual(refusal.get("obligations", {}).get(name, {}).get("status"), "refuted")
                    self.assertEqual(refusal.get("source_diagnostic", {}).get("code"), "obligation-refuted")

    def test_every_lowering_route_names_the_obligation(self):
        model = p1(P1_OVERLAP)
        missing = Path("/nonexistent/zeno-fcis")
        for route in [lambda: factory.lower(model), lambda: factory.lower(p2(P2_TRAP_ADMISSIBLE)),
                      lambda: factory.refine_check(model, HERE, missing),
                      lambda: factory.qualify(model, HERE, missing)]:
            with self.assertRaises(behavior.Refusal) as caught:
                route()
            self.assertIsInstance(caught.exception, factory.ObligationRefusal)
            self.assertIn(getattr(caught.exception, "obligation", None), {"determinacy", "existence"})
            self.assertRegex(str(caught.exception), r"^Lowering refused: (determinacy|existence) refuted at ")

    def test_refusal_witness_is_the_check_witness(self):
        model = p2(P2_OVERLAP)
        with self.assertRaises(behavior.Refusal) as caught:
            factory.lower(model)
        self.assertEqual(getattr(caught.exception, "obligations", None), behavior2.check(model)["obligations"])

    def test_passing_model_still_lowers(self):
        files = factory.lower(p1((HERE / "examples/order.zal").read_text()))
        self.assertIn("v2/policy.json", files)


if __name__ == "__main__":
    unittest.main()
