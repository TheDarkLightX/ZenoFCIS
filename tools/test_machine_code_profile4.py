"""Profile-4 problem validator, canonical DAG, integer reference and profile-aware file reads (profile4.py, model.py).

No solver runs here. The worked contracts of the design (DESIGN.md v3, section 9) are fixtures: U256 mul_div floor,
ceiling and precondition variants with their zero-divisor, fitting, overflow and ceiling-only overflow vectors, the
isqrt let-DAG checked exhaustively on 16-bit inputs, and the co-packed layered table.
"""
from pathlib import Path
import copy
import math
import random
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from machine_code import model, profile4 as p4

X, R = p4.X86, p4.RV64
MASK = (1 << 64) - 1
U = 1 << 256


def c(width, value):
    return ["const", width, str(value & ((1 << width) - 1))]


def problem(outputs, inputs=("x", "y"), lets=(), requires=(), regions=(), tables=(), memory=None, target=X,
            features=(), secret=(), grammar="admitted", bound=64):
    return {"schema": p4.SCHEMA, "target": target, "features": list(features), "inputs": list(inputs),
            "regions": copy.deepcopy(list(regions)), "tables": copy.deepcopy(list(tables)),
            "let": [list(item) for item in lets], "requires": list(requires), "outputs": list(outputs),
            "memory": memory or {}, "secret": list(secret), "grammar": grammar, "max_instructions": bound,
            "objective": "bytes"}


def refused(test, value, reason):
    with test.assertRaises(ValueError) as caught:
        p4.validate_problem(value)
    test.assertTrue(str(caught.exception).startswith(reason), str(caught.exception))


def limbs(value, count=4):
    return [(value >> (64 * k)) & MASK for k in range(count)]


def concat_limbs(region):
    return ["concat", ["concat", ["initial", region, 3], ["initial", region, 2]],
            ["concat", ["initial", region, 1], ["initial", region, 0]]]


def mul_div(mode):
    """The U256 mul_div fixtures of DESIGN.md v3 section 9; status 0 ok, 1 zero divisor, 2 overflow."""
    lets = [["a", concat_limbs("ra")], ["b", concat_limbs("rb")], ["d", concat_limbs("rd")],
            ["p", ["mul", ["zext", 512, "a"], ["zext", 512, "b"]]], ["w", ["zext", 512, "d"]], ["z", ["eq", "d", c(256, 0)]]]
    if mode == "ceiling":
        lets += [["qfloor", ["udiv_or", "p", "w", c(512, 0)]], ["r", ["urem_or", "p", "w", c(512, 0)]],
                 ["q", ["add", "qfloor", ["zext", 512, ["not", ["eq", "r", c(512, 0)]]]]]]
    else:
        lets += [["q", ["udiv_or", "p", "w", c(512, 0)]]]
    lets += [["fits", ["ult", "q", c(512, U)]]]
    regions = [{"name": n, "base": b, "access": "read-only", "words": 4} for n, b in (("ra", "rdi"), ("rb", "rsi"),
                                                                                     ("rd", "rdx"))]
    regions.append({"name": "out", "base": "rcx", "access": "read-write", "words": 4})
    if mode == "precondition":
        return problem([c(64, 0)], inputs=(), lets=lets, regions=regions, requires=[["not", "z"], "fits"],
                       memory={"out": [["extract", 64 * k + 63, 64 * k, "q"] for k in range(4)]})
    lets += [["ok", ["and", ["not", "z"], "fits"]]]
    return problem([["ite", "z", c(64, 1), ["ite", "fits", c(64, 0), c(64, 2)]]], inputs=(), lets=lets,
                   regions=regions, memory={"out": [["ite", "ok", ["extract", 64 * k + 63, 64 * k, "q"], c(64, 0)]
                                                    for k in range(4)]})


def isqrt(width=64):
    """floor(sqrt(x)) by the restoring algorithm, one let per step value (DESIGN.md v3 section 9)."""
    steps = width // 2
    lets = [["s0", c(width, 0)], ["r0", "x" if width == 64 else ["zext", width, "x"]]]
    for k in range(steps):
        b = c(width, 1 << (width - 2 - 2 * k))
        lets += [[f"t{k}", ["add", f"s{k}", b]], [f"c{k}", ["ule", f"t{k}", f"r{k}"]],
                 [f"s{k + 1}", ["ite", f"c{k}", ["add", ["lshr", f"s{k}", c(width, 1)], b], ["lshr", f"s{k}", c(width, 1)]]]]
        if k + 1 < steps:
            lets.append([f"r{k + 1}", ["ite", f"c{k}", ["sub", f"r{k}", f"t{k}"], f"r{k}"]])
    return problem([f"s{steps}"], inputs=["x"], lets=lets, target=R)


def decision_tables(seed=7):
    """table2.decision16 shape: t1 (1,024 16-bit block offsets, multiples of 64 below 896) and t2 (896 bytes)."""
    rng = random.Random(seed)
    t1 = [str(64 * rng.randrange(14)) for _ in range(1024)]
    t2 = [str(rng.randrange(256)) for _ in range(896)]
    return [{"name": "t1", "width": 16, "entries": t1}, {"name": "t2", "width": 8, "entries": t2}]


def layered():
    spec = ["zext", 64, ["lookup", "t2", ["add", ["lookup", "t1", ["extract", 15, 6, "x"]],
                                          ["zext", 16, ["extract", 5, 0, "x"]]]]]
    regions = [{"name": "tabs", "base": "rsi", "access": "constant", "layout": [["t1", 0], ["t2", 2048]]}]
    return problem([spec], inputs=["x"], regions=regions, tables=decision_tables())


class Schema(unittest.TestCase):
    def test_closed_fields_schema_target_and_features(self):
        good = problem([["add", "x", "y"]])
        p4.validate_problem(good)
        refused(self, dict(good, extra=1), "machine problem fields differ")
        refused(self, dict(good, target="x86_64-sysv-memory/3"), "unsupported machine problem schema")
        refused(self, dict(good, features=["popcnt", "adx"]), "features are sorted")
        refused(self, dict(good, features=["m"]), "features are sorted")
        p4.validate_problem(dict(good, target=R, features=["m", "zbb"]))

    def test_names_cycles_and_unused_lets(self):
        refused(self, problem(["t"], lets=[["t", ["add", "u", "x"]], ["u", ["add", "t", "x"]]]),
                "LetUsedBeforeDefinition:u")
        refused(self, problem(["t"], lets=[["t", ["add", "t", "x"]]]), "LetUsedBeforeDefinition:t")
        refused(self, problem(["q"]), "UnknownName:q")
        refused(self, problem(["x"], lets=[["x", c(64, 1)]]), "DuplicateName:x")
        refused(self, problem(["t"], lets=[["t", c(64, 1)], ["spare", c(64, 2)]]), "UnusedLet:spare")
        refused(self, problem(["x"], tables=[{"name": "t", "width": 8, "entries": ["1"]}]), "UnusedTable:t")

    def test_widths_and_construction_rules(self):
        refused(self, problem([["add", "x", c(32, 1)]]), "add operands differ in width")
        refused(self, problem([c(64, 0)[:2] + ["18446744073709551616"]]), "const must be a canonical decimal")
        refused(self, problem([["const", 64, "01"]]), "const must be a canonical decimal")
        refused(self, problem([["zext", 32, "x"]]), "zext cannot narrow")
        refused(self, problem([["zext", 64, ["extract", 64, 0, "x"]]]), "extract bits outside")
        refused(self, problem([["extract", 63, 0, ["concat", ["zext", 1000, "x"], ["zext", 64, "y"]]]]),
                "concat exceeds the width bound")
        refused(self, problem([["ite", "x", "x", "y"]]), "ite needs a width-1 condition")
        refused(self, problem([["eq", "x", "y"]]), "outputs are width-64")
        refused(self, problem(["x"], requires=["x"]), "requires holds width-1")
        refused(self, problem([["const", 1025, "0"]]), "const width out of range")
        p4.validate_problem(problem([["extract", 63, 0, ["zext", 1024, "x"]]]))

    def test_requires_is_total(self):
        refused(self, problem(["x"], requires=[["eq", ["udiv", "x", "y"], c(64, 1)]]), "PartialOperatorInRequires")
        refused(self, problem(["t"], lets=[["t", ["udiv", "x", "y"]]], requires=[["eq", "t", c(64, 1)]]),
                "PartialOperatorInRequires")
        p4.validate_problem(problem(["x"], requires=[["eq", ["udiv_or", "x", "y", c(64, 0)], c(64, 1)]]))

    def test_regions_memory_secret(self):
        rw = {"name": "out", "base": "rdx", "access": "read-write", "words": 2}
        refused(self, problem(["x"], regions=[rw]), "memory gives the final contents")
        refused(self, problem(["x"], regions=[rw], memory={"out": ["x"]}), "memory gives one expression")
        p4.validate_problem(problem([], regions=[rw], memory={"out": ["x", "y"]}))
        refused(self, problem([], inputs=("x",)), "a problem needs a result")
        refused(self, problem(["x"], secret=["nope"]), "secret names inputs")
        refused(self, problem(["x"], inputs=("a", "b", "c", "d", "e", "x"), regions=[dict(rw, base="r9")],
                              memory={"out": ["x", "x"]}), "word inputs and region bases")
        refused(self, problem(["x"], inputs=("x",), regions=[{"name": "a", "base": "rsi", "access": "read-only", "words": 1},
                                                             {"name": "b", "base": "rsi", "access": "read-only", "words": 1}]),
                "each region names a distinct argument register")


class Bounds(unittest.TestCase):
    def test_region_words_at_limit_minus_one_limit_and_plus_one(self):
        for words, ok in ((model.V4_MAX_REGION_WORDS - 1, True), (model.V4_MAX_REGION_WORDS, True),
                          (model.V4_MAX_REGION_WORDS + 1, False)):
            value = problem([["initial", "buf", 0]], inputs=("x",),
                            regions=[{"name": "buf", "base": "rsi", "access": "read-only", "words": words}])
            if ok:
                p4.validate_problem(value)
            else:
                refused(self, value, "region words outside")

    def test_table_entries_at_limit_minus_one_limit_and_plus_one(self):
        for count, ok in ((model.V4_MAX_TABLE_ENTRIES - 1, True), (model.V4_MAX_TABLE_ENTRIES, True),
                          (model.V4_MAX_TABLE_ENTRIES + 1, False)):
            value = problem([["zext", 64, ["lookup", "t", ["extract", 7, 0, "x"]]]], inputs=("x",),
                            tables=[{"name": "t", "width": 8, "entries": ["1"] * count}])
            if ok:
                p4.validate_problem(value)
            else:
                refused(self, value, "a table holds 1 to")
        refused(self, problem(["x"], tables=[{"name": "t", "width": 8, "entries": []}]), "a table holds 1 to")
        refused(self, problem(["x"], tables=[{"name": "t", "width": 8, "entries": ["256"]}]), "TableEntryOutsideWidth")

    def test_constant_layouts_are_bounded_before_allocation(self):
        table = [{"name": "t", "width": 8, "entries": ["1"]}]
        spec = [["zext", 64, ["lookup", "t", ["extract", 0, 0, "x"]]]]

        def layout(offset, entries=None):
            tables = table if entries is None else [{"name": "t", "width": 8, "entries": entries}]
            return problem(spec, inputs=("x",), tables=tables,
                           regions=[{"name": "k", "base": "rsi", "access": "constant", "layout": [["t", offset]]}])
        refused(self, layout(1 << 40), "ConstantImageTooLarge")
        refused(self, layout(-1), "LayoutOffsetInvalid")
        refused(self, layout(True), "LayoutOffsetInvalid")
        cap = model.V4_MAX_IMAGE_BYTES
        p4.validate_problem(layout(cap - 1))          # image of exactly the cap
        refused(self, layout(cap), "ConstantImageTooLarge")   # one byte over
        p4.validate_problem(layout(cap - 2))
        wide = [{"name": "t", "width": 16, "entries": ["1"]}]
        refused(self, problem(spec, inputs=("x",), tables=wide, regions=[{"name": "k", "base": "rsi",
                "access": "constant", "layout": [["t", 1]]}]), "LayoutOffsetInvalid")
        two = [{"name": "t", "width": 8, "entries": ["1", "2"]}, {"name": "u", "width": 8, "entries": ["3"]}]
        overlap = problem([["zext", 64, ["lookup", "t", ["extract", 0, 0, "x"]]]], inputs=("x",), tables=two,
                          regions=[{"name": "k", "base": "rsi", "access": "constant", "layout": [["t", 0], ["u", 1]]}])
        refused(self, overlap, "TableSpansOverlap")

    def test_specification_selection_at_limit_minus_one_limit_and_plus_one(self):
        """Lookups select through their table's image: a 4,096-word table and a 1-word table make any exact sum (the
        1-word table is always looked up at least once, since an unused table refuses)."""
        wide = {"name": "w", "width": 64, "entries": ["1"] * 4096}
        narrow = {"name": "n", "width": 64, "entries": ["1"]}
        bound = model.V4_MAX_SELECT_WORDS

        def spec(total):
            many, few = divmod(total - 1, 4096)
            few += 1
            terms = [["lookup", "w", ["extract", 11, 0, ["add", "x", c(64, k)]]] for k in range(many)]
            terms += [["lookup", "n", ["extract", 0, 0, ["and", ["add", "x", c(64, k)], c(64, 0)]]] for k in range(few)]
            lets, running = [], "x"
            for k, term in enumerate(terms):  # a let per step keeps every expression shallow
                lets += [[f"l{k:x}", term], [f"s{k:x}", ["xor", running, f"l{k:x}"]]]
                running = f"s{k:x}"
            return problem([running], inputs=("x",), lets=lets, tables=[wide, narrow])
        p4.validate_problem(spec(bound - 1))
        p4.validate_problem(spec(bound))
        refused(self, spec(bound + 1), "SelectionBoundExceeded")

    def test_dag_nodes_at_limit_minus_one_limit_and_plus_one(self):
        for nodes, ok in ((model.V4_MAX_DAG_NODES - 1, True), (model.V4_MAX_DAG_NODES, True),
                          (model.V4_MAX_DAG_NODES + 1, False)):
            chain = [[f"t{k:x}", ["add", f"t{k - 1:x}" if k else "x", "x"]] for k in range(nodes - 1)]
            value = problem([chain[-1][0]], inputs=("x",), lets=chain)
            if ok:
                self.assertEqual(len(p4.compile_problem(p4.validate_problem(value)).nodes), nodes)
            else:
                refused(self, value, "specification DAG exceeds its node bound")

    def test_body_instruction_bound_at_limit_minus_one_limit_and_plus_one(self):
        for bound, ok in ((model.V4_MAX_BODY_INSTRUCTIONS - 1, True), (model.V4_MAX_BODY_INSTRUCTIONS, True),
                          (model.V4_MAX_BODY_INSTRUCTIONS + 1, False)):
            value = problem(["x"], bound=bound)
            if ok:
                p4.validate_problem(value)
            else:
                refused(self, value, "max_instructions must be an integer within")

    def test_problem_file_bound_at_limit_minus_one_limit_and_plus_one(self):
        def sized(target):
            """A valid problem whose canonical encoding is exactly `target` bytes: a let chain xors 1,024-bit constants
            of ones into the input, and the last two constants' digit counts (1 to 309; 309 ones are below 2^1024)
            take up the remainder, since the size grows by one byte per digit."""
            def build(count, last, before):
                digits = [300] * count + [before, last]
                lets = [[f"s{k:05x}", ["xor", f"s{k - 1:05x}" if k else ["zext", 1024, "x"],
                                       ["const", 1024, "1" * d]]] for k, d in enumerate(digits)]
                return problem([["extract", 63, 0, lets[-1][0]]], inputs=("x",), lets=lets)
            step = len(model.canonical(build(1, 1, 1))) - len(model.canonical(build(0, 1, 1)))
            count = (target - len(model.canonical(build(0, 1, 1)))) // step
            need = target - len(model.canonical(build(count, 1, 1)))  # bytes for the two tuning constants, past 1 each
            last = min(need, 308)
            self.assertLessEqual(need - last, 308)
            candidate = build(count, 1 + last, 1 + need - last)
            self.assertEqual(len(model.canonical(candidate)), target)
            return candidate
        bound = model.V4_MAX_FILE_BYTES
        p4.validate_problem(sized(bound - 1))
        p4.validate_problem(sized(bound))
        refused(self, sized(bound + 1), "problem exceeds its encoded byte profile")


class Reference(unittest.TestCase):
    def evaluate(self, expr, env, width_inputs=64, inputs=("x", "y")):
        dag = p4.compile_problem(p4.validate_problem(problem([expr], inputs=inputs)))
        return dag.expected(env)[0][0]

    def test_operators_against_independent_formulas(self):
        rng = random.Random(4)
        signed = lambda v, w: v - (1 << w) if v >> (w - 1) else v
        for _ in range(200):
            x, y = rng.getrandbits(64), rng.choice([rng.getrandbits(64), rng.getrandbits(6), 0, 1, MASK, 1 << 63])
            env = {"x": x, "y": y}
            self.assertEqual(self.evaluate(["shl", "x", "y"], env), (x << y) & MASK if y < 64 else 0)
            self.assertEqual(self.evaluate(["ashr", "x", "y"], env), (signed(x, 64) >> min(y, 64)) & MASK)
            self.assertEqual(self.evaluate(["rotl", "x", "y"], env),
                             ((x << (y % 64)) | (x >> (64 - y % 64))) & MASK)
            if y:
                q = abs(signed(x, 64)) // abs(signed(y, 64))
                q = q if (signed(x, 64) < 0) == (signed(y, 64) < 0) else -q
                self.assertEqual(self.evaluate(["sdiv", "x", "y"], env), q & MASK)
                self.assertEqual(self.evaluate(["srem", "x", "y"], env), (signed(x, 64) - q * signed(y, 64)) & MASK)
            else:
                with self.assertRaises(p4.Undefined):
                    self.evaluate(["urem", "x", "y"], env)
            self.assertEqual(self.evaluate(["udiv_or", "x", "y", c(64, 9)], env), x // y if y else 9)
        # a rotate at a width that is not a power of two: rotl by 5 at width 3 is rotl by 2
        three = ["zext", 64, ["rotl", ["extract", 2, 0, "x"], c(3, 5)]]
        self.assertEqual(self.evaluate(three, {"x": 0b011, "y": 0}), 0b101)
        self.assertEqual(self.evaluate(["sdiv", "x", "y"], {"x": 1 << 63, "y": MASK}), 1 << 63)
        self.assertEqual(self.evaluate(["srem", "x", "y"], {"x": 1 << 63, "y": MASK}), 0)

    def test_lookup_is_strict_and_partial(self):
        value = problem([["zext", 64, ["lookup", "t", ["extract", 7, 0, "x"]]]], inputs=("x",),
                        tables=[{"name": "t", "width": 8, "entries": ["5", "6", "7"]}])
        dag = p4.compile_problem(p4.validate_problem(value))
        self.assertEqual(dag.expected({"x": 0x102})[0], [7])
        with self.assertRaises(p4.Undefined):
            dag.expected({"x": 3})
        # strict: an undefined node in an untaken branch is still undefined
        strict = problem([["ite", ["eq", "y", c(64, 0)], c(64, 0), ["udiv", "x", "y"]]])
        with self.assertRaises(p4.Undefined):
            p4.compile_problem(p4.validate_problem(strict)).expected({"x": 1, "y": 0})

    def test_canonical_digest_ignores_let_names_placement_and_sharing(self):
        shared = problem([["add", "t", "t"]], lets=[["t", ["mul", "x", "y"]]])
        inline = problem([["add", ["mul", "x", "y"], ["mul", "x", "y"]]])
        renamed = problem([["add", "u", "u"]], lets=[["v", ["mul", "x", "y"]], ["u", "v"]])
        digests = {p4.compile_problem(p4.validate_problem(p)).sha256() for p in (shared, inline, renamed)}
        self.assertEqual(len(digests), 1)
        other = problem([["add", ["mul", "y", "x"], ["mul", "x", "y"]]])
        self.assertNotIn(p4.compile_problem(p4.validate_problem(other)).sha256(), digests)
        hoisted = problem([["add", ["add", "x", c(64, 2)], "a"]], lets=[["a", ["add", "x", c(64, 1)]]])
        later = problem([["add", ["add", "x", c(64, 2)], ["add", "x", c(64, 1)]]])
        self.assertEqual(p4.compile_problem(p4.validate_problem(hoisted)).sha256(),
                         p4.compile_problem(p4.validate_problem(later)).sha256())

    def test_shared_node_counts_once(self):
        lets = [["t0", "x"]] + [[f"t{k}", ["add", f"t{k - 1}", f"t{k - 1}"]] for k in range(1, 200)]
        dag = p4.compile_problem(p4.validate_problem(problem(["t199"], inputs=("x",), lets=lets)))
        self.assertEqual(len(dag.nodes), 200)  # x and 199 additions; a tree would have 2^200 nodes
        self.assertEqual(dag.expected({"x": 3})[0], [(3 << 199) & MASK])


class Contracts(unittest.TestCase):
    def run_mul_div(self, mode, a, b, d):
        value = p4.validate_problem(mul_div(mode))
        dag = p4.compile_problem(value)
        env = p4.environment(value, {}, {"ra": limbs(a), "rb": limbs(b), "rd": limbs(d)})
        if mode == "precondition" and not dag.satisfies(env):
            return None
        status, memory = dag.expected(env)
        return status[0], sum(v << (64 * k) for k, v in enumerate(memory["out"]))

    def test_mul_div_fixtures(self):
        for mode in ("floor", "ceiling"):
            self.assertEqual(self.run_mul_div(mode, 5, 7, 0), (1, 0))                       # zero divisor
            self.assertEqual(self.run_mul_div(mode, U - 1, U - 1, 1), (2, 0))               # overflow
        self.assertEqual(self.run_mul_div("floor", 3, 4, 5), (0, 2))                        # fits
        self.assertEqual(self.run_mul_div("ceiling", 3, 4, 5), (0, 3))
        self.assertEqual(self.run_mul_div("floor", U - 2, U - 2, U - 3), (0, U - 1))        # floor fits ...
        self.assertEqual(self.run_mul_div("ceiling", U - 2, U - 2, U - 3), (2, 0))          # ... ceiling overflows
        self.assertEqual(self.run_mul_div("precondition", 3, 4, 5), (0, 2))
        self.assertIsNone(self.run_mul_div("precondition", 3, 4, 0))
        rng = random.Random(9)
        for _ in range(50):
            a, b, d = rng.getrandbits(256), rng.getrandbits(256), rng.getrandbits(rng.choice([8, 128, 256]))
            q = a * b // d if d else 0
            status = 1 if d == 0 else 0 if q < U else 2
            self.assertEqual(self.run_mul_div("floor", a, b, d), (status, q if status == 0 else 0))

    def test_isqrt_dag_exhaustive_on_16_bits(self):
        dag = p4.compile_problem(p4.validate_problem(isqrt()))
        for x in range(1 << 16):
            self.assertEqual(dag.expected({"x": x})[0][0], math.isqrt(x))
        rng = random.Random(5)
        for x in [rng.getrandbits(64) for _ in range(500)] + [MASK, 1 << 62, (1 << 32) ** 2 - 1]:
            self.assertEqual(dag.expected({"x": x})[0][0], math.isqrt(x))

    def test_layered_co_packed_table(self):
        value = p4.validate_problem(layered())
        dag = p4.compile_problem(value)
        tables = {t["name"]: [int(e) for e in t["entries"]] for t in value["tables"]}
        for x in range(0, 1 << 16, 37):
            want = tables["t2"][tables["t1"][(x >> 6) & 1023] + (x & 63)]
            self.assertEqual(dag.expected({"x": x})[0], [want])
        words = p4.image_words(value, value["regions"][0])
        self.assertEqual(len(words) * 8, 2048 + 896)
        self.assertEqual(words[0] & 0xFFFF, tables["t1"][0])
        self.assertEqual(words[256] & 0xFF, tables["t2"][0])


class ProfiledReads(unittest.TestCase):
    def setUp(self):
        self.work = tempfile.TemporaryDirectory()
        self.dir = Path(self.work.name)

    def tearDown(self):
        self.work.cleanup()

    def write(self, name, data):
        path = self.dir / name
        path.write_bytes(data)
        return path

    def test_large_v4_files_are_read_and_other_profiles_keep_their_refusals(self):
        schema = lambda value: value.get("schema")
        big = dict(problem(["x"]), padding=None)
        del big["padding"]
        big["grammar"] = [["nop"]] * 9000
        path = self.write("v4.json", model.canonical(big))
        self.assertGreater(path.stat().st_size, model.MAX_JSON_BYTES)
        self.assertEqual(model.read_json_profiled(path, schema)["schema"], p4.SCHEMA)
        old = dict(big, schema="zeno-fcis/machine-problem/2-budget")
        refusal = "JSON input must be a bounded regular non-symlink file"
        with self.assertRaisesRegex(ValueError, refusal):
            model.read_json_profiled(self.write("old.json", model.canonical(old)), schema)
        with self.assertRaisesRegex(ValueError, refusal):
            model.read_json_profiled(self.write("bad.json", b"{" + b" " * (model.MAX_JSON_BYTES + 10)), schema)
        with self.assertRaisesRegex(ValueError, refusal):
            model.read_json_profiled(self.write("huge.json", b" " * (model.V4_MAX_FILE_BYTES + 1)), schema)
        small = self.write("small.json", b'{"schema":"x"}')
        self.assertEqual(model.read_json_profiled(small, schema), model.read_json(small))


if __name__ == "__main__":
    unittest.main()
