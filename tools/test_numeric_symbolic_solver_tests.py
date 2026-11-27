"""Check that the pinned solver runner selects only marked Rust tests."""
import contextlib
import io
import os
import subprocess
import unittest
from unittest.mock import patch

import numeric_symbolic_solver_tests as runner


class SolverSelection(unittest.TestCase):
    def test_solver_runner_selects_each_marked_test_by_exact_name(self):
        selected = runner.solver_tests()
        self.assertEqual(len(selected), runner.expected_tests())
        self.assertIn("contract::review::numeric_symbolic::tests::pinned_numeric_swap_laws", selected)
        self.assertIn("contract::review::numeric_symbolic::tests::lemma_tests::"
                      "pinned_state_induction_keeps_lawful_and_lemma_premises", selected)
        self.assertTrue(all("caps_sweep" not in test for test in selected))
        report = f"test result: ok. {len(selected)} passed;"
        with patch.dict(os.environ, ZENO_FCIS_CVC5="cvc5", ZENO_FCIS_Z3="z3"), \
                patch.object(runner.subprocess, "run", return_value=subprocess.CompletedProcess(
                    [], 0, stdout=report)) as run, contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(runner.main(), 0)
        command = run.call_args.args[0]
        self.assertIn("--exact", command)
        self.assertEqual(command[-len(selected):], selected)


if __name__ == "__main__":
    unittest.main()
