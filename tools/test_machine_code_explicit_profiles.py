"""A least program beyond the bounded profile, plus a restored-default control."""

import inspect
import json
from pathlib import Path
import tempfile
import unittest
from unittest import mock

from machine_code import model, portfolio, realize, session, statesearch, targets, verify, verify2, verify3, verify4

# One admitted ADDI adds exactly one modulo 2**64. Thus x+17 requires 17 body instructions in this palette.
LEAST_LENGTH = model.MAX_BODY_INSTRUCTIONS + 1
PROBLEM = {
    "schema": "zeno-fcis/machine-problem/2-budget", "target": "rv64i-register/2", "inputs": ["x"],
    "outputs": [["add", ["input", "x"], ["const", str(LEAST_LENGTH)]]],
    "grammar": [["addi", "a0", "a0", 1]], "max_instructions": LEAST_LENGTH, "objective": "instructions",
}
# These small single-palette problems normally finish in seconds; a loaded host may use this test budget.
SOLVER_MS = 10_000
DEADLINE_MS = 60_000
STATE_LIMIT = 100  # One state at every depth; an accidental explosion must refuse rather than exhaust memory.


class ExplicitProfiles(unittest.TestCase):
    def assert_required_profiles(self):
        functions = (targets.encode_program, targets.elf_object, verify.decode, verify2.decode, verify3.decode,
                     verify3._register_form, verify4.decode, verify.run_concrete, verify2.run_concrete, verify2.execute,
                     session._code, session._cost, session._receipt, session._proposal)
        for function in functions:
            parameter = "bound" if function.__module__.endswith("session") else "limits"
            self.assertIs(inspect.signature(function).parameters[parameter].default, inspect.Parameter.empty,
                          f"{function.__module__}.{function.__name__} silently selects a profile")

    def test_profile_selection_is_required(self):
        self.assert_required_profiles()

    def test_restoring_the_default_is_killed(self):
        with mock.patch.object(targets.encode_program, "__defaults__", (model.BOUNDED_LIMITS,)):
            with self.assertRaisesRegex(AssertionError, "encode_program silently selects a profile"):
                self.assert_required_profiles()


class SeventeenInstructions(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="explicit-profile-")
        self.addCleanup(self.temp.cleanup)
        root = Path(self.temp.name)
        path = root / "problem.json"
        path.write_text(json.dumps(PROBLEM))
        self.directory = root / "session"
        session.open_session(path, self.directory)

    def assert_checked(self, code):
        verdict = verify2.check(PROBLEM, code, SOLVER_MS)
        self.assertEqual(verdict["status"], "equivalent", verdict)
        self.assertEqual(verdict["cost"]["instructions"], LEAST_LENGTH)

    def test_realize_finds_the_least_program(self):
        result = realize.realize(PROBLEM, timeout_ms=SOLVER_MS, deadline_ms=DEADLINE_MS)
        self.assertEqual(result["status"], "realizable", result)
        self.assertEqual(result["lengths"][-1]["length"], LEAST_LENGTH)
        self.assert_checked(bytes.fromhex(result["lengths"][-1]["code_hex"]))

    def test_search_finds_the_least_program(self):
        # There is one sequence per length, including the empty sequence.
        result = session.search(self.directory, max_candidates=LEAST_LENGTH + 1, max_checks=LEAST_LENGTH + 1,
                                timeout_ms=SOLVER_MS, deadline_ms=DEADLINE_MS)
        self.assertEqual(result["status"], "checked-candidate", result)
        self.assert_checked(bytes.fromhex(session.resume(self.directory, SOLVER_MS)["code_hex"]))

    def test_state_search_finds_the_least_program(self):
        result = statesearch.search(PROBLEM, LEAST_LENGTH + 1, SOLVER_MS, DEADLINE_MS, STATE_LIMIT)
        self.assertEqual(result["status"], "realizable", result)
        self.assert_checked(bytes.fromhex(result["code_hex"]))

    def test_race_finds_the_least_program(self):
        result = portfolio.portfolio(self.directory, DEADLINE_MS, SOLVER_MS)
        self.assertEqual(result["status"], "checked-candidate", result)
        self.assertEqual(result["best_cost"]["instructions"], LEAST_LENGTH)
        self.assert_checked(bytes.fromhex(session.resume(self.directory, SOLVER_MS)["code_hex"]))
        self.assertEqual(result["stages"][-1]["unreaped"], [])


if __name__ == "__main__":
    unittest.main()
