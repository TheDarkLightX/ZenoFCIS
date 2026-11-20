"""Release contract at the issuer and trial doors."""
from copy import deepcopy
import json
import subprocess
import sys
import unittest
from unittest.mock import patch

import language_revise as issuer
import language_trial
import language_verdict
import problem_language as pl
import shift_joint
import test_language_revise as fixtures
from test_shift_joint import STAY


class Offer(unittest.TestCase):
    def setUp(self):
        self.f = fixtures.Production()
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)

    def door(self, script, *args):
        p = subprocess.run([sys.executable, "-B", script, *map(str, args)], capture_output=True)
        self.assertTrue(p.stdout, p.stderr)
        return p.returncode, json.loads(p.stdout)

    def refused(self, claim, script, *args):
        code, reply = self.door(script, *args)
        self.assertEqual(code, 2, reply)
        self.assertIn(claim + " is not offered in 2.8", reply.get("reason", ""))

    @unittest.skipUnless(fixtures.NATIVE, "set PLG_NATIVE to the built CLI")
    def test_01_transfer_and_problem_identity(self):
        t = self.f.triple_task()
        other = deepcopy(t)
        other.update(id="second", family="second", lineage={"template_id":"second"})
        original = self.f.root / t["adapter"]["original"]["path"]
        renamed = self.f.root / "copy.zcve"
        renamed.write_bytes(original.read_bytes())
        other["adapter"]["original"] = fixtures.pin(renamed)
        issue = self.f.issue([t, other])
        self.assertEqual(self.f.shell("plan", "--issue", issue)["development_tasks"], 1)
        self.refused("transfer scoring", fixtures.CLI, "confirm", "--session", self.f.session,
                     "--private", issue, "--out", self.f.root/"comparison")

    @unittest.skipUnless(fixtures.NATIVE, "set PLG_NATIVE to the built CLI")
    def test_02_scalar_credit(self):
        issue = self.f.issue([self.f.triple_task()],fixtures.language(size=7))
        self.f.trial_credit(issue)
        self.refused("scalar credit", fixtures.CLI, "plan", "--issue", issue)

    @unittest.skipUnless(fixtures.NATIVE, "set PLG_NATIVE to the built CLI")
    def test_03_exhaustive_negatives(self):
        t = self.f.triple_task()
        self.f.open(self.f.issue([t]))
        self.refused("certified-empty", fixtures.CLI, "candidate", "--session", self.f.session,
                     "--id", "basecopy", "--revision", 0, "--file", self.f.write("basecopy", fixtures.language()))

    def test_03_omitted_word_in_producer_grammar(self):
        def flip_target(request):
            fields = request["decoder"]["skeleton"][1]["variables"][1]
            fields["p"] = ["sub", ["const", 1], fields["p"]]
        t, profile = self.f.joint_case(STAY, "positive.json", ["p"], flip_target)
        one = ["Int","1"]
        profile.update(operators=["add","sub"], literals=[one])
        base = fixtures.language(size=2)
        ctx = issuer.load_issue(self.f.issue([t], base, profile, adapter="joint"))
        model = fixtures.language([fixtures.definition("flip", ["sub",one,fixtures.A])], size=2)
        grammar = pl._grammar
        with patch.object(pl, "_grammar", side_effect=lambda m,k,formal=False:
                          grammar(dict(m, definitions=[]), k, formal)):
            with self.assertRaisesRegex(pl.Refusal, "menu"):
                issuer.results(ctx, model, ctx["tasks"], self.f.root/"run")

    def joint(self):
        task, ports = self.f.joint_case(STAY, "positive.json", ["p"])
        model = fixtures.language(size=1)
        issue = self.f.issue([task], model, ports, adapter="joint")
        return model, issuer.load_issue(issue)

    def test_04_encoder_order(self):
        model, ctx = self.joint()
        constructor = shift_joint.encoder_with
        def reversed_leaves(admitted, tables):
            return constructor(admitted, [list(reversed(t)) for t in tables])
        with patch.object(shift_joint, "encoder_with", reversed_leaves):
            with self.assertRaisesRegex(pl.Refusal, "encoder"):
                issuer.results(ctx, model, ctx["tasks"], self.f.root/"run")

    def test_04_joint_design_attribution(self):
        self.refused("joint design attribution", fixtures.CLI, "plan", "--issue", self.f.issue(),
                     "--claim", "joint design attribution")

    def scalar(self):
        t = self.f.triple_task()
        issue = self.f.issue([t])
        ctx = issuer.load_issue(issue)
        task, = ctx["tasks"]
        owner, issued = task["_issued"]
        model = fixtures.language([fixtures.TRIPLE])
        directory = self.f.root/"scalar"
        row, = issuer.results(ctx, model, [task], directory)
        def verify(value):
            return language_verdict.check_task(owner, issued, fixtures.raw(model), ctx, directory/t["id"], value)
        return row, verify

    @unittest.skipUnless(fixtures.NATIVE, "set PLG_NATIVE to the built CLI")
    def test_05_labels_and_costs(self):
        row, verify = self.scalar()
        for status in ("unknown", "refuted", "found"):
            with self.subTest(status=status):
                bad = dict(row, status=status, feedback=[{"ordinal":0, "input":[0,0], "required":888}])
                with self.assertRaisesRegex(pl.Refusal, "feedback"):
                    verify(bad)
        rebuilt = verify(dict(row, native_work=0, native_cells=0, cost={"labels":888}))
        self.assertFalse({"native_work", "native_cells", "cost"} & rebuilt.keys())

    @unittest.skipUnless(fixtures.NATIVE, "set PLG_NATIVE to the built CLI")
    def test_06_closed_rows(self):
        row, verify = self.scalar()
        self.assertNotIn("unmeasured", verify(dict(row, unmeasured=True)))
        model, ctx = self.joint()
        task, = ctx["tasks"]
        path = self.f.root/"joint"
        row, = issuer.results(ctx, model, [task], path)
        self.assertFalse({"evaluation","plan","cost","design"} & row.keys())
        self.assertTrue(row["replays"])
        self.assertTrue(all("design" not in r for r in row["replays"]))
        with self.assertRaisesRegex(pl.Refusal, "scalar credit is not offered in 2.8"):
            language_verdict.check_task(*task["_issued"], fixtures.raw(model), ctx, path/task["id"],
                                        dict(row, credit={"status":"credited"}))

    def test_07_committed_phase(self):
        def short(request):
            request["card_allowance"]["value"] = 1
        task, profile = self.f.joint_case(STAY, "positive.json", ["p"], short)
        issue = self.f.issue([task], fixtures.language(size=1), profile, adapter="joint")
        plan = self.f.shell("plan", "--issue", issue)
        opening = self.f.shell("open", "--issue", issue, "--session", self.f.session,
                               "--plan-sha256", plan["plan_sha256"], code=2)
        rows = self.f.session/"runs/base/results.json"
        rows.rename(rows.with_suffix(".held"))
        for cmd in (("status",), ("packet","--revision",0), ("render","--rung","plain","--language","0"*64),
                    ("candidate","--revision",0,"--id","fresh","--file",issue),
                    ("search","--revision",0,"--experimental","--proposer","symbolic"), ("seal","--revision",0)):
            with self.subTest(command=cmd[0]):
                r = self.f.shell(*cmd, "--session", self.f.session, code=2)
                self.assertEqual([r.get(k) for k in ("status","revision","reason")],
                                 ["incomplete",0,opening["reason"]])
                self.assertEqual(r.get("outcome",{}).get("status"), "open")

    def test_08_downgraded_receipt(self):
        receipt = self.f.write("receipt", {"schema":"zal/language-receipt/1"})
        self.refused("transfer scoring", fixtures.CLI, "replay", "--private", receipt, "--receipt", receipt)

    def test_09_reading_ownership_and_guards(self):
        definition = fixtures.definition("next", ["add", fixtures.A, ["Int","1"]])
        rows = [(pl.INTEGER_MAX-1,), (pl.INTEGER_MAX,)]
        candidate = pl.reading_candidate
        with patch.object(pl, "reading_candidate", side_effect=lambda d,c:(candidate(d,c)[0], [])):
            reply = language_verdict.check_reading(definition, rows)
        self.assertEqual(reply["status"], "finite-checked")
        self.assertTrue(reply["guards"])
        definition["body"] = ["Int","99"]
        self.assertEqual(reply["definition"]["body"][0], "add")

    def test_09_general_integer_readings(self):
        self.refused("general integer readings", fixtures.CLI, "render", "--rung", "plain",
                     "--language", "0"*64, "--session", self.f.session, "--claim", "general integer readings")

    def test_10_trial_and_automatic_completion(self):
        for cmd in (["develop","--issue",self.f.root/"missing","--session",self.f.session,"--out",self.f.root/"out"],
                    ["run","--frozen",self.f.root,"--native",self.f.root/"unused","--out",self.f.root/"out",
                     "--registration-sha256","0"*64]):
            for flag in ([], ["--experimental"]):
                with self.subTest(cmd=cmd[0], flag=flag):
                    self.refused("automatic completion", language_trial.__file__, *cmd, *flag)
        self.f.open(self.f.issue())
        self.refused("automatic completion", fixtures.CLI, "search", "--session", self.f.session,
                     "--revision", 0, "--proposer", "symbolic", "--experimental")

    @unittest.skipUnless(fixtures.NATIVE, "set PLG_NATIVE to the built CLI")
    def test_05_saved_feedback_is_checked_on_packet_and_retry(self):
        task = self.f.triple_task()
        issue = self.f.issue([task])
        self.f.open(issue)
        model = fixtures.language([fixtures.TRIPLE])
        first = self.f.candidate(model)
        state_path = self.f.session/"state.json"
        state = json.loads(state_path.read_bytes())
        event, = state["events"]
        result_path = self.f.session/"runs/first/results.json"
        rows = json.loads(result_path.read_bytes())
        rows[0].update(status="unknown", feedback=[{"ordinal":0, "input":[0,0], "required":888}])
        result_path.write_bytes(fixtures.raw(rows))
        event["results_key"] = fixtures.pin(result_path)["sha256"]
        event["result"].update(status="unknown")
        state["head"] = issuer.key(event)
        state_path.write_bytes(fixtures.raw(state))
        for cmd in (("packet","--revision",1),
                    ("candidate","--revision",0,"--id","first","--file",self.f.root/"candidate.json"),
                    ("render","--language",first["language_key"],"--rung","plain")):
            reply = self.f.shell(*cmd, "--session", self.f.session, code=3)
            self.assertIn("feedback", reply["reason"])
            self.assertNotIn("888", json.dumps(reply))

    def test_06_joint_award_on_public_retry(self):
        model, ctx = self.joint()
        self.f.open(ctx["path"])
        self.f.candidate(model)
        state_path = self.f.session/"state.json"
        state = json.loads(state_path.read_bytes())
        path = self.f.session/"runs/first/results.json"
        rows = json.loads(path.read_bytes())
        rows[0]["credit"] = {"status":"credited","policy":"unissued","reason":"none","work":0,
                             "collision_pairs":[],"intervention_rows":[]}
        path.write_bytes(fixtures.raw(rows))
        state["events"][0]["results_key"] = fixtures.pin(path)["sha256"]
        state["head"] = issuer.key(state["events"][0])
        state_path.write_bytes(fixtures.raw(state))
        reply = self.f.candidate(model, code=2)
        self.assertEqual(reply["reason"], "scalar credit is not offered in 2.8")

    def test_independent_grammar_order_and_expansion(self):
        from itertools import product
        import importlib.util
        self.assertIsNotNone(importlib.util.find_spec("language_verdict.grammar"))
        from language_verdict.grammar import IssuedGrammar, expanded
        word = fixtures.definition("dif", ["sub",fixtures.A,fixtures.B], ("Int","Int"))
        model = fixtures.language([word], size=3, operators=["sub"], literals=[["Int","1"]])
        leaves = [fixtures.X,fixtures.Y,["Int","1"]]
        terms = leaves + [[*head,a,b] for head in (["sub"],["call","dif"]) for a,b in product(leaves,repeat=2)]
        g = IssuedGrammar(model, ["Int","Int"])
        self.assertEqual(g.shells, [3,0,18])
        for n, term in enumerate(terms,1):
            self.assertEqual(g.term(n),term)
            self.assertEqual(g.read_term(term), term)
        out = expanded(["call","dif",["call","dif",fixtures.X,fixtures.Y],fixtures.Y],
                       model, {"expanded_nodes":5,"expanded_depth":3})
        self.assertEqual(out, ["sub",["sub",fixtures.X,fixtures.Y],fixtures.Y])

    def test_reading_refuses_mistyped_carriers(self):
        for kind, wrong in (("Bool",1),("Int",True),("Int",pl.INTEGER_MAX+1)):
            word = fixtures.definition("identity",fixtures.A,(kind,),kind)
            with self.subTest(kind=kind, wrong=wrong), self.assertRaisesRegex(pl.Refusal, "typed singleton"):
                language_verdict.check_reading(word,[(wrong,)])

    def test_python_claim_doors(self):
        import language_credit, language_confirmation
        for claim, op, args in (
                ("scalar credit",language_credit.audit,({},None,[],[],[],0)),
                ("transfer scoring",language_credit.score_comparison,([],{}, {},[])),
                ("transfer scoring",language_confirmation.replay,(self.f.root/"missing",self.f.root)),
                ("transfer scoring",language_trial.freeze,(self.f.root/"freeze",)),
                ("automatic completion",issuer.symbolic,({}, {},self.f.root)),
                ("automatic completion",language_trial.develop,(self.f.root,self.f.session,self.f.root))):
            kw = {"issued_literals":[]} if op is language_credit.audit else {}
            with self.subTest(op=op.__name__), self.assertRaisesRegex(pl.Refusal, claim+" is not offered in 2.8"):
                op(*args, **kw)

    def test_every_command_refuses_named_claims(self):
        from contextlib import redirect_stdout
        import io
        from language_offer import GATED
        # CLI argument parsing, dispatch and exit mapping are exercised together.
        example = {"issue":"missing","private":"missing","receipt":"missing","session":"missing",
                   "out":"missing","file":"missing","revision":"0","id":"one","language":"0"*64,
                   "plan-sha256":"0"*64,"rung":"plain","proposer":"symbolic","frozen":"missing",
                   "native":"missing","registration-sha256":"0"*64}
        calls = {"plan":"issue","open":"issue session plan-sha256","packet":"session revision",
                 "candidate":"session revision id file","search":"session revision proposer","status":"session",
                 "render":"session language rung","seal":"session revision","confirm":"session private out",
                 "replay":"receipt private","freeze":"out","develop":"issue session out",
                 "run":"out native frozen registration-sha256"}
        for cmd, flags in calls.items():
            door = language_trial if cmd in ("freeze","develop","run") else issuer
            args = [v for k in flags.split() for v in ("--"+k,example[k])]
            for claim in GATED:
                stream = io.StringIO()
                with self.subTest(cmd=cmd,claim=claim), patch.object(sys,"argv",[door.__file__,cmd,*args,"--claim",claim]), redirect_stdout(stream):
                    self.assertEqual(door.main(),2)
                    self.assertEqual(json.loads(stream.getvalue())["reason"],claim+" is not offered in 2.8")

    def test_card_judge_must_cover_exact_binding_lists(self):
        import shift_family
        model, ctx = self.joint()
        task, = ctx["tasks"]
        path = self.f.root/"bindings"
        row, = issuer.results(ctx, model, [task], path)
        judge = shift_family.check_path
        def duplicate(*args, **kwargs):
            answer = judge(*args, **kwargs)
            answer["held_out"].append(deepcopy(answer["held_out"][-1]))
            return answer
        with patch.object(shift_family, "check_path", duplicate):
            with self.assertRaisesRegex(pl.Refusal, "issued bindings"):
                language_verdict.check_task(*task["_issued"], fixtures.raw(model), ctx, path/task["id"], row)

    def test_07_committed_header_and_reason(self):
        def short(request):
            request["card_allowance"]["value"] = 1
        task, profile = self.f.joint_case(STAY, "positive.json", ["p"], short)
        issue = self.f.issue([task], fixtures.language(size=1), profile, adapter="joint")
        plan = self.f.shell("plan", "--issue", issue)
        first = self.f.shell("open", "--issue", issue, "--session", self.f.session,
                             "--plan-sha256", plan["plan_sha256"], code=2)
        state_path = self.f.session/"state.json"
        state = json.loads(state_path.read_bytes())
        self.assertEqual(state["base"].get("committed_phase"), "incomplete")
        state["phase"] = "development"
        state_path.write_bytes(fixtures.raw(state))
        reply = self.f.shell("status", "--session", self.f.session, code=2)
        self.assertEqual(reply["reason"], "committed phase differs")
        self.assertNotEqual(reply["reason"], first["reason"])

    @unittest.skipUnless(fixtures.NATIVE, "set PLG_NATIVE to the built CLI")
    def test_executable_identity_ignores_transport_and_working_state(self):
        task = self.f.triple_task()
        twin = deepcopy(task)
        twin["id"] = "twin"
        test = self.f.root/task["test"]["path"]
        reformatted = self.f.root/"same-test.json"
        reformatted.write_text(json.dumps(json.loads(test.read_bytes()), indent=2))
        twin["test"] = fixtures.pin(reformatted)
        ctx = issuer.load_issue(self.f.issue([task,twin]))
        self.assertEqual(ctx["plan"]["development_tasks"], 1)
        left,right = ctx["tasks"]
        right["_original"] = b"changed producer buffer"
        self.assertEqual(issuer.executable_key(left), issuer.executable_key(right))

    def test_claim_request_needs_no_problem_operands(self):
        self.refused("scalar credit", fixtures.CLI, "plan", "--claim", "scalar credit")
        self.refused("automatic completion", language_trial.__file__, "run", "--claim", "automatic completion")

    def test_refusal_header_cannot_publish_a_win(self):
        from language_revise import submission_reply
        ctx = issuer.load_issue(self.f.issue())
        event = {"id":"base", "result":{"status":"found","reason":"an unbound win"}}
        with self.assertRaisesRegex(pl.Refusal, "unissued positive disposition"):
            submission_reply(self.f.session, event, "full", ctx, checked=[])

    @unittest.skipUnless(fixtures.NATIVE, "set PLG_NATIVE to the built CLI")
    def test_refutation_uses_the_typed_issued_term(self):
        task = self.f.triple_task()
        ctx = issuer.load_issue(self.f.issue([task]))
        row = {"task":task["id"], "status":"refuted", "surface":["port",True],
               "counterexample":{"ordinal":0}}
        with self.assertRaisesRegex(pl.Refusal, "refuted surface outside issued grammar"):
            language_verdict.check_task(*ctx["tasks"][0]["_issued"],fixtures.raw(fixtures.language()),ctx,self.f.root,row)

    def test_joint_proposal_limits_and_issued_tables(self):
        model, ctx = self.joint()
        task, = ctx["tasks"]
        path = self.f.root/"menus"
        row, = issuer.results(ctx, model, [task], path)
        directory = path/task["id"]
        proposal = directory/"judge/proposal.json"
        original = json.loads(proposal.read_bytes())
        def check(change, message):
            proposed = deepcopy(original)
            change(proposed)
            proposal.write_bytes(fixtures.raw(proposed))
            with self.assertRaisesRegex(pl.Refusal, message):
                language_verdict.check_task(*task["_issued"],fixtures.raw(model),ctx,directory,row)
        def table(r):
            tables = r["replays"][0]["design"]["tables"]
            entries = next(iter(tables.values()))
            entries[next(iter(entries))] = True
        budget = task["_joint"][0]["replay_allowance"]["value"]
        check(lambda r:r.update(replays=[r["replays"][0]]*(budget+1)), "replay allowance")
        check(lambda r:r.update(replays=[r["replays"][0]]*2), "duplicate whole-card")
        check(lambda r:r["replays"][0]["design"]["tables"].update(unknown={}), "unissued encoder axes")
        check(table, "unissued encoder table")
        check(lambda r:r["replays"][0].update(agrees=False), "whole-card replay differs")
        proposal.write_bytes(fixtures.raw(original))
        with self.assertRaisesRegex(pl.Refusal, "selection differs"):
            language_verdict.check_task(*task["_issued"],fixtures.raw(model),ctx,directory,dict(row,replays=[]))

    def test_joint_projected_expression_respects_issued_size(self):
        from language_verdict.joint import menu_check
        model,ctx = self.joint()
        task, = ctx["tasks"]
        path = self.f.root/"staged"
        issuer.joint(task,model,path,ctx["limits"])
        # The root is a single port. A bound x.variables.p projection is five nodes.
        for capped in ({"expanded_nodes":4},{"expanded_depth":2}):
            with self.subTest(capped=capped), self.assertRaisesRegex(pl.Refusal, "expression exceeds"):
                menu_check(task["_issued"][0],json.loads(task["_issued"][1]),model,path,dict(ctx["limits"],**capped))

    def test_joint_replay_must_include_every_held_out_binding(self):
        from language_verdict.joint import check_cards, menu_check
        task,profile = self.f.joint_case(STAY,"positive.json",["p"])
        request = json.loads((self.f.root/"positive.json").read_bytes())
        replay_file = self.f.root/request["values"]["replay_held_out"]
        held = json.loads((self.f.root/request["values"]["held_out"]).read_bytes())["values"]
        replay = json.loads(replay_file.read_bytes())
        replay["values"] = [item for item in replay["values"] if item not in held]
        self.assertTrue(replay["values"])
        replay_file.write_bytes(fixtures.raw(replay))
        for pin in task["adapter"]["dependencies"]:
            if pin["path"] == replay_file.name:
                pin.update(fixtures.pin(replay_file))
        model = fixtures.language(size=1)
        ctx = issuer.load_issue(self.f.issue([task],model,profile,adapter="joint"))
        task,=ctx["tasks"]
        directory=self.f.root/"short"
        issuer.joint(task,model,directory,ctx["limits"])
        req,choices,origin,template,keys=menu_check(task["_issued"][0],json.loads(task["_issued"][1]),model,directory,ctx["limits"])
        with self.assertRaisesRegex(pl.Refusal, "replay role omits an issued held-out binding"):
            check_cards(req,choices,[],directory,directory,origin,template,keys)

    def test_reading_definition_has_only_typed_issued_fields(self):
        word = fixtures.definition("next", ["add", fixtures.A, ["Int","1"]])
        with self.assertRaisesRegex(pl.Refusal, "unexpected fields"):
            language_verdict.check_reading(dict(word, authority="invented"),[(0,)])
        with self.assertRaisesRegex(pl.Refusal, "reading body sort"):
            language_verdict.check_reading(dict(word,result="Bool"),[(0,)])
        with self.assertRaisesRegex(pl.Refusal, "general integer readings is not offered in 2.8"):
            language_verdict.check_reading(word,None)
