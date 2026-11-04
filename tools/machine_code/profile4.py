"""Closed profile-4 problem data: a typed specification DAG, preconditions, constant tables and an integer reference.

Profile 4 (docs/MACHINE_CODE_SYNTHESIS_27.md, Profile 4) states a straight-line kernel's meaning as
one DAG of typed bit-vector expressions. Every node has a width of 1 to V4_MAX_WIDTH bits; width 1 is Boolean. A
problem names up to six word inputs and memory regions in the argument registers, fixed tables, an ordered `let` list of
shared subterms, a precondition list `requires` (conjoined; total operators only), up to two results and the final
words of every read-write region.

- A JSON string in operand position names an input or an earlier let; a use before definition, a duplicate name or a
  let no root reaches is refused, so the DAG is acyclic and every node carries its obligations.
- The canonical node list comes from an iterative post-order traversal of the ordered roots (requires, outputs, then
  memory words) with lets resolved and structurally equal nodes merged; `dag_sha256` hashes it, so where lets are
  placed, how they are named and what is shared do not change it. Operand order is not normalized.
- Division and `lookup` are partial: defined only for a nonzero divisor and an index below the table length. The
  integer reference evaluates strictly and raises `Undefined`; `udiv_or`, `urem_or`, `sdiv_or` and `srem_or` are total.

This module is the validator and the integer reference. It never decides equivalence; `verify4.py` does.
"""

from __future__ import annotations

from .profile_bounds import MAX_INSTRUCTION_ITEMS, MAX_GRAMMAR_TOKEN_CHARS, MAX_V4_NAME_CHARS
from .costs import VALUES as COSTS

import json
import re

from .model import (V4_MAX_BODY_INSTRUCTIONS, V4_MAX_DAG_NODES, V4_MAX_EXPRESSION_DEPTH, V4_MAX_FILE_BYTES,
                    V4_MAX_IMAGE_BYTES, V4_MAX_REGION_WORDS, V4_MAX_SELECT_WORDS, V4_MAX_TABLE_ENTRIES, V4_MAX_WIDTH,
                    V4_SCHEMA, canonical, digest)

SCHEMA = V4_SCHEMA
TARGETS = ("x86_64-sysv/4", "rv64-sysv/4")
X86, RV64 = TARGETS
ARGUMENTS = {X86: ("rdi", "rsi", "rdx", "rcx", "r8", "r9"), RV64: ("a0", "a1", "a2", "a3", "a4", "a5")}
RESULTS = {X86: ("rax", "rdx"), RV64: ("a0", "a1")}
FEATURES = {X86: ("adx", "bmi1", "bmi2", "lzcnt", "popcnt"), RV64: ("m", "zbb")}
FIELDS = {"schema", "target", "features", "inputs", "regions", "tables", "let", "requires", "outputs", "memory",
          "secret", "grammar", "max_instructions", "objective"}
NAME = re.compile(rf"[a-z][a-z0-9_]{{0,{MAX_V4_NAME_CHARS - 1}}}")
DECIMAL = re.compile(r"0|[1-9][0-9]*")
TABLE_WIDTHS = (8, 16, 32, 64)
WORD = 64
MAX_OUTPUTS = 2
# Operators, by shape. Every binary operator needs operands of equal width; shift and rotate amounts too.
SAME = ("add", "sub", "mul", "and", "or", "xor", "udiv", "urem", "sdiv", "srem", "shl", "lshr", "ashr", "rotl", "rotr")
COMPARE = ("ult", "ule", "slt", "sle", "eq")
TOTAL_DIVISION = ("udiv_or", "urem_or", "sdiv_or", "srem_or")
PARTIAL = ("udiv", "urem", "sdiv", "srem", "lookup")


class Undefined(ValueError):
    """A partial specification node evaluated outside its domain; `op` names it."""

    def __init__(self, op):
        super().__init__("SpecificationUndefined:" + op)
        self.op = op


def _require(condition, reason):
    if not condition:
        raise ValueError(reason)


def _decimal(text, bits, reason):
    _require(type(text) is str and len(text) <= 1 + bits // 3 and DECIMAL.fullmatch(text) is not None, reason)
    value = int(text)
    _require(value < 1 << bits, reason)
    return value


def _width(value, reason):
    _require(type(value) is int and 1 <= value <= V4_MAX_WIDTH, reason)
    return value


class Graph:
    """Hash-consed nodes: key (op, params, children) -> id, with each node's width."""

    def __init__(self):
        self.ids, self.keys, self.widths = {}, [], []

    def node(self, op, params, children, width):
        key = (op, tuple(params), tuple(children))
        if key not in self.ids:
            self.ids[key] = len(self.keys)
            self.keys.append(key)
            self.widths.append(width)
        return self.ids[key]


def _parse(graph, expr, scope, ctx, depth, refs):
    """One expression to a node id. `scope` maps the names defined so far to node ids; `ctx` holds the declared
    regions, tables and let names; `refs` collects the let names used."""
    _require(depth <= V4_MAX_EXPRESSION_DEPTH, "expression exceeds its depth bound")
    if type(expr) is str:
        if expr not in scope:
            raise ValueError(("LetUsedBeforeDefinition:" if expr in ctx["lets"] else "UnknownName:") + expr[:COSTS["NAME_ERROR_CHARS"]])
        refs.add(expr)
        return scope[expr]
    _require(isinstance(expr, list) and expr and type(expr[0]) is str, "expression must be a name or a nonempty array")
    op, args = expr[0], expr[1:]
    sub = lambda e: _parse(graph, e, scope, ctx, depth + 1, refs)
    w = graph.widths
    if op == "const":
        _require(len(args) == 2, "const takes a width and a decimal")
        width = _width(args[0], "const width out of range")
        return graph.node("const", (width, _decimal(args[1], width, "const must be a canonical decimal below 2^width")),
                          (), width)
    if op == "initial":
        regions = ctx["regions"]
        _require(len(args) == 2 and type(args[0]) is str and args[0] in regions, "initial names a declared region")
        region = regions[args[0]]
        _require(region["access"] != "constant", "InitialReadsConstantRegion")
        _require(type(args[1]) is int and 0 <= args[1] < region["words"], "initial word index outside its region")
        return graph.node("initial", (args[0], args[1]), (), WORD)
    if op == "not":
        _require(len(args) == 1, "not takes one operand")
        a = sub(args[0])
        return graph.node("not", (), (a,), w[a])
    if op in ("zext", "sext"):
        _require(len(args) == 2, op + " takes a width and an operand")
        width = _width(args[0], op + " width out of range")
        a = sub(args[1])
        _require(width >= w[a], op + " cannot narrow")
        return graph.node(op, (width,), (a,), width)
    if op == "extract":
        _require(len(args) == 3 and type(args[0]) is int and type(args[1]) is int, "extract takes hi, lo, operand")
        a = sub(args[2])
        _require(0 <= args[1] <= args[0] < w[a], "extract bits outside the operand")
        return graph.node("extract", (args[0], args[1]), (a,), args[0] - args[1] + 1)
    if op == "concat":
        _require(len(args) == 2, "concat takes two operands")
        a, b = sub(args[0]), sub(args[1])
        _require(w[a] + w[b] <= V4_MAX_WIDTH, "concat exceeds the width bound")
        return graph.node("concat", (), (a, b), w[a] + w[b])
    if op in SAME or op in COMPARE:
        _require(len(args) == 2, op + " takes two operands")
        a, b = sub(args[0]), sub(args[1])
        _require(w[a] == w[b], op + " operands differ in width")
        return graph.node(op, (), (a, b), 1 if op in COMPARE else w[a])
    if op in TOTAL_DIVISION:
        _require(len(args) == 3, op + " takes a, b and a zero-divisor value")
        a, b, z = sub(args[0]), sub(args[1]), sub(args[2])
        _require(w[a] == w[b] == w[z], op + " operands differ in width")
        return graph.node(op, (), (a, b, z), w[a])
    if op == "ite":
        _require(len(args) == 3, "ite takes a condition and two values")
        c, a, b = sub(args[0]), sub(args[1]), sub(args[2])
        _require(w[c] == 1 and w[a] == w[b], "ite needs a width-1 condition and equal-width values")
        return graph.node("ite", (), (c, a, b), w[a])
    if op == "lookup":
        tables = ctx["tables"]
        _require(len(args) == 2 and type(args[0]) is str and args[0] in tables, "lookup names a declared table")
        i = sub(args[1])
        return graph.node("lookup", (args[0],), (i,), tables[args[0]]["width"])
    raise ValueError("unsupported expression constructor")


def _tables(problem):
    tables = problem["tables"]
    _require(isinstance(tables, list), "tables must be a list")
    for table in tables:
        _require(isinstance(table, dict) and set(table) == {"name", "width", "entries"} and type(table["name"]) is str,
                 "table fields are name, width and entries")
        _require(type(table["width"]) is int and table["width"] in TABLE_WIDTHS, "table width must be 8, 16, 32 or 64")
        entries = table["entries"]
        _require(isinstance(entries, list) and 1 <= len(entries) <= V4_MAX_TABLE_ENTRIES,
                 "a table holds 1 to the profile's entry bound")
        for entry in entries:
            _decimal(entry, table["width"], "TableEntryOutsideWidth")
    return {t["name"]: t for t in tables}


def _regions(problem, tables):
    regions, target = problem["regions"], problem["target"]
    _require(isinstance(regions, list) and len(regions) <= len(ARGUMENTS[target]), "at most six regions")
    bases, placed = set(), set()
    for region in regions:
        _require(isinstance(region, dict) and "access" in region and type(region.get("name")) is str,
                 "a region is an object with a name and an access")
        if region["access"] == "constant":
            _require(set(region) == {"name", "base", "access", "layout"},
                     "constant region fields are name, base, access and layout")
            layout = region["layout"]
            _require(isinstance(layout, list) and layout, "a constant region places at least one table")
            spans = []
            for item in layout:
                _require(isinstance(item, list) and len(item) == 2 and type(item[0]) is str and item[0] in tables,
                         "layout entries are [table, offset]")
                name, offset = item
                _require(name not in placed, "a table appears in at most one layout")
                placed.add(name)
                size = tables[name]["width"] // 8
                _require(type(offset) is int and offset >= 0 and offset % size == 0, "LayoutOffsetInvalid")
                end = offset + size * len(tables[name]["entries"])  # exact host integers: no wrap
                _require(end <= V4_MAX_IMAGE_BYTES, "ConstantImageTooLarge")
                spans.append((offset, end))
            spans.sort()
            _require(all(a[1] <= b[0] for a, b in zip(spans, spans[1:])), "TableSpansOverlap")
            _require(-(-spans[-1][1] // 8) * 8 <= V4_MAX_IMAGE_BYTES, "ConstantImageTooLarge")
        else:
            _require(set(region) == {"name", "base", "access", "words"}, "region fields are name, base, access and words")
            _require(region["access"] in ("read-only", "read-write"), "region access is read-only, read-write or constant")
            _require(type(region["words"]) is int and 1 <= region["words"] <= V4_MAX_REGION_WORDS,
                     "region words outside the profile's word bound")
        _require(region["base"] in ARGUMENTS[target] and region["base"] not in bases,
                 "each region names a distinct argument register as its base")
        bases.add(region["base"])
    return {r["name"]: r for r in regions}, placed


def image_bytes(problem, region) -> int:
    """Bytes of a constant region's image: its largest span end rounded up to whole 8-byte words."""
    tables = {t["name"]: t for t in problem["tables"]}
    end = max(offset + tables[name]["width"] // 8 * len(tables[name]["entries"]) for name, offset in region["layout"])
    return -(-end // 8) * 8


def registers(problem):
    """(word input -> argument register, region -> base register) for a validated problem."""
    bases = {region["name"]: region["base"] for region in problem["regions"]}
    free = [name for name in ARGUMENTS[problem["target"]] if name not in bases.values()]
    return dict(zip(problem["inputs"], free)), bases


class Dag:
    """The canonical DAG of a validated problem, with an iterative strict integer evaluator."""

    def __init__(self, problem):
        graph, scope, refs_of = Graph(), {}, {}
        ctx = {"regions": {r["name"]: r for r in problem["regions"]}, "tables": {t["name"]: t for t in problem["tables"]},
               "lets": {item[0] for item in problem["let"]}}
        for name in problem["inputs"]:
            scope[name] = graph.node("input", (name,), (), WORD)
        for name, expr in problem["let"]:
            refs = set()
            scope[name] = _parse(graph, expr, scope, ctx, 0, refs)
            refs_of[name] = refs
        root_refs = set()
        roots = {"requires": [_parse(graph, e, scope, ctx, 0, root_refs) for e in problem["requires"]],
                 "outputs": [_parse(graph, e, scope, ctx, 0, root_refs) for e in problem["outputs"]],
                 "memory": [(region["name"], [_parse(graph, e, scope, ctx, 0, root_refs)
                                              for e in problem["memory"][region["name"]]])
                            for region in problem["regions"] if region["access"] == "read-write"]}
        used, stack = set(), [n for n in root_refs if n in refs_of]
        while stack:
            name = stack.pop()
            if name not in used:
                used.add(name)
                stack.extend(n for n in refs_of[name] if n in refs_of)
        unused = [name for name, _ in problem["let"] if name not in used]
        _require(not unused, "UnusedLet:" + (unused[0] if unused else ""))
        for c in roots["requires"]:
            _require(graph.widths[c] == 1, "requires holds width-1 expressions")
        for o in roots["outputs"]:
            _require(graph.widths[o] == WORD, "outputs are width-64 expressions")
        for _, words in roots["memory"]:
            _require(all(graph.widths[e] == WORD for e in words), "memory words are width-64 expressions")
        order = [i for i in roots["requires"]] + roots["outputs"] + [i for _, words in roots["memory"] for i in words]
        canon, nodes, widths = {}, [], []
        for root in order:  # iterative post-order from the ordered roots; ids assigned on completion
            stack = [(root, False)]
            while stack:
                at, expanded = stack.pop()
                if at in canon:
                    continue
                op, params, children = graph.keys[at]
                if expanded or not children:
                    canon[at] = len(nodes)
                    nodes.append((op, params, tuple(canon[c] for c in children)))
                    widths.append(graph.widths[at])
                    continue
                stack.append((at, True))
                stack.extend((c, False) for c in reversed(children))
        _require(len(nodes) <= V4_MAX_DAG_NODES, "specification DAG exceeds its node bound")
        self.problem = problem
        self.nodes, self.widths = nodes, widths
        self.requires = [canon[i] for i in roots["requires"]]
        self.outputs = [canon[i] for i in roots["outputs"]]
        self.memory = [(name, [canon[i] for i in words]) for name, words in roots["memory"]]
        self.tables = {t["name"]: t for t in problem["tables"]}
        self.entries = {t["name"]: [int(e) for e in t["entries"]] for t in problem["tables"]}
        reach = set()
        for root in self.requires:
            reach |= self.closure(root)
        _require(not any(self.nodes[i][0] in PARTIAL for i in reach), "PartialOperatorInRequires")
        self.requires_nodes = sorted(reach)

    def closure(self, root):
        seen, stack = set(), [root]
        while stack:
            at = stack.pop()
            if at not in seen:
                seen.add(at)
                stack.extend(self.nodes[at][2])
        return seen

    def canonical_json(self):
        nodes = [[op, *(str(p) if op == "const" and k == 1 else p for k, p in enumerate(params)), *children]
                 for op, params, children in self.nodes]
        return {"nodes": nodes, "requires": self.requires, "outputs": self.outputs,
                "memory": [[name, words] for name, words in self.memory],
                "tables": sorted([t["name"], t["width"], t["entries"]] for t in self.problem["tables"])}

    def sha256(self):
        return digest(canonical(self.canonical_json()))

    def evaluate(self, env, indices=None):
        """Values of the nodes at `indices` (all by default, strictly, in canonical order). `env` maps each input name
        to its word and ("initial", region, k) to that initial word. Raises Undefined at the first undefined node."""
        values = {}
        for at in (range(len(self.nodes)) if indices is None else indices):
            op, params, children = self.nodes[at]
            width = self.widths[at]
            mask = (1 << width) - 1
            args = [values[c] for c in children]
            if op == "input":
                value = env[params[0]]
            elif op == "initial":
                value = env[("initial", params[0], params[1])]
            elif op == "const":
                value = params[1]
            else:
                value = _apply(op, params, args, [self.widths[c] for c in children], width, self.entries)
            values[at] = value & mask
        return values

    def satisfies(self, env):
        """Whether the conjoined precondition holds; requires holds only total operators, so this never raises."""
        values = self.evaluate(env, self.requires_nodes)
        return all(values[r] == 1 for r in self.requires)

    def expected(self, env):
        """(results, final read-write words) for one state; raises Undefined if any node is undefined."""
        values = self.evaluate(env)
        return [values[o] for o in self.outputs], {name: [values[i] for i in words] for name, words in self.memory}


def _signed(value, width):
    return value - (1 << width) if value >> (width - 1) & 1 else value


def _truncated(a, b):
    """The quotient of signed integers rounded toward zero."""
    q = abs(a) // abs(b)
    return q if (a < 0) == (b < 0) else -q


def _apply(op, params, args, widths, width, entries):
    if op == "not":
        return ~args[0]
    if op == "zext":
        return args[0]
    if op == "sext":
        return _signed(args[0], widths[0])
    if op == "extract":
        return args[0] >> params[1]
    if op == "concat":
        return (args[0] << widths[1]) | args[1]
    if op == "ite":
        return args[1] if args[0] else args[2]
    if op == "lookup":
        table = entries[params[0]]
        if args[0] >= len(table):
            raise Undefined("lookup")
        return table[args[0]]
    if op in TOTAL_DIVISION:
        a, b, z = args
        return z if b == 0 else _apply(op[:-3], (), [a, b], widths[:2], width, entries)
    a, b = args
    w = widths[0]
    if op in ("udiv", "urem", "sdiv", "srem") and b == 0:
        raise Undefined(op)
    if op == "add": return a + b
    if op == "sub": return a - b
    if op == "mul": return a * b
    if op == "and": return a & b
    if op == "or": return a | b
    if op == "xor": return a ^ b
    if op == "udiv": return a // b
    if op == "urem": return a % b
    if op == "sdiv": return _truncated(_signed(a, w), _signed(b, w))
    if op == "srem":
        sa, sb = _signed(a, w), _signed(b, w)
        return sa - _truncated(sa, sb) * sb
    if op == "shl": return 0 if b >= w else a << b
    if op == "lshr": return 0 if b >= w else a >> b
    if op == "ashr": return _signed(a, w) >> min(b, w)
    if op in ("rotl", "rotr"):
        c = b % w if op == "rotl" else (w - b % w) % w
        return (a << c) | (a >> (w - c))
    if op == "ult": return int(a < b)
    if op == "ule": return int(a <= b)
    if op == "slt": return int(_signed(a, w) < _signed(b, w))
    if op == "sle": return int(_signed(a, w) <= _signed(b, w))
    if op == "eq": return int(a == b)
    raise ValueError("InternalOperator:" + op)  # pragma: no cover


def validate_problem(problem: dict) -> dict:
    """The validated, canonical copy of a profile-4 problem, or ValueError naming the refusal."""
    _require(isinstance(problem, dict) and set(problem) == FIELDS, "machine problem fields differ from the closed version4 schema")
    _require(problem["schema"] == SCHEMA and problem["target"] in TARGETS, "unsupported machine problem schema or target")
    _require(len(canonical(problem)) <= V4_MAX_FILE_BYTES, "problem exceeds its encoded byte profile")
    target = problem["target"]
    features = problem["features"]
    _require(isinstance(features, list) and features == sorted(set(features))
             and all(type(f) is str and f in FEATURES[target] for f in features),
             "features are sorted, distinct and known for the target")
    tables = _tables(problem)
    regions, placed = _regions(problem, tables)
    inputs = problem["inputs"]
    _require(isinstance(inputs, list) and len(inputs) + len(regions) <= len(ARGUMENTS[target]),
             "word inputs and region bases together take at most six argument registers")
    lets = problem["let"]
    _require(isinstance(lets, list) and all(isinstance(item, list) and len(item) == 2 and type(item[0]) is str
                                            for item in lets), "let is a list of [name, expression]")
    names = list(inputs) + [r["name"] for r in problem["regions"]] + [t["name"] for t in problem["tables"]] + \
        [item[0] for item in lets]
    _require(all(type(n) is str and NAME.fullmatch(n) for n in names), "names are short lowercase identifiers")
    seen = set()  # the first name that repeats an earlier one, in one pass (a rescan per name took 14 s at 32,768 lets)
    duplicate = next((n for n in names if n in seen or seen.add(n)), None)
    _require(duplicate is None, "DuplicateName:" + str(duplicate))
    for field in ("requires", "outputs"):
        _require(isinstance(problem[field], list), field + " must be a list")
    _require(len(problem["outputs"]) <= MAX_OUTPUTS, "profile4 declares zero to two results")
    writable = [r["name"] for r in problem["regions"] if r["access"] == "read-write"]
    memory = problem["memory"]
    _require(isinstance(memory, dict) and set(memory) == set(writable),
             "memory gives the final contents of exactly the read-write regions")
    for name in writable:
        _require(isinstance(memory[name], list) and len(memory[name]) == regions[name]["words"],
                 "memory gives one expression for every word of its region")
    _require(problem["outputs"] or writable, "a problem needs a result or a read-write region to check")
    secret = problem["secret"]
    _require(isinstance(secret, list) and all(type(s) is str for s in secret) and len(set(secret)) == len(secret)
             and all(s in inputs or (s in regions and regions[s]["access"] != "constant") for s in secret),
             "secret names inputs or caller regions, each once")
    grammar = problem["grammar"]
    if grammar != "admitted":
        _require(isinstance(grammar, list) and len(grammar) <= V4_MAX_BODY_INSTRUCTIONS,
                 "grammar is \"admitted\" or a palette within the profile's bound")
        _require(all(isinstance(item, list) and 1 <= len(item) <= MAX_INSTRUCTION_ITEMS and all(type(v) in (str, int) for v in item)
                     and all(len(v) <= MAX_GRAMMAR_TOKEN_CHARS for v in item if isinstance(v, str)) for item in grammar),
                 "grammar entries are short arrays of short string or integer atoms")
    _require(type(problem["max_instructions"]) is int and 0 <= problem["max_instructions"] <= V4_MAX_BODY_INSTRUCTIONS,
             "max_instructions must be an integer within the profile's body-instruction bound")
    _require(problem["objective"] in ("bytes", "instructions"), "objective must be bytes or instructions")
    dag = Dag(problem)
    looked_up = {params[0] for op, params, _ in dag.nodes if op == "lookup"}
    _require(selection_words(problem, dag) <= V4_MAX_SELECT_WORDS, "SelectionBoundExceeded")
    unused = [t for t in tables if t not in looked_up and t not in placed]
    _require(not unused, "UnusedTable:" + (unused[0] if unused else ""))
    return json.loads(canonical(problem))


def selection_words(problem: dict, dag: Dag) -> int:
    """Words the specification's lookup muxes select through, summed: each lookup node selects through its table's home
    image (its constant region's, or its own)."""
    tables = {t["name"]: t for t in problem["tables"]}
    home = {name: image_bytes(problem, r) // 8 for r in problem["regions"] if r["access"] == "constant"
            for name, _ in r["layout"]}
    own = lambda t: -(-(tables[t]["width"] // 8 * len(tables[t]["entries"])) // 8)
    return sum(home.get(params[0]) or own(params[0]) for op, params, _ in dag.nodes if op == "lookup")


def compile_problem(problem: dict) -> Dag:
    """The canonical DAG of a problem that `validate_problem` accepted."""
    return Dag(problem)


def environment(problem, inputs: dict, initial: dict) -> dict:
    """The evaluation environment of one state: input words and every caller region's initial words."""
    env = dict(inputs)
    for name, words in initial.items():
        for k, value in enumerate(words):
            env[("initial", name, k)] = value
    return env


def expected(problem: dict, inputs: dict, initial: dict, dag: Dag | None = None):
    """(results, final read-write words) the problem specifies for one state; raises Undefined."""
    dag = dag or Dag(problem)
    return dag.expected(environment(problem, inputs, initial))


def image_words(problem: dict, region: dict) -> list:
    """A constant region's image as little-endian 64-bit words: the reference packing, from the table entries."""
    tables = {t["name"]: t for t in problem["tables"]}
    data = bytearray(image_bytes(problem, region))
    for name, offset in region["layout"]:
        size = tables[name]["width"] // 8
        for k, entry in enumerate(tables[name]["entries"]):
            data[offset + k * size:offset + (k + 1) * size] = int(entry).to_bytes(size, "little")
    return [int.from_bytes(data[k:k + 8], "little") for k in range(0, len(data), 8)]

