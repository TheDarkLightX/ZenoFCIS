"""The 2.8 arithmetic kernels mean what their names say, recheck at their recorded cost, and record their route.

Each problem in these library entries was written from the operation's meaning. This test states that meaning a
second time, independently of the problem's expression vocabulary: once as exact Python integer arithmetic and once
as Z3 arithmetic on 130-bit (or, for 128-bit operands, 260-bit) extensions. Z3 must find no input (unsat) where the
problem's outputs, under the checker's own expression semantics, differ from that exact result reduced to 64-bit
words; this is solver-attested, not a proof certificate. Two controls show that the comparisons tell right from
wrong: a deliberately wrong integer meaning for every operation differs from the problem on some test vector, and a
problem with one comparison, shift or equality changed has a Z3 witness against the wide meaning. The checked add
and subtract problems must also be exactly the repository's lowering of a `checked` arithmetic contract, and four
planted wrong kernels must get counterexamples from the checker.

Run: python3 -B tools/test_machine_code_library_arith.py (needs the pinned Z3).
"""

from __future__ import annotations

import itertools
import json
from pathlib import Path
import random
import unittest

import z3

from machine_code import model as profile_model
from machine_code import contracts, library, profile2, session, targets, verify2

ROOT = Path(__file__).resolve().parents[1]
KERNELS = ROOT / "test-data/machine-code/kernels"
PALETTES = ROOT / "test-data/machine-code/palettes"
TOP = (1 << 64) - 1
WORD = 1 << 64

# ---------------------------------------------------------------- meaning, as exact integers


def sx(value: int, bits: int = 64) -> int:
    return value - (1 << bits) if value >> (bits - 1) else value


def wide(lo: int, hi: int) -> int:
    return hi << 64 | lo


def checked(exact: int, low: int, high: int) -> list:
    return [exact % WORD, int(not low <= exact <= high)]


def ceil_half(value: int) -> int:
    return -((-value) // 2)


SIGNED = (-(1 << 63), (1 << 63) - 1)
MEANING = {
    "checked-add-signed": lambda x, y: checked(sx(x) + sx(y), *SIGNED),
    "checked-sub-signed": lambda x, y: checked(sx(x) - sx(y), *SIGNED),
    "checked-sub-unsigned": lambda x, y: checked(x - y, 0, TOP),
    "smin": lambda x, y: [min(sx(x), sx(y)) % WORD],
    "clamp-unsigned": lambda x, lo, hi: [min(max(x, lo), hi)],
    "clamp-signed": lambda x, lo, hi: [min(max(sx(x), sx(lo)), sx(hi)) % WORD],
    "absolute-difference-unsigned": lambda x, y: [abs(x - y)],
    "absolute-difference-signed": lambda x, y: [abs(sx(x) - sx(y))],
    "average-floor-signed": lambda x, y: [((sx(x) + sx(y)) // 2) % WORD],
    "average-ceiling-signed": lambda x, y: [ceil_half(sx(x) + sx(y)) % WORD],
    "less-than-128-unsigned": lambda a_lo, a_hi, b_lo, b_hi: [int(wide(a_lo, a_hi) < wide(b_lo, b_hi))],
    "less-than-128-signed": lambda a_lo, a_hi, b_lo, b_hi: [int(sx(wide(a_lo, a_hi), 128) < sx(wide(b_lo, b_hi), 128))],
    "neg128": lambda a_lo, a_hi: [(-wide(a_lo, a_hi)) % WORD, ((-wide(a_lo, a_hi)) % (1 << 128)) >> 64],
}

# ---------------------------------------------------------------- meaning, as wide Z3 arithmetic
# Every operand is extended by 66 bits (130 in all), or a 128-bit operand by 132 bits (260 in all), so each exact
# result below is a signed integer of that width and the comparisons in it are exact.


def _z3_meaning(name: str, v: dict, ctx) -> list:
    def s(term):
        return z3.SignExt(66, term)

    def u(term):
        return z3.ZeroExt(66, term)

    def const(value, bits=130):
        return z3.BitVecVal(value, bits, ctx=ctx)

    def low(term):
        return z3.Extract(63, 0, term)

    def flag(condition):
        return z3.If(condition, z3.BitVecVal(1, 64, ctx=ctx), z3.BitVecVal(0, 64, ctx=ctx))

    def status(exact, lo, hi):
        return [low(exact), flag(z3.Not(z3.And(exact >= const(lo), exact <= const(hi))))]

    def smallest(a, b):
        return z3.If(a < b, a, b)

    def largest(a, b):
        return z3.If(a < b, b, a)

    def absolute(term):
        return z3.If(term < const(0), -term, term)

    def pair(lo, hi, extend):  # a 128-bit operand, extended to 260 bits
        return extend(132, z3.Concat(v[hi], v[lo]))

    if name == "checked-add-signed":
        return status(s(v["x"]) + s(v["y"]), *SIGNED)
    if name == "checked-sub-signed":
        return status(s(v["x"]) - s(v["y"]), *SIGNED)
    if name == "checked-sub-unsigned":
        return status(u(v["x"]) - u(v["y"]), 0, TOP)
    if name == "smin":
        return [low(smallest(s(v["x"]), s(v["y"])))]
    if name == "clamp-unsigned":
        return [low(smallest(largest(u(v["x"]), u(v["lo"])), u(v["hi"])))]
    if name == "clamp-signed":
        return [low(smallest(largest(s(v["x"]), s(v["lo"])), s(v["hi"])))]
    if name == "absolute-difference-unsigned":
        return [low(absolute(u(v["x"]) - u(v["y"])))]
    if name == "absolute-difference-signed":
        return [low(absolute(s(v["x"]) - s(v["y"])))]
    if name == "average-floor-signed":  # arithmetic shift of an exact signed sum is floor division by 2
        return [low((s(v["x"]) + s(v["y"])) >> 1)]
    if name == "average-ceiling-signed":
        return [low(-((-(s(v["x"]) + s(v["y"]))) >> 1))]
    if name == "less-than-128-unsigned":
        return [flag(pair("a_lo", "a_hi", z3.ZeroExt) < pair("b_lo", "b_hi", z3.ZeroExt))]
    if name == "less-than-128-signed":
        return [flag(pair("a_lo", "a_hi", z3.SignExt) < pair("b_lo", "b_hi", z3.SignExt))]
    if name == "neg128":
        negated = -pair("a_lo", "a_hi", z3.ZeroExt)
        return [z3.Extract(63, 0, negated), z3.Extract(127, 64, negated)]
    raise KeyError(name)


# Deliberately wrong meanings: each must be refuted by the same comparison.
WRONG = {
    "checked-add-signed": lambda x, y: checked(x + y, 0, TOP),             # the unsigned status
    "checked-sub-signed": lambda x, y: checked(sx(x) + sx(y), *SIGNED),    # add instead of subtract
    "checked-sub-unsigned": lambda x, y: checked(sx(x) - sx(y), *SIGNED),  # the signed status
    "smin": lambda x, y: [min(x, y)],                                      # unsigned order
    "clamp-unsigned": lambda x, lo, hi: [max(min(x, hi), lo)],             # lo wins when lo > hi
    "clamp-signed": lambda x, lo, hi: [min(max(x, lo), hi)],               # unsigned order
    "absolute-difference-unsigned": lambda x, y: [(x - y) % WORD],         # no absolute value
    "absolute-difference-signed": lambda x, y: [abs(x - y)],               # unsigned operands
    "average-floor-signed": lambda x, y: [(x + y) // 2],                   # unsigned average
    "average-ceiling-signed": lambda x, y: [((sx(x) + sx(y)) // 2) % WORD],  # floor instead of ceiling
    "less-than-128-unsigned": lambda a_lo, a_hi, b_lo, b_hi: [int(a_hi < b_hi)],  # ignores the low words
    "less-than-128-signed": lambda a_lo, a_hi, b_lo, b_hi: [int(wide(a_lo, a_hi) < wide(b_lo, b_hi))],
    "neg128": lambda a_lo, a_hi: [(-a_lo) % WORD, (-a_hi) % WORD],         # drops the borrow
}

ENTRIES = {f"{name}-{suffix}": name for name in MEANING for suffix in ("x86", "rv64i")}
CHECKED = {"checked-add-signed": ("add", "signed"), "checked-sub-signed": ("sub", "signed"),
           "checked-sub-unsigned": ("sub", "unsigned")}
SEARCHED = {"smin-x86": "x86-compare-select", "smin-rv64i": "rv64i-compare-select"}

EDGES = (0, 1, 2, (1 << 62), (1 << 63) - 1, 1 << 63, (1 << 63) + 1, TOP - 1, TOP)


def entry(name: str) -> dict:
    return json.loads((KERNELS / (name + ".json")).read_text())


def vectors(arity: int, count: int = 2048):
    """Every combination of the nine edge words (at most 9^4 = 6,561 for four inputs), then seeded random words."""
    generator = random.Random(280064 + arity)
    yield from itertools.product(EDGES, repeat=arity)
    for _ in range(count):
        yield tuple(generator.choice((generator.getrandbits(64), generator.choice(EDGES))) for _ in range(arity))


def mismatch(problem: dict, reference) -> object:
    """Z3: an input where the problem's outputs differ from `reference` (a Z3 builder), or None when none exists."""
    ctx = z3.Context()
    names = problem["inputs"]
    v = {n: z3.BitVec("in_" + n, 64, ctx=ctx) for n in names}
    expected = reference(v, ctx)
    actual = [verify2._ast_smt(z3, output, v, ctx) for output in problem["outputs"]]
    if len(expected) != len(actual):
        raise AssertionError("the reference and the problem have different result counts")
    solver = z3.Solver(ctx=ctx)
    solver.set(timeout=60_000)
    solver.add(z3.Or([e != a for e, a in zip(expected, actual)]))
    answer = solver.check()
    if answer == z3.unsat:
        return None
    if answer != z3.sat:
        raise AssertionError("solver returned " + str(answer))
    model = solver.model()
    return {n: model.eval(v[n], model_completion=True).as_long() for n in names}


class Meaning(unittest.TestCase):
    def test_entries_exist_with_both_targets(self):
        for name in ENTRIES:
            value = entry(name)
            self.assertEqual(value["name"], name)
            self.assertEqual(value["problem"]["target"],
                             "x86_64-sysv-register/2" if name.endswith("-x86") else "rv64i-register/2")

    def test_every_problem_equals_its_exact_meaning_for_all_inputs(self):
        """Z3 over all inputs: the problem under the checker's semantics against wide exact arithmetic."""
        for name, operation in ENTRIES.items():
            problem = entry(name)["problem"]
            witness = mismatch(problem, lambda v, ctx, operation=operation: _z3_meaning(operation, v, ctx))
            self.assertIsNone(witness, (name, witness))

    def test_the_wide_meaning_agrees_with_the_integer_meaning(self):
        """The two statements of the meaning agree on edge and random vectors (guards the Z3 builders)."""
        for operation, function in MEANING.items():
            problem = entry(operation + "-x86")["problem"]
            names = problem["inputs"]
            ctx = z3.Context()
            for values in vectors(len(names), 256):
                v = {n: z3.BitVecVal(value, 64, ctx=ctx) for n, value in zip(names, values)}
                wide_result = [z3.simplify(term).as_long() for term in _z3_meaning(operation, v, ctx)]
                self.assertEqual(wide_result, function(*values), (operation, values))

    def test_every_problem_agrees_with_the_integer_meaning_on_vectors(self):
        for name, operation in ENTRIES.items():
            problem = entry(name)["problem"]
            names = problem["inputs"]
            for values in vectors(len(names)):
                env = dict(zip(names, values))
                actual = [profile2.evaluate(output, env) for output in problem["outputs"]]
                self.assertEqual(actual, MEANING[operation](*values), (name, values))

    def test_a_wrong_meaning_is_refuted_for_every_operation(self):
        """Control: each deliberately wrong reference differs from the problem on some edge or random vector."""
        for operation, wrong in WRONG.items():
            problem = entry(operation + "-x86")["problem"]
            names = problem["inputs"]
            refuted = False
            for values in vectors(len(names)):
                env = dict(zip(names, values))
                if [profile2.evaluate(output, env) for output in problem["outputs"]] != wrong(*values):
                    refuted = True
                    break
            self.assertTrue(refuted, operation)

    def test_a_wrong_problem_is_refuted_by_the_wide_meaning(self):
        """Control for the Z3 comparison: a problem with one changed constructor has a witness."""
        swaps = {"slt": "ult", "ult": "slt", "ashr": "lshr", "sle": "ule"}

        def mutate(expression):
            if isinstance(expression, list) and expression and expression[0] in swaps:
                return [swaps[expression[0]]] + expression[1:]
            if isinstance(expression, list) and expression and expression[0] == "eq":
                return ["const", "0"]
            return [mutate(part) if isinstance(part, list) else part for part in expression]

        for operation in MEANING:
            problem = entry(operation + "-x86")["problem"]
            changed = dict(problem, outputs=[mutate(output) for output in problem["outputs"]])
            self.assertNotEqual(changed["outputs"], problem["outputs"], operation)
            witness = mismatch(changed, lambda v, ctx, operation=operation: _z3_meaning(operation, v, ctx))
            self.assertIsNotNone(witness, operation)

    def test_checked_problems_are_the_contract_lowering(self):
        for name, operation in ENTRIES.items():
            if operation not in CHECKED:
                continue
            problem = entry(name)["problem"]
            kind, signedness = CHECKED[operation]
            lowered = contracts.lower({
                "schema": contracts.SCHEMA, "target": problem["target"], "operation": kind,
                "signedness": signedness, "bits": 64, "meaning": "checked", "inputs": problem["inputs"],
                "grammar": problem["grammar"], "max_instructions": problem["max_instructions"],
                "objective": problem["objective"]})
            self.assertEqual(lowered["status"], "lowered")
            self.assertEqual(lowered["problem"], problem, name)


class Kernels(unittest.TestCase):
    def test_every_entry_rechecks_at_its_recorded_cost(self):
        for name in ENTRIES:
            value = entry(name)
            problem, code = library._validate(value, name)
            verdict = session._checker(problem).check(problem, code, timeout_ms=10_000)
            self.assertEqual(verdict["status"], "equivalent", (name, verdict.get("reason")))
            self.assertEqual(verdict["cost"], value["cost"], name)

    def test_routes_follow_the_grammar(self):
        """Proposals list exactly their own instructions in program order; search entries list a family palette."""
        for name in ENTRIES:
            value = entry(name)
            problem = value["problem"]
            if name in SEARCHED:
                self.assertEqual(value["route"], "search")
                palette = json.loads((PALETTES / (SEARCHED[name] + ".json")).read_text())
                self.assertEqual(problem["grammar"], palette["forms"])
                self.assertGreater(len(problem["grammar"]), value["cost"]["instructions"], "palette wider than kernel")
            else:
                self.assertEqual(value["route"], "proposal", name)
                self.assertNotIn("palette search", value["summary"])
                encoded = targets.encode_program(problem["target"], problem["grammar"], limits=profile_model.limits(problem))
                self.assertEqual(encoded.hex(), value["code_hex"], name)

    def test_a_planted_wrong_kernel_is_refuted(self):
        """Controls: one changed condition or operand in four kernels gives a counterexample."""
        planted = {
            "checked-add-signed-x86": [["xor", "rdx", "rdx"], ["mov", "rax", "rdi"], ["add", "rax", "rsi"], ["setb", "rdx"]],
            "less-than-128-signed-x86": [["xor", "rax", "rax"], ["cmp", "rdi", "rdx"], ["sbb", "rsi", "rcx"], ["setb", "rax"]],
            "clamp-signed-rv64i": [["slt", "t0", "a0", "a1"], ["sub", "t0", "zero", "t0"], ["xor", "t1", "a0", "a1"],
                                   ["and", "t1", "t1", "t0"], ["xor", "a0", "a0", "t1"],
                                   ["sltu", "t2", "a2", "a0"], ["sub", "t2", "zero", "t2"], ["xor", "t0", "a0", "a2"],
                                   ["and", "t0", "t0", "t2"], ["xor", "a0", "a0", "t0"]],
            "neg128-rv64i": [["sltu", "t0", "zero", "a0"], ["sub", "a0", "zero", "a0"], ["sub", "a1", "zero", "a1"]],
        }
        for name, program in planted.items():
            problem = dict(entry(name)["problem"])
            grammar = list(problem["grammar"])
            for form in program:
                if form not in grammar:
                    grammar.append(form)
            problem["grammar"] = grammar
            code = targets.encode_program(problem["target"], program, limits=profile_model.limits(problem))
            verdict = session._checker(problem).check(problem, code, timeout_ms=10_000)
            self.assertEqual(verdict["status"], "counterexample", name)


if __name__ == "__main__":
    unittest.main()
