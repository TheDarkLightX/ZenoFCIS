"""Session-ledger doors: candidates in, check verdicts stored, exits mirrored.

The suite pins the v2 contract: producers return minimal candidates, the
standalone check decides every verdict in its own process, and the ledger
stores, binds and replays the check's bytes. Producer records and
producer-selected statuses carry no authority.
"""
from copy import deepcopy
import hashlib
import itertools
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
CLI = HERE / "language_revise.py"
TABLE = HERE / "language_table.py"
NATIVE = os.environ.get("PLG_NATIVE")
INT = {"kind": "Int", "min": 0, "max": 1}
VERDICT_STATUSES = {"qualified", "card-qualified", "candidate-term-refuted",
                    "no-verdict"}
ENVELOPE_DISPOSITIONS = {"stopped", "not-run"}


def raw(value):
    return (json.dumps(value, sort_keys=True, separators=(",", ":")) + "\n").encode()


def pin(path):
    return {"path": path.name, "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}


def language(definitions=(), size=4, operators=("add",), start="Int", literals=()):
    return {"schema": "zal/problem-language/1", "profile": "scalar-strict/1",
            "types": ["Int", "Bool"], "literals": list(literals), "operators": list(operators),
            "definitions": list(definitions),
            "grammar": {"start": start, "surface_nodes": size,
                        "order": "size-production-children/1"}}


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

    def learn_task(self, nodes, domains=(INT, INT), output=None, task_id="task"):
        """A learn task with a draft table pin; `issue` derives the table."""
        abi = lambda d: {**d, "min": str(d["min"]), "max": str(d["max"])} if d["kind"] == "Int" else d
        out = output or {**INT, "max": 4}
        source = self.write(f"program-{task_id}.json",
                            {"inputs": list(map(abi, domains)),
                             "outputs": [abi(out)], "nodes": nodes,
                             "roots": [len(nodes) - 1]})
        original = self.root / f"original-{task_id}.zcve"
        subprocess.run([NATIVE, "loop", "encode", "--program", source, "--out", original],
                       capture_output=True, check=True)
        test = self.write(f"test-{task_id}.json", {"schema": "zal/language-test/1",
                                                   "kind": "learn", "relation": "exact"})
        rows = 1
        for d in domains:
            rows *= (d["max"] - d["min"] + 1) if d["kind"] == "Int" else 2
        return {"id": task_id, "family": "fixture", "lineage": {"template_id": "scalar"},
                "domain": list(domains),
                "ports": [{"name": n, "domain": d} for n, d in zip("xyz", domains)],
                "output": out, "test": pin(test),
                "adapter": {"kind": "learn", "original": pin(original), "width": "i128",
                            "initial_ordinals": [0, rows - 1],
                            "table": {"path": f"table-{task_id}.json", "sha256": "0" * 64}}}

    def triple_task(self):
        """3x+y over the 2x2 fixture domain."""
        return self.learn_task([["Input", 0], ["Input", 1], ["Add", 0, 0],
                                ["Add", 2, 0], ["Add", 3, 1]], task_id="triple_plus")

    def issue(self, tasks=(), base=None, profile=None, sealed_commitment="f" * 64,
              adapter="learn", *, allocations=None, arms=None, issue_name="issue"):
        base = base or language()
        caps = {"surface_nodes": base["grammar"]["surface_nodes"], "body_nodes": 7,
                "definitions": 2, "expanded_nodes": 256, "expanded_depth": 32,
                "rows": 8, "roots": 2048, "attempts": 2, "native_work": 2000000,
                "native_cells": 1000000, "reading_rows": 16, "deadline": 22}
        entries = {key: {"value": value, "unit": key, "basis": "fixture",
                         "reason": f"{key} fixture bound",
                         "evidence": "test_language_revise.py"}
                   for key, value in caps.items()}
        if allocations:
            self.assertTrue(allocations.keys() <= entries.keys())
            entries.update(allocations)
        default_ports = [{"name": "x", "domain": INT}, {"name": "y", "domain": INT}]
        ports = tasks[0]["ports"] if tasks else default_ports
        data = {"schema": "zal/language-issue/2", "class_id": "scalar",
                "question": "Which expression gives the required result?",
                "adapter": adapter,
                "test": pin(self.write("test.json", {"schema": "zal/language-test/1",
                                                     "kind": adapter, "relation": "exact"})),
                "dev": pin(self.write("tasks.json",
                                      {"schema": "zal/language-tasks/1", "tasks": list(tasks)})),
                "sealed_commitment": sealed_commitment,
                "base": pin(self.write("language-base.json", base)),
                "profile": pin(self.write("profile.json", profile or {
                    "schema": "scalar-strict/1", "ports": ports,
                    "operators": ["add", "sub", "lt", "eq", "and", "or", "not"],
                    "literals": base["literals"], "theory": "steps-over-integers"})),
                "limits": pin(self.write("limits.json", entries)),
                "arms": pin(self.write("arms.json", arms or {
                    "schema": "zal/language-arms/1", "feedback": "full",
                    "seed": "trial", "slots": []})),
                "tools": []}
        if NATIVE and adapter == "learn":
            target = self.root / "zeno-fcis"
            if not target.exists():
                shutil.copy2(NATIVE, target)
            data["tools"] = [pin(target)]
        path = self.write(f"{issue_name}.json", data)
        if adapter == "learn" and tasks:
            manifest = json.loads((self.root / "tasks.json").read_bytes())
            for i, task in enumerate(tasks):
                proc = subprocess.run([sys.executable, "-B", str(TABLE), "derive",
                                       "--issue", path, "--task", task["id"], "--out",
                                       self.root / task["adapter"]["table"]["path"]],
                                      capture_output=True)
                self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
                manifest["tasks"][i]["adapter"]["table"] = \
                    pin(self.root / task["adapter"]["table"]["path"])
            self.write("tasks.json", manifest)
            doc = json.loads(path.read_bytes())
            doc["dev"] = pin(self.root / "tasks.json")
            path = self.write(f"{issue_name}.json", doc)
        return path

    def open(self, issue, code=0):
        plan = self.shell("plan", "--issue", issue)
        reply = self.shell("open", "--issue", issue, "--plan-sha256",
                           plan["plan_sha256"], "--session", self.session, code=code)
        return plan, reply

    def candidate(self, value, rev=0, ident="first", code=0):
        return self.shell("candidate", "--session", self.session, "--revision", rev,
                          "--id", ident, "--file", self.write("candidate.json", value),
                          code=code)

    def joint_case(self, source, request_name, port_names, tweak=None):
        for path in source.iterdir():
            if path.is_file():
                (self.root / path.name).write_bytes(path.read_bytes())
        request = json.loads((self.root / request_name).read_bytes())
        if tweak:
            tweak(request)
        template = self.write(request_name, request)
        holes = {hole: [{"kind": "Int", "path": ["x", "variables", name]}
                        for name in port_names]
                 for hole in request["decoder"]["menus"]}
        bindings = self.write("holes.json",
                              {"schema": "zal/language-hole-ports/1", "holes": holes})
        dependencies = [request["base"]["path"], *set(request["values"].values())]
        base_card = json.loads((self.root / request["base"]["path"]).read_bytes())
        dependencies.extend(base_card[role]["path"] for role in ("source", "target"))
        ports = [{"name": f"v{i}", "domain": INT} for i in range(len(port_names))]
        test = self.write("joint-test.json", {"schema": "zal/language-test/1",
                                              "kind": "joint", "relation": "exact"})
        task = {"id": "joint_case", "family": "fixture",
                "lineage": {"template_id": "joint"},
                "domain": [p["domain"] for p in ports], "ports": ports,
                "output": INT, "test": pin(test),
                "adapter": {"kind": "joint", "request_template": pin(template),
                            "hole_ports": pin(bindings),
                            "dependencies": [pin(self.root / f)
                                             for f in sorted(set(dependencies))]}}
        profile = {"schema": "scalar-strict/1", "ports": ports, "operators": ["add"],
                   "literals": [], "theory": "steps-over-integers"}
        return task, profile

    def joint_issue(self, port_names=("p",), tweak=None, model=None):
        from test_shift_joint import STAY
        task, profile = self.joint_case(STAY, "positive.json", list(port_names), tweak)
        return self.issue([task], model or language(size=2), profile, adapter="joint")


# -- lifecycle -----------------------------------------------------------------

    def test_lifecycle_retries_stale_conflict_and_sealed_canary(self):
        canary = self.write("private.json", {"canary": "unique-sealed-family-48758"})
        commitment = hashlib.sha256(raw(["ab" * 32, pin(canary)["sha256"]])).hexdigest()
        issue = self.issue(sealed_commitment=commitment)
        plan, opened = self.open(issue)
        self.assertEqual(opened["status"], "opened")
        self.assertEqual(plan, self.shell("plan", "--issue", issue))
        packet = self.shell("packet", "--session", self.session, "--revision", 0)
        self.assertEqual(packet["revision"], 0)
        self.assertEqual(packet["public_question"],
                         json.loads(issue.read_bytes())["question"])
        first = self.candidate(language([TRIPLE]))
        self.assertEqual(first["status"], "recorded")
        self.assertEqual(first, self.candidate(language([TRIPLE])))
        self.assertEqual(self.candidate(language(), ident="other", code=2)["status"],
                         "stale")
        self.assertEqual(self.candidate(language(), code=2)["status"], "conflict")
        self.shell("seal", "--session", self.session, "--revision", 1)
        status = self.shell("status", "--session", self.session)
        output = raw([plan, packet, first, status])
        self.assertNotIn(b"unique-sealed-family", output)
        self.assertNotIn(b"private.json", output)
        self.assertEqual(status["revision"], 2)
        self.assertEqual(self.candidate(language(), rev=2, ident="other", code=2)
                         ["status"], "sealed")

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

    def test_changed_pins_duplicate_json_and_unreasoned_bounds(self):
        issue = self.issue()
        plan = self.shell("plan", "--issue", issue)
        (self.root / "test.json").write_bytes(b"{}")
        self.assertEqual(self.shell("open", "--issue", issue, "--plan-sha256",
                                    plan["plan_sha256"], "--session", self.session,
                                    code=2)["status"], "different-problem")
        self.issue()
        issue.write_bytes(issue.read_bytes().rstrip()[:-1] + b',"adapter":"learn"}\n')
        duplicate = self.shell("plan", "--issue", issue, code=2)
        self.assertEqual(duplicate["status"], "malformed")
        self.assertIn("duplicate JSON key: adapter", duplicate["reason"])
        for bound, reason in ((True, "reason"), (-1, "reason"), (1, "")):
            self.issue()
            limits = self.root / "limits.json"
            data = json.loads(limits.read_bytes())
            data["rows"].update(value=bound, reason=reason)
            self.write(limits.name, data)
            doc = json.loads(issue.read_bytes())
            doc["limits"] = pin(limits)
            self.write("issue.json", doc)
            self.assertEqual(self.shell("plan", "--issue", issue, code=2)["status"],
                             "malformed")

    def test_open_refuses_existing_directory_and_wrong_plan(self):
        issue = self.issue()
        plan = self.shell("plan", "--issue", issue)
        self.session.mkdir()
        self.assertEqual(self.shell("open", "--issue", issue, "--plan-sha256",
                                    plan["plan_sha256"], "--session", self.session,
                                    code=2)["status"], "conflict")
        other = self.issue(sealed_commitment="e" * 64, issue_name="issue-2")
        self.assertEqual(self.shell("open", "--issue", issue, "--plan-sha256",
                                    self.shell("plan", "--issue", other)["plan_sha256"],
                                    "--session", self.root / "s2",
                                    code=2)["status"], "different-problem")

    def test_admission_refusals_close_the_run(self):
        import language_revise as revise
        issue = self.issue()
        ctx = revise.issue_context(issue)
        # A candidate language outside the issued profile is refused by the
        # check's admission pass: the run closes with the refusal class.
        refused = language(operators=["div"])
        run, rows = revise.evaluate_run(ctx, refused, self.root / "run")
        self.assertEqual(run["result"]["status"], "policy-refused")
        self.assertEqual(rows, [])


# -- the check decides, not the producer ----------------------------------------

    @unittest.skipUnless(NATIVE, "set PLG_NATIVE to the built CLI")
    def test_producer_extra_candidate_fields_are_malformed(self):
        import language_learn
        import language_revise as revise
        issue = self.issue([self.triple_task()], language(size=7))
        plan, opened = self.open(issue)
        self.assertEqual(opened["status"], "opened")
        base_row = opened["tasks"][0]
        self.assertEqual(base_row["status"], "qualified")
        # A producer that slips a chosen status or its own evidence into the
        # candidate is answered by the check's malformed verdict, not adopted.
        original = revise.learns
        def adulterated(task, model, path, native, limits):
            candidate = original(task, model, path, native, limits)
            return {**candidate, "status": "found", "surface": [["port", 0]],
                    "rows": []}
        ctx = revise.issue_context(issue)
        directory = self.root / "adulterated"
        with patch.object(revise, "learns", adulterated):
            rows = revise.run_checks(ctx, language([TRIPLE], size=7), directory)
        row, = rows
        self.assertEqual(row["status"], "no-verdict")
        self.assertEqual(row["class"], "malformed")

    @unittest.skipUnless(NATIVE, "set PLG_NATIVE to the built CLI")
    def test_minimal_candidate_is_open_never_a_verdict(self):
        import language_learn
        import language_revise as revise
        issue = self.issue([self.triple_task()], language(size=7))
        ctx = revise.issue_context(issue)
        with patch.object(revise, "learns", return_value={"task": "triple_plus"}):
            rows = revise.run_checks(ctx, language(size=7), self.root / "run")
        row, = rows
        self.assertEqual((row["status"], row["class"]), ("no-verdict", "open"))
        self.assertNotIn("counterexample", row)

    @unittest.skipUnless(NATIVE, "set PLG_NATIVE to the built CLI")
    def test_stopped_producer_records_stopped_not_a_status(self):
        import language_learn
        import language_revise as revise
        from problem_language import Stopped
        issue = self.issue([self.triple_task()])
        ctx = revise.issue_context(issue)
        with patch.object(revise, "learns",
                          side_effect=Stopped("worker budget exhausted")):
            run, rows = revise.evaluate_run(ctx, language(), self.root / "run")
        row, = rows
        self.assertEqual(row["status"], "stopped")
        self.assertNotIn("verdict_sha256", row)
        results = json.loads((self.root / "run" / "results.json").read_bytes())
        self.assertEqual(results[0]["status"], "stopped")
        self.assertEqual(run["result"]["status"], "recorded")

    @unittest.skipUnless(NATIVE, "set PLG_NATIVE to the built CLI")
    def test_refuted_term_names_the_lowest_failing_row(self):
        import language_learn
        import language_revise as revise
        issue = self.issue([self.triple_task()], language(size=7))
        ctx = revise.issue_context(issue)
        from language_verdict.grammar import IssuedGrammar
        grammar = IssuedGrammar(language(size=7), ["Int", "Int"])
        rank = next(r for r in range(1, sum(grammar.shells) + 1)
                    if grammar.term(r) == ["add", X, Y])
        with patch.object(revise, "learns",
                          return_value={"task": "triple_plus", "rank": rank}):
            rows = revise.run_checks(ctx, language(size=7), self.root / "run")
        row, = rows
        self.assertEqual(row["status"], "candidate-term-refuted")
        lowest = row["counterexample"]
        self.assertEqual(lowest["ordinal"], 2)
        self.assertEqual(lowest["inputs"], {"x": 1, "y": 0})
        self.assertEqual(lowest["required"], 3)
        self.assertEqual([c["ordinal"] for c in row["confirmed"]], [0, 1])

    @unittest.skipUnless(NATIVE, "set PLG_NATIVE to the built CLI")
    def test_scalar_candidate_session_records_qualified(self):
        issue = self.issue([self.triple_task()], language(size=7))
        self.open(issue)
        reply = self.candidate(language([TRIPLE], size=7))
        self.assertEqual(reply["status"], "recorded")
        row, = reply["tasks"]
        self.assertEqual(row["status"], "qualified")
        results = json.loads((self.session / "runs/first/results.json").read_bytes())
        for r in results:
            self.assertIn(r["status"], VERDICT_STATUSES | ENVELOPE_DISPOSITIONS)


# -- tamper and determinism -------------------------------------------------------

    @unittest.skipUnless(NATIVE, "set PLG_NATIVE to the built CLI")
    def test_stored_verdict_replay_and_tamper(self):
        issue = self.issue([self.triple_task()], language(size=7))
        self.open(issue)
        reply = self.candidate(language([TRIPLE], size=7))
        self.assertEqual(reply["status"], "recorded")
        verdict = self.session / "runs/first/triple_plus/verdict.json"
        saved = verdict.read_bytes()
        # Re-running the check on stored inputs must reproduce stored bytes;
        # the packet readback replays every event. A changed verdict is
        # tampering.
        verdict.write_bytes(saved.replace(b"qualified", b"qualifie_", 1))
        self.assertEqual(self.shell("packet", "--session", self.session,
                                    "--revision", 1, code=2)["status"],
                         "different-problem")
        verdict.write_bytes(saved)
        self.assertEqual(self.shell("packet", "--session", self.session,
                                    "--revision", 1)["revision"], 1)
        candidate = self.session / "runs/first/triple_plus/candidate.json"
        saved = candidate.read_bytes()
        candidate.write_bytes(raw({"task": "triple_plus", "rank": 1}))
        self.assertEqual(self.shell("packet", "--session", self.session,
                                    "--revision", 1, code=3)["status"],
                         "trusted-disagreement")

    @unittest.skipUnless(NATIVE, "set PLG_NATIVE to the built CLI")
    def test_results_rows_cannot_be_rewritten(self):
        issue = self.issue([self.triple_task()], language(size=7))
        self.open(issue)
        self.candidate(language([TRIPLE], size=7))
        path = self.session / "runs/first/results.json"
        rows = json.loads(path.read_bytes())
        rows[0]["status"] = "found"
        path.write_bytes(raw(rows))
        self.assertEqual(self.shell("packet", "--session", self.session,
                                    "--revision", 1, code=2)["status"],
                         "different-problem")

    @unittest.skipUnless(NATIVE, "set PLG_NATIVE to the built CLI")
    def test_attempt_allocation_exhaustion_is_stopped(self):
        issue = self.issue([self.triple_task()], language(size=7),
                           allocations={"attempts": {"value": 1, "unit": "attempts",
                                                     "basis": "fixture",
                                                     "reason": "one attempt fixture",
                                                     "evidence": "test"}})
        self.open(issue)
        self.candidate(language([TRIPLE], size=7))
        self.assertEqual(self.candidate(language(), rev=1, ident="second", code=2)
                         ["status"], "stopped")


# -- masked arms -------------------------------------------------------------------

    def test_masked_arms_expose_only_recorded(self):
        for mode in ("verdict", "blind"):
            with self.subTest(mode=mode):
                self.setUp()
                issue = self.issue(arms={"schema": "zal/language-arms/1",
                                         "feedback": mode, "seed": "trial",
                                         "slots": []})
                _, opened = self.open(issue)
                self.assertEqual(opened["status"], "opened")
                # Masked arms never see task rows, opened inputs or producer
                # distinctions: at most the recorded statuses.
                self.assertNotIn("opened_inputs", opened)
                self.assertNotIn("tasks", opened)
                for row in opened["feedback"]:
                    self.assertIsInstance(row, str)


# -- joint -----------------------------------------------------------------------

    def test_joint_session_candidate_records_card_rows(self):
        issue = self.joint_issue()
        _, opened = self.open(issue)
        self.assertEqual(opened["status"], "opened")
        row, = opened["tasks"]
        self.assertIn(row["status"], VERDICT_STATUSES | ENVELOPE_DISPOSITIONS)

    def test_joint_executable_identity_whitelist(self):
        import language_revise as revise
        task, profile = self.joint_case(
            __import__("test_shift_joint", fromlist=["STAY"]).STAY,
            "positive.json", ["p"])
        twin = deepcopy(task)
        twin.update(id="twin", family="twin", lineage={"template_id": "twin"})
        twin["test"] = pin(self.write("same-test.json",
                                      json.loads((self.root / task["test"]["path"])
                                                 .read_bytes())))
        ctx = revise.issue_context(self.issue([task, twin], language(size=2), profile,
                                            adapter="joint"))
        self.assertEqual(ctx["plan"]["development_tasks"], 1)
        left, right = ctx["tasks"]
        self.assertEqual(revise.executable_key(ctx, left),
                         revise.executable_key(ctx, right))


# -- reading ---------------------------------------------------------------------

    @unittest.skipUnless(NATIVE, "set PLG_NATIVE to the built CLI")
    def test_render_reports_check_readings_per_word(self):
        issue = self.issue([self.triple_task()], language(size=7))
        self.open(issue)
        reply = self.candidate(language([TRIPLE], size=7))
        view = self.shell("render", "--session", self.session,
                          "--language", reply["language_key"], "--rung", "plain")
        self.assertEqual(view["status"], "reading-checked")
        self.assertEqual(view["reading_status"], "reading-checked")
        word, = view["definitions"]
        self.assertEqual(word["status"], "reading-checked")
        self.assertEqual(word["kind"], "reading")
        self.assertIn("plain", word["evidence"]["round_trips"])

    def test_render_unknown_language_is_unissued(self):
        self.open(self.issue())
        reply = self.shell("render", "--session", self.session, "--language", "0" * 64,
                           "--rung", "plain", code=2)
        self.assertEqual(reply["status"], "unissued")


# -- claims ------------------------------------------------------------------------

    def test_every_command_refuses_named_claims(self):
        from contextlib import redirect_stdout
        import io
        import language_revise as issuer
        from language_offer import GATED
        example = {"issue": "missing", "session": "missing", "file": "missing",
                   "revision": "0", "id": "one", "language": "0" * 64,
                   "plan-sha256": "0" * 64, "rung": "plain"}
        calls = {"plan": "issue", "open": "issue session plan-sha256",
                 "packet": "session revision", "candidate": "session revision id file",
                 "status": "session", "render": "session language rung",
                 "seal": "session revision"}
        for cmd, flags in calls.items():
            args = [v for k in flags.split() for v in ("--" + k, example[k])]
            for claim in GATED:
                stream = io.StringIO()
                with self.subTest(cmd=cmd, claim=claim), \
                        patch.object(sys, "argv",
                                     [str(CLI), cmd, *args, "--claim", claim]), \
                        redirect_stdout(stream):
                    self.assertEqual(issuer.main(), 2)
                    self.assertEqual(json.loads(stream.getvalue())["reason"],
                                     claim + " is not offered in 2.8")


if __name__ == "__main__":
    unittest.main()
