"""State-quotient search: its verdicts agree with exhaustive enumeration, its records replay, and replay refuses a
record whose exploration was incomplete or altered."""

from contextlib import redirect_stdout
import copy
import io
import json
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch

from machine_code import model as profile_model
from machine_code import portfolio, profile2, session, statesearch, targets, verify2
from machine_code.model import BUDGET_SCHEMAS, canonical, digest, limits
from machine_code.run import main
from test_machine_code_index import ROOT, X, TINY_RV, exhaustive_minimum

X86_AND = {"schema": profile2.SCHEMA, "target": profile2.TARGETS[0], "inputs": ["x", "y"],
           "outputs": [["and", X, ["input", "y"]]],
           "grammar": [["mov", "rax", "rdi"], ["and", "rax", "rsi"], ["xor", "rax", "rax"], ["sub", "rax", "rax"],
                       ["or", "rax", "rsi"], ["mov", "rdx", "rsi"]], "max_instructions": 3, "objective": "bytes"}
PROBLEMS = {"rv64-instructions": TINY_RV, "rv64-bytes": dict(TINY_RV, objective="bytes"), "x86-bytes": X86_AND,
            "x86-instructions": dict(X86_AND, objective="instructions")}


class Agreement(unittest.TestCase):
    def test_verdicts_agree_with_exhaustive_enumeration(self):
        for name, problem in PROBLEMS.items():
            with self.subTest(problem=name):
                least = exhaustive_minimum(problem)[problem["objective"]]
                below = statesearch.search(problem, least, 10_000, 60_000, 100_000)
                self.assertEqual(below["status"], "unrealizable", below)
                self.assertEqual(statesearch.replay(problem, below, 60_000)["status"], "replayed")
                above = statesearch.search(problem, least + 1, 10_000, 60_000, 100_000)
                self.assertEqual((above["status"], above["verification"]["cost"][problem["objective"]]),
                                 ("realizable", least), above)

    def test_a_palette_that_reads_flags_does_not_qualify(self):
        problem = dict(X86_AND, grammar=X86_AND["grammar"] + [["adc", "rax", "rsi"]])
        self.assertEqual(statesearch.search(problem, 5, 10_000, 60_000, 1000)["status"], "not-applicable")

    def test_a_state_limit_is_inconclusive(self):
        result = statesearch.search(TINY_RV, 100, 10_000, 60_000, 1)
        self.assertEqual(result["status"], "inconclusive")


class EarlyGoal(unittest.TestCase):
    def test_a_retained_goal_returns_before_the_rest_of_a_mixed_cost_layer(self):
        problem = dict(X86_AND, inputs=["x"], outputs=[X],
                       grammar=[["mov", "rax", "rdi"], ["mov", "rax", 127]])
        with patch.object(statesearch, "_step", wraps=statesearch._step) as step:
            found = statesearch.explore(problem, [((7,), {}, {})], 100, 1000, time.monotonic() + 60)
        self.assertEqual((found["status"], found["choices"], found["layers"]), ("goal", [0], [1]))
        self.assertEqual(step.call_count, 1)

    def test_exhausted_layers_keep_the_previous_digest(self):
        # Captured from 2aecdaab before the early-return change, with these exact witnesses and bounds.
        for problem, bound, layers, digest in (
                (X86_AND, 7, [1, 4, 0], "8d47c96986bd1378ae3feb7f95e728ef3d35a995cfbf4048e341d7784d9e0591"),
                (TINY_RV, 2, [1, 5, 0], "69e4a33c0ebab8d216f23e4f89534cdb711dc62b70fdc62396ee0403df649783")):
            with self.subTest(target=problem["target"]):
                found = statesearch.explore(problem, [((3, 5), {}, None)], bound, 1000, time.monotonic() + 60)
                self.assertEqual(found, {"status": "exhausted", "layers": layers, "digest": digest})


LOW_BIT = ["and", X, ["const", "1"]]
ORIGIN_SHIFT = dict(TINY_RV, inputs=["x"], outputs=[["shl", LOW_BIT, 1]],
                    grammar=[["andi", "a0", "a0", 1], ["slli", "a0", "a0", 1]], max_instructions=2)
SIGNED_COPY = dict(ORIGIN_SHIFT, outputs=[["lshr", X, 63]],
                   grammar=[["andi", "t0", "a0", -2048], ["srli", "a0", "t0", 63]])


class BitOrigins(unittest.TestCase):
    def search(self, problem, bound):
        return statesearch.search(problem, bound, 10_000, 60_000, 100_000)

    def test_least_cost_agrees_with_exhaustive_enumeration(self):
        # Small explicit controls, including a repeated origin in two results, a read-only input, signed ANDI,
        # and a zero-input constant (whose entry result register is still arbitrary scratch).
        problems = [ORIGIN_SHIFT, SIGNED_COPY,
                    dict(ORIGIN_SHIFT, outputs=[["or", LOW_BIT, ["shl", LOW_BIT, 1]]],
                         grammar=[["andi", "a0", "a0", 1], ["slli", "t0", "a0", 1],
                                  ["or", "a0", "a0", "t0"]], max_instructions=3),
                    dict(ORIGIN_SHIFT, outputs=[LOW_BIT, ["shl", LOW_BIT, 1]],
                         grammar=[["andi", "a0", "a0", 1], ["slli", "a1", "a0", 1]]),
                    dict(ORIGIN_SHIFT, inputs=["x", "y"], outputs=[["and", ["input", "y"], ["const", "1"]]],
                         grammar=[["andi", "a0", "a1", 1]], max_instructions=1),
                    dict(ORIGIN_SHIFT, inputs=[], outputs=[["const", "0"]],
                         grammar=[["or", "a0", "zero", "zero"]], max_instructions=1)]
        for original in problems:
            for objective in ("instructions", "bytes"):
                problem = dict(original, objective=objective)
                with self.subTest(outputs=problem["outputs"], objective=objective):
                    least = exhaustive_minimum(problem)[objective]
                    for bound in sorted({max(1, least - 1), least}):
                        below = self.search(problem, bound)
                        self.assertEqual((below.get("domain"), below["status"]),
                                         (statesearch.ORIGIN_DOMAIN, "unrealizable"), below)
                        self.assertEqual(statesearch.replay(problem, below, 60_000)["status"], "replayed")
                    found = self.search(problem, least + 1)
                    self.assertEqual((found["status"], found["verification"]["cost"][objective]),
                                     ("realizable", least), found)

    def test_scratch_unwanted_bits_and_required_zeros_are_not_ignored(self):
        problems = [dict(ORIGIN_SHIFT, inputs=[], outputs=[["const", "0"]],
                         grammar=[["or", "a0", "t0", "zero"]], max_instructions=1),
                    dict(ORIGIN_SHIFT, outputs=[LOW_BIT], grammar=[["or", "a0", "a0", "zero"]],
                         max_instructions=1),
                    dict(ORIGIN_SHIFT, outputs=[LOW_BIT],
                         grammar=[["andi", "t0", "a0", 2], ["or", "a0", "a0", "t0"]])]
        for problem in problems:
            with self.subTest(grammar=problem["grammar"]):
                self.assertIsNone(exhaustive_minimum(problem))
                record = self.search(problem, 10)
                self.assertEqual(record["status"], "unrealizable", record)
                self.assertEqual(statesearch.replay(problem, record, 60_000)["status"], "replayed")

    def test_eligibility_is_derived_and_xor_palette_falls_back(self):
        for bits in (8, 9):
            problem = dict(ORIGIN_SHIFT, outputs=[["and", X, ["const", str((1 << bits) - 1)]]])
            self.assertEqual(statesearch._origin_goal(problem) is not None, bits <= statesearch.ORIGIN_LIMIT)
        for outputs in ([["const", "1"]], [["add", X, ["const", "1"]]]):
            self.assertIsNone(statesearch._origin_goal(dict(ORIGIN_SHIFT, outputs=outputs)))
        problem = dict(ORIGIN_SHIFT, grammar=ORIGIN_SHIFT["grammar"] + [["xor", "a0", "a0", "t0"]])
        self.assertIsNone(statesearch._origin_goal(problem))
        record = self.search(problem, 1)
        self.assertEqual(record["status"], "unrealizable")
        self.assertNotIn("domain", record)
        self.assertEqual(statesearch.replay(problem, record, 60_000)["status"], "replayed")
        forged = dict(record, domain=statesearch.ORIGIN_DOMAIN)
        self.assertEqual(statesearch.replay(problem, forged, 60_000)["status"], "failed")

    def test_an_omitted_transport_edge_on_a_reachable_goal_fails_replay(self):
        real = statesearch._transport_graph
        names = [n for n in verify2.REGISTERS[verify2.RV64] if n in ("a0", "t0")]

        def omitted(transfers, registers):
            graph = real(transfers, registers)
            graph[64 * names.index("t0") + 63].remove(64 * names.index("a0") + 63)
            return graph
        self.assertEqual(exhaustive_minimum(SIGNED_COPY)["instructions"], 2)
        with patch.object(statesearch, "_transport_graph", omitted):
            planted = self.search(SIGNED_COPY, 3)
        self.assertEqual(planted["status"], "unrealizable", planted)
        self.assertEqual(statesearch.replay(SIGNED_COPY, planted, 60_000)["status"], "failed")

    def test_unsigned_andi_basis_transfer_fails_replay_and_agreement(self):
        real = verify2._rv_concrete

        def unsigned(instruction, registers):
            real(instruction, registers)
            if instruction.op == "andi":
                registers[instruction.operands[0]] &= 0xfff
        self.assertEqual(exhaustive_minimum(SIGNED_COPY)["instructions"], 2)
        # Mutate exactly the concrete basis semantics the production domain uses. The independent SMT checker
        # and the unmodified replay do not inherit this bug.
        with patch.object(verify2, "_rv_concrete", unsigned):
            planted = self.search(SIGNED_COPY, 3)
        self.assertEqual(planted["status"], "unrealizable", planted)
        self.assertEqual(statesearch.replay(SIGNED_COPY, planted, 60_000)["status"], "failed")
        self.assertEqual(self.search(SIGNED_COPY, 3)["verification"]["cost"]["instructions"], 2)

    def test_altered_domain_and_layers_fail_also_in_portfolio(self):
        record = self.search(ORIGIN_SHIFT, 2)
        found = self.search(ORIGIN_SHIFT, 3)
        proof = {"kind": "state", "best": {"code_hex": found["code_hex"], "cost": found["verification"]["cost"]},
                 "record": record}
        self.assertEqual(portfolio.replay_proof(ORIGIN_SHIFT, proof, 10_000, 60_000)["status"], "replayed")
        changes = [{"domain": v} for v in (None, True, [], "rv64-bit-origins/2")]
        changes += [{"layers": [n + 1 for n in record["layers"]]}, {"bound": 3}]
        for change in changes:
            with self.subTest(change=change):
                wrong = dict(record, **change)
                self.assertEqual(statesearch.replay(ORIGIN_SHIFT, wrong, 60_000)["status"], "failed")
                self.assertEqual(portfolio.replay_proof(ORIGIN_SHIFT, dict(proof, record=wrong),
                                                        10_000, 60_000)["status"], "failed")
        wrong = dict(proof, record=dict(record, domain=None))
        self.assertEqual(portfolio.replay_proof(ORIGIN_SHIFT, wrong, 10_000)["status"], "failed")
        wrong = dict(record, layers=[2] + record["layers"][1:])
        self.assertEqual(statesearch.replay(ORIGIN_SHIFT, wrong, 60_000, 1)["status"], "failed")

    def test_legacy_records_on_eligible_problems_keep_the_sample_domain(self):
        with patch.object(statesearch, "_origin_goal", return_value=None):
            legacy = self.search(ORIGIN_SHIFT, 2)
        self.assertNotIn("domain", legacy)
        self.assertEqual(statesearch.replay(ORIGIN_SHIFT, legacy, 60_000)["status"], "replayed")

    def test_only_the_checker_accepts_a_goal(self):
        with patch.object(verify2, "check", return_value={"status": "counterexample"}):
            result = self.search(ORIGIN_SHIFT, 3)
        self.assertEqual((result["status"], result["reason"]),
                         ("inconclusive", "the bit-origin candidate disagrees with the checker"))


class Replay(unittest.TestCase):
    def setUp(self):
        self.problem = dict(TINY_RV, objective="bytes")
        self.least = exhaustive_minimum(self.problem)["bytes"]
        self.record = statesearch.search(self.problem, self.least, 10_000, 60_000, 100_000)
        self.assertEqual(self.record["status"], "unrealizable")

    def test_an_exploration_that_skipped_a_form_does_not_replay(self):
        real = statesearch._setup

        def omitting(problem):
            target, names, forms, costs, terminal, results, flags = real(problem)
            return target, names, forms[:-1], costs[:-1], terminal, results, flags
        with patch.object(statesearch, "_setup", omitting):
            planted = statesearch.search(self.problem, self.least, 10_000, 60_000, 100_000)
        self.assertEqual(planted["status"], "unrealizable")
        self.assertEqual(statesearch.replay(self.problem, planted, 60_000)["status"], "failed")

    def test_altered_records_fail(self):
        for change in ({"layers": self.record["layers"][:-1] + [self.record["layers"][-1] + 1]},
                       {"digest": "0" * 64}, {"bound": self.least + 4}, {"bound": True}, {"examples": []},
                       {"examples": [dict(self.record["examples"][0], arguments=["1"])]}, {"status": "partial"}):
            with self.subTest(change=list(change)):
                self.assertEqual(statesearch.replay(self.problem, dict(self.record, **change), 60_000)["status"],
                                 "failed")
        other = dict(self.problem, outputs=[["xor", X, ["input", "y"]]])
        self.assertEqual(statesearch.replay(other, self.record, 60_000)["status"], "failed")

    def test_a_state_proof_replays_and_needs_its_own_bound(self):
        found = statesearch.search(self.problem, self.least + 1, 10_000, 60_000, 100_000)
        best = {"code_hex": found["code_hex"], "cost": found["verification"]["cost"]}
        proof = {"kind": "state", "best": best, "record": self.record}
        self.assertEqual(portfolio.replay_proof(self.problem, proof, 10_000, 60_000)["status"], "replayed")
        self.assertEqual(portfolio.replay_proof(self.problem, proof, 10_000)["status"], "inconclusive")
        wrong = dict(proof, record=dict(self.record, bound=self.least + 4))
        self.assertEqual(portfolio.replay_proof(self.problem, wrong, 10_000, 60_000)["status"], "failed")

    def test_command_line(self):
        with tempfile.TemporaryDirectory(prefix="zeno-statesearch-") as scratch:
            root = Path(scratch)
            (root / "p.json").write_bytes(canonical(self.problem))
            with redirect_stdout(io.StringIO()) as out:
                code = main(["statesearch", "--problem", str(root / "p.json"), "--below", str(self.least),
                             "--out", str(root / "r.json")])
            self.assertEqual((code, json.loads(out.getvalue())["status"]), (0, "unrealizable"))
            with redirect_stdout(io.StringIO()) as out:
                code = main(["statesearch", "--problem", str(root / "p.json"), "--replay", str(root / "r.json")])
            self.assertEqual((code, json.loads(out.getvalue())["status"]), (0, "replayed"))
            # Without --max-states a replay explores up to the record's own largest layer, whatever its size.
            with patch.object(statesearch, "replay", return_value={"status": "replayed"}) as replayed, \
                    redirect_stdout(io.StringIO()):
                main(["statesearch", "--problem", str(root / "p.json"), "--replay", str(root / "r.json")])
            self.assertIsNone(replayed.call_args.args[3])


class SeventhReview(unittest.TestCase):
    """The seventh review's controls: a malformed state record fails, also in a proof without a deadline and through
    the command line, and a completed layer that contradicts the record fails even when a limit stops the replay."""
    def setUp(self):
        self.problem = dict(TINY_RV, objective="bytes")
        self.record = statesearch.search(self.problem, 12, 10_000, 60_000, 100_000)
        self.assertEqual(self.record["status"], "unrealizable")
        code = targets.encode_program(self.problem["target"], self.problem["grammar"][:2], limits=profile_model.limits(self.problem))
        cost = session._checker(self.problem).check(self.problem, code, 10_000)["cost"]
        self.proof = {"kind": "state", "best": {"code_hex": code.hex(), "cost": cost}, "record": self.record}

    def altered_example(self, **fields):
        record = copy.deepcopy(self.record)
        record["examples"][0].update(fields)
        return record

    def test_an_example_that_is_not_an_entry_state_fails(self):
        for record in (self.altered_example(initial_registers={"a0": "0"}),  # an input given as scratch
                       self.altered_example(initial_flags={"not_a_riscv_flag": 1})):
            with self.subTest(example=record["examples"][0]):
                self.assertEqual(statesearch.replay(self.problem, record, 60_000)["status"], "failed")
                self.assertEqual(portfolio.replay_proof(self.problem, dict(self.proof, record=record), 10_000,
                                                        60_000)["status"], "failed")
                with tempfile.TemporaryDirectory(prefix="zeno-review7-") as scratch:
                    root = Path(scratch)
                    (root / "p.json").write_bytes(canonical(self.problem))
                    (root / "r.json").write_text(json.dumps(record))
                    with redirect_stdout(io.StringIO()) as out:
                        code = main(["statesearch", "--problem", str(root / "p.json"), "--replay",
                                     str(root / "r.json")])
                    self.assertEqual((code, json.loads(out.getvalue())["status"]), (1, "failed"))

    def test_a_malformed_record_fails_in_a_proof_without_a_deadline(self):
        for field, value in (("schema", "wrong"), ("problem_sha256", "0" * 64), ("objective", "instructions"),
                             ("examples", []), ("bound", 12.0)):
            with self.subTest(field=field):
                proof = dict(self.proof, record=dict(self.record, **{field: value}))
                self.assertEqual(portfolio.replay_proof(self.problem, proof, 10_000)["status"], "failed")
        self.assertEqual(portfolio.replay_proof(self.problem, self.proof, 10_000)["status"], "inconclusive")

    def test_a_contradicted_completed_layer_fails_under_a_state_limit(self):
        wrong = dict(self.record, layers=[2] + self.record["layers"][1:])
        self.assertEqual(statesearch.replay(self.problem, wrong, 60_000, 1)["status"], "failed")
        self.assertEqual(statesearch.replay(self.problem, self.record, 60_000, 1)["status"], "inconclusive")


class EighthReview(unittest.TestCase):
    def test_a_state_record_for_a_memory_problem_fails_without_raising(self):
        problem = session._validated(json.loads((ROOT / "test-data" / "machine-code" / "memory-kernels" /
                                                 "load-add-store-x86.json").read_text())["problem"])
        example = statesearch.realize._example_json(session._seeds(problem)[0])
        record = {"schema": statesearch.SCHEMA, "status": "unrealizable", "problem_sha256": digest(canonical(problem)),
                  "objective": problem["objective"], "bound": 5, "layers": [1], "digest": "0" * 64,
                  "examples": [example], "authority": "none"}
        self.assertTrue(statesearch.validate(problem, record))
        self.assertEqual(statesearch.replay(problem, record, 60_000)["status"], "failed")
        proof = {"kind": "state", "best": {"code_hex": "c3", "cost": {"bytes": 1, "instructions": 0}},
                 "record": record}
        for deadline in (None, 60_000):
            self.assertEqual(portfolio.replay_proof(problem, proof, 1_000, deadline)["status"], "failed")
        with tempfile.TemporaryDirectory(prefix="zeno-review8-") as scratch:
            root = Path(scratch)
            (root / "p.json").write_bytes(canonical(problem))
            (root / "r.json").write_text(json.dumps(record))
            with redirect_stdout(io.StringIO()) as out:
                code = main(["statesearch", "--problem", str(root / "p.json"), "--replay", str(root / "r.json")])
            self.assertEqual((code, json.loads(out.getvalue())["status"]), (1, "failed"))


class InTheRace(unittest.TestCase):
    def run_worker(self, problem, best):
        import multiprocessing

        class Best:
            value = best
        context = multiprocessing.get_context("spawn")
        stop = context.Event()
        reading, writing = context.Pipe(duplex=False)
        with tempfile.TemporaryDirectory(prefix="zeno-statesearch-race-") as scratch:
            portfolio._method("statesearch", problem, 60_000, 10_000, scratch, writing, 0, Best, stop)
        reader, frames = portfolio._Reader(reading), []
        while True:
            more = reader.read()
            if not more:
                break
            frames += more
        reading.close(); writing.close()
        return frames

    def test_the_worker_reports_an_exhausted_record_below_the_race_best(self):
        problem = dict(TINY_RV, objective="bytes")
        least = exhaustive_minimum(problem)["bytes"]
        frames = self.run_worker(problem, least)
        records = [f[2] for f in frames if f[0] == "record"]
        self.assertEqual([(r["status"], r["bound"]) for r in records], [("unrealizable", least)])
        self.assertEqual((frames[-1][0], frames[-1][2]["status"]), ("done", "unrealizable"))

    def test_a_palette_that_reads_flags_is_not_applicable_in_the_race(self):
        problem = dict(X86_AND, grammar=X86_AND["grammar"] + [["adc", "rax", "rsi"]])
        frames = self.run_worker(problem, 5)
        self.assertEqual([(f[0], f[2]["status"]) for f in frames], [("done", "not-applicable")])


if __name__ == "__main__":
    unittest.main()
