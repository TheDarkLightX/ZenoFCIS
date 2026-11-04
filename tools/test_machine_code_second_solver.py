"""Controls for the optional second-solver confirmation (needs the pinned cvc5 named by ZENO_FCIS_CVC5)."""
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from machine_code import model as profile_model
from machine_code import model, second_solver, verify2
from machine_code.targets import encode_program

DATA = Path(__file__).resolve().parents[1] / "test-data/machine-code"
# One hour: above every removed solver ceiling (5 s, 60 s, 300 s). Solver time has no ceiling (model.positive).
ABOVE_OLD_CEILINGS = 3_600_000
CVC5 = os.environ.get("ZENO_FCIS_CVC5")


@unittest.skipUnless(CVC5, "ZENO_FCIS_CVC5 names no pinned cvc5")
class SecondSolverTests(unittest.TestCase):
    def kernel(self, name):
        entry = json.loads((DATA / "kernels" / name).read_text())
        return entry["problem"], bytes.fromhex(entry["code_hex"])

    def test_library_kernels_are_confirmed_by_both_solvers(self):
        for name in ("add128-x86.json", "umin-x86.json", "add128-rv64i.json"):
            verdict = second_solver.confirm(*self.kernel(name), Path(CVC5))
            self.assertEqual((verdict["status"], verdict["second_solver"]["answer"]), ("equivalent", "unsat"), name)
            self.assertEqual(verdict["second_solver"]["version"], second_solver.VERSION)

    def test_a_counterexample_passes_through_without_the_second_solver(self):
        problem, _ = self.kernel("add64-x86.json")
        verdict = second_solver.confirm(problem, encode_program(problem["target"], [["mov", "rax", "rdi"]], limits=profile_model.limits(problem)),
                                        Path(CVC5))
        self.assertEqual(verdict["status"], "counterexample")
        self.assertNotIn("answer", verdict["second_solver"])

    def test_a_disagreeing_second_answer_is_never_equivalent(self):
        # Planted: the query text handed to cvc5 loses its assertions, so cvc5 answers sat.
        problem, code = self.kernel("umin-x86.json")
        with patch("z3.Solver.to_smt2", lambda self: "(check-sat)\n"):
            verdict = second_solver.confirm(problem, code, Path(CVC5))
        self.assertEqual((verdict["status"], verdict["reason"]), ("inconclusive", "SecondSolverDisagrees:sat"))

    def test_overlapping_confirmations_each_send_their_own_query(self):
        # Review 3: without the hook lock, a second call could record the first call's solver and restore a stale
        # class. The barrier tries to interleave the two checker calls; with the lock the second waits instead.
        import threading
        import z3
        from machine_code import session
        sequential = {name: second_solver.confirm(*self.kernel(name), Path(CVC5))["second_solver"]["query_sha256"]
                      for name in ("add64-x86.json", "umin-x86.json")}
        barrier, lookup, results = threading.Barrier(2, timeout=1), session._checker, {}

        def paused(problem):
            try:
                barrier.wait()
            except threading.BrokenBarrierError:
                pass
            return lookup(problem)

        def run(name):
            results[name] = second_solver.confirm(*self.kernel(name), Path(CVC5))
        original = z3.Solver
        with patch.object(session, "_checker", paused):
            threads = [threading.Thread(target=run, args=(name,)) for name in sequential]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join()
        self.assertIs(z3.Solver, original)
        for name, digest in sequential.items():
            self.assertEqual((results[name]["status"], results[name]["second_solver"]["query_sha256"]),
                             ("equivalent", digest), name)

    def test_a_budget_kernel_whose_cvc5_check_overruns_is_inconclusive_never_a_pass(self):
        # A profile-3 budget kernel from the 2.8 limit-measure ladder: Z3 answers in well under a second, cvc5 needed
        # more than 300 s. At a 2,000 ms budget the cvc5 overrun must leave it inconclusive.
        entry = json.loads((DATA / "budget/cvc5-slow-flag-x86-memory.json").read_text())
        problem, code = entry["problem"], bytes.fromhex(entry["code_hex"])
        from machine_code import verify3
        self.assertEqual(verify3.check(problem, code, 2000)["status"], "equivalent", "Z3 alone answers quickly")
        verdict = second_solver.confirm(problem, code, Path(CVC5), 2000)
        self.assertEqual(verdict["status"], "inconclusive", verdict)
        self.assertTrue(verdict["reason"].startswith("SecondSolverDisagrees:"), verdict["reason"])

    def test_another_cvc5_version_is_refused(self):
        with tempfile.TemporaryDirectory() as folder:
            fake = Path(folder) / "cvc5"
            fake.write_text("#!/bin/sh\necho 'This is cvc5 version 1.1.2'\n")
            fake.chmod(0o755)
            verdict = second_solver.confirm(*self.kernel("umin-x86.json"), fake)
        self.assertEqual((verdict["status"], verdict["reason"]), ("inconclusive", "SecondSolverVersion:1.1.2"))



class SolverLimit(unittest.TestCase):
    """Runs without cvc5: the solver calls are stand-ins that record the limit each solver is given."""

    def test_both_solvers_get_the_callers_time(self):
        entry = json.loads((DATA / "kernels" / "umin-x86.json").read_text())
        problem, code = entry["problem"], bytes.fromhex(entry["code_hex"])
        given = {}

        class Recorded:
            def to_smt2(self):
                return "(check-sat)\n"

        def recorded_check(problem, code, timeout_ms):
            given["z3"] = timeout_ms
            return {"status": "equivalent"}, [Recorded()]

        def run(argv, **options):
            given["cvc5"], given["process"] = argv, options["timeout"]
            return type("Done", (), {"stdout": "unsat\n", "stderr": ""})()
        # No profile clamps it: the time asked is the time both solvers get.
        budget = dict(problem, schema=model.BUDGET_SCHEMAS[problem["schema"]])
        for value, asked, expected in ((problem, 2000, 2000), (problem, ABOVE_OLD_CEILINGS, ABOVE_OLD_CEILINGS),
                                       (budget, ABOVE_OLD_CEILINGS, ABOVE_OLD_CEILINGS)):
            with self.subTest(schema=value["schema"], asked=asked), \
                    patch.object(second_solver, "_version", lambda cvc5: second_solver.VERSION), \
                    patch.object(second_solver, "recorded_check", recorded_check), \
                    patch.object(second_solver.subprocess, "run", run):
                verdict = second_solver.confirm(value, code, Path("absent-cvc5"), asked)
            self.assertEqual(verdict["status"], "equivalent")
            self.assertEqual((given["z3"], given["cvc5"][-1], given["process"]),
                             (expected, f"--tlimit={expected}", expected / 1000 + 30))


if __name__ == "__main__":
    unittest.main()
