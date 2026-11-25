"""Regression checks for the documented profile-2/3 model-work envelope."""
import ast
from collections import Counter
from contextlib import ExitStack
from hashlib import sha256
import json
import os
from pathlib import Path
import re
from runpy import run_path
import subprocess
import sys
import unittest
from unittest.mock import patch

import behavior2 as behavior
import factory
import model_work
import symmetry2


HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
BOUND = ROOT / "docs/zal/BOUND.md"
METER_CALLS = {"charge", "spend", "items"}
IGNORED_DIRS = {".git", ".venv", "__pycache__", "node_modules", "target"}
REJECTING = """zal 2;
machine reviewer;
states idle, ready;
events tick;
context none;
initial idle;
step atomic; frame control_and_variables;
default reject closed unchanged;
"""
MOVING = REJECTING + "rule move: idle + tick [true] -> accept ready;\n"


def documented_section(heading):
    return BOUND.read_text(encoding="utf-8").split(f"\n## {heading}\n", 1)[1].split("\n## ", 1)[0]


def meter_sites():
    for directory, children, files in os.walk(ROOT):
        children[:] = sorted(name for name in children if name not in IGNORED_DIRS)
        for name in sorted(files):
            if not name.endswith(".py") or name.startswith("test"):
                continue
            path = Path(directory) / name
            nodes = ast.walk(ast.parse(path.read_bytes(), filename=str(path)))
            for node in nodes:
                if isinstance(node, ast.Import) and any(
                    alias.name == "model_work" and alias.asname for alias in node.names
                ):
                    raise AssertionError(f"{path}:{node.lineno}: import model_work without an alias")
                if isinstance(node, ast.ImportFrom) and node.module == "model_work" and any(
                    alias.name in METER_CALLS | {"*"} for alias in node.names
                ):
                    raise AssertionError(f"{path}:{node.lineno}: call meter helpers through model_work")
                if not isinstance(node, ast.Call):
                    continue
                call = node.func
                qualified = (isinstance(call, ast.Attribute) and call.attr in METER_CALLS
                             and isinstance(call.value, ast.Name) and call.value.id == "model_work")
                forwarding = path == HERE / "model_work.py" and (
                    isinstance(call, ast.Name) and call.id == "spend"
                    or isinstance(call, ast.Attribute) and call.attr == "charge"
                    and isinstance(call.value, ast.Name) and call.value.id == "work")
                if qualified or forwarding:
                    yield path.relative_to(ROOT).as_posix(), node.lineno


def measure(action, phases):
    """Measure disjoint calls on the caller's meter, then account for the remaining visits."""
    with model_work.using() as work, ExitStack() as patches:
        counts = Counter()

        def count(label, function):
            def call(*args, **kwargs):
                before = work.used
                result = function(*args, **kwargs)
                counts[label] += work.used - before
                return result
            return call

        for label, owner, name in phases:
            patches.enter_context(patch.object(owner, name, count(label, getattr(owner, name))))
        result = action()
    counts["remaining"] = work.used - sum(counts.values())
    counts["total"] = work.used
    return result, counts


class WorkBoundTests(unittest.TestCase):
    def test_direct_charge_inventory_and_source_pins(self):
        section = documented_section("Direct charge inventory")
        rows = re.findall(r"^\| `([^`]+\.py)` \| ([\d, ]+) \|", section, re.M)
        expected = Counter((f"integrations/zal/{name}", int(line))
                           for name, lines in rows for line in lines.split(","))
        self.assertEqual(Counter(meter_sites()), expected, "direct meter charge inventory")
        pins = re.findall(r"^- `([^`]+\.py)` `([0-9a-f]{64})`$", section, re.M)
        self.assertCountEqual([name for name, _ in pins], {name for name, _ in rows},
                              "direct meter charge inventory: pinned sources")
        for name, digest in pins:
            self.assertEqual(sha256((HERE / name).read_bytes()).hexdigest(), digest,
                             f"direct meter charge inventory: {name} source pin")

    def test_calculator_matches_default_and_route_table(self):
        calculator = str(BOUND.with_name("work_bound.py"))
        output = subprocess.check_output([sys.executable, "-B", calculator])
        calculation = json.loads(output)
        rows = re.findall(r"^\| (.+) \| [\d,]+ \| ([\d,]+) \|$",
                          documented_section("Route table"), re.M)
        self.assertEqual(len(rows), 18, "model-work route table: documented route count")
        self.assertEqual(calculation["routes"], {route: int(value.replace(",", "")) for route, value in rows},
                         "model-work route table: calculated work by route")
        self.assertEqual(calculation["maximum"], max(calculation["routes"].values()), "model-work route maximum")
        self.assertEqual(calculation["maximum"], model_work.DEFAULT_BUDGET_WORK, "default model-work allowance")
        self.assertEqual(run_path(calculator)["IR_DEPTH"], behavior.MAX_IR_DEPTH, "truth-tree work depth")

    def assert_counts(self, case, counts, expected):
        for label, units in expected.items():
            self.assertEqual(counts[label], units, f"{case}: {label} work")
        self.assertEqual(set(counts), set(expected), f"{case}: accounted charge classes")

    def test_rejecting_pair_and_invariant_advisory_counts(self):
        phases = (
            ("configuration and context pools", behavior._Graph, "__init__"),
            ("outcomes", behavior.FiniteStateMachine, "outcome"),
            ("reachability", behavior._Graph, "explore"),
            ("invariant advisory", behavior, "_advisories"),
        )
        for label, invariant, advisory, remaining, total in (
            ("without invariant", "", 0, 3, 9),
            ("with invariant", "invariant tautology: true;\n", 4, 6, 16),
        ):
            with self.subTest(model=label):
                model = behavior.parse(REJECTING + invariant)
                report, counts = measure(lambda: behavior.check(model), phases)
                self.assertEqual(report["status"], "pass-with-scope", f"{label}: check status")
                self.assert_counts(label, counts, {"configuration and context pools": 3, "outcomes": 2,
                                                   "reachability": 1,
                                                   "invariant advisory": advisory, "remaining": remaining,
                                                   "total": total})

    def test_symmetry_orbit_edge_copy_counts(self):
        source = REJECTING.replace("idle, ready", "idle, ready, waiting")
        model = behavior.parse(source + "symmetry exchange: swap (ready waiting);\n")
        report, counts = measure(lambda: behavior.check(model), (
            ("symmetry obligations", symmetry2, "check_obligations"),
            ("orbit construction", symmetry2.OrbitGraph, "__init__"),
            ("orbit reachability and edge copies", symmetry2.OrbitGraph, "explore"),
        ))
        self.assertEqual(report["symmetry"]["orbits"], 2, "symmetry orbit construction")
        self.assert_counts("symmetry", counts, {"symmetry obligations": 13, "orbit construction": 14,
                                               "orbit reachability and edge copies": 4, "remaining": 8, "total": 39})

    def test_export_inherits_check_counts(self):
        model = behavior.parse(MOVING)
        files, counts = measure(lambda: factory.lower(model), (("inherited check", behavior, "check"),))
        self.assertIn("project.zeno", files, "export lowering result")
        self.assert_counts("export", counts, {"inherited check": 12, "remaining": 21, "total": 33})

    def test_game_solver_counts(self):
        model = behavior.parse(MOVING + """player user moves in idle;
player operator moves in ready;
property reaches: user can force eventually (state == ready);
""")
        report, counts = measure(lambda: behavior.check(model), (
            ("game graph", behavior, "_game_graph"),
            ("game objective", behavior, "_reduce_game"),
            ("fixed point", behavior, "_fixed_point_winners"),
            ("parity", behavior, "_parity_winners"),
        ))
        self.assertTrue(report["properties"]["reaches"]["initial_wins"], "game solver agrees on initial winner")
        self.assert_counts("game", counts, {"game graph": 2, "game objective": 2, "fixed point": 33,
                                           "parity": 10, "remaining": 12, "total": 59})
