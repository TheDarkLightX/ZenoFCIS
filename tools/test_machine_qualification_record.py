"""Calibrated paired timing: preregistered plans, real session rows, controls and refusals.

The timing assertions are deliberately coarse: only the planted control's eight dependent multiplies (about 24
cycles on one call of about 5) are asserted as a regression, and only in latency mode. Everything else checks the
recording discipline, which does not depend on the host's speed.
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
        text = (self.out / "summary.md").read_text()
        self.assertIn("This machine, load, compiler and call ABI only", text)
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
                                   11, 6, {}, [])
        self.assertFalse(summary["calibration"]["latency"]["calibrated"])
        self.assertEqual(summary["kernels"][0]["latency"]["classification"], "withheld")
        self.assertEqual(summary["status"], "uncalibrated")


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


if __name__ == "__main__":
    unittest.main()
