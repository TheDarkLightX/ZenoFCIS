"""Palette records: committed palettes validate, malformed ones are refused, and one live measurement runs.

Run from the repository root:
    python3 -B -m unittest discover -s tools/catalogue_workbench/tests -t tools/catalogue_workbench -p test_palettes.py
"""
import copy
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import palettes

PALETTES = palettes.ROOT / "test-data" / "machine-code" / "palettes"
SCRIPT = palettes.ROOT / "tools" / "catalogue_workbench" / "palettes.py"
SMALL_PROBLEM = "clear-lowest-set-bit-rv64i"


def small(**changes):
    """A two-form RV64I palette for x & (x - 1), with an empty measured block."""
    entry = {"schema": palettes.SCHEMA, "name": "test-small", "target": "rv64i-register/2",
             "family": "rightmost-bits", "summary": "Two forms for x & (x - 1).",
             "forms": [["addi", "t0", "a0", -1], ["and", "a0", "a0", "t0"]], "inputs": 1, "outputs": 1,
             "rules": ["test fixture only"],
             "measured": {"budget": dict(palettes.BUDGET), "date": "2026-10-31",
                          "checker_sources_sha256": {"verify2.py": "0" * 64}, "outcomes": []}}
    entry.update(changes)
    return entry


def outcome(**changes):
    library = palettes.library()[SMALL_PROBLEM]
    row = {"problem": SMALL_PROBLEM, "status": "reached-library-cost", "found_cost": dict(library["cost"]),
           "library_cost": dict(library["cost"]), "proposed": 4, "seconds": 0.5, "stop_reason": "grammar-exhausted"}
    row.update(changes)
    return row


def with_outcomes(*rows):
    entry = small()
    entry["measured"]["outcomes"] = list(rows)
    return entry


class CommittedPalettes(unittest.TestCase):
    def test_every_committed_palette_validates(self):
        found = palettes.load(PALETTES)
        self.assertGreaterEqual(len(found), 6)
        for name, entry in found.items():
            with self.subTest(palette=name):
                self.assertIs(palettes.validate(entry), entry)
                self.assertLessEqual(len(entry["forms"]), palettes.MAX_FORMS)
                self.assertTrue(entry["measured"]["outcomes"], "a committed palette carries its measurement")
        self.assertEqual({entry["target"] for entry in found.values()},
                         {"x86_64-sysv-register/2", "rv64i-register/2"})
        for target in ("x86_64-sysv-register/2", "rv64i-register/2"):
            self.assertGreaterEqual(sum(entry["target"] == target for entry in found.values()), 3, target)

    def test_validate_command_exits_zero_on_the_committed_directory(self):
        done = subprocess.run([sys.executable, "-B", str(SCRIPT), "validate", "--dir", str(PALETTES)],
                              capture_output=True, text=True, timeout=900, cwd=palettes.ROOT)
        self.assertEqual(done.returncode, 0, done.stdout[-2000:] + done.stderr[-2000:])
        self.assertEqual(json.loads(done.stdout)["status"], "valid")

    def test_the_machine_code_package_loads_without_changing_sys_path(self):
        for name in [m for m in sys.modules if m == palettes._PACKAGE or m.startswith(palettes._PACKAGE + ".")]:
            del sys.modules[name]
        before = list(sys.path)
        palettes.tool_admits("rv64i-register/2", 1, 1, [["addi", "t0", "a0", 1]])
        self.assertEqual(sys.path, before)
        loaded = sys.modules[palettes._PACKAGE + ".session"]
        self.assertEqual(Path(loaded.__file__).resolve().parent, palettes.MACHINE.resolve())


class Refusals(unittest.TestCase):
    def refused(self, entry, text=None, **options):
        with self.assertRaises(palettes.PaletteRefused) as caught:
            palettes.validate(entry, **options)
        if text is not None:
            self.assertIn(text, str(caught.exception))

    def test_the_fixture_itself_is_valid(self):
        palettes.validate(small())
        palettes.validate(with_outcomes(outcome()))

    def test_thirty_three_forms_are_refused(self):
        forms = [["addi", "t0", "a0", value] for value in range(33)]
        palettes.validate(small(forms=forms[:32]))
        self.refused(small(forms=forms), "1..32")
        with self.assertRaises(palettes.PaletteRefused) as caught:  # the tool's own problem validator agrees
            palettes.tool_admits("rv64i-register/2", 1, 1, forms)
        self.assertIn("at most32", str(caught.exception))

    def test_unadmitted_forms_are_refused(self):
        for form in (["mul", "a0", "a0", "a1"], ["addi", "zero", "a0", 1], ["lui", "t0", 1], ["slli", "t0", "a0", 64],
                     ["addi", "t0", "a0", 2048], ["add", "t3", "a0", "a1"]):
            with self.subTest(form=form):
                self.refused(small(forms=[["addi", "t0", "a0", -1], form]), "form 1")
        for form in (["setp", "rax"], ["cmovpe", "rax", "rdi"], ["mov", "rbx", "rdi"], ["shl", "rax", 64]):
            with self.subTest(form=form):
                self.refused(small(target="x86_64-sysv-register/2", forms=[form]), "form 0")

    def test_duplicate_encodings_and_shapes_are_refused(self):
        self.refused(small(forms=[["addi", "t0", "a0", 1], ["addi", "t0", "a0", 1]]), "duplicate")
        self.refused(small(inputs=7))
        self.refused(small(outputs=3))
        self.refused(small(target="rv64i-register/1"))
        self.refused(small(target="rv64i-memory/3"))

    def test_closed_schema(self):
        for change in ({"extra": 1}, {"schema": "zeno-fcis/machine-palette/2"}, {"name": "Upper"},
                       {"family": ""}, {"summary": "tab\there"}, {"rules": ["x" * 161]}, {"forms": []}):
            with self.subTest(change=change):
                self.refused(small(**change))
        entry = small()
        del entry["measured"]
        self.refused(entry)
        palettes.validate(entry, draft=True)
        entry = small()
        entry["measured"]["budget"]["max_candidates"] = 100_001
        self.refused(entry)
        entry = small()
        entry["measured"]["checker_sources_sha256"] = {"verify2.py": "XYZ"}
        self.refused(entry)

    def test_an_outcome_naming_a_missing_library_entry_is_refused(self):
        self.refused(with_outcomes(outcome(problem="no-such-kernel-rv64i")), "names no library entry")

    def test_an_outcome_of_another_target_or_shape_is_refused(self):
        x86 = palettes.library()["clear-lowest-set-bit-x86"]
        self.refused(with_outcomes(outcome(problem="clear-lowest-set-bit-x86", library_cost=x86["cost"],
                                           found_cost=x86["cost"])), "target")
        umin = palettes.library()["umin-rv64i"]
        self.refused(with_outcomes(outcome(problem="umin-rv64i", library_cost=umin["cost"], found_cost=umin["cost"])),
                     "shape")

    def test_cost_and_budget_limits_are_the_machine_code_tool_limits(self):
        model = palettes._machine("model")
        limit = model.MAX_BODY_INSTRUCTIONS
        self.assertEqual(palettes._cost({"bytes": 4, "instructions": limit}, "cost")["instructions"], limit)
        with self.assertRaisesRegex(palettes.PaletteRefused, f"instructions outside 0..{limit}"):
            palettes._cost({"bytes": 4, "instructions": limit + 1}, "cost")
        # A measurement runs the tool's search, so a budget may not ask for more solver time than search allows.
        ceiling = model.SOLVER_MS_CEILINGS["search"]
        self.assertEqual(palettes.BUDGET_RANGES["solver_ms"], (1, ceiling))
        palettes.validate(small(measured=dict(small()["measured"], budget=dict(palettes.BUDGET, solver_ms=ceiling))))
        self.refused(small(measured=dict(small()["measured"], budget=dict(palettes.BUDGET, solver_ms=ceiling + 1))),
                     "solver_ms")

    def test_inconsistent_outcomes_are_refused(self):
        cost = palettes.library()[SMALL_PROBLEM]["cost"]
        cheaper = {"bytes": cost["bytes"] - 4, "instructions": cost["instructions"] - 1}
        self.refused(with_outcomes(outcome(found_cost=cheaper)), "disagrees")
        palettes.validate(with_outcomes(outcome(status="below-library-cost", found_cost=cheaper)))
        self.refused(with_outcomes(outcome(status="none-within-budget")), "found_cost")
        self.refused(with_outcomes(outcome(library_cost=cheaper)), "library_cost")
        self.refused(with_outcomes(outcome(status="optimal")), "status")
        self.refused(with_outcomes(outcome(), outcome()), "repeated")
        self.refused(with_outcomes(outcome(proposed=-1)))
        self.refused(with_outcomes(outcome(seconds=float("nan"))))
        self.refused(with_outcomes(outcome(stop_reason="Budget exhausted")))

    def test_load_refuses_non_canonical_and_misnamed_files(self):
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            (folder / "test-small.json").write_bytes(palettes.canonical(small()) + b"\n")
            (folder / "README.md").write_text("notes\n")
            self.assertEqual(list(palettes.load(folder)), ["test-small"])
            (folder / "test-small.json").write_text(json.dumps(small(), indent=1))
            with self.assertRaises(palettes.PaletteRefused):
                palettes.load(folder)
            (folder / "test-small.json").write_bytes(palettes.canonical(small()) + b"\n")
            (folder / "other.json").write_bytes(palettes.canonical(small()) + b"\n")
            with self.assertRaises(palettes.PaletteRefused):
                palettes.load(folder)

    def test_measure_refuses_a_problem_outside_the_shape(self):
        with self.assertRaises(palettes.PaletteRefused):
            palettes.effectiveness(small(), problems=["umin-rv64i"])

    def test_tool_answers_map_to_outcomes(self):
        """Only the tool's refusal is `refused`; crashes, timeouts and undecided checks stay open questions."""
        opened = (0, {"status": "opened"}, 0.1)
        found = {"status": "checked-candidate", "cost": {"bytes": 12, "instructions": 2}, "proposed": 4,
                 "stop_reason": "grammar-exhausted", "checker_verdicts": [{"status": "equivalent"}]}
        cases = (([(65, {"status": "refused"}, 0.1)], "refused", "refused"),
                 ([(1, None, 0.1)], "none-within-budget", "tool-error"),
                 ([(None, None, 0.1)], "none-within-budget", "process-timeout"),
                 ([opened, (65, {"status": "refused"}, 0.2)], "refused", "refused"),
                 ([opened, (None, None, 0.2)], "none-within-budget", "process-timeout"),
                 ([opened, (0, found, 0.2)], "reached-library-cost", "grammar-exhausted"),
                 ([opened, (2, {"status": "no-checked-candidate", "proposed": 9, "stop_reason": "grammar-exhausted",
                                "checker_verdicts": [{"status": "inconclusive"}]}, 0.2)],
                  "none-within-budget", "grammar-exhausted-undecided"),
                 ([opened, (2, {"status": "inconclusive", "stop_reason": "budget-exhausted"}, 0.2)],
                  "none-within-budget", "inconclusive"))
        for answers, status, stop in cases:
            queue = list(answers)
            with self.subTest(status=status, stop=stop), \
                    mock.patch.object(palettes, "_tool", lambda *args, timeout: queue.pop(0)):
                row = palettes.effectiveness(small(), problems=[SMALL_PROBLEM])[0]
                self.assertEqual((row["status"], row["stop_reason"]), (status, stop))
                self.assertEqual(queue, [])


class LiveMeasurement(unittest.TestCase):
    def test_one_small_rv64i_palette_on_one_small_problem(self):
        entry = copy.deepcopy(small())
        del entry["measured"]
        measured = palettes.measure(entry, problems=[SMALL_PROBLEM])
        rows = measured["measured"]["outcomes"]
        self.assertEqual(len(rows), 1)
        row = rows[0]
        library = palettes.library()[SMALL_PROBLEM]
        self.assertEqual((row["problem"], row["status"], row["found_cost"], row["library_cost"]),
                         (SMALL_PROBLEM, "reached-library-cost", library["cost"], library["cost"]))
        self.assertEqual(row["stop_reason"], "grammar-exhausted")
        self.assertGreaterEqual(row["proposed"], 1)
        self.assertEqual(measured["measured"]["budget"], palettes.BUDGET)
        self.assertIn("verify2.py", measured["measured"]["checker_sources_sha256"])
        self.assertEqual(palettes.counts(measured)["reached-library-cost"], 1)

    def test_a_record_made_stale_by_a_library_change_can_be_remeasured(self):
        library = palettes.library()[SMALL_PROBLEM]
        stale_cost = {"bytes": library["cost"]["bytes"] + 4, "instructions": library["cost"]["instructions"] + 1}
        entry = small(measured=dict(small()["measured"], outcomes=[outcome(library_cost=stale_cost)]))
        with self.assertRaisesRegex(palettes.PaletteRefused, "library_cost differs"):
            palettes.validate(entry)
        measured = palettes.measure(entry, problems=[SMALL_PROBLEM])
        self.assertEqual(measured["measured"]["outcomes"][0]["library_cost"], library["cost"])
        self.assertEqual(palettes.validate(measured), measured)


if __name__ == "__main__":
    unittest.main()
