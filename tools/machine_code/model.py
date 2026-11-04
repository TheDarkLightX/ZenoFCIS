"""Closed problem data and an integer reference for modular word kernels."""

from __future__ import annotations

from .profile_bounds import MAX_INSTRUCTION_ITEMS, MAX_GRAMMAR_TOKEN_CHARS

from .profile_bounds import WORD_BITS, WORD_SHIFT_MAX, WORD_DECIMAL_DIGITS

from .costs import VALUES as COSTS

from .profile_bounds import (MAX_BODY_INSTRUCTIONS, MAX_CODE_BYTES, BUDGET_MAX_BODY_INSTRUCTIONS,
                             BUDGET_MAX_CODE_BYTES, V4_MAX_BODY_INSTRUCTIONS, V4_MAX_CODE_BYTES)

from dataclasses import dataclass
import hashlib
import json
import re
from pathlib import Path

MASK = (1 << WORD_BITS) - 1
SCHEMA = "zeno-fcis/machine-problem/1"
TARGETS = ("x86_64-sysv-register/1", "rv64i-register/1")
MAX_JSON_BYTES = 65_536

# Proposal-side limits of profiles 1, 2 and 3, shared by the encoder, receipt validation, specialization and the
# tools outside this package. Each was chosen in 2.7 to bound search and query size; none was measured, and they stay
# exactly as they are: the budget profiles below are the versions without a fixed instruction count. The independent
# decoders import immutable body/code admission data from profile_bounds, which imports no proposer code.
# This names each profile bound once; the decoder and its ISA semantics remain independently implemented.
#
# Body instructions in one kernel, the final return not counted: the most a problem's `max_instructions` may be.
# Nodes in one specification expression (in profiles 2 and 3, in each result or memory word expression).
MAX_EXPRESSION_NODES = 64
# Nesting depth of one specification expression; the root is at depth 0.
MAX_EXPRESSION_DEPTH = 16
# Palette entries one problem may declare; chosen with the body limit in 2.7.
MAX_GRAMMAR_FORMS = 32
# Code bytes in one kernel, the return included: room for the body limit at the longest admitted x86 encoding
# (MOV r64, imm64, 10 bytes) plus the return. Chosen in 2.7.

# Budget profiles (2.8, owner decision 2026-11-02). Each keeps the instruction model, calling contract, admission
# rules and specification language of the profile it extends; only the limits differ. Checking has no fixed small
# instruction count: a long kernel is bounded by the solver time the caller grants (any positive
# amount, per solver), and a solver that runs out of time is inconclusive, never a pass. The hard bounds below only stop
# untrusted input from making the decoder, the problem validator or the query builder do unbounded work before any
# solver runs; each value is set from the 2.8 limit measurements (docs/MACHINE_CODE_SYNTHESIS_27.md, "Budget
# profiles"). Profiles 1-3 and their problems keep their exact meaning, limits and verification output; their
# receipts also bind the checker sources (`session.identity`), so those change with the sources, as after any
# checker change.
BUDGET_SCHEMAS = {SCHEMA: SCHEMA + "-budget",
                  "zeno-fcis/machine-problem/2": "zeno-fcis/machine-problem/2-budget",
                  "zeno-fcis/machine-problem/3": "zeno-fcis/machine-problem/3-budget"}
BASE_SCHEMAS = {budget: base for base, budget in BUDGET_SCHEMAS.items()}
# Body instructions a budget kernel may have: a fail-closed bound on untrusted input, not a checking limit. In the 2.8
# measurements at 300 s per solver, the solver budget stopped every hard ladder well below it (x86 at 48 to 64
# instructions, RV64I register ladders at 192 to 256), an RV64I memory ladder passed at this length (Z3 0.14 s, cvc5
# 146 s), and decoding, validation and query building took at most 0.1 s per kernel. It is the largest power of two
# at which every session, receipt and artifact file of such a kernel stays within its 64 KiB limit: a receipt for
# 1,024 ten-byte instructions is 36 KB and its assembly listing 51 KB.
# Code bytes a budget kernel may have, the return included: the instruction bound at the longest admitted encoding
# (x86 MOV r64, imm64, 10 bytes) plus the longest return (RV64I, 4 bytes), so the instruction bound always decides.
# Distinct subterms in one specification expression: a subterm written more than once counts once, and the problem
# file bound (MAX_JSON_BYTES) still bounds the written tree. Measured in 2.8: an expression whose subterms are all
# distinct meets the file bound at about this size (3,073 distinct subterms took 47 KB), and validating it and
# building its query took 0.13 s at most.
BUDGET_MAX_EXPRESSION_NODES = 4096
# Nesting depth of one specification expression. The validators, evaluators and query builders recurse about twice
# per level: a depth-256 expression needed a recursion limit of 530 frames in the profile-2 check (measured in 2.8),
# so twice this depth would pass Python's default limit of 1,000 frames.
BUDGET_MAX_EXPRESSION_DEPTH = 256
# Palette entries: a palette never needs more than one entry per body instruction.
BUDGET_MAX_GRAMMAR_FORMS = BUDGET_MAX_BODY_INSTRUCTIONS
# Caller-adjustable costs (owner decision, 2026-11-03). The solver time of one check, the deadline of a search or
# realize run, and its round, group, worker, candidate and checker counts are costs the caller chooses: each must be
# an integer of at least 1 (`positive`), with no upper bound. A larger value only lets a command spend more time or
# memory, and a solver or search that runs out of it reports inconclusive, never a pass. The 2.7 ceilings on these
# costs (60 s per check, 5 s per session check) and the search limits of 16 instructions and 32 palette forms were
# never measured and are removed; docs/MACHINE_CODE_SYNTHESIS_27.md ("Caller-adjustable costs") gives the measurements
# behind the command-line defaults. Profiles 1-3 still bound their own problems (MAX_BODY_INSTRUCTIONS,
# MAX_GRAMMAR_FORMS), which their receipts depend on; the budget profiles are their versions without those bounds.

# Profile 4 (2.8, machine-problem language v4; docs/MACHINE_CODE_SYNTHESIS_27.md, Profile 4): shared subterms,
# widths up to 1024 bits, preconditions, constant tables and a larger instruction model, in its own schema, decoder and
# checker (profile4.py, verify4.py). Profiles 1-3 and their budget versions are untouched by it. Each limit below is a
# fail-closed bound on untrusted input, not a promise that a kernel at the bound decides; the value and its basis are
# given with each one (the measurements are in the v4 FINAL_REPORT.md).
V4_SCHEMA = "zeno-fcis/machine-problem/4"
# The front-end budget the bounds below are set against: decoding, admission, problem validation, query building and
# query export together, without any solver. 5 s is under 2% of the 300 s solver budget of one check.
V4_FRONT_END_SECONDS = 5
# Body instructions in one v4 kernel, the final return not counted. The catalogue needs at least 5,600 (SHA-512
# compression on RV64 is estimated at about 5,600, Keccak-f[1600] at about 5,100), and 8,192 is the next power of two.
# Measured (front-end ladder, five families, both targets): at most 2.0 s at 8,192, and 4.4 s at 16,384 (x86 division;
# 5.7 s in an earlier run under more load), at the edge of the budget.
# Code bytes, the return included: the body bound at the longest admitted x86 encoding (MOVABS, 10 bytes) plus the
# longest return (RV64, 4 bytes), so the instruction bound always decides first.
# Distinct nodes of the canonical specification DAG. Measured on one let chain as deep as the bound: 1.3 s at 32,768
# nodes (2.6 s at 65,536, whose file passes V4_MAX_FILE_BYTES); the families' DAGs at the body bound have at most 8,203.
V4_MAX_DAG_NODES = 32768
# Nesting depth of one let body or root expression; evaluation is iterative over the DAG, so only parsing recurses. The
# budget profiles measured 530 frames for depth 256 (BUDGET_MAX_EXPRESSION_DEPTH), within Python's default limit.
V4_MAX_EXPRESSION_DEPTH = BUDGET_MAX_EXPRESSION_DEPTH
# The widest specification value: an 8x8-limb product (512 x 512 bits) needs 1,024 bits, so no product is split.
V4_MAX_WIDTH = 1024
# Words of one caller region (read-only or read-write). At least 64: Keccak has 25 lanes, and 32-element sorting
# networks and 8-limb products need more. 4,096 words (32 KiB): one load at a computed offset selects through all of
# them in 0.36 s (16,384 words: 1.5 s); V4_MAX_SELECT_WORDS bounds how many such loads one kernel makes.
V4_MAX_REGION_WORDS = 4096
# Words that the selection muxes of one side read through, summed: each specification lookup selects through its table's
# image, and each machine load at a computed offset through its region's words, so front-end work grows with this sum,
# not with the instruction or node count alone. Checked separately for the specification (validation) and the kernel
# (admission). Measured: 2.4 s with both sides at 32,704 words (511 lookups of a 64-word image, x86), 5.6 s at twice
# that; RV64 1.4 s at 21,824 and 3.2 s at 43,648.
V4_MAX_SELECT_WORDS = 1 << 15
# Entries of one table: every 16-bit index, so a 64 KiB byte table is admitted (0.53 s for one lookup through it).
V4_MAX_TABLE_ENTRIES = 65536
# Bytes of one constant-region image, standalone or co-packed: the selection bound in bytes, so every admitted image can
# be selected through at least once. Checked with exact host integers before any allocation.
V4_MAX_IMAGE_BYTES = 8 * V4_MAX_SELECT_WORDS
# Bytes of any one v4 file (problem, proposal, receipt, artifact file, library entry): the smallest power of two holding
# the largest file of the front-end ladder at the bounds (a 32,768-node let chain, 974,515 bytes; the families at the
# body bound stay under 240,000 bytes). Wider constants or longer names can pass it, and are then refused by name.
V4_MAX_FILE_BYTES = 1 << 20
# Total v4 session storage is a caller cost; it does not change per-file profile admission.
V4_MAX_SESSION_BYTES = COSTS["V4_SESSION_BYTES"]
# Native sampling under a precondition: at most this many solver models top up the filtered edge and random states,
# within this many milliseconds, which keeps sampling under a minute. They change how many states run, never a verdict.
V4_NATIVE_TOPUP = COSTS["NATIVE_TOPUP"]
V4_NATIVE_TOPUP_MS = COSTS["NATIVE_TOPUP_MS"]



@dataclass(frozen=True)
class ProfileLimits:
    """The limits one problem profile checks under; `budget` profiles use refusal texts without numbers.

    `file_bytes` bounds every JSON file of the profile's sessions, artifacts and library entries; `session_bytes` is the
    whole-session bound, or None for the session module's own constant (profiles 1-3 and their budget versions).
    """

    budget: bool
    body_instructions: int
    code_bytes: int
    expression_nodes: int
    expression_depth: int
    grammar_forms: int
    file_bytes: int = MAX_JSON_BYTES
    session_bytes: int | None = None


BOUNDED_LIMITS = ProfileLimits(False, MAX_BODY_INSTRUCTIONS, MAX_CODE_BYTES, MAX_EXPRESSION_NODES,
                               MAX_EXPRESSION_DEPTH, MAX_GRAMMAR_FORMS)
BUDGET_LIMITS = ProfileLimits(True, BUDGET_MAX_BODY_INSTRUCTIONS, BUDGET_MAX_CODE_BYTES, BUDGET_MAX_EXPRESSION_NODES,
                              BUDGET_MAX_EXPRESSION_DEPTH, BUDGET_MAX_GRAMMAR_FORMS)
V4_LIMITS = ProfileLimits(True, V4_MAX_BODY_INSTRUCTIONS, V4_MAX_CODE_BYTES, V4_MAX_DAG_NODES, V4_MAX_EXPRESSION_DEPTH,
                          V4_MAX_BODY_INSTRUCTIONS, V4_MAX_FILE_BYTES,
                          V4_MAX_SESSION_BYTES)


def limits(problem) -> ProfileLimits:
    """The limits of a problem (or of a schema string); anything that is not a budget profile gets the smaller ones."""
    schema = problem.get("schema") if isinstance(problem, dict) else problem
    if type(schema) is str and schema == V4_SCHEMA:
        return V4_LIMITS
    return BUDGET_LIMITS if type(schema) is str and schema in BASE_SCHEMAS else BOUNDED_LIMITS


def is_v4(problem) -> bool:
    """Whether a problem (or schema string) declares profile 4."""
    schema = problem.get("schema") if isinstance(problem, dict) else problem
    return type(schema) is str and schema == V4_SCHEMA


def family(problem: dict) -> str:
    """The profile 1, 2 or 3 schema whose instruction model and specification language a problem uses."""
    return BASE_SCHEMAS.get(problem["schema"], problem["schema"])


def positive(value: object, name: str) -> int:
    """A caller-adjustable cost: an integer of at least 1, with no upper bound (see "Caller-adjustable costs")."""
    if type(value) is not int or value < 1:
        raise ValueError(f"{name} must be a positive integer")
    return value


def require_instruction_bound(problem: dict) -> None:
    """`max_instructions` within the profile's body limit; budget profiles refuse without a number in the text."""
    bound = limits(problem)
    if not bound.budget:
        integer(problem["max_instructions"], 0, MAX_BODY_INSTRUCTIONS, "max_instructions")
    elif (type(problem["max_instructions"]) is not int
          or not 0 <= problem["max_instructions"] <= bound.body_instructions):
        raise ValueError("max_instructions must be an integer within the profile's body-instruction bound")


def require_grammar_size(problem: dict, bounded_text: str) -> None:
    """A palette within the profile's entry limit; `bounded_text` is the profiles 1-3 refusal, kept verbatim."""
    bound = limits(problem)
    if not isinstance(problem["grammar"], list) or len(problem["grammar"]) > bound.grammar_forms:
        raise ValueError("grammar exceeds the profile's palette bound" if bound.budget else bounded_text)


def distinct_nodes(expr) -> int:
    """Distinct subterms of a shape-checked expression, each repeated subterm counted once (hash-consing)."""
    ids = {}

    def visit(node):
        key = tuple(("subterm", visit(part)) if isinstance(part, list) else part for part in node)
        return ids.setdefault(key, len(ids))
    visit(expr)
    return len(ids)


def require_expression_size(expr, tree_nodes: int, problem: dict) -> None:
    """Profiles 1-3 count every tree node; budget profiles count distinct subterms."""
    bound = limits(problem)
    if (distinct_nodes(expr) if bound.budget else tree_nodes) > bound.expression_nodes:
        raise ValueError("expression exceeds its depth/node/shape profile")


def canonical(value: object) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True,
                      allow_nan=False).encode("ascii")


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def integer(value: object, low: int, high: int, name: str) -> int:
    if type(value) is not int or not low <= value <= high:
        raise ValueError(f"{name} must be an integer in [{low},{high}]")
    return value


def word(value: object) -> int:
    if not isinstance(value, str) or not re.fullmatch(rf"0|[1-9][0-9]{{0,{WORD_DECIMAL_DIGITS - 1}}}", value):
        raise ValueError("word literals must be canonical unsigned decimal strings")
    result = int(value)
    if result > MASK:
        raise ValueError("word literal exceeds unsigned64")
    return result


def _pairs(items):
    result = {}
    for key, value in items:
        if key in result:
            raise ValueError(f"duplicate JSON key: {key}")
        result[key] = value
    return result


def read_json(path: Path, limit: int = MAX_JSON_BYTES) -> dict:
    """Every input keeps the default limit except a realize record, which `realize.read_record` reads under its own."""
    if path.is_symlink() or not path.is_file() or path.stat().st_size > limit:
        raise ValueError("JSON input must be a bounded regular non-symlink file")
    with path.open("rb") as stream:
        data = stream.read(limit + 1)
    if len(data) > limit:
        raise ValueError("JSON input grew beyond its byte limit")
    def bad_constant(value):
        raise ValueError(f"non-JSON constant: {value}")
    value = json.loads(data.decode("utf-8"), object_pairs_hook=_pairs,
                       parse_constant=bad_constant)
    if not isinstance(value, dict):
        raise ValueError("JSON root must be an object")
    return value


def read_json_profiled(path: Path, governing) -> dict:
    """`read_json`, but a file of up to V4_MAX_FILE_BYTES is accepted when the problem governing it is profile 4.

    `governing(value)` names that problem's schema from the parsed file (its own `schema`, an embedded problem's, or a
    session's already validated problem). Any other file over MAX_JSON_BYTES, malformed or not, is refused exactly as
    `read_json` refuses it, so profiles 1-3 keep their refusals; the read is capped at V4_MAX_FILE_BYTES first.
    """
    refused = "JSON input must be a bounded regular non-symlink file"
    if path.is_symlink() or not path.is_file() or path.stat().st_size <= MAX_JSON_BYTES:
        return read_json(path)
    if path.stat().st_size > V4_MAX_FILE_BYTES:
        raise ValueError(refused)
    try:
        value = read_json(path, V4_MAX_FILE_BYTES)
        schema = governing(value)
    except (ValueError, KeyError, TypeError, AttributeError, RecursionError):
        schema = None
    if not is_v4(schema):
        raise ValueError(refused)
    return value


def validate_problem(problem: dict) -> dict:
    keys = {"schema", "target", "inputs", "expression", "grammar", "max_instructions", "objective"}
    if not isinstance(problem, dict) or set(problem) != keys:
        raise ValueError("machine problem fields differ from the closed version1 schema")
    if problem["schema"] not in (SCHEMA, BUDGET_SCHEMAS[SCHEMA]) or problem["target"] not in TARGETS:
        raise ValueError("unsupported machine problem schema or target")
    bound = limits(problem)
    if bound.budget and len(canonical(problem)) > MAX_JSON_BYTES:
        raise ValueError("problem exceeds its encoded byte profile")
    if problem["inputs"] != ["x", "y"]:
        raise ValueError("profile1 declares exactly the complete unsigned64 x,y input pair")
    require_instruction_bound(problem)
    if problem["objective"] not in ("bytes", "instructions"):
        raise ValueError("objective must be bytes or instructions")
    require_grammar_size(problem, "grammar must contain at most32 instruction arrays")
    grammar = problem["grammar"]
    for instruction in grammar:
        if not isinstance(instruction, list) or not 1 <= len(instruction) <= MAX_INSTRUCTION_ITEMS:
            raise ValueError("grammar instruction must be an array of at most5 atoms")
        if any(type(value) not in (str, int) for value in instruction):
            raise ValueError("instruction atoms must be strings or integers")
        if any(isinstance(value, str) and len(value) > MAX_GRAMMAR_TOKEN_CHARS for value in instruction):
            raise ValueError("instruction atom exceeds32 characters")
    nodes = 0
    def visit(expr, depth=0):
        nonlocal nodes
        nodes += 1
        if ((not bound.budget and nodes > MAX_EXPRESSION_NODES) or depth > bound.expression_depth
                or not isinstance(expr, list) or not expr):
            raise ValueError("expression exceeds its depth/node/shape profile")
        op = expr[0]
        if op == "input" and len(expr) == 2 and expr[1] in ("x", "y"):
            return
        if op == "const" and len(expr) == 2:
            word(expr[1]); return
        if op == "not" and len(expr) == 2:
            visit(expr[1], depth + 1); return
        if op in ("shl", "lshr") and len(expr) == 3:
            visit(expr[1], depth + 1)
            integer(expr[2], 0, WORD_SHIFT_MAX, "shift")
            return
        if op in ("add", "sub", "mul", "xor", "and", "or") and len(expr) == 3:
            visit(expr[1], depth + 1); visit(expr[2], depth + 1); return
        raise ValueError("unsupported expression constructor")
    visit(problem["expression"])
    require_expression_size(problem["expression"], nodes, problem)
    if len(canonical(problem)) > MAX_JSON_BYTES:
        raise ValueError("problem exceeds its encoded byte profile")
    return json.loads(canonical(problem))


def evaluate(expr: list, x: int, y: int) -> int:
    """Mathematical integer oracle, separate from machine-byte evaluation."""
    op = expr[0]
    if op == "input":
        return {"x": x, "y": y}[expr[1]] & MASK
    if op == "const":
        return word(expr[1])
    left = evaluate(expr[1], x, y)
    if op == "not":
        return (~left) & MASK
    if op == "shl":
        return (left << expr[2]) & MASK
    if op == "lshr":
        return left >> expr[2]
    right = evaluate(expr[2], x, y)
    return {"add": lambda: left + right, "sub": lambda: left - right,
            "mul": lambda: left * right, "xor": lambda: left ^ right,
            "and": lambda: left & right, "or": lambda: left | right}[op]() & MASK
