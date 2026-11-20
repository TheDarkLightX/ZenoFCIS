"""Release contract at the issuer and table doors.

2.8 removes the refused features from the trusted path outright: the modules
are gone, one refusal table answers every `--claim`, and the plan dedupes
tasks by executable identity only. The standalone check's own contract is in
test_language_verdict.py; the session ledger's is in test_language_revise.py.
"""
from copy import deepcopy
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import unittest

import test_language_revise as fixtures
import test_language_verdict as gate

HERE = Path(__file__).resolve().parent
REVISE = HERE / "language_revise.py"
TABLE = HERE / "language_table.py"
NATIVE = fixtures.NATIVE

# Modules the redesign deletes from the trusted path; none may reappear.
DELETED = ("language_trial", "language_confirmation", "language_credit",
           "_language_experimental", "language_selection")


class Offer(unittest.TestCase):
    def setUp(self):
        self.f = fixtures.Production()
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)

    def door(self, script, *args, code=None):
        proc = subprocess.run([sys.executable, "-B", str(script), *map(str, args)],
                              capture_output=True)
        if code is not None:
            self.assertEqual(proc.returncode, code, (proc.stdout, proc.stderr))
        self.assertTrue(proc.stdout, proc.stderr)
        return proc.returncode, json.loads(proc.stdout)

    def test_deleted_modules_stay_deleted(self):
        for name in DELETED:
            with self.subTest(module=name):
                self.assertFalse((HERE / f"{name}.py").exists(), name)
                self.assertIsNone(importlib.util.find_spec(name), name)

    def test_one_refusal_table_at_every_door(self):
        from language_offer import GATED, reason
        for claim in GATED:
            for script, args in ((REVISE, ["plan", "--issue", "missing"]),
                                 (TABLE, ["derive", "--issue", "m", "--task", "t",
                                          "--out", "o"]),
                                 (gate.CHECK, ["scalar", "--issue", "i",
                                               "--language", "l"])):
                with self.subTest(door=script.name, claim=claim):
                    code, reply = self.door(script, *args, "--claim", claim, code=2)
                    self.assertEqual(reply["reason"], reason(claim))
                    self.assertEqual(reply["status"], "not-offered")

    def test_claim_door_needs_no_operands(self):
        code, reply = self.door(REVISE, "plan", "--claim", "scalar credit", code=2)
        self.assertIn("scalar credit is not offered in 2.8", reply["reason"])

    @unittest.skipUnless(NATIVE, "set PLG_NATIVE to the built CLI")
    def test_plan_dedupes_by_executable_identity_only(self):
        import language_revise as revise
        task = self.f.triple_task()
        twin = deepcopy(task)
        twin.update(id="twin", family="twin", lineage={"template_id": "twin"})
        # A reformatted test document and a different task identity keep the
        # same executable: the plan sees one development task.
        test = self.f.root / task["test"]["path"]
        reformatted = self.f.write("same-test.json",
                                   json.loads(test.read_bytes()))
        twin["test"] = fixtures.pin(reformatted)
        original = self.f.root / task["adapter"]["original"]["path"]
        renamed = self.f.root / "copy.zcve"
        renamed.write_bytes(original.read_bytes())
        twin["adapter"]["original"] = fixtures.pin(renamed)
        twin["adapter"]["table"] = {"path": "table-twin.json", "sha256": "0" * 64}
        ctx = revise.issue_context(self.f.issue([task, twin], fixtures.language(size=7)))
        self.assertEqual(ctx["plan"]["development_tasks"], 1)

    @unittest.skipUnless(NATIVE, "set PLG_NATIVE to the built CLI")
    def test_table_command_round_trips_and_refuses_tampering(self):
        task = self.f.triple_task()
        issue = self.f.issue([task], fixtures.language(size=7))
        code, reply = self.door(TABLE, "check", "--issue", issue,
                            "--task", "triple_plus", code=0)
        self.assertEqual(reply["status"], "checked")
        table = self.f.root / task["adapter"]["table"]["path"]
        data = json.loads(table.read_bytes())
        data["values"][0] ^= 1
        table.write_bytes(fixtures.raw(data))
        manifest = json.loads((self.f.root / "tasks.json").read_bytes())
        manifest["tasks"][0]["adapter"]["table"] = fixtures.pin(table)
        self.f.write("tasks.json", manifest)
        doc = json.loads(issue.read_bytes())
        doc["dev"] = fixtures.pin(self.f.root / "tasks.json")
        self.f.write("issue.json", doc)
        code, reply = self.door(TABLE, "check", "--issue", issue,
                            "--task", "triple_plus", code=3)
        self.assertNotEqual(code, 1)

    @unittest.skipUnless(NATIVE, "set PLG_NATIVE to the built CLI")
    def test_verdict_arm_answers_recorded_not_rows(self):
        issue = self.f.issue([self.f.triple_task()], fixtures.language(size=7),
                             arms={"schema": "zal/language-arms/1",
                                   "feedback": "verdict", "seed": "trial",
                                   "slots": []})
        self.f.open(issue)
        reply = self.f.candidate(fixtures.language([fixtures.TRIPLE], size=7))
        self.assertEqual(reply["status"], "recorded")
        # The masked arm sees one status word per task and nothing else.
        self.assertEqual(reply["feedback"], ["qualified"])
        self.assertNotIn("tasks", reply)


if __name__ == "__main__":
    unittest.main()
