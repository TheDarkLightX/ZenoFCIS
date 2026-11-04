"""Replay, baseline-mismatch and unsupported-interface controls for Rust timing."""
import copy
import json
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

from tools import machine_bench_rust
from tools.machine_code import bench, session

ROOT = Path(__file__).resolve().parents[1]
RUSTC = shutil.which("rustc")


class RustBenchControls(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="rust-bench-control-")
        self.work = Path(self.temp.name)
        self.addCleanup(self.temp.cleanup)
        self.entry = json.loads((ROOT / "test-data/machine-code/compiler-kernels/bswap-u64-x86.json").read_text())
        self.problem = self.entry["problem"]

    def artifact(self):
        source = self.work / "problem.json"
        source.write_text(json.dumps(self.problem))
        session.open_session(source, self.work / "session")
        proposal = self.work / "proposal.json"
        proposal.write_text(json.dumps({"schema": "zeno-fcis/machine-proposal/1", "code_hex": self.entry["code_hex"],
                                       "provenance": {"kind": "local-search", "name": "control", "note": "existing compiler bytes"}}))
        self.assertEqual(session.submit(self.work / "session", proposal, 5000)["status"], "equivalent")
        session.emit(self.work / "session", self.work / "artifact", 5000)
        return self.work / "artifact"

    def source(self, expression):
        source = self.work / "reference.rs"
        source.write_text('#[no_mangle]\npub extern "C" fn zeno_baseline(x: u64) -> u64 { ' + expression + ' }\n')
        return source

    def test_tampered_artifact_never_reaches_measurement(self):
        artifact = self.artifact()
        (artifact / "kernel.bin").write_bytes(b"\xc3")
        with patch.object(machine_bench_rust, "measure") as measured:
            with self.assertRaises(ValueError):
                bench.bench(artifact, self.work / "timing", 1000, 3, 5000, self.source("x.swap_bytes()"), Path("rustc"))
            measured.assert_not_called()
        self.assertFalse((self.work / "timing").exists())

    @unittest.skipUnless(RUSTC, "rustc is required for the baseline mismatch control")
    def test_wrong_rust_reference_produces_no_timing_report(self):
        artifact = self.artifact()
        with self.assertRaisesRegex(ValueError, "benchmark command failed"):
            bench.bench(artifact, self.work / "wrong", 1000, 3, 5000, self.source("0"), Path(RUSTC))
        self.assertFalse((self.work / "wrong/report.json").exists())
        commands = json.loads((self.work / "wrong/commands.json").read_text())
        self.assertEqual(commands[-1]["exit"], 3)
        self.assertIn("reference/canary mismatch", commands[-1]["stderr"])
        self.assertNotIn('"rows"', commands[-1]["stdout"])

    def test_constrained_inputs_refuse(self):
        problem = copy.deepcopy(self.problem)
        problem["requires"] = [["const", 1, "1"]]
        with self.assertRaisesRegex(ValueError, "constrained inputs"):
            machine_bench_rust.interface(problem)

    def test_writable_input_dependence_refuses(self):
        problem = json.loads((ROOT / "test-data/machine-code/operators/op-and-legacy-x86.json").read_text())["problem"]
        problem["memory"]["out"][0] = ["initial", "out", 0]
        with self.assertRaisesRegex(ValueError, "initial contents"):
            machine_bench_rust.interface(problem)

    def test_missing_cpu_feature_refuses_before_compiling(self):
        problem = copy.deepcopy(self.problem)
        problem["features"] = ["popcnt"]
        with patch.object(machine_bench_rust.native4, "host_features", return_value=set()):
            result = machine_bench_rust.measure(problem, self.work / "absent-artifact", self.work / "absent-output",
                                               self.work / "absent-source", self.work / "absent-compiler", 1000, 3, "gcc")
        self.assertEqual(result["status"], "refused")
        self.assertFalse((self.work / "absent-output").exists())


if __name__ == "__main__":
    unittest.main()
