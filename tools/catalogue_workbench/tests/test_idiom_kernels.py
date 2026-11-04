"""Library kernels that realize machine-word idioms, each problem proved equal to a reference written from its meaning.

Each kernel below was proposed for one idiom of `test-data/machine-code/idioms` and admitted through the library
route (checker verdict at the recorded cost, `library add`, the calling-convention gate). The library check proves
that the bytes compute the problem. These tests check what it does not:

- that every problem equals a reference written here from the operation's meaning, proved with Z3 over all inputs
  (unknown fails). The references use exact 65- and 130-bit integers, a test per byte or lane, the table of the 64
  positions of the rightmost 0-bit, and a count of the 64 bits. A Python reference on fixed vectors runs first, as a
  fast filter only;
- that the kernel computes the idiom sides it is recorded as realizing (Z3), and never the refuted side of a
  negative control;
- which problem outputs are written as an idiom side up to commuted operands, 0 - ~e written for e + 1, and a select
  on c == 0 written as the select on c with its branches swapped;
- that each kernel is recorded as a proposal, and that no other entry for the same ISA computes the same results.

Twenty-one problems are written from the meaning. Some of them coincide with an idiom side that itself states the
meaning, and the bytes do not compute the idiom's other side: the two conditional-negate problems are the idiom's lhs
up to the select rewrite, and output 1 of the four carry and borrow problems is the idiom's lhs read with the
carry-in as c & 1. Four problems are not written from the meaning (`WRITTEN_AS_THE_OTHER_SIDE`): the rightmost-0-bit
mask and the zero-or-power-of-two test, on each ISA, state the idiom's rhs up to commuted operands and 0 - ~x for
x + 1. The meaning-level statements used here, the 64-case table and the bit count, exceed profile 2's limit of 64
nodes per output. Their bytes compute the idiom's lhs, so for these four the checker verdict re-decides the
catalogue identity lhs == rhs, and only the Z3 proof against the meaning reference ties them to the meaning.

Run from the repository root:
    python3 -B -m unittest discover -s tools/catalogue_workbench/tests -t tools/catalogue_workbench \
        -p test_idiom_kernels.py
"""
import copy
import itertools
import json
import unittest
from pathlib import Path

import idioms

ROOT = Path(idioms.__file__).resolve().parents[2]
KERNELS = ROOT / "test-data" / "machine-code" / "kernels"
CATALOGUE = ROOT / "test-data" / "machine-code" / "idioms"
M = (1 << 64) - 1
H = 1 << 63


def signed(v):
    return v - (1 << 64) if v >> 63 else v


# ---------------------------------------------------------------- references written from each meaning

def lowest_clear_and_below(x):
    """The rightmost 0-bit of x and every bit below it."""
    i = next((i for i in range(64) if not (x >> i) & 1), None)
    return M if i is None else (1 << (i + 1)) - 1


def zero_or_power_of_two(x):
    return 1 if bin(x).count("1") <= 1 else 0


def conditional_negate(x, f):
    return (-x) & M if f else x


def transfer_of_sign(x, y):
    return (abs(signed(x)) if signed(y) >= 0 else -abs(signed(x))) & M


def compare_signed(x, y):
    return ((signed(x) > signed(y)) - (signed(x) < signed(y))) & M


def compare_unsigned(x, y):
    return ((x > y) - (x < y)) & M


def signed_minimum(x, y):
    return min(signed(x), signed(y)) & M


def signed_difference_or_zero(x, y):
    return (signed(x) - signed(y)) & M if signed(x) >= signed(y) else 0


def clamp_unsigned(x, lo, hi):
    return min(max(x, lo), hi)


def add_with_carry(x, y, c):
    total = x + y + (c & 1)
    return total & M, total >> 64


def subtract_with_borrow(x, y, c):
    total = x - y - (c & 1)
    return total & M, int(total < 0)


def signed_add_overflow(x, y):
    return 0 if -H <= signed(x) + signed(y) < H else 1


def contains_zero_byte(x):
    return int(any((x >> (8 * i)) & 255 == 0 for i in range(8)))


def packed_u16x4_subtract(x, y):
    return sum((((x >> (16 * i)) - (y >> (16 * i))) & 0xFFFF) << (16 * i) for i in range(4))


# ---------------------------------------------------------------- the same meanings in Z3, over all inputs
# Each takes the z3 module, a context and 64-bit inputs, and returns one 64-bit term per problem output.

def _word(z3, context, value):
    return z3.BitVecVal(value, 64, ctx=context)


def _flag(z3, context, condition):
    return z3.If(condition, _word(z3, context, 1), _word(z3, context, 0))


def lowest_clear_and_below_z3(z3, context, x):
    """Bit i is the rightmost 0-bit exactly when bits 0..i-1 of x are 1 and bit i is 0; the result then has bits
    0..i set. One case per position, all ones when no bit is clear."""
    result = _word(z3, context, M)
    for i in range(64):
        low = (1 << (i + 1)) - 1
        result = z3.If(x & low == (1 << i) - 1, _word(z3, context, low), result)
    return (result,)


def zero_or_power_of_two_z3(z3, context, x):
    """At most one of the 64 bits of x is set: the bits, counted."""
    count = z3.Sum([z3.ZeroExt(63, z3.Extract(i, i, x)) for i in range(64)])
    return (_flag(z3, context, z3.ULE(count, 1)),)


def conditional_negate_z3(z3, context, x, f):
    return (z3.If(f != 0, -x, x),)


def transfer_of_sign_z3(z3, context, x, y):
    """The magnitude of x as an exact integer, with the sign of y, modulo 2^64."""
    wide = z3.SignExt(1, x)
    magnitude = z3.If(wide < 0, -wide, wide)
    return (z3.Extract(63, 0, z3.If(y < 0, -magnitude, magnitude)),)


def compare_signed_z3(z3, context, x, y):
    return (_flag(z3, context, x > y) - _flag(z3, context, x < y),)


def compare_unsigned_z3(z3, context, x, y):
    return (_flag(z3, context, z3.UGT(x, y)) - _flag(z3, context, z3.ULT(x, y)),)


def signed_minimum_z3(z3, context, x, y):
    return (z3.If(y < x, y, x),)


def signed_difference_or_zero_z3(z3, context, x, y):
    """The exact difference x - y, clipped at zero, modulo 2^64."""
    difference = z3.SignExt(1, x) - z3.SignExt(1, y)
    return (z3.If(difference >= 0, z3.Extract(63, 0, difference), _word(z3, context, 0)),)


def clamp_unsigned_z3(z3, context, x, lo, hi):
    raised = z3.If(z3.UGE(x, lo), x, lo)
    return (z3.If(z3.ULE(raised, hi), raised, hi),)


def add_with_carry_z3(z3, context, x, y, c):
    """x + y + b, b the low bit of c, as an exact 130-bit sum: its low word and the word above it."""
    total = z3.ZeroExt(66, x) + z3.ZeroExt(66, y) + z3.ZeroExt(129, z3.Extract(0, 0, c))
    return z3.Extract(63, 0, total), z3.Extract(127, 64, total)


def subtract_with_borrow_z3(z3, context, x, y, c):
    """x - y - b, b the low bit of c, as an exact 130-bit difference: its low word and whether it is negative."""
    total = z3.ZeroExt(66, x) - z3.ZeroExt(66, y) - z3.ZeroExt(129, z3.Extract(0, 0, c))
    return z3.Extract(63, 0, total), _flag(z3, context, total < 0)


def signed_add_overflow_z3(z3, context, x, y):
    """The exact 130-bit sum of x and y read as signed lies outside [-2^63, 2^63)."""
    total = z3.SignExt(66, x) + z3.SignExt(66, y)
    return (_flag(z3, context, z3.Or(total < -H, total >= H)),)


def contains_zero_byte_z3(z3, context, x):
    return (_flag(z3, context, z3.Or([z3.Extract(8 * i + 7, 8 * i, x) == 0 for i in range(8)])),)


def packed_u16x4_subtract_z3(z3, context, x, y):
    return (z3.Concat(*[z3.Extract(16 * i + 15, 16 * i, x) - z3.Extract(16 * i + 15, 16 * i, y)
                        for i in reversed(range(4))]),)


Z3_MEANING = {
    lowest_clear_and_below: lowest_clear_and_below_z3,
    zero_or_power_of_two: zero_or_power_of_two_z3,
    conditional_negate: conditional_negate_z3,
    transfer_of_sign: transfer_of_sign_z3,
    compare_signed: compare_signed_z3,
    compare_unsigned: compare_unsigned_z3,
    signed_minimum: signed_minimum_z3,
    signed_difference_or_zero: signed_difference_or_zero_z3,
    clamp_unsigned: clamp_unsigned_z3,
    add_with_carry: add_with_carry_z3,
    subtract_with_borrow: subtract_with_borrow_z3,
    signed_add_overflow: signed_add_overflow_z3,
    contains_zero_byte: contains_zero_byte_z3,
    packed_u16x4_subtract: packed_u16x4_subtract_z3,
}


# kernel -> (reference, [(idiom, sides the kernel computes as total functions)])
REALIZES = {
    "lowest-clear-bit-and-below-mask-x86": (lowest_clear_and_below, [("lowest-clear-bit-and-below-mask", ("lhs", "rhs"))]),
    "lowest-clear-bit-and-below-mask-rv64i": (lowest_clear_and_below, [("lowest-clear-bit-and-below-mask", ("lhs", "rhs"))]),
    "is-power-of-two-or-zero-x86": (zero_or_power_of_two, [("is-power-of-two-or-zero", ("lhs", "rhs"))]),
    "is-power-of-two-or-zero-rv64i": (zero_or_power_of_two, [("is-power-of-two-or-zero", ("lhs", "rhs"))]),
    "conditional-negate-x86": (conditional_negate, [("conditional-negate", ("lhs",))]),
    "conditional-negate-rv64i": (conditional_negate, [("conditional-negate", ("lhs",))]),
    "transfer-of-sign-x86": (transfer_of_sign, [("transfer-of-sign", ("lhs", "rhs"))]),
    "transfer-of-sign-rv64i": (transfer_of_sign, [("transfer-of-sign", ("lhs", "rhs"))]),
    "three-way-compare-signed-x86": (compare_signed, [("three-way-compare-signed", ("lhs", "rhs"))]),
    "three-way-compare-signed-rv64i": (compare_signed, [("three-way-compare-signed", ("lhs", "rhs"))]),
    "three-way-compare-unsigned-x86": (compare_unsigned, [("three-way-compare-unsigned", ("lhs", "rhs"))]),
    "smin-x86": (signed_minimum, [("signed-minimum-by-difference-or-zero", ("lhs", "rhs")),
                                  ("signed-minimum-without-overflow", ("lhs",))]),
    "smin-rv64i": (signed_minimum, [("signed-minimum-by-difference-or-zero", ("lhs", "rhs")),
                                    ("signed-minimum-without-overflow", ("lhs",))]),
    "signed-difference-or-zero-x86": (signed_difference_or_zero, [("signed-difference-or-zero", ("lhs", "rhs"))]),
    "signed-difference-or-zero-rv64i": (signed_difference_or_zero, [("signed-difference-or-zero", ("lhs", "rhs"))]),
    "clamp-unsigned-x86": (clamp_unsigned, [("clamp-order-independent", ("lhs",))]),
    "add-with-carry-in-carry-out-x86": (add_with_carry, [("add-with-carry-in-carry-out", ("lhs",))]),
    "add-with-carry-in-carry-out-rv64i": (add_with_carry, [("add-with-carry-in-carry-out", ("lhs",))]),
    "subtract-with-borrow-in-borrow-out-x86": (subtract_with_borrow, [("subtract-with-borrow-in-borrow-out", ("lhs",))]),
    "subtract-with-borrow-in-borrow-out-rv64i": (subtract_with_borrow,
                                                 [("subtract-with-borrow-in-borrow-out", ("lhs",))]),
    "signed-add-overflow-x86": (signed_add_overflow, [("signed-add-overflow", ("lhs", "rhs"))]),
    "signed-add-overflow-rv64i": (signed_add_overflow, [("signed-add-overflow", ("lhs", "rhs"))]),
    "contains-zero-byte-x86": (contains_zero_byte, [("contains-zero-byte", ("lhs", "rhs"))]),
    "contains-zero-byte-rv64i": (contains_zero_byte, [("contains-zero-byte", ("lhs", "rhs"))]),
    "packed-u16x4-subtract-x86": (packed_u16x4_subtract, [("packed-u16x4-subtract", ("lhs", "rhs"))]),
}

# Problems written as an idiom's rhs, up to the rewrites of `normal_form`, whose bytes compute the idiom's lhs. They
# are not written from the meaning (see the module docstring); `test_each_problem_is_proved_equal_to_its_meaning`
# is what ties them to it.
# Library kernels that realize an idiom but were added by the arithmetic set, whose summaries and provenance
# describe that set (search over a family palette, or a proposal): behaviour is checked here, provenance is not.
PROVIDED_ELSEWHERE = frozenset({"smin-x86", "smin-rv64i", "clamp-unsigned-x86"})

WRITTEN_AS_THE_OTHER_SIDE = {
    "lowest-clear-bit-and-below-mask-x86": "lowest-clear-bit-and-below-mask",
    "lowest-clear-bit-and-below-mask-rv64i": "lowest-clear-bit-and-below-mask",
    "is-power-of-two-or-zero-x86": "is-power-of-two-or-zero",
    "is-power-of-two-or-zero-rv64i": "is-power-of-two-or-zero",
}

# Problems written as an idiom's lhs, which states the meaning itself (a select on f), up to the same rewrites. Their
# bytes do not compute the idiom's rhs, so the checker verdict is not the catalogue identity.
WRITTEN_AS_THE_MEANING_SIDE = {
    "conditional-negate-x86": "conditional-negate",
    "conditional-negate-rv64i": "conditional-negate",
}

ZERO, ONE = ["const", "0"], ["const", "1"]
COMMUTATIVE = ("eq", "and", "or", "xor", "add", "mul")


def normal_form(node):
    """node rewritten by three equalities of the checker's semantics: commutative operands in a fixed order, 0 - ~e
    as e + 1, and a select on (c == 0) as the select on c with its branches swapped."""
    if node[0] in ("input", "const"):
        return node
    if node[0] in ("shl", "lshr", "ashr"):
        return [node[0], normal_form(node[1]), node[2]]
    parts = [normal_form(part) for part in node[1:]]
    if node[0] == "sub" and parts[0] == ZERO and parts[1][0] == "not":
        return normal_form(["add", parts[1][1], ONE])
    if node[0] == "ite" and parts[0][0] == "eq" and ZERO in parts[0][1:]:
        condition = parts[0][2] if parts[0][1] == ZERO else parts[0][1]
        return normal_form(["ite", condition, parts[2], parts[1]])
    if node[0] in COMMUTATIVE:
        parts = sorted(parts, key=json.dumps)
    return [node[0]] + parts

EDGES = (0, 1, 2, 3, 0x7F, 0x80, 0xFF, 0x100, 0x7FFF, 0x8000, 0xFFFF, (1 << 32) - 1, 1 << 32, H - 1, H, H + 1,
         M - 1, M, 0x0101010101010101, 0x8080808080808080, 0x8000800080008000, 0x0123456789ABCDEF)


def pseudo_random(seed, count):
    words = []
    for _ in range(count):
        seed = (seed + 0x9E3779B97F4A7C15) & M
        z = ((seed ^ (seed >> 30)) * 0xBF58476D1CE4E5B9) & M
        z = ((z ^ (z >> 27)) * 0x94D049BB133111EB) & M
        words.append(z ^ (z >> 31))
    return words


def vectors(arity):
    edges = EDGES if arity < 3 else (0, 1, 2, 0x80, H - 1, H, M - 1, M)
    words = pseudo_random(arity, 512 * arity)
    rows = list(itertools.product(edges, repeat=arity)) + [tuple(words[i:i + arity])
                                                           for i in range(0, len(words), arity)]
    if arity >= 2:
        # Equal, adjacent and complementary first operands (x + y = 2^64 - 1 or 2^64) exercise equality, borrow
        # and carry edges; the remaining inputs take both parities.
        for k, w in enumerate(words[:64]):
            rest = tuple((words[k + 64 + j] & ~1) | (k & 1) for j in range(arity - 2))
            rows += [(w, w) + rest, (w, (w + 1) & M) + rest, (w, M ^ w) + rest, (w, (M - w + 1) & M) + rest]
    return rows


def kernel(name):
    return json.loads((KERNELS / (name + ".json")).read_text())


def meaning_proof(problem, meaning, timeout_ms=60_000):
    """"proved" when Z3 shows that every output of the problem, in the checker's own encoding (`verify2._ast_smt`),
    equals the Z3 meaning on all inputs; otherwise a counterexample as {input: value}, or "unknown"."""
    import z3
    context = z3.Context()
    names = {name: z3.BitVec("in_" + name, 64, ctx=context) for name in problem["inputs"]}
    want = meaning(z3, context, *(names[name] for name in problem["inputs"]))
    got = [idioms.verify2._ast_smt(z3, output, names, context) for output in problem["outputs"]]
    if len(got) != len(want):
        return "unknown"
    solver = z3.Solver(ctx=context)
    solver.set(timeout=timeout_ms)
    solver.add(z3.Or([left != right for left, right in zip(got, want)]))
    answer = solver.check()
    if answer == z3.unsat:
        return "proved"
    if answer == z3.sat:
        model = solver.model()
        return {name: model.eval(value, model_completion=True).as_long() for name, value in names.items()}
    return "unknown"


def reference_disagreements(problem, reference):
    """Fixed vectors on which the problem's outputs, on the checker's concrete semantics, differ from the reference.
    A fast filter only: agreement here covers these vectors, not every input."""
    wrong = []
    for vector in vectors(len(problem["inputs"])):
        env = dict(zip(problem["inputs"], vector))
        got = tuple(idioms.verify2._ast_concrete(output, env) for output in problem["outputs"])
        want = reference(*vector)
        if got != (want if isinstance(want, tuple) else (want,)):
            wrong.append(vector)
    return wrong


def isa(target):
    return target.split("-")[0]


def outputs(problem):
    return problem["outputs"] if "outputs" in problem else [problem["expression"]]


def same_results(a, b, timeout_ms=60_000):
    """"same" when problem b computes problem a's output tuple under some bijective renaming of inputs, decided by
    Z3 after fixed vectors propose the renaming; otherwise "different", or "unknown" on a solver timeout."""
    import z3
    outs_a, outs_b = outputs(a), outputs(b)
    if len(a["inputs"]) != len(b["inputs"]) or len(outs_a) != len(outs_b):
        return "different"
    rows = vectors(len(a["inputs"]))[:256]
    concrete = idioms.verify2._ast_concrete
    seen_a = [tuple(concrete(o, dict(zip(a["inputs"], v))) for o in outs_a) for v in rows]
    verdict = "different"
    for order in itertools.permutations(range(len(a["inputs"]))):
        renaming = {b["inputs"][j]: a["inputs"][order[j]] for j in range(len(order))}
        if any(tuple(concrete(o, {n: env[renaming[n]] for n in b["inputs"]}) for o in outs_b) != want
               for env, want in ((dict(zip(a["inputs"], v)), w) for v, w in zip(rows, seen_a))):
            continue
        context = z3.Context()
        names = {n: z3.BitVec("in_" + n, 64, ctx=context) for n in a["inputs"]}
        smt = idioms.verify2._ast_smt
        solver = z3.Solver(ctx=context)
        solver.set(timeout=timeout_ms)
        solver.add(z3.Or([smt(z3, x, names, context) != smt(z3, y, {n: names[renaming[n]] for n in b["inputs"]},
                                                             context) for x, y in zip(outs_a, outs_b)]))
        answer = solver.check()
        if answer == z3.unsat:
            return "same"
        if answer != z3.sat:
            verdict = "unknown"
    return verdict


class IdiomKernels(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        entries, invalid = idioms.load_directory(CATALOGUE)
        if invalid:
            raise AssertionError(f"idiom catalogue has invalid entries: {invalid}")
        cls.idioms = {entry["name"]: entry for entry in entries}
        cls.kernels = {name: kernel(name) for name in REALIZES}

    def test_every_listed_kernel_is_in_the_library_and_names_what_it_realizes(self):
        for name, (_, realized) in REALIZES.items():
            if name in PROVIDED_ELSEWHERE:
                continue
            with self.subTest(kernel=name):
                summary = self.kernels[name]["summary"]
                self.assertIn("Realizes idiom", summary)
                for idiom, _ in realized:
                    self.assertIn(idiom, summary)
        recorded = sorted(path.stem for path in KERNELS.glob("*.json")
                          if "Realizes idiom" in json.loads(path.read_text())["summary"])
        self.assertEqual(recorded, sorted(set(REALIZES) - PROVIDED_ELSEWHERE))

    def test_realized_idioms_are_identities_never_negative_controls(self):
        for name, (_, realized) in REALIZES.items():
            for idiom, _ in realized:
                self.assertEqual((self.idioms[idiom]["kind"], self.idioms[idiom]["expected"]), ("identity", "holds"),
                                 (name, idiom))

    def test_no_kernel_computes_the_substitute_side_of_a_negative_control(self):
        # A control claims its lhs equals its rhs and is refuted; these kernels may compute a control's lhs (the
        # meaning, such as the signed minimum) but never its rhs (the substitute that the control shows is wrong).
        controls = [entry for entry in self.idioms.values() if entry["kind"] == "negative-control"]
        self.assertEqual(len(controls), 18)
        for name in REALIZES:
            covered, undecided = idioms.kernel_coverage(controls, idioms._kernel_functions(KERNELS / (name + ".json")))
            self.assertEqual(undecided, [], name)
            self.assertEqual([row for row in covered if row["side"] == "rhs"], [], name)

    def test_each_kernel_is_a_proposal_whose_grammar_is_its_own_instructions_in_order(self):
        targets = idioms._machine("targets")
        for name, value in self.kernels.items():
            if name in PROVIDED_ELSEWHERE:
                continue
            with self.subTest(kernel=name):
                problem = value["problem"]
                self.assertEqual(value["route"], "proposal")
                self.assertEqual(targets.encode_program(problem["target"], problem["grammar"], limits=idioms._machine("model").limits(problem)).hex(), value["code_hex"])
                self.assertEqual(problem["max_instructions"], len(problem["grammar"]))
                self.assertEqual(value["cost"]["instructions"], len(problem["grammar"]))
                if "search over its own" in value["summary"]:
                    self.assertIn(f"search over its own {len(problem['grammar'])} instructions", value["summary"])

    def test_each_problem_agrees_with_the_python_reference_on_fixed_vectors(self):
        # A fast filter before the proofs below; it covers only these vectors.
        for name, (reference, _) in REALIZES.items():
            with self.subTest(kernel=name):
                self.assertEqual(reference_disagreements(self.kernels[name]["problem"], reference), [])

    def test_each_problem_is_proved_equal_to_its_meaning(self):
        self.assertEqual(set(Z3_MEANING), {reference for reference, _ in REALIZES.values()})
        for name, (reference, _) in REALIZES.items():
            with self.subTest(kernel=name):
                self.assertEqual(meaning_proof(self.kernels[name]["problem"], Z3_MEANING[reference]), "proved")

    def test_a_planted_wrong_meaning_is_refuted(self):
        planted = copy.deepcopy(self.kernels["signed-difference-or-zero-x86"]["problem"])
        planted["outputs"] = json.loads(json.dumps(planted["outputs"]).replace('"sle"', '"ule"'))
        self.assertNotEqual(reference_disagreements(planted, signed_difference_or_zero), [])
        self.assertIsInstance(meaning_proof(planted, signed_difference_or_zero_z3), dict)
        planted = copy.deepcopy(self.kernels["add-with-carry-in-carry-out-x86"]["problem"])
        planted["outputs"] = planted["outputs"][:1] + [["ult", ["add", ["input", "x"], ["input", "y"]], ["input", "x"]]]
        self.assertNotEqual(reference_disagreements(planted, add_with_carry), [])
        self.assertIsInstance(meaning_proof(planted, add_with_carry_z3), dict)
        # x is a nonzero power of two: wrong at x = 0 only.
        planted = copy.deepcopy(self.kernels["is-power-of-two-or-zero-x86"]["problem"])
        planted["outputs"] = [["and", planted["outputs"][0], ["ult", ZERO, ["input", "x"]]]]
        self.assertEqual(meaning_proof(planted, zero_or_power_of_two_z3), {"x": 0})
        # The rightmost 1-bit and every bit below it, instead of the rightmost 0-bit.
        planted = copy.deepcopy(self.kernels["lowest-clear-bit-and-below-mask-x86"]["problem"])
        planted["outputs"] = [["xor", ["input", "x"], ["sub", ["input", "x"], ONE]]]
        self.assertIsInstance(meaning_proof(planted, lowest_clear_and_below_z3), dict)

    def test_the_proof_finds_an_error_that_the_fixed_vectors_miss(self):
        k = 0x5DEECE66D1234567
        planted = copy.deepcopy(self.kernels["transfer-of-sign-x86"]["problem"])
        planted["outputs"] = [["ite", ["eq", ["input", "x"], ["const", str(k)]], ZERO, planted["outputs"][0]]]
        self.assertEqual(reference_disagreements(planted, transfer_of_sign), [])
        self.assertEqual(meaning_proof(planted, transfer_of_sign_z3)["x"], k)

    def idiom_sides_written(self, problem):
        """(output, idiom, side) for each problem output written as a side of an instance of any catalogue idiom, after
        `normal_form` on both."""
        texts = {}
        for idiom, entry in self.idioms.items():
            for case in idioms.instances(entry):
                for side in ("lhs", "rhs"):
                    texts.setdefault(json.dumps(normal_form(case[side])), set()).add((idiom, side))
        return sorted((index, idiom, side) for index, output in enumerate(problem["outputs"])
                      for idiom, side in texts.get(json.dumps(normal_form(output)), ()))

    def test_only_the_listed_problems_are_written_as_an_idiom_side(self):
        for name in REALIZES:
            expected = ([(0, WRITTEN_AS_THE_OTHER_SIDE[name], "rhs")] if name in WRITTEN_AS_THE_OTHER_SIDE else
                        [(0, WRITTEN_AS_THE_MEANING_SIDE[name], "lhs")] if name in WRITTEN_AS_THE_MEANING_SIDE else [])
            with self.subTest(kernel=name):
                self.assertEqual(self.idiom_sides_written(self.kernels[name]["problem"]), expected)

    def test_the_listed_problems_are_classified_by_the_side_the_bytes_compute(self):
        for name, idiom in {**WRITTEN_AS_THE_OTHER_SIDE, **WRITTEN_AS_THE_MEANING_SIDE}.items():
            with self.subTest(kernel=name):
                covered, undecided = idioms.kernel_coverage(
                    [self.idioms[idiom]], idioms._kernel_functions(KERNELS / (name + ".json")))
                self.assertEqual(undecided, [])
                sides = {row["side"] for row in covered}
                # The other-side problems: the bytes compute the lhs too, so the checker re-decides lhs == rhs.
                self.assertEqual(sides, {"lhs", "rhs"} if name in WRITTEN_AS_THE_OTHER_SIDE else {"lhs"})

    def test_a_problem_copied_from_an_idiom_and_lightly_rewritten_is_flagged(self):
        def commuted(node):
            if node[0] in ("input", "const"):
                return node
            if node[0] in ("shl", "lshr", "ashr"):
                return [node[0], commuted(node[1]), node[2]]
            parts = [commuted(part) for part in node[1:]]
            return [node[0]] + (parts[::-1] if node[0] in COMMUTATIVE else parts)

        transfer = self.idioms["transfer-of-sign"]
        planted = {"inputs": ["x", "y"], "outputs": [copy.deepcopy(transfer["rhs"])]}
        self.assertEqual(self.idiom_sides_written(planted), [(0, "transfer-of-sign", "rhs")])
        planted["outputs"] = [commuted(transfer["rhs"])]
        self.assertNotEqual(planted["outputs"], [transfer["rhs"]])
        self.assertEqual(self.idiom_sides_written(planted), [(0, "transfer-of-sign", "rhs")])
        # The lhs with its inner selects negated: ite(x < 0, a, b) as ite((x < 0) == 0, b, a).
        lhs = copy.deepcopy(transfer["lhs"])
        for branch in (2, 3):
            lhs[branch] = ["ite", ["eq", lhs[branch][1], ZERO], lhs[branch][3], lhs[branch][2]]
        planted["outputs"] = [lhs]
        self.assertEqual(self.idiom_sides_written(planted), [(0, "transfer-of-sign", "lhs")])
        # x ^ (x + 1) with x + 1 written as 0 - ~x and the operands swapped.
        planted = {"inputs": ["x"], "outputs": [["xor", ["sub", ZERO, ["not", ["input", "x"]]], ["input", "x"]]]}
        self.assertEqual(self.idiom_sides_written(planted), [(0, "lowest-clear-bit-and-below-mask", "lhs")])

    def test_each_kernel_computes_the_idiom_sides_it_realizes(self):
        for name, (_, realized) in REALIZES.items():
            functions = idioms._kernel_functions(KERNELS / (name + ".json"))
            for idiom, sides in realized:
                with self.subTest(kernel=name, idiom=idiom):
                    covered, undecided = idioms.kernel_coverage([self.idioms[idiom]], functions)
                    self.assertEqual(undecided, [])
                    self.assertTrue(set(sides) <= {row["side"] for row in covered}, covered)

    def test_a_planted_wrong_link_is_not_covered(self):
        functions = idioms._kernel_functions(KERNELS / "smin-x86.json")
        covered, undecided = idioms.kernel_coverage([self.idioms["signed-maximum-by-mask"]], functions)
        self.assertEqual((covered, undecided), ([], []))
        functions = idioms._kernel_functions(KERNELS / "conditional-negate-x86.json")
        covered, _ = idioms.kernel_coverage([self.idioms["conditional-negate"]], functions)
        self.assertEqual({row["side"] for row in covered}, {"lhs"})  # (x ^ -f) + f differs once f > 1

    def test_no_other_entry_for_the_same_isa_computes_the_same_results(self):
        library = {path.stem: json.loads(path.read_text())["problem"] for path in sorted(KERNELS.glob("*.json"))}
        for name, value in self.kernels.items():
            problem = value["problem"]
            for other, theirs in library.items():
                if other == name or isa(theirs["target"]) != isa(problem["target"]):
                    continue
                with self.subTest(kernel=name, other=other):
                    self.assertEqual(same_results(problem, theirs), "different")

    def test_the_duplicate_check_finds_a_renamed_copy(self):
        smin = self.kernels["smin-x86"]["problem"]
        renamed = json.loads(json.dumps(smin).replace('"x"', '"b"').replace('"y"', '"a"'))
        renamed["inputs"] = ["a", "b"]
        self.assertEqual(same_results(smin, renamed), "same")
        self.assertEqual(same_results(smin, kernel("smax-x86")["problem"]), "different")


if __name__ == "__main__":
    unittest.main()
