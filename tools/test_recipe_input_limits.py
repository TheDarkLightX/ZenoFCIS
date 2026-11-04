"""Generated cap regressions for the three source-pinned graph examples."""
import unittest

from catalogue_workbench.known_recipe_examples.sources import bellman, scc, zero_one


class RecipeInputLimits(unittest.TestCase):
    def test_complete_edge_lists_above_default_and_bad_costs(self):
        count = bellman.DEFAULT_MAX_EDGES + 1
        edges = ((0, 1, 1),) * count
        for module in (bellman, zero_one):
            self.assertEqual(module.shortest_distances(2, edges, 0).reason, "edge-limit")
            result = module.shortest_distances(2, edges, 0, max_edges=count)
            self.assertEqual((result.status, result.distances), ("ok", (0, 1)))
            self.assertGreaterEqual(result.scanned, count)
            for bad in (0, -1, True, 1.5):
                self.assertEqual(module.shortest_distances(2, edges, 0, max_edges=bad).reason, "invalid-edge-limit")
        arcs = ((0, 1),) * (count - 1) + ((1, 0),)
        self.assertEqual(scc.scc(2, arcs).reason, "resource-cap")
        # The final edge joins the two components, detecting truncation.
        result = scc.scc(2, arcs, max_edges=count)
        self.assertEqual((result.status, result.components), ("ok", ((0, 1),)))
        for bad in (0, -1, True, 1.5):
            self.assertEqual(scc.scc(2, arcs, max_edges=bad).reason, "invalid-edge-limit")


if __name__ == "__main__":
    unittest.main()
