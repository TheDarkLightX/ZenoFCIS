"""Component index, realize's skipped lengths and the portfolio: hits are checker verdicts, a signature collision is
refuted, skipped lengths never pass as covered, and the portfolio's minimality comes from realize or exhausted search."""

from contextlib import redirect_stdout
import io
import itertools
import json
from unittest.mock import patch
from pathlib import Path
import tempfile
import time
import unittest

from machine_code import model as profile_model
from machine_code import index, model, portfolio, profile2, realize, rewrites, session, stochastic, targets, verify, verify2
from machine_code.run import main

ROOT = Path(__file__).resolve().parents[1]
KERNELS = ROOT / "test-data" / "machine-code" / "kernels"
X86 = profile2.TARGETS[0]
X = ["input", "x"]
P2_LIMITS = model.limits(profile2.SCHEMA)


def library_problem(name):
    return json.loads((KERNELS / f"{name}.json").read_text())["problem"]


class Index(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="zeno-index-")
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)

    def test_the_probes_are_fixed_and_try_every_edge_word_in_every_position(self):
        self.assertEqual(index.probes(2), index.probes(2))
        for word in index.EDGE_WORDS:
            self.assertIn((word, index.MIDDLE_WORD), index.probes(2))
            self.assertIn((index.MIDDLE_WORD, word), index.probes(2))

    def test_a_rewritten_specification_finds_the_library_kernel(self):
        variant = dict(library_problem("abs-x86"),
                       outputs=[["ite", ["sle", ["const", "0"], X], X, ["sub", ["const", "0"], X]]])
        found = index.lookup(variant, [KERNELS], 10_000)
        self.assertEqual(found["status"], "in-palette")
        self.assertEqual([(h["name"], h["in_palette"]) for h in found["hits"]], [("abs-x86", True)])

    def test_a_different_function_has_no_candidate(self):
        other = dict(library_problem("abs-x86"), outputs=[["xor", X, ["const", "12345"]]])
        found = index.lookup(other, [KERNELS], 10_000)
        self.assertEqual((found["status"], found["candidates"]), ("no-hit", 0))

    def test_a_signature_collision_is_refuted_by_the_checker(self):
        # The identity and "x, except 0 at one word no probe uses" agree on every probe; only the checker separates them.
        library = self.root / "library"
        library.mkdir()
        identity = {"schema": profile2.SCHEMA, "target": X86, "inputs": ["x"], "outputs": [X],
                    "grammar": [["mov", "rax", "rdi"]], "max_instructions": 1, "objective": "bytes"}
        (library / "identity-x86.json").write_text(json.dumps({
            "schema": index.KERNEL_SCHEMA, "name": "identity-x86", "summary": "x", "route": "proposal",
            "problem": identity, "code_hex": "4889f8c3", "cost": {"bytes": 4, "instructions": 1}}))
        word = 0x1F2E3D4C5B6A7988
        self.assertNotIn(word, {w for vector in index.probes(1) for w in vector})
        almost = dict(identity, outputs=[["ite", ["eq", X, ["const", str(word)]], ["const", "0"], X]])
        found = index.lookup(almost, [library], 10_000)
        self.assertEqual((found["status"], found["candidates"], found["hits"]), ("no-hit", 1, []))
        self.assertEqual(found["refuted_candidates"][0]["status"], "counterexample")

    def test_memory_problems_are_not_indexed(self):
        problem = json.loads(next((ROOT / "test-data" / "machine-code" / "memory-kernels").glob("*.json")).read_text())
        self.assertEqual(index.lookup(problem["problem"], [KERNELS])["status"], "not-indexed")


def adder_problem(objective="instructions"):
    a, b = ["input", "a"], ["input", "b"]
    regs = ["a0", "a1", "t0"]
    palette = [[op, d, x, y] for op in ("and", "or", "xor") for d in regs for x, y in itertools.combinations(regs, 2)]
    return {"schema": model.BUDGET_SCHEMAS[profile2.SCHEMA], "target": profile2.TARGETS[1], "inputs": ["a", "b"],
            "outputs": [["xor", a, b], ["and", a, b]], "grammar": palette, "max_instructions": 4,
            "objective": objective}


class SkippedLengths(unittest.TestCase):
    def test_skipping_needs_the_instruction_objective_or_no_bound(self):
        with self.assertRaisesRegex(ValueError, "skipped lengths need the instruction objective or no bound"):
            realize.realize(adder_problem("bytes"), 100, 10_000, deadline_ms=60_000, skip=[0])
        record = realize.realize(adder_problem("bytes"), None, 10_000, deadline_ms=60_000, rules=True, skip=[0])
        self.assertEqual(record["skipped_lengths"], [0])

    def test_a_record_with_skipped_lengths_does_not_replay_as_covered(self):
        problem = adder_problem()
        record = realize.realize(problem, None, 10_000, deadline_ms=60_000, rules=True, skip=[0, 1])
        self.assertEqual((record["skipped_lengths"], record["status"]), ([0, 1], "realizable"))
        replayed = realize.replay(problem, record, 10_000)
        self.assertIn("the record skips lengths, so it alone does not cover them", replayed["failures"])
        # As one part of a combined proof it replays what it asked, and no more.
        self.assertEqual(realize.replay(problem, record, 10_000, partial=True)["status"], "replayed")
        relabelled = dict(record, skipped_lengths=[0])
        self.assertEqual(realize.replay(problem, relabelled, 10_000, partial=True)["status"], "failed")


class ReplayTime(unittest.TestCase):
    def test_a_query_that_runs_out_of_time_is_inconclusive_not_failed(self):
        import z3
        problem = adder_problem()
        record = realize.realize(problem, 3, 10_000, deadline_ms=60_000, rules=True)
        self.assertEqual((record["status"], record["solver_ms"]), ("unrealizable", 10_000))
        with patch.object(z3.Solver, "check", lambda self, *args: z3.unknown):
            self.assertEqual(realize.replay(problem, record, 10_000)["status"], "inconclusive")
        self.assertEqual(realize.replay(problem, record, 10_000)["status"], "replayed")

    def test_a_proof_with_an_unsettled_record_is_inconclusive(self):
        problem = adder_problem()
        first = realize.realize(problem, None, 10_000, deadline_ms=60_000, rules=True)
        found = next(e for e in first["lengths"] if e["status"] == "realizable")
        proof = {"kind": "realize", "best": {"code_hex": found["code_hex"], "cost": found["verification"]["cost"]},
                 "records": [first]}
        given = []
        unsettled = lambda problem, record, timeout_ms, partial=False: (given.append(timeout_ms) or
                                                                         {"status": "inconclusive", "failures": [],
                                                                          "unsettled": ["out of time"]})
        with patch.object(realize, "replay", unsettled):
            self.assertEqual(portfolio.replay_proof(problem, dict(proof, records=[dict(first, solver_ms=40_000)]),
                                                    10_000)["status"], "inconclusive")
        self.assertEqual(given, [40_000])  # the record's own solver time, not less


def exhaustive_minimum(problem):
    """The cheapest equivalent palette program by trying every one with the checker: independent of pruning,
    realize and search."""
    from machine_code.model import limits
    best = None
    for length in range(problem["max_instructions"] + 1):
        for choice in itertools.product(problem["grammar"], repeat=length):
            code = targets.encode_program(problem["target"], list(choice), limits(problem))
            verdict = session._checker(problem).check(problem, code, 10_000)
            if verdict["status"] == "equivalent":
                cost = verdict["cost"]
                key = (cost[problem["objective"]], cost["bytes"])
                best = cost if best is None or key < (best[problem["objective"]], best["bytes"]) else best
            assert verdict["status"] in ("equivalent", "counterexample", "refused"), verdict
        if best is not None and problem["objective"] == "instructions":
            return best
    return best


TINY_RV = {"schema": profile2.SCHEMA, "target": profile2.TARGETS[1], "inputs": ["x", "y"],
           "outputs": [["xor", ["not", X], ["input", "y"]]],
           "grammar": [["xor", "a0", "a0", "a1"], ["xori", "a0", "a0", -1], ["and", "a0", "a0", "a1"],
                       ["or", "a0", "a0", "a1"], ["xori", "a1", "a1", -1]],
           "max_instructions": 3, "objective": "instructions"}


class ReplayMatrix(unittest.TestCase):
    """Every portfolio proof matches exhaustive enumeration, and replay separates failed from inconclusive."""
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="zeno-replay-matrix-")
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)

    def proved(self, problem, name):
        (self.root / f"{name}.json").write_bytes(model.canonical(problem))
        session.open_session(self.root / f"{name}.json", self.root / name)
        result = portfolio.portfolio(self.root / name, 120_000, 10_000)
        self.assertTrue(result["nothing_cheaper"], result)
        return result

    def test_proofs_match_exhaustive_enumeration_across_profiles_and_objectives(self):
        rv_bytes = dict(TINY_RV, objective="bytes")
        x86_bytes = {
            "schema": profile2.SCHEMA, "target": X86, "inputs": ["x", "y"], "outputs": [["and", X, ["input", "y"]]],
            "grammar": [["mov", "rax", "rdi"], ["and", "rax", "rsi"], ["xor", "rax", "rax"], ["sub", "rax", "rax"],
                        ["or", "rax", "rsi"], ["mov", "rdx", "rsi"]], "max_instructions": 3, "objective": "bytes"}
        profile1 = json.loads((ROOT / "test-data" / "machine-code" / "add64-x86.json").read_text())
        memory = json.loads((ROOT / "test-data" / "machine-code" / "memory-kernels" / "load-add-store-x86.json")
                            .read_text())["problem"]
        for name, problem in (("rv", TINY_RV), ("rv-bytes", rv_bytes), ("x86-bytes", x86_bytes),
                              ("profile1", profile1), ("profile3", memory)):
            with self.subTest(problem=name):
                result = self.proved(problem, name)
                self.assertEqual(result["best_cost"], exhaustive_minimum(problem))
                self.assertEqual(portfolio.replay_proof(problem, result["proof"], 10_000, 120_000)["status"],
                                 "replayed")

    def test_replay_outcomes(self):
        import z3 as z
        result = self.proved(TINY_RV, "outcomes")
        proof = result["proof"]
        replay = lambda p, problem=TINY_RV: portfolio.replay_proof(problem, p, 10_000, 120_000)
        # A program recheck that runs out of time settles nothing.
        real = verify2.check
        unknown = lambda problem, code, timeout_ms=1000: dict(real(problem, code, timeout_ms), status="inconclusive")
        with patch.object(verify2, "check", unknown):
            self.assertEqual(replay(proof)["status"], "inconclusive")
        # An established failure wins over anything unsettled: a wrong cost, even without a search deadline.
        wrong = dict(proof, best=dict(proof["best"], cost={"bytes": 0, "instructions": 0}))
        self.assertEqual(portfolio.replay_proof(TINY_RV, dict(wrong, kind="search"), 10_000)["status"], "failed")
        self.assertEqual(replay(wrong)["status"], "failed")
        # Malformed proofs and records, and another problem, fail without an exception.
        self.assertEqual(replay({"kind": "realize"})["status"], "failed")
        self.assertEqual(replay(dict(proof, kind="realize", records=[{"lengths": "x"}]))["status"], "failed")
        other = dict(TINY_RV, outputs=[["xor", X, ["input", "y"]]])
        self.assertEqual(replay(proof, other)["status"], "failed")
        # A fabricated unrealizable claim for a length that has a program: its query is satisfiable.
        records = realize.realize(TINY_RV, None, 10_000, deadline_ms=60_000, rules=True)
        realizable = next(e for e in records["lengths"] if e["status"] == "realizable")
        k = realizable["length"]
        examples = [realize._example(e) for e in records["lengths"][0]["examples"]] if records["lengths"][0].get(
            "examples") else []
        solver, _, _ = realize.query(z, TINY_RV, k, None, examples, None, True)
        fake_entry = {"length": k, "status": "unrealizable", "rounds": 1, "examples": records["lengths"][0].get(
            "examples", []), "query_sha256": realize._query_hash(solver),
            "statement": realize.RULES_STATEMENT.format(length=k, objective="instructions", bound="infinity")}
        fake = dict(records, lengths=records["lengths"][:k] + [fake_entry], status="unrealizable")
        fabricated = realize.replay(TINY_RV, fake, 10_000)
        self.assertEqual(fabricated["status"], "failed", fabricated)
        self.assertTrue(any("satisfiable" in f for f in fabricated["failures"]), fabricated)
        # Overlapping records (the same lengths twice) still cover.
        if proof["kind"] == "realize":
            self.assertEqual(replay(dict(proof, records=proof["records"] * 2))["status"], "replayed")

    def test_the_race_reports_every_checked_program_with_its_time(self):
        reported = []
        (self.root / "hook.json").write_bytes(model.canonical(TINY_RV))
        session.open_session(self.root / "hook.json", self.root / "hook")
        with patch.object(session, "CHECKED", lambda code, verification: reported.append(verification["status"])):
            portfolio._submit(self.root / "hook", targets.encode_program(TINY_RV["target"], [], limits=profile_model.limits(TINY_RV)).hex(), "t/1", "x",
                              10_000)
        self.assertEqual(reported, ["counterexample"])
        result = self.proved(adder_problem(), "log")
        # Each program handled before the proof is checked; once the proof is assembled the race checks no more.
        # The race clock is rounded to 10 ms, so a program handled just after the proof can share its time.
        found, at = result["found"], result["proof_seconds"]
        self.assertTrue(all(f["here"] == "equivalent" for f in found if f["seconds"] < at), found)
        self.assertTrue(all(f["seconds"] >= at for f in found if f["here"] == "unchecked: after the proof"), found)
        self.assertTrue(any(f["here"] == "equivalent" and f["seconds"] <= at for f in found), found)
        self.assertTrue(all(f["here"] in ("equivalent", "unchecked: after the proof") for f in result["found"]))
        times = [f["seconds"] for f in result["found"]]
        self.assertTrue(all(0 <= t <= result["seconds"] for t in times))
        self.assertEqual(result["events"][-1]["cost"], result["best_cost"])
        self.assertTrue(result["realize_records"] or result["proof"]["kind"] == "search")


class ReplayBoundaries(unittest.TestCase):
    """The third review's cases: labels that only look like lengths, a timeout hiding an established mismatch, and
    malformed nested fields."""
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="zeno-replay-boundaries-")
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)

    def padded(self, problem):  # also used without an instance
        code = targets.encode_program(problem["target"], problem["grammar"], limits=profile_model.limits(problem))
        return code, verify2.check(problem, code, 10_000)["cost"]

    def test_legacy_zero_exclusions_do_not_supply_proof_coverage(self):
        problem = dict(IDENTITY, outputs=[["not", X]], max_instructions=2,
                       grammar=[["xori", "a0", "a0", -1], ["addi", "a0", "a0", 0]])
        entry = realize._cegis(problem, 0, 1, session._seeds(problem), None, 10_000, 64,
                               time.time() + 60, encoding=1)
        entry.update(length=0, statement=realize.STATEMENT.format(length=0, objective="instructions", bound=1))
        legacy = {"schema": realize.SCHEMA, "status": "unrealizable", "objective": "instructions", "bound": 1,
                  "problem_sha256": model.digest(model.canonical(problem)), "lengths": [entry],
                  "excluded_by_cost": [1, 2], "excluded_by_empty_palette": [], "excluded_by_zero_state": [1]}
        self.assertEqual(realize.replay(problem, legacy, 10_000)["status"], "replayed")
        code = targets.encode_program(problem["target"], problem["grammar"], limits=profile_model.limits(problem))
        verdict = verify2.check(problem, code, 10_000)
        self.assertEqual(verdict["status"], "equivalent")
        proof = {"kind": "realize", "best": {"code_hex": code.hex(), "cost": verdict["cost"]}, "records": [legacy]}
        result = portfolio.replay_proof(problem, proof, 10_000)
        self.assertEqual(result["status"], "failed", result)
        self.assertIn("the records do not cover every cheaper length", result["failures"])

    def fake(self, problem, label, bound):
        return {"schema": realize.SCHEMA, "problem_sha256": model.digest(model.canonical(problem)),
                "status": "unrealizable", "objective": problem["objective"], "bound": bound,
                "lengths": [{"length": label, "status": "unrealizable"}], "excluded_by_cost": [],
                "excluded_by_empty_palette": [], "global_optimality": False, "authority": "none"}

    def test_a_length_label_must_be_an_exact_integer(self):
        for objective in ("instructions", "bytes"):
            problem = dict(IDENTITY, objective=objective)
            code, cost = self.padded(problem)
            for label in (False, 0.0, "0", None):
                with self.subTest(objective=objective, label=label):
                    record = self.fake(problem, label, cost[objective])
                    self.assertEqual(realize.replay(problem, record, 10_000)["status"], "failed")
                    proof = {"kind": "realize", "best": {"code_hex": code.hex(), "cost": cost}, "records": [record]}
                    self.assertEqual(portfolio.replay_proof(problem, proof, 10_000)["status"], "failed")
        (self.root / "p.json").write_bytes(model.canonical(IDENTITY))
        (self.root / "r.json").write_text(json.dumps(self.fake(IDENTITY, False, 1)))
        with redirect_stdout(io.StringIO()) as out:
            code = main(["realize", "--problem", str(self.root / "p.json"), "--replay", str(self.root / "r.json")])
        self.assertEqual((code, json.loads(out.getvalue())["status"]), (1, "failed"))

    def test_an_established_cost_mismatch_fails_even_when_the_solver_does_not_answer(self):
        code, cost = self.padded(IDENTITY)
        real = verify2.check
        unknown = lambda problem, code, timeout_ms=1000: dict(real(problem, code, timeout_ms), status="inconclusive")
        claimed = {"kind": "realize", "best": {"code_hex": code.hex(), "cost": {"bytes": 4, "instructions": 0}},
                   "records": []}
        entry = {"length": 0, "status": "realizable", "code_hex": code.hex()}
        record = dict(self.fake(IDENTITY, 0, None), status="realizable", lengths=[entry], excluded_by_cost=[])
        with patch.object(verify2, "check", unknown):
            self.assertEqual(portfolio.replay_proof(IDENTITY, claimed, 10_000)["status"], "failed")
            self.assertEqual(realize.replay(IDENTITY, record, 10_000)["status"], "failed")
            # A true claim (the empty program; nothing is cheaper than zero instructions) is only unsettled.
            empty = targets.encode_program(IDENTITY["target"], [], limits=profile_model.limits(IDENTITY))
            honest = dict(claimed, best={"code_hex": empty.hex(), "cost": {"bytes": 4, "instructions": 0}})
            self.assertEqual(portfolio.replay_proof(IDENTITY, honest, 10_000)["status"], "inconclusive")
        self.assertEqual(portfolio.replay_proof(IDENTITY, honest, 10_000)["status"], "replayed")

    def test_malformed_nested_fields_fail_without_raising(self):
        code, cost = self.padded(IDENTITY)
        good = realize.realize(IDENTITY, 1, 10_000, deadline_ms=60_000, rules=True)
        for change in ({"lengths": "x"}, {"solver_ms": "x"}, {"solver_ms": True}, {"bound": 1.0},
                       {"lengths": [{"length": 0, "status": "unrealizable", "statement": "s", "examples": "x",
                                     "query_sha256": "h"}]}, {"skipped_lengths": [False]}):
            with self.subTest(change=change):
                record = dict(good, **change)
                self.assertEqual(realize.replay(IDENTITY, record, 10_000, partial=True)["status"], "failed")
                proof = {"kind": "realize", "best": {"code_hex": code.hex(), "cost": cost}, "records": [record]}
                self.assertEqual(portfolio.replay_proof(IDENTITY, proof, 10_000)["status"], "failed")
        for proof in ({"kind": "realize", "best": {"code_hex": code.hex(), "cost": {"bytes": "8", "instructions": 1}}},
                      {"kind": "other", "best": {"code_hex": code.hex(), "cost": cost}}, {"best": None}, []):
            self.assertEqual(portfolio.replay_proof(IDENTITY, proof, 10_000)["status"], "failed")


def dying_worker(name, problem, deadline_ms, timeout_ms, scratch, channel, seed, best, stop):
    """A race worker that exits before reporting anything."""
    import os
    os._exit(23)


def lingering_worker(name, problem, deadline_ms, timeout_ms, scratch, channel, seed, best, stop):
    """A race worker that reports done, then keeps running."""
    import time as clock
    portfolio._send(channel.fileno(), ["done", name, {"status": "checked-candidate"}, clock.monotonic()])
    clock.sleep(600)


def interrupted_worker(name, problem, deadline_ms, timeout_ms, scratch, channel, seed, best, stop):
    """A race worker that dies after writing only the header of a large report."""
    import os
    os.write(channel.fileno(), portfolio._FRAME.pack(1 << 20))
    os._exit(23)


def lock_holding_worker(name, problem, deadline_ms, timeout_ms, scratch, channel, seed, best, stop):
    """A race worker that takes every lock it finds in what the race shares with it, reports a checked program and
    exits without releasing them (the sixth review's case)."""
    import os
    import time as clock
    for shared in (best, stop):
        if hasattr(shared, "get_lock"):  # a synchronized multiprocessing.Value
            shared.get_lock().acquire()
        if hasattr(shared, "_cond"):  # a multiprocessing.Event
            shared._cond.acquire()
    code = targets.encode_program(problem["target"], [], limits=profile_model.limits(problem))
    verdict = session._checker(problem).check(problem, code, 10_000)
    portfolio._send(channel.fileno(), ["program", name, [code.hex(), verdict["cost"]], clock.monotonic()])
    os._exit(23)


def reordered_worker(name, problem, deadline_ms, timeout_ms, scratch, channel, seed, best, stop):
    """The sixth review's delivery order: realize stamps a genuine exclusion of length 0, then is delayed before
    sending it; meanwhile search reports a genuinely checked one-instruction program."""
    import time as clock
    root = Path(scratch)
    if name == "realize":
        record = realize.realize(problem, 1, 10_000, deadline_ms=30_000, rules=True)
        at = clock.monotonic()
        (root / "record-ready").write_text("ready")
        clock.sleep(1)
        portfolio._send(channel.fileno(), ["record", name, record, at])
        portfolio._send(channel.fileno(), ["done", name, {"status": record["status"]}, clock.monotonic()])
        return
    while not (root / "record-ready").exists():
        clock.sleep(0.01)
    (root / "p.json").write_bytes(model.canonical(problem))
    session.open_session(root / "p.json", root / "s")
    code = targets.encode_program(problem["target"], problem["grammar"], limits=profile_model.limits(problem))
    verdict = portfolio._submit(root / "s", code.hex(), "test/1", "timing control", 10_000)
    portfolio._send(channel.fileno(), ["program", name, [code.hex(), verdict["verification"]["cost"]],
                                       clock.monotonic()])
    portfolio._send(channel.fileno(), ["done", name, {"status": "checked-candidate"}, clock.monotonic()])


def late_worker(name, problem, deadline_ms, timeout_ms, scratch, channel, seed, best, stop):
    """A race worker that reports several distinct programs only after the race's deadline, then exits."""
    import time as clock
    clock.sleep(deadline_ms / 1000 + 0.5)
    for form in problem["grammar"]:
        code = targets.encode_program(problem["target"], [form], limits=profile_model.limits(problem))
        portfolio._send(channel.fileno(), ["program", name, [code.hex(), {"bytes": 8, "instructions": 1}],
                                           clock.monotonic()])


class NestedShapes(unittest.TestCase):
    """The fourth review's cases: malformed nested examples, non-canonical hex, and every worker accounted for."""
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="zeno-nested-")
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)

    def test_malformed_examples_fail_without_raising(self):
        # Keep a queried length 0: a nonzero specification at zero now discharges it without examples.
        problem = dict(IDENTITY, outputs=[["xor", X, X]], grammar=[["xori", "a0", "a0", -1]])
        record = realize.realize(problem, 1, 10_000, deadline_ms=60_000, rules=True)
        self.assertEqual(record["status"], "unrealizable", record)
        example = record["lengths"][0]["examples"][0]
        for field, bad in (("initial_registers", []), ("initial_flags", []), ("arguments", "0"),
                           ("arguments", ["01"]), ("arguments", [str(1 << 64)]), ("initial_flags", {"CF": True})):
            with self.subTest(field=field, bad=bad):
                tampered = json.loads(json.dumps(record))
                tampered["lengths"][0]["examples"][0] = dict(example, **{field: bad})
                self.assertEqual(realize.replay(problem, tampered, 10_000)["status"], "failed")
                (self.root / "p.json").write_bytes(model.canonical(problem))
                (self.root / "r.json").write_text(json.dumps(tampered))
                with redirect_stdout(io.StringIO()) as out:
                    code = main(["realize", "--problem", str(self.root / "p.json"), "--replay", str(self.root / "r.json")])
                self.assertEqual((code, json.loads(out.getvalue())["status"]), (1, "failed"))
                (self.root / "p.json").unlink(); (self.root / "r.json").unlink()
        # Malformed data beside an established failure and an unknown answer: still failed.
        code = targets.encode_program(problem["target"], problem["grammar"], limits=profile_model.limits(problem))
        real = verify2.check
        unknown = lambda problem, code, timeout_ms=1000: dict(real(problem, code, timeout_ms), status="inconclusive")
        bad = json.loads(json.dumps(record))
        bad["lengths"][0]["examples"][0]["initial_registers"] = []
        proof = {"kind": "realize", "best": {"code_hex": code.hex(), "cost": {"bytes": 4, "instructions": 0}},
                 "records": [bad]}
        with patch.object(verify2, "check", unknown):
            self.assertEqual(portfolio.replay_proof(problem, proof, 10_000)["status"], "failed")

    def test_an_example_must_fit_the_problem_and_words_stay_short(self):
        profile1 = dict(json.loads((ROOT / "test-data" / "machine-code" / "add64-x86.json").read_text()),
                        objective="instructions")
        record = realize.realize(profile1, 1, 10_000, deadline_ms=60_000)
        self.assertEqual(record["status"], "unrealizable", record)
        example = record["lengths"][0]["examples"][0]
        cases = {"profile-1 arguments": (profile1, record, dict(example, arguments=[])),
                 "a 5,000-digit word": (profile1, record, dict(example, arguments=["9" * 5000, "0"]))}
        for name, (problem, good, bad) in cases.items():
            with self.subTest(case=name):
                tampered = json.loads(json.dumps(good))
                tampered["lengths"][0]["examples"][0] = bad
                self.assertEqual(realize.replay(problem, tampered, 10_000)["status"], "failed")
                (self.root / "p.json").write_bytes(model.canonical(problem))
                (self.root / "r.json").write_text(json.dumps(tampered))
                with redirect_stdout(io.StringIO()) as out:
                    code = main(["realize", "--problem", str(self.root / "p.json"), "--replay", str(self.root / "r.json")])
                self.assertEqual((code, json.loads(out.getvalue())["status"]), (1, "failed"))
                (self.root / "p.json").unlink(); (self.root / "r.json").unlink()
                # Beside an unknown answer from the checker: still failed, never an exception.
                real = verify.check
                unknown = lambda problem, code, timeout_ms=1000: dict(real(problem, code, timeout_ms), status="inconclusive")
                empty = targets.encode_program(problem["target"], [], limits=profile_model.limits(problem))
                proof = {"kind": "realize", "best": {"code_hex": empty.hex(), "cost": {"bytes": 1, "instructions": 0}},
                         "records": [tampered]}
                with patch.object(verify, "check", unknown):
                    self.assertEqual(portfolio.replay_proof(problem, proof, 10_000)["status"], "failed")

    def test_proof_code_must_be_canonical_lowercase_hex(self):
        code, cost = ReplayBoundaries.padded(None, IDENTITY)
        for spelling in (code.hex().upper(), code.hex() + " ", "0x" + code.hex()):
            for kind in ("realize", "search"):
                with self.subTest(spelling=spelling, kind=kind):
                    proof = {"kind": kind, "best": {"code_hex": spelling, "cost": cost}, "records": []}
                    self.assertEqual(portfolio.replay_proof(IDENTITY, proof, 10_000, 30_000)["status"], "failed")

    def test_a_worker_that_dies_or_lingers_is_accounted_for(self):
        (self.root / "p.json").write_bytes(model.canonical(adder_problem()))
        session.open_session(self.root / "p.json", self.root / "s")
        with patch.object(portfolio, "METHODS", ("search",)), patch.object(portfolio, "WORKER", "test_machine_code_index:dying_worker"):
            result = portfolio.portfolio(self.root / "s", 60_000, 2_000)
        race = result["stages"][-1]
        self.assertEqual((result["reports"], race["truncated"], race["outcomes"]), ("truncated", ["search"], {}))
        self.assertLess(result["seconds"], 30)  # a dead worker is noticed, not waited for until the deadline
        (self.root / "q.json").write_bytes(model.canonical(adder_problem()))
        session.open_session(self.root / "q.json", self.root / "t")
        with patch.object(portfolio, "METHODS", ("search",)), patch.object(portfolio, "WORKER", "test_machine_code_index:lingering_worker"):
            result = portfolio.portfolio(self.root / "t", 60_000, 2_000)
        race = result["stages"][-1]
        self.assertEqual((result["reports"], race["truncated"], race["terminated"]), ("complete", [], ["search"]))

    def test_an_interrupted_report_ends_the_race_in_bounded_time(self):
        (self.root / "p.json").write_bytes(model.canonical(adder_problem()))
        session.open_session(self.root / "p.json", self.root / "s")
        with patch.object(portfolio, "METHODS", ("search",)), patch.object(portfolio, "WORKER", "test_machine_code_index:interrupted_worker"):
            result = portfolio.portfolio(self.root / "s", 1_000, 100)
        race = result["stages"][-1]
        self.assertEqual((result["reports"], race["truncated"], race["interrupted"]), ("truncated", ["search"], ["search"]))
        self.assertLess(result["seconds"], 10)


class SixthReview(unittest.TestCase):
    """A worker that dies holding a lock cannot stall the race, a proof is timed when the race assembled it, and a
    proof file the race writes is one the replay command reads."""
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="zeno-review6-")
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)

    def session_for(self, problem, name="s"):
        (self.root / f"{name}.json").write_bytes(model.canonical(problem))
        session.open_session(self.root / f"{name}.json", self.root / name)
        return self.root / name

    def test_a_worker_that_dies_holding_a_lock_does_not_stall_the_race(self):
        import threading
        directory, results = self.session_for(dict(IDENTITY, schema=profile2.SCHEMA)), []
        with patch.object(portfolio, "METHODS", ("realize",)), patch.object(portfolio, "WORKER", "test_machine_code_index:lock_holding_worker"):
            race = threading.Thread(target=lambda: results.append(portfolio.portfolio(directory, 1_000, 100)),
                                    daemon=True)
            race.start()
            race.join(timeout=30)
        self.assertFalse(race.is_alive(), "the race waited on a lock a dead worker held")
        result = results[0]
        self.assertEqual((result["best_cost"]["instructions"], result["nothing_cheaper"], result["reports"]),
                         (0, True, "truncated"))

    def test_a_proof_is_timed_after_every_report_it_needs(self):
        problem = {"schema": profile2.SCHEMA, "target": profile2.TARGETS[1], "inputs": ["x"],
                   "outputs": [["not", X]], "grammar": [["xori", "a0", "a0", -1]], "max_instructions": 1,
                   "objective": "instructions"}
        directory = self.session_for(problem)
        with patch.object(portfolio, "METHODS", ("search", "realize")), \
                patch.object(portfolio, "WORKER", "test_machine_code_index:reordered_worker"):
            result = portfolio.portfolio(directory, 30_000, 10_000)
        self.assertEqual((result["nothing_cheaper"], result["proof"]["kind"]), (True, "realize"))
        (found,) = result["found"]
        self.assertLessEqual(found["reported_seconds"], found["seconds"])
        self.assertGreaterEqual(result["proof_seconds"], max([found["seconds"]] +
                                                             [e["seconds"] for e in result["events"]]))
        self.assertEqual(portfolio.replay_proof(problem, result["proof"], 10_000)["status"], "replayed")

    def test_a_written_proof_is_one_the_replay_command_reads(self):
        problem = dict(IDENTITY, schema=profile2.SCHEMA)
        (self.root / "p.json").write_bytes(model.canonical(problem))
        cost = session._checker(problem).check(problem, EMPTY, 10_000)["cost"]
        # Over the 64 KiB JSON input limit, as a proof carrying many records can be; the note is not certified.
        proof = {"kind": "realize", "best": {"code_hex": EMPTY.hex(), "cost": cost}, "records": [],
                 "note": "x" * (model.MAX_JSON_BYTES + 1)}
        raced = lambda *args, **kwargs: {"proof": proof, "status": "checked-candidate"}

        def command(argv):
            with redirect_stdout(io.StringIO()) as out:
                code = main(argv)
            return code, json.loads(out.getvalue())
        race = ["portfolio", "--session", str(self.root / "s"), "--deadline-ms", "1000", "--proof-out"]
        with patch.object(portfolio, "portfolio", raced):
            self.assertEqual(command(race + [str(self.root / "proof.json")])[0], 0)
            self.assertGreater((self.root / "proof.json").stat().st_size, model.MAX_JSON_BYTES)
            with patch.object(realize, "MAX_RECORD_BYTES", model.MAX_JSON_BYTES):
                code, refused = command(race + [str(self.root / "big.json")])
        self.assertNotEqual(code, 0)
        self.assertIn("RecordTooLarge", json.dumps(refused))
        self.assertFalse((self.root / "big.json").exists())
        code, replayed = command(["portfolio-replay", "--problem", str(self.root / "p.json"), "--proof",
                                  str(self.root / "proof.json")])
        self.assertEqual((code, replayed["status"]), (0, "replayed"), replayed)


def failing_after_stop_worker(name, problem, deadline_ms, timeout_ms, scratch, channel, seed, best, stop):
    """A race worker that, once asked to stop, sends a report the race cannot handle, then lingers."""
    import os
    import time as clock
    Path(os.environ["ZENO_TEST_PIDS"]).write_text(str(os.getpid()))
    while not stop.is_set():
        clock.sleep(0.05)
    portfolio._send(channel.fileno(), ["bogus", name, {}, clock.monotonic()])
    clock.sleep(600)


def program_worker(name, problem, deadline_ms, timeout_ms, scratch, channel, seed, best, stop):
    """A race worker that reports one program, then exits."""
    import time as clock
    code = targets.encode_program(problem["target"], [problem["grammar"][0]], limits=profile_model.limits(problem))
    portfolio._send(channel.fileno(), ["program", name, [code.hex(), {"bytes": 8, "instructions": 1}],
                                       clock.monotonic()])


def orphaning_worker(name, problem, deadline_ms, timeout_ms, scratch, channel, seed, best, stop):
    """A race worker that starts a child of its own, reports done and exits normally, leaving the child running."""
    import os
    import time as clock
    child = os.fork()
    if child == 0:
        clock.sleep(600)
        os._exit(0)
    Path(os.environ["ZENO_TEST_PIDS"]).write_text(str(child))
    portfolio._send(channel.fileno(), ["done", name, {"status": "checked-candidate"}, clock.monotonic()])
    os._exit(0)


def stubborn_group_worker(name, problem, deadline_ms, timeout_ms, scratch, channel, seed, best, stop):
    """A race worker that ignores SIGTERM and starts a child of its own that ignores it too, then never reports."""
    import os
    import signal
    import time as clock
    signal.signal(signal.SIGTERM, signal.SIG_IGN)
    child = os.fork()
    if child == 0:
        clock.sleep(600)
        os._exit(0)
    Path(os.environ["ZENO_TEST_PIDS"]).write_text(f"{os.getpid()} {child}")
    clock.sleep(600)


def stubborn_named_worker(name, problem, deadline_ms, timeout_ms, scratch, channel, seed, best, stop):
    """stubborn_group_worker with one pid file per method, for a race of several such workers."""
    import os
    import signal
    import time as clock
    signal.signal(signal.SIGTERM, signal.SIG_IGN)
    child = os.fork()
    if child == 0:
        clock.sleep(600)
        os._exit(0)
    Path(f"{os.environ['ZENO_TEST_PIDS']}-{name}").write_text(f"{os.getpid()} {child}")
    clock.sleep(600)


def mixed_worker(name, problem, deadline_ms, timeout_ms, scratch, channel, seed, best, stop):
    """search exits after starting a child of its own, as orphaning_worker does; any other method ignores SIGTERM and
    starts a child, as stubborn_named_worker does. Pid files are one per method."""
    if name != "search":
        return stubborn_named_worker(name, problem, deadline_ms, timeout_ms, scratch, channel, seed, best, stop)
    import os
    import time as clock
    child = os.fork()
    if child == 0:
        clock.sleep(600)
        os._exit(0)
    Path(f"{os.environ['ZENO_TEST_PIDS']}-{name}").write_text(str(child))
    portfolio._send(channel.fileno(), ["done", name, {"status": "checked-candidate"}, clock.monotonic()])
    os._exit(0)


NOT_X = {"schema": profile2.SCHEMA, "target": profile2.TARGETS[1], "inputs": ["x"], "outputs": [["not", X]],
         "grammar": [["xori", "a0", "a0", -1]], "max_instructions": 2, "objective": "instructions"}


def after_proof_worker(name, problem, deadline_ms, timeout_ms, scratch, channel, seed, best, stop):
    """Realize settles length 0 at once; search reports the one-instruction program, then another program once
    the proof can have been assembled."""
    import time as clock
    if name == "realize":
        record = realize.realize(problem, 1, 10_000, deadline_ms=30_000, rules=True)
        portfolio._send(channel.fileno(), ["record", name, record, clock.monotonic()])
        portfolio._send(channel.fileno(), ["done", name, {"status": record["status"]}, clock.monotonic()])
        return
    for forms in ([problem["grammar"][0]], [problem["grammar"][0]] * 2):
        code = targets.encode_program(problem["target"], forms, model.limits(problem))
        portfolio._send(channel.fileno(), ["program", name, [code.hex(), {"bytes": 4 * len(forms) + 4,
                                                                        "instructions": len(forms)}],
                                           clock.monotonic()])
        clock.sleep(1.5)
    portfolio._send(channel.fileno(), ["done", name, {"status": "checked-candidate"}, clock.monotonic()])


class GeminiReview(unittest.TestCase):
    """The independent Gemini review's contract findings: an inconclusive record is not a settled replay, a search
    proof that a cheaper program refutes fails, and nothing is checked after a proof."""
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="zeno-gemini-")
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)

    def test_an_inconclusive_record_does_not_replay_as_settled(self):
        undecided = realize.realize(NOT_X, 2, 10_000, deadline_ms=1, rules=True)
        self.assertEqual(undecided["status"], "inconclusive", undecided)
        replayed = realize.replay(NOT_X, undecided, 10_000)
        self.assertNotEqual(replayed["undecided"], [], replayed)
        (self.root / "p.json").write_bytes(model.canonical(NOT_X))
        realize.write_record(self.root / "r.json", undecided)
        with redirect_stdout(io.StringIO()) as out:
            code = main(["realize", "--problem", str(self.root / "p.json"), "--replay", str(self.root / "r.json")])
        self.assertEqual((code, json.loads(out.getvalue())["status"]), (2, "inconclusive"))
        settled = realize.realize(NOT_X, 1, 10_000, deadline_ms=30_000, rules=True)
        code = targets.encode_program(NOT_X["target"], NOT_X["grammar"], model.limits(NOT_X))
        cost = session._checker(NOT_X).check(NOT_X, code, 10_000)["cost"]
        proof = {"kind": "realize", "best": {"code_hex": code.hex(), "cost": cost}, "records": [undecided, settled]}
        self.assertEqual(portfolio.replay_proof(NOT_X, proof, 10_000)["status"], "replayed")

    def test_a_search_proof_refuted_by_a_cheaper_program_fails(self):
        padded = targets.encode_program(IDENTITY["target"], IDENTITY["grammar"], model.limits(IDENTITY))
        cost = session._checker(IDENTITY).check(IDENTITY, padded, 10_000)["cost"]
        proof = {"kind": "search", "best": {"code_hex": padded.hex(), "cost": cost},
                 "summary": {"complete": True, "cost": cost}}
        self.assertEqual(portfolio.replay_proof(IDENTITY, proof, 10_000, 30_000)["status"], "failed")
        unclaimed = dict(proof, summary={"complete": False, "cost": "not-even-checked"})
        self.assertEqual(portfolio.replay_proof(IDENTITY, unclaimed, 10_000, 30_000)["status"], "failed")

    def test_nothing_is_checked_after_a_proof(self):
        (self.root / "p.json").write_bytes(model.canonical(NOT_X))
        session.open_session(self.root / "p.json", self.root / "s")
        with patch.object(portfolio, "METHODS", ("search", "realize")), \
                patch.object(portfolio, "WORKER", "test_machine_code_index:after_proof_worker"):
            result = portfolio.portfolio(self.root / "s", 30_000, 5_000)
        self.assertEqual(result["proof"]["kind"], "realize", result)
        self.assertEqual(result["best_cost"], result["proof"]["best"]["cost"])
        self.assertIn("unchecked: after the proof", [f["here"] for f in result["found"]], result["found"])


class EighthReviewRace(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="zeno-review8-race-")
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        (self.root / "p.json").write_bytes(model.canonical(adder_problem()))
        session.open_session(self.root / "p.json", self.root / "s")

    def test_cleanup_runs_when_handling_a_report_fails_during_shutdown(self):
        import os
        pids = self.root / "pids"
        with patch.object(portfolio, "METHODS", ("search",)), \
                patch.object(portfolio, "WORKER", "test_machine_code_index:failing_after_stop_worker"), \
                patch.dict(os.environ, {"ZENO_TEST_PIDS": str(pids)}), self.assertRaises(ValueError):
            portfolio.portfolio(self.root / "s", 1_000, 1_000)
        self.assert_gone([int(pids.read_text())])  # the lingering worker was stopped although handling failed

    def test_a_session_refusal_is_recorded_not_raised(self):
        def refusing(*args, **kwargs):
            raise ValueError("ProposalBudgetExhausted")
        with patch.object(portfolio, "METHODS", ("search",)), patch.object(portfolio, "WORKER", "test_machine_code_index:program_worker"), \
                patch.object(portfolio, "_submit", refusing):
            result = portfolio.portfolio(self.root / "s", 5_000, 1_000)
        self.assertEqual([f["here"] for f in result["found"]], ["refused: ProposalBudgetExhausted"])

    def assert_gone(self, pids):
        import os
        import time as clock
        for pid in pids:
            gone = clock.monotonic() + 5  # a killed orphan is reaped by the system shortly after
            while clock.monotonic() < gone:
                try:
                    os.kill(pid, 0)
                except ProcessLookupError:
                    break
                with open(f"/proc/{pid}/stat") as stat:  # a killed, not yet reaped process is a zombie: state Z
                    if stat.read().rsplit(")", 1)[1].split()[0] == "Z":
                        break
                clock.sleep(0.05)
            else:
                self.fail(f"process {pid} is still running after the race")

    def test_a_child_left_by_a_finished_worker_does_not_outlive_the_race(self):
        import os
        pids = self.root / "pids"
        with patch.object(portfolio, "METHODS", ("search",)), \
                patch.object(portfolio, "WORKER", "test_machine_code_index:orphaning_worker"), \
                patch.dict(os.environ, {"ZENO_TEST_PIDS": str(pids)}):
            result = portfolio.portfolio(self.root / "s", 5_000, 500)
        race = result["stages"][-1]
        self.assertEqual((race["terminated"], race["unreaped"], result["reports"]), ([], [], "complete"))
        self.assert_gone([int(pids.read_text())])

    def test_a_stubborn_worker_is_stopped_with_everything_it_started(self):
        import os
        pids = self.root / "pids"
        with patch.object(portfolio, "METHODS", ("search",)), \
                patch.object(portfolio, "WORKER", "test_machine_code_index:stubborn_group_worker"), \
                patch.dict(os.environ, {"ZENO_TEST_PIDS": str(pids)}):
            result = portfolio.portfolio(self.root / "s", 1_000, 500)
        race = result["stages"][-1]
        self.assertEqual((race["terminated"], race["unreaped"]), (["search"], []))
        self.assert_gone(map(int, pids.read_text().split()))  # neither the worker nor its child outlives it


class TenthReviewRace(unittest.TestCase):
    """Cleanup bounds the race's exit when writing the stop file fails or the grace wait is interrupted, for every
    worker and everything each started."""
    setUp = EighthReviewRace.setUp
    assert_gone = EighthReviewRace.assert_gone

    def race(self, failure, fault):
        import contextlib
        import os
        import time as clock
        with contextlib.ExitStack() as stack:
            stack.enter_context(patch.object(portfolio, "METHODS", ("search", "stochastic")))
            stack.enter_context(patch.object(portfolio, "WORKER", "test_machine_code_index:stubborn_named_worker"))
            stack.enter_context(patch.dict(os.environ, {"ZENO_TEST_PIDS": str(self.root / "pids")}))
            stack.enter_context(fault)
            began = clock.monotonic()
            with self.assertRaises(failure):
                portfolio.portfolio(self.root / "s", 2_000, 500)
            elapsed = clock.monotonic() - began
        started = [int(p) for path in sorted(self.root.glob("pids-*")) for p in path.read_text().split()]
        self.assertEqual(len(started), 4)  # two workers, each with a child of its own
        self.assertLess(elapsed, 2 + 0.5 + portfolio.REAP_SECONDS)  # deadline, grace and no untimed wait
        self.assert_gone(started)

    def test_an_unwritable_stop_file_still_stops_every_worker(self):
        self.race(OSError, patch.object(portfolio.StopFile, "set", side_effect=OSError(28, "No space left on device")))

    def test_an_interrupt_in_the_grace_wait_still_stops_every_worker(self):
        self.race(KeyboardInterrupt, patch.object(portfolio, "_wait_exit", side_effect=KeyboardInterrupt))


class EleventhReviewRace(unittest.TestCase):
    """Finalization signals every original group before reaping, also of a worker that has exited, and finishes for
    every worker when one of its steps fails."""
    setUp = EighthReviewRace.setUp
    assert_gone = EighthReviewRace.assert_gone

    def race(self, methods, failure, fault, expected):
        import contextlib
        import os
        import time as clock
        with contextlib.ExitStack() as stack:
            stack.enter_context(patch.object(portfolio, "METHODS", methods))
            stack.enter_context(patch.object(portfolio, "WORKER", "test_machine_code_index:mixed_worker"))
            stack.enter_context(patch.dict(os.environ, {"ZENO_TEST_PIDS": str(self.root / "pids")}))
            stack.enter_context(fault)
            began = clock.monotonic()
            with self.assertRaises(failure):
                portfolio.portfolio(self.root / "s", 2_000, 500)
            elapsed = clock.monotonic() - began
        started = [int(p) for path in sorted(self.root.glob("pids-*")) for p in path.read_text().split()]
        self.assertEqual(len(started), expected)
        self.assertLess(elapsed, 2 + 3 * 0.5 + portfolio.REAP_SECONDS)  # deadline, grace, two stop waits, reap
        self.assert_gone(started)

    def test_an_interrupt_after_a_confirmed_exit_still_stops_what_the_worker_started(self):
        real = portfolio._wait_exit

        def confirmed_then_interrupted(process, seconds):
            real(process, seconds)
            raise KeyboardInterrupt
        self.race(("search",), KeyboardInterrupt, patch.object(portfolio, "_wait_exit", confirmed_then_interrupted), 1)

    def test_a_denied_signal_still_finalizes_every_other_worker_and_is_reported(self):
        # The stubborn worker is killed while stopping; the system then denies the signal to its group in finalization
        # (injected at os.killpg itself). The search worker has exited, and its child is still running in its group,
        # so it dies only if finalizing goes on past the denial, which must then be reported.
        real_finalize, real_killpg, state = portfolio._finalize, portfolio.os.killpg, {"on": False, "denied": False}

        def finalize(processes, unreaped):
            state["on"] = True
            real_finalize(processes, unreaped)

        def first_final_signal_denied(pid, signum):
            if state["on"] and not state["denied"]:
                state["denied"] = True
                raise PermissionError(1, "Operation not permitted")
            real_killpg(pid, signum)
        with patch.object(portfolio, "_finalize", finalize):
            self.race(("stochastic", "search"), PermissionError,
                      patch.object(portfolio.os, "killpg", first_final_signal_denied), 3)


class SeventhReviewRace(unittest.TestCase):
    def test_programs_reported_after_the_deadline_are_recorded_unchecked(self):
        with tempfile.TemporaryDirectory(prefix="zeno-review7-race-") as scratch:
            root = Path(scratch)
            (root / "p.json").write_bytes(model.canonical(adder_problem()))
            session.open_session(root / "p.json", root / "s")
            with patch.object(portfolio, "METHODS", ("search",)), patch.object(portfolio, "WORKER", "test_machine_code_index:late_worker"):
                result = portfolio.portfolio(root / "s", 1_000, 2_000)
        self.assertEqual(len(result["found"]), len(adder_problem()["grammar"]))
        self.assertTrue(all(f["here"] == "unchecked: after the deadline" for f in result["found"]), result["found"])
        self.assertEqual(result["stages"][-1]["unreaped"], [])


class Shutdown(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="zeno-shutdown-")
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)

    def test_a_stopped_worker_reports_done_and_its_programs(self):
        import multiprocessing

        class Best:
            value = -1
        context = multiprocessing.get_context("spawn")
        stop = context.Event()
        stop.set()

        def run(name, directory):
            reading, writing = context.Pipe(duplex=False)
            portfolio._method(name, adder_problem(), 60_000, 10_000, str(directory), writing, 0, Best, stop)
            frames = portfolio._Reader(reading).read()
            reading.close(); writing.close()
            return frames
        frames = run("search", self.root)
        self.assertEqual((frames[-1][0], frames[-1][2]["status"]), ("done", "stopped"))
        (self.root / "r").mkdir()
        frames = run("realize", self.root / "r")
        self.assertEqual([(f[0], f[2]["status"]) for f in frames], [("done", "stopped")])

    def test_the_race_accounts_for_every_worker_and_starts_from_the_session_best(self):
        problem = adder_problem()
        (self.root / "p.json").write_bytes(model.canonical(problem))
        session.open_session(self.root / "p.json", self.root / "s")
        three = [["xor", "t0", "a0", "a1"], ["and", "a1", "a0", "a1"], ["or", "a0", "t0", "t0"]]
        code = targets.encode_program(problem["target"], three, model.limits(problem))
        if verify2.check(problem, code, 10_000)["status"] == "equivalent":
            portfolio._submit(self.root / "s", code.hex(), "test/1", "incumbent", 10_000)
        result = portfolio.portfolio(self.root / "s", 120_000, 10_000)
        race = result["stages"][-1]
        self.assertEqual(set(race["outcomes"]) | set(race["truncated"]), set(portfolio.METHODS))
        self.assertEqual(result["reports"], "complete" if not race["truncated"] else "truncated")
        if result["events"] and result["events"][0]["method"] == "session":
            self.assertEqual(result["events"][0]["seconds"], 0.0)


class Portfolio(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="zeno-portfolio-test-")
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)

    def opened(self, problem, name="session"):
        (self.root / f"{name}.json").write_bytes(model.canonical(problem))
        session.open_session(self.root / f"{name}.json", self.root / name)
        return self.root / name

    def test_the_half_adder_is_found_with_a_proof_that_replays(self):
        problem = adder_problem()
        result = portfolio.portfolio(self.opened(problem), 120_000, 10_000)
        self.assertEqual((result["best_cost"]["instructions"], result["nothing_cheaper"]), (3, True), result)
        self.assertEqual(result["events"][-1]["cost"], result["best_cost"])
        self.assertIn(result["proof"]["kind"], ("realize", "search", "state"))
        self.assertIn(portfolio.replay_proof(problem, result["proof"], 10_000, 120_000)["status"], ("replayed",))
        self.assertTrue(result["found"] and {f["method"] for f in result["found"]} <= set(portfolio.METHODS), result)
        self.assertEqual(min(f["cost"]["instructions"] for f in result["found"]), 3)

    def test_realize_asks_only_below_the_best_and_retries_with_twice_the_time(self):
        calls, sent = [], []

        class Best:
            value = 3  # another method already found a 3-instruction program

        def fake(problem, bound, timeout_ms, deadline_ms=None, rules=False, skip=(), **kwargs):
            length = bound - 1  # one length per call: lengths below it are skipped
            calls.append((length, timeout_ms))
            open_once = length == 1 and timeout_ms == 1000
            status = "inconclusive" if open_once else "unrealizable"
            return {"schema": realize.SCHEMA, "status": status, "lengths": [{"length": length, "status": status}]}
        with patch.object(realize, "realize", fake):
            summary = portfolio._realize(adder_problem(), 60_000, 1000, self.root,
                                         lambda kind, payload: sent.append(kind), Best)
        # Lengths 0 to 2 only (3 is beaten already), and length 1 again with twice the time.
        self.assertEqual(calls, [(0, 1000), (1, 1000), (2, 1000), (1, 2000)])
        self.assertEqual((summary["solver_ms"], sent), (2000, ["record"] * 4))

    def test_the_byte_objective_gets_a_proof_from_realize_below_its_own_program(self):
        problem = adder_problem("bytes")
        result = portfolio.portfolio(self.opened(problem), 120_000, 10_000)
        self.assertEqual((result["best_cost"]["bytes"], result["nothing_cheaper"]), (16, True), result)
        self.assertEqual(portfolio.replay_proof(problem, result["proof"], 10_000, 120_000)["status"], "replayed")

    def test_a_realize_proof_needs_every_cheaper_length(self):
        problem = adder_problem()
        first = realize.realize(problem, None, 10_000, deadline_ms=60_000, rules=True)
        found = next(e for e in first["lengths"] if e["status"] == "realizable")
        best = {"code_hex": found["code_hex"], "cost": found["verification"]["cost"]}
        proof = {"kind": "realize", "best": best, "records": [first]}
        self.assertEqual(portfolio.replay_proof(problem, proof, 10_000)["status"], "replayed")
        # Lengths 0 to 2 split over two records, the second skipping what the first settled: covered only together.
        zero = realize.realize(problem, 1, 10_000, deadline_ms=60_000, rules=True)
        rest = realize.realize(problem, 3, 10_000, deadline_ms=60_000, rules=True, skip=[0])
        self.assertEqual((zero["status"], rest["status"]), ("unrealizable", "partial"))
        self.assertEqual(portfolio.replay_proof(problem, dict(proof, records=[rest]), 10_000)["status"], "failed")
        self.assertEqual(portfolio.replay_proof(problem, dict(proof, records=[zero, rest]), 10_000)["status"],
                         "replayed")
        # A search proof must claim a complete search at its cost, and replays only by searching again.
        self.assertEqual(portfolio.replay_proof(problem, {"kind": "search", "best": best}, 10_000)["status"],
                         "failed")
        claimed = {"kind": "search", "best": best, "summary": {"complete": True, "cost": best["cost"]}}
        self.assertEqual(portfolio.replay_proof(problem, claimed, 10_000)["status"], "inconclusive")

    def test_the_index_answers_a_library_specification(self):
        problem = library_problem("abs-x86")
        result = portfolio.portfolio(self.opened(problem), 30_000, 10_000, [KERNELS])
        stage = result["stages"][0]
        self.assertEqual((stage["stage"], stage["submitted"]), ("index", ["abs-x86"]))
        self.assertEqual(result["best_cost"], json.loads((KERNELS / "abs-x86.json").read_text())["cost"])



class Stochastic(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="zeno-stochastic-test-")
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)

    def opened(self, problem, name="session"):
        (self.root / f"{name}.json").write_bytes(model.canonical(problem))
        session.open_session(self.root / f"{name}.json", self.root / name)
        return self.root / name

    def test_the_chain_finds_the_half_adder_and_the_checker_decides_it(self):
        result = stochastic.stochastic(self.opened(adder_problem()), 20_000, 10_000, seed=1)
        self.assertEqual((result["status"], result["best_length"]), ("checked-candidate", 3), result)
        self.assertTrue(all(v["status"] in ("equivalent", "counterexample") for v in result["checker_verdicts"]))

    def test_profile_1_is_not_applicable(self):
        problem = json.loads((ROOT / "test-data" / "machine-code" / "add64-x86.json").read_text())
        self.assertEqual(stochastic.stochastic(self.opened(problem, "p1"), 1000)["status"], "not-applicable")


# The independent review's two false-minimality cases (2026-11-03), as regressions.
IDENTITY = {"schema": model.BUDGET_SCHEMAS[profile2.SCHEMA], "target": profile2.TARGETS[1], "inputs": ["x"],
            "outputs": [["input", "x"]], "grammar": [["addi", "a0", "a0", 0]], "max_instructions": 1,
            "objective": "instructions"}
EMPTY = targets.encode_program(IDENTITY["target"], [], limits=profile_model.limits(IDENTITY))
CHECK = verify2.check


def unsettled(problem, code, timeout_ms=1000):
    """The real checker, except that the empty program, which is equivalent, comes back inconclusive."""
    result = CHECK(problem, code, timeout_ms)
    return dict(result, status="inconclusive", reason="InjectedSolverUnknown") if code == EMPTY else result


def unsettled_method(*args, **kwargs):
    with patch.object(verify2, "check", unsettled):
        portfolio._method(*args, **kwargs)


class ReviewRegressions(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="zeno-review-regressions-")
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)

    def opened(self, problem, name, incumbent):
        (self.root / f"{name}.json").write_bytes(model.canonical(problem))
        session.open_session(self.root / f"{name}.json", self.root / name)
        verdict = portfolio._submit(self.root / name, incumbent.hex(), "test/1", "incumbent", 10_000)
        self.assertEqual(verdict["status"], "equivalent")
        return self.root / name

    def test_a_budget_program_longer_than_16_is_not_filtered_out(self):
        problem = {"schema": model.BUDGET_SCHEMAS[profile2.SCHEMA], "target": profile2.TARGETS[1], "inputs": ["x"],
                   "outputs": [["add", X, ["const", "17"]]], "grammar": [["addi", "a0", "a0", 1], ["nop"]],
                   "max_instructions": 18, "objective": "instructions"}
        padded = targets.encode_program(problem["target"], [problem["grammar"][0]] * 17 + [["nop"]],
                                        model.limits(problem))
        result = session.search(self.opened(problem, "search", padded), 1_000_000, 10_000, 60_000, 10_000)
        self.assertEqual((result["cost"]["instructions"], result["complete"]), (17, True), result)
        result = portfolio.portfolio(self.opened(problem, "portfolio", padded), 60_000, 10_000)
        self.assertEqual(result["best_cost"]["instructions"], 17, result)

    def test_an_inconclusive_cheaper_check_blocks_every_minimality_claim(self):
        padded = targets.encode_program(IDENTITY["target"], IDENTITY["grammar"], limits=profile_model.limits(IDENTITY))
        with patch.object(verify2, "check", unsettled):
            result = session.search(self.opened(IDENTITY, "search", padded), 10_000, 1000, 5000, 1000)
        self.assertEqual((result["unresolved_checks"], result["complete"]), (1, False), result)
        with patch.object(verify2, "check", unsettled), patch.object(portfolio, "WORKER", "test_machine_code_index:unsettled_method"):
            result = portfolio.portfolio(self.opened(IDENTITY, "portfolio", padded), 10_000, 1000)
        self.assertFalse(result["nothing_cheaper"], result)

    def test_a_realize_record_with_skipped_lengths_is_partial(self):
        record = realize.realize(IDENTITY, None, 10_000, deadline_ms=60_000, rules=True, skip=[0])
        self.assertNotEqual(record["status"], "unrealizable")
        self.assertIn(record["status"], ("partial", "realizable"))

    def test_an_index_hit_outside_the_query_palette_says_so(self):
        problem = dict(library_problem("abs-x86"), grammar=[], max_instructions=0)
        found = index.lookup(problem, [KERNELS], 10_000)
        self.assertEqual(found["status"], "specification-only")
        self.assertEqual([(h["name"], h["in_palette"]) for h in found["hits"]], [("abs-x86", False)])
        hit = found["hits"][0]
        self.assertEqual((hit["specification_verdict"]["status"], hit["query_verdict"]["status"],
                          hit["query_verdict"]["max_instructions"]), ("equivalent", "refused", 0))

    def test_an_unresolved_query_check_is_not_called_out_of_scope(self):
        variant = dict(library_problem("abs-x86"),
                       outputs=[["ite", ["sle", ["const", "0"], X], X, ["sub", ["const", "0"], X]]])
        calls, real = [], verify2.check

        def second_unknown(problem, code, timeout_ms=1000):
            calls.append(1)
            result = real(problem, code, timeout_ms)
            return dict(result, status="inconclusive") if len(calls) == 2 else result
        with patch.object(verify2, "check", second_unknown):
            found = index.lookup(variant, [KERNELS], 10_000)
        self.assertEqual((found["status"], found["hits"][0]["query_verdict"]["status"]),
                         ("query-unresolved", "inconclusive"))

    def test_a_failing_concrete_evaluator_refutes_nothing(self):
        # Every concrete run fails: the filter must leave the candidates to the checker, not drop them.
        def broken(*args, **kwargs):
            raise ValueError("InternalConcreteOpcode")
        (self.root / "p.json").write_bytes(model.canonical(IDENTITY))
        session.open_session(self.root / "p.json", self.root / "p")
        with patch.object(verify2, "run_decoded", broken):
            result = session.search(self.root / "p", 10_000, 1000, 30_000, 10_000)
        self.assertEqual((result["cost"]["instructions"], result["complete"]), (0, True), result)

class CommandLine(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="zeno-index-cli-")
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)

    def run_main(self, argv):
        with redirect_stdout(io.StringIO()) as out:
            code = main(argv)
        return code, json.loads(out.getvalue())

    def test_index_and_portfolio_commands(self):
        variant = dict(library_problem("abs-x86"),
                       outputs=[["ite", ["sle", ["const", "0"], X], X, ["sub", ["const", "0"], X]]])
        (self.root / "variant.json").write_text(json.dumps(variant))
        code, result = self.run_main(["index", "--problem", str(self.root / "variant.json"), "--dir", str(KERNELS),
                                      "--solver-ms", "10000"])
        self.assertEqual((code, result["status"], [h["name"] for h in result["hits"]]), (0, "in-palette", ["abs-x86"]))
        (self.root / "adder.json").write_bytes(model.canonical(adder_problem()))
        session.open_session(self.root / "adder.json", self.root / "session")
        code, result = self.run_main(["portfolio", "--session", str(self.root / "session"), "--deadline-ms", "120000",
                                      "--solver-ms", "10000", "--proof-out", str(self.root / "proof.json")])
        self.assertEqual((code, result["best_cost"]["instructions"], result["nothing_cheaper"]), (0, 3, True))
        code, result = self.run_main(["portfolio-replay", "--problem", str(self.root / "adder.json"), "--proof",
                                      str(self.root / "proof.json"), "--deadline-ms", "120000"])
        self.assertEqual((code, result["status"]), (0, "replayed"), result)
        code, result = self.run_main(["portfolio", "--session", str(self.root / "session"), "--deadline-ms", "0"])
        self.assertEqual((code, result["status"]), (65, "refused"))

def rare_problem():
    # None of the default seeds is this word; the lone palette form agrees until the checker finds it.
    rare = ["const", "2305843009213693989"]
    return {"schema": profile2.SCHEMA, "target": X86, "inputs": ["x"],
            "outputs": [["ite", ["eq", X, rare], ["const", "0"], X]],
            "grammar": [["mov", "rax", "rdi"]], "max_instructions": 1, "objective": "instructions"}


class SharedExamples(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="zeno-shared-examples-")
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.problem = rare_problem()
        self.path = self.root / "examples.json"

    def test_store_checks_entry_shape_but_not_outputs_and_is_bounded(self):
        code = targets.encode_program(X86, self.problem["grammar"], P2_LIMITS)
        verdict = verify2.check(self.problem, code, 2000)
        self.assertEqual(verdict["status"], "counterexample")
        example = realize._example_json(session._witness(self.problem, verdict))
        session.remember_example(self.path, self.problem, example)
        self.assertEqual(session.example_states(self.path, dict(self.problem, outputs=[X])),
                         [realize._example(example)])
        self.assertEqual(session.example_states(self.path, TINY_RV), [])
        renamed = dict(self.problem, inputs=["y"], outputs=[["input", "y"]])
        self.assertEqual(session.example_states(self.path, renamed), [])
        for change in ({"arguments": []}, {"arguments": [str(1 << 64)]}, {"initial_registers": {"rdi": "0"}},
                       {"initial_flags": {"not_a_flag": 1}}):
            with self.assertRaises(ValueError):
                session.remember_example(self.path, self.problem, dict(example, **change))
        for value in range(session.RETAINED_COUNTEREXAMPLES + 1):
            session.remember_example(self.path, self.problem, dict(example, arguments=[str(value)]))
        retained = session.example_states(self.path, self.problem)
        self.assertEqual(len(retained), session.RETAINED_COUNTEREXAMPLES)
        self.assertEqual(retained[-1][0], (session.RETAINED_COUNTEREXAMPLES,))
        self.assertLessEqual(self.path.stat().st_size, session.EXAMPLE_BYTES)

    def test_realize_uses_the_saved_counterexample_and_replay_needs_no_store(self):
        self.assertIsNone(exhaustive_minimum(self.problem))
        before = realize.realize(self.problem, timeout_ms=2000, example_path=self.path)
        after = realize.realize(self.problem, timeout_ms=2000, example_path=self.path)
        self.assertEqual((before["status"], after["status"]), ("unrealizable", "unrealizable"))
        rounds = lambda r: sum(e["rounds"] for e in r["lengths"])
        self.assertLess(rounds(after), rounds(before))
        saved = json.loads(self.path.read_text())
        saved["states"][0]["example"]["initial_registers"] = {"rdi": "0"}
        self.path.write_text(json.dumps(saved))
        with patch.object(realize, "query", wraps=realize.query) as query:
            with self.assertRaisesRegex(ValueError, "admissible entry state"):
                realize.realize(self.problem, example_path=self.path)
            self.assertEqual(query.call_count, 0)
        with patch.object(session, "example_states", side_effect=AssertionError("replay read a store")):
            self.assertEqual(realize.replay(self.problem, after, 2000)["status"], "replayed")
        print(json.dumps({"control": "realize-shared-example", "rounds_before": rounds(before),
                          "rounds_after": rounds(after), "invalid_scratch": "refused-before-query"}))

    def test_sessions_record_and_transfer_examples_across_output_expressions(self):
        (self.root / "p.json").write_bytes(model.canonical(self.problem))
        first = self.root / "first"
        session.open_session(self.root / "p.json", first)
        code = targets.encode_program(X86, self.problem["grammar"], P2_LIMITS)
        self.assertEqual(portfolio._submit(first, code.hex(), "test/1", "a genuine witness", 2000)["status"],
                         "counterexample")
        changed = dict(self.problem, outputs=[["not", X]])
        (self.root / "other.json").write_bytes(model.canonical(changed))
        second = self.root / "second"
        with redirect_stdout(io.StringIO()) as printed:
            status = main(["open", "--problem", str(self.root / "other.json"), "--session", str(second),
                           "--examples-from", str(first / "examples.json")])
        self.assertEqual(status, 0, printed.getvalue())
        self.assertTrue(session.example_states(second / "examples.json", changed))
        problem, _, events = session._load(second)
        seeds, states = session._filters(second, problem, events)
        self.assertGreater(len(states), len(seeds))

    def test_state_search_uses_a_saved_witness(self):
        from machine_code import statesearch
        problem = library_problem("reverse-byte-bits-x86")
        before = statesearch.search(problem, 54, 2000, 15000, 250000, example_path=self.path)
        after = statesearch.search(problem, 54, 2000, 15000, 250000, example_path=self.path)
        self.assertEqual((before["status"], after["status"]), ("unrealizable", "unrealizable"))
        self.assertEqual((before["rounds"], after["rounds"]), (2, 1))
        with patch.object(session, "example_states", side_effect=AssertionError("replay read a store")):
            self.assertEqual(statesearch.replay(problem, after, 15000)["status"], "replayed")
        print(json.dumps({"control": "state-shared-example", "rounds_before": 2, "rounds_after": 1}))

    def test_the_real_race_reports_examples_through_its_session(self):
        from types import SimpleNamespace
        (self.root / "p.json").write_bytes(model.canonical(self.problem))
        directory = self.root / "session"
        session.open_session(self.root / "p.json", directory)
        with patch.object(portfolio, "METHODS", ("realize",)):
            result = portfolio.portfolio(directory, 30000, 2000, share_examples=True)
        self.assertEqual(result["stages"][-1]["outcomes"]["realize"]["status"], "partial", result)
        self.assertTrue(realize.covered(self.problem, result["realize_records"], 2))
        states = session.example_states(directory / "examples.json", self.problem)
        self.assertTrue(states)
        records = []
        portfolio._statesearch(self.problem, 10000, 2000, directory, lambda kind, r: records.append(r),
                                SimpleNamespace(value=2), SimpleNamespace(is_set=lambda: False),
                                example_path=directory / "examples.json")
        self.assertEqual((records[0]["status"], records[0]["rounds"]), ("unrealizable", 1))
        self.assertTrue(any(realize._example_json(w) in records[0]["examples"] for w in states))
        print(json.dumps({"control": "race-session-example-delivery", "examples": len(states),
                          "consumer_rounds": records[0]["rounds"]}))


class CheckedRewrites(unittest.TestCase):
    def setUp(self):
        from machine_code import rewrites
        self.rewrites = rewrites
        self.temporary = tempfile.TemporaryDirectory(prefix="zeno-rewrites-")
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.problem = {"schema": profile2.SCHEMA, "target": X86, "inputs": ["x"], "outputs": [X],
                        "grammar": [["mov", "rax", "rdi"]], "max_instructions": 2, "objective": "bytes"}
        self.long = targets.encode_program(X86, self.problem["grammar"] * 2, P2_LIMITS)
        self.short = targets.encode_program(X86, self.problem["grammar"], P2_LIMITS)

    def opened(self, name, code=None, problem=None):
        problem = problem or self.problem
        path, directory = self.root / (name + ".json"), self.root / name
        path.write_bytes(model.canonical(problem))
        session.open_session(path, directory)
        result = portfolio._submit(directory, (code or self.long).hex(), "test/1", "rewrite donor", 2000)
        self.assertEqual(result["status"], "equivalent", result)
        return directory

    def rule(self):
        rule = self.rewrites.prove(X86, self.long, self.short, "bytes", 2000)
        self.assertIsNotNone(rule)
        return rule

    def test_production_command_finds_a_cheaper_checked_program_and_replays(self):
        directory = self.opened("redundant-copy-x86")
        with redirect_stdout(io.StringIO()) as printed:
            status = main(["rewrite", "--session", str(directory), "--solver-ms", "2000", "--deadline-ms", "15000"])
        result = json.loads(printed.getvalue())
        self.assertEqual((status, result["status"], result["before"]["bytes"], result["after"]["bytes"]),
                         (0, "improved", 7, 4), result)
        self.assertEqual(result["after"], exhaustive_minimum(self.problem))
        store = json.loads((directory / "rewrites.json").read_text())
        self.assertTrue(store["rules"])
        self.assertLessEqual(len(store["rules"]), self.rewrites.LIMIT)
        self.assertLessEqual((directory / "rewrites.json").stat().st_size, self.rewrites.STORE_BYTES)
        self.assertEqual(self.rewrites.replay(store, 2000)["status"], "replayed")
        self.assertEqual(session.resume(directory, 2000)["status"], "replayed")
        with redirect_stdout(io.StringIO()) as printed:
            status = main(["rewrite", "--replay", str(directory / "rewrites.json")])
        self.assertEqual((status, json.loads(printed.getvalue())["status"]), (0, "replayed"))
        print(json.dumps({"control": "checked-rewrite", "bytes_before": 7, "bytes_after": 4,
                          "proposals": result["proposals"], "rule_replay": "replayed"}))

    def test_altered_proof_fails_before_proposing_and_unknown_is_not_accepted(self):
        import z3
        directory, rule = self.opened("altered"), self.rule()
        bad = json.loads(json.dumps(rule))
        bad["proof"]["query_sha256"] = "0" * 64
        self.assertEqual(self.rewrites.replay(bad, 2000)["status"], "failed")
        (directory / "rewrites.json").write_bytes(model.canonical({"schema": self.rewrites.STORE, "rules": [bad]}))
        with patch.object(self.rewrites, "proposals", side_effect=AssertionError("altered rule reached proposals")):
            self.assertEqual(self.rewrites.improve(directory)["status"], "failed")
        self.assertEqual(len(session._load(directory)[2]), 1)
        with patch.object(z3.Solver, "check", return_value=z3.unknown):
            self.assertIsNone(self.rewrites.prove(X86, self.long, self.short, "bytes", 2000))
            self.assertEqual(self.rewrites.replay(rule, 2000)["status"], "inconclusive")
            self.assertEqual(self.rewrites.replay(bad, 2000)["status"], "failed")
        incomplete = dict(rule)
        del incomplete["proof"]
        self.assertEqual(self.rewrites.replay(incomplete)["status"], "failed")
        print(json.dumps({"control": "altered-rule-proof", "replay": "failed", "new_program_events": 0}))

    def test_rule_equivalence_observes_all_registers_and_flags_and_their_definedness(self):
        enc = lambda forms: targets.encode_program(X86, forms, P2_LIMITS)
        # The same RAX result is insufficient: the old sequence also changes RCX.
        changed_register = rewrites.check_sequences(X86, enc([["mov", "rax", "rdi"], ["mov", "rcx", "rdi"]]),
                                                 self.short, 2000)
        # Both produce zero, but only XOR sets flags.
        changed_flags = rewrites.check_sequences(X86, enc([["xor", "rax", "rax"]]), enc([["mov", "rax", 0]]), 2000)
        # IMUL by one leaves the registers unchanged, but makes ZF and SF undefined.
        changed_definedness = rewrites.check_sequences(X86, enc([["mov", "rcx", 1], ["imul", "rax", "rcx"]]),
                                                    enc([["mov", "rcx", 1]]), 2000)
        bad_read = rewrites.check_sequences(X86, enc([["imul", "rax", "rdi"], ["cmove", "rax", "rdi"]]),
                                        self.short, 2000)
        self.assertEqual([r["status"] for r in (changed_register, changed_flags, changed_definedness, bad_read)],
                         ["counterexample", "counterexample", "counterexample", "refused"])
        target = profile2.TARGETS[1]
        before = targets.encode_program(target, [["xori", "a0", "a0", -1]] * 2, P2_LIMITS)
        after = targets.encode_program(target, [], P2_LIMITS)
        rule = self.rewrites.prove(target, before, after, "instructions", 2000)
        self.assertIsNotNone(rule)
        self.assertEqual(self.rewrites.replay(rule, 2000)["status"], "replayed")

    def test_match_checks_flag_precondition(self):
        import time
        forms = [["imul", "rcx", "rdi"], *self.problem["grammar"] * 2]
        problem = dict(self.problem, grammar=forms[:2], max_instructions=3)
        proposed = list(self.rewrites.proposals(problem, targets.encode_program(X86, forms, P2_LIMITS), [self.rule()],
                                                time.monotonic() + 10))
        self.assertEqual(proposed, [])

    def test_a_planted_wrong_rewrite_still_goes_to_the_program_checker(self):
        problem = dict(self.problem, grammar=self.problem["grammar"] + [["xor", "rax", "rax"]])
        directory, rule = self.opened("wrong-proposal", problem=problem), self.rule()
        (directory / "rewrites.json").write_bytes(model.canonical({"schema": self.rewrites.STORE, "rules": [rule]}))
        wrong = targets.encode_program(X86, [["xor", "rax", "rax"]], P2_LIMITS)
        with patch.object(self.rewrites, "proposals", lambda *args: iter([(wrong, 0)])):
            result = self.rewrites.improve(directory, timeout_ms=2000)
        self.assertEqual((result["status"], result["after"]["bytes"]), ("no-improvement", 7), result)
        self.assertEqual([p["status"] for p in result["proposals"]], ["counterexample"])
        self.assertEqual(session.resume(directory, 2000)["code_hex"], self.long.hex())
        print(json.dumps({"control": "wrong-rewrite-proposer", "checker": "counterexample", "incumbent_bytes": 7}))

    def test_mining_reads_library_and_other_session_donors(self):
        library = self.root / "kernels"
        library.mkdir()
        # The incumbent has no repeated copy. The useful (unrelated) rule must come from a donor.
        problem = dict(self.problem, grammar=self.problem["grammar"] + [["mov", "rcx", "rdi"]], max_instructions=3)
        donor_code = targets.encode_program(X86, [problem["grammar"][0], problem["grammar"][1], problem["grammar"][1]], P2_LIMITS)
        (library / "redundant.json").write_bytes(model.canonical({"schema": index.KERNEL_SCHEMA, "name": "redundant",
            "problem": problem, "code_hex": donor_code.hex()}))
        donor = self.opened("donor", donor_code, problem)
        for name, libraries, sessions in (("library-target", [library], []), ("session-target", [], [donor])):
            directory = self.opened(name, self.short, problem)
            result = self.rewrites.improve(directory, libraries, sessions, 2000, 15000)
            self.assertGreater(result["mined"], 0, result)
            self.assertEqual(result["status"], "no-improvement")
            self.assertTrue(any(r["status"] == "equivalent" and "session event" not in r["origin"]
                                for r in result["source_checks"]))
            self.assertEqual(self.rewrites.replay(json.loads((directory / "rewrites.json").read_text()), 2000)["status"],
                             "replayed")

    def test_portfolio_rewrites_and_shares_examples_only_when_asked(self):
        directory = self.opened("default")
        result = portfolio.portfolio(directory, 15000, 2000)
        self.assertFalse(any(stage["stage"] == "rewrite" for stage in result["stages"]), result)
        self.assertFalse((directory / "examples.json").exists())

    def test_portfolio_runs_checked_rewrites_on_its_incumbent(self):
        directory = self.opened("portfolio")
        result = portfolio.portfolio(directory, 15000, 2000, rewrite=True)
        rewrite = next(s for s in result["stages"] if s["stage"] == "rewrite")
        self.assertEqual((rewrite["status"], rewrite["after"]["bytes"]), ("improved", 4), result)
        self.assertEqual(result["best_cost"], exhaustive_minimum(self.problem))
        self.assertTrue(result["nothing_cheaper"])
        self.assertEqual(portfolio.replay_proof(self.problem, result["proof"], 2000, 15000)["status"], "replayed")


if __name__ == "__main__":
    unittest.main()
