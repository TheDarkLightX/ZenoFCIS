"""Focused review integration controls. Run through the heavy lane."""
import copy
from dataclasses import replace
from itertools import product
import os
from pathlib import Path
import tempfile
import unittest

import refund_recovery as recovery
import results as r
import review_workspace as workspace
from test_refund_recovery import inputs

# Mechanical host fixture times. They are example data, not operating limits.
FIXTURE_ISSUED_AT = 100
FIXTURE_NOW = 110
FIXTURE_LIFETIME = 20


def build_snapshots(out):
    source, binding = inputs()
    snapshots = {}
    for name, receiver, actions, observation, complete in (
        ("base-D", "D", ("stop",), "partial", True),
        ("base-N", "N", ("stop",), "partial", True),
        ("candidate-D", "D", ("stop", "retry"), "partial", True),
        ("candidate-N", "N", ("stop", "retry"), "partial", True),
        ("safety-N", "N", ("stop", "retry"), "partial", False),
        ("perfect-N", "N", ("stop", "retry"), "perfect", True)):
        q = recovery.question(receiver=receiver, actions=actions, observation=observation, completion=complete)
        a = recovery.produce(source, binding, q)
        v = recovery.validate(source, binding, q, a)
        children = recovery.check_children(a, Path(out) / name, limits=recovery.LEGACY_LIMITS.wire(), seconds=recovery.SOLVER_SECONDS)
        snapshots[name] = workspace.snapshot(a, v, children)
    return snapshots


def retry_change(snapshots):
    return workspace.review_change(snapshots["base-D"], snapshots["candidate-D"],
                                   snapshots["candidate-D"], snapshots["candidate-N"])


def admission_fixture(change):
    host = workspace.Host(principal="mechanical fixture host principal", base_revision=r.digest(change.wire()["before"]["context"]),
                          now=FIXTURE_NOW, previous_clock=FIXTURE_NOW, revoked=frozenset())
    grant = workspace.grant(principal=host.principal, base_revision=host.base_revision,
        classes=change.wire()["consequences"]["classes"], effects=change.wire()["consequences"]["effects"],
        issued_at=FIXTURE_ISSUED_AT, lifetime=FIXTURE_LIFETIME, revocation_id="mechanical-grant-1")
    approval = workspace.host_review(change, grant, host, response="approved", review_id="mechanical-control-not-owner-review")
    return host, grant, approval


def admission_mutation(control, change, host, grant, approval):
    """One failing semantic condition; refresh only its derived approval binding."""
    g = grant.wire()
    if control == "G-a":
        host = replace(host, now=g["issued_at"] + g["lifetime"])
    elif control == "G-b":
        g["classes"].remove("effects")
    elif control in ("G-c", "T6"):
        g["effects"] = []
    elif control in ("G-d", "C4"):
        a = approval.wire(); a["binding"]["candidate_meaning"] = "previous meaning"
        return host, grant, r.Record.of(a)
    elif control == "G-e":
        host = replace(host, revoked=frozenset([g["revocation_id"]]))
    elif control == "G-f":
        return host, None, approval
    elif control == "G-g":
        host = replace(host, principal="different host principal")
    elif control == "G-h":
        host = replace(host, base_revision="previous base")
    elif control == "G-i":
        g["lifetime"] = 0
    elif control == "G-j":
        return host, grant, None
    else:
        raise AssertionError(control)
    grant = r.Record.of(g)
    approval = workspace.host_review(change, grant, host, response="approved", review_id="mechanical-control-not-owner-review")
    return host, grant, approval


class WorkspaceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.out = Path(tempfile.mkdtemp(prefix="workspace-step4-", dir=os.environ["TMPDIR"]))
        cls.snapshots = build_snapshots(cls.out)
        cls.change = retry_change(cls.snapshots)
        print("Workspace evidence:", cls.out)

    def test_retry_change_and_grants(self):
        expected = {"base-D": "refuted", "base-N": "refuted", "candidate-D": "holds", "candidate-N": "refuted",
                    "safety-N": "holds", "perfect-N": "holds"}
        self.assertEqual({key: value.wire()["answer"]["result"] for key, value in self.snapshots.items()}, expected)
        effects = self.change.wire()["consequences"]["changes"]["effects"]
        self.assertEqual(effects["business_outbox"], "unchanged")
        self.assertTrue(effects["new_send_after_unknown"])
        self.assertTrue(effects["premise_already_present"])
        self.assertEqual(effects["receiver_contrast"]["result"], "refuted")
        host, grant, approval = admission_fixture(self.change)
        positive = workspace.stage(self.change, grant, approval, host).wire()
        self.assertEqual(positive["status"], "staged", positive)
        self.assertEqual(positive["execution_authority"], "none")
        names = dict(zip("abcdefghij", ("expired", "change_subset", "effect_subset", "approval_binding", "revoked",
                                         "missing_grant", "principal", "base", "lifetime_or_clock", "required_review")))
        for letter, obligation in names.items():
            h, g, a = admission_mutation("G-" + letter, self.change, host, grant, approval)
            negative = workspace.stage(self.change, g, a, h).wire()
            self.assertEqual((negative["status"], negative["obligation"]), ("refused", "admission." + obligation))
            self.assertEqual(workspace.stage(self.change, grant, approval, host).wire()["status"], "staged")
        for h in (replace(host, now=float("nan")), replace(host, previous_clock=host.now + 1)):
            self.assertEqual(workspace.stage(self.change, grant, approval, h).wire()["obligation"], "admission.lifetime_or_clock")

    def test_all_layouts_and_explanation(self):
        snap = self.snapshots["candidate-D"]
        wanted = None
        for layout in product((False, True), repeat=len(workspace.CARDS)):
            cards = workspace.cards(snap, expanded=layout, change=self.change)
            again = workspace.cards(snap, expanded=layout, change=self.change, generated_explanation="deduplication is unnecessary")
            self.assertEqual(cards, again)
            value = cards.wire()
            identity = r.digest({key: value[key] for key in ("semantic_input", "obligations", "result")})
            wanted = identity if wanted is None else wanted
            self.assertEqual(identity, wanted)
            self.assertIn("deduplicates", value["cards"][0]["summary"]["critical_assumptions"][0]["receiver"])
        (self.out / "cards.json").write_bytes(cards.raw)

    def test_knowledge_and_legal_actions(self):
        data = workspace.adequacy(self.snapshots["candidate-D"]).wire()
        for case in data["cases"]:
            self.assertEqual(len(case["recovery_decisions"]), 1)
            decision = case["recovery_decisions"][0]
            self.assertEqual(decision["states"], ["unknown0", "unknown1"])
            self.assertEqual(decision["counts"], [0, 1])
            self.assertEqual(decision["legal_actions"], ["retry", "stop"])
            self.assertEqual(decision["winning_actions"], ["retry"])
            self.assertTrue(any(c["states"] == ["done", "missed"] and c["counts"] == [0, 1]
                                for c in case["knowledge_classes"]))
        no_dedup = workspace.adequacy(self.snapshots["candidate-N"]).wire()
        for case in no_dedup["cases"]:
            self.assertTrue(any(c["states"] == ["done", "duplicate"] and c["counts"] == [1, 2]
                                for c in case["knowledge_classes"]))
        (self.out / "adequacy.json").write_bytes(r.encode(data))

    def test_invalidation_and_old_claim(self):
        base, candidate = self.snapshots["candidate-N"], self.snapshots["safety-N"]
        change = workspace.review_change(base, candidate, base).wire()
        self.assertIn("weakened goal", change["consequences"]["classes"])
        self.assertEqual(change["consequences"]["old_reasked"]["result"], "refuted")
        self.assertEqual(change["consequences"]["new_claim"]["result"], "holds")
        omitted = candidate.wire()["obligations"]
        omitted[1]["dependencies"].remove("source")
        answer = workspace.invalidation(base, candidate, omitted).wire()
        self.assertEqual((answer["result"], answer["attempt_status"]), ("unknown", "missing obligation"))
        unchanged = workspace.invalidation(base, base, base.wire()["obligations"]).wire()
        self.assertEqual(unchanged["status"], "unchanged")

    def test_ai_boundary_and_pending_overflow(self):
        state = r.Record.of(dict(result="holds", approval="pending", grant=None))
        pending = workspace.submit_generated(state, dict(formula=recovery.FORMULA, assumptions=["D"], explanation="candidate"))
        self.assertEqual(pending.wire()["status"], "pending")
        self.assertEqual(pending.wire()["state"], state.wire())
        for target in ("adoption", "result", "approval", "grant"):
            rejected = workspace.submit_generated(state, {}, operation=target).wire()
            self.assertEqual((rejected["status"], rejected["obligation"]), ("refused", "ai." + target))
        ambiguity = workspace.submit_generated(state, dict(wording="retry safely", interpretations=[recovery.FORMULA,
            recovery.question(receiver="N", completion=False).wire()["formula"]])).wire()
        self.assertEqual(ambiguity["status"], "unresolved")
        self.assertIsNone(ambiguity["selected_interpretation"])
        self.assertEqual(workspace.review_batch(["a", "b"], decisions_per_review=1).wire()["pending"], ["b"])


if __name__ == "__main__":
    unittest.main()
