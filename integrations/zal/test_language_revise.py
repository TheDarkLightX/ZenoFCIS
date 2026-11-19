"""Production doors and finite controls for the problem-language generator."""
import hashlib
import itertools
import json
import math
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from time import perf_counter
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
CLI = HERE / "language_revise.py"
NATIVE = os.environ.get("PLG_NATIVE")
INT = {"kind": "Int", "min": 0, "max": 1}


def raw(value):
    return (json.dumps(value, sort_keys=True, separators=(",", ":")) + "\n").encode()


def pin(path):
    return {"path": path.name, "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}


def language(definitions=(), size=4, operators=("add",), start="Int", literals=()):
    return {"schema": "zal/problem-language/1", "profile": "scalar-strict/1",
            "types": ["Int", "Bool"], "literals": list(literals), "operators": list(operators),
            "definitions": list(definitions),
            "grammar": {"start": start, "surface_nodes": size, "order": "size-production-children/1"}}


def definition(name, body, args=("Int",), result="Int"):
    return {"id": name, "args": list(args), "result": result, "body": body}


X, Y = ["port", 0], ["port", 1]
A, B = ["arg", 0], ["arg", 1]
TRIPLE = definition("triple", ["add", ["add", A, A], A])


class Production(unittest.TestCase):
    def setUp(self):
        self.scratch = tempfile.TemporaryDirectory()
        self.addCleanup(self.scratch.cleanup)
        self.root = Path(self.scratch.name)
        self.session = self.root / "session"

    def write(self, name, value):
        path = self.root / name
        path.write_bytes(raw(value))
        return path

    def shell(self, *args, code=0):
        p = subprocess.run([sys.executable, "-B", str(CLI), *map(str, args)],
                           capture_output=True, check=False)
        self.assertEqual(p.returncode, code, (p.stdout, p.stderr))
        return json.loads(p.stdout)

    def issue(self, tasks=(), base=None, profile=None, sealed_commitment="f" * 64, adapter="learn"):
        base = base or language()
        caps = {"surface_nodes": base["grammar"]["surface_nodes"], "body_nodes": 7,
                "definitions": 2, "expanded_nodes": 256, "expanded_depth": 32,
                "rows": 8, "roots": 2048, "attempts": 2, "native_work": 2000000,
                "native_cells": 1000000, "audit_steps": 100000, "deadline": 22}
        # Keep the reservations of the a77bbd41 regression issue to compare
        # its verdicts at the same cuts. Individual boundary cases resize them.
        reasons = {
            "surface_nodes": "Use the cut declared by this base grammar.",
            "body_nodes": "The asymmetric binary fixture has a seven-node strict body.",
            "definitions": "Two slots permit the Boolean pair and singleton controls.",
            "expanded_nodes": "Inherit the native scalar program ceiling.",
            "expanded_depth": "Keep the earlier issue's ordinary depth cut; depth boundary tests override it.",
            "rows": "Cover the full product of three Boolean inputs.",
            "roots": "Hold the issued search cut fixed across the archived regression and its repair.",
            "attempts": "Allow an initial proposal and one revision.",
            "native_work": "Use the pinned learner's default work reservation.",
            "native_cells": "Use the pinned learner's default cell reservation.",
            "audit_steps": "Hold the scalar audit reservation fixed for the credit and budget-stop twins.",
            "deadline": "Retain the earlier fixture's per-invocation deadline for the delivery controls.",
        }
        entries = {key: {"value": value, "unit": key, "basis": "regression fixture",
                         "reason": reasons[key], "evidence": "test_language_revise.py and learn::Limits::default"}
                   for key, value in caps.items()}
        ports = [{"name": "x", "domain": INT}, {"name": "y", "domain": INT}]
        data = {"schema": "zal/language-issue/1", "class_id": "scalar",
                "question": "Which expression gives the required result?", "adapter": adapter,
                "test": pin(self.write("test.json", {"schema": "zal/language-test/1",
                                                     "kind": adapter, "relation": "exact"})),
                "dev": pin(self.write("tasks.json", {"schema": "zal/language-tasks/1", "tasks": list(tasks)})),
                "sealed_commitment": sealed_commitment, "base": pin(self.write("language-base.json", base)),
                "profile": pin(self.write("profile.json", profile or {
                    "schema": "scalar-strict/1", "ports": ports, "operators": ["add", "sub", "lt", "eq", "and", "or", "not"],
                    "literals": base["literals"], "theory": "steps-over-integers"})),
                "credit": pin(self.write("credit.json", {"schema": "zal/language-credit/1",
                                                        "policy": "contextual-single-call/1"})),
                "limits": pin(self.write("limits.json", entries)),
                "arms": pin(self.write("arms.json", {"schema": "zal/language-arms/1", "feedback": "full",
                                                    "seed": "trial", "slots": []})),
                "tools": []}
        if NATIVE and tasks and adapter == "learn":
            target = self.root / "zeno-fcis"
            os.link(NATIVE, target)
            data["tools"] = [pin(target)]
        return self.write("issue.json", data)

    def open(self, issue):
        plan = self.shell("plan", "--issue", issue)
        self.shell("open", "--issue", issue, "--plan-sha256", plan["plan_sha256"],
                   "--session", self.session)
        return plan

    def candidate(self, value, rev=0, ident="first", code=0):
        return self.shell("candidate", "--session", self.session, "--revision", rev,
                          "--id", ident, "--file", self.write("candidate.json", value), code=code)

    def test_freeze_retries_stale_and_sealed_canary(self):
        canary = self.write("private.json", {"canary": "unique-sealed-family-48758"})
        nonce = "ab" * 32
        commitment = hashlib.sha256(raw([nonce, pin(canary)["sha256"]])).hexdigest()
        issue = self.issue(sealed_commitment=commitment)
        plan = self.open(issue)
        self.assertEqual(plan, self.shell("plan", "--issue", issue))
        packet = self.shell("packet", "--session", self.session, "--revision", 0)
        self.assertEqual(packet["revision"], 0)
        self.assertEqual(packet["public_question"], json.loads(issue.read_bytes())["question"])
        first = self.candidate(language([TRIPLE]))
        self.assertEqual(first, self.candidate(language([TRIPLE])))
        self.assertEqual(self.candidate(language(), ident="other", code=2)["status"], "stale")
        self.assertEqual(self.candidate(language(), code=2)["status"], "conflict")
        self.shell("seal", "--session", self.session, "--revision", 1)
        status = self.shell("status", "--session", self.session)
        output = raw([plan, packet, first, status])
        self.assertNotIn(b"unique-sealed-family", output)
        self.assertNotIn(b"private.json", output)
        self.assertNotIn(b"private.json", raw(first["opened_inputs"]))
        self.assertEqual(status["revision"], 2)
        self.assertEqual(self.candidate(language(), rev=2, ident="other", code=2)["status"], "sealed")

    def test_unreadable_event_cannot_replace_saved_state(self):
        from language_io import JSON_DEPTH
        from language_revise import commit_state, state_at
        from problem_language import Refusal
        self.open(self.issue())
        path = self.session / "state.json"
        before = path.read_bytes()
        oversized = "leaf"
        for _ in range(JSON_DEPTH):
            oversized = {"children": [oversized]}
        with self.assertRaisesRegex(Refusal, "JSON depth ceiling"):
            commit_state(self.session, state_at(self.session), {"detail": oversized})
        self.assertEqual(path.read_bytes(), before)
        wrong_parent = state_at(self.session)
        wrong_parent["head"] = "0" * 64
        with self.assertRaisesRegex(Refusal, "event binding differs"):
            commit_state(self.session, wrong_parent, {"status": "sealed"})
        self.assertEqual(path.read_bytes(), before)
        self.assertEqual(self.shell("status", "--session", self.session)["revision"], 0)

    def test_legacy_numeric_shell_counts_keep_their_event_hash(self):
        from problem_language import MAX_SURFACE
        self.open(self.issue())
        path = self.session / "state.json"
        state = json.loads(path.read_bytes())
        # Previously the writer hashed integer keys in numeric order. JSON reads them as strings.
        shells = {n: {"examined": 1, "fits": 0} for n in range(1, MAX_SURFACE + 1)}
        row = {"task": "empty", "status": "certified-empty", "shells": shells}
        event = {"parent_event_hash": state["head"], "prior_revision": 0, "frontier": [row],
                 "result": {"status": "certified-empty", "tasks": [row], "feedback": [row]}}
        state.update(events=[event], revision=1, head=hashlib.sha256(raw(event)).hexdigest())
        path.write_bytes(raw(state))
        self.assertEqual(self.shell("status", "--session", self.session)["revision"], 1)
        self.shell("seal", "--session", self.session, "--revision", 1)
        self.assertEqual(self.shell("status", "--session", self.session)["revision"], 2)
        saved = json.loads(path.read_bytes())
        self.assertEqual(saved["events"][1]["parent_event_hash"], state["head"])
        saved["events"][0]["frontier"][0]["shells"]["1"]["fits"] = 1
        path.write_bytes(raw(saved))
        self.assertEqual(self.shell("status", "--session", self.session, code=2)["status"], "different-problem")

    def test_changed_pins_duplicate_json_and_unreasoned_bounds(self):
        issue = self.issue()
        plan = self.shell("plan", "--issue", issue)
        (self.root / "test.json").write_bytes(b"{}")
        self.assertEqual(self.shell("open", "--issue", issue, "--plan-sha256", plan["plan_sha256"],
                                    "--session", self.session, code=2)["status"], "different-problem")
        for bound, reason in ((True, "reason"), (-1, "reason"), (1, "")):
            self.issue()
            limits = self.root / "limits.json"
            data = json.loads(limits.read_bytes())
            data["rows"].update(value=bound, reason=reason)
            self.write(limits.name, data)
            doc = json.loads(issue.read_bytes())
            doc["limits"] = pin(limits)
            self.write(issue.name, doc)
            self.assertEqual(self.shell("plan", "--issue", issue, code=2)["status"], "malformed")
        issue.write_bytes(b'{"schema":"x","schema":"y"}')
        self.assertEqual(self.shell("plan", "--issue", issue, code=2)["status"], "malformed")

    def test_admission_checks_nested_capabilities_and_wrong_theory(self):
        issue = self.issue()
        self.open(issue)
        evil = definition("wrapper", ["add", A, ["oracle", A]])
        self.assertEqual(self.candidate(language([evil]), code=2)["status"], "policy-refused")
        disguised = definition("wrapper", ["add", A, ["Int", True]])
        self.assertEqual(self.candidate(language([disguised]), rev=1, ident="bad", code=2)["status"],
                         "policy-refused")
        data = json.loads(issue.read_bytes())
        profile = self.root / "profile.json"
        changed = json.loads(profile.read_bytes())
        changed["theory"] = "mathematical-reassociation"
        self.write(profile.name, changed)
        data["profile"] = pin(profile)
        self.write(issue.name, data)
        self.assertEqual(self.shell("plan", "--issue", issue, code=2)["status"], "outside-profile")

    def test_a_valid_but_changed_arm_order_refuses_an_old_session(self):
        issue = self.issue()
        self.open(issue)
        arms = self.root / "arms.json"
        data = json.loads(arms.read_bytes())
        data["slots"] = ["f1", "f0"]
        self.write(arms.name, data)
        doc = json.loads(issue.read_bytes())
        doc["arms"] = pin(arms)
        self.write(issue.name, doc)
        self.assertEqual(self.shell("plan", "--issue", issue)["status"], "planned")
        refused = self.shell("status", "--session", self.session, code=2)
        self.assertEqual(refused["status"], "different-problem")
        self.assertIn("frozen plan", refused["reason"])

    def test_proposer_cannot_supply_a_test_digest(self):
        self.open(self.issue())
        injected = {**language(), "test_sha256": "0" * 64}
        rejected = self.candidate(injected, code=2)
        self.assertEqual(rejected["status"], "malformed")
        self.assertIn("unexpected fields", rejected["reason"])

    def test_derived_reading_and_unchanged_test(self):
        plan = self.open(self.issue())
        result = self.candidate(language([TRIPLE]))
        self.assertEqual(result["test_key"], plan["test_key"])
        review = self.shell("render", "--session", self.session, "--language", result["language_key"],
                            "--rung", "precise")
        self.assertIn("plus", review["definitions"][0]["reading"])
        self.assertEqual(review["definitions"][0]["guards"], [])
        self.assertEqual(len(review["definitions"][0]["round_trips"]), 7)

    def test_refused_proposals_have_no_checked_reading(self):
        self.open(self.issue())
        successor = definition("successor", ["add", A, ["Int", "1"]])
        for revision, (word, reason) in enumerate(((successor, "unissued literal"),
                                                   ({**TRIPLE, "id": "plus"}, "reserved"))):
            with self.subTest(word=word["id"]):
                proposal = language([word])
                refused = self.candidate(proposal, rev=revision, ident=word["id"], code=2)
                self.assertEqual(refused["status"], "policy-refused")
                self.assertIn(reason, refused["reason"])
                review = self.shell("render", "--session", self.session, "--language",
                                    hashlib.sha256(raw(proposal)).hexdigest(), "--rung", "precise", code=2)
                self.assertEqual(review["status"], "policy-refused")
                self.assertEqual(review.get("typed_admission"), "policy-refused")
                self.assertEqual(review.get("reading_status"), "not-run")
                self.assertNotIn("definitions", review)

    @unittest.skipUnless(NATIVE, "set PLG_NATIVE to the built CLI")
    def test_reserved_attempt_id_leaves_session_usable(self):
        self.open(self.issue([self.triple_task()]))
        state = (self.session / "state.json").read_bytes()
        for _ in range(2):  # Initial request and identical retry.
            refused = self.candidate(language([TRIPLE]), ident="base", code=2)
            self.assertEqual((refused["status"], refused["reason"]),
                             ("policy-refused", "reserved attempt ID: base"))
            self.assertEqual((self.session / "state.json").read_bytes(), state)
            self.assertEqual(list((self.session / "blobs").iterdir()), [])
        self.assertEqual(self.candidate(language([TRIPLE]))["status"], "found")

    @unittest.skipUnless(NATIVE, "set PLG_NATIVE to the built CLI")
    def test_native_reserved_input_is_refused_during_plan(self):
        task = self.triple_task()
        task["ports"][0]["name"] = "ordinary"
        profile = {"schema": "scalar-strict/1", "ports": task["ports"], "operators": ["add"],
                   "literals": [], "theory": "steps-over-integers"}
        issue = self.issue([task], profile=profile)
        self.open(issue)
        for name in ("min", "max", "abs", "plus", "if", "out0"):
            with self.subTest(name=name):
                task["ports"][0]["name"] = name
                self.repin(issue, "profile", profile)
                self.repin(issue, "dev", {"schema": "zal/language-tasks/1", "tasks": [task]})
                refused = self.shell("plan", "--issue", issue, code=2)
                self.assertEqual(refused["status"], "outside-profile")
                self.assertIn(name, refused["reason"])
        for name in ("out00", "outlet", "div_floor"):
            with self.subTest(accepted=name):
                task["ports"][0]["name"] = name
                self.repin(issue, "profile", profile)
                self.repin(issue, "dev", {"schema": "zal/language-tasks/1", "tasks": [task]})
                self.session = self.root / name
                self.open(issue)

    def test_native_names_on_taskless_plan(self):
        issue = self.issue()
        profile = json.loads((self.root / "profile.json").read_bytes())
        for name in ("plus", "if", "out0", "out00", "outlet", "div_floor"):
            with self.subTest(name=name):
                profile["ports"][0]["name"] = name
                self.repin(issue, "profile", profile)
                if name in ("plus", "if", "out0"):
                    reply = self.shell("plan", "--issue", issue, code=2)
                    self.assertEqual(reply["status"], "outside-profile")
                    self.assertIn(name, reply["reason"])
                else:
                    self.assertEqual(self.shell("plan", "--issue", issue)["status"], "planned")

    @unittest.skipUnless(NATIVE, "set PLG_NATIVE to the built CLI")
    def test_native_preflight_requires_the_zero_work_boundary(self):
        from language_learn import Native
        from language_revise import dispatch, parser
        from problem_language import Refusal
        issue = self.issue([self.triple_task()])
        args = parser().parse_args(["plan", "--issue", str(issue)])
        run = Native.run
        for changed in ("reason", "cells"):
            with self.subTest(changed=changed):
                def changed_delivery(native, *args):
                    code, report = run(native, *args)
                    self.assertEqual((code, report["detail"]["reason"]), (2, "learn-work-budget"))
                    if changed == "reason":
                        report["detail"]["reason"] = "interrupted"
                    else:
                        report["detail"]["usage"]["cells"] = 1
                    return code, report
                with patch.object(Native, "run", changed_delivery), self.assertRaises(Refusal) as refused:
                    dispatch(args)
                self.assertEqual(refused.exception.status,
                                 "stopped" if changed == "reason" else "trusted-disagreement")

    @unittest.skipUnless(NATIVE, "set PLG_NATIVE to the built CLI")
    def test_printed_scalar_body_refusal_allows_fresh_submission(self):
        bit = {"kind": "Bool"}
        task = self.one_port_task("echo", bit, bit, bit, bit, [["Input", 0]])
        base = language(size=2, operators=["not"], start="Bool")
        profile = {"schema": "scalar-strict/1", "ports": task["ports"], "operators": ["not"],
                   "literals": [], "theory": "steps-over-integers"}
        issue = self.issue([task], base, profile)
        # Adjacent cases from the native parser boundary at this revision.
        body = A
        for _ in range(47):
            body = ["not", body]
        self.limits(issue, "The printed nested-negation boundary requires room for the input and 48 unary nodes.", body_nodes=49, expanded_depth=49)
        self.open(issue)
        def proposal(expr):
            return {**base, "definitions": [definition("negations", expr, ["Bool"], "Bool")]}
        refused = self.candidate(proposal(["not", body]), code=2)
        self.assertEqual(refused["status"], "outside-profile")
        self.assertIn("expression-too-deeply-nested", refused["reason"])
        self.assertFalse((self.session / "runs/first/echo").exists())
        status = self.shell("status", "--session", self.session)
        self.assertEqual((status["status"], status["pending"]), ("development", None))
        self.assertEqual(self.candidate(proposal(body), rev=status["revision"], ident="fresh")["status"], "found")

    def refused_packet(self, mode, typed):
        bit = {"kind": "Bool"}
        task = self.one_port_task("echo", bit, bit, bit, bit, [["Input", 0]])
        base = language(size=2, operators=["not"], start="Bool")
        issue = self.issue([task], base, {"schema": base["profile"], "ports": task["ports"],
                               "operators": ["not"], "literals": [], "theory": "steps-over-integers"})
        self.limits(issue, "The printed nested-negation boundary requires room for the input and 48 unary nodes.", body_nodes=49, expanded_depth=49)
        self.repin(issue, "arms", {**json.loads((self.root / "arms.json").read_bytes()), "feedback": mode})
        self.open(issue)
        accepted = definition("identity", A, ["Bool"], "Bool")
        self.candidate({**base, "definitions": [accepted]})
        prior = self.shell("packet", "--session", self.session, "--revision", 1)["feedback"]
        self.assertEqual(prior[0]["status"] if mode == "full" else prior[0], "found")
        body = A
        for _ in range(48):
            body = ["not", body]
        refused = {**base, "definitions": [{**accepted, "id": "if"} if typed else {**accepted, "body": body}]}
        reply = self.candidate(refused, rev=1, ident="blocked", code=2)
        self.assertEqual(reply["status"], "policy-refused" if typed else "outside-profile")
        packet = self.shell("packet", "--session", self.session, "--revision", 2)
        feedback = packet["feedback"]
        if mode == "full":
            self.assertEqual([(r["task"], r["status"]) for r in feedback], [("echo", "not-run")])
            self.assertTrue(prior[0]["confirmed"])
            self.assertEqual(feedback[0]["confirmed"], prior[0]["confirmed"])
            self.assertEqual(reply["tasks"][0]["status"], "not-run")
        else:
            self.assertEqual(feedback, ["not-run"])
        self.assertEqual(reply["feedback"], feedback)
        committed = json.loads((self.session / "state.json").read_bytes())["events"][-1]
        self.assertEqual(committed["result"]["feedback"], feedback)
        self.assertEqual(self.candidate(refused, rev=1, ident="blocked", code=2), reply)
        view = self.shell("render", "--session", self.session, "--language",
                          hashlib.sha256(raw(refused)).hexdigest(), "--rung", "plain", code=2)
        self.assertEqual(view["adapter_outcomes"][-1]["tasks"][0]["status"], "not-run")
        self.assertEqual(view["reading_status"], "not-run" if typed else "finite-checked")
        if typed:
            # An older refusal kept the previous feedback, with no attached row digest.
            from language_revise import key
            state_path = self.session / "state.json"
            state = json.loads(state_path.read_bytes())
            event = state["events"][-1]
            event.pop("results_key")
            event["result"].pop("feedback")
            state["feedback"] = prior
            state["head"] = key(event)
            state_path.write_bytes(raw(state))
            legacy = self.shell("packet", "--session", self.session, "--revision", 2)
            self.assertEqual(legacy["feedback"], feedback)


    @unittest.skipUnless(NATIVE, "set PLG_NATIVE to the built CLI")
    def test_scalar_preflight_packet_keeps_labels_and_resets_verdict(self):
        self.refused_packet("full", False)

    @unittest.skipUnless(NATIVE, "set PLG_NATIVE to the built CLI")
    def test_scalar_admission_packet_keeps_labels_and_resets_verdict(self):
        self.refused_packet("full", True)

    @unittest.skipUnless(NATIVE, "set PLG_NATIVE to the built CLI")
    def test_scalar_preflight_verdict_packet_marks_not_run(self):
        self.refused_packet("verdict", False)

    @unittest.skipUnless(NATIVE, "set PLG_NATIVE to the built CLI")
    def test_full_feedback_deep_witness_survives_retry_and_render(self):
        from problem_language import term_depth, term_size
        one, zero = ["Int", "1"], ["Int", "0"]
        task = self.one_port_task("plus_two", INT, {"kind": "Int", "min": "0", "max": "1"},
                                  {**INT, "max": 3}, {"kind": "Int", "min": "0", "max": "3"},
                                  [["Input", 0], ["Int", "2"], ["Add", 0, 1]])
        base = language(size=3, operators=[])
        issue = self.issue([task], base, {"schema": base["profile"], "ports": task["ports"],
                           "operators": ["add"], "literals": [zero, one], "theory": "steps-over-integers"})
        body = ["add", A, one]
        for _ in range(60):  # The review's 245-node expansion with two calls.
            body = ["add", body, zero]
        self.limits(issue, "Two nested copies of the issued increment produce this 245-node, depth-123 witness.", body_nodes=term_size(body), expanded_nodes=245, expanded_depth=123)
        self.open(issue)
        proposal = {**base, "definitions": [definition("inc", body)]}
        first = self.candidate(proposal)
        witness, = first["tasks"]
        self.assertEqual((first["status"], witness["surface"], term_size(witness["expanded"]),
                          term_depth(witness["expanded"])), ("found", ["call", "inc", ["call", "inc", X]], 245, 123))
        status = self.shell("status", "--session", self.session)
        self.assertEqual((status["status"], status["pending"]), ("development", None))
        packet = self.shell("packet", "--session", self.session, "--revision", 1)
        self.assertEqual((packet["remaining"], packet["feedback"]), (1, first["feedback"]))
        saved = (self.session / "state.json").read_bytes()
        self.assertNotIn(b'"expanded":', saved)
        self.assertEqual(self.candidate(proposal), first)
        render_args = ("render", "--session", self.session, "--language", first["language_key"], "--rung", "plain")
        view = self.shell(*render_args)
        self.assertEqual(view["adapter_outcomes"][0]["tasks"][0]["candidate_sha256"], witness["candidate_sha256"])
        self.assertEqual(view["definitions"][0]["carrier"]["qualified_calls"][0]["outside_port_carrier"], [[2]])

        evidence = self.session / "runs/first/results.json"
        original = evidence.read_bytes()
        evidence.write_bytes(raw([{**witness, "rank": 0}]))
        self.assertEqual(self.candidate(proposal, code=2)["status"], "different-problem")
        self.assertEqual(self.shell(*render_args, code=2)["status"], "different-problem")
        self.assertEqual((self.session / "state.json").read_bytes(), saved)
        evidence.write_bytes(original)
        # Pre-fix sessions bound both the rows and the full public reply in the event chain.
        legacy = json.loads(saved)
        event, = legacy["events"]
        event["result"] = first
        legacy["head"] = hashlib.sha256(raw(event)).hexdigest()
        (self.session / "state.json").write_bytes(raw(legacy))
        self.assertEqual(self.candidate(proposal), first)
        fresh = self.candidate({**base, "definitions": [definition("inc", ["add", A, one])]}, rev=1, ident="fresh")
        self.assertEqual((fresh["status"], fresh["revision"]), ("found", 2))

    @unittest.skipUnless(NATIVE, "set PLG_NATIVE to the built CLI")
    def test_native_transport_stop_at_max_depth_leaves_session_open(self):
        from problem_language import MAX_EXPANDED_DEPTH, term_depth, term_size
        bit = {"kind": "Bool"}
        task = self.one_port_task("is_zero", INT, {"kind": "Int", "min": "0", "max": "1"},
                                  bit, bit, [["Input", 0], ["Int", "0"], ["Eq", 0, 1]])
        zero, one, two = (["Int", str(i)] for i in range(3))
        base = language(size=4, operators=[], start="Bool")
        issue = self.issue([task], base, {"schema": base["profile"], "ports": task["ports"],
                           "operators": ["add", "eq"], "literals": [zero, one, two], "theory": "steps-over-integers"})
        # Split the path of depth 128 between three calls to separately printable words.
        step, remainder = divmod(MAX_EXPANDED_DEPTH - 1, 3)
        def additions(body, count):
            for _ in range(count):
                body = ["add", body, zero]
            return body
        inc = definition("inc", additions(["add", A, one], step - 1))
        predicate = definition("is_two", ["eq", additions(A, step + remainder - 1), two], result="Bool")
        self.limits(issue, "The three words divide a path reaching the native maximum depth.", body_nodes=term_size(predicate["body"]), expanded_depth=MAX_EXPANDED_DEPTH)
        self.open(issue)
        proposal = {**base, "definitions": [inc, predicate]}
        from problem_language import expand
        surface = ["call", "is_two", ["call", "inc", ["call", "inc", X]]]
        core = expand(surface, proposal, 2 * MAX_EXPANDED_DEPTH - 1, MAX_EXPANDED_DEPTH)
        self.assertEqual((term_depth(core), term_size(core)), (MAX_EXPANDED_DEPTH, 2 * MAX_EXPANDED_DEPTH - 1))
        reply = self.candidate(proposal, code=2)
        row, = reply["tasks"]
        self.assertEqual((reply["status"], row["reason"]), ("stopped", "contained-result-json"))
        self.assertEqual(self.candidate(proposal, code=2), reply)
        small = {**base, "definitions": [definition("is_zero", ["eq", A, zero], result="Bool")]}
        self.assertEqual(self.candidate(small, rev=1, ident="fresh")["status"], "found")

    @unittest.skipUnless(NATIVE, "set PLG_NATIVE to the built CLI")
    def test_replayed_task_and_twelve_empty_shells_survive_state_round_trip(self):
        from problem_language import MAX_SURFACE
        bit = {"kind": "Bool"}
        echo = self.one_port_task("echo", bit, bit, bit, bit, [["Input", 0]])
        original = self.root / "echo.zcve"
        (self.root / "original.zcve").rename(original)
        echo["adapter"]["original"] = pin(original)
        always = self.one_port_task("always_true", bit, bit, bit, bit, [["Input", 0], ["Eq", 0, 0]])
        base = language(size=MAX_SURFACE, operators=["not"], start="Bool")
        self.open(self.issue([echo, always], base, {"schema": base["profile"], "ports": echo["ports"],
                             "operators": ["not"], "literals": [], "theory": "steps-over-integers"}))
        result = self.candidate(base, code=1)
        self.assertEqual([r["status"] for r in result["tasks"]], ["found", "certified-empty"])
        self.assertEqual(set(result["tasks"][1]["shells"]), {str(i) for i in range(1, MAX_SURFACE + 1)})
        self.assertEqual(self.candidate(base, code=1), result)
        state = json.loads((self.session / "state.json").read_bytes())
        self.assertEqual(hashlib.sha256(raw(state["feedback"])).hexdigest(), state["events"][0]["feedback_hash"])
        self.assertEqual(self.shell("packet", "--session", self.session, "--revision", 1)["remaining"], 1)

    def joint_case(self, source, request_name, port_names, tweak=None):
        for path in source.iterdir():
            if path.is_file():
                (self.root / path.name).write_bytes(path.read_bytes())
        request = json.loads((self.root / request_name).read_bytes())
        if tweak:
            tweak(request)
        template = self.write(request_name, request)
        holes = {hole: [{"kind": "Int", "path": ["x", "variables", name]} for name in port_names]
                 for hole in request["decoder"]["menus"]}
        bindings = self.write("holes.json", {"schema": "zal/language-hole-ports/1", "holes": holes})
        dependencies = [request["base"]["path"], *set(request["values"].values())]
        base = json.loads((self.root / request["base"]["path"]).read_bytes())
        dependencies.extend(base[role]["path"] for role in ("source", "target"))
        ports = [{"name": f"v{i}", "domain": INT} for i in range(len(port_names))]
        test = self.write("joint-test.json", {"schema": "zal/language-test/1", "kind": "joint", "relation": "exact"})
        task = {"id": "joint_case", "family": "fixture", "lineage": {"template_id": "joint"},
                "domain": [INT] * len(ports), "ports": ports, "output": INT, "test": pin(test),
                "adapter": {"kind": "joint", "request_template": pin(template), "hole_ports": pin(bindings),
                            "dependencies": [pin(self.root / f) for f in sorted(set(dependencies))]}}
        profile = {"schema": "scalar-strict/1", "ports": ports, "operators": ["add"],
                   "literals": [], "theory": "steps-over-integers"}
        return task, profile

    def test_joint_checker_uses_submitted_body_and_issued_ports(self):
        import language_joint as producer
        import language_revise as revise
        from test_shift_joint import STAY
        base = language(size=3, operators=[])
        one = ["Int", "1"]
        def six(request):
            request["fold_allowance"] = {"value": 6, "reason": "Two ports plus four ordered binary calls = 6."}
            request["card_allowance"] = {"value": 12, "reason": "Six choices times two images = 12."}
        task, profile = self.joint_case(STAY, "positive.json", ["p", "c"], six)
        for entry in task["ports"]:
            entry["domain"] = {**INT, "max": 3}
        task["domain"] = [p["domain"] for p in task["ports"]]
        profile.update(operators=["add", "sub"], literals=[one])
        issue = self.issue([task], base, profile, adapter="joint")
        self.limits(issue, "The two inclusive 0..3 ports have 4 times 4 assignments.", rows=16)
        self.open(issue)
        word = definition("subtract_ports", ["sub", A, B], ("Int", "Int"))
        model = {**base, "definitions": [word]}
        original = producer.expand
        def changed(node, language, *args):
            language["definitions"][0]["body"] = ["sub", B, A]
            return original(node, language, *args)
        with patch.object(producer, "expand", changed):
            answer = revise.submit(self.session, revise.state_at(self.session), revise.load_issue(issue),
                                   0, "changed", raw(model))
        self.assertEqual(answer["status"], "trusted-disagreement")
        self.assertIn("syntax", answer["reason"])

    def test_joint_checker_rejects_reordered_equal_range_paths(self):
        import language_revise as revise
        from test_shift_joint import STAY
        task, profile = self.joint_case(STAY, "positive.json", ["p", "c"])
        for p in task["ports"]:
            p["domain"] = {**INT, "max": 3}
        task["domain"] = [p["domain"] for p in task["ports"]]
        issue = self.issue([task], language(size=1), profile, adapter="joint")
        self.limits(issue, "The two inclusive 0..3 ports have 4 times 4 assignments.", rows=16)
        original = revise.read_task
        def reordered(*args):
            request, ports, content, holes = original(*args)
            for key in ports:
                ports[key].reverse()
                holes[key].reverse()
            return request, ports, content, holes
        with patch.object(revise, "read_task", reordered):
            context = revise.load_issue(issue)
            result = revise.open_session(context, self.session, context["plan"]["plan_sha256"])
        self.assertEqual(result["status"], "trusted-disagreement")
        self.assertIn("port binding", result["reason"])

    def test_joint_issued_roles_and_lowering_on_readback(self):
        from test_shift_joint import STAY
        task, profile = self.joint_case(STAY, "positive.json", ["p"])
        base = language(size=2)
        self.open(self.issue([task], base, profile, adapter="joint"))
        answer = self.candidate(base)
        run = self.session / "runs/first/joint_case"
        value = run / "inputs/replay-held-out.json"
        saved = value.read_bytes()
        value.write_bytes((run / "inputs/held-out.json").read_bytes())
        for command in (("candidate", "--id", "first", "--revision", 0, "--file", self.root / "candidate.json"),
                        ("packet", "--revision", 1),
                        ("render", "--language", answer["language_key"], "--rung", "plain")):
            refused = self.shell(*command, "--session", self.session, code=3)
            self.assertEqual(refused["status"], "trusted-disagreement")
            self.assertIn("joint dependency differs from issue", refused["reason"])
        value.write_bytes(saved)
        (run / "lowering.json").rename(run / "held-map")
        self.assertEqual(self.shell("packet", "--session", self.session, "--revision", 1, code=2)["status"], "open")

    @unittest.skipUnless(NATIVE, "set PLG_NATIVE to the built CLI")
    def test_scalar_current_candidate_and_receipt(self):
        task = self.triple_task()
        self.open(self.issue([task]))
        proposal = language([TRIPLE])
        answer = self.candidate(proposal)
        run = self.session / "runs/first/triple_plus/qualification"
        program = run / "candidate.zcve"
        original = program.read_bytes()
        abi = json.loads((self.root / "program.json").read_bytes())
        source = self.write("wrong.json", {**abi, "nodes": [["Input", 0]], "roots": [0]})
        subprocess.run([NATIVE, "loop", "encode", "--program", source, "--out", self.root / "wrong"], check=True,
                       capture_output=True)
        program.write_bytes((self.root / "wrong").read_bytes())
        self.assertEqual(self.candidate(proposal, code=3)["status"], "trusted-disagreement")
        program.rename(run / "held")
        self.assertEqual(self.shell("render", "--language", answer["language_key"], "--rung", "plain",
                                   "--session", self.session, code=2)["status"], "open")
        program.write_bytes(original)
        self.assertEqual(self.candidate(proposal), answer)
        (run / "original.zcve.receipt.json").write_bytes(b"{}")
        self.assertEqual(self.shell("packet", "--revision", 1, "--session", self.session, code=3)["status"],
                         "trusted-disagreement")

    def test_undefined_integer_on_all_success_carrier(self):
        import ladder
        import problem_language as pl
        parse = ladder.parse
        def changed(text, rung, ctx):
            if text == ctx.data["formula"]:
                text = "forall t in T: out(t) = (arg0(t) + (2 * #{s in T: not D(s)}))"
            return parse(text, rung, ctx)
        with patch.object(ladder, "parse", changed):
            with self.assertRaisesRegex(pl.Refusal, "reading disagreement"):
                pl.definition_review(definition("identity", A), [(0,), (1,)])

    def test_joint_checker_requires_last_issued_shell(self):
        import language_joint as producer
        import language_revise as revise
        from test_shift_joint import STAY
        task, profile = self.joint_case(STAY, "positive.json", ["p"])
        base = language(size=2)
        issue = self.issue([task], base, profile, adapter="joint")
        self.open(issue)
        with patch.object(producer, "terms", return_value=iter([X])):
            answer = revise.submit(self.session, revise.state_at(self.session), revise.load_issue(issue),
                                   0, "short", raw(language([definition("identity", A)], size=2)))
        self.assertEqual(answer["status"], "trusted-disagreement")
        self.assertIn("menu", answer["reason"])

    def test_private_refusal_saves_ordered_prefix(self):
        import language_confirmation as confirm
        import language_revise as revise
        from test_shift_joint import STAY
        task, profile = self.joint_case(STAY, "positive.json", ["p"])
        opening, _ = self.private_opening(task)
        manifest = json.loads((self.root / "private-tasks.json").read_bytes())
        req = json.loads((self.root / "positive.json").read_bytes())
        req["card_allowance"] = {"value": 1, "reason": "One card is one below the two uniform probes."}
        manifest["tasks"][1]["adapter"]["request_template"] = pin(self.write("short.json", req))
        doc = json.loads(opening.read_bytes())
        doc["manifest"] = pin(self.write("private-tasks.json", manifest))
        self.write(opening.name, doc)
        base = language(size=1)
        issue = self.issue([], base, profile, revise.key([doc["nonce"], doc["manifest"]["sha256"]]), "joint")
        out = self.root / "confirmation"
        with self.assertRaises(revise.Refusal):
            confirm.score_frozen(revise.load_issue(issue), opening, dict.fromkeys(confirm.ARMS, base), out)
        path = out / "base/results.json"
        self.assertTrue(path.exists(), "completed private arm prefix missing")
        rows = json.loads(path.read_bytes())
        self.assertEqual([r["status"] for r in rows], ["found", "outside-profile"])
        self.assertEqual(len(rows[0]["replays"]), 4)

    def test_unavailable_issue_keeps_committed_phase(self):
        from test_shift_joint import STAY
        def short(request):
            request["card_allowance"] = {"value": 1, "reason": "One below two uniform probes."}
        task, profile = self.joint_case(STAY, "positive.json", ["p"], short)
        issue = self.issue([task], language(size=1), profile, adapter="joint")
        plan = self.shell("plan", "--issue", issue)
        opening = self.shell("open", "--issue", issue, "--plan-sha256", plan["plan_sha256"],
                             "--session", self.session, code=2)
        issue.rename(self.root / "held")
        for cmd in (("status",), ("packet", "--revision", 0), ("render", "--rung", "plain", "--language", "0"*64),
                    ("candidate", "--revision", 0, "--id", "fresh", "--file", issue),
                    ("search", "--revision", 0, "--experimental", "--proposer", "symbolic"), ("seal", "--revision", 0)):
            r = self.shell(*cmd, "--session", self.session, code=2)
            self.assertEqual((r["status"], r.get("revision"), r["reason"]), ("incomplete", 0, opening["reason"]))
            self.assertIn("context", r)
            self.assertNotIn("outcome", r)

    def test_binary_allowances_explain_issued_values(self):
        class Captured(Exception):
            pass
        with patch.object(self, "open", side_effect=Captured), self.assertRaises(Captured):
            self.test_binary_surface_is_bound_to_the_replayed_joint_card()
        req = json.loads((self.root / "positive.json").read_bytes())
        for name in ("fold_allowance", "replay_allowance", "card_allowance", "budget_work", "replay_budget_work"):
            self.assertIn(str(req[name]["value"]), req[name]["reason"], name)

    @unittest.skipUnless(NATIVE, "set PLG_NATIVE to the built CLI")
    def test_lowerer_accounting_cannot_corroborate_its_own_credit(self):
        import language_learn
        import language_revise as revise
        task = self.triple_task()
        issue = self.issue([task])
        self.trial_credit(issue)
        self.open(issue)
        learns = language_learn.learns
        def undercharge(*args, **kwargs):
            row = learns(*args, **kwargs)
            if row["status"] == "found":
                row["native_work"] -= 1
            return row
        with patch.object(language_learn, "learns", undercharge):
            result = revise.submit(self.session, revise.state_at(self.session), revise.load_issue(issue),
                                   0, "undercharged", raw(language([TRIPLE])))
        self.assertEqual(result["status"], "trusted-disagreement")
        self.assertIn("margin", result["reason"])

    def test_archive_lowering_is_checked_against_private_issue(self):
        issue, opening, out = self.joint_comparison(True)
        archive = out.rename(self.root / "moved")
        receipt = archive / "receipt.json"
        doc = json.loads(receipt.read_bytes())
        rel = "generated/second/lowering.json"
        path = archive / rel
        lowering = json.loads(path.read_bytes())
        lowering["menus"]["d"][0]["core"] = ["port", 1]
        path.write_bytes(raw(lowering))
        doc["files"][rel] = pin(path)["sha256"]
        receipt.write_bytes(raw(doc))
        reply = self.shell("replay", "--receipt", receipt, "--issue", issue, "--private", opening,
                           "--out", self.root / "checked", code=3)
        self.assertIn("syntax", reply["reason"])

    def test_legacy_scalar_receipt_requires_registered_scorer(self):
        import language_revise as revise
        issue = self.issue([])
        context = revise.load_issue(issue)
        archive = self.root / "historical"
        archive.mkdir()
        receipt = archive / "receipt.json"
        receipt.write_bytes(raw({"schema": "zal/language-receipt/1", "issue": str(issue), "files": {},
                                 "plan_sha256": context["plan"]["plan_sha256"], "issue_sha256": pin(issue)["sha256"],
                                 "libraries": {}}))
        reply = self.shell("replay", "--receipt", receipt, "--issue", issue, "--private", self.root / "unopened",
                           "--out", self.root / "fresh", code=3)
        self.assertEqual(reply["status"], "trusted-disagreement")
        self.assertIn("registered scoring sources", reply["reason"])
        self.assertFalse((self.root / "fresh").exists())

    def test_missing_legacy_scalar_surface_is_open_before_original_identity(self):
        from language_revise import load_issue, run_rows
        from problem_language import Refusal
        # Masked v1 events retained these four fields even after qualifying.
        row = {"task": "echo", "status": "found", "rank": 1, "shells": None}
        original = self.write("original.zcve", {})
        task = {"id": "echo", "adapter": {"kind": "learn", "original": pin(original)},
                "domain": [INT], "output": INT}
        context = load_issue(self.issue([]), check_native=False)
        issued = {**task, "_issued": (self.root / "tasks.json", raw(task))}
        with self.assertRaisesRegex(Refusal, "missing qualified surface witness") as caught:
            run_rows(self.root, [row], [issued], authority=(context, language()))
        self.assertEqual(caught.exception.status, "open")

    def test_legacy_masked_retry_projects_the_checked_skipped_task(self):
        from language_revise import submission_reply
        # A v1 refusal can retain the preceding success in its masked result.
        event = {"id": "older", "frontier": [], "result": {"status": "outside-profile",
                 "reason": "declaration preflight", "feedback": ["found"]}}
        context = {"tasks": [{"id": "echo"}], "base": language()}
        result = submission_reply(self.session, event, "verdict", context)
        self.assertEqual(result["feedback"], ["not-run"])

    def test_private_checker_timeout_withholds_the_comparison(self):
        from language_revise import load_issue
        from language_verdict import check_task
        from problem_language import Stopped, Refusal
        # An independent verifier can lose a reply even after the producing
        # learner has completed. A rival search stop has different score semantics.
        task = {"id": "rival", "adapter": {"kind": "learn"}}
        context = load_issue(self.issue([]), check_native=False)
        context["comparison"] = True
        with patch("language_verdict.scalar_check", side_effect=Stopped("native invocation deadline")):
            with self.assertRaises(Refusal) as caught:
                check_task(self.root / "manifest", raw(task), raw(language()), context, self.root,
                           {"task": "rival", "status": "found"})
        self.assertEqual(caught.exception.status, "open")

    def test_two_hole_work_allocation_names_its_extra_operations(self):
        class Issued(Exception):
            pass
        with patch.object(self, "open", side_effect=Issued), self.assertRaises(Issued):
            self.test_joint_hole_checked_against_its_issued_path()
        doc = json.loads((self.root / "positive.json").read_bytes())
        for name in ("budget_work", "replay_budget_work"):
            self.assertIn(f"8 * 12 = {doc[name]['value']}", doc[name]["reason"], name)

    @unittest.skipUnless(NATIVE, "set PLG_NATIVE to the built CLI")
    def test_scalar_issuer_requires_native_equivalence_replay_and_printed_term(self):
        from language_io import Native
        from language_revise import load_issue
        from language_verdict import check_task
        from problem_language import Refusal
        task = self.triple_task()
        issue = self.issue([task])
        self.open(issue)
        model = language([TRIPLE])
        self.candidate(model)
        context = load_issue(issue, check_native=False)
        owner, issued = context["tasks"][0]["_issued"]
        run = self.session / "runs/first"
        row, = json.loads((run / "results.json").read_bytes())
        transport = Native.run
        def proposed_reply(verb):
            def changed(native, *args):
                code, report = transport(native, *args)
                if args[:2] != verb:
                    return code, report
                if verb == ("loop", "print"):
                    return code, {**report, "roots": [0]}
                return 1, {"status": "counterexample" if verb[-1] == "check" else "replay-mismatch"}
            return changed
        for verb, reason in ((("transform", "check"), "equivalence receipt"),
                             (("transform", "replay"), "original replay"),
                             (("loop", "print"), "submitted syntax")):
            with self.subTest(verb=verb), patch.object(Native, "run", proposed_reply(verb)):
                with self.assertRaisesRegex(Refusal, reason) as caught:
                    check_task(owner, issued, raw(model), context, run / task["id"], row)
                self.assertEqual(caught.exception.status, "trusted-disagreement")

    def test_checker_uses_issued_grammar_after_proposer_changes_working_cut(self):
        import language_revise as revise
        from problem_language import Refusal
        from test_shift_joint import STAY
        task, profile = self.joint_case(STAY, "positive.json", ["p"])
        base = language(size=1)
        ctx = revise.load_issue(self.issue([task], base, profile, adapter="joint"))
        # The selected word needs two nodes while this issuer supplied one.
        ctx["base"]["grammar"]["surface_nodes"] = 2
        ctx["limits"]["surface_nodes"] = 2
        model = language([definition("identity", A)], size=2)
        with self.assertRaisesRegex(Refusal, "grammar cut|issued base grammar"):
            list(revise.results(ctx, model, ctx["tasks"], self.root / "changed"))

    def test_joint_fold_binds_the_request_and_values_it_actually_judged(self):
        import language_revise as revise
        import shift_joint
        from problem_language import Refusal
        from test_shift_joint import STAY
        one = ["Int", "1"]
        def change(request):
            fields = request["decoder"]["skeleton"][1]["variables"][1]
            fields["p"] = ["sub", ["const", 1], fields["p"]]
        task, profile = self.joint_case(STAY, "positive.json", ["p"], change)
        profile.update(operators=["add", "sub"], literals=[one])
        base = language(size=2)
        model = language([definition("flip", ["sub", one, A])], size=2)
        context = revise.load_issue(self.issue([task], base, profile, adapter="joint"))
        search = shift_joint.search_path
        for component in ("request", "held_out"):
            def changed(path, **kw):
                doc = json.loads(path.read_bytes())
                if component == "request":
                    target = path
                    doc["decoder"]["menus"]["d"].pop()  # removes the only qualifying term
                    substitute = raw(doc)
                else:
                    target = path.parent / doc["values"][component]
                    # The same binding list with different bytes breaks the issuer's pin.
                    substitute = target.read_bytes() + b"\n"
                original = target.read_bytes()
                try:
                    target.write_bytes(substitute)
                    return search(path, **kw)
                finally:
                    target.write_bytes(original)
            with self.subTest(component=component), patch.object(shift_joint, "search_path", changed):
                with self.assertRaisesRegex(Refusal, "joint fold input") as caught:
                    revise.results(context, model, context["tasks"], self.root / component)
                self.assertEqual(caught.exception.status, "trusted-disagreement")

    @unittest.skipUnless(NATIVE, "set PLG_NATIVE to the built CLI")
    def test_native_judges_the_exact_scalar_candidate_bytes(self):
        from language_io import Native
        from language_revise import load_issue
        from language_verdict import check_task
        from problem_language import Refusal
        task = self.triple_task()
        issue = self.issue([task])
        self.open(issue)
        model = language([TRIPLE])
        self.candidate(model)
        context = load_issue(issue, check_native=False)
        owner, issued = context["tasks"][0]["_issued"]
        run = self.session / "runs/first"
        row, = json.loads((run / "results.json").read_bytes())
        saved = run / task["id"] / "qualification/candidate.zcve"
        good = saved.read_bytes()
        abi = json.loads((self.root / "program.json").read_bytes())
        source = self.write("wrong.json", {**abi, "nodes": [["Input", 0]], "roots": [0]})
        wrong = self.root / "wrong.zcve"
        subprocess.run([NATIVE, "loop", "encode", "--program", source, "--out", wrong], check=True,
                       capture_output=True)
        bad = wrong.read_bytes()
        saved.write_bytes(bad)
        row["candidate_sha256"] = hashlib.sha256(bad).hexdigest()
        native_run = Native.run
        def switch_working_copy(native, *args):
            try:
                saved.write_bytes(good)
                return native_run(native, *args)
            finally:
                saved.write_bytes(bad)
        with patch.object(Native, "run", switch_working_copy):
            with self.assertRaisesRegex(Refusal, "equivalence receipt"):
                check_task(owner, issued, raw(model), context, run / task["id"], row)

    def test_producer_cannot_change_an_issued_row_after_verification(self):
        from language_revise import load_issue
        from language_verdict import check_task
        context = load_issue(self.issue([]), check_native=False)
        task = {"id": "scalar", "adapter": {"kind": "learn"}}
        candidate = {"task": "scalar", "status": "unknown", "cost": {"labels": 0}}
        row = check_task(self.root / "tasks.json", raw(task), raw(language()), context, self.root, candidate)
        candidate["status"] = "found"
        candidate["cost"]["labels"] = 100
        self.assertEqual((row["status"], row["cost"]["labels"]), ("unknown", 0))

    def test_joint_judge_cannot_change_a_published_evaluation(self):
        import language_revise as revise
        import shift_joint
        from test_shift_joint import STAY
        task, profile = self.joint_case(STAY, "positive.json", ["p"])
        base = language(size=1)
        context = revise.load_issue(self.issue([task], base, profile, adapter="joint"))
        held = []
        search = shift_joint.search_path
        def capture(*args, **kw):
            result = search(*args, **kw)
            held.append(result)
            return result
        with patch.object(shift_joint, "search_path", capture):
            row, = revise.results(context, base, context["tasks"], self.root / "done")
        held[0]["evaluation"]["exists"] = False
        self.assertEqual((row["status"], row["evaluation"]["exists"]), ("found", True))

    @unittest.skipUnless(NATIVE, "set PLG_NATIVE to the built CLI")
    def test_scalar_rank_and_sizes_are_exact_claims_about_the_issued_term(self):
        import language_revise as revise
        from language_verdict import check_task
        from problem_language import Refusal
        bit = {"kind": "Bool"}
        task = self.one_port_task("echo", bit, bit, bit, bit, [["Input", 0]])
        base = language(size=1, operators=["not"], start="Bool")
        profile = {"schema": base["profile"], "ports": task["ports"], "operators": ["not"],
                   "literals": [], "theory": "steps-over-integers"}
        context = revise.load_issue(self.issue([task], base, profile))
        run = self.root / "search"
        row, = revise.results(context, base, context["tasks"], run)
        self.assertEqual(row["status"], "found")
        owner, issued = context["tasks"][0]["_issued"]
        for field, changed in (("rank", True), ("surface_size", 2), ("expanded_nodes", 2)):
            with self.subTest(field=field), self.assertRaisesRegex(Refusal, "scalar witness differs"):
                check_task(owner, issued, raw(base), context, run / task["id"], {**row, field: changed})

    def test_new_receipt_binds_resolved_scorer(self):
        issue, opening, out = self.joint_comparison(True)
        receipt = out / "receipt.json"
        data = json.loads(receipt.read_bytes())
        self.assertIn("scoring", data)
        self.assertIs(data["scoring"]["credit_enabled"], False)
        self.assertRegex(data["scoring"]["sources_sha256"], r"^[0-9a-f]{64}$")
        data["scoring"]["sources_sha256"] = "0"*64
        receipt.write_bytes(raw(data))
        result = self.shell("replay", "--receipt", receipt, "--issue", issue, "--private", opening,
                            "--out", self.root / "retry", code=3)
        self.assertIn("scor", result["reason"])

    def test_binary_surface_is_bound_to_the_replayed_joint_card(self):
        import language_joint
        import language_revise as revise
        from test_shift_joint import STAY, flat

        def configure(q):
            variables = q["decoder"]["skeleton"][1]["variables"][1]
            variables["p"] = ["sub", ["const", 1], variables["p"]]
            # Six terms on two probe images and four encoder tables.
            for field, count in (("card_allowance", 12), ("fold_allowance", 6), ("replay_allowance", 24)):
                q[field] = {"value": count, "reason": {
                    "fold_allowance": "Six syntax choices times one slice = 6.",
                    "card_allowance": "Six syntax choices times two images = 12.",
                    "replay_allowance": "Six syntax choices times four encoder tables = 24.",
                }[field]}
            for field in ("budget_work", "replay_budget_work"):
                old = q[field]
                value = old["value"] + 8 * 24
                q[field] = {"value": value, "reason": f"{old['reason']} Add 24 projection and word "
                            f"operations on each of eight rows: {old['value']} + 8 * 24 = {value}."}

        task, profile = self.joint_case(STAY, "positive.json", ["p", "c"], configure)
        task["domain"][1] = task["ports"][1]["domain"] = {**INT, "max": 3}
        one = ["Int", "1"]
        profile.update(operators=["add", "sub"], literals=[one])
        base = language(size=3, operators=[])
        issue = self.issue([task], base, profile, adapter="joint")
        self.open(issue)
        word = definition("flip_second", ["sub", ["add", one, ["sub", A, A]], B], ("Int", "Int"))
        model = {**base, "definitions": [word]}
        row, = self.candidate(model)["tasks"]
        run = self.session / "runs/first/joint_case"
        flat_rows, _ = flat(run / "language-request.json", self.root / "flat")
        ranks = [int(labels[0].split("-")[1]) for (labels, _), entry in flat_rows.items()
                 if all(v == "Found" for v in entry["verdicts"].values())]
        self.assertCountEqual(ranks, [3, 5] * 4)
        self.assertCountEqual([r["design"]["choices"]["d"].split("-")[1] for r in row["replays"]],
                              ["3", "5"] * 4)
        expand = language_joint.expand

        def reversed_actuals(node, *args):
            if node[0] == "call":
                node = [*node[:2], *reversed(node[2:])]
            return expand(node, *args)

        with patch.object(language_joint, "expand", reversed_actuals):
            reply = revise.submit(self.session, revise.state_at(self.session), revise.load_issue(issue),
                                  1, "swapped", raw(model))
        self.assertEqual(reply["status"], "trusted-disagreement")
        self.assertIn("hole d, rank 4", reply["reason"])
        self.assertFalse((self.session / "runs/swapped/joint_case/judge").exists())

    def test_joint_winner_names_the_syntax_inside_the_checked_card(self):
        import language_joint
        import language_revise as revise
        from test_shift_joint import STAY
        task, profile = self.joint_case(STAY, "positive.json", ["p"])
        one = ["Int", "1"]
        base = language(size=2)
        profile.update(operators=["add", "sub"], literals=[one])
        issue = self.issue([task], base, profile, adapter="joint")
        self.open(issue)
        search = language_joint.shift_joint.search_path
        def mislabel(path, **kwargs):
            result = search(path, **kwargs)
            menus = json.loads(path.read_bytes())["decoder"]["menus"]
            if len(menus["d"]) > 1:  # Rechecking the one-choice base has no alternative label.
                result["replays"][0]["design"]["choices"]["d"] = menus["d"][1]["text"]
            return result
        model = {**base, "definitions": [definition("flip", ["sub", one, A])]}
        with patch.object(language_joint.shift_joint, "search_path", mislabel):
            result = revise.submit(self.session, revise.state_at(self.session), revise.load_issue(issue), 0,
                                   "wrong", raw(model))
        self.assertEqual(result["status"], "trusted-disagreement")
        self.assertIn("card decoder", result["reason"])

    def test_plan_refuses_second_joint_task_missing_fold_value(self):
        from test_shift_joint import STAY
        first, profile = self.joint_case(STAY, "positive.json", ["p"])
        request = json.loads((self.root / "positive.json").read_bytes())
        del request["fold_allowance"]["value"]
        second = {**first, "id": "second", "adapter": {**first["adapter"],
                  "request_template": pin(self.write("second.json", request))}}
        issue = self.issue([first, second], language(size=2), profile, adapter="joint")
        reply = self.shell("plan", "--issue", issue, code=2)
        self.assertIn("fold allowance", reply["reason"])
        self.assertFalse(self.session.exists())

    def test_joint_pinned_names_do_not_collide_with_generated_files(self):
        from test_shift_joint import STAY
        root = self.root
        for name in ("base.json", "plan.json", "lowering.json", "language-request.json", "judge", "inputs"):
            with self.subTest(name=name):
                self.root = root / name
                self.root.mkdir()
                self.session = self.root / "session"
                task, profile = self.joint_case(STAY, "positive.json", ["p"])
                req = json.loads((self.root / "positive.json").read_bytes())
                adapter = task["adapter"]
                old = req["base"]["path"]
                new = self.root / name
                new.write_bytes((self.root / old).read_bytes())
                req["base"] = pin(new)
                adapter["dependencies"] = [pin(new) if p["path"] == old else p for p in adapter["dependencies"]]
                adapter["request_template"] = pin(self.write("positive.json", req))
                self.open(self.issue([task], language(size=2), profile, adapter="joint"))
                row, = json.loads((self.session / "runs/base/results.json").read_bytes())
                self.assertEqual((row["status"], len(row["replays"])), ("found", 4))

    def joint_comparison(self, all_win):
        import language_revise as revise
        from test_shift_joint import STAY
        def configure(request):
            fields = request["decoder"]["skeleton"][1]["variables"][1]
            fields["p"] = ["sub", ["const", 1], fields["p"]]
        task, profile = self.joint_case(STAY, "positive.json", ["p"], None if all_win else configure)
        one = ["Int", "1"]
        profile.update(operators=["add", "sub"], literals=[one])
        opening, commitment = self.private_opening(task)
        base = language(size=2)
        issue = self.issue([], base, profile, sealed_commitment=commitment, adapter="joint")
        self.open(issue)
        model = {**base, "definitions": [definition("flip", ["sub", one, A])]}
        arms = dict(base=base, generated=model, random=base, first_random=base, greedy=base)
        state = revise.state_at(self.session)
        revise.publish(self.session / "libraries.json", arms)
        state.update(phase="sealed", arms_key=revise.key(arms))
        revise.commit_state(self.session, state, {"status": "sealed", "arms": state["arms_key"]})
        out = self.root / "comparison"
        result = self.shell("confirm", "--session", self.session, "--private", opening, "--out", out, code=1)
        self.assertEqual(result["status"], "transfer-not-demonstrated")
        return issue, opening, out

    def test_joint_receipt_replays_with_relocated_cards(self):
        issue, opening, out = self.joint_comparison(False)
        # Move the entire evidence archive. Old absolute paths no longer exist.
        archive = out.rename(self.root / "moved")
        receipt = archive / "receipt.json"
        data = json.loads(receipt.read_bytes())
        replay = ("replay", "--receipt", receipt, "--private", opening, "--issue", issue)
        self.assertEqual(self.shell(*replay, "--out", self.root / "fresh")["status"], "replayed")
        entry = data["attempts"]["generated"]["second"]["replays"][0]
        original = dict(entry)
        for field, value in (("card_sha256", "0"*64), ("card", str(Path(entry["card"]).with_name("absent") / Path(entry["card"]).name))):
            with self.subTest(field=field):
                entry.update(original)
                entry[field] = value
                receipt.write_bytes(raw(data))
                self.assertEqual(self.shell(*replay, "--out", self.root / field, code=3)["status"],
                                 "trusted-disagreement")

    def test_joint_winners_compare_judge_instances(self):
        _, _, out = self.joint_comparison(True)
        receipt = json.loads((out / "receipt.json").read_bytes())
        comparison = receipt["comparison"]
        self.assertEqual(comparison["qualified_raw"], {arm: 2 for arm in receipt["attempts"]})
        for name, rival in comparison["rivals"].items():
            def instances(arm):
                return sum(row["cost"]["probe_instances"] + row["cost"]["replay_instances"]
                           for row in receipt["attempts"][arm].values())
            self.assertEqual(rival["net_joint_instances_saved"], instances(name) - instances("generated"))
            self.assertEqual(rival["credited_gains"], [])

    def test_incomplete_phase_is_shared_across_development_commands(self):
        from test_shift_joint import STAY
        def short(request):
            request["card_allowance"] = {"value": 1, "reason": "One below the two uniform probes."}
        task, profile = self.joint_case(STAY, "positive.json", ["p"], short)
        issue = self.issue([task], language(size=2), profile, adapter="joint")
        plan = self.shell("plan", "--issue", issue)
        self.shell("open", "--issue", issue, "--plan-sha256", plan["plan_sha256"], "--session", self.session, code=2)
        status = self.shell("status", "--session", self.session, code=2)
        for cmd, args in (("render", ("--language", "0"*64, "--rung", "plain")), ("packet", ("--revision", 0)),
                          ("candidate", ("--revision", 0, "--id", "fresh", "--file", issue)),
                          ("search", ("--revision", 0, "--experimental", "--proposer", "symbolic")),
                          ("seal", ("--revision", 0))):
            with self.subTest(cmd=cmd):
                result = self.shell(cmd, "--session", self.session, *args, code=2)
                self.assertEqual(result, status)
                self.assertEqual((result["status"], result["revision"]), ("incomplete", 0))

    def test_packet_requires_current_attempt_rows(self):
        from test_shift_joint import STAY
        task, profile = self.joint_case(STAY, "positive.json", ["p"])
        self.open(self.issue([task], language(size=2), profile, adapter="joint"))
        reply = self.candidate(language([definition("identity", A)], size=2))
        args = ("packet", "--session", self.session, "--revision", 1)
        path = self.session / "runs/first/results.json"
        held = path.rename(path.with_suffix(".held"))
        self.assertEqual(self.shell(*args, code=2)["status"], "open")
        path.write_bytes(b"[]")
        self.assertEqual(self.shell(*args, code=2)["status"], "different-problem")
        held.replace(path)
        card = Path(reply["tasks"][0]["replays"][0]["card"])
        saved_card = card.rename(card.with_suffix(".held"))
        self.assertEqual(self.shell(*args, code=2)["status"], "open")
        saved_card.replace(card)
        self.assertEqual(self.shell(*args)["feedback"], reply["feedback"])
        state_path = self.session / "state.json"
        state = json.loads(state_path.read_bytes())
        state["feedback"][0]["confirmed"].append({"ordinal": 0, "label": 99})
        state_path.write_bytes(raw(state))
        self.assertEqual(self.shell(*args, code=2)["status"], "different-problem")

    def test_joint_generated_menu_plan_and_whole_card_replay(self):
        from test_shift_joint import STAY, flat
        task, profile = self.joint_case(STAY, "positive.json", ["p"])
        self.open(self.issue([task], language(size=2), profile, adapter="joint"))
        identity = definition("identity", A)
        attempt = self.candidate(language([identity], size=2))
        checked = attempt["tasks"][0]
        self.assertEqual(checked["status"], "found")
        self.assertEqual(checked["plan"]["grammar_choices"], 2)
        self.assertEqual(checked["plan"]["decoders"], 1)
        self.assertTrue(all(r["agrees"] for r in checked["replays"]))
        path = self.session / "runs" / "first" / "joint_case"
        mapping = json.loads((path / "lowering.json").read_bytes())
        self.assertEqual(mapping["menus"]["d"][1]["surface"], ["call", "identity", X])
        flat_rows, _ = flat(path / "language-request.json", self.root / "flat-control")
        expected = sum(all(v == "Found" for v in r["verdicts"].values()) for r in flat_rows.values())
        self.assertEqual(expected, len(checked["replays"]))

    def test_joint_refutation_at_replay_only_binding(self):
        from test_shift_joint import STAY
        def change(request):
            fields = request["decoder"]["skeleton"][1]["variables"][1]
            bit = ["get", ["get", ["var", "x"], ["const", "variables"]], ["const", "p"]]
            fields["p"] = ["if", ["eq", fields["c"], ["const", 3]],
                           ["sub", ["const", 1], bit], fields["p"]]
        task, profile = self.joint_case(STAY, "positive.json", ["p"], change)
        self.open(self.issue([task], language(size=2), profile, adapter="joint"))
        answer = self.candidate(language([definition("identity", A)], size=2), code=2)
        self.assertEqual(answer["status"], "unknown")
        row, = answer["tasks"]
        self.assertTrue(row["evaluation"]["exists"])
        self.assertEqual(len(row["replays"]), 4)
        for card in row["replays"]:
            self.assertEqual((card["status"], card["agrees"]), ("Refuted", False))
            verdicts = {json.loads(k)["C"]: (v["judged_in_search"], v["verdict"])
                        for k, v in card["bindings"].items()}
            self.assertEqual(verdicts, {1: (True, "Found"), 2: (True, "Found"), 3: (False, "Refuted")})

        view = self.shell("render", "--session", self.session, "--language", answer["language_key"],
                          "--rung", "plain")
        self.assertEqual(view.get("reading_status"), "finite-checked")
        outcome, = view["adapter_outcomes"]
        self.assertEqual(outcome["status"], "unknown")
        self.assertEqual(outcome["tasks"][0].get("scope"), row["scope"])

    def test_render_includes_joint_adapter_refusal(self):
        from test_shift_joint import STAY
        def change(request):
            request["card_allowance"] = {"value": 2, "reason": "Two images for the single base decoder"}
        task, profile = self.joint_case(STAY, "positive.json", ["p"], change)
        one = ["Int", "1"]
        profile.update(operators=["add", "sub"], literals=[one])
        self.open(self.issue([task], language(size=2), profile, adapter="joint"))
        proposal = language([definition("flip", ["sub", one, A])], size=2)
        result = self.candidate(proposal, code=2)
        self.assertEqual(result["status"], "outside-profile")
        self.assertIn("card allowance", result["reason"])
        self.assertEqual(result.get("language_key"), hashlib.sha256(raw(proposal)).hexdigest())
        view = self.shell("render", "--session", self.session, "--language",
                          hashlib.sha256(raw(proposal)).hexdigest(), "--rung", "plain", code=2)
        self.assertEqual((view["status"], view.get("typed_admission"), view.get("reading_status")),
                         ("outside-profile", "admitted", "finite-checked"))
        self.assertEqual(view.get("adapter_outcomes"), [
            {"attempt": "first", "status": "outside-profile", "reason": result["reason"],
             "tasks": [{"task": "joint_case", "status": "outside-profile", "reason": result["reason"]}]}])
        meaning, = view["definitions"]
        self.assertEqual(meaning["carrier"]["source"], "issued-joint-port-product")
        self.assertEqual([r["arguments"] for r in meaning["observations"]], [[0], [1]])

    def check_later_joint_refusal(self, fail_at_replay):
        from test_shift_joint import STAY
        def decoder(request):
            fields = request["decoder"]["skeleton"][1]["variables"][1]
            if fail_at_replay:
                source_p = ["get", ["get", ["var", "x"], ["const", "variables"]], ["const", "p"]]
                fields["p"] = ["if", ["eq", fields["c"], ["const", 3]], ["sub", ["const", 1], source_p], fields["p"]]
            else:
                fields["p"] = ["sub", ["const", 1], fields["p"]]
        first, profile = self.joint_case(STAY, "positive.json", ["p"], decoder)
        second_request = json.loads((self.root / "positive.json").read_bytes())
        second_request["card_allowance"] = {"value": 2, "reason": "Only the two base probe cards fit"}
        second = {**first, "id": "second", "adapter": {**first["adapter"],
                  "request_template": pin(self.write("second.json", second_request))}}
        one = ["Int", "1"]
        profile.update(operators=["add", "sub"], literals=[one])
        self.open(self.issue([first, second, {**first, "id": "later"}], language(size=2), profile, adapter="joint"))
        proposal = language([definition("flip", ["sub", one, A])], size=2)
        reply = self.candidate(proposal, code=2)
        view = self.shell("render", "--session", self.session, "--language", reply["language_key"],
                          "--rung", "plain", code=2)
        self.assertEqual((reply["status"], view["status"], view["reading_status"]),
                         ("outside-profile", "outside-profile", "finite-checked"))
        outcome, = view["adapter_outcomes"]
        expected = [(first["id"], "unknown" if fail_at_replay else "found"), ("second", "outside-profile"),
                    ("later", "not-run")]
        self.assertEqual([(r["task"], r["status"]) for r in reply["feedback"]], expected)
        committed = json.loads((self.session / "state.json").read_bytes())["events"][-1]
        self.assertEqual(committed["result"]["feedback"], reply["feedback"])
        for response in (outcome, reply):
            self.assertEqual([(row["task"], row["status"]) for row in response.get("tasks", [])], expected)
            self.assertIn("card allowance", response["tasks"][1]["reason"])
        replays = reply["tasks"][0]["replays"]
        self.assertEqual([(r["status"], r["agrees"]) for r in replays],
                         [("Refuted", False) if fail_at_replay else ("Found", True)] * 4)
        packet = self.shell("packet", "--session", self.session, "--revision", 1)
        self.assertEqual([(r["task"], r["status"]) for r in packet["feedback"]], expected)
        self.assertFalse((self.session / "runs/first/later").exists())
        self.assertEqual(self.candidate(proposal, code=2), reply)

    def test_later_joint_refusal_retains_four_wins(self):
        self.check_later_joint_refusal(False)

    def test_later_joint_refusal_retains_four_refutations(self):
        self.check_later_joint_refusal(True)

    def test_emitted_joint_ports_match_surface_and_winning_cards(self):
        from test_shift_joint import STAY, flat
        def decoder(request):
            fields = request["decoder"]["skeleton"][1]["variables"][1]
            fields["p"] = ["sub", ["const", 1], fields["p"]]
            request["card_allowance"] = {"value": 8, "reason": "Four menu entries times two probe images"}
            request["fold_allowance"] = {"value": 4, "reason": "One slice per menu entry"}
            request["replay_allowance"] = {"value": 16, "reason": "Four menu entries times four encoder tables"}
        task, profile = self.joint_case(STAY, "positive.json", ["p", "c"], decoder)
        task["domain"][1] = task["ports"][1]["domain"] = {**INT, "max": 3}
        one = ["Int", "1"]
        profile.update(operators=["add", "sub"], literals=[one])
        self.open(self.issue([task], language(size=2), profile, adapter="joint"))
        result = self.candidate(language([definition("flip", ["sub", one, A])], size=2))
        run = self.session / "runs/first/joint_case"
        path = run / "language-request.json"
        entries = json.loads(path.read_bytes())["decoder"]["menus"]["d"]
        mapping = json.loads((run / "lowering.json").read_bytes())["menus"]["d"]
        p, c = [["get", ["get", ["var", "x"], ["const", "variables"]], ["const", name]] for name in ("p", "c")]
        expected = [(X, p), (Y, c), (["call", "flip", X], ["sub", ["const", 1], p]),
                    (["call", "flip", Y], ["sub", ["const", 1], c])]
        self.assertEqual([(r["rank"], r["surface"], e["expression"]) for r, e in zip(mapping, entries, strict=True)],
                         [(rank, surface, expr) for rank, (surface, expr) in enumerate(expected, 1)])
        rows, _ = flat(path, self.root / "flat")
        for rank, entry in enumerate(entries, 1):
            verdict = "Found" if rank == 3 else "Refuted"
            self.assertEqual([list(row["verdicts"].values()) for (labels, _), row in rows.items()
                              if labels == (entry["text"],)], [[verdict, verdict]] * 4)
        replays = result["tasks"][0]["replays"]
        self.assertEqual([(r["design"]["choices"]["d"], r["status"], r["agrees"]) for r in replays],
                         [(entries[2]["text"], "Found", True)] * 4)

    def test_joint_checker_refuses_reordered_port_emission(self):
        import language_joint
        from language_revise import dispatch, parser
        from test_shift_joint import STAY
        task, profile = self.joint_case(STAY, "positive.json", ["p", "c"])
        task["domain"][1] = task["ports"][1]["domain"] = {**INT, "max": 3}
        base = language(size=1)
        self.open(self.issue([task], base, profile, adapter="joint"))
        emit = language_joint.native_expr
        def reordered(core, ports):
            return emit(core, list(reversed(ports)))
        args = parser().parse_args(["candidate", "--session", str(self.session), "--revision", "0",
                                    "--id", "swapped", "--file", str(self.write("base-again.json", base))])
        with patch.object(language_joint, "native_expr", side_effect=reordered):
            refused = dispatch(args)
        self.assertEqual(refused["status"], "trusted-disagreement")
        self.assertIn("port binding", refused["reason"])
        self.assertFalse((self.session / "runs/swapped/joint_case/judge").exists())

        view = self.shell("render", "--session", self.session, "--language", refused["language_key"],
                          "--rung", "plain", code=2)
        self.assertEqual(view["status"], "incomplete")
        self.assertIn("outcome", view)
        self.assertEqual(view["outcome"]["status"], "trusted-disagreement")
        self.assertEqual((view["outcome"]["attempt"], view["outcome"]["reason"]), ("swapped", refused["reason"]))

    def test_base_refusal_records_prefix_and_skipped_tasks(self):
        from test_shift_joint import STAY
        first, profile = self.joint_case(STAY, "positive.json", ["p"])
        small = json.loads((self.root / "positive.json").read_bytes())
        small["card_allowance"] = {"value": 1, "reason": "One below the two uniform probes."}
        second = {**first, "id": "second", "adapter": {**first["adapter"],
                  "request_template": pin(self.write("small.json", small))}}
        issue = self.issue([first, second, {**first, "id": "last"}], language(size=2), profile, adapter="joint")
        plan = self.shell("plan", "--issue", issue)
        args = ("open", "--issue", issue, "--session", self.session, "--plan-sha256", plan["plan_sha256"])
        reply = self.shell(*args, code=2)
        self.assertEqual(reply["status"], "outside-profile")
        expected = [(first["id"], "found"), ("second", "outside-profile"), ("last", "not-run")]
        self.assertEqual([(r["task"], r["status"]) for r in reply.get("tasks", [])], expected)
        self.assertEqual([r["status"] for r in reply["tasks"][0]["replays"]], ["Found"] * 4)
        status = self.shell("status", "--session", self.session, code=2)
        self.assertIn("outcome", status)
        self.assertEqual((status["status"], status["outcome"]["attempt"]), ("incomplete", "base"))
        self.assertEqual(status["outcome"]["tasks"], reply["tasks"])
        self.assertEqual(self.shell(*args, code=2)["status"], "conflict")
        path = self.session / "runs/base/results.json"
        path.write_bytes(raw([]))
        self.assertEqual(self.shell("status", "--session", self.session, code=2)["status"], "different-problem")

    def test_joint_hole_checked_against_its_issued_path(self):
        import language_revise as revise
        from test_shift_joint import STAY
        def two_holes(req):
            decoder = req["decoder"]
            fields = decoder["skeleton"][1]["variables"][1]
            decoder["menus"]["b"] = decoder["menus"].pop("d")
            decoder["menus"]["a"] = decoder["menus"]["b"]
            p = ["get", ["get", ["var", "x"], ["const", "variables"]], ["const", "p"]]
            fields["p"] = ["sub", ["add", ["shared", "a"], ["shared", "b"]], p]
            req["fold_allowance"] = {"value": 4, "reason": "Two choices at each of two holes give four products."}
            for account in ("budget_work", "replay_budget_work"):
                previous = req[account]
                value = previous["value"] + 8 * 12
                req[account] = {"value": value, "reason": f"{previous['reason']} Two five-node port projections "
                                f"and two arithmetic operations add twelve nodes per source row. "
                                f"{previous['value']} + 8 * 12 = {value}."}
        task, profile = self.joint_case(STAY, "positive.json", ["p"], two_holes)
        task["domain"][0] = task["ports"][0]["domain"] = {**INT, "max": 3}
        issued = json.loads((self.root / "holes.json").read_bytes())
        issued["holes"]["b"][0]["path"][-1] = "c"
        task["adapter"]["hole_ports"] = pin(self.write("holes.json", issued))
        base = language(size=2)
        issue = self.issue([task], base, profile, adapter="joint")
        self.open(issue)
        self.assertEqual(self.shell("status", "--session", self.session)["base"][0]["status"], "certified-empty")
        ctx = revise.load_issue(issue)
        projections = ctx["tasks"][0]["_joint"][1]
        projections["b"] = projections["a"]
        reply = revise.submit(self.session, revise.state_at(self.session), ctx, 0, "wrong",
                              raw({**base, "definitions": [definition("identity", A)]}))
        self.assertEqual(reply["status"], "trusted-disagreement")
        self.assertIn("hole b, rank 1", reply["reason"])
        self.assertFalse((self.session / "runs/wrong/joint_case/judge").exists())

    def test_joint_projection_range_covers_all_card_bindings(self):
        from test_shift_joint import STAY
        # p exceeds the singleton at every binding. c exceeds 0..2 only
        # at the replay-only binding, including through a shared let local.
        for name, high, local in (("p", 0, False), ("c", 2, False), ("c", 2, True)):
            with self.subTest(name=name, local=local):
                def change(request):
                    if local:
                        tree = request["decoder"]["skeleton"]
                        request["decoder"]["skeleton"] = ["let", "v", tree[1]["variables"][1]["c"], tree]
                task, profile = self.joint_case(STAY, "positive.json", [name], change)
                if local:
                    holes = json.loads((self.root / "holes.json").read_bytes())
                    holes["holes"]["d"][0]["path"] = ["local", "v"]
                    task["adapter"]["hole_ports"] = pin(self.write("holes.json", holes))
                domain = {**INT, "max": high}
                task["ports"][0]["domain"] = domain
                task["domain"] = [domain]
                issue = self.issue([task], language(size=2), profile, adapter="joint")
                reply = self.shell("plan", "--issue", issue, code=2)
                self.assertEqual(reply["status"], "outside-profile")
                self.assertIn("projection", reply["reason"])
                self.assertIn(str(high + 1), reply["reason"])

    def test_flip_is_required_in_joint_menu(self):
        from test_shift_joint import STAY, flat
        one = ["Int", "1"]
        def change(request):
            fields = request["decoder"]["skeleton"][1]["variables"][1]
            fields["p"] = ["sub", ["const", 1], fields["p"]]
        task, profile = self.joint_case(STAY, "positive.json", ["p"], change)
        profile.update(operators=["add", "sub"], literals=[one])
        self.open(self.issue([task], language(size=2), profile, adapter="joint"))
        word = definition("flip", ["sub", one, A])
        result = self.candidate(language([word], size=2))
        row, = result["tasks"]
        self.assertEqual(row["status"], "found")
        directory = self.session / "runs/first/joint_case"
        request = json.loads((directory / "language-request.json").read_bytes())
        menus = request["decoder"]["menus"]["d"]
        flat_rows, _ = flat(directory / "language-request.json", self.root / "flat")
        for menu, verdict in zip(menus, ("Refuted", "Found"), strict=True):
            designs = [r for (choices, _), r in flat_rows.items() if choices == (menu["text"],)]
            self.assertEqual(len(designs), 4)
            for design in designs:
                self.assertEqual(list(design["verdicts"].values()), [verdict, verdict])
        self.assertEqual(len(row["replays"]), 4)
        for card in row["replays"]:
            self.assertTrue(card["agrees"])
            self.assertEqual({json.loads(k)["C"]: v["verdict"] for k, v in card["bindings"].items()},
                             {1: "Found", 2: "Found", 3: "Found"})

    def test_grid_drop_requires_predecessor_in_joint_menu(self):
        from test_shift_joint import GRID
        # A separate two-counter issue. Keep the grid's saturating guards and the b update.
        # The only generated expression supplies the positive a branch on a drop.
        def drop_request(request):
            menus = request["decoder"]["menus"]
            drop = request["decoder"]["skeleton"][1]["variables"][2][1]
            drop["a"] = menus["DA"][0]["expression"]
            drop["a"][2] = ["shared", "DA"]
            drop["b"] = menus.pop("DB")[1]["expression"]
        task, profile = self.joint_case(GRID, "request.json", ["a"], drop_request)
        one = ["Int", "1"]
        profile.update(operators=["sub"], literals=[one])
        base = language(size=2, operators=[])
        self.open(self.issue([task], base, profile, adapter="joint"))
        before, = self.shell("status", "--session", self.session)["base"]
        self.assertEqual(before["status"], "certified-empty")
        reply = self.candidate({**base, "definitions": [definition("pred", ["sub", A, one])]})
        row, = reply["tasks"]
        self.assertEqual(row["status"], "found")
        self.assertTrue(row["replays"])
        directory = self.session / "runs/first/joint_case"
        menus = json.loads((directory / "language-request.json").read_bytes())["decoder"]["menus"]["DA"]
        self.assertEqual(len(menus), 2)
        for card in row["replays"]:
            self.assertEqual((card["design"]["choices"]["DA"], card["status"], card["agrees"]),
                             (menus[1]["text"], "Found", True))

    def test_joint_stopped_scope_does_not_claim_empty(self):
        from test_shift_joint import STAY
        def change(request):
            request["budget_work"] = {"value": 1, "reason": "One unit is a reproducible incomplete probe control."}
        task, profile = self.joint_case(STAY, "positive.json", ["p"], change)
        outcome = self.open(self.issue([task], language(size=1), profile, adapter="joint"))
        self.assertEqual(outcome["status"], "planned")
        row = self.shell("status", "--session", self.session)["base"][0]
        self.assertEqual(row["status"], "unknown")

    @unittest.skipUnless(NATIVE, "set PLG_NATIVE to the built CLI")
    def test_examples_fit_does_not_substitute_for_original_replay(self):
        bounded = {"kind": "Int", "min": 0, "max": 2}
        abi = {"kind": "Int", "min": "0", "max": "2"}
        ports = [{"name": "x", "domain": bounded}]
        source = self.write("lookalike.json", {"inputs": [abi], "outputs": [abi],
            "nodes": [["Input", 0], ["Int", "1"], ["Eq", 0, 1], ["Int", "0"], ["Select", 2, 3, 0]],
            "roots": [4]})
        original = self.root / "lookalike.zcve"
        subprocess.run([NATIVE, "loop", "encode", "--program", source, "--out", original],
                       capture_output=True, check=True)
        test = self.write("native-test.json", {"schema": "zal/language-test/1", "kind": "learn", "relation": "exact"})
        task = {"id": "lookalike", "family": "fixture", "lineage": {"template_id": "scalar"},
                "domain": [bounded], "ports": ports, "output": bounded, "test": pin(test),
                "adapter": {"kind": "learn", "original": pin(original), "width": "i128",
                            "initial_ordinals": [0, 2]}}
        profile = {"schema": "scalar-strict/1", "ports": ports, "operators": ["add"],
                   "literals": [], "theory": "steps-over-integers"}
        self.open(self.issue([task], language(size=1), profile))
        row = self.shell("status", "--session", self.session)["base"][0]
        self.assertEqual(row["status"], "refuted")
        self.assertEqual(row["counterexample"]["ordinal"], 1)
        self.assertNotIn(b"reference_program", raw(row))
        self.assertEqual(row["confirmed"][-1], {"ordinal": 1, "input": [1], "required": 0})
        candidate = self.candidate(language([definition("identity", A)], size=1), code=1)
        view = self.shell("render", "--session", self.session, "--language", candidate["language_key"],
                          "--rung", "plain")
        self.assertEqual((view.get("typed_admission"), view.get("reading_status")), ("admitted", "finite-checked"))
        outcome, = view["adapter_outcomes"]
        self.assertEqual(outcome["status"], "refuted")
        self.assertEqual(outcome["tasks"][0].get("counterexample"), row["counterexample"])

    @unittest.skipUnless(NATIVE, "set PLG_NATIVE to the built CLI")
    def test_base_obstruction_then_native_label_capture_and_replay(self):
        output = {"kind": "Int", "min": 0, "max": 4}
        ports = [{"name": "x", "domain": INT}, {"name": "y", "domain": INT}]
        source = self.write("program.json", {"inputs": [
            {"kind": "Int", "min": "0", "max": "1"}] * 2,
            "outputs": [{"kind": "Int", "min": "0", "max": "4"}],
            "nodes": [["Input", 0], ["Input", 1], ["Add", 0, 0], ["Add", 2, 0], ["Add", 3, 1]],
            "roots": [4]})
        original = self.root / "original.zcve"
        subprocess.run([NATIVE, "loop", "encode", "--program", source, "--out", original],
                       capture_output=True, check=True)
        test = self.write("native-test.json", {"schema": "zal/language-test/1",
                                              "kind": "learn", "relation": "exact"})
        task = {"id": "triple-plus", "family": "fixture", "lineage": {"template_id": "scalar"},
                "domain": [INT, INT], "ports": ports, "output": output, "test": pin(test),
                "adapter": {"kind": "learn", "original": pin(original), "width": "i128",
                            "initial_ordinals": [0, 3]}}
        issue = self.issue([task])
        self.trial_credit(issue)
        plan = self.open(issue)
        base = self.shell("status", "--session", self.session)
        self.assertEqual(base["base"][0]["status"], "certified-empty")
        attempt = self.candidate(language([TRIPLE]))
        checked = attempt["tasks"][0]
        self.assertEqual(attempt["test_key"], plan["test_key"])
        self.assertEqual(checked["status"], "found")
        self.assertEqual(checked["original_sha256"], pin(original)["sha256"])
        self.assertEqual(checked["surface_size"], 4)
        self.assertEqual(checked["rank"], 13)
        self.assertEqual(checked["credit"]["status"], "credited")
        self.assertEqual(checked["credit"]["collision_pairs"][0]["rows"], [0, 1])
        calls = self.session / "runs" / "first" / "triple-plus" / "native" / "commands.json"
        arguments = [v for v in json.loads(calls.read_bytes()) if v[:2] == ["loop", "learn"]]
        work_caps = [int(v[v.index("--max-work") + 1]) for v in arguments]
        self.assertGreaterEqual(len(work_caps), 3)
        self.assertTrue(all(a > b for a, b in zip(work_caps, work_caps[1:])), work_caps)
        original.write_bytes(b"lookalike")
        self.assertEqual(self.shell("status", "--session", self.session, code=2)["status"],
                         "different-problem")


    def repin(self, issue, field, value):
        document = json.loads(issue.read_bytes())
        document[field] = pin(self.write(document[field]["path"], value))
        self.write(issue.name, document)

    def limits(self, issue, reason, **overrides):
        limits = json.loads((self.root / "limits.json").read_bytes())
        for name, value in overrides.items():
            limits[name].update(value=value, reason=f"{name} = {value}. {reason}",
                                evidence=self.id())
        self.repin(issue, "limits", limits)

    def triple_task(self, y_max=1):
        domains = [INT, {**INT, "max": y_max}]
        output = {**INT, "max": 3 + y_max}
        def abi(domain):
            return {**domain, "min": str(domain["min"]), "max": str(domain["max"])}
        source = self.write("program.json", {"inputs": list(map(abi, domains)),
            "outputs": [abi(output)],
            "nodes": [["Input", 0], ["Input", 1], ["Add", 0, 0], ["Add", 2, 0], ["Add", 3, 1]],
            "roots": [4]})
        original = self.root / "original.zcve"
        subprocess.run([NATIVE, "loop", "encode", "--program", source, "--out", original],
                       capture_output=True, check=True)
        test = self.write("native-test.json", {"schema": "zal/language-test/1",
                                              "kind": "learn", "relation": "exact"})
        return {"id": "triple_plus", "family": "fixture", "lineage": {"template_id": "scalar"},
                "domain": domains, "ports": [{"name": name, "domain": d} for name, d in zip("xy", domains)],
                "output": output, "test": pin(test), "adapter": {"kind": "learn",
                "original": pin(original), "width": "i128", "initial_ordinals": [0, 2 * (y_max + 1) - 1]}}

    def one_port_task(self, ident, domain, abi, output, output_abi, nodes):
        source = self.write("program.json", {"inputs": [abi], "outputs": [output_abi],
                                              "nodes": nodes, "roots": [len(nodes) - 1]})
        original = self.root / "original.zcve"
        subprocess.run([NATIVE, "loop", "encode", "--program", source, "--out", original],
                       capture_output=True, check=True)
        test = self.write("native-test.json", {"schema": "zal/language-test/1",
                                              "kind": "learn", "relation": "exact"})
        return {"id": ident, "family": "fixture", "lineage": {"template_id": ident},
                "domain": [domain], "ports": [{"name": "x", "domain": domain}], "output": output,
                "test": pin(test), "adapter": {"kind": "learn", "original": pin(original),
                                              "width": "i128", "initial_ordinals": [0, 1]}}

    def nested_call(self, rows=None, feedback="full"):
        task = self.one_port_task("quad", INT, {"kind": "Int", "min": "0", "max": "1"},
                                  {**INT, "max": 4}, {"kind": "Int", "min": "0", "max": "4"},
                                  [["Input", 0], ["Add", 0, 0], ["Add", 1, 1]])
        base = language(size=3)
        issue = self.issue([task], base, {"schema": "scalar-strict/1", "ports": task["ports"],
                                         "operators": ["add"], "literals": [],
                                         "theory": "steps-over-integers"})
        if rows is not None:
            self.limits(issue, "Two rows cover the original ports; the outer call requires a third argument.", rows=rows)
        if feedback != "full":
            self.repin(issue, "arms", {**json.loads((self.root / "arms.json").read_bytes()),
                                       "feedback": feedback})
        self.open(issue)
        return self.candidate(language([definition("double", ["add", A, A])], size=3))

    @unittest.skipUnless(NATIVE, "set PLG_NATIVE to the built CLI")
    def test_reading_covers_replayed_nested_call_arguments(self):
        result = self.nested_call(feedback="blind")
        self.assertEqual(result["status"], "recorded")
        evidence = self.session / "runs/first/results.json"
        witness = json.loads(evidence.read_bytes())[0]
        self.assertEqual(witness["status"], "found")
        self.assertEqual(witness["surface"], ["call", "double", ["call", "double", X]])
        review = self.shell("render", "--session", self.session, "--language", result["language_key"],
                            "--rung", "plain")
        self.assertEqual(review["status"], "finite-checked")
        self.assertEqual([r["status"] for r in review.get("adapter_outcomes", [])], ["found"])
        checked = review["definitions"][0]
        self.assertEqual(checked["rows"], 3)
        self.assertEqual(checked["observations"], [
            {"arguments": [x], "status": "value", "value": x + x} for x in (0, 1, 2)])
        carrier = checked["carrier"]
        self.assertEqual(carrier["port_rows"], 2)
        calls = {tuple(call["path"]): call for call in carrier["qualified_calls"]}
        self.assertEqual(calls[()]["outside_port_carrier"], [[2]])
        self.assertEqual(calls[(0,)]["outside_port_carrier"], [])
        self.assertEqual(calls[()]["original_sha256"], witness["original_sha256"])
        self.assertEqual(calls[()]["candidate_sha256"], witness["candidate_sha256"])
        evidence.write_bytes(raw([{**witness, "surface": ["call", "double", X]}]))
        changed = self.shell("render", "--session", self.session, "--language", result["language_key"],
                             "--rung", "plain", code=2)
        self.assertEqual(changed["status"], "different-problem")

    @unittest.skipUnless(NATIVE, "set PLG_NATIVE to the built CLI")
    def test_reading_remains_open_if_qualified_calls_exceed_carrier_budget(self):
        result = self.nested_call(rows=2)
        self.assertEqual(result["status"], "found")
        review = self.shell("render", "--session", self.session, "--language", result["language_key"],
                            "--rung", "plain", code=2)
        self.assertEqual(review["status"], "open")
        self.assertIn("reading carrier allocation", review["definitions"][0]["reason"])
        self.assertEqual(review.get("typed_admission"), "admitted")
        self.assertEqual(review.get("reading_status"), "open")
        self.assertEqual([r["status"] for r in review.get("adapter_outcomes", [])], ["found"])

    @unittest.skipUnless(NATIVE, "set PLG_NATIVE to the built CLI")
    def test_development_respects_issued_attempts_per_arm(self):
        from language_trial import BOOLEAN_BANK_NODES, base_language
        from problem_language import chart
        domain = {"kind": "Bool"}
        task = self.one_port_task("identity", domain, domain, domain, domain, [["Input", 0]])
        base = base_language()
        issue = self.issue([task], base, {"schema": "scalar-strict/1", "ports": task["ports"],
                                         "operators": base["operators"], "literals": [],
                                         "theory": "steps-over-integers"})
        count, _ = chart(base, ["Bool"])
        self.limits(issue, "One submission per arm; count every Boolean grammar shell through the bank cut.", attempts=1, roots=sum(count("Bool", n) for n in range(1, BOOLEAN_BANK_NODES + 1)))
        out = self.root / "development"
        process = subprocess.run([sys.executable, "-B", HERE / "language_trial.py", "develop",
                                  "--experimental", "--issue", issue, "--session", self.session,
                                  "--out", out], capture_output=True, check=False)
        self.assertEqual(process.returncode, 0, (process.stdout, process.stderr))
        self.assertEqual(json.loads(process.stdout)["status"], "sealed")
        ledger = json.loads((out / "development-selection.json").read_bytes())
        self.assertEqual({arm: len(rows) for arm, rows in ledger.items()},
                         dict.fromkeys(("generated", "greedy", "random", "blind", "verdict"), 1))
        self.assertTrue(all(not row["preparation"] for row in ledger["random"]))

    def trial_credit(self, issue):
        credit = json.loads((self.root / "credit.json").read_bytes())
        self.repin(issue, "credit", {**credit, "enabled": True})

    def private_opening(self, task):
        second = {**task, "id": "second", "family": "second",
                  "lineage": {"template_id": "second"}}
        ids = [task["id"], second["id"]]
        manifest = self.write("private-tasks.json", {"schema": "zal/language-tasks/1",
            "tasks": [task, second], "eligible": ids, "lineage_excluded": []})
        nonce = "ab" * 32
        opening = self.write("private.json", {"schema": "zal/language-confirmation/1",
                                             "nonce": nonce, "manifest": pin(manifest)})
        commitment = hashlib.sha256(raw([nonce, pin(manifest)["sha256"]])).hexdigest()
        return opening, commitment

    @unittest.skipUnless(NATIVE, "set PLG_NATIVE to the built CLI")
    def test_profile_literal_blocks_credit_at_award(self):
        zero = ["Int", "0"]
        task = self.triple_task(y_max=2)
        base = language(size=6)
        profile = {"schema": "scalar-strict/1", "ports": task["ports"], "operators": ["add", "sub"],
                   "literals": [zero], "theory": "steps-over-integers"}
        issue = self.issue([task], base, profile)
        self.limits(issue, "Fit the nine nodes of the issued arithmetic word.", body_nodes=9)
        self.trial_credit(issue)
        self.open(issue)
        word = definition("combine", ["add", TRIPLE["body"], ["sub", B, ["arg", 2]]], ("Int",) * 3)
        row = self.candidate({**base, "definitions": [word]})["tasks"][0]
        self.assertEqual(row["status"], "found")
        self.assertEqual(row["surface"], ["add", X, ["call", "combine", X, Y, X]])
        self.assertEqual((row["credit"]["status"], row["credit"]["reason"]),
                         ("credit-refused", "direct-restatement"))
        evidence = json.loads((self.session / "runs/first/results.json").read_bytes())[0]["credit"]
        self.assertEqual(evidence["forbidden_wirings"]["combine"], [[X, Y, zero]])
        self.assertNotIn("stripped_receipt", evidence)

    @unittest.skipUnless(NATIVE, "set PLG_NATIVE to the built CLI")
    def test_packet_only_repair_on_an_independent_scalar_issue(self):
        # The issuer fixes a new unary original before either proposal.
        task = self.one_port_task("meter", INT, {"kind": "Int", "min": "0", "max": "1"},
                                  {**INT, "max": 5}, {"kind": "Int", "min": "0", "max": "5"},
                                  [["Input", 0], ["Add", 0, 0], ["Add", 1, 1], ["Add", 2, 0]])
        base = language(size=2)
        issue = self.issue([task], base, {"schema": base["profile"], "ports": task["ports"],
                               "operators": ["add"], "literals": [], "theory": "steps-over-integers"})
        self.limits(issue, "Fit the nine nodes of the issued arithmetic word.", body_nodes=9)
        self.open(issue)
        blocked = self.candidate({**base, "definitions": [definition("double", ["add", A, A])]}, code=1)
        self.assertEqual(blocked["tasks"][0]["status"], "certified-empty")

        def revise_from_packet(packet):
            # Fit the family k*x to confirmed labels. Its unit-input label fixes k.
            row, = packet["feedback"]
            self.assertTrue(row["confirmed"], "repair requires confirmed packet labels")
            coefficient, = [v["required"] for v in row["confirmed"] if v["input"] == [1]]
            body = A
            for _ in range(1, coefficient):
                body = ["add", body, A]
            return {**packet["allowed_space"], "definitions": [definition("scale", body)]}

        packet = self.shell("packet", "--session", self.session, "--revision", blocked["revision"])
        repaired = self.candidate(revise_from_packet(packet), rev=packet["revision"], ident="repair")
        row, = repaired["tasks"]
        self.assertEqual((row["status"], row["surface"], row["original_sha256"]),
                         ("found", ["call", "scale", X], task["adapter"]["original"]["sha256"]))

    @unittest.skipUnless(NATIVE, "set PLG_NATIVE to the built CLI")
    def test_body_only_literal_remains_a_wiring_leaf(self):
        zero = ["Int", "0"]
        task = self.triple_task(y_max=2)
        base = language(size=6)
        issue = self.issue([task], base, {"schema": base["profile"], "ports": task["ports"],
                               "operators": ["add", "sub"], "literals": [zero], "theory": "steps-over-integers"})
        self.trial_credit(issue)
        body = ["add", TRIPLE["body"], ["sub", B, ["add", ["arg", 2], zero]]]
        from problem_language import term_size
        self.limits(issue, "Use exactly the node count of the submitted body.", body_nodes=term_size(body))
        self.open(issue)
        proposal = {**base, "definitions": [definition("combine", body, ("Int",) * 3)]}
        reply = self.candidate(proposal)
        self.assertEqual((reply["tasks"][0]["status"], reply["tasks"][0]["credit"]["reason"]),
                         ("found", "direct-restatement"))
        row, = json.loads((self.session / "runs/first/results.json").read_bytes())
        self.assertEqual(row["credit"]["forbidden_wirings"]["combine"], [[X, Y, zero]])

    @unittest.skipUnless(NATIVE, "set PLG_NATIVE to the built CLI")
    def test_whole_answer_refused_at_award_and_comparison_replay(self):
        task = {**self.triple_task(), "id": "card"}
        base = language()
        whole = definition("whole", ["add", TRIPLE["body"], B], ("Int", "Int"))
        model = {**base, "definitions": [whole]}
        opening, commitment = self.private_opening(task)
        issue = self.issue(sealed_commitment=commitment)
        # Private-only issue, so supply the same pinned native door as development.
        target = self.root / "zeno-fcis"
        os.link(NATIVE, target)
        doc = json.loads(issue.read_bytes())
        self.write(issue.name, {**doc, "tools": [pin(target)]})
        self.trial_credit(issue)
        self.open(issue)
        self.candidate(model)

        # The development session separately exercises the public award boundary.
        dev = self.root / "development"
        dev.mkdir()
        self.root, self.session = dev, dev / "session"
        task = {**self.triple_task(), "id": "card"}
        dev_issue = self.issue([task])
        self.trial_credit(dev_issue)
        self.open(dev_issue)
        row = self.candidate(model)["tasks"][0]
        self.assertEqual(row["surface"], ["call", "whole", X, Y])
        self.assertEqual((row["status"], row["credit"]["status"], row["credit"]["reason"]),
                         ("found", "credit-refused", "direct-restatement"))
        self.assertEqual(row["credit"]["collision_pairs"], [])
        self.assertEqual(row["credit"]["intervention_rows"], [])

        from language_revise import commit_state, key, state_at
        archive = dev.parent
        session = archive / "session"
        libraries = dict(base=base, generated=model, random=base, first_random=base, greedy=base)
        state = state_at(session)
        (session / "libraries.json").write_bytes(raw(libraries))
        state.update(phase="sealed", arms_key=key(libraries))
        commit_state(session, state, {"status": "sealed", "arms": state["arms_key"]})
        comparison = archive / "comparison"
        self.shell("confirm", "--session", session, "--private", opening, "--out", comparison, code=1)
        receipt = comparison / "receipt.json"
        row = json.loads(receipt.read_bytes())["attempts"]["generated"][task["id"]]
        self.assertEqual(row["credit"]["status"], "credit-refused")
        self.assertNotIn("stripped_receipt", row["credit"])
        original_receipt = receipt.read_bytes()
        relocated = issue.rename(archive / "relocated.json")
        fresh_dir = archive / "fresh-replay"
        replayed = self.shell("replay", "--receipt", receipt, "--private", opening,
                              "--issue", relocated, "--out", fresh_dir)
        self.assertEqual(replayed["status"], "replayed")
        self.assertEqual(receipt.read_bytes(), original_receipt)
        fresh = fresh_dir / "receipt.json"
        replay_row = json.loads(fresh.read_bytes())["attempts"]["generated"][task["id"]]
        self.assertEqual(replay_row["credit"], row["credit"])
        altered = json.loads(original_receipt)
        altered["attempts"]["generated"]["card"]["rank"] += 1
        # Change the arm file and its ledger pin too. The fresh mathematical
        # comparison must still inspect the task whose legal name is "card".
        row_path = comparison / "generated/results.json"
        row_bytes = row_path.read_bytes()
        archived_rows = json.loads(row_bytes)
        next(row for row in archived_rows if row["task"] == "card")["rank"] += 1
        row_path.write_bytes(raw(archived_rows))
        altered["files"]["generated/results.json"] = pin(row_path)["sha256"]
        receipt.write_bytes(raw(altered))
        refused = self.shell("replay", "--receipt", receipt, "--private", opening, "--issue", relocated,
                             "--out", archive / "changed-rank", code=3)
        self.assertEqual(refused["status"], "trusted-disagreement")
        # A correct current witness can still accompany different search history.
        # The complete comparison must retain every legal task name on both sides.
        altered = json.loads(original_receipt)
        archived_rows = json.loads(row_bytes)
        historical = next(r for r in archived_rows if r["task"] == "card")
        historical["attempts"].pop(0)
        altered["attempts"]["generated"]["card"] = historical
        row_path.write_bytes(raw(archived_rows))
        altered["files"]["generated/results.json"] = pin(row_path)["sha256"]
        receipt.write_bytes(raw(altered))
        refused = self.shell("replay", "--receipt", receipt, "--private", opening, "--issue", relocated,
                             "--out", archive / "changed-history", code=3)
        self.assertEqual(refused["status"], "trusted-disagreement")
        receipt.write_bytes(original_receipt)
        row_path.write_bytes(row_bytes)
        changed = json.loads(relocated.read_bytes())
        changed_issue = archive / "changed.json"
        changed_issue.write_bytes(raw({**changed, "question": "A changed question?"}))
        refused = self.shell("replay", "--receipt", receipt, "--private", opening, "--issue",
                             changed_issue, "--out", archive / "wrong-issue", code=2)
        self.assertEqual(refused["status"], "different-problem")
        self.assertFalse((archive / "wrong-issue").exists())
        inside = comparison / "would-change-ledger"
        refused = self.shell("replay", "--receipt", receipt, "--private", opening, "--issue",
                             relocated, "--out", inside, code=2)
        self.assertEqual(refused["status"], "conflict")
        self.assertFalse(inside.exists())

    def test_candidate_unknown_is_open(self):
        from test_shift_joint import STAY
        def change(request):
            request["budget_work"] = {"value": 1, "reason": "One unit leaves the probe unresolved."}
        task, profile = self.joint_case(STAY, "positive.json", ["p"], change)
        base = language(size=1)
        self.open(self.issue([task], base, profile, adapter="joint"))
        response = self.candidate(base, code=2)
        self.assertEqual(response["status"], "unknown")
        self.assertEqual(response["tasks"][0]["status"], "unknown")
        self.assertEqual(response["tasks"][0]["replays"], [])

    def test_mixed_candidate_preserves_open_and_found(self):
        from test_shift_joint import STAY
        found, profile = self.joint_case(STAY, "positive.json", ["p"])
        source = self.root / "positive.json"
        unresolved = json.loads(source.read_bytes())
        unresolved["budget_work"] = {"value": 1, "reason": "One unit leaves the probe unresolved."}
        stopped = {**found, "id": "unresolved", "adapter": {**found["adapter"],
                   "request_template": pin(self.write("unresolved.json", unresolved))}}
        base = language(size=1)
        self.open(self.issue([found, stopped], base, profile, adapter="joint"))
        response = self.candidate(base, code=2)
        self.assertEqual(response["status"], "mixed")
        self.assertEqual([row["status"] for row in response["tasks"]], ["found", "unknown"])

    @unittest.skipUnless(NATIVE, "set PLG_NATIVE to the built CLI")
    def test_public_verdict_feedback_matches_packet(self):
        self.check_masked_feedback("verdict", ["found"])

    @unittest.skipUnless(NATIVE, "set PLG_NATIVE to the built CLI")
    def test_public_blind_feedback_matches_packet(self):
        self.check_masked_feedback("blind", [])

    def check_masked_feedback(self, mode, expected):
        task = self.triple_task()
        issue = self.issue([task])
        arms = json.loads((self.root / "arms.json").read_bytes())
        self.repin(issue, "arms", {**arms, "feedback": mode})
        plan = self.shell("plan", "--issue", issue)
        opened = self.shell("open", "--issue", issue, "--plan-sha256", plan["plan_sha256"],
                            "--session", self.session)
        initial = self.shell("packet", "--session", self.session, "--revision", 0)
        status = self.shell("status", "--session", self.session)
        outcome = self.candidate(language([TRIPLE]))
        packet = self.shell("packet", "--session", self.session, "--revision", 1)
        self.assertEqual(outcome.get("feedback"), expected)
        self.assertEqual(packet["feedback"], expected)
        self.assertEqual(outcome["status"], "recorded")
        self.assertEqual(opened["base"], initial["feedback"])
        self.assertEqual(status["base"], initial["feedback"])
        self.assertEqual(self.candidate(language([TRIPLE])), outcome)
        for public in (opened, status, outcome, packet):
            for secret in (b'"confirmed"', b'"counterexample"', b'"expanded"', b'"credit":{', b'"tasks"'):
                self.assertNotIn(secret, raw(public))
        recorded = json.loads((self.session / "runs/first/results.json").read_bytes())[0]
        self.assertEqual(recorded["status"], "found")
        self.assertTrue(recorded["feedback"])

    @unittest.skipUnless(NATIVE, "set PLG_NATIVE to the built CLI")
    def test_deadline_charges_completed_native_search_with_withheld_result(self):
        from language_revise import dispatch, parser
        task = self.triple_task()
        issue = self.issue([task])
        start = perf_counter()
        clean_plan = self.open(issue)
        # The full clean opening bounds each invocation in that sample. Round it
        # up to the issue format's integral seconds. The interruption below is
        # synchronized on completion, independent of subsequent scheduler load.
        elapsed = perf_counter() - start
        deadline = math.ceil(elapsed)
        allocation = clean_plan["allocations"]
        real_deadline = allocation["deadline"]["value"]
        allocation["deadline"].update(value=deadline, basis="measurement",
            reason="Rounded-up wall time of the preceding clean plan and open",
            evidence=f"Same fixture completed in {elapsed:.6f} seconds")
        self.repin(issue, "limits", allocation)
        self.session = self.root / "withheld-session"
        plan = self.shell("plan", "--issue", issue)
        args = parser().parse_args(["open", "--issue", str(issue), "--plan-sha256", plan["plan_sha256"],
                                    "--session", str(self.session)])
        withheld = self.root / "withheld.json"
        run = subprocess.run

        def delayed(command, *, timeout, **kwargs):
            self.assertEqual(timeout, deadline)
            done = run(command, timeout=real_deadline, **kwargs)
            if (command[1:3] == ["loop", "learn"]
                    and command[command.index("--max-work") + 1] != "0"):
                self.assertEqual(done.returncode, 1, (done.stdout, done.stderr))
                withheld.write_bytes(done.stdout)
                raise subprocess.TimeoutExpired(command, timeout)
            return done

        with patch("subprocess.run", side_effect=delayed):
            dispatch(args)
        base, = json.loads((self.session / "runs/base/results.json").read_bytes())
        self.assertTrue(withheld.is_file(), "native result must be saved before withholding delivery")
        actual = json.loads(withheld.read_bytes())["detail"]["usage"]
        self.assertEqual(base["status"], "stopped")
        self.assertIn("deadline", base["reason"])
        self.assertGreater(actual["work"], 0)
        self.assertGreaterEqual(base["native_work"], actual["work"])
        self.assertGreaterEqual(base["native_cells"], actual["cells"])
        self.assertEqual(len(base["attempts"]), 1)
        self.assertEqual(base["attempts"][0]["reserved"], {"work": base["native_work"],
                                                          "cells": base["native_cells"]})
        self.assertIsNone(base["attempts"][0]["usage"])

    @unittest.skipUnless(NATIVE, "set PLG_NATIVE to the built CLI")
    def test_audit_timeout_keeps_replayed_qualification_in_raw_score(self):
        from language_credit import score_comparison
        from language_revise import dispatch, parser
        task = self.triple_task()
        issue = self.issue([task])
        self.open(issue)
        clean = self.candidate(language([TRIPLE]))["tasks"][0]
        self.assertEqual(clean["status"], "found")

        self.trial_credit(issue)
        self.session = self.root / "credit-session"
        plan = self.open(issue)
        args = parser().parse_args(["candidate", "--session", str(self.session), "--revision", "0",
            "--id", "audit", "--file", str(self.root / "candidate.json")])
        task_dir = self.session / "runs" / "audit" / task["id"]
        qualification = task_dir / "qualification"
        withheld = task_dir / "withheld-audit.json"
        run = subprocess.run

        def delayed(command, *, timeout, **kwargs):
            done = run(command, timeout=timeout, **kwargs)
            if command[1:3] == ["loop", "evaluate"] and "--input=1,0" in command:
                self.assertTrue((qualification / "original.zcve.receipt.json").is_file())
                self.assertTrue((qualification / "capture-reference.zcve.receipt.json").is_file())
                self.assertEqual(done.returncode, 0, done.stderr)
                withheld.write_bytes(done.stdout)
                raise subprocess.TimeoutExpired(command, timeout)
            return done

        with patch("subprocess.run", side_effect=delayed):
            result = dispatch(args)
        self.assertEqual(json.loads(withheld.read_bytes())["status"], "evaluated")
        replay = run([NATIVE, "transform", "replay", "--original", self.root / "original.zcve",
                      "--candidate", qualification / "candidate.zcve", "--receipt",
                      qualification / "original.zcve.receipt.json", "--max-input-tuples",
                      str(plan["allocations"]["rows"]["value"])], capture_output=True, check=True)
        self.assertEqual(json.loads(replay.stdout)["status"], "replayed")
        self.assertEqual(result["status"], "found")
        row = result["tasks"][0]
        self.assertEqual((row["candidate_sha256"], row["rank"], row["native_work"], row["native_cells"]),
                         (clean["candidate_sha256"], clean["rank"], clean["native_work"], clean["native_cells"]))
        self.assertEqual(row["attempts"][-1]["status"], "qualified")
        self.assertEqual(row["credit"]["status"], "credit-unknown")
        self.assertIn("deadline", row["credit"]["reason"])
        # Ordinal (1,0) is the sole label not already collected by the learner.
        self.assertEqual(row["cost"]["audit_labels"], 0)
        self.assertEqual(row["cost"]["audit_labels_attempted"], 1)
        ident = task["id"]
        arms = {arm: {ident: clean} for arm in ("random", "first_random", "greedy", "base")}
        arms["generated"] = {ident: row}
        score = score_comparison([ident], {ident: task["family"]}, arms, [ident])
        self.assertEqual(score["qualified_raw"]["generated"], 1)
        self.assertEqual(score["rivals"]["base"]["credited_gains"], [])

    @unittest.skipUnless(NATIVE, "set PLG_NATIVE to the built CLI")
    def test_reserved_word_is_refused_before_native(self):
        issue = self.issue([self.triple_task()])
        self.open(issue)
        response = self.candidate(language([{**TRIPLE, "id": "plus"}]), code=2)
        self.assertEqual(response["status"], "policy-refused")
        self.assertIn("reserved", response["reason"])
        run = self.session / "runs/first"
        self.assertEqual(sorted(p.name for p in run.iterdir()), ["results.json"])
        self.assertEqual([(r["task"], r["status"]) for r in response["tasks"]], [("triple_plus", "not-run")])
        self.assertEqual(self.shell("status", "--session", self.session)["status"], "development")

    @unittest.skipUnless(NATIVE, "set PLG_NATIVE to the built CLI")
    def test_native_rank_respects_exact_root_allowance(self):
        issue = self.issue([self.triple_task()])
        self.limits(issue, "Allow the first fitting four-node syntax at its independently counted rank.", roots=13)
        self.open(issue)
        row = self.candidate(language([TRIPLE]))["tasks"][0]
        self.assertEqual((row["status"], row["rank"]), ("found", 13))

    @unittest.skipUnless(NATIVE, "set PLG_NATIVE to the built CLI")
    def test_rank_below_witness_is_open(self):
        issue = self.issue([self.triple_task()])
        self.limits(issue, "Stop one root before the first fitting term at rank 13.", roots=12)
        self.open(issue)
        row = self.candidate(language([TRIPLE]), code=2)["tasks"][0]
        self.assertEqual(row["status"], "stopped")
        self.assertIn("rank 13", row["reason"])

    @unittest.skipUnless(NATIVE, "set PLG_NATIVE to the built CLI")
    def test_credit_is_off_by_default_without_disabling_replay(self):
        self.open(self.issue([self.triple_task()]))
        row = self.candidate(language([TRIPLE]))["tasks"][0]
        self.assertEqual(row["status"], "found")
        self.assertNotIn("credit", row)
        self.assertNotIn("audit_labels", row["cost"])
        self.assertTrue(any(a["status"] == "qualified" for a in row["attempts"]))

    def test_automatic_search_is_off_by_default(self):
        model = language(size=5, operators=("and", "or", "not"), start="Bool")
        self.open(self.issue(base=model))
        refused = self.shell("search", "--session", self.session, "--revision", 0,
                             "--proposer", "symbolic", code=2)
        self.assertEqual(refused["status"], "experimental-disabled")
        self.assertEqual(self.shell("packet", "--session", self.session, "--revision", 0)["tried"], [])
        selected = self.shell("search", "--session", self.session, "--revision", 0,
                              "--proposer", "symbolic", "--experimental")
        self.assertEqual(selected["status"], "admitted")


class FiniteControls(unittest.TestCase):
    def setUp(self):
        import problem_language
        import language_credit
        self.pl = problem_language
        self.credit = language_credit

    def test_order_preflight_and_raw_fault_tags(self):
        sub = definition("difference", ["sub", A, B], ("Int", "Int"))
        model = language([sub, TRIPLE])
        node = ["call", "difference", X, Y]
        self.assertEqual(self.pl.expand(node, model, 256, 32), ["sub", X, Y])
        self.assertEqual(self.pl.observe(["sub", X, X], [self.pl.INTEGER_MAX]), ("value", 0))
        overflow = ["sub", ["add", X, ["Int", "1"]], ["Int", "1"]]
        self.assertEqual(self.pl.observe(overflow, [self.pl.INTEGER_MAX])[0], "arithmetic")
        self.assertEqual(self.pl.observe(X, [2], INT)[0], "output-domain")
        with self.assertRaisesRegex(self.pl.Refusal, "expanded-node"):
            self.pl.expand(["call", "triple", ["call", "triple", X]], model, 12, 32)
        with self.assertRaisesRegex(self.pl.Refusal, "expanded-depth"):
            self.pl.expand(["call", "triple", X], model, 256, 2)

    def test_collision_faults_and_all_seven_rungs(self):
        overflow = definition("overflow", ["sub", ["add", A, ["Int", "1"]], ["Int", "1"]])
        rows = [(self.pl.INTEGER_MAX - 1,), (self.pl.INTEGER_MAX,)]
        try:
            review = self.pl.definition_review(overflow, rows)
        except self.pl.Refusal as error:
            self.fail(str(error))
        self.assertEqual(review["status"], "finite-checked")
        self.assertEqual(len(review["round_trips"]), 7)
        import ladder
        ctx = ladder.Context.from_data(review["context"])
        for rung, reading in review["round_trips"].items():
            parsed = ladder.parse(reading, rung, ctx)
            for (x,), defined, supplied_offset in itertools.product(rows, (True, False), (0, -1)):
                with self.subTest(rung=rung, x=x, defined=defined, offset=supplied_offset):
                    values = {"D": defined, "arg0": x, "out": x + supplied_offset}
                    fixture = {"domains": {"T": ["call"]},
                               "symbols": {k: {"rows": [[["call"], v]]} for k, v in values.items()}}
                    expected = (defined and supplied_offset == 0) if x < self.pl.INTEGER_MAX else not defined
                    self.assertEqual(ladder.evaluate(parsed, ctx, fixture), expected)
        import finite_program
        for capacity in (0, 4):
            with self.assertRaises(finite_program.BudgetStop):
                self.pl.observe(overflow["body"], rows[0], meter=finite_program.Work(capacity))
        exact_meter = finite_program.Work(5)
        self.assertEqual(self.pl.observe(overflow["body"], rows[0], meter=exact_meter),
                         ("value", self.pl.INTEGER_MAX - 1))
        self.assertEqual(exact_meter.used, 5)

    def test_reading_checker_requires_wrong_interpretations_to_fail(self):
        import ladder
        double = definition("double", ["add", A, A])
        evaluate = ladder.evaluate
        def allow_undefined(node, ctx, fixture):
            # An incorrect interpreter admits undefined even for the safe call double(1).
            if not fixture["symbols"]["D"]["rows"][0][1]:
                return True
            return evaluate(node, ctx, fixture)
        invert = definition("invert", ["not", A], args=("Bool",), result="Bool")
        with patch.object(ladder, "evaluate", side_effect=allow_undefined):
            # The integer case also has a structural residual. The finite Boolean
            # case independently requires the checker to try wrong interpretations.
            for word, rows in ((double, [(1,)]), (invert, [(True,), (False,)])):
                with self.subTest(word=word["id"]), self.assertRaisesRegex(self.pl.Refusal, "reading disagreement"):
                    self.pl.definition_review(word, rows)

    def test_undefined_integer_output_is_free_on_every_rung(self):
        import ladder
        one = ["Int", "1"]
        word = definition("increment_back", ["sub", ["add", A, one], one])
        row = (self.pl.INTEGER_MAX,)
        try:
            review = self.pl.definition_review(word, [row])
        except self.pl.Refusal as error:
            self.fail(str(error))
        self.assertEqual(review["observations"], [{"arguments": list(row), "status": "arithmetic", "value": None}])
        ctx = ladder.Context.from_data(review["context"])
        fixture = {"domains": {"T": ["call"]}, "symbols": {k: {"rows": [[["call"], v]]}
                   for k, v in {"arg0": row[0], "D": False, "out": -1}.items()}}
        self.assertEqual(set(review["round_trips"]), set(ladder.RUNGS))
        for rung, reading in review["round_trips"].items():
            self.assertTrue(ladder.evaluate(ladder.parse(reading, rung, ctx), ctx, fixture), rung)

        evaluate = ladder.evaluate
        def disallow_negative(node, ctx, fixture):
            symbols = fixture["symbols"]
            if not symbols["D"]["rows"][0][1] and symbols["out"]["rows"][0][1] < 0:
                return False
            return evaluate(node, ctx, fixture)
        with patch.object(ladder, "evaluate", side_effect=disallow_negative):
            with self.assertRaisesRegex(self.pl.Refusal, "reading disagreement"):
                self.pl.definition_review(word, [row])

    def test_fault_reading_rejects_an_unguarded_output_occurrence(self):
        import ladder
        word = definition("inc", ["add", A, ["Int", "1"]])
        parse = ladder.parse
        def restrict_output(text, rung, ctx):
            # Change the source graph once, before rendering its seven equivalent readings.
            if text == ctx.data["formula"]:
                text += " and (D(t) or (out(t) != 17))"
            return parse(text, rung, ctx)
        with patch.object(ladder, "parse", side_effect=restrict_output):
            with self.assertRaisesRegex(self.pl.Refusal, "undefined integer output"):
                self.pl.definition_review(word, [(self.pl.INTEGER_MAX,)])

    def test_fault_row_rejects_defined_at_any_integer_result(self):
        import ladder
        one = ["Int", "1"]
        word = definition("back", ["sub", ["add", A, one], one])
        # The mathematical RHS equals MAX on this fault. Also exercise a
        # fault-only carrier, where no successful row can trigger a shape check.
        fault = (self.pl.INTEGER_MAX,)
        parse = ladder.parse
        def omit_forward(text, rung, ctx):
            if text == ctx.data["formula"]:
                guard = f"(((arg0(t) + 1) <= {self.pl.INTEGER_MAX}))"
                text = text.replace(f"(D(t) => {guard})", "(D(t) => D(t))")
            return parse(text, rung, ctx)
        for rows in ([fault], [(self.pl.INTEGER_MAX - 1,), fault]):
            with self.subTest(rows=rows):
                try:
                    reading = self.pl.definition_review(word, rows)
                except self.pl.Refusal as error:
                    self.fail(str(error))
                self.assertEqual(reading["status"], "finite-checked")
                with patch.object(ladder, "parse", side_effect=omit_forward):
                    with self.assertRaisesRegex(self.pl.Refusal, "reading disagreement"):
                        self.pl.definition_review(word, rows)

    def test_defined_integer_rung_excludes_a_second_result(self):
        import ladder
        one = ["Int", "1"]
        word = definition("back", ["sub", ["add", A, one], one])
        rows = [(self.pl.INTEGER_MAX - 1,), (self.pl.INTEGER_MAX,)]
        try:
            reading = self.pl.definition_review(word, rows)
        except self.pl.Refusal as error:
            self.fail(str(error))
        self.assertEqual(reading["status"], "finite-checked")
        parse = ladder.parse
        def extra_result(text, rung, ctx):
            if text == ctx.data["formula"]:
                text = text.replace("out(t) = ((arg0(t) + 1) - 1)",
                                    "((out(t) = ((arg0(t) + 1) - 1)) or (out(t) = -1))")
            return parse(text, rung, ctx)
        with patch.object(ladder, "parse", side_effect=extra_result):
            with self.assertRaisesRegex(self.pl.Refusal, "reading disagreement"):
                self.pl.definition_review(word, rows)

    def test_receipt_requires_typed_rows_in_issued_order(self):
        from language_confirmation import mathematical
        from problem_language import Refusal
        with tempfile.TemporaryDirectory() as name:
            archive = Path(name)
            arm = archive / "generated"
            arm.mkdir()
            original = {"task": "card", "rank": 1, "status": "found"}
            path = arm / "results.json"
            path.write_bytes(raw([original]))
            value = {"tasks": ["card"], "files": {"generated/results.json": pin(path)["sha256"]},
                     "attempts": {"generated": {"card": {**original, "rank": True}}}}
            with self.assertRaisesRegex(Refusal, "bound task rows"):
                mathematical(value, archive)
            value["files"] = {}  # historical inline row, bound to its manifest key
            value["attempts"]["generated"]["card"] = {**original, "task": "other"}
            with self.assertRaisesRegex(Refusal, "issued task order"):
                mathematical(value, archive)

    def test_joint_port_indices_are_typed_in_the_recorded_syntax(self):
        from language_joint import matches_surface
        self.assertTrue(matches_surface(["port", 1], ["port", 1], {}))
        for actual in (["port", 1], ["port", True]):
            self.assertFalse(matches_surface(["port", True], actual, {}))

    def test_receipt_metadata_names_remain_task_identities(self):
        from language_confirmation import mathematical
        for name in ("echo", "card", "time", "seconds", "peak_memory", "path"):
            row = {"task": name, "status": "refuted", "counterexample": {"ordinal": 1}}
            receipt = {"tasks": [name], "attempts": {"generated": {name: row}}, "families": {name: "fixture"}}
            with self.subTest(name=name):
                self.assertEqual(mathematical({**receipt, "files": {}}, Path(".")), receipt)

    def test_joint_comparison_relocates_only_transport_paths(self):
        from language_confirmation import file_ledger, mathematical
        from problem_language import Refusal
        def receipt(archive, rank):
            directory = archive / "generated" / "card"
            directory.mkdir(parents=True)
            endpoint = directory / "receipt.json"
            endpoint.write_bytes(b"model")
            base = directory / "base.json"
            base.write_bytes(raw({"source": pin(endpoint), "target": pin(endpoint)}))
            req = directory / "language-request.json"
            req.write_bytes(raw({"base": pin(base), "values": {}}))
            card = directory / "judge/replay-cards/one.json"
            card.parent.mkdir(parents=True)
            binding = {**pin(endpoint), "path": str(endpoint)}
            card.write_bytes(raw({"source": binding, "target": binding, "decoder": {"rank": rank}}))
            row = {"task": "card", "plan": {"request": {**pin(req), "path": str(req)}}, "replays": [
                {"card": str(card), "card_sha256": pin(card)["sha256"], "design": {"choices": {"time": rank}}}]}
            return {"tasks": ["card"], "files": {}, "attempts": {"generated": {"card": row}}}
        with tempfile.TemporaryDirectory() as name:
            original, fresh, different = [Path(name) / d for d in ("old", "new", "changed")]
            old = mathematical(receipt(original, 1), original)
            self.assertIn("generated/card/receipt.json", file_ledger(original))
            same = receipt(fresh, 1)
            self.assertEqual(old, mathematical(same, fresh))
            self.assertNotEqual(old, mathematical(receipt(different, 2), different))
            replay = same["attempts"]["generated"]["card"]["replays"][0]
            card = Path(replay["card"])
            changed = json.loads(card.read_bytes())
            changed["decoder"]["rank"] += 1
            card.write_bytes(raw(changed))
            with self.assertRaisesRegex(Refusal, "digest differs"):
                mathematical(same, fresh)
            replay["card_sha256"] = pin(card)["sha256"]
            self.assertNotEqual(old, mathematical(same, fresh))
            changed["source"]["path"] = str(card.parent / "other" / "endpoint")
            card.write_bytes(raw(changed))
            replay["card_sha256"] = pin(card)["sha256"]
            with self.assertRaisesRegex(Refusal, "source differs"):
                mathematical(same, fresh)
            endpoint = fresh / "generated/card/receipt.json"
            changed["source"]["path"] = str(endpoint)
            card.write_bytes(raw(changed))
            replay["card_sha256"] = pin(card)["sha256"]
            endpoint.write_bytes(b"other model")
            with self.assertRaisesRegex(Refusal, "digest differs"):
                mathematical(same, fresh)

    def test_empty_reading_carrier_is_open(self):
        reading = self.pl.definition_review(TRIPLE, [])
        self.assertEqual(reading["status"], "open")
        self.assertEqual(reading["reason"], "unbound reading scope")

    def test_safe_interval_sides_preserve_underflow(self):
        word = definition("previous", ["sub", A, ["Int", "1"]])
        low = self.pl.INTEGER_MIN
        try:
            reading = self.pl.definition_review(word, [(low,), (low + 1,)])
        except self.pl.Refusal as error:
            self.fail(str(error))
        self.assertEqual(reading["status"], "finite-checked")
        self.assertIn(str(low), reading["statement"])
        self.assertNotIn(str(self.pl.INTEGER_MAX), reading["statement"])
        self.assertEqual([(r["status"], r["value"]) for r in reading["observations"]],
                         [("arithmetic", None), ("value", low)])

    def test_native_reserved_name_contract(self):
        import re
        rust = HERE.parents[1] / "crates/zeno-fcis-loop-doors/src"
        expr = (rust / "expr.rs").read_text().split("pub const RESERVED", 1)[1].split("];", 1)[0]
        primitive = (rust / "learn.rs").read_text().split("fn primitive_name(", 1)[1].split("impl Primitive", 1)[0]
        expected = set(re.findall(r'"([a-z_]+)"', expr + primitive))
        self.assertEqual(self.pl.NATIVE_RESERVED, expected)
        profile = {"ports": [], "literals": [], "operators": ["add"]}
        limits = {"surface_nodes": 4, "definitions": 1, "body_nodes": 5}
        for name in expected:
            with self.subTest(name=name), self.assertRaisesRegex(self.pl.Refusal, "reserved"):
                self.pl.admit(language([{**TRIPLE, "id": name}]), profile, limits)

    def test_native_declaration_preserves_formal_order(self):
        from language_learn import declaration
        body = definition("difference", ["sub", A, B], ("Int", "Int"))
        task = {"ports": [{"name": "a", "domain": INT}, {"name": "b", "domain": INT}], "output": INT}
        native = declaration(task, language([body]), [])
        self.assertEqual(native["primitives"][0]["body"], "(p0 - p1)")
        self.assertEqual([p["name"] for p in native["primitives"][0]["parameters"]], ["p0", "p1"])

    def test_local_projection_is_by_binding_identity(self):
        from language_joint import binding_sites, projection
        scopes = binding_sites(["list", ["let", "v", ["const", 0], ["shared", "h"]],
                                ["let", "v", ["const", 1], ["shared", "h"]]])["h"]
        args = {"x": {"p": (0, 1)}, "z": {}}
        with self.assertRaisesRegex(self.pl.Refusal, "different binders"):
            projection({"kind": "Int", "path": ["local", "v"]}, scopes, "g: D x Y' -> Y", args, INT)
        with self.assertRaisesRegex(self.pl.Refusal, "unissued projection"):
            projection({"kind": "Int", "path": ["x", "variables", "private"]}, scopes,
                       "g: D x Y' -> Y", args, INT)
        with self.assertRaisesRegex(self.pl.Refusal, "shadowed decoder local"):
            binding_sites(["let", "x", ["const", 0], ["shared", "h"]])

    def test_frozen_denominator_contains_stops_and_failures(self):
        names = ("base", "generated", "random", "first_random", "greedy")
        tasks = {"a": "first_family", "b": "second_family"}
        rows = {name: {"a": {"status": "stopped"}, "b": {"status": "certified-empty"}} for name in names}
        value = self.credit.score_comparison(list(tasks), tasks, rows, list(tasks))
        self.assertEqual(value["raw_denominator"], 2)
        self.assertEqual(value["eligible_denominator"], 2)
        self.assertEqual(value["status"], "transfer-not-demonstrated")
        rows["generated"]["a"] = {"status": "found", "native_work": 0}
        value = self.credit.score_comparison(list(tasks), tasks, rows, ["b"])
        self.assertEqual(value["qualified_raw"]["generated"], 1)
        self.assertEqual(value["qualified_eligible"]["generated"], 0)
        del rows["random"]["a"]
        with self.assertRaisesRegex(self.pl.Refusal, "missing or invalid comparison"):
            self.credit.score_comparison(list(tasks), tasks, rows, list(tasks))

    def test_freeze_binds_transitive_python_dependencies(self):
        from language_trial import REPO, bound_sources
        pins = bound_sources()
        name = "integrations/zal/zal_notation/core.py"
        for name in (name, "integrations/zal/zal_notation/__init__.py",
                     "integrations/zal/finite_library/prototype.py", "integrations/zal/ladder_en.json",
                     "tools/trace_game/resource_policy.py"):
            self.assertEqual(pins.get(name), pin(REPO / name)["sha256"])
        self.assertNotIn("integrations/zal/check_review_corpus.py", pins)

    def test_fixed_seed_and_issuer_template_lineage(self):
        from language_selection import digest, canonical, boolean_pairs, random_order
        from language_trial import SEED, generate_specs, public_catalogue
        public = public_catalogue()
        families = generate_specs(public)
        self.assertEqual(digest(canonical(families["gated_union"])),
                         "cef3135e7f7b9aea98a516d631719e5a430fd4ce403d82e11a84813ec27e40c2")
        self.assertEqual(digest(canonical(families["union_of_gate"])),
                         "4050a3323448d21967a3ab1f409b8e8b865550ebab4a0d5dcba1385ab2e4c8de")
        self.assertEqual(len({c["lineage"]["template_id"] for f in families.values() for c in f["cases"]}), 2)
        self.assertTrue(all(c["lineage"]["parent"] and c["lineage"]["seed"]
                            for f in families.values() for c in f["cases"]))
        libraries = boolean_pairs()[1]
        draw = random_order(libraries, SEED)
        expected = sorted(libraries, key=lambda lib: (digest(canonical([SEED, digest(canonical(lib))])),
                                                      digest(canonical(lib))))
        self.assertEqual(draw, expected)
        self.assertEqual(len({digest(canonical(lib)) for lib in draw}), 60)

    def test_exhaustive_tiny_chart(self):
        from functools import cache
        @cache
        def roots(size):
            if size == 1:
                return [X, Y]
            return [["add", a, b] for i in range(1, size - 1)
                    for a in roots(i) for b in roots(size - i - 1)]
        model = language(size=7)
        actual = list(self.pl.terms(model, ["Int", "Int"], 102))
        expected = list(itertools.chain.from_iterable(roots(i) for i in range(1, 8)))
        self.assertEqual(actual, expected)
        self.assertEqual(len(actual), 102)
        self.assertEqual([self.pl.syntax_rank(model, ["Int", "Int"], node) for node in actual],
                         list(range(1, len(actual) + 1)))
        mixed = language([TRIPLE], size=5, operators=("add", "lt", "and", "not"), start="Bool",
                         literals=[["Int", "0"], ["Int", "1"]])
        kinds = ["Bool", "Int"]
        count, _ = self.pl.chart(mixed, kinds)
        cut = mixed["grammar"]["surface_nodes"]
        roots = list(self.pl.terms(mixed, kinds, sum(count("Bool", n) for n in range(1, cut + 1))))
        self.assertEqual([self.pl.syntax_rank(mixed, kinds, node) for node in roots],
                         list(range(1, len(roots) + 1)))

    def test_boolean_pool_and_conditioned_selection(self):
        from language_selection import boolean_pairs, score, choose
        pool, pairs = boolean_pairs()
        self.assertEqual(len(pool), 12)
        self.assertEqual(len(list(itertools.combinations(pool, 2))), 66)
        self.assertEqual(len(pairs), 60)
        bank = [[["and", ["or", X, ["not", Y]], ["port", 2]]]]
        expected = min(pairs, key=lambda pair: score(pair, bank, 5))
        self.assertEqual(choose(pairs, bank, 5), expected)

    def test_leaks_are_task_local_and_stripped_preserves_operators(self):
        literals = [["Int", "0"], ["Int", "1"]]
        successor = definition("slot", ["add", A, ["Int", "1"]])
        random = definition("slot", ["sub", ["Int", "0"], A])
        base = language(operators=("add", "sub"), literals=literals)
        selected = language([successor], operators=base["operators"], literals=literals)
        sampled = language([random], operators=base["operators"], literals=literals)
        before = raw([selected, sampled])
        rows = list(itertools.product((0, 1), repeat=2))
        root = ["call", "slot", X]
        leak = self.credit.audit(sampled, ["call", "slot", ["Int", "0"]], ["Int", "Int"], rows,
                                 [("value", 0)] * len(rows), 10000, issued_literals=literals)
        self.assertEqual(leak["status"], "credit-refused")
        self.assertEqual(leak["forbidden_wirings"]["slot"], [[["Int", "0"]]])
        live = self.credit.audit(selected, ["add", root, Y], ["Int", "Int"], rows,
                                 [("value", a + 1 + b) for a, b in rows], 10000, issued_literals=literals)
        self.assertEqual(live["status"], "live")
        self.assertEqual(raw([selected, sampled]), before)
        other = self.credit.audit(sampled, ["sub", Y, root], ["Int", "Int"], rows,
                                  [("value", a + b) for a, b in rows], 10000, issued_literals=literals)
        self.assertEqual(other["status"], "live")
        self.assertEqual(raw([selected, sampled]), before)
        self.assertEqual(self.credit.stripped(selected), base)
        self.assertEqual(self.credit.stripped(sampled), base)

    def test_negated_and_composed_answer_values_lose_credit(self):
        rows = list(itertools.product((0, 1), repeat=2))
        identity = definition("identity", A)
        negative = definition("negative", ["sub", ["Int", "0"], A])
        model = language([identity, negative], operators=("add", "sub"), literals=[["Int", "0"]])
        full = ["add", X, Y]
        target = [("value", a + b) for a, b in rows]
        for node in (["call", "identity", full],
                     ["sub", ["Int", "0"], ["call", "negative", full]],
                     ["add", ["call", "identity", full], ["Int", "0"]]):
            result = self.credit.audit(model, node, ["Int", "Int"], rows, target, 10000, issued_literals=model["literals"])
            self.assertEqual(result["status"], "credit-refused")
            self.assertEqual(result["reason"], "call-value-can-encode-answer")


if __name__ == "__main__":
    unittest.main()
