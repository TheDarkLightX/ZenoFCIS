"""Refusal and retry on fresh coverage and loop output paths."""

import json
import hashlib
import os
import shutil
import subprocess
import sys
import unittest
from unittest.mock import patch

from test_input_schema import HERE, NATIVE, ROOT, WATCHDOG_SECONDS, Routes, lowered_contract, production, snapshot


@unittest.skipUnless(NATIVE, "set COVERAGE_TEST_BIN to the pinned zeno-fcis CLI")
class RefusalStagingTests(Routes):
    def command(self, *args):
        return subprocess.run([sys.executable, "-B", *map(str, args)], cwd=HERE, capture_output=True, text=True,
                              timeout=WATCHDOG_SECONDS, env={**os.environ, "ZENO_FCIS_BIN": str(NATIVE)})

    def native(self, *args):
        result = subprocess.run([NATIVE, *args, "--format", "json"], capture_output=True, text=True,
                                timeout=WATCHDOG_SECONDS)
        return result.returncode, json.loads(result.stdout)

    def test_coverage_report_binds_policy_admission_sources(self):
        contract = lowered_contract(self.root / "contract")
        result = self.command("run.py", "coverage", contract, "--zal", "examples/order2.zal", "--out", self.out)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        sources = json.loads((self.out / "coverage.json").read_bytes())["adapter_sources"]
        for name in ("input_schema.py", "loop_workspace.py"):
            with self.subTest(source=name):
                self.assertEqual(sources.get(name), hashlib.sha256((HERE / name).read_bytes()).hexdigest())

    def test_first_native_review_contract_invalid_refuses_before_output_and_can_retry(self):
        contract = lowered_contract(self.root / "contract")
        examples = contract / "tests/decision-examples.txt"
        good = examples.read_bytes()
        examples.write_text("not an example\n", encoding="ascii")
        code, comparison = self.native("contract", "diff", contract, contract)
        self.assertEqual((code, comparison["status"]), (0, "classified"))
        code, review = self.native("contract", "review", contract, "--gaps")
        self.assertEqual((code, review["error"]["code"]), (1, "contract-invalid"))
        command = ("run.py", "coverage", contract, "--zal", "examples/order2.zal", "--out", self.out)
        self.assertFalse(self.out.exists())
        refusal = self.run_route(*command, expected=65, env={"ZENO_FCIS_BIN": NATIVE})
        self.assertEqual(refusal.stdout, "")
        packet = json.loads(refusal.stderr)
        self.assertEqual((packet["status"], packet["authority"]), ("refused", "none"))
        self.assertIn("contract-invalid: tests/decision-examples.txt line 1", packet["reason"])
        examples.write_bytes(good)
        retry = self.command(*command)
        self.assertEqual(retry.returncode, 0, retry.stdout + retry.stderr)
        self.assertEqual((self.out / "subject/tests/decision-examples.txt").read_bytes(), good)
        self.assertTrue((self.out / "packets/0001.stdout").is_file())

    def test_loop_subject_preparation_and_family_refusals_leave_a_retryable_path(self):
        good = ROOT / "examples/guide-counter"
        bad = self.root / "spaced-counter"
        shutil.copytree(good, bad)
        project = bad / "project.zeno"
        text = project.read_text(encoding="ascii")
        spaced = text.replace("Units in 0..=2", "Units  in 0..=2")
        self.assertNotEqual(spaced, text)
        project.write_text(spaced, encoding="ascii")
        code, packet = self.native("contract", "diff", bad, bad)
        self.assertEqual((code, packet["status"]), (0, "classified"))
        for source, reason in ((["--contract", bad], "the loop language cannot describe"),
                               (["--family", "no-such-family"], "unknown family: no-such-family")):
            with self.subTest(source=source[0]):
                folder = self.root / source[0][2:]
                folder.mkdir()
                output = folder / "loop.json"
                self.write(f"{folder.name}/loop.json.lock", b"")
                command = ("terminal.py", "loop", "init", "--workspace", output, "--cli", NATIVE)
                refusal = self.run_route(*command, *source)
                self.assertIn(reason, json.loads(refusal.stderr)["diagnostic"])
                self.assertFalse(output.exists())
                retry = self.command(*command, "--contract", good)
                self.assertEqual(retry.returncode, 0, retry.stderr)
                self.assertTrue(output.is_file())

    def test_view_preparation_failure_leaves_a_retryable_path(self):
        loop = production("loop_workspace")
        workspace = loop.LoopWorkspace(self.out, NATIVE)
        self.write("out.lock", b"")
        good = ROOT / "examples/guide-counter"
        before = snapshot(self.root)
        with patch.object(loop.LoopWorkspace, "view", side_effect=loop.Refusal("injected final view refusal")):
            with self.assertRaisesRegex(loop.Refusal, "injected final view refusal"):
                workspace.init(contract=good)
        self.assertEqual(snapshot(self.root), before, sorted(p.name for p in self.root.iterdir()))
        self.assertEqual(workspace.init(contract=good)["workspace"], str(self.out))
        self.assertTrue(self.out.is_file())
