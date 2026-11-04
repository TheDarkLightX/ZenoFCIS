"""Generated checks for offline integration costs; no MCP server is started."""
import ast
from contextlib import closing
import hashlib
import importlib.util
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from typing import Any
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


imports = load("caps_import_sources", ROOT / "integrations/knowledge/import_sources.py")
sys.path.insert(0, str(ROOT / "integrations/commons"))
from commons import Commons, CommonsError
telemetry = load("caps_commons_telemetry", ROOT / "integrations/commons/telemetry.py")


def mcp_helpers():
    """Compile the actual pure/CLI functions without the unavailable MCP SDK.

    This checks cost validation and CLI propagation, not MCP transport/schema
    registration. Production imports and decorators are deliberately not run.
    """
    source = ROOT / "integrations/mcp/zeno_fcis_synthesis.py"
    names = {"_absolute", "_domain_size", "_count", "_input_limit", "assess_finite_problem",
             "_invoke", "synthesize_finite_core", "verify_finite_core"}
    tree = ast.parse(source.read_text())
    selected = []
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id in
                {"PROFILE", "TARGETS", "DEFAULT_MAX_INPUTS"} for t in node.targets):
            selected.append(node)
        if isinstance(node, ast.FunctionDef) and node.name in names:
            node.decorator_list = []
            selected.append(node)
    namespace = dict(Path=Path, Any=Any, json=json, subprocess=subprocess,
                     ToolError=ValueError, _cli=lambda: "/inert/checker")
    exec(compile(ast.Module(selected, type_ignores=[]), str(source), "exec"), namespace)
    return namespace


def telemetry_bytes(count):
    row = dict(schema=telemetry.SCHEMA, timestamp="2026-01-01T00:00:00Z", actor="caps",
               command=["check"], inputs=[], subject_sha256=None, exit_code=0,
               verdict="accepted", work_units=None, duration_ms=0)
    return json.dumps(row).encode().ljust(count - 1, b" ") + b"\n"


class IntegrationInputLimits(unittest.TestCase):
    def test_mcp_assessment_cost_and_cli_forwarding_without_sdk(self):
        functions = mcp_helpers()
        count = functions["DEFAULT_MAX_INPUTS"] + 1
        with tempfile.TemporaryDirectory() as work:
            problem = Path(work) / "problem.json"
            problem.write_text(json.dumps(dict(profile=functions["PROFILE"],
                inputs=[dict(type=dict(kind="int", min=0, max=count - 1))],
                outputs=[dict(type=dict(kind="bool"))])))
            self.assertFalse(functions["assess_finite_problem"](str(problem))["within_tuple_limits"])
            self.assertTrue(functions["assess_finite_problem"](str(problem), count)["within_tuple_limits"])
            for bad in (0, -1, True, 1.5):
                with self.assertRaises(ValueError):
                    functions["assess_finite_problem"](str(problem), bad)
            result = subprocess.CompletedProcess([], 0, json.dumps(dict(authority="none")), "")
            with mock.patch.object(subprocess, "run", return_value=result) as run:
                for name in ("synthesize_finite_core", "verify_finite_core"):
                    functions[name](str(problem), str(Path(work) / "out"), max_inputs=count)
                    args = run.call_args.args[0]
                    self.assertEqual(args[args.index("--max-inputs") + 1], str(count))

    def test_imported_text_has_positive_cost_and_exact_hash(self):
        count = imports.DEFAULT_MAX_TEXT_BYTES + 1
        with tempfile.TemporaryDirectory() as work:
            path = Path(work) / "inbox.txt"
            raw = b"full original statement".ljust(count, b" ")
            path.write_bytes(raw)
            with self.assertRaises(ValueError):
                imports.inbox(path)
            row, = imports.inbox(path, max_text_bytes=count)
            self.assertIn(hashlib.sha256(raw).hexdigest(), row["evidence_refs"][0])
            for bad in (0, -1, True, 1.5):
                with self.assertRaises(ValueError):
                    imports.inbox(path, max_text_bytes=bad)

    def test_telemetry_intake_refuses_oversize_and_preserves_idempotent_chain(self):
        count = telemetry.DEFAULT_LINE_BYTES + 1
        with tempfile.TemporaryDirectory() as work:
            path = Path(work) / "input.jsonl"
            path.write_bytes(telemetry_bytes(count))
            with closing(Commons(Path(work) / "store", "caps")) as store:
                with self.assertRaises(CommonsError):
                    telemetry.import_telemetry(store, path)
                self.assertEqual(telemetry.import_telemetry(store, path, max_line_bytes=count)["imported"], 1)
                self.assertEqual(telemetry.import_telemetry(store, path, max_line_bytes=count)["duplicates"], 1)
                self.assertTrue(store.verify()["ok"])
                for bad in (0, -1, True, 1.5):
                    with self.assertRaises(CommonsError):
                        telemetry.import_telemetry(store, path, max_line_bytes=bad)


if __name__ == "__main__":
    unittest.main()
