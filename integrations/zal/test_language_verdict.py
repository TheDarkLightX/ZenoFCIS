"""The standalone check's contract: closure, determinism, ranks, exits.

Every gate here exercises `python3 -I -B language_verdict/__main__.py` as its
own process, the recorded module allowlist, and the closed verdict document.
The session ledger and producer modules are covered elsewhere; the check must
be a function of (issue, language, candidate) only.
"""
from copy import deepcopy
import hashlib
import itertools
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
CHECK = HERE / "language_verdict" / "__main__.py"
TABLE = HERE / "language_table.py"
NATIVE = os.environ.get("PLG_NATIVE")
INT = {"kind": "Int", "min": 0, "max": 1}
STATUSES = {"admitted", "qualified", "card-qualified", "reading-checked",
            "candidate-term-refuted", "no-verdict"}
# Producer modules must never appear in the check's loaded-module record.
PRODUCERS = {"problem_language", "language_io", "language_learn",
             "language_joint", "language_offer", "language_revise",
             "language_table"}


def raw(value):
    return (json.dumps(value, sort_keys=True, separators=(",", ":")) + "\n").encode()


def pin(path):
    return {"path": path.name, "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}


def language(definitions=(), size=4, operators=("add",), start="Int", literals=()):
    return {"schema": "zal/problem-language/1", "profile": "scalar-strict/1",
            "types": ["Int", "Bool"], "literals": list(literals),
            "operators": list(operators), "definitions": list(definitions),
            "grammar": {"start": start, "surface_nodes": size,
                        "order": "size-production-children/1"}}


def definition(name, body, args=("Int",), result="Int"):
    return {"id": name, "args": list(args), "result": result, "body": body}


X, Y = ["port", 0], ["port", 1]
A, B = ["arg", 0], ["arg", 1]


def evaluate(term, row):
    """The test's own strict interpreter: the brute-force oracle."""
    tag = term[0]
    if tag == "port":
        return row[term[1]]
    if tag == "Int":
        return int(term[1])
    if tag == "call":
        raise AssertionError("oracle takes expanded terms only")
    kids = [evaluate(child, row) for child in term[1:]]
    result = {"add": lambda: kids[0] + kids[1], "sub": lambda: kids[0] - kids[1],
              "lt": lambda: kids[0] < kids[1], "eq": lambda: kids[0] == kids[1],
              "and": lambda: kids[0] and kids[1], "or": lambda: kids[0] or kids[1],
              "not": lambda: not kids[0]}[tag]()
    if type(result) is int and not -(1 << 127) <= result <= (1 << 127) - 1:
        raise OverflowError
    return result


class Gate(unittest.TestCase):
    def setUp(self):
        self.scratch = tempfile.TemporaryDirectory()
        self.addCleanup(self.scratch.cleanup)
        self.root = Path(self.scratch.name)

    def write(self, name, value):
        path = self.root / name
        path.write_bytes(raw(value))
        return path

    def check(self, kind, issue, language_doc, candidate=None, cwd=None, code=None):
        args = [sys.executable, "-I", "-B", str(CHECK), kind, "--issue", str(issue),
                "--language", str(self.write("language.json", language_doc))]
        if candidate is not None:
            args += ["--candidate", str(self.write("candidate.json", candidate))]
        proc = subprocess.run(args, capture_output=True, cwd=cwd or self.root)
        doc = json.loads(proc.stdout)
        if code is not None:
            self.assertEqual(proc.returncode, code, (doc, proc.stderr))
        self.assertNotEqual(proc.returncode, 1)
        self.assertIn(doc["status"], STATUSES)
        return proc.returncode, doc

    def learn_task(self, nodes, domains=(INT, INT), output=None, *, y_max=None):
        abi = lambda d: {**d, "min": str(d["min"]), "max": str(d["max"])}
        out = output or {**INT, "max": 4}
        source = self.write("program.json", {"inputs": list(map(abi, domains)),
                                             "outputs": [abi(out)], "nodes": nodes,
                                             "roots": [len(nodes) - 1]})
        original = self.root / "original.zcve"
        subprocess.run([NATIVE, "loop", "encode", "--program", source, "--out", original],
                       capture_output=True, check=True)
        test = self.write("native-test.json", {"schema": "zal/language-test/1",
                                               "kind": "learn", "relation": "exact"})
        rows = len(list(itertools.product(*(range(d["min"], d["max"] + 1) if d["kind"] == "Int"
                                                  else (False, True) for d in domains))))
        return {"id": "task", "family": "fixture", "lineage": {"template_id": "scalar"},
                "domain": list(domains),
                "ports": [{"name": n, "domain": d} for n, d in zip("xy", domains)],
                "output": out, "test": pin(test),
                "adapter": {"kind": "learn", "original": pin(original), "width": "i128",
                            "initial_ordinals": [0, rows - 1],
                            "table": {"path": "table.json", "sha256": "0" * 64}}}

    def issue(self, tasks=(), base=None, profile=None, adapter="learn", *, allocations=None):
        base = base or language()
        caps = {"surface_nodes": base["grammar"]["surface_nodes"], "body_nodes": 7,
                "definitions": 2, "expanded_nodes": 256, "expanded_depth": 32,
                "rows": 8, "roots": 2048, "attempts": 2, "native_work": 2000000,
                "native_cells": 1000000, "reading_rows": 16, "deadline": 22}
        entries = {key: {"value": value, "unit": key, "basis": "fixture",
                         "reason": f"{key} fixture bound", "evidence": "test_language_verdict"}
                   for key, value in caps.items()}
        if allocations:
            entries.update(allocations)
        ports = tasks[0]["ports"] if tasks else [{"name": "x", "domain": INT},
                                                 {"name": "y", "domain": INT}]
        data = {"schema": "zal/language-issue/2", "class_id": "scalar",
                "question": "Which expression gives the required result?",
                "adapter": adapter,
                "test": pin(self.root / "native-test.json") if (self.root / "native-test.json").exists()
                else pin(self.write("test.json", {"schema": "zal/language-test/1",
                                                  "kind": adapter, "relation": "exact"})),
                "dev": pin(self.write("tasks.json",
                                      {"schema": "zal/language-tasks/1", "tasks": list(tasks)})),
                "sealed_commitment": "f" * 64,
                "base": pin(self.write("language-base.json", base)),
                "profile": pin(self.write("profile.json", profile or {
                    "schema": "scalar-strict/1", "ports": ports,
                    "operators": ["add", "sub", "lt", "eq", "and", "or", "not"],
                    "literals": base["literals"], "theory": "steps-over-integers"})),
                "limits": pin(self.write("limits.json", entries)),
                "arms": pin(self.write("arms.json", {"schema": "zal/language-arms/1",
                                                    "feedback": "full", "seed": "trial",
                                                    "slots": []})),
                "tools": []}
        if NATIVE and adapter == "learn":
            target = self.root / "zeno-fcis"
            os.link(NATIVE, target)
            data["tools"] = [pin(target)]
        return self.write("issue.json", data)

    def issue_with_table(self, task, base=None, profile=None, **kw):
        """Write the draft issue, derive the pinned table, then seal the pin."""
        draft = self.issue([task], base, profile, **kw)
        proc = subprocess.run([sys.executable, "-B", str(TABLE), "derive", "--issue", draft,
                               "--task", task["id"], "--out", self.root / "table.json"],
                              capture_output=True)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        manifest = json.loads((self.root / "tasks.json").read_bytes())
        manifest["tasks"][0]["adapter"]["table"] = pin(self.root / "table.json")
        self.write("tasks.json", manifest)
        doc = json.loads(draft.read_bytes())
        doc["dev"] = pin(self.root / "tasks.json")
        return self.write("issue.json", doc)

    def rank_of(self, grammar, term):
        for rank in itertools.count(1):
            if grammar.term(rank) == term:
                return rank


# -- the closed document and exit codes -------------------------------------

    def test_closed_document_envelope(self):
        issue = self.issue()
        code, doc = self.check("admission", issue, language(), code=0)
        self.assertEqual(doc["status"], "admitted")
        self.assertEqual(set(doc), {"schema", "kind", "status", "issue_sha256",
                                    "language_sha256", "candidate_sha256",
                                    "check_sha256", "loads", "evidence"})
        self.assertEqual(doc["kind"], "admission")
        self.assertIsNone(doc["candidate_sha256"])
        self.assertEqual(doc["issue_sha256"], hashlib.sha256(issue.read_bytes()).hexdigest())

    def test_every_refusal_is_two_or_three_never_one(self):
        issue = self.issue()
        cases = [
            ("admission", {"schema": "wrong"}, None),
            ("scalar", language(), {"task": "unissued"}),
            ("scalar", language(), {"task": "task", "rank": 0}),
            ("reading", language(), {"word": "missing"}),
            ("reading", language(), {"word": "x", "status": "found"}),
        ]
        for kind, model, candidate in cases:
            with self.subTest(candidate=candidate):
                _, doc = self.check(kind, issue, model, candidate)
                self.assertEqual(doc["status"], "no-verdict")
                self.assertEqual(doc["schema"], "zal/language-verdict/2")


# -- independence ------------------------------------------------------------

    @unittest.skipUnless(NATIVE, "set PLG_NATIVE to the built CLI")
    def test_no_producer_module_loads_for_any_kind(self):
        task = self.learn_task([["Input", 0], ["Input", 1], ["Add", 0, 0],
                                ["Add", 2, 0], ["Add", 3, 1]])
        issue = self.issue_with_table(task, language(size=7))
        for kind, candidate in (("admission", None),
                                ("scalar", {"task": "task", "rank": 1}),
                                ("reading", {"word": "none"})):
            with self.subTest(kind=kind):
                _, doc = self.check(kind, issue, language(size=7), candidate)
                self.assertFalse(set(doc["loads"]) & PRODUCERS, doc["loads"])

    def test_allowlist_is_exact_for_scalar_and_admission(self):
        issue = self.issue()
        for kind, candidate in (("admission", None), ("scalar", {"task": "task"})):
            with self.subTest(kind=kind):
                _, doc = self.check(kind, issue, language(), candidate)
                # The scalar and admission kinds resolve entirely inside the
                # package; the loads record must be empty, not just clean.
                self.assertEqual(doc["loads"], {})

    @unittest.skipUnless(NATIVE, "set PLG_NATIVE to the built CLI")
    def test_verdict_is_a_function_of_three_inputs_only(self):
        task = self.learn_task([["Input", 0], ["Add", 0, 0]], (INT,), {**INT, "max": 2})
        issue = self.issue_with_table(task, language(size=3),
                                      {"schema": "scalar-strict/1",
                                       "ports": task["ports"], "operators": ["add"],
                                       "literals": [], "theory": "steps-over-integers"})
        # A producer-looking run directory and a session record sit beside the
        # issue; a polluted candidate surface is supplied too. None can move
        # the verdict bytes.
        (self.root / "session" / "runs" / "first" / "task").mkdir(parents=True)
        (self.root / "session" / "runs" / "first" / "task" / "results.json").write_bytes(
            raw([{"task": "task", "status": "found"}]))
        candidate = {"task": "task", "rank": self.rank_of(
            __import__("language_verdict.grammar", fromlist=["x"]).IssuedGrammar(
                language(size=3), ["Int"]), ["add", X, X])}
        _, first = self.check("scalar", issue, language(size=3), candidate)
        elsewhere = tempfile.TemporaryDirectory()
        self.addCleanup(elsewhere.cleanup)
        _, second = self.check("scalar", issue, language(size=3), candidate,
                               cwd=Path(elsewhere.name))
        self.assertEqual(json.dumps(first, sort_keys=True), json.dumps(second, sort_keys=True))
        self.assertEqual(first["status"], "qualified")


# -- grammar ranks ------------------------------------------------------------

    def test_grammar_rank_parity_with_producer_enumerator(self):
        import problem_language as producer
        from language_verdict.grammar import IssuedGrammar
        grammars = [
            (language(size=3, operators=["add"]), ["Int", "Int"]),
            (language(size=4, operators=["add", "not"], start="Bool"), ["Bool"]),
            (language([definition("f", ["add", A, ["Int", "1"]])], size=5,
                      operators=["add"], literals=[["Int", "1"]]), ["Int"]),
        ]
        for model, kinds in grammars:
            with self.subTest(kinds=kinds, size=model["grammar"]["surface_nodes"]):
                issued = IssuedGrammar(model, kinds)
                _, shell = producer.chart(model, kinds)
                start = model["grammar"]["start"]
                expected = [term for size in range(1, model["grammar"]["surface_nodes"] + 1)
                            for term in shell(start, size)]
                self.assertEqual(sum(issued.shells), len(expected))
                for rank, term in enumerate(expected, 1):
                    self.assertEqual(issued.term(rank), term)
                    self.assertEqual(issued.read_term(term), term)


# -- scalar checking ----------------------------------------------------------

    def triple_issue(self):
        task = self.learn_task([["Input", 0], ["Input", 1], ["Add", 0, 0],
                                ["Add", 2, 0], ["Add", 3, 1]])
        base = language(size=7)
        return self.issue_with_table(task, base), base

    @unittest.skipUnless(NATIVE, "set PLG_NATIVE to the built CLI")
    def test_scalar_qualified_refuted_and_minimal(self):
        from language_verdict.grammar import IssuedGrammar
        issue, base = self.triple_issue()
        grammar = IssuedGrammar(base, ["Int", "Int"])
        good = self.rank_of(grammar, ["add", ["add", X, X], ["add", X, Y]])
        code, doc = self.check("scalar", issue, base, {"task": "task", "rank": good})
        self.assertEqual((code, doc["status"]), (0, "qualified"))
        self.assertEqual(doc["evidence"]["rank"], good)
        self.assertEqual(doc["evidence"]["rows"], 4)
        # The term x + y fits rows (0,0) and (0,1) but not (1,0): lowest
        # failing ordinal is 2 with the required and observed values named.
        bad = self.rank_of(grammar, ["add", X, Y])
        code, doc = self.check("scalar", issue, base, {"task": "task", "rank": bad})
        self.assertEqual((code, doc["status"]), (2, "candidate-term-refuted"))
        lowest = doc["evidence"]["lowest_failing_row"]
        self.assertEqual(lowest["ordinal"], 2)
        self.assertEqual(lowest["inputs"], {"x": 1, "y": 0})
        self.assertEqual(lowest["required"], 3)
        # Minimal evidence: a task-only candidate is open, never malformed.
        _, doc = self.check("scalar", issue, base, {"task": "task"})
        self.assertEqual((doc["status"], doc["evidence"]["class"]), ("no-verdict", "open"))
        # Producer vocabulary has no standing: extra fields refuse outright.
        for junk in ({"task": "task", "rank": good, "status": "found"},
                     {"task": "task", "rank": good, "surface": [["port", 0]]},
                     {"task": "task", "rank": good, "feedback": []}):
            _, doc = self.check("scalar", issue, base, junk)
            self.assertEqual((doc["status"], doc["evidence"]["class"]),
                             ("no-verdict", "malformed"), junk)
        _, doc = self.check("scalar", issue, base, {"task": "other", "rank": good})
        self.assertEqual(doc["evidence"]["class"], "malformed")

    @unittest.skipUnless(NATIVE, "set PLG_NATIVE to the built CLI")
    def test_exhaustive_scalar_universe_matches_brute_force(self):
        issue, base = self.triple_issue()
        from language_verdict.grammar import IssuedGrammar, expanded
        grammar = IssuedGrammar(base, ["Int", "Int"])
        table = json.loads((self.root / "table.json").read_bytes())["values"]
        rows = list(itertools.product((0, 1), repeat=2))
        limits = {"expanded_nodes": 256, "expanded_depth": 32}
        checked = 0
        for rank in range(1, sum(grammar.shells) + 1):
            term = grammar.term(rank)
            try:
                core = expanded(term, base, limits)
            except Exception:
                continue  # the check refuses the rank; no table comparison exists
            try:
                expected = all(evaluate(core, row) == required
                               for row, required in zip(rows, table))
            except OverflowError:
                expected = False
            _, doc = self.check("scalar", issue, base, {"task": "task", "rank": rank})
            want = "qualified" if expected else "candidate-term-refuted"
            self.assertEqual(doc["status"], want, (rank, term, doc))
            if not expected:
                first = next(i for i, (row, required) in enumerate(zip(rows, table))
                             if self._fails(core, row, required))
                self.assertEqual(doc["evidence"]["lowest_failing_row"]["ordinal"], first)
            checked += 1
        self.assertGreater(checked, 0)

    def _fails(self, core, row, required):
        try:
            return evaluate(core, row) != required
        except OverflowError:
            return True


# -- pinning and tamper -------------------------------------------------------

    @unittest.skipUnless(NATIVE, "set PLG_NATIVE to the built CLI")
    def test_changed_table_is_a_different_problem(self):
        issue, base = self.triple_issue()
        table = json.loads((self.root / "table.json").read_bytes())
        table["values"][0] = 1
        (self.root / "table.json").write_bytes(raw(table))
        _, doc = self.check("admission", issue, base)
        self.assertEqual((doc["status"], doc["evidence"]["class"]),
                         ("no-verdict", "different-problem"))

    @unittest.skipUnless(NATIVE, "set PLG_NATIVE to the built CLI")
    def test_table_check_command(self):
        issue, _ = self.triple_issue()
        proc = subprocess.run([sys.executable, "-B", str(TABLE), "check",
                               "--issue", issue, "--task", "task"], capture_output=True)
        self.assertEqual(proc.returncode, 0, proc.stdout)
        table = json.loads((self.root / "table.json").read_bytes())
        table["values"][0] ^= 1
        (self.root / "table.json").write_bytes(raw(table))
        manifest = json.loads((self.root / "tasks.json").read_bytes())
        manifest["tasks"][0]["adapter"]["table"] = pin(self.root / "table.json")
        self.write("tasks.json", manifest)
        doc = json.loads(issue.read_bytes())
        doc["dev"] = pin(self.root / "tasks.json")
        self.write("issue.json", doc)
        proc = subprocess.run([sys.executable, "-B", str(TABLE), "check",
                               "--issue", issue, "--task", "task"], capture_output=True)
        self.assertEqual(proc.returncode, 3, proc.stdout)


# -- i128 bounds ---------------------------------------------------------------

    @unittest.skipUnless(NATIVE, "set PLG_NATIVE to the built CLI")
    def test_intermediate_i128_overflow_is_arithmetic_not_a_value(self):
        ceiling = str((1 << 127) - 1)
        task = self.learn_task([["Input", 0]], (INT,), {**INT})
        base = language(size=3, operators=["add"], literals=[["Int", ceiling]])
        profile = {"schema": "scalar-strict/1", "ports": task["ports"],
                   "operators": ["add"], "literals": [["Int", ceiling]],
                   "theory": "steps-over-integers"}
        issue = self.issue_with_table(task, base, profile)
        from language_verdict.grammar import IssuedGrammar
        grammar = IssuedGrammar(base, ["Int"])
        rank = self.rank_of(grammar, ["add", ["Int", ceiling], ["Int", ceiling]])
        _, doc = self.check("scalar", issue, base, {"task": "task", "rank": rank})
        self.assertEqual(doc["status"], "candidate-term-refuted")
        self.assertEqual(doc["evidence"]["lowest_failing_row"]["observed"],
                         {"tag": "arithmetic", "value": None})


# -- reading ------------------------------------------------------------------

    @unittest.skipUnless(NATIVE, "set PLG_NATIVE to the built CLI")
    def test_reading_checked_and_minimal(self):
        issue, base = self.triple_issue()
        model = {**base, "definitions": [definition("triple",
                     ["add", ["add", A, A], A])]}
        _, doc = self.check("reading", issue, model, {"word": "triple"})
        self.assertEqual(doc["status"], "reading-checked")
        # One Int formal over the issued port values {0, 1}: two carriers.
        self.assertEqual(doc["evidence"]["rows"], 2)
        self.assertIn("round_trips", doc["evidence"])
        _, doc = self.check("reading", issue, model, {"word": "none"})
        self.assertEqual((doc["status"], doc["evidence"]["class"]), ("no-verdict", "open"))

    def test_reading_normal_form_must_agree_on_all_rungs(self):
        import ladder
        import problem_language as pl
        from language_verdict.reading import check_reading
        normal, parse = ladder.normal, ladder.parse
        baseline = [None]
        def recording(text, rung, ctx):
            answer = parse(text, rung, ctx)
            if baseline[0] is None:
                baseline[0] = answer
            return answer
        def divergent(ast, ctx):
            # ladder.admit consults normal during every parse; skew only the
            # re-parsed rung trees, never the baseline statement's tree.
            result = normal(ast, ctx)
            return result if ast is baseline[0] else ("not", result)
        word = definition("identity", A)
        with patch.object(ladder, "parse", recording), \
                patch.object(ladder, "normal", divergent):
            with self.assertRaisesRegex(pl.Refusal, "reading disagreement"):
                check_reading(word, [(0,), (1,)])
        # Unskewed, the same word and carrier pass every rung.
        reply = check_reading(word, [(0,), (1,)])
        self.assertEqual(reply["status"], "reading-checked")
        self.assertEqual(set(reply["round_trips"]), set(ladder.RUNGS))


# -- the named family judge -----------------------------------------------------

    def joint_issue(self):
        from test_shift_joint import STAY
        for path in STAY.iterdir():
            if path.is_file():
                (self.root / path.name).write_bytes(path.read_bytes())
        request_name = "positive.json"
        request = json.loads((self.root / request_name).read_bytes())
        template = self.write(request_name, request)
        holes = {hole: [{"kind": "Int", "path": ["x", "variables", name]}
                        for name in ("p",)]
                 for hole in request["decoder"]["menus"]}
        bindings = self.write("holes.json",
                              {"schema": "zal/language-hole-ports/1", "holes": holes})
        dependencies = [request["base"]["path"], *set(request["values"].values())]
        base_card = json.loads((self.root / request["base"]["path"]).read_bytes())
        dependencies.extend(base_card[role]["path"] for role in ("source", "target"))
        ports = [{"name": "v0", "domain": INT}]
        test = self.write("joint-test.json", {"schema": "zal/language-test/1",
                                              "kind": "joint", "relation": "exact"})
        task = {"id": "joint_task", "family": "fixture",
                "lineage": {"template_id": "joint"}, "domain": [INT], "ports": ports,
                "output": INT, "test": pin(test),
                "adapter": {"kind": "joint", "request_template": pin(template),
                            "hole_ports": pin(bindings),
                            "dependencies": [pin(self.root / f)
                                             for f in sorted(set(dependencies))]}}
        profile = {"schema": "scalar-strict/1", "ports": ports, "operators": ["add"],
                   "literals": [], "theory": "steps-over-integers"}
        return self.issue([task], language(size=2), profile, adapter="joint"), \
            language(size=2)

    def test_card_candidate_requires_menu_labels(self):
        issue, model = self.joint_issue()
        _, doc = self.check("card", issue, model, {"task": "joint_task", "designs": []})
        self.assertEqual((doc["status"], doc["evidence"]["class"]), ("no-verdict", "open"))
        code, doc = self.check("card", issue, model,
                               {"task": "joint_task",
                                "designs": [{"choices": {"d": "term-1-ff"}, "tables": {}}]})
        self.assertEqual((code, doc["status"], doc["evidence"]["class"]),
                         (2, "no-verdict", "malformed"))

    def test_card_judge_incomplete_coverage_cannot_agree(self):
        """Gemini seed: a Found card with incomplete coverage is not agreeing."""
        from language_verdict import joint
        self.assertTrue(joint.card_agrees([
            {"verdict": "Found", "coverage": {"completed": True}}]))
        self.assertFalse(joint.card_agrees(
            [{"verdict": "Found", "coverage": {"completed": False}}]))
        self.assertFalse(joint.card_agrees([{"verdict": "Found"}]))
        self.assertFalse(joint.card_agrees([
            {"verdict": "Found", "coverage": {"completed": True}},
            {"verdict": "Found", "coverage": {"completed": False}}]))
        self.assertFalse(joint.card_agrees([]))


# -- the claim door --------------------------------------------------------------

    def test_claim_refusals(self):
        from language_offer import GATED
        for claim in GATED:
            for script, args in ((CHECK, ["scalar", "--issue", "x", "--language", "y"]),
                                 (TABLE, ["check", "--issue", "x", "--task", "t"]),
                                 (HERE / "language_revise.py", ["plan", "--issue", "x"])):
                proc = subprocess.run([sys.executable, "-B", str(script), *args,
                                       "--claim", claim], capture_output=True)
                self.assertEqual(proc.returncode, 2, (script, claim, proc.stdout))
                self.assertEqual(json.loads(proc.stdout)["reason"],
                                 claim + " is not offered in 2.8")


if __name__ == "__main__":
    unittest.main()
