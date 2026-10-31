"""Paired timing with calibration controls: preregistered plans, real session rows, controls and refusals.

The timing assertions are deliberately coarse: only the planted control's eight dependent multiplies (about 24
cycles on one call of about 5) are asserted as a regression, and only in latency mode. Everything else checks the
recording discipline, which does not depend on the host's speed. `Summary` runs synthetic rows through the frozen
analysis, so the calibration and withholding rules are checked on every host.
"""

from fractions import Fraction
import json
from pathlib import Path
import platform
import shutil
import tempfile
import unittest
from unittest.mock import patch

from machine_qualification import performance, record

ROOT = Path(__file__).resolve().parents[1]
LIBRARY = ROOT / "test-data" / "machine-code" / "kernels"
NATIVE = platform.system() == "Linux" and platform.machine() == "x86_64" and shutil.which("gcc") is not None

# Pair ratios (kernel time over GCC time) per session that the frozen analysis classifies as named.
RATIOS = {"practically_equivalent": lambda session: Fraction(1), "regressed": lambda session: Fraction(3, 2),
          "improved": lambda session: Fraction(1, 2),
          "inconclusive": lambda session: Fraction(105, 100) if session % 2 else Fraction(95, 100)}
SUBJECT = {"name": "umin-x86", "problem": {"target": "x86_64-sysv-register/1"}, "code": b"\x00",
           "cost": {"bytes": 1, "instructions": 1}}
ENV = {"cpu": "synthetic", "logical_cpus": 2, "pinned_cpu": 1, "recorder_cpus": [0], "scheduling": "default",
       "timing_flags": [], "governor": "not exposed", "kernel": "k", "compiler": "gcc", "python": "3",
       "load_average_start": [0.0, 0.0, 0.0], "load_average_end": [0.0, 0.0, 0.0],
       "compile_flags": {"baselines_and_controls": list(record.COMPILE_FLAGS), "harness": list(record.LINK_FLAGS)}}
SOURCES = {"record.py": "0" * 64}


def _observed(frozen: dict, ratio) -> dict:
    """Observations under `frozen` whose every pair in session s has the ratio `ratio(s)` and passes its checks."""
    rows = [{"observation_id": f"s{session:02d}-p{pair}", "session": session,
             "session_id": f"s{session:02d}-pid{1000 + session}", "pair": pair,
             "order": frozen["schedule"][session][pair], "candidate_calls": frozen["call_count"],
             "baseline_calls": frozen["call_count"], "candidate_elapsed_ns": str(int(1_000_000 * ratio(session))),
             "baseline_elapsed_ns": "1000000", "outputs_agreed": True, "artifact_unchanged": True}
            for session in range(performance.SESSIONS) for pair in range(performance.PAIRS)]
    return {"schema": performance.OBSERVATIONS_SCHEMA, "plan_sha256": performance.digest(frozen), "rows": rows}


def _summary(test, classes: dict) -> dict:
    """summarise() over reports analysed from synthetic rows; `classes` maps (subject, mode) to a classification."""
    reports = {}
    for (name, mode), wanted in classes.items():
        frozen = record.plan("c1", name, mode, 10_000, len(classes), 1, "synthetic rows")
        reports[(name, mode)] = performance.analyze(frozen, _observed(frozen, RATIOS[wanted]))
        test.assertEqual(reports[(name, mode)]["classification"], wanted)  # the fixture means what it says
    return record.summarise([SUBJECT], [], {SUBJECT["name"]: {"baseline_c": "x"}}, reports, record.MODES, 10_000, 1,
                            len(classes), ENV, [], date="2026-10-31", sources_sha256=SOURCES)


def _classes(kernel="improved", **controls) -> dict:
    """Every comparison of one kernel in both modes, controls passing unless overridden as control_mode=class."""
    classes = {}
    for mode in record.MODES:
        classes[(SUBJECT["name"], mode)] = kernel
        classes[("control-null-copy", mode)] = controls.get(f"null_{mode}", "practically_equivalent")
        classes[("control-planted-imul8", mode)] = controls.get(f"planted_{mode}", "regressed")
    return classes


class Schedule(unittest.TestCase):
    def test_every_session_has_three_ab_and_three_ba_pairs_and_the_seed_decides(self):
        rows = record.schedule(7, "plan")
        self.assertEqual(len(rows), performance.SESSIONS)
        for session in rows:
            self.assertEqual(sorted(session), ["AB"] * 3 + ["BA"] * 3)
        self.assertEqual(rows, record.schedule(7, "plan"))
        self.assertNotEqual(rows, record.schedule(8, "plan"))
        self.assertNotEqual(rows, record.schedule(7, "other-plan"))

    def test_plans_validate_under_the_frozen_protocol(self):
        frozen = record.plan("c1", "add64-x86", "latency", 10_000, 4, 1, "GCC -O2 code for the same expression")
        self.assertEqual(performance.validate_plan(frozen), frozen)
        self.assertEqual(frozen["comparisons"], 4)

    def test_text_section_reads_the_code_of_an_emitted_object(self):
        from machine_code import targets
        code = bytes.fromhex("4889f8c3")
        self.assertEqual(record.text_section(targets.elf_object("x86_64-sysv-register/1", code)), code)
        with self.assertRaises(record.Refused):
            record.text_section(b"not an object")


class Summary(unittest.TestCase):
    def test_an_uncalibrated_mode_withholds_classifications_and_labels_its_ratios(self):
        summary = _summary(self, _classes(null_latency="inconclusive"))
        self.assertEqual(summary["status"], "uncalibrated")
        self.assertFalse(summary["calibration"]["latency"]["calibrated"])
        self.assertTrue(summary["calibration"]["throughput"]["calibrated"])
        withheld, classified = summary["kernels"][0]["latency"], summary["kernels"][0]["throughput"]
        self.assertEqual(withheld["classification"], "withheld")
        self.assertNotIn("point", withheld)
        self.assertNotIn("interval", withheld)
        self.assertEqual(Fraction(withheld["uncalibrated_observation"]["point"]), Fraction(1, 2))
        self.assertEqual(len(withheld["uncalibrated_observation"]["interval"]), 2)
        self.assertEqual(classified["classification"], "improved")
        self.assertNotIn("uncalibrated_observation", classified)
        text = record.table(summary)
        self.assertEqual(text.splitlines()[0], "# Paired timing against GCC -O2")
        self.assertNotIn("alibrated paired timing", text)
        self.assertIn("**uncalibrated**. The recording machine, its load, compiler and call ABI only.", text)
        self.assertNotIn("This machine", text)  # the table is read on other machines
        self.assertIn("| withheld; uncalibrated observation 0.500000 [", text)
        self.assertIn("| improved 0.500000 [", text)
        self.assertIn("each ratio there is shown only as an uncalibrated observation", text)

    def test_a_control_that_misses_its_expected_class_leaves_its_mode_uncalibrated(self):
        for control, wanted in (("null", "inconclusive"), ("null", "improved"), ("null", "regressed"),
                                ("planted", "practically_equivalent"), ("planted", "improved"),
                                ("planted", "inconclusive")):
            with self.subTest(control=control, classification=wanted):
                summary = _summary(self, _classes(**{f"{control}_throughput": wanted}))
                self.assertFalse(summary["calibration"]["throughput"]["calibrated"])
                self.assertTrue(summary["calibration"]["latency"]["calibrated"])
                self.assertEqual(summary["kernels"][0]["throughput"]["classification"], "withheld")
                self.assertEqual(summary["kernels"][0]["latency"]["classification"], "improved")
                self.assertEqual(summary["status"], "uncalibrated")

    def test_when_both_modes_pass_every_kernel_is_classified(self):
        summary = _summary(self, _classes(kernel="practically_equivalent"))
        self.assertEqual(summary["status"], "calibrated")
        for mode in record.MODES:
            self.assertEqual(summary["kernels"][0][mode]["classification"], "practically_equivalent")
            self.assertEqual(Fraction(summary["kernels"][0][mode]["point"]), 1)
        text = record.table(summary)
        self.assertNotIn("uncalibrated observation", text)
        self.assertNotIn("withheld", text)

    def test_the_summary_records_its_date_flags_and_recorder_sources(self):
        summary = _summary(self, _classes())
        self.assertEqual((summary["date"], summary["sources_sha256"]), ("2026-10-31", SOURCES))
        self.assertIn("-fcf-protection=none", record.COMPILE_FLAGS)
        self.assertIn("Recorded 2026-10-31 (UTC); baselines and controls compiled with `", record.table(summary))
        sources = record._sources_sha256()
        self.assertEqual(sorted(sources), ["bench.py", "performance.py", "record.py", "targets.py"])
        self.assertTrue(all(len(value) == 64 and int(value, 16) >= 0 for value in sources.values()))
        self.assertIn("a mode is calibrated only when both pass", summary["scope"])
        self.assertNotIn("Calibrated by", summary["scope"])


def _withholding_problems(summary: dict) -> list:
    """Readouts that break the rule: in an uncalibrated mode no classification and no top-level point or interval;
    in a calibrated mode no uncalibrated observation."""
    problems = []
    for line in summary["kernels"]:
        for mode, state in summary["calibration"].items():
            readout = line[mode]
            if readout["status"] != "valid":
                continue
            if state["calibrated"] and "uncalibrated_observation" in readout:
                problems.append(f"{line['kernel']} {mode}: uncalibrated observation in a calibrated mode")
            if not state["calibrated"] and (readout["classification"] != "withheld"
                                            or {"point", "interval"} & set(readout)):
                problems.append(f"{line['kernel']} {mode}: classified or unlabelled in an uncalibrated mode")
    return problems


class CommittedCampaigns(unittest.TestCase):
    def test_every_committed_summary_follows_the_withholding_rule_and_matches_its_table(self):
        paths = sorted((ROOT / "test-data" / "machine-code" / "performance").glob("*/summary.json"))
        self.assertTrue(paths)
        for path in paths:
            with self.subTest(campaign=path.parent.name):
                summary = json.loads(path.read_text())
                self.assertEqual(summary["schema"], record.SCHEMA)
                self.assertEqual(_withholding_problems(summary), [])
                self.assertEqual((path.parent / "summary.md").read_text(), record.table(summary))

    def test_the_rule_check_catches_an_unlabelled_or_classified_readout(self):
        summary = json.loads(next((ROOT / "test-data" / "machine-code" / "performance").glob("*/summary.json"))
                             .read_text())
        mode = next(mode for mode, state in summary["calibration"].items() if not state["calibrated"])
        readout = summary["kernels"][0][mode]
        for planted in (dict(readout, point=readout["uncalibrated_observation"]["point"]),
                        dict(readout, classification="improved")):
            with self.subTest(planted=sorted(planted)):
                summary["kernels"][0][mode] = planted
                self.assertEqual(len(_withholding_problems(summary)), 1)
        calibrated = _summary(self, _classes())
        calibrated["kernels"][0]["latency"]["uncalibrated_observation"] = {"point": "1", "interval": None}
        self.assertEqual(len(_withholding_problems(calibrated)), 1)


class Refusals(unittest.TestCase):
    def test_unsupported_hosts_are_inconclusive_and_measure_nothing(self):
        with tempfile.TemporaryDirectory() as temp, \
                patch.object(record.bench, "unsupported_host", return_value={"status": "inconclusive", "reason": "x"}):
            value = record.record([LIBRARY], Path(temp) / "out")
            self.assertEqual(value["status"], "inconclusive")
            self.assertFalse((Path(temp) / "out").exists())

    @unittest.skipUnless(NATIVE, "needs a Linux x86-64 host with gcc")
    def test_bad_requests_refuse_before_anything_is_built(self):
        with tempfile.TemporaryDirectory() as temp:
            out = Path(temp) / "out"
            for kwargs, reason in (({"names": ["no-such-kernel"]}, "no such kernel"),
                                   ({"calls": 5}, "calls"), ({"seed": -1}, "seed"),
                                   ({"modes": ("sideways",)}, "modes"),
                                   ({"realtime": True}, "realtime scheduling needs"),
                                   ({"names": ["add128-rv64i"]}, "no kernel to measure")):
                with self.subTest(kwargs=kwargs), self.assertRaisesRegex(record.Refused, reason):
                    record.record([LIBRARY], out, **kwargs)
                self.assertFalse(out.exists())
            out.mkdir()
            with self.assertRaisesRegex(record.Refused, "new directory"):
                record.record([LIBRARY], out, names=["add64-x86"])

    def test_a_kernel_named_in_two_libraries_refuses(self):
        with tempfile.TemporaryDirectory() as temp:
            other = Path(temp) / "kernels"
            other.mkdir()
            shutil.copyfile(LIBRARY / "add64-x86.json", other / "add64-x86.json")
            with patch.object(record.bench, "unsupported_host", return_value=None), \
                    patch.object(record.bench, "compiler", return_value=("/usr/bin/gcc", None)):
                with self.assertRaisesRegex(record.Refused, "more than one library"):
                    record.record([LIBRARY, other], Path(temp) / "out", names=["add64-x86"])


@unittest.skipUnless(NATIVE, "needs a Linux x86-64 host with gcc")
class Campaign(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.out = Path(cls.temp.name) / "campaign"
        cls.summary = record.record([LIBRARY], cls.out, names=["add64-x86"], calls=20_000, seed=11)

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def test_every_comparison_is_preregistered_recorded_and_analysed(self):
        campaign = json.loads((self.out / "campaign.json").read_text())
        self.assertEqual(campaign["comparisons"], 6)  # one kernel and two controls, in two modes
        for plan_id, digest in campaign["plans_sha256"].items():
            frozen = json.loads((self.out / "plans" / f"{plan_id}.json").read_text())
            self.assertEqual(performance.digest(frozen), digest)
            observations = json.loads((self.out / "observations" / f"{plan_id}.json").read_text())
            self.assertEqual(observations["plan_sha256"], digest)
            self.assertEqual(len(observations["rows"]), performance.SESSIONS * performance.PAIRS)
            self.assertTrue(all(row["outputs_agreed"] and row["artifact_unchanged"] for row in observations["rows"]))
            report = json.loads((self.out / "reports" / f"{plan_id}.json").read_text())
            self.assertEqual(report, performance.analyze(frozen, observations))
            self.assertEqual(report["status"], "valid")

    def test_sessions_are_separate_processes(self):
        observations = json.loads((self.out / "observations" / "c11.add64-x86.latency.json").read_text())
        sessions = {row["session"]: row["session_id"] for row in observations["rows"]}
        self.assertEqual(len(set(sessions.values())), performance.SESSIONS)

    def test_the_planted_slowdown_is_detected_in_latency_mode(self):
        planted = self.summary["calibration"]["latency"]["controls"]["control-planted-imul8"]
        self.assertEqual(planted["classification"], "regressed")
        self.assertGreater(Fraction(planted["point"]), 2)

    def test_summary_names_scope_environment_and_every_kernel(self):
        self.assertIn(self.summary["status"], ("calibrated", "uncalibrated"))
        self.assertEqual([line["kernel"] for line in self.summary["kernels"]], ["add64-x86"])
        self.assertEqual(self.summary["authority"], "none")
        for key in ("cpu", "compiler", "kernel", "load_average_start", "load_average_end", "timing_flags"):
            self.assertIn(key, self.summary["environment"])
        self.assertEqual(self.summary["environment"]["compile_flags"]["baselines_and_controls"],
                         list(record.COMPILE_FLAGS))
        campaign = json.loads((self.out / "campaign.json").read_text())
        self.assertEqual((self.summary["date"], self.summary["sources_sha256"]),
                         (campaign["date"], campaign["sources_sha256"]))
        text = (self.out / "summary.md").read_text()
        self.assertTrue(text.startswith("# Paired timing against GCC -O2\n"))
        self.assertIn("The recording machine, its load, compiler and call ABI only", text)
        self.assertIn("`add64-x86`", text)

    def test_an_uncalibrated_mode_withholds_its_classifications(self):
        reports = {}
        for path in (self.out / "reports").glob("*.json"):
            value = json.loads(path.read_text())
            reports[tuple(value["plan_id"].split(".")[1:])] = value
        null = dict(reports[("control-null-copy", "latency")], classification="inconclusive")
        reports[("control-null-copy", "latency")] = null
        subjects = [{"name": "add64-x86", "problem": {"target": "x86_64-sysv-register/2"}, "code": b"\x00",
                     "cost": {"bytes": 1, "instructions": 1}}]
        summary = record.summarise(subjects, [], {"add64-x86": {"baseline_c": "x"}}, reports, record.MODES, 20_000,
                                   11, 6, {}, [], date="2026-10-31", sources_sha256=SOURCES)
        self.assertFalse(summary["calibration"]["latency"]["calibrated"])
        readout = summary["kernels"][0]["latency"]
        self.assertEqual(readout["classification"], "withheld")
        self.assertFalse({"point", "interval"} & set(readout))
        self.assertEqual(readout["uncalibrated_observation"]["point"],
                         reports[("add64-x86", "latency")]["point_estimate"]["decimal_nearest"])
        self.assertEqual(summary["status"], "uncalibrated")


@unittest.skipUnless(NATIVE, "needs a Linux x86-64 host with gcc")
class Compiler(unittest.TestCase):
    def setUp(self):
        self.gcc, refused = record.bench.compiler()
        self.assertIsNone(refused)
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.work = Path(self.temp.name)

    def test_no_baseline_or_control_arm_starts_with_endbr64(self):
        subjects, _ = record._subjects([LIBRARY], {"umax-x86"})
        record.build_kernel(self.gcc, self.work / "kernel", subjects[0]["problem"], subjects[0]["code"])
        objects = [self.work / "kernel" / "baseline.o"]
        for name in record.CONTROLS:
            built = record.build_control(self.gcc, self.work / name, name)
            self.assertFalse(built["expected"].startswith(record.ENDBR64))
            objects += [self.work / name / "baseline.o", self.work / name / "candidate.o"]
        for path in objects:
            with self.subTest(path=path.relative_to(self.work)):
                self.assertFalse(record.text_section(path.read_bytes()).startswith(record.ENDBR64))

    def test_an_object_that_keeps_endbr64_stops_the_build(self):
        planted = tuple("-fcf-protection=full" if flag == "-fcf-protection=none" else flag
                        for flag in record.COMPILE_FLAGS)
        with patch.object(record, "COMPILE_FLAGS", planted), \
                self.assertRaisesRegex(ValueError, "starts with endbr64") as raised:
            record.build_control(self.gcc, self.work / "control", "control-null-copy")
        self.assertNotIsInstance(raised.exception, record.Refused)  # a build failure (exit 3), not refused input


@unittest.skipUnless(NATIVE, "needs a Linux x86-64 host with gcc")
class Tampering(unittest.TestCase):
    def test_wrong_expected_bytes_mark_every_row_and_invalidate_the_comparison(self):
        with tempfile.TemporaryDirectory() as temp:
            original = record.build_kernel

            def tampered(gcc, work, problem, code):
                built = original(gcc, work, problem, code)
                _, harness, _ = record._harness(problem, b"\x90" + code[1:])  # the check now expects other bytes
                record._link(gcc, work, harness, [work / "baseline.o", work / "kernel.o"])
                return built

            with patch.object(record, "build_kernel", tampered):
                summary = record.record([LIBRARY], Path(temp) / "out", names=["add64-x86"], calls=10_000,
                                        modes=("latency",))
            self.assertEqual(summary["status"], "invalid")
            self.assertEqual(summary["kernels"][0]["latency"]["classification"], "invalid")
            self.assertIn("artifact changed", " ".join(summary["kernels"][0]["latency"]["reasons"]))

    def test_a_kernel_that_computes_another_function_invalidates_its_comparison(self):
        with tempfile.TemporaryDirectory() as temp:
            original = record.build_kernel

            def wrong(gcc, work, problem, code):  # `mov rax, rdi; ret` returns x, not x + y
                return original(gcc, work, problem, bytes.fromhex("4889f8c3"))

            with patch.object(record, "build_kernel", wrong):
                summary = record.record([LIBRARY], Path(temp) / "out", names=["add64-x86"], calls=10_000,
                                        modes=("latency",))
            self.assertEqual(summary["status"], "invalid")
            self.assertEqual(summary["kernels"][0]["latency"]["classification"], "invalid")
            failures = [f for f in summary["failures"] if f["plan_id"] == "c20261031.add64-x86.latency"]
            self.assertEqual(len(failures), performance.SESSIONS)
            self.assertTrue(all(f["reason"] == "candidate and baseline outputs differ" for f in failures))
            self.assertEqual(len(summary["failures"]), performance.SESSIONS)  # the controls still ran


if __name__ == "__main__":
    unittest.main()
