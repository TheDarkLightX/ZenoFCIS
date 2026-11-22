"""Resource costs, fixed profile admission, and hardcoded-bound controls."""
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

from machine_code import bench, costs, rewrites, session, tables

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / "tools"
spec = importlib.util.spec_from_file_location("hardcoded_limits", TOOLS / "check_hardcoded_limits.py")
ratchet = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ratchet)


class Costs(unittest.TestCase):
    def test_every_cost_has_a_reason_and_accepts_only_positive_integers(self):
        for name, (default, reason) in costs.DEFAULTS.items():
            self.assertTrue(reason, name)
            self.assertGreater(default, 0, name)
            for value in ("0", "-1", "false", "1.5"):
                with self.subTest(name=name, value=value), mock.patch.dict(os.environ, {"ZENO_FCIS_MACHINE_" + name: value}):
                    with self.assertRaisesRegex(ValueError, "positive integer"):
                        costs.limit(name)
            with mock.patch.dict(os.environ, {"ZENO_FCIS_MACHINE_" + name: str(default + 1)}):
                self.assertEqual(costs.limit(name), default + 1)

    def test_new_process_uses_the_callers_costs_and_refuses_unknown_profile_knobs(self):
        env = dict(os.environ, ZENO_FCIS_MACHINE_SESSION_EVENTS="300", ZENO_FCIS_MACHINE_NATIVE_RANDOM_STATES="7")
        source = "from machine_code import session,native; print(session.MAX_EVENTS,native.RANDOM_VECTORS)"
        result = subprocess.run([sys.executable, "-B", "-c", source], cwd=TOOLS, env=env,
                                capture_output=True, text=True)
        self.assertEqual((result.returncode, result.stdout.strip()), (0, "300 7"), result.stderr)
        env["ZENO_FCIS_MACHINE_MAX_BODY_INSTRUCTIONS"] = "17"
        result = subprocess.run([sys.executable, "-B", "-c", source], cwd=TOOLS, env=env,
                                capture_output=True, text=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("unknown machine-code cost setting", result.stderr)

    def test_benchmark_costs_have_positive_checks_and_only_the_c_counter_width_ceiling(self):
        for iterations, repeats in ((1, 1), (100_000_001, 102)):
            bench.budget(iterations, repeats)
        for iterations, repeats in ((0, 1), (1, 0), (True, 1), (1, 1.5)):
            with self.assertRaisesRegex(ValueError, "positive integer"):
                bench.budget(iterations, repeats)
        with self.assertRaisesRegex(ValueError, "unsigned-long width"):
            bench.budget(1 << 128, 1)

    def test_wasm_costs_refuse_zero_before_allocation(self):
        for locals_count, pages in ((0, 1), (1, 0)):
            with self.assertRaisesRegex(ValueError, "positive integer"):
                tables.wasm_module(None, [], locals_count, pages)
        with self.assertRaisesRegex(ValueError, "memory32"):
            tables.wasm_module(None, [], 1, tables.WASM32_MAX_PAGES + 1)
        with self.assertRaisesRegex(ValueError, "unsigned-32"):
            tables.wasm_module(None, [], tables.WASM_MAX_LOCALS + 1, 1)

    def test_retention_budget_refuses_zero_before_session_intake(self):
        with self.assertRaisesRegex(ValueError, "retained counterexamples must be a positive integer"):
            session.search(Path("session-that-is-not-opened"), retained=0)

    def test_rewrite_costs_reach_the_miner_and_store_in_a_fresh_process(self):
        names = ("REWRITE_ITEMS", "REWRITE_WINDOW", "REWRITE_SOURCES", "REWRITE_BYTES")
        selected = [costs.DEFAULTS[name][0] + 1 for name in names]
        env = dict(os.environ, **{"ZENO_FCIS_MACHINE_" + n: str(v) for n, v in zip(names, selected)})
        source = "from machine_code import rewrites as r; print(r.LIMIT, r.WINDOW, r.SOURCE_LIMIT, r.STORE_BYTES)"
        result = subprocess.run([sys.executable, "-B", "-c", source], cwd=TOOLS, env=env,
                                capture_output=True, text=True)
        self.assertEqual((result.returncode, result.stdout.strip()), (0, " ".join(map(str, selected))), result.stderr)

    def test_rewrite_query_cost_refuses_before_problem_or_donor_intake(self):
        for invalid in (0, -1, True, 1.5):
            with self.assertRaisesRegex(ValueError, "rewrite queries must be a positive integer"):
                rewrites.mine(None, None, 1, None, max_queries=invalid)


class Ratchet(unittest.TestCase):
    def test_current_inventory_covers_the_source(self):
        self.assertEqual(ratchet.check(ROOT), [])

    def test_a_planted_new_cap_and_a_restored_profile_default_are_refused(self):
        with tempfile.TemporaryDirectory(prefix="numeric-bound-control-") as scratch:
            root = Path(scratch)
            shutil.copytree(ROOT / "tools/machine_code", root / "tools/machine_code",
                            ignore=shutil.ignore_patterns("__pycache__"))
            shutil.copy2(ROOT / ratchet.INVENTORY, root / ratchet.INVENTORY)
            path = root / "tools/machine_code/targets.py"
            path.write_text(path.read_text().replace("instructions: list, limits)", "instructions: list, limits=BOUNDED_LIMITS)"))
            planted = root / "tools/machine_code/planted.py"
            planted.write_text("CAP = 7777\ndef check(items, candidates=8888):\n    run(max_candidates=9999)\n    return len(items) <= CAP\n"
                               "parser.add_argument('--solver-ms', type=int, default=6666)\n")
            failures = ratchet.check(root)
            self.assertTrue(any("silently selects a profile" in f for f in failures), failures)
            self.assertTrue(any("unclassified numeric bound" in f and "7777" in f for f in failures), failures)
            self.assertTrue(any("unclassified numeric bound" in f and "8888" in f for f in failures), failures)
            self.assertTrue(any("unclassified numeric bound" in f and "9999" in f for f in failures), failures)
            self.assertTrue(any("unclassified numeric bound" in f and "6666" in f for f in failures), failures)


if __name__ == "__main__":
    unittest.main()
