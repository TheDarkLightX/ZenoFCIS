"""Catalogue workbench MCP tools: direct calls, refusals, the server's registration of them, and a real MCP
client session. The registration is checked without the MCP SDK through a recording stand-in; the client
session needs the pinned SDK and skips without it."""

import contextlib
import importlib
import sys
import types
import unittest
from unittest import mock

import zeno_fcis_catalogue as tools

TOOL_NAMES = ["catalogue_summary", "catalogue_coverage", "catalogue_entry", "catalogue_query", "catalogue_recheck",
              "catalogue_defects", "workbench_search"]


class CatalogueToolCalls(unittest.TestCase):
    def test_summary_and_coverage_contracts(self):
        summary = tools.catalogue_summary()
        self.assertEqual(summary["authority"], "none")
        self.assertEqual(summary["denominator"], 75)
        self.assertIn("owner-local-91-entry-idiom-catalogue", summary["not_checked_against"])
        self.assertTrue(summary["by_grade"])
        self.assertEqual(summary["defects"]["status"], "valid")
        coverage = tools.catalogue_coverage()
        self.assertEqual(coverage["denominator"], len(coverage["problems"]))

    def test_entry_query_and_recheck(self):
        entry = tools.catalogue_entry("kernel:abs-x86")
        self.assertEqual(entry["kind"], "kernel")
        matches = tools.catalogue_query(["MachineKernel", "TargetRV64I"], "kernel")["matches"]
        self.assertTrue(matches)
        self.assertTrue(all(match["id"].endswith("-rv64i") for match in matches))
        recheck = tools.catalogue_recheck("kernel:abs-x86")
        self.assertEqual(recheck["exit"], 0)
        self.assertEqual(recheck["status"], "established")
        self.assertEqual([item["state"] for item in recheck["evidence"]][:2], ["decoded-machine-checked", "abi-qualified"])

    def test_defect_log_is_valid_and_summarised(self):
        log = tools.catalogue_defects()
        self.assertEqual((log["status"], log["problems"], log["authority"]), ("valid", [], "none"))
        self.assertEqual(log["metrics"]["records"], len(log["records"]))

    def test_search_is_bounded_and_carries_no_authority(self):
        result = tools.workbench_search("membership", 4)
        self.assertEqual(result["outcome"], "equivalent")
        self.assertEqual(result["authority"], "none")
        self.assertIn("source_identity", result)

    def test_refusals(self):
        for call in (lambda: tools.catalogue_entry("abs-x86"), lambda: tools.catalogue_entry("kernel:../x"),
                     lambda: tools.catalogue_entry("kernel:not-a-kernel"),
                     lambda: tools.catalogue_query([]), lambda: tools.catalogue_query(["a b"]),
                     lambda: tools.catalogue_query(["MachineKernel"], "anything"),
                     lambda: tools.catalogue_recheck("operator:binary-contains"),
                     lambda: tools.workbench_search("sorting"), lambda: tools.workbench_search("membership", 33)):
            with self.assertRaises(tools.CatalogueToolError):
                call()


class TimeLimit(unittest.TestCase):
    def test_the_time_limit_kills_the_command_and_its_work(self):
        import shutil
        import subprocess
        import time
        if shutil.which("pgrep") is None:
            self.skipTest("pgrep is not available")
        marker = ["recheck", "--id", "family:floyd-warshall"]  # a live check of several seconds
        with self.assertRaisesRegex(tools.CatalogueToolError, "time limit"):
            tools._run(marker, timeout=0.5)
        time.sleep(0.2)
        left = subprocess.run(["pgrep", "-f", "cli.py recheck --id family:floyd-warshall"], capture_output=True)
        self.assertEqual(left.returncode, 1, left.stdout)


class CatalogueToolsRegistration(unittest.TestCase):
    """What zeno_fcis_synthesis registers, recorded by a stand-in for the three SDK names it imports."""

    def register(self, catalogue_tools=None):
        """Import the server against the stand-in; (name, annotations, function) per registration, and its ToolError."""
        recorded = []

        class ToolError(Exception):
            pass

        class MCPServer:
            def __init__(self, name):
                self.name = name

            def tool(self, annotations=None):
                def decorate(function):
                    recorded.append((function.__name__, annotations, function))
                    return function
                return decorate

        stand_in = {name: types.ModuleType(name) for name in
                    ("mcp", "mcp.server", "mcp.server.mcpserver", "mcp.server.mcpserver.exceptions")}
        stand_in["mcp.server"].MCPServer = MCPServer
        stand_in["mcp.server.mcpserver.exceptions"].ToolError = ToolError
        reduced = (mock.patch.object(tools, "TOOLS", catalogue_tools) if catalogue_tools is not None
                   else contextlib.nullcontext())
        with mock.patch.dict(sys.modules, stand_in), reduced:
            sys.modules.pop("zeno_fcis_synthesis", None)
            importlib.import_module("zeno_fcis_synthesis")
        return recorded, ToolError

    def test_each_catalogue_tool_is_registered_once_read_only(self):
        recorded, _ = self.register()
        names = [name for name, _, _ in recorded]
        self.assertEqual([handler.__name__ for handler in tools.TOOLS], TOOL_NAMES)
        self.assertEqual(len(names), len(set(names)), "no tool name is registered twice")
        annotations = {name: value for name, value, _ in recorded}
        for name in TOOL_NAMES:
            with self.subTest(tool=name):
                self.assertIs(annotations[name], tools.ANNOTATIONS, "the catalogue branch, not another one")
        self.assertEqual(tools.ANNOTATIONS, {"readOnlyHint": True, "destructiveHint": False, "openWorldHint": False})
        # Control: the stand-in tells registrations apart; the synthesis tools carry no annotations.
        self.assertIsNone(annotations["synthesize_finite_core"])

    def test_a_registered_tool_wraps_its_handler_and_refuses_as_a_tool_error(self):
        recorded, tool_error = self.register()
        entry = {name: function for name, _, function in recorded}["catalogue_entry"]
        self.assertIs(entry.__wrapped__, tools.catalogue_entry)
        with self.assertRaises(tool_error) as refused:
            entry(entry_id="nonsense")
        self.assertIsInstance(refused.exception.__cause__, tools.CatalogueToolError)

    def test_planted_missing_handler_is_not_registered(self):
        """The stand-in records only what the server registers, so a dropped handler shows up as missing."""
        recorded, _ = self.register(tuple(handler for handler in tools.TOOLS if handler is not tools.catalogue_entry))
        names = {name for name, _, _ in recorded}
        self.assertNotIn("catalogue_entry", names)
        self.assertEqual(set(TOOL_NAMES) - names, {"catalogue_entry"})


class CatalogueToolsOverMCP(unittest.IsolatedAsyncioTestCase):
    async def test_registered_and_callable_through_a_real_client(self):
        try:
            from mcp import Client
            from zeno_fcis_synthesis import mcp
        except ImportError:
            self.skipTest("the pinned MCP SDK is not installed; CatalogueToolsRegistration checks the "
                          "registration without it")
        async with Client(mcp) as client:
            listed = {tool.name: tool for tool in (await client.list_tools()).tools}
            for name in TOOL_NAMES:
                self.assertIn(name, listed)
                self.assertTrue(listed[name].annotations.read_only_hint)
                self.assertFalse(listed[name].annotations.destructive_hint)
            summary = (await client.call_tool("catalogue_summary", {})).structured_content
            self.assertEqual(summary["denominator"], 75)
            refused = await client.call_tool("catalogue_entry", {"entry_id": "nonsense"})
            self.assertTrue(refused.is_error)


if __name__ == "__main__":
    unittest.main()
