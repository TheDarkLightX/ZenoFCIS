"""The registered route matrix runs in the suite (review F7).

Every route in qa/deep_json_routes.txt runs with each of the driver's four fixtures: the 30,000-level array, a
right-shape value nested 2,000 levels, a valid shared workspace whose evidence nests 2,000 levels, and the wrong
top-level type []. Without COVERAGE_TEST_BIN, the rows that need the pinned native CLI are left out; with it, every
row runs against that binary. Each row must give its documented outcome: the route's refusal exit with refusal
output, no traceback and no written path, or the per-fixture outcome the driver records in OUTCOMES.
"""

import importlib.util
import os
from pathlib import Path
import sys
import unittest

HERE = Path(__file__).resolve().parent
_spec = importlib.util.spec_from_file_location("zal_deep_json_routes", HERE / "qa/deep_json_routes.py")
routes = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(routes)
NATIVE = os.environ.get("COVERAGE_TEST_BIN")
# An optional comma-separated route subset, for a focused rerun of named rows; the suite runs every row.
SELECTED = set(filter(None, os.environ.get("ZAL_ROUTE_MATRIX_ROUTES", "").split(",")))
# Decision 88a59be42375: the vendored relational ladder adapter keeps its 2.8 known limitation.
KNOWN_LIMITATION = "relational-vendor-adapter-context"


def needs_native(fixture, name, arguments):
    """Rows that invoke the pinned native CLI, or prepare their input with it."""
    return (any("{native}" in argument or "{measure_issue}" in argument for argument in arguments)
            or routes.OUTCOMES.get((fixture, name), (None, None))[1] == "accepted" and name.startswith("coverage"))


class RouteMatrixTests(unittest.TestCase):
    def test_every_registered_route_gives_its_documented_outcome_on_every_fixture(self):
        native = Path(NATIVE).resolve(strict=True) if NATIVE else Path(sys.executable)
        registered = routes.registered_routes()
        ran = 0
        for fixture in routes.FIXTURES:
            payload = routes.FIXTURES[fixture]()
            for name, code, *arguments in registered:
                if name == KNOWN_LIMITATION or (not NATIVE and needs_native(fixture, name, arguments)) or \
                        (SELECTED and name not in SELECTED):
                    continue
                with self.subTest(fixture=fixture, route=name):
                    row = routes.check_route(name, int(code), arguments, native, fixture, payload)
                    ran += 1
                    self.assertEqual(row["failures"], [], (row["stdout"][-500:], row["stderr"][-500:]))
        self.assertGreater(ran, 0)


if __name__ == "__main__":
    unittest.main()
