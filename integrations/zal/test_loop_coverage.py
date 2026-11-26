"""Coverage-loop authority, refusal and native regression checks."""

import dataclasses
import copy
import hashlib
import json
import os
import re
import shlex
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import behavior2
import factory
import loop_coverage as coverage

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]


class CoverageBinaryTests(unittest.TestCase):
    def test_nested_coverage_input_refusals(self):
        source = HERE / 'examples/order2.zal'
        # The review's 60 KB decoder case fits the coverage input allowance.
        depth = 30_000
        nested = '[' * depth + ']' * depth
        self.assertLess(len(nested), coverage.MAX_FILE)
        with tempfile.TemporaryDirectory() as directory:
            work = Path(directory)
            contract = work / 'contract'
            factory.write_new(factory.lower(behavior2.parse(source.read_text())), contract)
            policy = contract / 'v2/policy.json'
            original_policy = policy.read_text()
            supplied = work / 'supplied'
            supplied.write_text(nested, encoding='ascii')
            for argument in ('--idioms', '--proposals', 'v2/policy.json'):
                with self.subTest(argument=argument):
                    out = work / 'out'
                    extra = [argument, str(supplied)]
                    if argument == 'v2/policy.json':
                        policy.write_text(nested, encoding='ascii')
                        extra = []
                    # Refusal precedes any native invocation. Use an executable path
                    # even on hosts without the coverage judge.
                    result = subprocess.run(
                        [sys.executable, '-B', HERE / 'run.py', 'coverage', contract,
                         '--zal', source, '--out', out, *extra], cwd=ROOT,
                        capture_output=True, text=True,
                        env={**os.environ, 'ZENO_FCIS_BIN': sys.executable})
                    policy.write_text(original_policy)
                    self.assertEqual(result.returncode, 65, result.stderr)
                    self.assertEqual(result.stdout, '')
                    refusal = json.loads(result.stderr)
                    self.assertEqual(refusal['status'], 'refused')
                    self.assertEqual(refusal['authority'], 'none')
                    self.assertIn('statement expected' if argument == '--proposals' else 'recursion',
                                  refusal['reason'].lower())
                    self.assertFalse(out.exists())

    def test_proposal_preflight_matches_five_fact_export_and_refuses_wrong_field(self):
        with tempfile.TemporaryDirectory() as directory:
            work = Path(directory)
            source = work / "five-facts.zal"
            source.write_text((HERE / "examples/order2.zal").read_text().replace(
                "context authorized;", "context authorized, flag_a, flag_b, flag_c, flag_d;"))
            proposal = work / "proposal.txt"
            proposal.write_text("require flags_are_boolean: true;\n")
            project = factory.lower(behavior2.parse(source.read_text()))["project.zeno"]
            self.assertIn("field 170 102 observed_flag_d", project)
            self.assertEqual(len(coverage.proposals(proposal, source, project, lambda: 9000)), 1)
            wrong = project.replace("field 170 102 observed_flag_d", "field 164 102 observed_flag_d")
            with self.assertRaisesRegex(ValueError, "do not share the profile-2 lowering fields"):
                coverage.proposals(proposal, source, wrong, lambda: 9000)

    def test_discovers_installed_binary_on_path(self):
        with tempfile.TemporaryDirectory() as directory:
            binary = Path(directory) / "zeno-fcis"
            binary.write_text("fixture")
            binary.chmod(0o700)
            with patch.dict(os.environ, {"PATH": directory}, clear=True):
                self.assertEqual(coverage.binary_path(), binary.resolve())

    def test_explicit_binary_path_takes_precedence(self):
        with tempfile.TemporaryDirectory() as directory:
            binary = Path(directory) / "chosen"
            binary.write_text("fixture")
            with patch.dict(os.environ, {"PATH": "", "ZENO_FCIS_BIN": str(binary)}, clear=True):
                self.assertEqual(coverage.binary_path(), binary.resolve())

    def test_missing_binary_is_a_clear_refusal(self):
        with patch.dict(os.environ, {"PATH": ""}, clear=True):
            with self.assertRaisesRegex(FileNotFoundError, "set ZENO_FCIS_BIN"):
                coverage.binary_path()


class CoverageVerdictTests(unittest.TestCase):
    def setUp(self):
        self.before_packet = json.loads((HERE / "test-data/coverage/before.json").read_text())
        self.after_packet = json.loads((HERE / "test-data/coverage/after.json").read_text())
        self.project = (ROOT / "examples/guide-counter/project.zeno").read_text()
        self.policy = json.loads((ROOT / "examples/guide-counter/v2/policy.json").read_text())
        self.before = coverage.snapshot(self.before_packet, self.project, self.policy)

    def test_missing_checker_selection_refuses_before_output(self):
        with tempfile.TemporaryDirectory() as tmp:
            options = type("Options", (), {"directory": ROOT / "examples/guide-counter",
                                           "out": Path(tmp) / "report"})()
            with patch.dict(os.environ, {}, clear=True):
                with self.assertRaisesRegex(FileNotFoundError, "ZENO_FCIS_BIN"):
                    coverage.run(options)
            self.assertFalse(options.out.exists())

    def assess(self, packet, code=0):
        return coverage.assess(packet, code, self.before, self.project, self.policy)

    def test_native_progress_is_required_for_kept(self):
        verdict, detail = self.assess(self.after_packet)
        self.assertEqual(verdict, "kept")
        self.assertEqual((detail["gaps_closed"], detail["mutants_rejected"]), (4, 6))
        verdict, _ = self.assess(self.before_packet)
        self.assertEqual(verdict, "rejected", "a law closing nothing was kept")

    def test_planted_disagreement_overrides_apparent_progress(self):
        planted = copy.deepcopy(self.after_packet)
        planted["gaps"]["status"] = "proposal-false-alarm"
        planted["gaps"]["false_alarm"] = {"law": 9000, "input": [0, 150, 1], "contract": {"class": "Accept"}}
        verdict, detail = self.assess(planted, 1)
        self.assertEqual(verdict, "disagreeing", "binary disagreement promoted to kept")
        self.assertEqual(detail["witness"], planted["gaps"]["false_alarm"])

    def test_unclassified_witnesses_survive(self):
        with patch.object(coverage, "DIMENSION_RULES", ()):
            rows = coverage.witnesses(coverage.measurement(self.before_packet), self.before_packet,
                                      self.project, self.policy)
        self.assertEqual(len(rows), 12, "unclassified witnesses were dropped")
        self.assertTrue(all(w["dimensions"] == ["unclassified"] for w in rows))

    def test_native_genesis_alarm_overrides_apparent_progress(self):
        packet = copy.deepcopy(self.after_packet)
        packet["gaps"]["false_alarm"] = {"law": 9000, "at": "genesis", "state": [150]}
        verdict, detail = self.assess(packet, 1)
        self.assertEqual(verdict, "disagreeing")
        self.assertEqual(detail["witness"], packet["gaps"]["false_alarm"])

    def test_budget_never_becomes_a_measured_result(self):
        with self.assertRaises(coverage.JudgeStop) as raised:
            self.assess({"gaps": {"status": "inconclusive", "reason": "work-over-limit"}}, 2)
        self.assertEqual(raised.exception.code, 2)

    def test_input_packets_are_not_changed_by_assessment(self):
        original = copy.deepcopy(self.after_packet)
        self.assess(self.after_packet)
        self.assertEqual(original, self.after_packet)

    def test_disagreement_is_present_in_json_and_reading(self):
        candidate = coverage.Candidate("false", "proposed", ("law 9010 bad on any = false;",),
                                       ("authority",), "false")
        def review(judge, laws=()):
            if not laws:
                return 0, self.before_packet, "before.json"
            bad = {"gaps": {"status": "proposal-false-alarm", "false_alarm": {"law": 9010, "input": [0, 150, 1]}}}
            return 1, bad, "bad.json"
        with tempfile.TemporaryDirectory() as tmp:
            options = type("Options", (), {"directory": ROOT / "examples/guide-counter", "out": Path(tmp) / "report",
                                           "proposals": None, "zal": None, "max_work": None, "rounds": 3})()
            binary = Path(tmp) / "binary"
            binary.write_text("fixture")
            with patch.dict(os.environ, {"ZENO_FCIS_BIN": str(binary)}), \
                 patch.object(coverage, "_proposals", return_value=[candidate]), \
                 patch.object(coverage, "synthesize", return_value=[]), \
                 patch.object(coverage.Judge, "review", review):
                self.assertEqual(coverage.run(options), 1)
            report = json.loads((options.out / "coverage.json").read_text())
            self.assertEqual(len(report["rounds"][0]["disagreeing"]), 1, "disagreement silently dropped")
            self.assertIn("Disagreement witness:", (options.out / "COVERAGE.md").read_text())

    def test_rounds_recheck_all_prior_kept_laws(self):
        final_packet = copy.deepcopy(self.after_packet)
        view = final_packet["gaps"]["proposals"]["after"]
        view["admissible"]["full"].update(undetermined=0, determined=12, examples=[])
        view["mutation"]["full"]["admitted"] = 0
        for mutant in view["mutation"]["list"]:
            mutant["classification"] = "caught"
        first = coverage.Candidate("one", "synthesized", ("law 9100 one on reject = true;",), ("authority",), "one")
        second = coverage.Candidate("two", "synthesized", ("law 9101 two on reject = true;",), ("failure",), "two")
        calls = []
        def review(judge, laws=()):
            calls.append(laws)
            return 0, [self.before_packet, self.after_packet, final_packet][len(calls) - 1], "native.json"
        with tempfile.TemporaryDirectory() as tmp:
            options = type("Options", (), {"directory": ROOT / "examples/guide-counter", "out": Path(tmp) / "out",
                                           "proposals": None, "zal": None, "max_work": None, "rounds": 3})()
            binary = Path(tmp) / "binary"
            binary.write_text("fixture")
            with patch.dict(os.environ, {"ZENO_FCIS_BIN": str(binary)}), \
                 patch.object(coverage, "synthesize", side_effect=[[first], [second]]), \
                 patch.object(coverage.Judge, "review", review):
                self.assertEqual(coverage.run(options), 0)
            result = json.loads((options.out / "coverage.json").read_text())
            self.assertEqual(len(result["rounds"]), 2)
            self.assertEqual(calls[-1], first.laws + second.laws)

    def test_no_progress_proposal_is_retried_after_the_law_set_changes(self):
        final_packet = copy.deepcopy(self.after_packet)
        view = final_packet["gaps"]["proposals"]["after"]
        view["admissible"]["full"].update(undetermined=0, determined=12, examples=[])
        view["mutation"]["full"]["admitted"] = 0
        for mutant in view["mutation"]["list"]:
            mutant["classification"] = "caught"
        proposed = coverage.Candidate("context_dependent", "proposed", ("law 9100 suggestion on reject = true;",), ("state",), "suggestion")
        synthesized = coverage.Candidate("first_gain", "synthesized", ("law 9101 first_gain on reject = true;",), ("state",), "first gain")
        calls = []
        def review(judge, laws=()):
            calls.append(laws)
            return 0, [self.before_packet, self.before_packet, self.after_packet, final_packet][len(calls) - 1], "native.json"
        with tempfile.TemporaryDirectory() as tmp:
            options = type("Options", (), {"directory": ROOT / "examples/guide-counter", "out": Path(tmp) / "out",
                                           "proposals": None, "zal": None, "max_work": None, "rounds": 3})()
            binary = Path(tmp) / "binary"
            binary.write_text("fixture")
            with patch.dict(os.environ, {"ZENO_FCIS_BIN": str(binary)}), \
                 patch.object(coverage, "_proposals", side_effect=lambda *a, **kw: [] if kw.get("idioms") else [proposed]), \
                 patch.object(coverage, "synthesize", return_value=[synthesized]), \
                 patch.object(coverage.Judge, "review", review):
                self.assertEqual(coverage.run(options), 0)
            report = json.loads((options.out / "coverage.json").read_text())
            self.assertEqual(len(calls), 4, "a no-progress law was not retried in its new context")
            self.assertEqual(calls[-1], synthesized.laws + proposed.laws)
            self.assertEqual(report["rounds"][0]["rejected"][0]["id"], proposed.id)
            self.assertEqual(report["rounds"][1]["kept"][0]["id"], proposed.id)


class CoverageDocumentationTests(unittest.TestCase):
    def test_card_and_reference_show_the_same_exact_commands_and_outputs(self):
        card_text = (ROOT / "docs/zal/COVERAGE_CARD.md").read_text()
        card = json.loads(card_text.removeprefix("```json\n").split("\n```", 1)[0])
        reference = (ROOT / "docs/zal/LOOPS.md").read_text().split("## Coverage expansion\n", 1)[1].split("## MCP tools", 1)[0]
        for text in (card_text, reference):
            self.assertEqual(re.findall(r"```sh\n(.*?)\n```", text, re.S), [step["command"] for step in card["steps"]])
            displayed = re.findall(r"Expected stdout \(exit \d\):\n\n```json\n(.*?)\n```", text, re.S)
            self.assertEqual([json.loads(s) for s in displayed], [step["output"] for step in card["steps"]])


@unittest.skipUnless(os.environ.get("COVERAGE_TEST_BIN"), "set COVERAGE_TEST_BIN for native evidence")
class NativeCoverageTests(unittest.TestCase):
    def call(self, args):
        return subprocess.run([sys.executable, "-B", str(HERE / "run.py"), "coverage", *map(str, args)],
                              cwd=ROOT, text=True, capture_output=True,
                              env={**os.environ, "ZENO_FCIS_BIN": os.environ["COVERAGE_TEST_BIN"]})

    def test_unsigned_proposal_requires_genesis(self):
        contract = ROOT / "crates/zeno-fcis-cli/tests/test-data/genesis-proposals/u128-zero-one"
        with tempfile.TemporaryDirectory() as tmp:
            proposal = Path(tmp) / "proposed.zeno"
            proposal.write_text("law 9000 p on commit, genesis = post.100.110 == u128(1);\n")
            result = subprocess.run([os.environ["COVERAGE_TEST_BIN"], "--no-kb", "contract", "review",
                                     str(contract), "--gaps", "--gaps-laws", str(proposal),
                                     "--format", "json"], text=True, capture_output=True)
            self.assertEqual(result.returncode, 1, "unsigned_proposal_requires_genesis: " + result.stderr)
            packet = json.loads(result.stdout)
            verdict, detail = coverage.assess(packet, result.returncode, None, None, None)
            self.assertEqual(verdict, "disagreeing", "unsigned_proposal_requires_genesis")
            self.assertEqual(detail["witness"], {"law": 9000, "at": "genesis",
                                               "state": [{"kind": "u128", "value": "0"}]})

    def test_kept_invariant_requires_genesis(self):
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            model = work / "model.zal"
            model.write_text("zal 2;\nmachine no_commits;\nstates idle, running;\nevents wait;\n"
                             "context none;\ninitial idle;\nstep atomic; frame control_and_variables;\n"
                             "default reject not_enabled unchanged;\n")
            factory.write_new(factory.lower_machine(behavior2.parse(model.read_text())), work / "contract")
            proposal = work / "proposal.txt"
            proposal.write_text("invariant impossible: false;\n")
            result = self.call([work / "contract", "--zal", model, "--proposals", proposal, "--out", work / "out"])
            self.assertEqual(result.returncode, 1, "kept_invariant_requires_genesis: " + result.stdout + result.stderr)
            report = json.loads((work / "out/coverage.json").read_text())
            kept = [c for r in report["rounds"] for c in r["kept"] if c["source"] == "proposed"]
            self.assertEqual(kept, [], "kept_invariant_requires_genesis")
            findings = [c for r in report["rounds"] for c in r["disagreeing"] if c["source"] == "proposed"]
            self.assertEqual(len(findings), 1)
            finding = findings[0]
            self.assertEqual(finding["witness"], {"law": 9000, "at": "genesis", "state": [150]})
            self.assertIn("on commit, genesis = false;", finding["laws"][0])
            self.assertTrue(finding["plain"].startswith("Invariant impossible:"))
            reading = (work / "out/COVERAGE.md").read_text()
            self.assertIn(finding["plain"], reading)
            self.assertIn("Disagreement at genesis: state [150].", reading)
            lemma = subprocess.run([os.environ["COVERAGE_TEST_BIN"], "contract", "lemma", str(work / "contract"),
                                    "--lemma", "false", "--format", "json"], text=True, capture_output=True)
            self.assertEqual(lemma.returncode, 1, lemma.stdout + lemma.stderr)

    def test_running_invariant_genesis_findings_and_true_invariant_keep(self):
        cases = [("start-once", "invariant started: state == running;", [150]),
                 ("context-free", "invariant always_running: state == running;", [150, 0]),
                 ("context-free", "invariant idle_count: state == running | count == 0;", None)]
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            for index, (name, proposal_text, state) in enumerate(cases):
                with self.subTest(name=name, proposal=proposal_text):
                    folder = work / str(index)
                    folder.mkdir()
                    model = folder / "model.zal"
                    if name == "start-once":
                        text = ("zal 2;\nmachine start_once;\nstates idle, running;\nevents start;\n"
                                "context none;\ninitial idle;\nstep atomic; frame control_and_variables;\n"
                                "default reject not_enabled unchanged;\n"
                                "rule start_once: idle + start [true] -> accept running;\n")
                    else:
                        text = (HERE / "examples/context_free2.zal").read_text()
                    model.write_text(text)
                    factory.write_new(factory.lower_machine(behavior2.parse(text)), folder / "contract")
                    proposal = folder / "proposal.txt"
                    proposal.write_text(proposal_text + "\n")
                    result = self.call([folder / "contract", "--zal", model, "--proposals", proposal,
                                        "--out", folder / "out"])
                    self.assertEqual(result.returncode, 1 if state is not None else 0, result.stdout + result.stderr)
                    report = json.loads((folder / "out/coverage.json").read_text())
                    verdict = "disagreeing" if state is not None else "kept"
                    candidates = [c for r in report["rounds"] for c in r[verdict] if c["source"] == "proposed"]
                    self.assertEqual(len(candidates), 1)
                    self.assertIn("on commit, genesis", candidates[0]["laws"][0])
                    if state is not None:
                        self.assertEqual(candidates[0]["witness"]["at"], "genesis")
                        self.assertEqual(candidates[0]["witness"]["state"], state)

    def test_card_commands_and_exact_outputs(self):
        text = (ROOT / "docs/zal/COVERAGE_CARD.md").read_text()
        card = json.loads(text.removeprefix("```json\n").split("\n```", 1)[0])
        with tempfile.TemporaryDirectory() as tmp:
            for step in card["steps"]:
                args = shlex.split(step["command"].replace("$WORK", tmp))[3:]
                result = self.call(args)
                self.assertEqual(result.returncode, step["exit"], result.stderr)
                self.assertEqual(json.loads(result.stdout), step["output"])
            report = json.loads((Path(tmp) / "counter/coverage.json").read_text())
            first = report["rounds"][0]["kept"][0]
            self.assertEqual(first["id"], "coverage_rejects_only_when_needed")
            self.assertEqual((first["gaps_closed"], first["mutants_rejected"]), (4, 6))

    def test_zal_proposals_keep_binary_findings_and_plain_readings(self):
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            source = HERE / "examples/context_free2.zal"
            factory.write_new(factory.lower_machine(behavior2.parse(source.read_text())), work / "contract")
            proposal = work / "proposals.txt"
            proposal.write_text("require only_running: accepted => state' == running; # targets: state\n"
                                "law 9400 nothing on any = true; # targets: story\n"
                                "require never_accept: !accepted; # targets: authority\n")
            result = self.call([work / "contract", "--zal", source, "--proposals", proposal, "--out", work / "out"])
            self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
            report = json.loads((work / "out/coverage.json").read_text())
            kept = [c for r in report["rounds"] for c in r["kept"] if c["source"] == "proposed"]
            self.assertTrue(any(c["zal"].startswith("require only_running") for c in kept))
            self.assertTrue(all(c["plain"].startswith("Requirement") for c in kept))
            rejected = [c for r in report["rounds"] for c in r["rejected"]]
            self.assertTrue(any(c["id"] == "proposed-line-2" for c in rejected))
            findings = [c for r in report["rounds"] for c in r["disagreeing"]]
            self.assertEqual(len(findings), 1)
            self.assertIsNotNone(findings[0]["witness"])

    def test_idiom_instance_is_checked_and_kept_as_a_separate_source(self):
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            instance = {"schema": "zeno-fcis/design-idiom-instance/1", "idiom": "required-acceptance",
                        "law": "law 9500 reject_only_at_bounds on reject = context.102.130 == 0 || (command.101.120 == 150 && pre.100.110 == 2) || (command.101.120 == 151 && pre.100.110 == 0);",
                        "dimension": "liveness", "source": "required-acceptance library instance"}
            idioms = work / "idioms.json"
            idioms.write_text(json.dumps([instance]))
            result = self.call([ROOT / "examples/guide-counter", "--idioms", idioms, "--out", work / "out"])
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            report = json.loads((work / "out/coverage.json").read_text())
            first = report["rounds"][0]["kept"][0]
            self.assertEqual((first["source"], first["idiom"], first["source_note"]),
                             ("idiom", instance["idiom"], instance["source"]))
            self.assertEqual((first["gaps_closed"], first["mutants_rejected"]), (4, 6))
            self.assertIn("Idiom: required-acceptance", (work / "out/COVERAGE.md").read_text())

    def test_crlf_subject_hash_matches_the_binary_source_hash(self):
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            for name in ("project.zeno", "v2/policy.json", "tests/decision-examples.txt"):
                target = work / "contract" / name
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes((ROOT / "examples/guide-counter" / name).read_bytes().replace(b"\n", b"\r\n"))
            result = self.call([work / "contract", "--out", work / "out"])
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            report = json.loads((work / "out/coverage.json").read_text())
            native = json.loads((work / "out/packets/0001.stdout").read_text())
            expected = hashlib.sha256((work / "contract/project.zeno").read_bytes()).hexdigest()
            self.assertEqual(report["sources"]["project_sha256"], expected, "report normalized CRLF source bytes")
            self.assertEqual(native["sources"]["project_sha256"], expected)

    def test_json_boolean_policy_guards_are_lowered_as_native_literals(self):
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            for name in ("project.zeno", "v2/policy.json", "tests/decision-examples.txt"):
                target = work / "contract" / name
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes((ROOT / "examples/guide-counter" / name).read_bytes())
            policy_path = work / "contract/v2/policy.json"
            policy = json.loads(policy_path.read_text())
            policy["cases"][-1]["when"] = True
            policy_path.write_text(json.dumps(policy))
            result = self.call([work / "contract", "--out", work / "out"])
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            report = json.loads((work / "out/coverage.json").read_text())
            self.assertEqual(report["residual"]["gaps"], 0)
            self.assertEqual(report["residual"]["admitted_mutants"], 0)
            positions = json.loads((work / "out/packets/0001.stdout").read_text())["inputs"]["positions"]
            self.assertEqual(coverage.policy_expression(False, policy, positions), "false")
            self.assertEqual(coverage.policy_expression(True, policy, positions), "true")
            # The dead-case judge must retain an explicitly false guard as a
            # finding, rather than certify coverage around an unreachable case.
            policy["cases"].insert(0, {"when": False, "class": "Reject", "reason": 200, "post": {}, "outbox": []})
            policy_path.write_text(json.dumps(policy))
            result = self.call([work / "contract", "--out", work / "dead-case"])
            self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
            stopped = json.loads((work / "dead-case/coverage.json").read_text())
            self.assertEqual(stopped["status"], "disagreement")
            self.assertEqual(stopped["rounds"], [])
            finding, = stopped["baseline_disagreement"]["findings"]
            self.assertEqual((finding["kind"], finding["case"], finding["when"], finding["guard_true"]),
                             ("case-never-decides", 0, "false", 0))


class ProposalLoweringTests(unittest.TestCase):
    def test_export_and_proposals_share_expression_lowering(self):
        model = behavior2.parse((HERE / "examples/context_free2.zal").read_text())
        kind, formula = model.invariants[0]
        proposed = factory.profile2_proposal(model, "invariant", kind, formula, 501)
        self.assertIn(proposed[0], factory.lower_machine(model)["project.zeno"])

    def test_false_proposal_is_lowered_without_a_python_verdict(self):
        model = behavior2.parse((HERE / "examples/context_free2.zal").read_text())
        with patch.object(behavior2, "check", side_effect=AssertionError("Python verdict forbidden")):
            laws = factory.profile2_proposal(model, "require", "false_proposal", behavior2.Expr("false"), 9000)
        self.assertEqual(len(laws), 2)
        self.assertTrue(all("= false;" in law for law in laws))


if __name__ == "__main__":
    unittest.main()
