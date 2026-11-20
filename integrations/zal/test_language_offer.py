"""Release contract at the issuer and trial doors."""
from copy import deepcopy
import json
from pathlib import Path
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

    def test_02_scalar_credit(self):
        issue = self.f.issue()
        self.f.trial_credit(issue)
        self.refused("scalar credit", fixtures.CLI, "plan", "--issue", issue)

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

    def test_05_labels_and_costs(self):
        row, verify = self.scalar()
        for status in ("unknown", "refuted", "found"):
            with self.subTest(status=status):
                bad = dict(row, status=status, feedback=[{"ordinal":0, "input":[0,0], "required":888}])
                with self.assertRaisesRegex(pl.Refusal, "feedback"):
                    verify(bad)
        rebuilt = verify(dict(row, native_work=0, native_cells=0, cost={"labels":888}))
        self.assertFalse({"native_work", "native_cells", "cost"} & rebuilt.keys())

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
