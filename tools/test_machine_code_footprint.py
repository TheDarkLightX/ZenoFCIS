"""Controls for the exact footprint pruning of machine-code search."""
from itertools import product
import json
from pathlib import Path
import random
import unittest
from unittest.mock import patch

from machine_code import model as profile_model
from machine_code import footprint, profile2, profile3, verify, verify2, verify3
from machine_code.session import _grammar
from machine_code.targets import encode_program

DATA = Path(__file__).resolve().parents[1] / "test-data/machine-code"
MEMORY = ("swap-words-x86", "load-add-store-x86", "copy2-sum-x86",
          "swap-words-rv64i", "load-add-store-rv64i", "copy2-sum-rv64i")
MASK = (1 << 64) - 1


def load(name):
    return json.loads((DATA / name).read_text())


def memory_problem(name):
    return json.loads((DATA / "memory-kernels" / (name + ".json")).read_text())["problem"]


def behaviour(problem, code, states):
    """Observed results on fixed entry states; a statically refused candidate has its own value.

    For profile 3 the observed values are the results and every read-write region word.
    """
    rows = []
    try:
        for state in states:
            if problem["schema"] == profile3.SCHEMA:
                registers, flags, memory = state
                final, _, regions = verify3.execute(problem, code, registers, flags, memory)
                writable = [r["name"] for r in problem["regions"] if r["access"] == "read-write"]
                rows.append((tuple(final[n] for n in verify3.RESULTS[problem["target"]][:len(problem["outputs"])]),
                             tuple(tuple(regions[n]) for n in writable)))
                continue
            registers, flags = state
            if problem["schema"] == profile2.SCHEMA:
                final, _ = verify2.execute(problem["target"], code, registers, flags, limits=verify2.limits_for(problem["schema"]))
                rows.append(tuple(final[n] for n in sorted(footprint.observed(problem))))
            else:
                arguments = ("rdi", "rsi") if problem["target"] == verify.X86 else ("a0", "a1")
                initial = {n: registers[n] for n in verify._SCRATCH[problem["target"]]}
                rows.append(verify.run_concrete(problem["target"], code,
                                                {"x": registers[arguments[0]], "y": registers[arguments[1]]}, initial, limits=verify.limits_for(problem["schema"])))
    except ValueError:
        return "refused"
    return tuple(rows)


def entry_states(problem, count=24):
    generator = random.Random(20261030)
    if problem["schema"] == profile3.SCHEMA:
        special = (0, 1, MASK, 1 << 63)
        word = lambda row: special[row] if row < 4 else generator.getrandbits(64)
        x86 = problem["target"] == verify3.X86
        return [({n: word(row) for n in verify3.REGISTERS[problem["target"]]},
                 {f: generator.getrandbits(1) for f in verify3.FLAGS} if x86 else None,
                 {r["name"]: [word(row) for _ in range(r["words"])] for r in problem["regions"]})
                for row in range(count)]
    if problem["schema"] == profile2.SCHEMA:
        names, flags = verify2.REGISTERS[problem["target"]], verify2.FLAGS
    else:
        names, flags = (*verify._SCRATCH[problem["target"]],
                        *(("rdi", "rsi") if problem["target"] == verify.X86 else ("a0", "a1"))), ()
    x86 = problem["target"] in (verify.X86, verify2.X86)
    special = (0, 1, MASK, 1 << 63)
    states = []
    for row in range(count):
        registers = {n: (special[row] if row < 4 else generator.getrandbits(64)) for n in names}
        states.append((registers, {f: generator.getrandbits(1) for f in flags} if x86 and flags else None))
    return states


def least_ranks(problem):
    """(cheapest kept member, cheapest member overall, skipped counts) per concrete behaviour class."""
    grammar = _grammar(problem)
    terminal = encode_program(problem["target"], [], limits=profile_model.limits(problem))
    pruner = footprint.Pruner(problem, grammar)
    # Lost-input pruning drops only non-equivalent candidates, whole classes of them; it has its own test.
    pruner.required = frozenset()
    states = entry_states(problem)
    first, second = ("bytes", "instructions") if problem["objective"] == "bytes" else ("instructions", "bytes")
    best_all, best_kept, skipped = {}, {}, {}
    for length in range(problem["max_instructions"] + 1):
        kept = set(footprint.sequences(len(grammar), length, pruner.judge, skipped))
        for choices in product(range(len(grammar)), repeat=length):
            code = b"".join(grammar[i] for i in choices) + terminal
            key = behaviour(problem, code, states)
            costs = {"bytes": len(code), "instructions": len(choices)}
            rank = (costs[first], costs[second], code.hex())
            best_all[key] = min(best_all.get(key, rank), rank)
            if choices in kept:
                best_kept[key] = min(best_kept.get(key, rank), rank)
    return best_kept, best_all, skipped


class FootprintTests(unittest.TestCase):
    def test_footprints_follow_the_checker_semantics(self):
        prints = dict(zip(map(tuple, load("add128-x86.json")["grammar"]), footprint.footprints(load("add128-x86.json"))))
        adc = prints[("adc", "rdx", "rcx")]
        self.assertEqual(adc.reads, {"cf", "rcx", "rdx"})
        self.assertIn("cf", adc.writes)
        self.assertNotIn("cf", adc.overwrites, "the new carry depends on the old one")
        self.assertEqual(prints[("mov", "rax", "rdi")], footprint.Footprint(frozenset({"rdi"}), frozenset({"rax"}),
                                                                         frozenset({"rax"}),
                                                                         (("rax", frozenset({"rdi"})),)))
        self.assertEqual(prints[("nop",)], footprint.Footprint(frozenset(), frozenset(), frozenset()))
        umin = dict(zip(map(tuple, load("umin-x86.json")["grammar"]), footprint.footprints(load("umin-x86.json"))))
        self.assertEqual(umin[("cmova", "rax", "rsi")].reads, {"cf", "zf", "rax", "rsi"})
        self.assertEqual(umin[("cmova", "rax", "rsi")].overwrites, frozenset(), "a conditional move keeps the old value")
        rv = dict(zip(map(tuple, load("add128-rv64i.json")["grammar"]), footprint.footprints(load("add128-rv64i.json"))))
        self.assertEqual(rv[("sltu", "t0", "a0", "a2")].overwrites, {"t0"})

    def test_an_underivable_footprint_is_never_pruned_against(self):
        problem = load("add64-x86.json")
        pruner = footprint.Pruner(problem, _grammar(problem))
        pruner.prints = [None] * len(pruner.prints)
        pruner.order = [[False] * len(pruner.prints) for _ in pruner.prints]
        self.assertIsNone(pruner.judge([4, 4], 2))

    def test_skipping_keeps_every_behaviour_at_its_least_cost_and_bytes(self):
        """Concrete classes on fixed entry states: the cheapest kept member equals the cheapest member overall."""
        x, y = ["input", "x"], ["input", "y"]
        flags = {"schema": profile2.SCHEMA, "target": verify2.X86, "inputs": ["x", "y"],
                 "outputs": [["add", x, y], ["ult", x, y]], "max_instructions": 3, "objective": "bytes",
                 "grammar": [["mov", "rax", "rdi"], ["add", "rax", "rsi"], ["cmp", "rdi", "rsi"], ["setb", "rdx"]]}
        # Both results observed, so neither order of the two flag writers is dead; only the order decides the carry.
        both = {**flags, "grammar": [["add", "rdx", "rsi"], ["add", "rax", "rdi"], ["setb", "rax"]]}
        # Operand-swapped RV64I additions have equal final states, so one of each pair is a duplicate.
        swapped = {**load("add128-rv64i.json"),
                   "grammar": [["add", "a0", "a0", "a2"], ["add", "a0", "a2", "a0"], ["sltu", "t0", "a0", "a2"],
                               ["add", "a1", "a1", "a3"], ["add", "a1", "a3", "a1"], ["add", "a1", "a1", "t0"]]}
        # Shifts (count 1 and greater), undefined flags after imul, conditional moves and partial setcc writes.
        shifts = {**flags, "outputs": [["lshr", x, 1], ["ult", x, y]],
                  "grammar": [["mov", "rax", "rdi"], ["shr", "rax", 1], ["sar", "rax", 2], ["shl", "rax", 1],
                              ["imul", "rax", "rsi"], ["cmp", "rdi", "rsi"], ["cmove", "rax", "rsi"], ["setb", "rdx"]]}
        skipped_total = 0
        for name in ("add128-x86.json", "add128-rv64i.json", "umin-x86.json", "add64-x86.json", "add64-rv64i.json",
                     flags, both, swapped, shifts, {**shifts, "objective": "instructions"}, *MEMORY):
            problem = (memory_problem(name) if name in MEMORY else load(name)) if isinstance(name, str) else name
            name = name if isinstance(name, str) else "synthetic-" + "-".join(map(str, name["grammar"][1][:2]))
            problem["max_instructions"] = min(problem["max_instructions"], 3)
            best_kept, best_all, skipped = least_ranks(problem)
            with self.subTest(problem=name):
                self.assertEqual(best_kept, best_all)
            skipped_total += sum(skipped.values())
        self.assertGreater(skipped_total, 500)

    def test_memory_footprints_name_region_words_bases_and_admission(self):
        problem = memory_problem("swap-words-x86")
        prints = dict(zip(map(tuple, problem["grammar"]), footprint.footprints(problem)))
        load_word = prints[("load", "rax", "rdi", 0)]
        self.assertEqual(load_word.reads, {"p[0]", "rdi", "based:rdi"})
        self.assertEqual(load_word.writes, {"rax", "admitted:load rax rdi 0"})
        store = prints[("store", "rdi", 8, "rax")]
        self.assertEqual(store.reads, {"rax", "rdi", "based:rdi"})
        self.assertEqual(store.writes, {"p[1]", "admitted:store rdi 8 rax"})
        self.assertIn("p[1]", store.overwrites)
        self.assertLessEqual({"p[0]", "p[1]", "admitted:store rdi 8 rax"}, footprint.observed(problem))

    def test_a_store_footprint_missing_its_region_word_write_loses_behaviours(self):
        """Negative control: the exactness check must notice a store whose region-word write is omitted."""
        real = footprint._profile3
        def omitted(z, context, problem, form):
            derived, values, declared = real(z, context, problem, form)
            words = frozenset(w for w in derived.writes if "[" in w) if form[0] == "store" else frozenset()
            sources = tuple((location, used) for location, used in derived.sources if location not in words)
            return (footprint.Footprint(derived.reads, derived.writes - words, derived.overwrites - words, sources),
                    values, declared)
        problem = memory_problem("swap-words-x86")
        problem["max_instructions"] = 3
        with patch.object(footprint, "_profile3", omitted):
            best_kept, best_all, _ = least_ranks(problem)
        self.assertNotEqual(best_kept, best_all)

    def test_admission_history_blocks_reordering_and_merging_around_memory_bases(self):
        """Review counterexamples: `or rdi, rdi` leaves rdi's value but makes a later access through rdi refuse."""
        base = {"schema": profile3.SCHEMA, "target": verify3.X86, "inputs": ["x"],
                "regions": [{"name": "m", "base": "rdi", "words": 1, "access": "read-only"}],
                "outputs": [["add", ["initial", "m", 0], ["input", "x"]]], "memory": {},
                "max_instructions": 3, "objective": "bytes"}
        order = {**base, "grammar": [["load", "rax", "rdi", 0], ["or", "rdi", "rdi"], ["adc", "rax", "rsi"]]}
        merged = {**base, "grammar": [["test", "rdi", "rdi"], ["or", "rdi", "rdi"], ["load", "rax", "rdi", 0],
                                      ["adc", "rax", "rsi"]]}
        for problem in (order, merged):
            best_kept, best_all, _ = least_ranks(problem)
            self.assertEqual(best_kept, best_all)
        grammar = _grammar(order)
        pruner = footprint.Pruner(order, grammar)
        self.assertIn((0, 1, 2), set(footprint.sequences(len(grammar), 3, pruner.judge, {})),
                      "the only equivalent kernel is kept")
        self.assertFalse(footprint.analyse(merged)[1], "test and or differ in admission history")

    def test_operand_swapped_duplicates_are_found_by_proof(self):
        problem = {**load("add128-rv64i.json"),
                   "grammar": [["add", "a0", "a0", "a2"], ["add", "a0", "a2", "a0"], ["sub", "a1", "a1", "a3"],
                               ["sub", "a1", "a3", "a1"]]}
        _, dominated, _ = footprint.analyse(problem)
        encoded = _grammar(problem)
        self.assertEqual(len(dominated & {0, 1}), 1, "exactly one of the two additions is kept")
        self.assertEqual(min({0, 1} - dominated, key=lambda i: encoded[i]), min((0, 1), key=lambda i: encoded[i]))
        self.assertFalse(dominated & {2, 3}, "subtraction does not commute")

    def test_required_inputs_are_semantic(self):
        x, y = ["input", "x"], ["input", "y"]
        problem = {"schema": profile2.SCHEMA, "target": verify2.X86, "inputs": ["x", "y"],
                   "outputs": [["xor", ["xor", x, x], y]], "max_instructions": 2, "objective": "instructions",
                   "grammar": [["mov", "rdi", "rsi"], ["mov", "rax", "rdi"]]}
        self.assertEqual(footprint.analyse(problem)[2], {"rsi"}, "x occurs only syntactically")
        # The only kernel overwrites x's register first; a syntactic notion of "required" would prune it.
        grammar = _grammar(problem)
        pruner = footprint.Pruner(problem, grammar)
        self.assertIn((0, 1), set(footprint.sequences(len(grammar), 2, pruner.judge, {})))
        pruner.required = frozenset({"rdi", "rsi"})
        self.assertNotIn((0, 1), set(footprint.sequences(len(grammar), 2, pruner.judge, {})))

    def test_every_lost_candidate_is_refuted_by_the_checker(self):
        refuted = 0
        for name in ("add128-x86.json", "add128-rv64i.json", "umin-x86.json"):
            problem = load(name)
            grammar = _grammar(problem)
            terminal = encode_program(problem["target"], [], limits=profile_model.limits(problem))
            pruner = footprint.Pruner(problem, grammar)
            self.assertTrue(footprint.analyse(problem)[2], name)
            checker = verify2 if problem["schema"] == profile2.SCHEMA else verify
            # Through each problem's full length, so the carry chains' own kernels are covered.
            for length in range(1, problem["max_instructions"] + 1):
                for choices in product(range(len(grammar)), repeat=length):
                    if not any(pruner.lost(list(choices[:k])) for k in range(1, length + 1)):
                        continue
                    verdict = checker.check(problem, b"".join(grammar[i] for i in choices) + terminal)
                    self.assertIn(verdict["status"], ("counterexample", "refused"), (name, choices))
                    refuted += 1
        self.assertGreater(refuted, 50)



class DominanceScreen(unittest.TestCase):
    """The fingerprint screen only skips Z3 for pairs that differ on a fixed entry assignment, so the dominated set is
    the one the unscreened pairwise queries give (FINGERPRINT_SAMPLES = 0 makes every fingerprint equal)."""

    def palettes(self):
        x, y = ["input", "x"], ["input", "y"]
        rv = {"schema": profile2.SCHEMA, "target": profile2.TARGETS[1], "inputs": ["x", "y"], "outputs": [["and", x, y]],
              "grammar": [["and", "a0", "a0", "a1"], ["and", "a0", "a1", "a0"], ["or", "a0", "a0", "a1"],
                          ["or", "a0", "a1", "a0"], ["xor", "a0", "a0", "a1"], ["addi", "a0", "a0", 0],
                          ["or", "a0", "a0", "zero"]],
              "max_instructions": 3, "objective": "bytes"}
        x86 = {"schema": profile2.SCHEMA, "target": profile2.TARGETS[0], "inputs": ["x", "y"], "outputs": [["and", x, y]],
               "grammar": [["mov", "rax", "rdi"], ["and", "rax", "rsi"], ["xor", "rax", "rax"], ["sub", "rax", "rax"],
                           ["or", "rax", "rsi"], ["mov", "rdx", "rsi"]],
               "max_instructions": 3, "objective": "bytes"}
        return rv, x86

    def test_the_screen_keeps_the_dominated_set(self):
        for problem in self.palettes():
            with self.subTest(target=problem["target"]):
                # The uncached analysis, so that each setting is really computed.
                screened = footprint._analyse(problem)[1]
                with patch.object(footprint, "FINGERPRINT_SAMPLES", 0):
                    unscreened = footprint._analyse(problem)[1]
                self.assertEqual(screened, unscreened)
        self.assertTrue(footprint.analyse(self.palettes()[0])[1], "the RV64 palette has commuted duplicates")

    def test_the_last_analysis_is_kept_and_returned_as_a_new_list(self):
        problem = self.palettes()[0]
        first = footprint.analyse(problem)
        first[0].append("changed by a caller")
        again = footprint.analyse(problem)
        self.assertEqual(again[0], footprint._analyse(problem)[0])
        self.assertEqual(again[1:], first[1:])

if __name__ == "__main__":
    unittest.main()
