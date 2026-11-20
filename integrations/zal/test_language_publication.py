"""Public decisions must survive independent issue loading, replay and masking."""
from copy import deepcopy
import hashlib
import itertools
import json
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

import language_revise as ledger
import test_language_revise as fixtures
from test_language_revise import A, B, X, Y, INT, NATIVE, TRIPLE, definition, language, pin, raw
from test_shift_joint import STAY, GRID, filled, lookup, source_keys
from language_verdict import joint
from language_verdict.wire import Refusal, digest

CHECK = fixtures.HERE / "language_verdict" / "__main__.py"


def read(path):
    return json.loads(path.read_bytes())


def project(name):
    return ["get", ["get", ["var", "x"], ["const", "variables"]], ["const", name]]


def choice(rank, expression):
    return f"term-{rank}-{digest(raw(expression))}"


def stay_design():
    return {"choices": {"d": choice(1, project("p"))}, "tables": {"p": {"0": 0, "1": 1}}}


class Decisions(unittest.TestCase):
    setUp = fixtures.Production.setUp
    write = fixtures.Production.write
    shell = fixtures.Production.shell
    open = fixtures.Production.open
    issue = fixtures.Production.issue
    candidate = fixtures.Production.candidate
    learn_task = fixtures.Production.learn_task
    triple_task = fixtures.Production.triple_task
    joint_case = fixtures.Production.joint_case
    joint_issue = fixtures.Production.joint_issue

    def verdict(self, kind, issue, model, candidate=None):
        args = [sys.executable, "-I", "-B", str(CHECK), kind, "--issue", issue,
                "--language", self.write("submitted.json", model)]
        if candidate is not None:
            args += ["--candidate", self.write("input.json", candidate)]
        result = subprocess.run(args, capture_output=True)
        return result.returncode, json.loads(result.stdout)

    def repin(self, issue, field, value):
        root = read(issue)
        path = self.write(root[field]["path"], value)
        root[field] = pin(path)
        self.write(issue.name, root)

    def test_literal_card_matches_flat_judge(self):
        def with_literal(request):
            body = request["decoder"]["skeleton"][1]["variables"][1]
            data = ["shared", "d"]
            body["p"] = ["if", ["eq", ["const", data], ["list", *[["const", v] for v in data]]],
                         ["const", 0], ["shared", "d"]]
        issue = self.joint_issue(tweak=with_literal)
        code, doc = self.verdict("card", issue, language(size=2),
                                 {"task": "joint_case", "designs": [stay_design()]})
        self.assertEqual((code, doc["status"]), (2, "no-verdict"))
        row, = doc["evidence"]["designs"]
        self.assertEqual(list(row["bindings"].values()), ["Refuted"] * 3)

    @unittest.skipUnless(NATIVE, "requires PLG_NATIVE")
    def test_consistently_pinned_wrong_table_refused_at_every_door(self):
        model = language(size=1)
        task = self.learn_task([["Input", 1]])
        issue = self.issue([task], model)
        table = self.root / task["adapter"]["table"]["path"]
        table.write_bytes(raw({**read(table), "values": [0, 0, 1, 1]}))
        manifest = read(self.root / "tasks.json")
        manifest["tasks"][0]["adapter"]["table"] = pin(table)
        self.repin(issue, "dev", manifest)
        for kind, candidate in [("admission", None), ("scalar", {"task": "task", "rank": 1})]:
            with self.subTest(kind=kind):
                code, doc = self.verdict(kind, issue, model, candidate)
                self.assertEqual((code, doc["status"]), (3, "no-verdict"))
                self.assertIn("original", doc["evidence"]["reason"])
        for cmd, args in [("plan", []), ("open", ["--plan-sha256", "f"*64, "--session", self.session])]:
            with self.subTest(cmd=cmd):
                self.assertIn("original", self.shell(cmd, "--issue", issue, *args, code=3)["reason"])
        self.assertFalse(self.session.exists())

    @unittest.skipUnless(NATIVE, "requires PLG_NATIVE")
    def test_labels_come_only_from_the_verdict(self):
        task = self.learn_task([["Input", 0]], (INT,))
        issue = self.issue([task])
        ctx = ledger.issue_context(issue)
        def produce(working, *args):
            working["_table"][0] = 91
            working["id"] = "changed"
            return {"task": task["id"], "rank": 1}
        with patch.object(ledger, "learns", produce):
            run, rows = ledger.evaluate_run(ctx, language(), self.root / "run")
        self.assertEqual(run["result"]["status"], "recorded")
        self.assertEqual(rows[0]["confirmed"], [{"ordinal": i, "input": [i], "required": i}
                                                for i in range(2)])

    def test_card_bytes_survive_relocation_and_session_readback(self):
        issue = self.joint_issue()
        candidate = {"task": "joint_case", "designs": [stay_design()]}
        first = self.verdict("card", issue, language(size=2), candidate)
        self.assertEqual(first[0], 0)
        self.assertEqual(self.verdict("card", issue, language(size=2), candidate), first)
        _, opened = self.open(issue)
        self.assertEqual(opened["tasks"][0]["status"], "card-qualified")
        packet = self.shell("packet", "--session", self.session, "--revision", 0)
        self.assertEqual(packet["feedback"][0]["status"], "card-qualified")

    def test_render_requires_actual_admission_and_at_least_one_reading(self):
        self.open(self.issue())
        for i, (model, admission) in enumerate([(language(operators=["div"]), "no-verdict"),
                                                 (language(), "admitted")]):
            reply = self.candidate(model, rev=i, ident=f"a{i}", code=2 if i == 0 else 0)
            view = self.shell("render", "--session", self.session, "--language", reply["language_key"],
                              "--rung", "plain", code=2)
            self.assertEqual((view["admission"], view["reading_status"]), (admission, "not-run"))

    def test_joint_request_profile_and_exact_roles(self):
        for field in ("schema", "roles", "nonvacuity", "cost_binding"):
            with self.subTest(field=field):
                def change(req):
                    if field == "roles":
                        req["values"]["source"] = req["values"]["development"]
                    elif field == "schema":
                        req["schema"] = "other"
                    elif field == "cost_binding":
                        req["cost_binding"] = {"C": 9}
                    else:
                        base = self.root / req["base"]["path"]
                        base.write_bytes(raw({**read(base), "required": []}))
                        req["base"] = pin(base)
                issue = self.joint_issue(tweak=change)
                for kind, candidate in [("admission", None), ("card", {"task": "joint_case",
                                                                        "designs": [stay_design()]})]:
                    code, doc = self.verdict(kind, issue, language(size=2), candidate)
                    self.assertEqual((code, doc["status"]), (2, "no-verdict"))

    def test_joint_identity_includes_accepting_predicate(self):
        task, profile = self.joint_case(STAY, "positive.json", ["p"])
        twin = deepcopy(task)
        twin["id"] = "other"
        req = read(self.root / "positive.json")
        base = read(self.root / "base.json")
        base["source"]["accepting_output"]["program"]["expression"] = ["const", False]
        req["base"] = pin(self.write("other-base.json", base))
        adapter = twin["adapter"]
        adapter["request_template"] = pin(self.write("other-request.json", req))
        adapter["dependencies"] = [req["base"] if p["path"] == "base.json" else p
                                   for p in adapter["dependencies"]]
        issue = self.issue([task, twin], language(size=2), profile, adapter="joint")
        self.assertEqual(self.shell("plan", "--issue", issue)["development_tasks"], 2)
        outcomes = [self.verdict("card", issue, language(size=2), {"task": t["id"],
                     "designs": [stay_design()]})[1]["status"] for t in (task, twin)]
        self.assertEqual(outcomes, ["card-qualified", "no-verdict"])

    def test_closed_card_design_and_replay_bindings(self):
        path = self.joint_issue()
        for change in ("extra axis", "leading zero", "duplicate", "bool leaf"):
            d = stay_design()
            if change == "extra axis":
                d["tables"]["unissued"] = {}
            elif change == "leading zero":
                d["choices"]["d"] = d["choices"]["d"].replace("term-1-", "term-01-")
            elif change == "bool leaf":
                d["tables"]["p"]["0"] = False
            designs = [d, d] if change == "duplicate" else [d]
            with self.subTest(change=change):
                code, doc = self.verdict("card", path, language(size=2), {"task":"joint_case",
                                            "designs":designs})
                self.assertEqual((code, doc["status"], doc["evidence"].get("class")),
                                 (2, "no-verdict", "malformed"))

    def test_exact_imports_observed_after_positive_dispatch(self):
        # A fresh isolated interpreter observes module files across the repository,
        # independently of the check's own reporting or the current directory.
        import runpy
        common = {"language_verdict" + s for s in ("", ".cli", ".claims", ".grammar",
                                                    ".issue", ".model", ".wire")}
        joint_modules = set(("adt behavior behavior2 constructs diagnostics effects factory finite_evidence "
            "finite_program finite_resources param_templates problem_card resource_policy shift_cases "
            "shift_check shift_family shift_family_card shift_fibres shift_joint shift_reason_spec "
            "shift_reasons shift_repair shift_search shift_witness symmetry2 table_export typed2 workflow "
            "zal_notation").split()) | {"zal_notation." + s for s in
            "abstractions builtin core lens_library normalizer reasoning semantics sharing story syntax".split()}
        observer = """import sys,runpy,json
from pathlib import Path
script=Path(sys.argv[1]); sys.argv=sys.argv[1:]
try: runpy.run_path(str(script),run_name='__main__')
except SystemExit as result: code=result.code
print(json.dumps(sorted(n for n,m in sys.modules.items() if getattr(m,'__file__',None)
      and Path(m.__file__).resolve().is_relative_to(script.parents[3]))),file=sys.stderr)
raise SystemExit(code)
"""
        for adapter in ("learn","joint"):
            if adapter == "learn":
                if not NATIVE:
                    self.skipTest("requires PLG_NATIVE")
                issue = self.issue([self.learn_task([["Input", 0]], (INT,))])
                base = language()
                extra = {"language_verdict.original"}
                case = ("scalar", {"task": "task", "rank": 1}, {"language_verdict.scalar"})
            else:
                issue, base = self.joint_issue(), language(size=2)
                extra = joint_modules | {"language_verdict.joint"}
                case = ("card", {"task": "joint_case", "designs": [stay_design()]}, set())
            model = {**base, "definitions": [definition("identity", A)]}
            for kind, candidate, specific in [("admission",None,set()), case,
                    ("reading",{"word":"identity"},{"ladder","language_verdict.reading"})]:
                with self.subTest(adapter=adapter,kind=kind):
                    cmd = [sys.executable,"-I","-B","-c",observer,str(CHECK),kind,"--issue",str(issue),
                           "--language",str(self.write("language.json",model if kind=="reading" else base))]
                    if candidate:
                        cmd += ["--candidate",str(self.write("candidate.json",candidate))]
                    proc = subprocess.run(cmd,capture_output=True)
                    self.assertEqual(proc.returncode,0,proc.stdout)
                    observed = set(json.loads(proc.stderr))
                    self.assertEqual(observed, common | extra | specific)
                    self.assertEqual(set(json.loads(proc.stdout)["loads"]), observed)

    def limits(self, issue, reason, **overrides):
        limits = json.loads((self.root / "limits.json").read_bytes())
        for name, value in overrides.items():
            limits[name].update(value=value, reason=f"{name} = {value}. {reason}",
                                evidence=self.id())
        self.repin(issue, "limits", limits)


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


    def test_proposer_cannot_supply_a_test_digest(self):
        self.open(self.issue())
        injected = {**language(), "test_sha256": "0" * 64}
        rejected = self.candidate(injected, code=2)
        self.assertEqual(rejected["status"], "malformed")
        self.assertIn("unexpected fields", rejected["reason"])


    @unittest.skipUnless(NATIVE, "set PLG_NATIVE to the built CLI")
    def test_reserved_attempt_id_leaves_session_usable(self):
        self.open(self.issue([self.triple_task()]), code=2)
        state = (self.session / "state.json").read_bytes()
        for _ in range(2):  # Initial request and identical retry.
            refused = self.candidate(language([TRIPLE]), ident="base", code=2)
            self.assertEqual((refused["status"], refused["reason"]),
                             ("policy-refused", "reserved attempt ID: base"))
            self.assertEqual((self.session / "state.json").read_bytes(), state)
            self.assertEqual(list((self.session / "blobs").iterdir()), [])
        self.assertEqual(self.candidate(language([TRIPLE]))["status"], "recorded")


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
    def test_native_reserved_input_is_refused_during_plan(self):
        task = self.triple_task()
        task["ports"][0]["name"] = "ordinary"
        profile = {"schema": "scalar-strict/1", "ports": task["ports"], "operators": ["add"],
                   "literals": [], "theory": "steps-over-integers"}
        issue = self.issue([task], profile=profile)
        self.open(issue, code=2)
        task = read(self.root / "tasks.json")["tasks"][0]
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
                self.open(issue, code=2)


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
        self.assertEqual(self.candidate(proposal(body), rev=status["revision"], ident="fresh")["status"], "recorded")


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
                self.assertEqual(review.get("admission"), "no-verdict")
                self.assertEqual(review.get("reading_status"), "not-run")
                self.assertNotIn("definitions", review)


    @unittest.skipUnless(NATIVE, "set PLG_NATIVE to the built CLI")
    def test_reserved_word_is_refused_before_native(self):
        issue = self.issue([self.triple_task()])
        self.open(issue, code=2)
        response = self.candidate(language([{**TRIPLE, "id": "plus"}]), code=2)
        self.assertEqual(response["status"], "policy-refused")
        self.assertIn("reserved", response["reason"])
        run = self.session / "runs/first"
        self.assertFalse((run / "triple_plus").exists())
        self.assertEqual([(r["task"], r["status"]) for r in response["tasks"]], [("triple_plus", "not-run")])
        self.assertEqual(self.shell("status", "--session", self.session)["status"], "development")


    @unittest.skipUnless(NATIVE, "set PLG_NATIVE to the built CLI")
    def test_native_rank_respects_exact_root_allowance(self):
        issue = self.issue([self.triple_task()])
        self.limits(issue, "Allow the first fitting four-node syntax at its independently counted rank.", roots=13)
        self.open(issue, code=2)
        row = self.candidate(language([TRIPLE]))["tasks"][0]
        self.assertEqual((row["status"], read(self.session / "runs/first/triple_plus/verdict.json")["evidence"]["rank"]), ("qualified", 13))


    @unittest.skipUnless(NATIVE, "set PLG_NATIVE to the built CLI")
    def test_rank_below_witness_is_open(self):
        issue = self.issue([self.triple_task()])
        self.limits(issue, "Stop one root before the first fitting term at rank 13.", roots=12)
        self.open(issue, code=2)
        row = self.candidate(language([TRIPLE]), code=2)["tasks"][0]
        self.assertEqual((row["status"], row["class"]), ("no-verdict", "open"))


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
        self.open(issue, code=2)
        proposal = {**base, "definitions": [inc, predicate]}
        from problem_language import expand
        surface = ["call", "is_two", ["call", "inc", ["call", "inc", X]]]
        core = expand(surface, proposal, 2 * MAX_EXPANDED_DEPTH - 1, MAX_EXPANDED_DEPTH)
        self.assertEqual((term_depth(core), term_size(core)), (MAX_EXPANDED_DEPTH, 2 * MAX_EXPANDED_DEPTH - 1))
        reply = self.candidate(proposal, code=2)
        row, = reply["tasks"]
        self.assertEqual((reply["status"], row["status"]), ("recorded", "stopped"))
        diagnostic = json.loads((self.session / "runs/first/is_zero/proposal.json").read_bytes())
        self.assertEqual((diagnostic["status"], diagnostic["reason"]), ("stopped", "contained-result-json"))
        self.assertEqual(self.candidate(proposal, code=2), reply)
        small = {**base, "definitions": [definition("is_zero", ["eq", A, zero], result="Bool")]}
        self.assertEqual(self.candidate(small, rev=1, ident="fresh")["status"], "recorded")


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
        self.open(issue, code=2)
        proposal = {**base, "definitions": [definition("inc", body)]}
        first = self.candidate(proposal)
        row, = first["tasks"]
        witness = read(self.session / "runs/first/plus_two/verdict.json")["evidence"]
        self.assertEqual((first["status"], witness["surface"], term_size(witness["expanded"]),
                          term_depth(witness["expanded"])), ("recorded", ["call", "inc", ["call", "inc", X]], 245, 123))
        status = self.shell("status", "--session", self.session)
        self.assertEqual((status["status"], status["pending"]), ("development", None))
        packet = self.shell("packet", "--session", self.session, "--revision", 1)
        self.assertEqual((packet["remaining"], packet["feedback"]), (1, first["feedback"]))
        saved = (self.session / "state.json").read_bytes()
        self.assertNotIn(b'"expanded":', saved)
        self.assertEqual(self.candidate(proposal), first)
        render_args = ("render", "--session", self.session, "--language", first["language_key"], "--rung", "plain")
        view = self.shell(*render_args)
        self.assertEqual(view["adapter_outcomes"][0]["tasks"][0]["verdict_sha256"], row["verdict_sha256"])


    @unittest.skipUnless(NATIVE, "set PLG_NATIVE to the built CLI")
    def test_replayed_task_and_twelve_empty_shells_survive_state_round_trip(self):
        from problem_language import MAX_SURFACE
        bit = {"kind": "Bool"}
        echo = self.one_port_task("echo", bit, bit, bit, bit, [["Input", 0]])
        always = self.one_port_task("always_true", bit, bit, bit, bit, [["Input", 0], ["Eq", 0, 0]])
        base = language(size=MAX_SURFACE, operators=["not"], start="Bool")
        self.open(self.issue([echo, always], base, {"schema": base["profile"], "ports": echo["ports"],
                             "operators": ["not"], "literals": [], "theory": "steps-over-integers"}), code=2)
        result = self.candidate(base, code=2)
        self.assertEqual([r["status"] for r in result["tasks"]], ["qualified", "no-verdict"])
        self.assertNotIn("shells", result["tasks"][1])
        self.assertEqual(result["tasks"][1]["class"], "open")
        self.assertEqual(self.candidate(base, code=2), result)
        state = json.loads((self.session / "state.json").read_bytes())
        self.assertEqual(hashlib.sha256(raw(state["feedback"])).hexdigest(), state["events"][0]["feedback_hash"])
        self.assertEqual(self.shell("packet", "--session", self.session, "--revision", 1)["remaining"], 1)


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
        self.open(issue, code=2)
        blocked = self.candidate({**base, "definitions": [definition("double", ["add", A, A])]}, code=2)
        self.assertEqual(blocked["tasks"][0]["status"], "no-verdict")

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
        self.assertEqual(row["status"], "qualified")
        evidence = read(self.session / "runs/repair/meter/verdict.json")["evidence"]
        self.assertEqual(evidence["surface"], ["call", "scale", X])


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


    def one_port_task(self, ident, domain, abi, output, output_abi, nodes):
        return self.learn_task(nodes, (domain,), output, task_id=ident)


    @unittest.skipUnless(NATIVE,"requires PLG_NATIVE")
    def test_publication_is_closed_on_first_retry_packet_and_render(self):
        issue=self.issue([self.triple_task()],language(size=7))
        self.open(issue)
        model=language([TRIPLE],size=7)
        first=self.candidate(model)
        self.assertEqual(first,self.candidate(model))
        self.assertFalse({"cost","native_work","attempts","evaluation"} & first["tasks"][0].keys())
        run=self.session/"runs/first"
        results=run/"results.json"
        saved=results.read_bytes()
        held=run/"held"
        results.rename(held)
        def packet(code):
            return self.shell("packet","--revision",1,"--session",self.session,code=code)
        def render(code):
            return self.shell("render","--language",first["language_key"],"--rung","plain",
                              "--session",self.session,code=code)
        for door in (packet,render,lambda code:self.candidate(model,code=code)):
            self.assertEqual(door(2)["status"],"open")
        held.rename(results)
        self.assertEqual(first,self.candidate(model))
        self.assertEqual(packet(0)["feedback"],first["feedback"])
        self.assertEqual(render(0)["test_key"],read(issue)["test"]["sha256"])
        event=read(self.session/"state.json")["events"][0]
        for alter in ("confirmed","status","extra","missing verdict"):
            rows=json.loads(saved)
            row=rows[0]
            if alter=="confirmed":
                row["confirmed"]=[{"ordinal":0,"input":[0,0],"required":91}]
            elif alter=="extra":
                row["authority"]="invented"
            elif alter=="status":
                row["status"]="invented"
            else:
                row.pop("verdict_sha256")
            results.write_bytes(raw(rows))
            event["results_key"]=digest(results.read_bytes())
            with self.subTest(alter=alter),self.assertRaises(Refusal):
                ledger.submission_reply(self.session,event,"full",ledger.issue_context(issue))
        results.write_bytes(saved)
        for bad in ("qualified","not-offered","card-qualified"):
            event["result"]={"status":bad,"reason":"forged"}
            event["results_key"]=digest(saved)
            with self.subTest(header=bad), self.assertRaises(Refusal):
                ledger.submission_reply(self.session,event,"full",ledger.issue_context(issue))

    @unittest.skipUnless(NATIVE,"requires PLG_NATIVE")
    def test_masked_populated_replies_hide_outcomes_and_exit(self):
        task=self.triple_task()
        for mode in ("blind","verdict"):
            self.session=self.root/mode
            issue=self.issue([task],arms={"schema":"zal/language-arms/1","feedback":mode,"seed":"test","slots":[]})
            self.open(issue)
            expected=[] if mode=="blind" else ["recorded"]
            for rev,model in enumerate((language(),language([TRIPLE]))):
                reply=self.candidate(model,rev,f"v{rev}")
                self.assertEqual(reply,self.candidate(model,rev,f"v{rev}"))
                packet=self.shell("packet","--session",self.session,"--revision",rev+1)
                status=self.shell("status","--session",self.session)
                view=self.shell("render","--session",self.session,"--language",reply["language_key"],"--rung","plain")
                self.assertEqual(view["status"],"recorded")
                self.assertEqual((reply["feedback"],packet["feedback"],status["base"]),(expected,expected,expected))
                for result in (reply,view,packet,status):
                    for hidden in (b"qualified",b"no-verdict",b"counterexample",b"confirmed",b"reading-checked"):
                        self.assertNotIn(hidden,raw(result))

    @unittest.skipUnless(NATIVE,"requires PLG_NATIVE")
    def test_issue_names_checked_table_and_worker(self):
        task=self.triple_task()
        issue=self.issue([task],language(size=7))
        root=read(issue)
        t=read(self.root/"tasks.json")["tasks"][0]
        for kind,candidate in (("admission",None),("scalar",{"task":task["id"],"rank":24})):
            code,doc=self.verdict(kind,issue,language(size=7),candidate)
            self.assertEqual(code,0)
            evidence=doc["evidence"].get("tables")
            self.assertEqual(evidence,[{"task":t["id"],"rows":4,"original_sha256":t["adapter"]["original"]["sha256"],
                        "table_sha256":t["adapter"]["table"]["sha256"],"worker_sha256":root["tools"][0]["sha256"]}])
        root["tools"]=[]
        issue.write_bytes(raw(root))
        for kind,candidate in (("admission",None),("scalar",{"task":task["id"],"rank":24})):
            self.assertEqual(self.verdict(kind,issue,language(size=7),candidate)[0],2)
        self.assertEqual(self.shell("plan","--issue",issue,code=2)["status"],"unissued")
        self.shell("open","--issue",issue,"--session",self.session,"--plan-sha256","0"*64,code=2)
        self.assertFalse(self.session.exists())

    @unittest.skipUnless(NATIVE,"requires PLG_NATIVE")
    def test_native_reservations_and_timeout_diagnostics(self):
        from language_learn import learns
        from language_verdict.wire import Stopped
        issue=self.issue([self.triple_task()])
        ctx=ledger.issue_context(issue)
        task,=ctx["tasks"]
        path=self.root/"learning"
        learns(task,language([TRIPLE]),path,ctx["tool"],ctx["limits"])
        cmd=read(path/"native/commands.json")
        caps=[int(c[c.index("--max-work")+1]) for c in cmd]
        self.assertGreater(len(caps),1)
        self.assertTrue(all(x>y for x,y in zip(caps,caps[1:])))
        saved=[]
        real=subprocess.run
        def withhold(argv,**kw):
            done=real(argv,**kw)
            saved.append(json.loads(done.stdout)["detail"]["usage"])
            raise subprocess.TimeoutExpired(argv,kw["timeout"])
        stop=self.root/"stop"
        with patch.object(subprocess,"run",withhold),self.assertRaises(Stopped):
            learns(task,language([TRIPLE]),stop,ctx["tool"],ctx["limits"])
        diagnostic=read(stop/"proposal.json")
        self.assertEqual(diagnostic["status"],"stopped")
        self.assertGreater(saved[0]["work"],0)
        self.assertEqual((diagnostic["native_work"],diagnostic["native_cells"]),
                         (ctx["limits"]["native_work"],ctx["limits"]["native_cells"]))

    @unittest.skipUnless(NATIVE,"requires PLG_NATIVE")
    def test_preflight_requires_zero_work_and_reason(self):
        from language_learn import Native,check_declaration
        issue=self.issue([self.triple_task()])
        ctx=ledger.issue_context(issue)
        for reason,cells,status in [("interrupted",0,"stopped"),("learn-work-budget",1,"trusted-disagreement")]:
            report={"status":"inconclusive","detail":{"reason":reason,"usage":{"work":0,"cells":cells}}}
            with patch.object(Native,"run",return_value=(2,report)),self.assertRaises(Refusal) as caught:
                check_declaration(ctx["tasks"][0],language(),ctx["tool"],ctx["limits"])
            self.assertEqual(caught.exception.status,status)

    @unittest.skipUnless(NATIVE,"requires PLG_NATIVE")
    def test_producer_cannot_change_the_frozen_grammar_cut(self):
        base=language(size=1)
        issue=self.issue([self.triple_task()],base)
        ctx=ledger.issue_context(issue)
        def widen(t,m,*args):
            m["grammar"]["surface_nodes"]=7
            return {"task":t["id"],"rank":24}
        with patch.object(ledger,"learns",widen):
            rows=ledger.run_checks(ctx,deepcopy(base),self.root/"run")
        self.assertEqual((rows[0]["status"],rows[0]["class"]),("no-verdict","open"))

    def test_issue_exact_held_out_and_judge_report(self):
        path=self.joint_issue()
        ctx=ledger.issue_context(path)
        candidate={"task":"joint_case","designs":[stay_design()]}
        judge=joint.shift_family.check_path
        def duplicate(*args,**kw):
            answer=judge(*args,**kw)
            answer["held_out"].append(deepcopy(answer["held_out"][-1]))
            return answer
        with patch.object(joint.shift_family,"check_path",duplicate),self.assertRaisesRegex(Refusal,"bindings"):
            joint.card_check(ctx,ctx["tasks"][0],language(size=2),candidate)
        bound=self.root/"replay-held-out.json"
        bound.write_bytes(raw({**read(bound),"values":[{"C":3}]}))
        manifest=read(self.root/"tasks.json")
        deps=manifest["tasks"][0]["adapter"]["dependencies"]
        deps[:]=[pin(bound) if p["path"]==bound.name else p for p in deps]
        self.repin(path,"dev",manifest)
        code,doc=self.verdict("card",path,language(size=2),candidate)
        self.assertNotEqual(code,0)
        self.assertEqual(doc["status"],"no-verdict")

    def test_projected_expression_must_fit_both_cuts(self):
        path=self.joint_issue()
        for key,n in (("expanded_nodes",4),("expanded_depth",2)):
            self.limits(path,"One below the size/depth of a five-node get/get expression.",**{key:n})
            code,doc=self.verdict("card",path,language(size=2),{"task":"joint_case","designs":[stay_design()]})
            self.assertEqual((code,doc["evidence"]["class"]),(2,"outside-profile"))
            self.limits(path,"Restore previous fixture allowance.",**{key:32})

    def test_prefix_refusal_keeps_original_reason_at_all_doors(self):
        issue=self.joint_issue()
        manifest=read(self.root/"tasks.json")
        first,=manifest["tasks"]
        manifest["tasks"]=[dict(first,id=n) for n in ("first","middle","last")]
        self.repin(issue,"dev",manifest)
        ctx=ledger.issue_context(issue)
        propose=ledger.propose_cards
        def stop(directory,task):
            if task=="middle":
                raise Refusal("middle refused","outside-profile")
            return propose(directory,task)
        with patch.object(ledger,"propose_cards",stop):
            opened=ledger.open_session(ctx,self.session,ctx["plan"]["plan_sha256"])
        self.assertEqual([r["status"] for r in opened["tasks"]],["card-qualified","outside-profile","not-run"])
        statefile=self.session/"state.json"
        state=read(statefile)
        statefile.write_bytes(raw({**state,"phase":"development"}))
        self.assertIn("committed phase",self.shell("status","--session",self.session,code=2)["reason"])
        statefile.write_bytes(raw(state))
        def doors():
            for cmd,args in [("status",[]),("packet",["--revision",0]),("render",["--rung","plain","--language","0"*64]),
                        ("seal",["--revision",0]),("candidate",["--revision",0,"--file",issue,"--id","fresh"])]:
                result=self.shell(cmd,"--session",self.session,*args,code=2)
                self.assertEqual((result["phase"],result["revision"],result["reason"]),("incomplete",0,"middle refused"))
        doors()
        (self.session/"runs/base/results.json").rename(self.root/"rows")
        doors()
        issue.rename(self.root/"missing")
        # Even without the private issue, use an existing submission file for candidate.
        issue.write_bytes(b"{}")
        doors()

    def test_replay_only_refutation_and_later_task_refusal(self):
        for fails in (False,True):
            self.session=self.root/str(fails)
            def replay(req):
                if fails:
                    v=req["decoder"]["skeleton"][1]["variables"][1]
                    v["p"]=["if",["eq",v["c"],["const",3]],["sub",["const",1],pub_bit],v["p"]]
            pub_bit=project("p")
            issue=self.joint_issue(tweak=replay)
            manifest=read(self.root/"tasks.json")
            task,=manifest["tasks"]
            manifest["tasks"].append(dict(task,id="later"))
            self.repin(issue,"dev",manifest)
            ctx=ledger.issue_context(issue)
            # The first task replays all four tables, even when C=3 alone fails.
            original=ledger.propose_cards
            def refuse(directory,task_id):
                if task_id=="later":
                    raise Refusal("later refusal","outside-profile")
                return original(directory,task_id)
            with patch.object(ledger,"propose_cards",refuse):
                reply=ledger.open_session(ctx,self.session,ctx["plan"]["plan_sha256"])
            first,later=reply["tasks"]
            self.assertEqual((first["status"],later["status"]),
                             ("no-verdict" if fails else "card-qualified","outside-profile"))
            evidence=read(self.session/"runs/base/joint_case/verdict.json")["evidence"]
            self.assertEqual(len(evidence["designs"]),4)
            for d in evidence["designs"]:
                self.assertEqual([d["bindings"][raw({"C":i}).decode()] for i in (1,2,3)],
                                 ["Found","Found","Refuted" if fails else "Found"])
            for cmd,args in [("status",[]),("packet",["--revision",0]),("render",["--rung","plain","--language","0"*64])]:
                view=self.shell(cmd,"--session",self.session,*args,code=2)
                self.assertEqual(view["outcome"]["tasks"],reply["tasks"])
