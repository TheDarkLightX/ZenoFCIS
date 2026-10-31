"""Library kernels that realize machine-word idioms: each problem states the idiom's meaning, not its trick.

Each kernel below was proposed for one idiom of `test-data/machine-code/idioms` and admitted through the library
route (checker verdict at the recorded cost, `library add`, the calling-convention gate). These tests check what
the library check does not: that every problem agrees with a reference written here from the meaning, that the
kernel computes the idiom sides it is recorded as realizing (Z3), that its problem text is not the idiom's own
text, that it is recorded as a proposal, and that no other entry for the same ISA computes the same results.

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


def reference_disagreements(problem, reference):
    """Vectors on which the problem's outputs, on the checker's concrete semantics, differ from the reference."""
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
            with self.subTest(kernel=name):
                summary = self.kernels[name]["summary"]
                self.assertIn("Realizes idiom", summary)
                for idiom, _ in realized:
                    self.assertIn(idiom, summary)
        recorded = sorted(path.stem for path in KERNELS.glob("*.json")
                          if "Realizes idiom" in json.loads(path.read_text())["summary"])
        self.assertEqual(recorded, sorted(REALIZES))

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
            with self.subTest(kernel=name):
                problem = value["problem"]
                self.assertEqual(value["route"], "proposal")
                self.assertEqual(targets.encode_program(problem["target"], problem["grammar"]).hex(), value["code_hex"])
                self.assertEqual(problem["max_instructions"], len(problem["grammar"]))
                self.assertEqual(value["cost"]["instructions"], len(problem["grammar"]))
                if "search over its own" in value["summary"]:
                    self.assertIn(f"search over its own {len(problem['grammar'])} instructions", value["summary"])

    def test_each_problem_agrees_with_a_reference_written_from_the_meaning(self):
        for name, (reference, _) in REALIZES.items():
            with self.subTest(kernel=name):
                self.assertEqual(reference_disagreements(self.kernels[name]["problem"], reference), [])

    def test_a_planted_wrong_meaning_disagrees_with_its_reference(self):
        planted = copy.deepcopy(self.kernels["signed-difference-or-zero-x86"]["problem"])
        planted["outputs"] = json.loads(json.dumps(planted["outputs"]).replace('"sle"', '"ule"'))
        self.assertNotEqual(reference_disagreements(planted, signed_difference_or_zero), [])
        planted = copy.deepcopy(self.kernels["add-with-carry-in-carry-out-x86"]["problem"])
        planted["outputs"] = planted["outputs"][:1] + [["ult", ["add", ["input", "x"], ["input", "y"]], ["input", "x"]]]
        self.assertNotEqual(reference_disagreements(planted, add_with_carry), [])

    def copied_idiom_text(self, problem, realized):
        """Outputs of the problem written exactly as a side of an instance of a realized idiom."""
        texts = {json.dumps(case[side]) for idiom, _ in realized
                 for case in idioms.instances(self.idioms[idiom]) for side in ("lhs", "rhs")}
        return [output for output in problem["outputs"] if json.dumps(output) in texts]

    def test_each_problem_is_not_written_as_the_idiom_text(self):
        for name, (_, realized) in REALIZES.items():
            with self.subTest(kernel=name):
                self.assertEqual(self.copied_idiom_text(self.kernels[name]["problem"], realized), [])

    def test_a_problem_copied_from_the_idiom_trick_is_flagged(self):
        planted = copy.deepcopy(self.kernels["transfer-of-sign-x86"]["problem"])
        planted["outputs"] = [copy.deepcopy(self.idioms["transfer-of-sign"]["rhs"])]
        self.assertEqual(len(self.copied_idiom_text(planted, REALIZES["transfer-of-sign-x86"][1])), 1)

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
