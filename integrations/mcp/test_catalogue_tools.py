"""Catalogue workbench MCP tools: direct calls, refusals, and a real MCP client session."""

import unittest

import zeno_fcis_catalogue as tools


class CatalogueToolCalls(unittest.TestCase):
    def test_summary_and_coverage_contracts(self):
        summary = tools.catalogue_summary()
        self.assertEqual(summary["authority"], "none")
        self.assertEqual(summary["denominator"], 75)
        self.assertIn("owner-local-91-entry-idiom-catalogue", summary["not_checked_against"])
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
        self.assertEqual([k["status"] for k in recheck["output"]["kernels"]], ["equivalent"])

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


class CatalogueToolsOverMCP(unittest.IsolatedAsyncioTestCase):
    async def test_registered_and_callable_through_a_real_client(self):
        try:
            from mcp import Client
            from zeno_fcis_synthesis import mcp
        except ImportError:
            self.skipTest("the pinned MCP SDK is not installed")
        async with Client(mcp) as client:
            listed = {tool.name: tool for tool in (await client.list_tools()).tools}
            for name in ("catalogue_summary", "catalogue_coverage", "catalogue_entry", "catalogue_query",
                         "catalogue_recheck", "workbench_search"):
                self.assertIn(name, listed)
                self.assertTrue(listed[name].annotations.read_only_hint)
                self.assertFalse(listed[name].annotations.destructive_hint)
            summary = (await client.call_tool("catalogue_summary", {})).structured_content
            self.assertEqual(summary["denominator"], 75)
            refused = await client.call_tool("catalogue_entry", {"entry_id": "nonsense"})
            self.assertTrue(refused.is_error)


if __name__ == "__main__":
    unittest.main()
