"""Observable contract of the optional scalar census client."""

import json
import mmap
import unittest

import test_language_publication as pub
import test_language_revise as fixtures


@unittest.skipUnless(fixtures.NATIVE, "requires PLG_NATIVE")
class Census(unittest.TestCase):
    setUp = fixtures.Production.setUp
    write = fixtures.Production.write
    shell = fixtures.Production.shell
    learn_task = fixtures.Production.learn_task
    issue = fixtures.Production.issue
    verdict = pub.Decisions.verdict

    def test_census_reports_ratios_and_has_no_acceptance_authority(self):
        zero = ["Int", "0"]
        model = fixtures.language(size=1, operators=[], literals=[zero])
        task = self.learn_task([["Input", 0]], (fixtures.INT,), fixtures.INT)
        issue = self.issue([task], model)
        language_path = self.write("supplied.json", model)
        witness = {"task": task["id"], "rank": 1}
        good = self.verdict("scalar", issue, model, witness)
        self.assertEqual((good[0], good[1]["status"]), (0, "qualified"))

        engine = self.root / "test-analyzer"
        target = [{"int": "0"}, {"int": "1"}]
        answer = {
            "status": "complete", "coverage": "2", "syntax_mass": "2", "budget": {},
            "shells": [{"size": 1, "classes": 2, "eligible_total_mass": "2",
                        "projected": [{"vector": target, "first_rank": "1"}]}],
            "first": {"rank": "1", "size": 1, "surface": ["port", 0]},
        }

        def write_analyzer(output):
            engine.write_text("#!/usr/bin/env python3\nimport json, sys\n"
                              "p = json.load(sys.stdin)\n"
                              f"assert p['target'] == {target!r} and p['last'] == p['issued_roots']\n"
                              f"print({json.dumps(output)!r})\n")
            engine.chmod(0o700)

        # The fake child emits one two-program shell within a page.
        allowance = mmap.PAGESIZE
        args = ("measure", "--issue", issue, "--language", language_path, "--task", task["id"],
                "--census-engine", engine, "--census-bytes", allowance)
        write_analyzer(answer)
        report = self.shell(*args)
        self.assertEqual((report["status"], report["authority"]), ("measured", "none"))
        (shell,) = report["shells"]
        self.assertEqual((shell["redundancy"], shell["first_witness_rank"]),
                         ({"programs": "2", "classes": 2}, "1"))
        self.assertEqual(report["first_witness"]["rank"], "1")

        wrong = {"task": task["id"], "rank": 2}
        refuted = self.verdict("scalar", issue, model, wrong)
        self.assertEqual((refuted[0], refuted[1]["status"]), (2, "candidate-term-refuted"))
        answer["first"] = {"rank": "2", "size": 1, "surface": zero}
        write_analyzer(answer)
        self.assertEqual(self.shell(*args, code=2)["status"], "measurement-failed")
        self.assertEqual(self.verdict("scalar", issue, model, witness), good)
        self.assertEqual(self.verdict("scalar", issue, model, wrong), refuted)
