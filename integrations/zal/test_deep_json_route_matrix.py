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
import subprocess
import sys
import unittest
from unittest.mock import patch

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


class RouteOracleTests(unittest.TestCase):
    def check(self, name, code, stdout=b'', stderr=b'', *, extra=False):
        def substitute(command, **kwargs):
            if extra:
                Path(command[-1]).with_name('unexpected.txt').write_text('unregistered write')
            if kwargs.get('text'):
                return subprocess.CompletedProcess(command, code, stdout.decode().replace('\r\n', '\n'), stderr.decode())
            return subprocess.CompletedProcess(command, code, stdout, stderr)

        with patch.object(routes.subprocess, 'run', side_effect=substitute):
            return routes.check_route(name, code, ['irrelevant', '{deep}'], Path(sys.executable),
                                      'wrong-top-level', (b'[]', b'[]'))['failures']

    def test_each_binding_route_requires_a_schema_invocation(self):
        for name in ('effect-app-plan', 'effect-app-export', 'app-effects-plan', 'app-effects-export', 'app-profile'):
            with self.subTest(route=name):
                failures = self.check(name, 2, stderr=b'REFUSED: app-binding: binding must have exactly the declared keys')
                self.assertTrue(any('schema invocation' in reason for reason in failures), failures)

    def test_coverage_policy_requires_a_policy_refusal_packet(self):
        self.assertFalse(routes.refusal_output('coverage-policy', '{"status":"different-problem"}', ''))
        self.assertFalse(routes.refusal_output('coverage-policy', '', '{"status":"refused","authority":"none"}'))
        self.assertTrue(routes.refusal_output('coverage-policy', '', '{"status":"refused","authority":"none",'
                                                   '"reason":"v2/policy.json: $: expected object, got array"}'))

    def test_recorded_and_accepted_results_require_their_own_artifacts_and_bytes(self):
        for name, code, output in (('language-revise-candidate-file', 2, b'{"status":"malformed"}'),
                                   ('story-trace', 0, b''), ('coverage-idioms', 0, b'')):
            for extra in (False, True):
                with self.subTest(route=name, extra=extra):
                    self.assertTrue(self.check(name, code, output, extra=extra))

    def test_accepted_story_requires_exact_bytes_and_allows_no_writes(self):
        from workflow import checker_identity

        output = (HERE / 'qa/accepted/empty-story.json').read_bytes().replace(
            b'@checker@', checker_identity().encode('ascii'))
        self.assertEqual(self.check('story-trace', 0, output), [])
        self.assertTrue(self.check('story-trace', 0, output, extra=True))
        self.assertTrue(self.check('story-trace', 0, output.replace(b'\n', b'\r\n')))


if __name__ == "__main__":
    unittest.main()
