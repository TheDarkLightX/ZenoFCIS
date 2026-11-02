#!/usr/bin/env python3
"""Machine-word idiom catalogue: closed entries, 64-bit Z3 rechecks, small-width exhaustive evidence and dedup.

An entry claims that its `lhs` and `rhs` expressions agree on every 64-bit assignment of its inputs for which its
`precondition` is nonzero (or on every assignment when it is null). Expressions are the problem expressions of the
machine-code tool, and every side of every instance must validate as a profile-2 problem output, so either side
can seed a machine-code problem.

    python3 -B tools/catalogue_workbench/idioms.py check --dir test-data/machine-code/idioms
    python3 -B tools/catalogue_workbench/idioms.py dedup --dir test-data/machine-code/idioms --against PATH

Evidence and its limits:

- `z3_64` uses the machine-code checker's own 64-bit encoding (`verify2._ast_smt`). "holds" means Z3 found the
  mismatch query unsatisfiable and the precondition satisfiable: solver-attested for 64-bit words, not a proof
  certificate and not a theorem for other widths. A satisfying assignment is replayed on the checker's concrete
  semantics (`verify2._ast_concrete`) before it is reported as a witness. Unknown, timeout or a replay mismatch
  is "inconclusive", which never counts as "holds".
- `exhaustive` evaluates the same expressions at a small width w (8 bits for one or two inputs, 6 for three) on
  every assignment, with each literal read at width w (see `read_constant` and `read_count`). It is finite
  supporting evidence for a related smaller statement, reported separately, and never decides the verdict.

The machine-code package is loaded from `../machine_code` under a private module name; nothing is added to
`sys.path`.
"""
from __future__ import annotations

import argparse
import copy
import importlib
import importlib.util
import itertools
import json
import re
import sys
from pathlib import Path

_PACKAGE = "_idiom_catalogue_machine_code"
_HERE = Path(__file__).resolve().parent
_MACHINE = _HERE.parent / "machine_code"
_SYLLABUS = _HERE / "catalogue" / "syllabus_adm2.json"


def _machine(name: str):
    """One module of the repository's `tools/machine_code` package, loaded under a private package name."""
    if _PACKAGE not in sys.modules:
        spec = importlib.util.spec_from_file_location(_PACKAGE, _MACHINE / "__init__.py",
                                                      submodule_search_locations=[str(_MACHINE)])
        package = importlib.util.module_from_spec(spec)
        sys.modules[_PACKAGE] = package
        try:
            spec.loader.exec_module(package)
        except BaseException:
            del sys.modules[_PACKAGE]
            raise
    return importlib.import_module(f"{_PACKAGE}.{name}")


model = _machine("model")
profile2 = _machine("profile2")
verify2 = _machine("verify2")

SCHEMA = "zeno-fcis/machine-idiom/1"
REPORT = "zeno-fcis/machine-idiom-report/1"
DEDUP = "zeno-fcis/machine-idiom-dedup/1"
KERNEL = "zeno-fcis/machine-kernel/1"
FIELDS = frozenset({"schema", "name", "summary", "family", "kind", "inputs", "lhs", "rhs", "precondition",
                    "expected", "parameters", "syllabus", "ontology_classes", "sources"})
KINDS = {"identity": "holds", "negative-control": "refuted"}
CLASSES = ("BooleanResult", "ExactIntegerArithmetic", "MachineIdiom", "NegativeControl", "PureFunction",
           "RequiresCarry", "RequiresHighMultiply", "SignedModular64", "UnsignedModular64")
SHIFTS = ("shl", "lshr", "ashr")
ARITY = {"not": 1, "ite": 3, **{op: 2 for op in profile2.BINARY}}
SLUG = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
INPUT = re.compile(r"[a-z][a-z0-9_]{0,15}")
TEXT = re.compile(r"[ -~]{1,200}")
MASK = (1 << 64) - 1
MAX_INPUTS = 3
MAX_VALUES = 64
MAX_ENTRIES = 512
WIDTH = {1: 8, 2: 8, 3: 6}
DEFAULT_TIMEOUT_MS = 60_000
SCOPE = ("z3_64 is Z3's verdict on the machine-code checker's 64-bit encoding: holds means solver-attested for "
         "64-bit words, not a proof certificate or an arbitrary-width theorem; witnesses are replayed concretely. "
         "exhaustive is finite evidence at a small width with literals read at that width, reported separately.")


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise ValueError(message)


def canonical(value: object) -> bytes:
    return model.canonical(value)


# ---------------------------------------------------------------- validation


def _syllabus_ids() -> frozenset:
    data = json.loads(_SYLLABUS.read_text(encoding="utf-8"))
    return frozenset(problem["id"] for problem in data["problems"])


def _expression(node, inputs, placeholders, used, depth=0) -> None:
    """Check one expression of the closed vocabulary; record used inputs and placeholders in `used`."""
    _require(depth <= model.MAX_EXPRESSION_DEPTH and type(node) is list and len(node) >= 2 and type(node[0]) is str,
             f"expression must be a nonempty array of depth at most {model.MAX_EXPRESSION_DEPTH}")
    op = node[0]
    if op == "input":
        _require(len(node) == 2 and type(node[1]) is str and node[1] in inputs, "input must name a declared input")
        used.add(node[1])
        return
    if op == "const":
        _require(len(node) == 2, "const takes one canonical decimal string")
        model.word(node[1])
        return
    if op in SHIFTS:
        _require(len(node) == 3, "a shift takes an expression and a count")
        count = node[2]
        if type(count) is str:
            _require(count in placeholders, "a shift count must be an integer 0..63 or a declared placeholder")
            used.add(count)
        else:
            _require(type(count) is int and 0 <= count <= 63, "a shift count must be an integer 0..63")
        _expression(node[1], inputs, placeholders, used, depth + 1)
        return
    _require(op in ARITY and len(node) == ARITY[op] + 1, f"unsupported expression constructor: {op}")
    for child in node[1:]:
        _expression(child, inputs, placeholders, used, depth + 1)


def _substitute(node, name: str, value: int):
    """The expression with placeholder counts `name` and `64-name` replaced by `value` and `64 - value`."""
    if node[0] in ("input", "const"):
        return list(node)
    if node[0] in SHIFTS:
        count = node[2] if type(node[2]) is int else (value if node[2] == name else 64 - value)
        return [node[0], _substitute(node[1], name, value), count]
    return [node[0]] + [_substitute(child, name, value) for child in node[1:]]


def instances(entry: dict) -> list:
    """Every instance of a validated entry as fresh {"value", "precondition", "lhs", "rhs"} records; value is
    None without parameters."""
    parameters = entry["parameters"]
    if parameters is None:
        return [{"value": None, **copy.deepcopy({k: entry[k] for k in ("precondition", "lhs", "rhs")})}]
    name = parameters["name"]
    return [{"value": value,
             "precondition": None if entry["precondition"] is None else _substitute(entry["precondition"], name, value),
             "lhs": _substitute(entry["lhs"], name, value), "rhs": _substitute(entry["rhs"], name, value)}
            for value in parameters["values"]]


def _seed_problem(inputs: list, expression) -> None:
    """Refuse an expression that could not be the output of a profile-2 machine problem (64 nodes, depth 16)."""
    profile2.validate_problem({"schema": profile2.SCHEMA, "target": profile2.TARGETS[0], "inputs": list(inputs),
                               "outputs": [expression], "grammar": [], "max_instructions": 0,
                               "objective": "bytes"})


def validate(value: object, syllabus: frozenset | None = None) -> dict:
    """A canonical copy of one entry, or ValueError naming the first violated rule of the closed schema."""
    _require(isinstance(value, dict) and set(value) == FIELDS, "entry fields differ from the closed version-1 schema")
    _require(value["schema"] == SCHEMA, "unsupported entry schema")
    _require(type(value["name"]) is str and len(value["name"]) <= 63 and SLUG.fullmatch(value["name"]) is not None,
             "name must be 1..63 lowercase letters or digits joined by single hyphens")
    _require(type(value["summary"]) is str and TEXT.fullmatch(value["summary"]) is not None,
             "summary must be 1..200 printable ASCII characters")
    _require(type(value["family"]) is str and len(value["family"]) <= 63
             and SLUG.fullmatch(value["family"]) is not None, "family must be a lowercase hyphenated slug")
    _require(value["kind"] in KINDS, "kind must be identity or negative-control")
    _require(value["expected"] == KINDS[value["kind"]], "an identity expects holds; a negative control expects refuted")
    inputs = value["inputs"]
    _require(type(inputs) is list and 1 <= len(inputs) <= MAX_INPUTS and len(set(inputs)) == len(inputs)
             and all(type(n) is str and INPUT.fullmatch(n) for n in inputs),
             "inputs must be 1..3 distinct names matching [a-z][a-z0-9_]{0,15}")
    parameters, placeholders = value["parameters"], frozenset()
    if parameters is not None:
        _require(isinstance(parameters, dict) and set(parameters) == {"name", "values"},
                 "parameters must be null or exactly {name, values}")
        name, values = parameters["name"], parameters["values"]
        _require(type(name) is str and INPUT.fullmatch(name) is not None and name not in inputs,
                 "a parameter name must be a lowercase name distinct from the inputs")
        _require(type(values) is list and 1 <= len(values) <= MAX_VALUES and all(type(v) is int for v in values)
                 and values == sorted(set(values)), "parameter values must be 1..64 strictly increasing integers")
        placeholders = frozenset({name, "64-" + name})
    used = set()
    for side in ("lhs", "rhs"):
        _expression(value[side], inputs, placeholders, used)
    if value["precondition"] is not None:
        _expression(value["precondition"], inputs, placeholders, used)
    _require(set(inputs) <= used, "every declared input must occur in lhs, rhs or precondition")
    if parameters is not None:
        _require(bool(used & placeholders), "a parameter family must use its placeholder in a shift count")
        low = 1 if "64-" + parameters["name"] in used else 0
        high = 63 if parameters["name"] in used else 64
        _require(all(low <= v <= high for v in parameters["values"]),
                 "every parameter value must give shift counts in 0..63")
    syllabus = _syllabus_ids() if syllabus is None else syllabus
    _require(type(value["syllabus"]) is list and value["syllabus"] == sorted(set(value["syllabus"]))
             and all(type(i) is str and i in syllabus for i in value["syllabus"]),
             "syllabus must be a sorted list of distinct known adm2 ids")
    classes = value["ontology_classes"]
    _require(type(classes) is list and classes == sorted(set(classes)) and all(c in CLASSES for c in classes),
             "ontology_classes must be a sorted list of distinct known classes")
    marker = "MachineIdiom" if value["kind"] == "identity" else "NegativeControl"
    other = "NegativeControl" if marker == "MachineIdiom" else "MachineIdiom"
    _require("PureFunction" in classes and marker in classes and other not in classes,
             "ontology_classes must contain PureFunction and exactly the class of the entry's kind")
    sources = value["sources"]
    _require(type(sources) is list and 1 <= len(sources) <= 8 and all(
        isinstance(s, dict) and set(s) == {"citation"} and type(s["citation"]) is str
        and TEXT.fullmatch(s["citation"]) is not None for s in sources),
        "sources must be 1..8 objects with exactly a 1..200 character printable ASCII citation")
    entry = json.loads(canonical(value))
    for case in instances(entry):
        for side in ("precondition", "lhs", "rhs"):
            if case[side] is not None:
                _seed_problem(inputs, case[side])
    return entry


def load(path: Path, syllabus: frozenset | None = None) -> dict:
    """One validated entry file: canonical JSON with one trailing newline, named after its entry."""
    path = Path(path)
    entry = validate(model.read_json(path), syllabus)
    _require(entry["name"] == path.stem, "entry name differs from its file name")
    _require(path.read_bytes() == canonical(entry) + b"\n",
             "entry file is not canonical JSON (sorted keys, compact separators, one trailing newline)")
    return entry


def load_directory(directory: Path) -> tuple:
    """(entries, invalid rows) for a catalogue directory; README.md is the only other file admitted."""
    directory = Path(directory)
    _require(not directory.is_symlink() and directory.is_dir(), "catalogue must be an existing non-symlink directory")
    paths = sorted(directory.iterdir())
    _require(len(paths) <= MAX_ENTRIES + 1, "catalogue holds too many files")
    syllabus, entries, invalid = _syllabus_ids(), [], []
    for path in paths:
        if path.name == "README.md" and path.is_file() and not path.is_symlink():
            continue
        try:
            _require(path.suffix == ".json" and path.is_file() and not path.is_symlink(),
                     "catalogue holds a non-entry file")
            entries.append(load(path, syllabus))
        except (ValueError, TypeError, KeyError, OSError, RecursionError) as error:
            invalid.append({"file": path.name, "reason": str(error) or type(error).__name__})
    return entries, invalid


# ---------------------------------------------------------------- width-w evaluation


def read_constant(text: str, width: int) -> int:
    """A literal read at width w: its value modulo 2^w (the identity at w = 64)."""
    return int(text) % (1 << width)


def read_count(count: int, width: int) -> int:
    """A shift count read at width w: k mod w for k < 32, (k - 64) mod w otherwise (the identity at w = 64).

    Small counts and counts written 64 - j keep their meaning; other counts have no faithful analogue.
    """
    return count % width if count < 32 else (count - 64) % width


def _read(node, width: int):
    """The expression with every literal read at width w."""
    if node[0] == "input":
        return list(node)
    if node[0] == "const":
        return ["const", str(read_constant(node[1], width))]
    if node[0] in SHIFTS:
        return [node[0], _read(node[1], width), read_count(node[2], width)]
    return [node[0]] + [_read(child, width) for child in node[1:]]


def compile_expression(node, names: list, width: int):
    """A function from a tuple of input values (in `names` order) to the expression's value at width w.

    Literals are read at width w; at w = 64 this is the semantics of `verify2._ast_concrete`.
    """
    mask, sign = (1 << width) - 1, 1 << (width - 1)
    op = node[0]
    if op == "input":
        index = names.index(node[1])
        return lambda v: v[index]
    if op == "const":
        constant = read_constant(node[1], width)
        return lambda v: constant
    parts = [compile_expression(child, names, width) for child in node[1:] if type(child) is list]
    if op == "ite":
        c, t, e = parts
        return lambda v: t(v) if c(v) else e(v)
    a = parts[0]
    if op == "not":
        return lambda v: a(v) ^ mask
    if op in SHIFTS:
        k = read_count(node[2], width)
        if op == "shl":
            return lambda v: (a(v) << k) & mask
        if op == "lshr":
            return lambda v: a(v) >> k
        return lambda v: (((a(v) ^ sign) - sign) >> k) & mask
    b = parts[1]
    return {"add": lambda v: (a(v) + b(v)) & mask, "sub": lambda v: (a(v) - b(v)) & mask,
            "mul": lambda v: (a(v) * b(v)) & mask, "and": lambda v: a(v) & b(v), "or": lambda v: a(v) | b(v),
            "xor": lambda v: a(v) ^ b(v), "ult": lambda v: 1 if a(v) < b(v) else 0,
            "ule": lambda v: 1 if a(v) <= b(v) else 0,
            "slt": lambda v: 1 if (a(v) ^ sign) < (b(v) ^ sign) else 0,
            "sle": lambda v: 1 if (a(v) ^ sign) <= (b(v) ^ sign) else 0,
            "eq": lambda v: 1 if a(v) == b(v) else 0}[op]


def _exhaustive(cases: list, names: list) -> dict:
    """Every assignment at the entry's small width; instances whose width-w readings coincide are run once."""
    width, seen, checked, refuted = WIDTH[len(names)], set(), 0, False
    for case in cases:
        read = [None if case[k] is None else _read(case[k], width) for k in ("precondition", "lhs", "rhs")]
        key = canonical(read)
        if key in seen:
            continue
        seen.add(key)
        pre = None if read[0] is None else compile_expression(read[0], names, width)
        lhs, rhs = (compile_expression(side, names, width) for side in read[1:])
        for values in itertools.product(range(1 << width), repeat=len(names)):
            if pre is None or pre(values):
                checked += 1
                if lhs(values) != rhs(values):
                    refuted = True
    return {"width": width, "inputs_checked": checked, "status": "refuted" if refuted else "holds"}


# ---------------------------------------------------------------- 64-bit decision


def _reason_unknown(solver) -> str:
    try:
        return "SolverUnknown:" + (solver.reason_unknown() or "unknown")
    except Exception:  # an unknown answer without a reason is still unknown
        return "SolverUnknown:unknown"


def _decide(case: dict, names: list, timeout_ms: int) -> tuple:
    """(status, witness, reason) for one instance on the checker's 64-bit encoding."""
    try:
        import z3
    except ImportError:
        return "inconclusive", None, "Z3Unavailable"
    try:
        context = z3.Context()
        variables = {name: z3.BitVec("idiom_" + name, 64, ctx=context) for name in names}
        zero = z3.BitVecVal(0, 64, ctx=context)
        smt = lambda node: verify2._ast_smt(z3, node, variables, context)
        admitted = [] if case["precondition"] is None else [smt(case["precondition"]) != zero]
        solver = z3.Solver(ctx=context)
        solver.set(timeout=timeout_ms)
        solver.add(*admitted, smt(case["lhs"]) != smt(case["rhs"]))
        answer = solver.check()
        if answer == z3.sat:
            found = solver.model()
            values = {n: found.eval(v, model_completion=True).as_long() for n, v in variables.items()}
            concrete = lambda node: verify2._ast_concrete(node, values)
            if ((case["precondition"] is None or concrete(case["precondition"]) != 0)
                    and concrete(case["lhs"]) != concrete(case["rhs"])):
                return "refuted", {n: str(values[n]) for n in names}, None
            return "inconclusive", None, "WitnessReplayMismatch"
        if answer != z3.unsat:
            return "inconclusive", None, _reason_unknown(solver)
        if not admitted:
            return "holds", None, None
        vacuity = z3.Solver(ctx=context)
        vacuity.set(timeout=timeout_ms)
        vacuity.add(*admitted)
        answer = vacuity.check()
        if answer == z3.unsat:
            return "inconclusive", None, "PreconditionUnsatisfiable"
        if answer != z3.sat:
            return "inconclusive", None, _reason_unknown(vacuity)
        found = vacuity.model()
        values = {n: found.eval(v, model_completion=True).as_long() for n, v in variables.items()}
        if verify2._ast_concrete(case["precondition"], values) == 0:
            return "inconclusive", None, "PreconditionReplayMismatch"
        return "holds", None, None
    except Exception as error:  # never let a solver or replay failure count as a verdict
        return "inconclusive", None, "SolverOrReplayError:" + (str(error) or type(error).__name__)


def check(entry: dict, timeout_ms: int = DEFAULT_TIMEOUT_MS) -> dict:
    """Recheck one entry now: the 64-bit verdict over every instance, and separate small-width evidence.

    A family holds when every instance holds and is refuted when any instance is refuted; its witness then also
    names the parameter value. Raises ValueError for an entry outside the closed schema.
    """
    entry = validate(entry)
    _require(type(timeout_ms) is int and 1 <= timeout_ms <= 600_000, "timeout_ms must be 1..600000")
    names, cases = entry["inputs"], instances(entry)
    status, witness, reason = "holds", None, None
    for case in cases:
        verdict, found, why = _decide(case, names, timeout_ms)
        if verdict == "refuted":
            status, witness, reason = "refuted", found, None
            if case["value"] is not None:
                witness[entry["parameters"]["name"]] = str(case["value"])
            break
        if verdict == "inconclusive" and status == "holds":
            status = "inconclusive"
            reason = why if case["value"] is None else f"{why} (at {entry['parameters']['name']}={case['value']})"
    return {"name": entry["name"], "z3_64": status, "witness": witness, "reason": reason,
            "exhaustive": _exhaustive(cases, names), "verdict_matches_expected": status == entry["expected"]}


# ---------------------------------------------------------------- semantic dedup

_EDGES = (0, 1, 2, 3, 5, 7, 8, 255, 256, (1 << 32) - 1, (1 << 63) - 1, 1 << 63, (1 << 63) + 1, MASK - 1, MASK)
_PAIR_EDGES = (0, 1, 2, 3, 7, 8, 1 << 63, MASK)
_TRIPLE_EDGES = (0, 1, 2, 7, 1 << 63, MASK)


def _pseudo_random(seed: int, count: int) -> list:
    """Deterministic 64-bit words (splitmix64)."""
    words = []
    for _ in range(count):
        seed = (seed + 0x9E3779B97F4A7C15) & MASK
        z = ((seed ^ (seed >> 30)) * 0xBF58476D1CE4E5B9) & MASK
        z = ((z ^ (z >> 27)) * 0x94D049BB133111EB) & MASK
        words.append(z ^ (z >> 31))
    return words


def _vectors(arity: int) -> list:
    """Fixed fingerprint vectors: structured edge values plus pseudo-random words."""
    if arity == 1:
        return [(v,) for v in _EDGES] + [(v,) for v in _pseudo_random(1, 33)]
    edges = {2: _PAIR_EDGES, 3: _TRIPLE_EDGES}.get(arity, (0, MASK))
    words = _pseudo_random(arity, 32 * arity)
    return list(itertools.product(edges, repeat=arity)) + [tuple(words[i:i + arity])
                                                            for i in range(0, len(words), arity)]


def _claims(entries: list) -> list:
    """Every instance of every entry as a claim record for dedup."""
    return [{"entry": entry["name"], "parameter": None if case["value"] is None
             else {entry["parameters"]["name"]: case["value"]}, "inputs": entry["inputs"], **case}
            for entry in entries for case in instances(entry)]


def _claim_values(claim: dict, vectors: list, order: tuple) -> list:
    """(admitted, lhs, rhs) of a claim on each vector, input j of the claim reading vector position order[j]."""
    names = claim["inputs"]
    pre = None if claim["precondition"] is None else compile_expression(claim["precondition"], names, 64)
    lhs, rhs = (compile_expression(claim[side], names, 64) for side in ("lhs", "rhs"))
    rows = []
    for vector in vectors:
        values = tuple(vector[i] for i in order)
        admitted = pre is None or pre(values) != 0
        rows.append((admitted, lhs(values), rhs(values)) if admitted else (False, 0, 0))
    return rows


def _same_claims(a: dict, b: dict, renaming: dict, swapped: bool, timeout_ms: int) -> str:
    """"same", "different" or "unknown": b under `renaming` (b input -> a input) states a's claim."""
    import z3
    context = z3.Context()
    variables = {name: z3.BitVec("idiom_" + name, 64, ctx=context) for name in a["inputs"]}
    renamed = {name: variables[renaming[name]] for name in b["inputs"]}
    zero = z3.BitVecVal(0, 64, ctx=context)
    smt = lambda node, inputs: verify2._ast_smt(z3, node, inputs, context)
    admitted = lambda claim, inputs: (z3.BoolVal(True, ctx=context) if claim["precondition"] is None
                                      else smt(claim["precondition"], inputs) != zero)
    first, second = ("rhs", "lhs") if swapped else ("lhs", "rhs")
    pa, pb = admitted(a, variables), admitted(b, renamed)
    solver = z3.Solver(ctx=context)
    solver.set(timeout=timeout_ms)
    solver.add(z3.Or(pa != pb, z3.And(pa, z3.Or(smt(a["lhs"], variables) != smt(b[first], renamed),
                                                 smt(a["rhs"], variables) != smt(b[second], renamed)))))
    answer = solver.check()
    return "same" if answer == z3.unsat else "different" if answer == z3.sat else "unknown"


def duplicates(left: list, right: list | None = None, timeout_ms: int = DEFAULT_TIMEOUT_MS) -> tuple:
    """(duplicates, undecided) between entries of `left` and `right`, or within `left` when right is None.

    Two entries are duplicates when some instance of one, after a bijective renaming of its inputs and possibly
    swapping its sides, has a precondition equivalent to some instance of the other and lhs and rhs equivalent on
    it. Fingerprints only propose pairs; Z3 decides each proposal.
    """
    internal = right is None
    left_claims = _claims(left)
    right_claims = left_claims if internal else _claims(right)
    vectors = {}
    index = {}
    for claim in left_claims:
        arity = len(claim["inputs"])
        vectors.setdefault(arity, _vectors(arity))
        key = (arity, tuple(_claim_values(claim, vectors[arity], tuple(range(arity)))))
        index.setdefault(key, []).append(claim)
    found, undecided, decided = {}, {}, set()
    for b in right_claims:
        arity = len(b["inputs"])
        if arity not in vectors:
            continue
        for order in itertools.permutations(range(arity)):
            rows = _claim_values(b, vectors[arity], order)
            for swapped in (False, True):
                key = (arity, tuple((p, r, l) if swapped else (p, l, r) for p, l, r in rows))
                for a in index.get(key, ()):
                    pair = tuple(sorted((a["entry"], b["entry"]))) if internal else (a["entry"], b["entry"])
                    if a["entry"] == b["entry"] or pair in found:
                        continue
                    attempt = (a["entry"], json.dumps(a["parameter"]), b["entry"], json.dumps(b["parameter"]),
                               order, swapped)
                    if attempt in decided:
                        continue
                    decided.add(attempt)
                    renaming = {name: a["inputs"][order[j]] for j, name in enumerate(b["inputs"])}
                    try:
                        verdict = _same_claims(a, b, renaming, swapped, timeout_ms)
                    except ImportError:
                        verdict = "unknown"
                    record = {"entries": [a["entry"], b["entry"]],
                              "parameters": [a["parameter"], b["parameter"]],
                              "renaming": renaming, "sides": "swapped" if swapped else "same"}
                    if verdict == "same":
                        found[pair] = record
                        undecided.pop(pair, None)
                    elif verdict == "unknown":
                        undecided.setdefault(pair, record)
    return [found[k] for k in sorted(found)], [undecided[k] for k in sorted(undecided) if k not in found]


def _kernel_functions(path: Path) -> list:
    """Register output functions of one kernel or problem file, or ValueError."""
    value = model.read_json(path)
    _require(isinstance(value, dict), "not a JSON object")
    name = path.stem
    if value.get("schema") == KERNEL:
        _require(isinstance(value.get("problem"), dict), "kernel entry without a problem")
        name, problem = value.get("name", name), value["problem"]
    else:
        problem = value
    schema = problem.get("schema")
    if schema == "zeno-fcis/machine-problem/1":
        problem = model.validate_problem(problem)
        outputs = [problem["expression"]]
    elif schema == profile2.SCHEMA:
        problem = profile2.validate_problem(problem)
        outputs = problem["outputs"]
    else:
        raise ValueError("not a register machine problem or kernel (profile 1 or 2)")
    return [{"kernel": name, "output": i, "inputs": problem["inputs"], "expression": expression}
            for i, expression in enumerate(outputs)]


def _used_inputs(node, found: list) -> list:
    if node[0] == "input":
        if node[1] not in found:
            found.append(node[1])
    elif node[0] != "const":
        for child in node[1:]:
            if type(child) is list:
                _used_inputs(child, found)
    return found


def kernel_coverage(entries: list, functions: list, timeout_ms: int = DEFAULT_TIMEOUT_MS) -> tuple:
    """(covered, undecided): idiom sides that compute the same total function as a kernel output.

    A side's inputs map injectively onto the kernel's inputs; the kernel output must equal the side for every
    assignment of all kernel inputs. The idiom's precondition plays no part: these are total functions.
    """
    vectors, index = {}, {}
    for function in functions:
        arity = len(function["inputs"])
        if arity == 0:
            continue
        vectors.setdefault(arity, _vectors(arity))
        compiled = compile_expression(function["expression"], function["inputs"], 64)
        index.setdefault((arity, tuple(compiled(v) for v in vectors[arity])), []).append(function)
    covered, undecided, seen = [], [], set()
    for claim in _claims(entries):
        for side in ("lhs", "rhs"):
            used = _used_inputs(claim[side], [])
            if not used:
                continue
            compiled = compile_expression(claim[side], used, 64)
            for arity, rows in vectors.items():
                for image in itertools.permutations(range(arity), len(used)):
                    key = (arity, tuple(compiled(tuple(v[i] for i in image)) for v in rows))
                    for function in index.get(key, ()):
                        mapping = {name: function["inputs"][i] for name, i in zip(used, image)}
                        mark = (claim["entry"], json.dumps(claim["parameter"]), side, function["kernel"],
                                function["output"])
                        if mark in seen:
                            continue
                        verdict = _same_function(claim[side], mapping, function, timeout_ms)
                        record = {"idiom": claim["entry"], "parameter": claim["parameter"], "side": side,
                                  "kernel": function["kernel"], "output": function["output"], "renaming": mapping}
                        if verdict == "same":
                            seen.add(mark)
                            covered.append(record)
                        elif verdict == "unknown":
                            undecided.append(record)
    key = lambda r: (r["idiom"], json.dumps(r["parameter"]), r["side"], r["kernel"], r["output"])
    return sorted(covered, key=key), sorted(undecided, key=key)


def _same_function(node, mapping: dict, function: dict, timeout_ms: int) -> str:
    try:
        import z3
    except ImportError:
        return "unknown"
    context = z3.Context()
    variables = {name: z3.BitVec("kernel_" + name, 64, ctx=context) for name in function["inputs"]}
    side = verify2._ast_smt(z3, node, {name: variables[target] for name, target in mapping.items()}, context)
    solver = z3.Solver(ctx=context)
    solver.set(timeout=timeout_ms)
    solver.add(side != verify2._ast_smt(z3, function["expression"], variables, context))
    answer = solver.check()
    return "same" if answer == z3.unsat else "different" if answer == z3.sat else "unknown"


# ---------------------------------------------------------------- reports


def check_directory(directory: Path, timeout_ms: int = DEFAULT_TIMEOUT_MS) -> dict:
    """Check every entry, then dedup the catalogue; "checked" only when everything validates, every verdict
    matches its expectation and no duplicate or undecided pair remains."""
    entries, invalid = load_directory(directory)
    results = [check(entry, timeout_ms) for entry in entries]
    found, undecided = duplicates(entries, None, timeout_ms)
    families = {}
    for entry in entries:
        families[entry["family"]] = families.get(entry["family"], 0) + 1
    counts = {"entries": len(entries), "identities": sum(e["kind"] == "identity" for e in entries),
              "negative_controls": sum(e["kind"] == "negative-control" for e in entries),
              "parameter_families": sum(e["parameters"] is not None for e in entries),
              "instances": sum(len(instances(e)) for e in entries), "families": families,
              "z3_64": {s: sum(r["z3_64"] == s for r in results) for s in ("holds", "refuted", "inconclusive")},
              "exhaustive_differs_from_expected": [r["name"] for r, e in zip(results, entries)
                                                   if r["exhaustive"]["status"] != e["expected"]]}
    passed = bool(entries) and not invalid and not found and not undecided and all(
        r["verdict_matches_expected"] for r in results)
    return {"schema": REPORT, "status": "checked" if passed else "failed", "entries": results, "invalid": invalid,
            "duplicates": found, "dedup_undecided": undecided, "counts": counts, "scope": SCOPE}


def dedup_report(directory: Path, against: Path, timeout_ms: int = DEFAULT_TIMEOUT_MS) -> dict:
    """Compare a catalogue with idiom entries and register kernels or problems in `against` (a file or directory)."""
    entries, invalid = load_directory(directory)
    against = Path(against)
    _require(not against.is_symlink() and (against.is_dir() or against.is_file()),
             "--against must be an existing non-symlink file or directory")
    paths = sorted(against.iterdir()) if against.is_dir() else [against]
    _require(len(paths) <= MAX_ENTRIES + 1, "--against holds too many files")
    syllabus, others, functions, skipped, unreadable = _syllabus_ids(), [], [], [], []
    for path in paths:
        if path.name == "README.md":
            continue
        try:
            _require(path.suffix == ".json" and path.is_file() and not path.is_symlink(), "not a JSON entry file")
            value = model.read_json(path)
            if value.get("schema") == SCHEMA:
                others.append(load(path, syllabus))
            elif value.get("schema") == "zeno-fcis/machine-problem/3" or (
                    value.get("schema") == KERNEL and isinstance(value.get("problem"), dict)
                    and value["problem"].get("schema") == "zeno-fcis/machine-problem/3"):
                skipped.append({"file": path.name, "reason": "memory-region problem: not a register function"})
            else:
                functions.extend(_kernel_functions(path))
        except (ValueError, TypeError, KeyError, OSError, RecursionError) as error:
            unreadable.append({"file": path.name, "reason": str(error) or type(error).__name__})
    found, undecided = duplicates(entries, others, timeout_ms)
    covered, kernel_undecided = kernel_coverage(entries, functions, timeout_ms)
    clean = not (invalid or unreadable or found or undecided or kernel_undecided)
    return {"schema": DEDUP, "status": "clean" if clean else "failed", "duplicates": found,
            "dedup_undecided": undecided, "covered_by_kernel": covered, "kernel_undecided": kernel_undecided,
            "catalogue_invalid": invalid, "unreadable": unreadable, "skipped": skipped,
            "compared": {"catalogue_entries": len(entries), "idiom_entries": len(others),
                         "kernel_outputs": len(functions)}}


def main(argv: list | None = None) -> int:
    parser = argparse.ArgumentParser(prog="idioms.py", description="Check or deduplicate machine-word idioms.")
    commands = parser.add_subparsers(dest="command", required=True)
    check_command = commands.add_parser("check", help="recheck every entry and dedup the catalogue")
    dedup_command = commands.add_parser("dedup", help="compare the catalogue with other idioms or kernels")
    for command in (check_command, dedup_command):
        command.add_argument("--dir", required=True, type=Path, help="idiom catalogue directory")
        command.add_argument("--timeout-ms", type=int, default=DEFAULT_TIMEOUT_MS, help="per solver query")
    dedup_command.add_argument("--against", required=True, type=Path,
                               help="directory or file of idiom entries, machine kernels or register problems")
    args = parser.parse_args(argv)
    try:
        _require(1 <= args.timeout_ms <= 600_000, "--timeout-ms must be 1..600000")
        if args.command == "check":
            report = check_directory(args.dir, args.timeout_ms)
        else:
            report = dedup_report(args.dir, args.against, args.timeout_ms)
    except (ValueError, OSError) as error:
        sys.stdout.write(canonical({"status": "refused", "reason": str(error)}).decode("ascii") + "\n")
        return 65
    sys.stdout.write(canonical(report).decode("ascii") + "\n")
    return 0 if report["status"] in ("checked", "clean") else 1


if __name__ == "__main__":
    sys.exit(main())
