"""Advisory stores refuse bad costs and preserve their exact count, byte and identity gates."""
import copy
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from machine_code import model, profile2, realize, session


class StoreCosts(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="machine-store-costs-")
        self.addCleanup(self.temporary.cleanup)
        self.path = Path(self.temporary.name) / "store.json"
        self.problem = {"schema": profile2.SCHEMA, "target": profile2.TARGETS[0], "inputs": ["x"],
                        "outputs": [["input", "x"]], "grammar": [["mov", "rax", "rdi"]],
                        "max_instructions": 1, "objective": "bytes"}
        self.example = {"arguments": ["0"], "initial_registers": {}, "initial_flags": None}

    def test_recent_states_keep_the_last_n_in_order_including_zero(self):
        self.assertEqual(session._retain([0, 1, 2, 3], 1, 0), [0])
        self.assertEqual(session._retain([0, 1, 2, 3], 1, 2), [0, 2, 3])
        with patch.object(session, "RETAINED_COUNTEREXAMPLES", 2):
            for word in range(4):
                session.remember_example(self.path, self.problem, dict(self.example, arguments=[str(word)]))
            self.assertEqual([state[0] for state in session.example_states(self.path, self.problem)], [(2,), (3,)])

    def test_byte_eviction_keeps_newest_and_tiny_positive_allowance_refuses_cleanly(self):
        row = {"key": session._example_key(self.problem), "example": self.example}
        one = len(model.canonical({"schema": session.EXAMPLE_SCHEMA, "states": [row]})) + 1
        with patch.object(session, "EXAMPLE_BYTES", one):
            session.remember_example(self.path, self.problem, self.example)
            session.remember_example(self.path, self.problem, dict(self.example, arguments=["1"]))
            self.assertEqual([state[0] for state in session.example_states(self.path, self.problem)], [(1,)])
        prior = self.path.read_bytes()
        with patch.object(session, "EXAMPLE_BYTES", 1), self.assertRaises(ValueError):
            # Use a missing store so refusal is at encoding, not existing-file intake.
            session.remember_example(self.path.with_name("tiny.json"), self.problem, self.example)
        self.assertFalse(self.path.with_name("tiny.json").exists())
        self.assertEqual(self.path.read_bytes(), prior)

    def test_frontier_cost_is_independent_of_record_cost_and_binds_both_directions(self):
        record = {"schema": realize.SCHEMA, "problem_sha256": "a" * 64, "objective": "bytes", "bound": None,
                  "lengths": [], "excluded_by_cost": [], "status": "inconclusive"}
        records = [record] * 4
        with patch.object(session, "identity", return_value={"source": "fixed"}), \
                patch.object(realize, "MAX_RECORD_BYTES", 1):
            realize.frontier(self.path, records)
            size = self.path.stat().st_size
            self.assertEqual(realize.frontier(self.path, max_bytes=size), records)
            with self.assertRaises(ValueError):
                realize.frontier(self.path, max_bytes=size - 1)
            prior = self.path.read_bytes()
            with self.assertRaises(ValueError):
                realize.frontier(self.path, records, max_bytes=size - 1)
            self.assertEqual(self.path.read_bytes(), prior)
            changed = copy.deepcopy(records)
            changed[0]["status"] = "invented"
            realize.frontier(self.path, changed)
            with self.assertRaisesRegex(ValueError, "shape or source/solver binding"):
                realize.frontier(self.path)
            realize.frontier(self.path, records)
        with patch.object(session, "identity", return_value={"source": "changed"}), \
                self.assertRaisesRegex(ValueError, "binding changed"):
            realize.frontier(self.path)

    def test_nonpositive_or_noninteger_store_costs_refuse_before_intake(self):
        for value in (0, -1, True, 1.5):
            with self.assertRaisesRegex(ValueError, "positive integer"):
                realize.frontier(self.path, max_bytes=value)
            with self.assertRaisesRegex(ValueError, "positive integer"):
                session._replace(self.path, {}, value)
        self.assertFalse(self.path.exists())


if __name__ == "__main__":
    unittest.main()
