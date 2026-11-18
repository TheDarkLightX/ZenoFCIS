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
        self.assertEqual(len(review["definitions"][0]["round_trips"]), 7)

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
        calls = self.session / "runs" / "first" / "triple-plus" / "native" / "commands.json"
        arguments = [v for v in json.loads(calls.read_bytes()) if v[:2] == ["loop", "learn"]]
        work_caps = [int(v[v.index("--max-work") + 1]) for v in arguments]
        self.assertGreaterEqual(len(work_caps), 3)
        self.assertTrue(all(a > b for a, b in zip(work_caps, work_caps[1:])), work_caps)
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

    def test_collision_faults_and_all_seven_rungs(self):
        overflow = definition("overflow", ["sub", ["add", A, ["Int", "1"]], ["Int", "1"]])
        rows = [(self.pl.INTEGER_MAX - 1,), (self.pl.INTEGER_MAX,)]
        review = self.pl.definition_review(overflow, rows)
        self.assertEqual(review["status"], "finite-checked")
        self.assertEqual(len(review["round_trips"]), 7)
        self.assertEqual(len(review["guards"]), 2)
        import finite_program
        for capacity in (0, 4):
            with self.assertRaises(finite_program.BudgetStop):
                self.pl.observe(overflow["body"], rows[0], meter=finite_program.Work(capacity))
        exact_meter = finite_program.Work(5)
        self.assertEqual(self.pl.observe(overflow["body"], rows[0], meter=exact_meter),
                         ("value", self.pl.INTEGER_MAX - 1))
        self.assertEqual(exact_meter.used, 5)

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
        args = {"x": {"p"}, "z": set()}
        with self.assertRaisesRegex(self.pl.Refusal, "different binders"):
            projection({"kind": "Int", "path": ["local", "v"]}, scopes, "g: D x Y' -> Y", args)
        with self.assertRaisesRegex(self.pl.Refusal, "unissued projection"):
            projection({"kind": "Int", "path": ["x", "variables", "private"]}, scopes,
                       "g: D x Y' -> Y", args)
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
        del rows["random"]["a"]
        with self.assertRaisesRegex(self.pl.Refusal, "missing or invalid comparison"):
            self.credit.score_comparison(list(tasks), tasks, rows, list(tasks))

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
                                 [("value", 0)] * len(rows), 10000)
        self.assertEqual(leak["status"], "credit-refused")
        self.assertEqual(leak["forbidden_wirings"]["slot"], [[["Int", "0"]]])
        live = self.credit.audit(selected, ["add", root, Y], ["Int", "Int"], rows,
                                 [("value", a + 1 + b) for a, b in rows], 10000)
        self.assertEqual(live["status"], "live")
        self.assertEqual(raw([selected, sampled]), before)
        other = self.credit.audit(sampled, ["sub", Y, root], ["Int", "Int"], rows,
                                  [("value", a + b) for a, b in rows], 10000)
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
            result = self.credit.audit(model, node, ["Int", "Int"], rows, target, 10000)
            self.assertEqual(result["status"], "credit-refused")
            self.assertEqual(result["reason"], "call-value-can-encode-answer")


if __name__ == "__main__":
    unittest.main()
