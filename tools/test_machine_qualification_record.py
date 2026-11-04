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

from machine_code import model as profile_model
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
# The analyser's own disclaimer, true of an analysis-only report and false of a campaign, which did time something.
ANALYSIS_ONLY_NONCLAIM = "no measurement, timing or execution was performed here"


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
        self.assertEqual(record.text_section(targets.elf_object("x86_64-sysv-register/1", code, limits=profile_model.BOUNDED_LIMITS)), code)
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
                self.assertNotIn(ANALYSIS_ONLY_NONCLAIM, json.dumps(summary))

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


# Pair ratio per (comparison, mode) for a synthetic campaign: latency is calibrated; throughput is not, because the
# null control regresses there.
SYNTHETIC = {("control-null-copy", "latency"): Fraction(1), ("control-planted-imul8", "latency"): Fraction(3, 2),
             ("control-null-copy", "throughput"): Fraction(2), ("control-planted-imul8", "throughput"): Fraction(3, 2),
             (SUBJECT["name"], "latency"): Fraction(1, 2), (SUBJECT["name"], "throughput"): Fraction(1, 2)}
# Fields that carry a classification or a ratio; in an uncalibrated mode a kernel's saved report may hold them only
# under `uncalibrated_observation` (a top-level `classification` of `withheld` or `invalid` excepted).
RATIO_FIELDS = {"classification", "analysis", "point", "point_estimate", "interval", "pair_ratios", "session_summaries"}


def _synthetic_build(gcc, work, *_):
    """A stand-in for a built pair binary: a file whose digest the recorder rechecks after each session."""
    work.mkdir(mode=0o700)
    (work / "pair").write_bytes(work.name.encode())
    return {"binary": work / "pair", "expected": b"", "baseline_c": "synthetic"}


def _synthetic_session(binary, mode, calls, orders, cpu, realtime=False):
    ratio = SYNTHETIC[(binary.parent.name, mode)]
    return {"pid": 1000, "unchanged": True, "pairs": [[int(1_000_000 * ratio), 1_000_000, True] for _ in orders]}


def _synthetic_campaign(out: Path, session=_synthetic_session) -> dict:
    """record() with its real plans, analysis and persistence, but synthetic builds and session times: no host
    requirement and no speed claim."""
    with patch.object(record.bench, "unsupported_host", return_value=None), \
            patch.object(record.bench, "compiler", return_value=("gcc", None)), \
            patch.object(record, "environment", return_value=dict(ENV)), \
            patch.object(record, "_subjects", return_value=([SUBJECT], [])), \
            patch.object(record, "build_kernel", _synthetic_build), \
            patch.object(record, "build_control", _synthetic_build), \
            patch.object(record, "_session", session):
        return record.record([LIBRARY], out, calls=10_000, seed=1)


def _paths(value, path=()):
    """The key path of every object member in a JSON value."""
    if isinstance(value, dict):
        for key, item in value.items():
            yield path + (key,)
            yield from _paths(item, path + (key,))
    elif isinstance(value, list):
        for item in value:
            yield from _paths(item, path)


def _report_problems(report: dict) -> list:
    """Ways a saved report breaks the rule: it must be a campaign report carrying its mode's calibration decision,
    with no part of an analysis-only report (its schema or its nonclaims) anywhere inside it; a kernel's report in an
    uncalibrated mode has no classification but `withheld` or `invalid` and no ratio outside
    `uncalibrated_observation`, which itself has no classification; in a calibrated mode, no uncalibrated
    observation."""
    name = report.get("plan_id")
    schema = getattr(record, "REPORT_SCHEMA", None)
    if report.get("schema") != schema or type(report.get("mode_calibrated")) is not bool:
        return [f"{name}: not a campaign report carrying its mode's calibration decision"]
    text = json.dumps(report)
    problems = [f"{name}: carries the analysis-only report's {part}"
                for part, mark in (("schema", performance.REPORT_SCHEMA), ("nonclaims", ANALYSIS_ONLY_NONCLAIM))
                if mark in text]
    if report.get("role") != "kernel":
        return problems
    if report["mode_calibrated"]:
        return problems + ([f"{name}: uncalibrated observation in a calibrated mode"]
                           if "uncalibrated_observation" in report else [])
    if report.get("classification") not in ("withheld", "invalid"):
        problems.append(f"{name}: classified in an uncalibrated mode")
    for path in _paths(report):
        if path[0] == "uncalibrated_observation":
            if path[-1] == "classification":
                problems.append(f"{name}: classification inside the uncalibrated observation")
        elif path[-1] in RATIO_FIELDS and path != ("classification",):
            problems.append(f"{name}: unlabelled {'.'.join(path)} in an uncalibrated mode")
    return problems


class SavedReports(unittest.TestCase):
    """The per-comparison reports a campaign saves, under synthetic session times, so this runs on every host."""

    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.out = Path(cls.temp.name) / "campaign"
        cls.summary = _synthetic_campaign(cls.out)
        cls.keys = [(name, mode) for name in (SUBJECT["name"], *record.CONTROLS) for mode in record.MODES]
        cls.saved = {key: json.loads((cls.out / "reports" / f"c1.{key[0]}.{key[1]}.json").read_text())
                     for key in cls.keys}

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def _replayed(self, key) -> dict:
        frozen = json.loads((self.out / "plans" / f"c1.{key[0]}.{key[1]}.json").read_text())
        observations = json.loads((self.out / "observations" / f"c1.{key[0]}.{key[1]}.json").read_text())
        return performance.analyze(frozen, observations)

    def test_the_fixture_has_one_calibrated_and_one_uncalibrated_mode(self):
        self.assertEqual(self.summary["status"], "uncalibrated")
        self.assertTrue(self.summary["calibration"]["latency"]["calibrated"])
        self.assertFalse(self.summary["calibration"]["throughput"]["calibrated"])
        self.assertEqual(sorted(path.name for path in (self.out / "reports").iterdir()),
                         sorted(f"c1.{name}.{mode}.json" for name, mode in self.keys))

    def test_no_saved_report_classifies_or_shows_an_unlabelled_ratio_in_an_uncalibrated_mode(self):
        self.assertEqual([problem for report in self.saved.values() for problem in _report_problems(report)], [])
        withheld = self.saved[(SUBJECT["name"], "throughput")]
        self.assertEqual((withheld["classification"], withheld["mode_calibrated"]), ("withheld", False))
        self.assertEqual(Fraction(withheld["uncalibrated_observation"]["point_estimate"]["exact"]), Fraction(1, 2))
        classified = self.saved[(SUBJECT["name"], "latency")]
        self.assertEqual((classified["classification"], classified["mode_calibrated"]), ("improved", True))
        self.assertEqual(classified["analysis"]["classification"], "improved")

    def test_the_rule_check_catches_a_classified_or_unlabelled_saved_report(self):
        withheld = self.saved[(SUBJECT["name"], "throughput")]
        observed = withheld["uncalibrated_observation"]
        analysis = self._replayed((SUBJECT["name"], "throughput"))
        for planted in (dict(withheld, classification="improved"), dict(withheld, analysis=analysis),
                        dict(withheld, point_estimate=observed["point_estimate"]),
                        dict(withheld, uncalibrated_observation=dict(observed, classification="improved")),
                        dict(withheld, mode_calibrated=None), analysis):
            with self.subTest(planted=sorted(planted)):
                self.assertTrue(_report_problems(planted))
        calibrated = self.saved[(SUBJECT["name"], "latency")]
        self.assertTrue(_report_problems(dict(calibrated, uncalibrated_observation={})))
        # An analysis-only report embedded whole, as in a calibrated kernel's or any control's report, is caught.
        for key in ((SUBJECT["name"], "latency"), ("control-null-copy", "throughput"),
                    ("control-planted-imul8", "latency")):
            with self.subTest(embedded=key):
                self.assertTrue(_report_problems(dict(self.saved[key], analysis=self._replayed(key))))

    def test_campaign_reports_are_distinguishable_from_analysis_only_reports(self):
        for key, report in self.saved.items():
            with self.subTest(comparison=key):
                self.assertEqual(report["schema"], record.REPORT_SCHEMA)
                self.assertNotEqual(report["schema"], performance.REPORT_SCHEMA)
                self.assertEqual((report["campaign"], report["subject"], report["mode"]), ("c1", *key))
                self.assertEqual(report["mode_calibrated"], self.summary["calibration"][key[1]]["calibrated"])
                self.assertNotIn(ANALYSIS_ONLY_NONCLAIM, json.dumps(report))
                self.assertNotIn(performance.REPORT_SCHEMA, json.dumps(report))
        alone = self._replayed((SUBJECT["name"], "latency"))
        self.assertEqual(alone["schema"], performance.REPORT_SCHEMA)
        self.assertFalse({"campaign", "mode_calibrated"} & set(alone))
        self.assertIn(ANALYSIS_ONLY_NONCLAIM, alone["nonclaims"])
        self.assertNotIn(ANALYSIS_ONLY_NONCLAIM, json.dumps(self.summary))

    def test_every_saved_report_replays_from_its_saved_plan_and_rows(self):
        for key, report in self.saved.items():
            with self.subTest(comparison=key):
                analysis = self._replayed(key)
                calibrated = self.summary["calibration"][key[1]]["calibrated"]
                self.assertEqual(report, record.campaign_report("c1", *key, analysis, calibrated))
                self.assertEqual(report["observations_sha256"], analysis["observations_sha256"])
        analysis = self._replayed((SUBJECT["name"], "throughput"))
        self.assertEqual(self.saved[(SUBJECT["name"], "throughput")]["uncalibrated_observation"],
                         {field: analysis[field] for field in record.OBSERVED_FIELDS})
        # A field the analysis adds later must be placed deliberately, not carried into a withheld report unseen.
        self.assertLessEqual(set(analysis), {*record.IDENTITY_FIELDS, *record.OBSERVED_FIELDS, "classification",
                                             "schema", "authority", "status", "nonclaims"})

    def test_control_reports_keep_their_classification_as_the_calibration_check(self):
        for mode in record.MODES:
            for name in record.CONTROLS:
                with self.subTest(control=name, mode=mode):
                    report = self.saved[(name, mode)]
                    summary = self.summary["calibration"][mode]["controls"][name]
                    self.assertEqual(report["role"], "control")
                    self.assertEqual(report["classification"], summary["classification"])
                    self.assertEqual(report["control"], {"expected": record.EXPECTED_CONTROL[name],
                                                         "passed": summary["classification"]
                                                         == record.EXPECTED_CONTROL[name]})
        self.assertFalse(self.saved[("control-null-copy", "throughput")]["control"]["passed"])

    def test_saved_reports_agree_with_the_summary(self):
        line = self.summary["kernels"][0]
        for mode in record.MODES:
            with self.subTest(mode=mode):
                report = self.saved[(SUBJECT["name"], mode)]
                self.assertEqual(report["classification"], line[mode]["classification"])
                self.assertEqual(report["observations_sha256"], line[mode]["observations_sha256"])

    def test_an_invalid_comparison_keeps_only_its_reasons(self):
        def disagreeing(binary, mode, *rest):  # the kernel's two arms fold to different values in every pair
            value = _synthetic_session(binary, mode, *rest)
            if binary.parent.name == SUBJECT["name"]:
                value["pairs"] = [[candidate, baseline, False] for candidate, baseline, _ in value["pairs"]]
            return value

        with tempfile.TemporaryDirectory() as temp:
            out = Path(temp) / "campaign"
            summary = _synthetic_campaign(out, disagreeing)
            self.assertEqual(summary["status"], "invalid")
            for mode in record.MODES:
                with self.subTest(mode=mode):
                    report = json.loads((out / "reports" / f"c1.{SUBJECT['name']}.{mode}.json").read_text())
                    self.assertEqual((report["status"], report["classification"]), ("invalid", "invalid"))
                    self.assertTrue(report["reasons"])
                    self.assertFalse({"analysis", "uncalibrated_observation"} & set(report))
                    self.assertEqual(_report_problems(report), [])

    def test_no_report_is_written_before_calibration_is_decided(self):
        with tempfile.TemporaryDirectory() as temp, \
                patch.object(record, "summarise", side_effect=RuntimeError("calibration not decided")):
            out = Path(temp) / "campaign"
            with self.assertRaisesRegex(RuntimeError, "calibration not decided"):
                _synthetic_campaign(out)
            self.assertEqual(len(list((out / "observations").iterdir())), len(self.keys))
            self.assertEqual(list((out / "reports").iterdir()), [])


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
            analysis = performance.analyze(frozen, observations)
            self.assertEqual(analysis["status"], "valid")
            _, name, mode = plan_id.split(".")
            report = json.loads((self.out / "reports" / f"{plan_id}.json").read_text())
            self.assertEqual(report, record.campaign_report(
                campaign["campaign"], name, mode, analysis, self.summary["calibration"][mode]["calibrated"]))
            self.assertEqual(_report_problems(report), [])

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
        for path in (self.out / "plans").glob("*.json"):
            frozen = json.loads(path.read_text())
            observations = json.loads((self.out / "observations" / path.name).read_text())
            reports[tuple(frozen["plan_id"].split(".")[1:])] = performance.analyze(frozen, observations)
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
