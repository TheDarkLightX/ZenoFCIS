"""Production doors and finite controls for the problem-language generator."""
import hashlib
import itertools
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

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
        entries = {key: {"value": value, "unit": key, "basis": "test fixture",
                         "reason": "Finite regression fixture and inherited learner allocation",
                         "evidence": "test_language_revise.py"}
                   for key, value in caps.items()}
        ports = [{"name": "x", "domain": INT}, {"name": "y", "domain": INT}]
        data = {"schema": "zal/language-issue/1", "class_id": "scalar",
                "question": "Which expression gives the required result?", "adapter": adapter,
                "test": pin(self.write("test.json", {"schema": "zal/language-test/1",
                                                     "kind": adapter, "relation": "exact"})),
                "dev": pin(self.write("tasks.json", {"schema": "zal/language-tasks/1", "tasks": list(tasks)})),
                "sealed_commitment": sealed_commitment, "base": pin(self.write("base.json", base)),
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

    def test_derived_reading_and_unchanged_test(self):
        plan = self.open(self.issue())
        result = self.candidate(language([TRIPLE]))
        self.assertEqual(result["test_key"], plan["test_key"])
        review = self.shell("render", "--session", self.session, "--language", result["language_key"],
                            "--rung", "precise")
        self.assertIn("plus", review["definitions"][0]["reading"])
        self.assertEqual(len(review["definitions"][0]["round_trips"]), 7)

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
        plan = self.open(self.issue([task]))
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
        original.write_bytes(b"lookalike")
        self.assertEqual(self.shell("status", "--session", self.session, code=2)["status"],
                         "different-problem")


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
        random = definition("slot", ["sub", A, A])
        base = language(operators=("add", "sub"), literals=literals)
        selected = language([successor], operators=base["operators"], literals=literals)
        sampled = language([random], operators=base["operators"], literals=literals)
        before = raw([selected, sampled])
        rows = list(itertools.product((0, 1), repeat=2))
        root = ["call", "slot", X]
        leak = self.credit.audit(sampled, root, ["Int", "Int"], rows,
                                 [("value", 0)] * len(rows), 10000)
        self.assertEqual(leak["status"], "credit-refused")
        self.assertIn([["Int", "0"]], leak["forbidden_wirings"]["slot"])
        live = self.credit.audit(selected, ["add", root, Y], ["Int", "Int"], rows,
                                 [("value", a + 1 + b) for a, b in rows], 10000)
        self.assertEqual(live["status"], "live")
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
            result = self.credit.audit(model, node, ["Int", "Int"], rows, target, 10000)
            self.assertEqual(result["status"], "credit-refused")
            self.assertEqual(result["reason"], "call-value-can-encode-answer")


if __name__ == "__main__":
    unittest.main()
