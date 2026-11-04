"""Budget profiles: profiles 1-3 without a fixed instruction count, bounded by a solver budget and hard bounds.

Each control states its normal result; tools/machine_qualification/controls.py plants the defects named in the
comments and requires these controls to detect them. The second-solver overrun control and the cvc5 clamp for budget
problems are in test_machine_code_second_solver.py, which runs on the pinned cvc5.
"""

from contextlib import redirect_stdout
import io
import json
import os
from pathlib import Path
import re
import tempfile
import unittest
from unittest import mock

from machine_code import model as profile_model
from machine_code import library, model, profile2, profile3, realize, session, targets, verify, verify2, verify3
from machine_code.run import main

ROOT = Path(__file__).resolve().parents[1]
BUDGET = ROOT / "test-data/machine-code/budget"
H = model.BUDGET_MAX_BODY_INSTRUCTIONS
X, Y = ["input", "x"], ["input", "y"]
# One hour: above every removed solver ceiling (5 s, 60 s, 300 s). Solver time has no ceiling (model.positive).
ABOVE_OLD_CEILINGS = 3_600_000
DIGIT = re.compile(r"[0-9]")


def const(value):
    return ["const", str(value % (1 << 64))]


def kernel(base, target, count, wrong=False):
    """A `count`-instruction kernel that adds y to an accumulator, and its profile 1-3 problem (`base` schema).

    With `wrong`, one addition becomes a subtraction: a planted wrong kernel of the same length.
    """
    x86 = target.startswith("x86_64")
    if base == profile3.SCHEMA:
        accumulator, region = ("rax", "rdi") if x86 else ("t0", "a0")
        step = ["add", "rax", "rsi"] if x86 else ["add", "t0", "t0", "a1"]
        body = [step] * (count - 2)
        program = [["load", accumulator, region, 0], *body, ["store", region, 0, accumulator]]
        adds = count - 2
        problem = {"schema": base, "target": target, "inputs": ["y"],
                   "regions": [{"name": "s", "base": region, "words": 1, "access": "read-write"}], "outputs": [],
                   "memory": {"s": [["add", ["initial", "s", 0], ["mul", Y, const(adds)]]]}}
    else:
        if x86:
            step = ["add", "rax", "rsi"]
            program, adds = [["mov", "rax", "rdi"]] + [step] * (count - 1), count - 1
        else:
            step = ["add", "a0", "a0", "a1"]
            program, adds = [step] * count, count
        expression = ["add", X, ["mul", Y, const(adds)]]
        problem = ({"schema": base, "target": target, "inputs": ["x", "y"], "expression": expression}
                   if base == model.SCHEMA else
                   {"schema": base, "target": target, "inputs": ["x", "y"], "outputs": [expression]})
    if wrong:
        index = next(k for k, form in enumerate(program) if form == step)
        program[index] = ["sub", *step[1:]]
    palette = []
    for form in program:
        if form not in palette:
            palette.append(form)
    problem.update(grammar=palette, max_instructions=min(count, model.MAX_BODY_INSTRUCTIONS), objective="bytes")
    return problem, program


def budget(problem, count):
    return dict(problem, schema=model.BUDGET_SCHEMAS[problem["schema"]], max_instructions=count)


def mixed(target, count, planted=False):
    """A `count`-instruction budget profile-2 kernel over two accumulators mixing ALU forms and shifts.

    The specification is written alongside, one term per instruction, so its depth is about half the length. With
    `planted`, the last XOR becomes an OR in the bytes but not in the specification: late, so the shifts that follow
    it cannot discard the difference.
    """
    x86 = target == profile2.TARGETS[0]
    first, second = ("rax", "rcx") if x86 else ("t0", "t1")
    sources = ("rsi", "rdi") if x86 else ("a1", "a0")
    leaves = {sources[0]: Y, sources[1]: X}
    program = ([["mov", first, "rdi"], ["mov", second, "rsi"]] if x86
               else [["addi", first, "a0", 0], ["addi", second, "a1", 0]])
    state = {first: X, second: Y}
    operations = ("add", "xor", "sub", "or", "and", "shl", "shr")
    for k in range(count - 3):
        accumulator, operation = (first, second)[k % 2], operations[k % len(operations)]
        if operation in ("shl", "shr"):
            amount = 1 + k % 13
            program.append([operation, accumulator, amount] if x86
                           else ["slli" if operation == "shl" else "srli", accumulator, accumulator, amount])
            state[accumulator] = ["shl" if operation == "shl" else "lshr", state[accumulator], amount]
            continue
        source = sources[k % 3 == 0]
        program.append([operation, accumulator, source] if x86 else [operation, accumulator, accumulator, source])
        state[accumulator] = [operation, state[accumulator], leaves[source]]
    if planted:
        last = max(k for k, form in enumerate(program) if form[0] == "xor")
        program[last] = ["or", *program[last][1:]]
    program.append(["add", first, second] if x86 else ["add", "a0", first, second])
    output = ["add", state[first], state[second]]
    palette = []
    for form in program:
        if form not in palette:
            palette.append(form)
    return ({"schema": profile2.BUDGET_SCHEMA, "target": target, "inputs": ["x", "y"], "outputs": [output],
             "grammar": palette, "max_instructions": count, "objective": "bytes"}, program)


PROFILES = ((model.SCHEMA, model.TARGETS), (profile2.SCHEMA, profile2.TARGETS), (profile3.SCHEMA, profile3.TARGETS))
# The fill control replaces session.MAX_SESSION_BYTES (8 MiB, about 120 events at the bound) with room for this many
# of its events plus one more proposal and code; the session module reads its limit at call time. With room for four,
# reserving the receipt and ledger line admits three events, and a room check without that reserve admits a fifth,
# which takes the session past its limit.
FILL_EVENTS = 4
# Leaves in the specification of the oversized library control: with its 1,024-entry palette the problem file is
# about 48 KB, within the 64 KiB JSON bound, and the library entry, which adds the code as hex, is past it.
OVERSIZED_LEAVES = 256


def longest_x86(count, leaves=1):
    """A budget profile-1 x86 kernel of `count` MOVABS instructions, the longest admitted encoding (10 bytes).

    Instruction k loads its own constant, so the palette has one entry per instruction. The specification is the
    last constant written as a balanced sum of `leaves` distinct constants: with the defaults the problem is small;
    with more leaves it is as large as the oversized-entry control needs.
    """
    program = [["imm", "rax", str(model.MASK - k)] for k in range(count)]
    terms = [(model.MASK - 7 * k) & model.MASK for k in range(1, leaves)]
    terms.append((model.MASK - (count - 1) - sum(terms)) & model.MASK)

    def tree(values):
        middle = len(values) // 2
        return const(values[0]) if len(values) == 1 else ["add", tree(values[:middle]), tree(values[middle:])]
    problem = {"schema": model.BUDGET_SCHEMAS[model.SCHEMA], "target": model.TARGETS[0], "inputs": ["x", "y"],
               "expression": tree(terms), "grammar": program, "max_instructions": count, "objective": "bytes"}
    return problem, targets.encode_program(model.TARGETS[0], program, model.BUDGET_LIMITS)


def emitted(work, problem, code, timeout_ms=60_000):
    """Open a session in `work`, submit `code` once, and emit it to `work/artifact`."""
    work.mkdir()
    (work / "problem.json").write_bytes(model.canonical(problem))
    (work / "proposal.json").write_bytes(model.canonical({
        "schema": "zeno-fcis/machine-proposal/1", "code_hex": code.hex(),
        "provenance": {"kind": "human", "name": "budget-test", "note": "budget-profile session control"}}))
    session.open_session(work / "problem.json", work / "session")
    if session.submit(work / "session", work / "proposal.json", timeout_ms)["status"] != "equivalent":
        raise AssertionError("the control kernel did not check as equivalent")
    if session.emit(work / "session", work / "artifact", timeout_ms)["status"] != "emitted":
        raise AssertionError("the control kernel was not emitted")
    return work / "artifact"


def fixture(name):
    value = json.loads((BUDGET / f"{name}.json").read_text())
    return value["problem"], bytes.fromhex(value["code_hex"])


class Tables(unittest.TestCase):
    def test_each_base_profile_has_one_budget_version_with_both_copies_of_the_limits_equal(self):
        self.assertEqual(set(model.BUDGET_SCHEMAS), {model.SCHEMA, profile2.SCHEMA, profile3.SCHEMA})
        self.assertEqual(tuple(model.BUDGET_SCHEMAS.values()), verify.BUDGET_SCHEMAS)
        self.assertEqual((profile2.BUDGET_SCHEMA, profile3.BUDGET_SCHEMA),
                         (model.BUDGET_SCHEMAS[profile2.SCHEMA], model.BUDGET_SCHEMAS[profile3.SCHEMA]))
        self.assertEqual((verify.MAX_BODY_INSTRUCTIONS, verify.MAX_CODE_BYTES),
                         (model.MAX_BODY_INSTRUCTIONS, model.MAX_CODE_BYTES))
        self.assertEqual((verify.BUDGET_MAX_BODY_INSTRUCTIONS, verify.BUDGET_MAX_CODE_BYTES),
                         (model.BUDGET_MAX_BODY_INSTRUCTIONS, model.BUDGET_MAX_CODE_BYTES))
        self.assertEqual((verify.BUDGET.body_instructions, verify.BUDGET.code_bytes),
                         (model.BUDGET_LIMITS.body_instructions, model.BUDGET_LIMITS.code_bytes))
        for schema in model.BUDGET_SCHEMAS.values():
            self.assertIs(verify.limits_for(schema), verify.BUDGET)
            self.assertIs(model.limits(schema), model.BUDGET_LIMITS)
        for schema in (*model.BUDGET_SCHEMAS, "zeno-fcis/machine-problem/9-budget", None):
            self.assertIs(verify.limits_for(schema), verify.BOUNDED)
            self.assertIs(model.limits(schema), model.BOUNDED_LIMITS)

    def test_the_byte_bound_admits_every_kernel_at_the_instruction_bound(self):
        longest = max(len(targets.encode_instruction(t, ["imm", "rax", "18446744073709551615"]))
                      for t in (model.TARGETS[0], profile2.TARGETS[0]))
        self.assertLessEqual(H * longest + len(bytes.fromhex("67800000")), model.BUDGET_MAX_CODE_BYTES)


class SeventeenInstructions(unittest.TestCase):
    def test_a_17_instruction_kernel_is_refused_under_profiles_1_to_3_and_checked_under_their_budget_versions(self):
        # Planted (controls): budget schemas given the profiles 1-3 decoder limits, so the budget check refuses too.
        for base, names in PROFILES:
            for target in names:
                with self.subTest(target=target):
                    problem, program = kernel(base, target, 17)
                    code = targets.encode_program(target, program, model.BUDGET_LIMITS)
                    checker = session._checker(problem)
                    old = checker.check(problem, code, 10_000)
                    self.assertEqual(old, {"status": "refused", "reason": "TooManyBodyInstructions"})
                    with self.assertRaisesRegex(ValueError, "^TooManyBodyInstructions$"):
                        checker.decode(target, code, checker.limits_for(problem["schema"]))
                    new = budget(problem, 17)
                    result = checker.check(new, code, 10_000)
                    self.assertEqual(result["status"], "equivalent", result)
                    self.assertEqual(result["cost"], {"bytes": len(code), "instructions": 17})
                    self.assertEqual(result["scope"]["profile"], new["schema"])
                    declared, wrong = kernel(base, target, 17, wrong=True)
                    planted = checker.check(dict(new, grammar=declared["grammar"]),
                                            targets.encode_program(target, wrong, model.BUDGET_LIMITS), 10_000)
                    self.assertEqual((planted["status"], planted["reason"]), ("counterexample", "Full64Mismatch"))

    def test_a_profiles_1_to_3_check_keeps_its_exact_result(self):
        # Planted (controls): profiles 1-3 given the budget decoder limits, so the 17-instruction refusal changes.
        for base, names in PROFILES:
            for target in names:
                with self.subTest(target=target):
                    problem, program = kernel(base, target, 16)
                    code = targets.encode_program(target, program, limits=profile_model.BOUNDED_LIMITS)
                    result = session._checker(problem).check(problem, code, 10_000)
                    self.assertEqual(result["status"], "equivalent")
                    self.assertNotIn("profile", result["scope"], "profiles 1-3 receipts keep their exact fields")
                    longer, program = kernel(base, target, 17)
                    code = targets.encode_program(target, program, model.BUDGET_LIMITS)
                    self.assertEqual(session._checker(longer).check(longer, code, 10_000),
                                     {"status": "refused", "reason": "TooManyBodyInstructions"})


class HardBounds(unittest.TestCase):
    def test_a_kernel_above_the_hard_bound_is_refused_and_one_at_it_is_checked(self):
        # Planted (controls): the decoder's budget bound admits one more instruction.
        for base, names in PROFILES:
            for target in names:
                with self.subTest(target=target):
                    problem, program = kernel(base, target, H)
                    problem = budget(problem, H)
                    checker = session._checker(problem)
                    code = targets.encode_program(target, program, model.BUDGET_LIMITS)
                    result = checker.check(problem, code, 60_000)
                    self.assertEqual(result["status"], "equivalent", result)
                    self.assertEqual(result["cost"]["instructions"], H)
                    step = program[-2] if base == profile3.SCHEMA else program[-1]
                    over = code[:-len(targets.encode_program(target, [], limits=profile_model.BOUNDED_LIMITS))] + targets.encode_program(
                        target, [step], model.BUDGET_LIMITS)
                    self.assertEqual(checker.check(problem, over, 60_000),
                                     {"status": "refused", "reason": "TooManyBodyInstructions"})
                    with self.assertRaisesRegex(ValueError, "^TooManyBodyInstructions$"):
                        checker.decode(target, over, verify.BUDGET)
                    with self.assertRaisesRegex(ValueError, "body-instruction bound"):
                        targets.encode_program(target, program + [step], model.BUDGET_LIMITS)
                    with self.assertRaisesRegex(ValueError, "body-instruction bound"):
                        session._validated(dict(problem, max_instructions=H + 1))
                    nop = b"\x90" if target.startswith("x86_64") else bytes.fromhex("13000000")
                    padded = nop * (model.BUDGET_MAX_CODE_BYTES // len(nop)) + targets.encode_program(target, [], limits=profile_model.BOUNDED_LIMITS)
                    self.assertEqual(checker.check(problem, padded, 60_000),
                                     {"status": "refused", "reason": "CodeBytesOutsideProfileBound"})

    def test_a_long_mixed_kernel_checks_and_its_planted_twin_is_a_counterexample(self):
        for target in profile2.TARGETS:
            with self.subTest(target=target):
                problem, program = mixed(target, 400)
                code = targets.encode_program(target, program, model.BUDGET_LIMITS)
                self.assertEqual(verify2.check(problem, code, 60_000)["status"], "equivalent")
                declared, planted = mixed(target, 400, planted=True)
                result = verify2.check(declared, targets.encode_program(target, planted, model.BUDGET_LIMITS), 60_000)
                self.assertEqual((result["status"], result["reason"]), ("counterexample", "Full64Mismatch"))

    def test_decoder_limits_come_only_from_the_registered_pair(self):
        loose = verify.Limits(10 ** 6, 10 ** 7, "Loose")
        pairs = ((verify, model.TARGETS[1]), (verify2, profile2.TARGETS[1]), (verify3, profile3.TARGETS[1]))
        for checker, target in pairs:
            with self.subTest(target=target), self.assertRaisesRegex(ValueError, "^UnregisteredDecoderLimits$"):
                checker.decode(target, bytes.fromhex("67800000"), loose)


class SolverBudget(unittest.TestCase):
    def test_a_solver_budget_overrun_is_inconclusive_never_a_pass(self):
        # Planted (controls): the profile-2 checker reads an unknown answer as equivalence.
        problem, code = fixture("overrun-mul-x86")
        result = verify2.check(problem, code, 200)
        self.assertEqual(result["status"], "inconclusive", result)
        self.assertTrue(result["reason"].startswith("SolverUnknown:"), result["reason"])

    def test_any_positive_solver_time_is_accepted_and_zero_is_refused(self):
        # Planted (controls): the positivity check is dropped, so a zero time runs instead of refusing.
        for base, names in PROFILES:
            problem, program = kernel(base, names[0], 17)
            problem, code = budget(problem, 17), targets.encode_program(names[0], program, model.BUDGET_LIMITS)
            checker = session._checker(problem)
            with self.subTest(base=base):
                self.assertEqual(checker.check(problem, code, ABOVE_OLD_CEILINGS)["status"], "equivalent")
                self.assertEqual(checker.check(problem, code, 0),
                                 {"status": "refused", "reason": "TimeoutMustBePositive"})

class SearchLimit(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="zeno-machine-budget-")
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)

    def opened(self, problem, name="session"):
        path = self.root / f"{name}.json"
        path.write_bytes(model.canonical(problem))
        session.open_session(path, self.root / name)
        return self.root / name

    def test_search_and_realize_have_no_length_or_palette_cap(self):
        problem, _ = kernel(profile2.SCHEMA, profile2.TARGETS[1], 17)
        longer = budget(problem, model.MAX_BODY_INSTRUCTIONS + 1)
        directory = self.opened(longer)
        quick = {"max_candidates": 4, "max_checks": 1, "deadline_ms": 200, "timeout_ms": 100}
        for call in (lambda: session.search(directory, **quick), lambda: session.split_search(directory, **quick),
                     lambda: realize.realize(longer, 0, timeout_ms=100, deadline_ms=200)):
            self.assertIn(call()["status"], ("no-checked-candidate", "checked-candidate", "not-applicable",
                                             "realizable", "unrealizable", "inconclusive"))
        available = len(os.sched_getaffinity(0)) if hasattr(os, "sched_getaffinity") else os.cpu_count() or 1
        with self.assertRaisesRegex(ValueError, "^worker processes exceed the processors this process may use$"):
            realize.realize(longer, 0, timeout_ms=100, deadline_ms=200, workers=available + 1)
        palette = [["addi", "a0", "a0", k] for k in range(model.MAX_GRAMMAR_FORMS + 1)]
        wide = dict(budget(problem, 2), grammar=palette)
        self.assertIn(session.search(self.opened(wide, "wide"), **quick)["status"],
                      ("no-checked-candidate", "checked-candidate"))

    def test_search_within_its_limit_works_on_a_budget_problem(self):
        problem = {"schema": profile2.BUDGET_SCHEMA, "target": profile2.TARGETS[1], "inputs": ["x", "y"],
                   "outputs": [["add", X, Y]], "grammar": [["add", "a0", "a0", "a1"], ["sub", "a0", "a0", "a1"]],
                   "max_instructions": 2, "objective": "bytes"}
        result = session.search(self.opened(problem), max_candidates=16, max_checks=4, deadline_ms=20_000,
                                timeout_ms=1000)
        self.assertEqual((result["status"], result["cost"]), ("checked-candidate", {"bytes": 8, "instructions": 1}))
        self.assertEqual(realize.realize(problem, 8, timeout_ms=1000)["status"], "unrealizable")


class Sessions(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="zeno-machine-budget-session-")
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)

    def test_a_long_kernel_goes_through_candidate_resume_emit_replay_and_library_add(self):
        for base, names in PROFILES:
            for target in names:
                with self.subTest(target=target):
                    work = self.root / target.replace("/", "-")
                    work.mkdir()
                    problem, program = kernel(base, target, 300)
                    problem = budget(problem, 300)
                    (work / "problem.json").write_bytes(model.canonical(problem))
                    code = targets.encode_program(target, program, model.BUDGET_LIMITS)
                    (work / "proposal.json").write_bytes(model.canonical({
                        "schema": "zeno-fcis/machine-proposal/1", "code_hex": code.hex(),
                        "provenance": {"kind": "human", "name": "budget-test", "note": "300-instruction kernel"}}))
                    directory = work / "session"
                    session.open_session(work / "problem.json", directory)
                    ceiling = ABOVE_OLD_CEILINGS
                    with self.assertRaisesRegex(ValueError, "^solver timeout must be a positive integer$"):
                        session.submit(directory, work / "proposal.json", 0)
                    submitted = session.submit(directory, work / "proposal.json", ceiling)
                    self.assertEqual(submitted["status"], "equivalent")
                    self.assertEqual(submitted["verification"]["scope"]["profile"], problem["schema"])
                    self.assertEqual(session.resume(directory, ceiling)["status"], "replayed")
                    self.assertEqual(session.emit(directory, work / "artifact", ceiling)["status"], "emitted")
                    replayed = session.replay_artifact(work / "artifact", ABOVE_OLD_CEILINGS)
                    self.assertEqual(replayed["verification"]["cost"], {"bytes": len(code), "instructions": 300})
                    entry = library.entry(work / "artifact", "budget-kernel", "A 300-instruction kernel.", "proposal",
                                          10_000)
                    self.assertEqual(library._validate(entry)[1], code)

    def test_a_full_session_refuses_before_writing_and_still_resumes_emits_and_packs(self):
        # Normal: submissions of the largest events are accepted until one is refused by name before any file is
        # written; the session stays within its limit and resume, emit, packet and replay still work. Planted
        # (checked by hand, not registered in controls.py): without the reserve for the receipt and ledger line the
        # session passes its limit and the next submission is refused with "session exceeds its byte limit".
        problem, code = longest_x86(H)
        artifact = emitted(self.root / "work", problem, code)
        directory, proposal = self.root / "work" / "session", self.root / "work" / "proposal.json"
        files = lambda: sorted((p.name, p.stat().st_size) for p in directory.iterdir())
        size = lambda *names: sum((directory / name).stat().st_size for name in names)
        event = size("0001.proposal.json", "0001.bin", "0001.receipt.json", "events.jsonl")
        limit = (size("problem.json", "session.json") + session.MAX_LOCK_BYTES + FILL_EVENTS * event
                 + size("0001.proposal.json", "0001.bin"))
        accepted = 1
        with mock.patch.object(session, "MAX_SESSION_BYTES", limit):
            while True:
                before = files()
                try:
                    status = session.submit(directory, proposal, 60_000)["status"]
                except ValueError as error:
                    self.assertEqual(str(error), "session byte budget exhausted")
                    break
                self.assertEqual(status, "equivalent")
                accepted += 1
                self.assertLess(accepted, session.MAX_EVENTS)
            self.assertEqual(accepted, FILL_EVENTS - 1)
            self.assertEqual(files(), before, "a refused submission writes no file")
            self.assertLessEqual(sum(bytes_ for _, bytes_ in files()) + session.MAX_LOCK_BYTES, limit)
            self.assertEqual(session.resume(directory, 60_000)["status"], "replayed")
            self.assertEqual(session.emit(directory, self.root / "again", 60_000)["status"], "emitted")
            self.assertEqual(len(session.packet(directory)["feedback"]), min(8, accepted))
        self.assertEqual(session.replay_artifact(self.root / "again", 60_000)["status"], "replayed")
        self.assertEqual(session.replay_artifact(artifact, 60_000)["status"], "replayed")

    def test_library_add_refuses_an_entry_its_own_check_could_not_read(self):
        # Normal: a budget kernel within the 64 KiB entry bound is added and the library checks. Planted (checked by
        # hand, not registered in controls.py): without the size refusal, add writes the oversized entry and every
        # later library check refuses it.
        directory = self.root / "library"
        directory.mkdir()
        problem, code = longest_x86(300)
        added = library.add(emitted(self.root / "small", problem, code), directory, "budget-movabs", "Small entry.",
                            "proposal", 60_000)
        self.assertEqual(added["status"], "added")
        problem, code = longest_x86(H, OVERSIZED_LEAVES)
        self.assertLessEqual(len(model.canonical(problem)) + 1, model.MAX_JSON_BYTES)
        artifact = emitted(self.root / "large", problem, code)
        with self.assertRaisesRegex(ValueError, "^library entry exceeds its byte limit; nothing is added$"):
            library.add(artifact, directory, "budget-oversized", "Oversized entry.", "proposal", 60_000)
        self.assertEqual([p.name for p in directory.iterdir()], ["budget-movabs.json"])
        report = library.check(directory, 60_000)
        self.assertEqual((report["status"], [row["status"] for row in report["kernels"]]), ("checked", ["equivalent"]))

    def test_profiles_1_to_3_sessions_take_any_positive_solver_time(self):
        problem, program = kernel(profile2.SCHEMA, profile2.TARGETS[1], 16)
        (self.root / "problem.json").write_bytes(model.canonical(problem))
        session.open_session(self.root / "problem.json", self.root / "session")
        (self.root / "proposal.json").write_bytes(model.canonical({
            "schema": "zeno-fcis/machine-proposal/1",
            "code_hex": targets.encode_program(problem["target"], program, limits=profile_model.limits(problem)).hex(),
            "provenance": {"kind": "human", "name": "budget-test", "note": "16-instruction kernel"}}))
        with self.assertRaisesRegex(ValueError, "^solver timeout must be a positive integer$"):
            session.submit(self.root / "session", self.root / "proposal.json", 0)
        self.assertEqual(session.submit(self.root / "session", self.root / "proposal.json",
                                        ABOVE_OLD_CEILINGS)["status"], "equivalent")


class Reasons(unittest.TestCase):
    def test_budget_refusals_carry_no_numbers(self):
        problem, program = kernel(profile3.SCHEMA, profile3.TARGETS[0], 17)
        problem = budget(problem, 17)
        code = targets.encode_program(problem["target"], program, model.BUDGET_LIMITS)
        reasons = [verify3.check(problem, code, 0)["reason"],
                   verify.BUDGET.code_bytes_reason, "TooManyBodyInstructions"]
        probes = [
            lambda: session._validated(dict(problem, max_instructions=H + 1)),
            lambda: session._validated(dict(problem,
                                            grammar=problem["grammar"] * (model.BUDGET_MAX_GRAMMAR_FORMS + 1))),
            lambda: targets.encode_program(problem["target"], program * H, model.BUDGET_LIMITS),
            lambda: session._cost({"bytes": 1, "instructions": H + 1}, model.BUDGET_LIMITS),
            lambda: session._proposal({"schema": "zeno-fcis/machine-proposal/1",
                                       "code_hex": "90" * (model.BUDGET_MAX_CODE_BYTES + 1),
                                       "provenance": {"kind": "human", "name": "n", "note": ""}}, model.BUDGET_LIMITS),
            lambda: session._solver_ms(0, "candidate", problem),
        ]
        for probe in probes:
            with self.assertRaises(ValueError) as caught:
                probe()
            reasons.append(str(caught.exception))
        for reason in reasons:
            with self.subTest(reason=reason):
                self.assertIsNone(DIGIT.search(reason), reason)


class ExpressionLimits(unittest.TestCase):
    def test_depth_and_distinct_node_limits(self):
        problem, _ = kernel(profile2.SCHEMA, profile2.TARGETS[1], 17)
        problem = budget(problem, 17)
        chain = X
        for _ in range(model.BUDGET_MAX_EXPRESSION_DEPTH):
            chain = ["not", chain]
        session._validated(dict(problem, outputs=[chain]))
        with self.assertRaisesRegex(ValueError, "depth/node/shape"):
            session._validated(dict(problem, outputs=[["not", chain]]))
        with self.assertRaisesRegex(ValueError, "depth/node/shape"):
            session._validated(dict(problem, schema=profile2.SCHEMA, max_instructions=16, outputs=[chain]))

        def tree(leaves, start):
            """A balanced xor tree over distinct constants: every node distinct."""
            nodes = [const(start + k) for k in range(leaves)]
            while len(nodes) > 1:
                nodes = [["xor", *nodes[k:k + 2]] if k + 1 < len(nodes) else nodes[k] for k in range(0, len(nodes), 2)]
            return nodes[0]
        shared = tree(700, 1)
        repeated = ["xor", shared, ["xor", shared, shared]]
        self.assertGreater(len(json.dumps(repeated).split("[")) - 1, model.BUDGET_MAX_EXPRESSION_NODES,
                           "the written tree is larger than the node limit")
        self.assertLessEqual(model.distinct_nodes(repeated), model.BUDGET_MAX_EXPRESSION_NODES)
        session._validated(dict(problem, outputs=[repeated]))
        self.assertLess(len(model.canonical(dict(problem, outputs=[repeated]))), model.MAX_JSON_BYTES)
        wide = tree(model.BUDGET_MAX_EXPRESSION_NODES // 2 + 1, 1)  # one distinct node past the limit
        self.assertEqual(model.distinct_nodes(wide), model.BUDGET_MAX_EXPRESSION_NODES + 1)
        self.assertLess(len(model.canonical(dict(problem, outputs=[wide]))), model.MAX_JSON_BYTES)
        with self.assertRaisesRegex(ValueError, "depth/node/shape"):
            session._validated(dict(problem, outputs=[wide]))
        session._validated(dict(problem, outputs=[tree(model.BUDGET_MAX_EXPRESSION_NODES // 2, 1)]))


if __name__ == "__main__":
    unittest.main()
