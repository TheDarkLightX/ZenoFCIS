"""Solver unrealizability: is there an admitted program of length k with cost below a bound?

For one length k, each of the k slots chooses a grammar form through a bounded selector over exactly the problem's
palette (its `grammar`, in order, the list the enumerator walks). Each form's semantics come from the profile
checker's own SMT functions, and the next machine state is an If chain over the selector. One query asks for a
selector assignment that is admitted, stays under the cost bound and gives the specified results on every example
state. It is solved by counterexample-guided refinement:

- a satisfying assignment is decoded to bytes and decided by the independent checker; a counterexample becomes a new
  example and the query is asked again;
- unsat on a finite example set means no selector assignment meets even those states, so no admitted program of
  length k with cost below the bound exists under the stated model and palette (with `rules`, no program the exact
  rules keep; only every shorter length unsat as well excludes every cheaper admitted program);
- budget exhaustion, a solver `unknown` or an inconclusive check is inconclusive, never unrealizable.

Exactness of an unsat rests on the encoding ranging over exactly the enumerator's candidate space: the same forms,
the same length, the profile-2 undefined-flag refusal as a constraint, and the checker's own semantics. The tests
cross-check every verdict against exhaustive exact enumeration on small problems. A recorded unsat binds the
query's SMT-LIB text by hash, together with the examples that produced it, so `replay` rebuilds and re-solves it.
Nothing here is a claim of global optimality.
"""

from __future__ import annotations

from .profile_bounds import WORD_BITS

from .costs import VALUES as COSTS

import os
import time

from . import profile2, profile3
from .model import (SCHEMA as SCHEMA1, canonical, digest, evaluate as model_evaluate, family, integer, is_v4, limits,
                    positive, read_json)
from .targets import encode_instruction, encode_program

SCHEMA = "zeno-fcis/machine-realize/1"
RULES_STATEMENT = ("no program of length {length} with {objective} cost below {bound} that the exact-footprint/2 "
                   "duplicate, order and dead rules keep exists under the stated model and palette; with every "
                   "shorter length also unsat, no admitted program of length at most {length} with {objective} cost "
                   "below {bound} exists")
STATEMENT = ("no admitted program of length {length} with {objective} cost below {bound} exists "
             "under the stated model and palette")
MAX_ROUNDS = COSTS["ROUNDS"]
# Existing machine-realize/1 proof-record precondition; raising needs proof-schema qualification.
MAX_COST_BOUND = 1 << 16
# One byte limit for every file written to be replayed (a realize or state-search record, a portfolio proof), kept by
# `write_record` and `read_record` alike, so that every file `--out` or `--proof-out` writes is one `--replay` or
# `portfolio-replay` reads. A partitioned record carries a query hash and examples for every subspace, and a proof every
# delivered record, so either can outgrow the 64 KiB limit that a problem and every other JSON input keep
# (`model.MAX_JSON_BYTES`).
MAX_RECORD_BYTES = COSTS["RECORD_BYTES"]
FRONTIER_BYTES = COSTS["FRONTIER_BYTES"]


class _Profile1:
    """Profile 1: registers only; each form's effect on every register from the checker's own SMT run."""

    def __init__(self, z, context, problem):
        from . import verify
        self.verify, self.problem, self.target = verify, problem, problem["target"]
        x86 = self.target == verify.X86
        self.arguments = ("rdi", "rsi") if x86 else ("a0", "a1")
        self.locations = list(verify._SCRATCH[self.target]) + list(self.arguments)
        self.result = "rax" if x86 else "a0"
        self.flags = ()
        entry = {name: z.BitVec("realize_entry_" + name, WORD_BITS, ctx=context) for name in self.locations}
        inputs = {"x": entry[self.arguments[0]], "y": entry[self.arguments[1]]}
        scratch = {name: entry[name] for name in verify._SCRATCH[self.target]}
        self.entry, self.transfers, self.reads = entry, [], []
        for form in problem["grammar"]:
            decoded = verify.decode(self.target, encode_program(self.target, [form], limits=limits(problem)), limits=verify.limits_for(problem["schema"]))
            if len(decoded) != 2:
                raise ValueError("grammar entry did not decode to one instruction")
            final = {}
            for name in self.locations:
                # Profile 1 returns only its result register; a final move of `name` into it reads that location.
                probe = (verify.Instruction("mov", ("rax", name), 0, 0) if x86
                         else verify.Instruction("add", ("a0", name, "zero"), 0, 0))
                final[name] = verify._machine_smt(z, self.target, [decoded[0], probe, decoded[1]], inputs, scratch)
            self.transfers.append(final)
            self.reads.append(())

    def start(self, z, context, example):
        arguments, initial, _ = example
        registers = self.verify._arguments(self.target, {"x": arguments[0], "y": arguments[1]}, initial)
        return {name: z.BitVecVal(registers[name], WORD_BITS, ctx=context) for name in self.locations}, {}, {}

    def step(self, z, context, index, registers, flags, memory):
        pairs = [(self.entry[name], registers[name]) for name in self.locations]
        return {name: z.substitute(self.transfers[index][name], *pairs) for name in self.locations}, {}, {}

    def flag_effects(self, index):
        return (), (), ()

    def pairs(self, registers, memory, example):
        arguments = example[0]
        return [(registers[self.result],
                 self.verify._ast_concrete(self.problem["expression"], {"x": arguments[0], "y": arguments[1]}))]


class _Profile2:
    """Profile 2: registers and, on x86, CF, ZF, SF and OF; one checker step per slot from the current state."""

    def __init__(self, z, context, problem):
        from . import verify2
        self.verify2, self.problem, self.target = verify2, problem, problem["target"]
        self.x86 = self.target == verify2.X86
        self.locations = list(verify2.REGISTERS[self.target])
        self.flags = verify2.FLAGS if self.x86 else ()
        self.results_names = verify2.RESULTS[self.target][:len(problem["outputs"])]
        self.decoded, self.effects = [], []
        for form in problem["grammar"]:
            decoded = verify2.decode(self.target, encode_program(self.target, [form], limits=limits(problem)), limits=verify2.limits_for(problem["schema"]))
            if len(decoded) != 2:
                raise ValueError("grammar entry did not decode to one instruction")
            self.decoded.append(decoded)
            self.effects.append(verify2.flag_effects(decoded[0]) if self.x86 else ((), (), ()))

    def start(self, z, context, example):
        arguments, initial, flags = example
        registers, entry_flags = self.verify2.entry_state(self.target, list(arguments), initial, flags)
        return ({name: z.BitVecVal(registers[name], WORD_BITS, ctx=context) for name in self.locations},
                {name: z.BoolVal(bool(entry_flags[name]), ctx=context) for name in self.flags}, {})

    def step(self, z, context, index, registers, flags, memory):
        final, final_flags = self.verify2.machine_smt(z, self.target, self.decoded[index], registers, flags, context)
        # A flag the form leaves undefined is never read by an admitted program (see `admitted`), so its
        # placeholder value cannot reach a result.
        placeholder = z.BoolVal(False, ctx=context)
        return ({name: final[name] for name in self.locations},
                {name: placeholder if final_flags.get(name) is None else final_flags[name] for name in self.flags}, {})

    def flag_effects(self, index):
        return self.effects[index]

    def pairs(self, registers, memory, example):
        values = dict(zip(self.problem["inputs"], example[0]))
        return [(registers[name], self.verify2._ast_concrete(output, values))
                for name, output in zip(self.results_names, self.problem["outputs"])]


class _Profile3:
    """Profile 3: registers, x86 flags and every region word as quantified state; region bases must stay intact."""

    bases_rule = True

    def __init__(self, z, context, problem):
        from . import verify2, verify3
        self.verify3, self.problem, self.target = verify3, problem, problem["target"]
        verify3._palette(problem)
        self.x86 = self.target == verify3.X86
        self.locations = list(verify3.REGISTERS[self.target])
        self.flags = verify3.FLAGS if self.x86 else ()
        self.inputs, self.base_of, self.scratch = verify3._layout(problem)
        self.regions = {region["base"]: region["name"] for region in problem["regions"]}
        self.writable = [r["name"] for r in problem["regions"] if r["access"] == "read-write"]
        self.results_names = verify3.RESULTS[self.target][:len(problem["outputs"])]
        self.decoded, self.effects, self.bases = [], [], sorted(self.regions)
        for form in problem["grammar"]:
            decoded = verify3.decode(self.target, encode_program(self.target, [form], limits=limits(problem)), limits=verify3.limits_for(problem["schema"]))
            if len(decoded) != 2:
                raise ValueError("grammar entry did not decode to one instruction")
            ins = decoded[0]
            self.decoded.append(ins)
            self.effects.append(verify2.flag_effects(ins) if self.x86 else ((), (), ()))

    def base_effect(self, index):
        """(region base this form addresses or None, register it writes or None), as `verify3.admit` reads them."""
        ins = self.decoded[index]
        read = self.verify3._access(ins.form())[0] if ins.op in self.verify3.MEMORY else None
        written = None if ins.op in ("cmp", "test", "nop", "store") else ins.operands[0]
        return read, written

    def start(self, z, context, example):
        inputs, bases, initial, flags, memory = example
        word = lambda value: z.BitVecVal(value, WORD_BITS, ctx=context)
        registers = {name: word(initial.get(name, 0)) for name in self.scratch}
        registers.update({self.inputs[n]: word(v) for n, v in zip(self.problem["inputs"], inputs)})
        registers.update({self.base_of[r["name"]]: word(v) for r, v in zip(self.problem["regions"], bases)})
        entry_flags = {name: z.BoolVal(bool((flags or {}).get(name, 0)), ctx=context) for name in self.flags}
        return registers, entry_flags, {r["name"]: [word(v) for v in memory[r["name"]]] for r in self.problem["regions"]}

    def step(self, z, context, index, registers, flags, memory):
        r, f, m = dict(registers), dict(flags), {name: list(words) for name, words in memory.items()}
        if not self.x86:
            r["zero"] = z.BitVecVal(0, WORD_BITS, ctx=context)
        self.verify3._step_smt(z, self.target, self.decoded[index], r, f, m, self.regions, context)
        r.pop("zero", None)
        placeholder = z.BoolVal(False, ctx=context)
        return ({name: r[name] for name in self.locations},
                {name: placeholder if f.get(name) is None else f[name] for name in self.flags}, m)

    def flag_effects(self, index):
        return self.effects[index]

    def pairs(self, registers, memory, example):
        inputs, _, _, _, initial = example
        values = dict(zip(self.problem["inputs"], inputs))
        results, words = profile3.expected(self.problem, values, {n: list(v) for n, v in initial.items()})
        pairs = [(registers[name], value) for name, value in zip(self.results_names, results)]
        pairs += [(term, value) for name in self.writable for term, value in zip(memory[name], words[name])]
        pairs += [(term, value) for name, terms in memory.items() if name not in self.writable
                  for term, value in zip(terms, initial[name])]
        return pairs


def _profile(z, context, problem):
    if family(problem) == profile2.SCHEMA:
        return _Profile2(z, context, problem)
    if family(problem) == SCHEMA1:
        return _Profile1(z, context, problem)
    if family(problem) == profile3.SCHEMA:
        return _Profile3(z, context, problem)
    raise ValueError("realize supports profiles 1, 2 and 3 only")


def _select(z, selector, values, indices=None):
    """values[i] when the selector is indices[i]; range constraints keep the selector inside its forms."""
    indices = range(len(values)) if indices is None else indices
    term = values[-1]
    for position in range(len(values) - 2, -1, -1):
        term = z.If(selector == indices[position], values[position], term)
    return term


def _example_json(example):
    if len(example) == 5:
        inputs, bases, initial, flags, regions = example
        return {"inputs": [str(v) for v in inputs], "bases": [str(v) for v in bases],
                "initial_registers": {k: str(v) for k, v in sorted(initial.items())},
                "initial_flags": None if flags is None else {k: int(v) for k, v in sorted(flags.items())},
                "initial_regions": {k: [str(v) for v in words] for k, words in sorted(regions.items())}}
    arguments, initial, flags = example
    return {"arguments": [str(v) for v in arguments], "initial_registers": {k: str(v) for k, v in sorted(initial.items())},
            "initial_flags": None if flags is None else {k: int(v) for k, v in sorted(flags.items())}}


def _example(value):
    flags = value["initial_flags"]
    flags = None if flags is None else {k: int(v) for k, v in flags.items()}
    initial = {k: int(v) for k, v in value["initial_registers"].items()}
    if "initial_regions" in value:
        return (tuple(int(v) for v in value["inputs"]), tuple(int(v) for v in value["bases"]), initial, flags,
                {k: tuple(int(v) for v in words) for k, words in value["initial_regions"].items()})
    return tuple(int(v) for v in value["arguments"]), initial, flags


def _templates(z, context, profile, problem):
    """Single-form checker transfers, with identities and unobserved flag values removed.

    Profiles 1-3 observe registers and (for profile 3) memory, never final flags. When no form reads a flag, no
    flag value can reach an observation. Otherwise retain all flag values; query's admission tracks definedness.
    """
    keep_flags = any(profile.flag_effects(i)[0] for i in range(len(problem["grammar"])))
    registers = {n: z.BitVec("realize_entry_" + n, WORD_BITS, ctx=context) for n in profile.locations}
    flags = {n: z.Bool("realize_entry_flag_" + n, ctx=context) for n in profile.flags}
    memory = {r["name"]: [z.BitVec(f"realize_entry_memory_{r['name']}_{i}", WORD_BITS, ctx=context)
                           for i in range(r["words"])] for r in problem.get("regions", [])}

    def flatten(registers, flags, memory):
        return {**registers, **{"flag_" + n: v for n, v in flags.items() if keep_flags},
                **{f"memory_{n}_{i}": v for n, words in memory.items() for i, v in enumerate(words)}}

    entry = flatten(registers, flags, memory)
    transfers = []
    for i in range(len(problem["grammar"])):
        final = {n: z.simplify(v) for n, v in flatten(*profile.step(z, context, i, registers, flags, memory)).items()}
        transfers.append({n: v for n, v in final.items() if not v.eq(entry[n])})
    return entry, transfers, flatten, keep_flags


def _byte_cost(z, context, selectors, slots, sizes, terminal):
    """Exact size classes, with enough bits for every prefix and the largest complete program."""
    width = max(1, (terminal + len(selectors) * max(sizes, default=0)).bit_length())
    word = lambda value: z.BitVecVal(value, width, ctx=context)
    total = word(terminal)
    for selector, forms in zip(selectors, slots):
        base = min(sizes[i] for i in forms)
        extra = word(0)
        for size in sorted({sizes[i] for i in forms} - {base}):
            extra = z.If(z.Or([selector == i for i in forms if sizes[i] == size]), word(size - base), extra)
        total = total + word(base) + extra
    return total


def query(z, problem, length, bound, examples, ranges=None, rules=False, encoding=2):
    """(solver, selectors, profile) for one length; deterministic in its inputs, so its SMT-LIB text replays.

    `ranges`, one (low, high) per slot, restricts each slot to forms low..high-1 of the palette: the query of one
    subspace of a partition. Without it every slot ranges over the whole palette. With `rules`, the exact
    duplicate, order and dead rules of the enumerator are added as constraints over the selectors
    (`realize_rules`); the slot ranges stay as they are."""
    if type(encoding) is not int or encoding not in (1, 2):
        raise ValueError("unknown realize encoding")
    context = z.Context()
    profile = _profile(z, context, problem)
    grammar = problem["grammar"]
    sizes = [len(encode_instruction(problem["target"], form)) for form in grammar]
    terminal = len(encode_program(problem["target"], [], limits=limits(problem)))
    solver = z.Solver(ctx=context)
    palette = len(grammar)
    selectors = [(z.BitVec(f"realize_slot_{j}", max(1, (palette - 1).bit_length()), ctx=context) if encoding == 2
                  else z.Int(f"realize_slot_{j}", ctx=context)) for j in range(length)]
    for selector in selectors:
        if encoding == 2:
            # Extend the guard so a power-of-two palette size is representable too.
            solver.add(z.ULT(z.ZeroExt(1, selector), palette))
        else:
            solver.add(selector >= 0, selector < palette)
    if ranges is None:
        slots = [list(range(palette))] * length
    else:
        if len(ranges) != length or not all(0 <= low < high <= palette for low, high in ranges):
            raise ValueError("subspace ranges must give one nonempty palette range per slot")
        slots = [list(range(low, high)) for low, high in ranges]
        for selector, (low, high) in zip(selectors, ranges):
            if encoding == 2:
                solver.add(z.UGE(selector, low), z.ULT(z.ZeroExt(1, selector), high))
            else:
                solver.add(selector >= low, selector < high)
    if encoding == 2:
        if length and not palette:
            solver.add(z.BoolVal(False, ctx=context))
        else:
            total = _byte_cost(z, context, selectors, slots, sizes, terminal)
            if limits(problem).code_bytes < 1 << total.size():
                solver.add(z.ULE(total, limits(problem).code_bytes))
            if problem["objective"] == "bytes" and bound is not None and bound < 1 << total.size():
                solver.add(z.ULT(total, bound))
        entry, transfers, flatten, keep_flags = _templates(z, context, profile, problem)
    else:
        total = terminal + sum((_select(z, s, [z.IntVal(sizes[i], ctx=context) for i in forms], forms)
                                for s, forms in zip(selectors, slots)), z.IntVal(0, ctx=context))
        solver.add(total <= limits(problem).code_bytes)
        if problem["objective"] == "bytes" and bound is not None:
            solver.add(total < bound)
    if profile.flags and (encoding == 1 or keep_flags):
        defined = {name: z.BoolVal(True, ctx=context) for name in profile.flags}
        for selector, forms in zip(selectors, slots):
            for index in forms:
                reads = profile.flag_effects(index)[0]
                if reads:
                    solver.add(z.Implies(selector == index, z.And([defined[name] for name in reads])))
            after = {}
            for name in profile.flags:
                options = []
                for index in forms:
                    _, written, undefined = profile.flag_effects(index)
                    options.append(z.BoolVal(False, ctx=context) if name in undefined
                                   else z.BoolVal(True, ctx=context) if name in written else defined[name])
                after[name] = _select(z, selector, options, forms)
            defined = after
    if getattr(profile, "bases_rule", False):
        intact = {base: z.BoolVal(True, ctx=context) for base in profile.bases}
        for selector, forms in zip(selectors, slots):
            for index in forms:
                read = profile.base_effect(index)[0]
                if read is not None:
                    solver.add(z.Implies(selector == index, intact[read]))
            intact = {base: _select(z, selector, [z.BoolVal(False, ctx=context) if profile.base_effect(i)[1] == base
                                                  else intact[base] for i in forms], forms)
                      for base in profile.bases}
    if rules:
        from . import realize_rules
        found = realize_rules.tables(problem)
        if found is None:
            raise ValueError("rules need a derivable footprint for every palette form")
        realize_rules.constrain(z, solver, selectors, slots, *found)
    for e, example in enumerate(examples):
        registers, flags, memory = profile.start(z, context, example)
        if encoding == 2:
            state = flatten(registers, flags, memory)
            for j, (selector, forms) in enumerate(zip(selectors, slots)):
                pairs = [(entry[n], v) for n, v in state.items()]
                after = dict(state)
                for name in state:
                    changes = [(i, transfers[i][name]) for i in forms if name in transfers[i]]
                    if not changes:
                        continue
                    term = state[name]
                    for i, value in reversed(changes):
                        term = z.If(selector == i, z.substitute(value, *pairs), term)
                    after[name] = z.Const(f"realize_e{e}_slot{j}_{name}", term.sort())
                    solver.add(after[name] == term)
                state = after
            registers = {n: state[n] for n in registers}
            memory = {n: [state[f"memory_{n}_{i}"] for i in range(len(words))] for n, words in memory.items()}
            for actual, value in profile.pairs(registers, memory, example):
                solver.add(actual == z.BitVecVal(value, WORD_BITS, ctx=context))
            continue
        for selector, forms in zip(selectors, slots):
            steps = [profile.step(z, context, index, registers, flags, memory) for index in forms]
            registers = {name: _select(z, selector, [s[0][name] for s in steps], forms) for name in profile.locations}
            flags = {name: _select(z, selector, [s[1][name] for s in steps], forms) for name in profile.flags}
            memory = {name: [_select(z, selector, [s[2][name][i] for s in steps], forms) for i in range(len(words))]
                      for name, words in memory.items()}
        for actual, value in profile.pairs(registers, memory, example):
            solver.add(actual == z.BitVecVal(value, WORD_BITS, ctx=context))
    return solver, selectors, profile


def _zero_exclusions(problem, bound):
    """A nonzero result at zero needs a form that takes the zero register file outside itself."""
    if family(problem) not in (SCHEMA1, profile2.SCHEMA):
        return []
    from . import verify2
    target = verify2.X86 if problem["target"].startswith("x86_") else verify2.RV64
    decoded = [verify2.decode(target, encode_program(problem["target"], [f], limits=limits(problem)), limits=verify2.limits_for(problem["schema"]))[0] for f in problem["grammar"]]
    if any(verify2.flag_effects(ins)[0] for ins in decoded):
        return []
    # Each profile's own specification semantics, at the all-zero inputs.
    at_zero = ([profile2.evaluate(output, dict.fromkeys(problem["inputs"], 0)) for output in problem["outputs"]]
               if family(problem) == profile2.SCHEMA else [model_evaluate(problem["expression"], 0, 0)])
    if not any(at_zero):
        return []
    outside = []
    for i, ins in enumerate(decoded):
        registers = dict.fromkeys(verify2.REGISTERS[target], 0)
        if target == verify2.X86:
            verify2._x86_concrete(ins, registers, dict.fromkeys(verify2.FLAGS, 0))
        else:
            registers["zero"] = 0
            verify2._rv_concrete(ins, registers)
        if any(registers.values()):
            outside.append(i)
    sizes = [len(encode_instruction(problem["target"], f)) for f in problem["grammar"]]
    terminal = len(encode_program(problem["target"], [], limits=limits(problem)))
    excluded = [0]
    for k in range(1, problem["max_instructions"] + 1):
        if sizes and problem["objective"] == "bytes" and (not outside or (bound is not None and
                terminal + min(sizes[i] for i in outside) + (k - 1) * min(sizes) >= bound)):
            excluded.append(k)
    return excluded


def _lengths(problem, bound, encoding=2):
    """(asked, excluded by cost or the zero-state rule, empty), without changing the legacy three-list interface.

    Encoding 2 adds the checked zero-state lower bound to the ordinary cheapest-form bound. Its exclusions are
    also recorded separately, as `excluded_by_zero_state`, so replay recomputes both lists. Encoding 1 keeps the
    original arithmetic and empty-palette handling.
    """
    sizes = [len(encode_instruction(problem["target"], form)) for form in problem["grammar"]]
    terminal = len(encode_program(problem["target"], [], limits=limits(problem)))
    zero = _zero_exclusions(problem, bound) if encoding == 2 else []
    asked, excluded, empty = [], [], []
    for length in range(problem["max_instructions"] + 1):
        least = length if problem["objective"] == "instructions" else terminal + length * min(sizes, default=0)
        if length in zero or (bound is not None and least >= bound):
            excluded.append(length)
        elif length > 0 and not sizes:
            empty.append(length)
        else:
            asked.append(length)
    return asked, excluded, empty


def _query_smt2(solver, encoding=2):
    if encoding == 1:
        return solver.to_smt2()
    # A solved solver can retain model-converter terms that affect Z3's alias printing. Copy only the assertions
    # into a fresh context, so their text depends on the query, not on how far the solver has prepared it.
    import z3 as z
    context = z.Context()
    clean = z.Solver(ctx=context)
    clean.add(solver.assertions().translate(context))
    return clean.to_smt2()


def _query_hash(solver, encoding=2):
    return digest(_query_smt2(solver, encoding).encode())


def _minimum_bytes(problem, ranges):
    sizes = [len(encode_instruction(problem["target"], form)) for form in problem["grammar"]]
    return len(encode_program(problem["target"], [], limits(problem))) + sum(min(sizes[low:high]) for low, high in ranges)


def _sufficient(problem, proved, wanted):
    return problem["objective"] == "instructions" or proved is None or (wanted is not None and wanted <= proved)


def _subtract(box, cut):
    """Disjoint boxes for box minus cut. This geometry knows nothing about the solver or partitioner."""
    overlap = [(max(a, c), min(b, d)) for (a, b), (c, d) in zip(box, cut)]
    if any(a >= b for a, b in overlap):
        return [box]
    rest, middle = [], list(box)
    for slot, (low, high) in enumerate(overlap):
        a, b = middle[slot]
        if a < low:
            rest.append(middle[:slot] + [(a, low)] + middle[slot + 1:])
        if high < b:
            rest.append(middle[:slot] + [(high, b)] + middle[slot + 1:])
        middle[slot] = (low, high)
    return rest


def _remaining(box, leaves):
    boxes = [box]
    for leaf in leaves:
        boxes = [piece for b in boxes for piece in _subtract(b, leaf["ranges"])]
    return boxes


def _valid_box(ranges, length, palette):
    return (isinstance(ranges, (list, tuple)) and len(ranges) == length and all(
        isinstance(r, (list, tuple)) and len(r) == 2 and all(type(v) is int for v in r)
        and 0 <= r[0] < r[1] <= palette for r in ranges))


def _leaves(problem, records, length, bound, rules=None):
    """A disjoint refinement of reusable leaves. Clipped leaves retain the original query's box and bound.

    Records are evidence, not certificates: the consumer's replay still has to re-solve their queries. Session
    frontiers additionally bind the exact local sources/solver, under the session's trusted-storage premise.
    """
    import copy
    palette, closed = len(problem["grammar"]), []
    for record in records:
        if (record_shape(record) or record["problem_sha256"] != digest(canonical(problem))
                or record["objective"] != problem["objective"]
                or record.get("rules") not in (None, footprint_scheme())
                or (rules is not None and bool(record.get("rules")) != rules)):
            continue
        for entry in record["lengths"]:
            if entry["length"] != length:
                continue
            parts = entry.get("subspaces", [entry] if entry["status"] == "unrealizable" else [])
            for part in parts:
                leaf = copy.deepcopy(part)
                if "exclusion" not in leaf:
                    leaf.setdefault("query_ranges", leaf.get("ranges"))  # None: legacy whole-space query
                leaf.setdefault("ranges", [[0, palette] for _ in range(length)])
                leaf.setdefault("bound", record["bound"])
                if (not _valid_box(leaf["ranges"], length, palette)
                        or not _sufficient(problem, leaf["bound"], bound)):
                    continue
                if leaf.get("exclusion") == "bytes" and (problem["objective"] != "bytes"
                        or leaf["bound"] is None or leaf["minimum_bytes"] != _minimum_bytes(problem, leaf["ranges"])
                        or leaf["minimum_bytes"] < leaf["bound"]):
                    continue
                for piece in _remaining([tuple(r) for r in leaf["ranges"]], closed):
                    clipped = copy.deepcopy(leaf)
                    clipped["ranges"] = [list(r) for r in piece]
                    if "exclusion" in leaf:
                        clipped["minimum_bytes"] = _minimum_bytes(problem, piece)
                    closed.append(clipped)
    return closed


def covered(problem, records, bound):
    """Independently construct a disjoint cover at every eligible length, including all shorter rule obligations."""
    palette = len(problem["grammar"])
    # The volume/disjointness test is independent of the subtraction used to construct this refinement.
    return all(_covers({"length": length, "subspaces": _leaves(problem, records, length, bound)}, palette)
               for length in _lengths(problem, bound)[0])


def _fragment(problem, bound, length, leaf, timeout_ms, rules):
    """One immediately replayable progress record; its unvisited space remains explicitly inconclusive."""
    asked, excluded, empty = _lengths(problem, bound)
    import copy
    entry = {"length": length, "subspaces": [copy.deepcopy(leaf)], "status": "inconclusive"}
    if _covers(entry, len(problem["grammar"])):
        entry["status"] = "unrealizable"
        entry["statement"] = (RULES_STATEMENT if rules else STATEMENT).format(
            length=length, objective=problem["objective"], bound="infinity" if bound is None else bound)
    skipped = [k for k in asked if k != length]
    record = {"schema": SCHEMA, "encoding": 2, "problem_sha256": digest(canonical(problem)),
              "objective": problem["objective"], "bound": bound, "lengths": [entry], "excluded_by_cost": excluded,
              "excluded_by_empty_palette": empty, "excluded_by_zero_state": _zero_exclusions(problem, bound),
              "skipped_lengths": skipped, "partition": {}, "solver_ms": timeout_ms, "authority": "none",
              "status": "partial" if skipped and entry["status"] == "unrealizable" else entry["status"]}
    if rules:
        record["rules"] = footprint_scheme()
    return record


def frontier(path, records=None, max_bytes=FRONTIER_BYTES):
    """Read or atomically replace a bounded local exclusion store. Source drift refuses reuse; proof replay is
    independent of this store. Only the owning session/process writes it."""
    from . import session
    positive(max_bytes, "frontier bytes")
    if records is None and not path.exists():
        return []
    binding = digest(canonical(session.identity()))
    if records is None:
        value = read_json(path, max_bytes)
        if (not isinstance(value, dict) or value.get("schema") != "zeno-fcis/machine-exclusions/1" or value.get("identity") != binding
                or not isinstance(value.get("records"), list) or any(record_shape(r) for r in value["records"])):
            raise ValueError("exclusion store shape or source/solver binding changed")
        return value["records"]
    session._replace(path, {"schema": "zeno-fcis/machine-exclusions/1", "identity": binding, "records": records},
                     max_bytes)


def _groups(palette, count):
    """Contiguous palette ranges that cover forms 0..palette-1 exactly once."""
    bounds = [palette * g // count for g in range(count + 1)]
    return [(bounds[g], bounds[g + 1]) for g in range(count)]


def _cegis(problem, length, bound, examples, ranges, timeout_ms, max_rounds, deadline, probe_ms=None, rules=False,
           encoding=2, example_path=None):
    """Decide one length, or one subspace of it, before the wall-clock `deadline` (a time.time() value).

    With `probe_ms`, a query that does not answer within it returns status `split`, carrying the examples found so
    far, so that the caller can halve the subspace instead of waiting."""
    import z3 as z
    from . import session
    from .session import _agrees, _checker, _witness
    check = _checker(problem).check
    examples = list(examples)
    entry = {"rounds": 0, "examples": [_example_json(e) for e in examples]}
    box = ranges if ranges is not None else [(0, len(problem["grammar"]))] * length
    if problem["objective"] == "bytes" and bound is not None:
        minimum = _minimum_bytes(problem, box)
        if minimum >= bound:
            return dict(entry, status="unrealizable", exclusion="bytes", minimum_bytes=minimum, examples=[])
    while True:
        examples += [w for w in session.example_states(example_path, problem) if w not in examples]
        entry["examples"] = [_example_json(e) for e in examples]
        remaining = int((deadline - time.time()) * 1000)
        if remaining <= 0 or entry["rounds"] >= max_rounds:
            entry.update(status="inconclusive", reason="budget-exhausted")
            return entry
        entry["rounds"] += 1
        solver, selectors, _ = query(z, problem, length, bound, examples, ranges, rules, encoding)
        # Building the query takes time: the solver gets only what is left of the deadline now.
        remaining = int((deadline - time.time()) * 1000)
        if remaining <= 0:
            entry.update(status="inconclusive", reason="budget-exhausted")
            return entry
        solver.set(timeout=min(timeout_ms if probe_ms is None else probe_ms, remaining))
        answer = solver.check()
        if answer == z.unsat:
            entry.update(status="unrealizable", query_sha256=_query_hash(solver, encoding),
                         examples=[_example_json(e) for e in examples])
            return entry
        if answer != z.sat:
            if probe_ms is not None and remaining > probe_ms:
                entry.update(status="split", carry=examples)
            else:
                entry.update(status="inconclusive", reason="SolverUnknown:" + solver.reason_unknown())
            return entry
        model = solver.model()
        choice = [model.eval(s, model_completion=True).as_long() for s in selectors]
        code = encode_program(problem["target"], [problem["grammar"][i] for i in choice], limits=limits(problem))
        if not all(_agrees(problem, code, e) for e in examples):
            raise ValueError("encoding disagrees with the checker's concrete model on an example state")
        if rules:
            from . import realize_rules
            if not realize_rules.kept(realize_rules.tables(problem)[0], choice):
                raise ValueError("rule constraints admitted a candidate the encoded rules prune")
        remaining = int((deadline - time.time()) * 1000)
        if remaining <= 0:
            entry.update(status="inconclusive", reason="budget-exhausted")
            return entry
        verification = check(problem, code, timeout_ms=max(1, min(timeout_ms, remaining)))
        if verification["status"] == "counterexample":
            witness = _witness(problem, verification)
            examples.append(witness)
            if session.CHECKED is not None:
                session.CHECKED(code, verification)  # only counterexamples; programs are reported after submission
            elif example_path is not None:
                session.remember_example(example_path, problem, _example_json(witness))
            continue
        if verification["status"] == "refused":
            raise ValueError("encoding admitted a program the checker refuses: " + verification["reason"])
        if verification["status"] == "equivalent":
            entry.update(status="realizable", code_hex=code.hex(), forms=choice, verification=verification)
        else:
            entry.update(status="inconclusive", reason="check:" + verification.get("reason", "inconclusive"))
        return entry


def _decide(job):
    """Worker entry point: one subspace in this process, with its own Z3 context."""
    problem, length, bound, ranges, examples, timeout_ms, probe_ms, max_rounds, deadline, rules, example_path = job
    entry = _cegis(problem, length, bound, examples, ranges, timeout_ms, max_rounds, deadline, probe_ms, rules,
                   example_path=example_path)
    entry["ranges"] = [list(r) for r in ranges]
    return entry


def _halve(ranges):
    """Two subspaces that partition `ranges`: the widest slot's range split in the middle."""
    slot = max(range(len(ranges)), key=lambda j: (ranges[j][1] - ranges[j][0], -j))
    low, high = ranges[slot]
    middle = (low + high) // 2
    return [ranges[:slot] + [(low, middle)] + ranges[slot + 1:], ranges[:slot] + [(middle, high)] + ranges[slot + 1:]]


def _partitioned(problem, length, bound, examples, initial, timeout_ms, split_ms, max_rounds, deadline, pool,
                 workers=COSTS["WORKERS"], rules=False, closed=(), on_settle=None, example_path=None):
    """Decide every subspace of one length. `initial` partitions the space and is consumed lazily; with `split_ms`, a
    subspace whose query does not answer in time is halved and its two children are decided next. Unsat needs every
    final subspace unsat; any checked solution makes the length realizable; anything undecided, or left unvisited
    when the deadline passes, makes it inconclusive. At most 2 * `workers` jobs are outstanding, and none starts
    after the deadline."""
    def job(ranges, known):
        probe = split_ms if split_ms is not None and any(high - low > 1 for low, high in ranges) else None
        return (problem, length, bound, [tuple(r) for r in ranges], known, timeout_ms, probe, max_rounds, deadline,
                rules, example_path)

    leaves, undecided, found, splits, rounds = list(closed), [], [], 0, 0
    used = [e for leaf in closed for e in leaf["examples"]]

    def settle(result):
        nonlocal splits, rounds
        rounds += result["rounds"]
        used.extend(e for e in result.get("examples", []) if e not in used)
        if result["status"] == "split":
            splits += 1
            return [job(child, result["carry"]) for child in _halve([tuple(r) for r in result["ranges"]])]
        (found if result["status"] == "realizable" else leaves if result["status"] == "unrealizable"
         else undecided).append(result)
        if result["status"] == "unrealizable":
            result["bound"] = bound
            if on_settle is not None:
                on_settle(length, result)
        return []

    pending, fresh = [], iter(piece for box in initial for piece in _remaining(list(box), closed))

    def take():
        """The next job: split children first, then the next initial subspace; None when none is left."""
        if pending:
            return pending.pop(0)
        ranges = next(fresh, None)
        return None if ranges is None else job(ranges, examples)

    def expired():
        return time.time() >= deadline

    if pool is None:
        while not found and not expired():
            item = take()
            if item is None:
                break
            pending[:0] = settle(_decide(item))
    else:
        from concurrent.futures import FIRST_COMPLETED, wait
        from concurrent.futures.process import BrokenProcessPool
        running = set()
        try:
            while not found:
                while len(running) < COSTS["PENDING_PER_WORKER"] * workers and not expired():
                    item = take()
                    if item is None:
                        break
                    running.add(pool.submit(_decide, item))
                if not running:
                    break
                done, running = wait(running, return_when=FIRST_COMPLETED)
                for future in done:
                    pending[:0] = settle(future.result())
        except BrokenProcessPool:
            # A worker that died decided nothing; the length cannot be unsat without every subspace.
            undecided.append({"status": "inconclusive", "reason": "WorkerProcessFailed", "rounds": 0})
        for future in running:
            future.cancel()
    if not found and take() is not None:
        # Subspaces were left unvisited: the length cannot be unsat without them.
        undecided.append({"status": "inconclusive", "rounds": 0,
                          "reason": "budget-exhausted" if expired() else "unvisited-subspaces"})
    entry = {"length": length, "subspace_count": len(leaves) + len(undecided) + len(found), "splits": splits,
             "rounds": rounds, "subspaces": sorted(leaves, key=lambda r: r["ranges"]), "reused_subspaces": len(closed),
             "examples": used}
    if found:
        best = min(found, key=lambda r: r["ranges"])
        entry.update(status="realizable", code_hex=best["code_hex"], forms=best["forms"],
                     verification=best["verification"], subspace=best["ranges"])
    elif not undecided and _covers(entry, len(problem["grammar"])):
        entry.update(status="unrealizable")
    else:
        entry.update(status="inconclusive", reason=sorted({r.get("reason", "") for r in undecided})
                     or ["incomplete-cover"])
    return entry


def realize(problem, bound=None, timeout_ms=COSTS["SOLVER_MS"], max_rounds=MAX_ROUNDS,
            deadline_ms=COSTS["REALIZE_DEADLINE_MS"], seeds=None, groups=COSTS["GROUPS"], workers=COSTS["WORKERS"],
            split_ms=None, rules=False, skip=(), reuse=(), frontier_path=None, on_settle=None, example_path=None):
    """One record: for every length whose cost can be below `bound` (None = no bound), unrealizable, realizable or
    inconclusive. A realizable length carries checked bytes; the first one found stops the run.

    With `groups` > 1 each slot's palette is split into that many contiguous groups, and every combination of groups
    over the slots is one subspace, decided by its own query; `workers` > 1 decides them in that many processes.
    With `split_ms`, a subspace whose query does not answer within it is halved, as many times as needed (adaptive,
    hierarchical decomposition). All work shares one deadline.

    With `rules`, every query is restricted to the candidates the enumerator's exact duplicate, order and dead rules
    keep (`realize_rules`). An unsat length then states that no kept program of that length exists; because the
    lengths are asked from 0 upward, a record whose every asked length is unsat still says that no admitted program
    below the bound exists, unless lengths were skipped: a record with `skip` covers only the lengths it asked and
    reports `partial` instead of `unrealizable`."""
    import z3 as z
    from .session import _packed_seeds, _seeds, _validated
    problem = _validated(problem)
    if is_v4(problem):
        raise ValueError("NotAvailableForProfile4")
    if rules:
        from . import realize_rules
        if realize_rules.tables(problem) is None:
            raise ValueError("rules need a derivable footprint for every palette form")
    if family(problem) not in (profile2.SCHEMA, profile3.SCHEMA, SCHEMA1):
        raise ValueError("realize supports profiles 1, 2 and 3 only")
    from .session import valid_example
    if seeds is not None and not all(valid_example(problem, _example_json(e)) for e in seeds):
        raise ValueError("a seed is not an admissible entry state")
    if bound is not None:
        integer(bound, 0, MAX_COST_BOUND, "cost bound")
    positive(timeout_ms, "solver timeout")
    positive(max_rounds, "round budget")
    positive(deadline_ms, "deadline")
    positive(groups, "groups per slot")
    positive(workers, "worker processes")
    available = len(os.sched_getaffinity(0)) if hasattr(os, "sched_getaffinity") else os.cpu_count() or 1
    if workers > available:  # the processors this process may use: a fact of the machine, not a chosen limit
        raise ValueError("worker processes exceed the processors this process may use")
    if split_ms is not None:
        positive(split_ms, "split probe")
    reuse = list(reuse)
    # A reused leaf keeps its box and bound but not its query's encoding, and the resumed record is encoding 2, so only
    # encoding-2 evidence is reused. An older record still replays directly.
    if any(not isinstance(r, dict) or r.get("encoding") != 2 for r in reuse):
        raise ValueError("only encoding-2 records can be reused; replay an older record directly")
    for previous in reuse:
        checked = replay(problem, previous, timeout_ms, partial=True)
        if checked["status"] != "replayed":
            raise ValueError("reuse evidence did not replay: " + checked["status"])
    saved = frontier(frontier_path) if frontier_path is not None else []
    reuse += saved
    if any(record_shape(r) or r["problem_sha256"] != digest(canonical(problem)) or r.get("encoding") != 2
           for r in reuse):
        raise ValueError("reuse records must bind this problem, have valid shapes and use encoding 2")
    partitioned = groups > 1 or split_ms is not None or bool(reuse) or frontier_path is not None or on_settle is not None
    began, deadline = time.monotonic(), time.time() + deadline_ms / 1000
    asked, excluded, empty = _lengths(problem, bound)
    # `skip`: lengths the caller already holds unrealizable records for, for this same problem. Only where a length's
    # query does not depend on the bound: the instruction objective, or no bound at all; they are not asked again,
    # and the record lists them, so it alone no longer covers them.
    skip = sorted(set(skip))
    if skip and ((problem["objective"] != "instructions" and bound is not None)
                 or not all(type(k) is int and k in asked for k in skip)):
        raise ValueError("skipped lengths need the instruction objective or no bound, and must be lengths this run "
                         "would ask")
    asked = [length for length in asked if length not in skip]
    palette = len(problem["grammar"])
    palette_groups = _groups(palette, min(groups, palette)) if palette else []
    pool = None
    if partitioned and workers > 1:
        import multiprocessing
        from concurrent.futures import ProcessPoolExecutor
        pool = ProcessPoolExecutor(max_workers=workers, mp_context=multiprocessing.get_context("spawn"))
    lengths, status = [], "unrealizable"

    def settled(length, leaf):
        if frontier_path is None and on_settle is None:
            return
        fragment = _fragment(problem, bound, length, leaf, timeout_ms, rules)
        if frontier_path is not None:
            saved.append(fragment)
            frontier(frontier_path, saved)
        if on_settle is not None:
            on_settle(fragment)

    try:
        for length in asked:
            examples = list((_packed_seeds(problem) or _seeds(problem)) if seeds is None else seeds)
            if partitioned:
                from itertools import product
                # Generated as consumed: the number of subspaces grows exponentially with the length.
                initial = ([palette_groups[g] for g in combo]
                           for combo in product(range(len(palette_groups)), repeat=length))
                entry = _partitioned(problem, length, bound, examples, initial, timeout_ms, split_ms, max_rounds,
                                     deadline, pool, workers, rules, _leaves(problem, reuse, length, bound, rules),
                                     settled, example_path)
            else:
                entry = {"length": length, **_cegis(problem, length, bound, examples, None, timeout_ms, max_rounds,
                                                    deadline, rules=rules, example_path=example_path)}
            if entry["status"] == "unrealizable":
                entry["statement"] = (RULES_STATEMENT if rules else STATEMENT).format(
                    length=length, objective=problem["objective"], bound="infinity" if bound is None else bound)
            lengths.append(entry)
            if entry["status"] == "realizable":
                status = "realizable"
                break
            if entry["status"] == "inconclusive":
                status = "inconclusive"
    finally:
        if pool is not None:
            pool.shutdown(wait=True, cancel_futures=True)
    record = {"schema": SCHEMA, "encoding": 2, "status": status, "problem_sha256": digest(canonical(problem)),
              "objective": problem["objective"], "bound": bound, "lengths": lengths,
              "excluded_by_cost": excluded, "excluded_by_empty_palette": empty, "z3_version": z.get_version_string(),
              "elapsed_seconds": time.monotonic() - began, "solver_ms": timeout_ms, "global_optimality": False,
              "authority": "none", "excluded_by_zero_state": _zero_exclusions(problem, bound)}
    if skip:
        record["skipped_lengths"] = skip
        if status == "unrealizable":
            # Only the asked lengths are unrealizable; the skipped ones rest on other records.
            record["status"] = "partial"
    if partitioned:
        record["partition"] = {"groups_per_slot": len(palette_groups), "palette_groups": [list(g) for g in palette_groups],
                               "workers": workers, "split_ms": split_ms}
    if rules:
        record["rules"] = footprint_scheme()
    return record


def footprint_scheme():
    from .footprint import SCHEME
    return SCHEME


def _covers(entry, palette):
    """Independently of how they were made: the recorded subspaces lie in the palette, are pairwise disjoint and
    their sizes add up to the whole space, so they cover every candidate exactly once."""
    from math import prod
    boxes = [[tuple(r) for r in s["ranges"]] for s in entry["subspaces"]]
    if any(len(b) != entry["length"] or not all(0 <= low < high <= palette for low, high in b) for b in boxes):
        return False
    if sum(prod(high - low for low, high in b) for b in boxes) != palette ** entry["length"]:
        return False
    return not any(all(a[0] < b[1] and b[0] < a[1] for a, b in zip(boxes[i], boxes[j]))
                   for i in range(len(boxes)) for j in range(i + 1, len(boxes)))


def _derived_status(statuses):
    if statuses and statuses[-1] == "realizable":
        return "realizable"
    return "inconclusive" if "inconclusive" in statuses else "unrealizable"


def _too_large():
    return f"RecordTooLarge: records and proofs are limited to {MAX_RECORD_BYTES} bytes"


def write_record(path, record):
    """Write a record's or proof's canonical bytes to a new file; over the limit it is refused and nothing is
    written."""
    from .session import _write
    data = canonical(record) + b"\n"
    if len(data) > MAX_RECORD_BYTES:
        raise ValueError(_too_large())
    _write(path, data)


def read_record(path):
    """A record or proof file for replay, read under the same limit `write_record` keeps."""
    if not path.is_symlink() and path.is_file() and path.stat().st_size > MAX_RECORD_BYTES:
        raise ValueError(_too_large())
    return read_json(path, MAX_RECORD_BYTES)


_exact_int = lambda value: type(value) is int  # bool is not int here: False and 0.0 are not lengths
_WORD_LIMIT = 1 << 64
_WORD_DIGITS = len(str(_WORD_LIMIT - 1))  # 20: checked before converting, so a huge string is never parsed


def _word(value) -> bool:
    """A canonical unsigned 64-bit decimal word, as `_example_json` writes it."""
    return (type(value) is str and value.isascii() and value.isdecimal() and len(value) <= _WORD_DIGITS
            and (value == "0" or value[0] != "0") and int(value) < _WORD_LIMIT)


def canonical_hex(value) -> bool:
    """Lowercase hex of whole bytes, as every record and proof writes code."""
    try:
        return type(value) is str and bytes.fromhex(value).hex() == value
    except ValueError:
        return False


def _example_shape(example) -> bool:
    """Whether one recorded example has exactly the fields `_example_json` writes, with their exact types."""
    words = lambda value: isinstance(value, list) and all(_word(v) for v in value)
    registers = lambda value: isinstance(value, dict) and all(type(k) is str and _word(v) for k, v in value.items())
    flags = lambda value: value is None or (isinstance(value, dict) and all(
        type(k) is str and _exact_int(v) and v in (0, 1) for k, v in value.items()))
    if not isinstance(example, dict):
        return False
    if set(example) == {"arguments", "initial_registers", "initial_flags"}:
        return words(example["arguments"]) and registers(example["initial_registers"]) and flags(
            example["initial_flags"])
    if set(example) == {"inputs", "bases", "initial_registers", "initial_flags", "initial_regions"}:
        return (words(example["inputs"]) and words(example["bases"]) and registers(example["initial_registers"])
                and flags(example["initial_flags"]) and isinstance(example["initial_regions"], dict)
                and all(type(k) is str and words(v) for k, v in example["initial_regions"].items()))
    return False


def _example_fits(problem, example) -> bool:
    """Whether a well-shaped example (`_example_shape`) has the arity and regions of this problem: two arguments for
    profile 1, one per input for profile 2, and for profile 3 one per input, one base per region and every region's
    words."""
    if family(problem) == profile3.SCHEMA:
        regions = {r["name"]: r["words"] for r in problem["regions"]}
        return ("initial_regions" in example and len(example["inputs"]) == len(problem["inputs"])
                and len(example["bases"]) == len(regions) and set(example["initial_regions"]) == set(regions)
                and all(len(words) == regions[name] for name, words in example["initial_regions"].items()))
    count = 2 if family(problem) == SCHEMA1 else len(problem["inputs"])
    return "arguments" in example and len(example["arguments"]) == count


def record_shape(record) -> list:
    """Every way the record's shape is wrong, checked before replay reads any field: each field replay or a proof
    reads, with its exact type. A record with any failure here is not replayed at all."""
    if not isinstance(record, dict):
        return ["the record is not an object"]
    failures = []
    if "encoding" in record and not (_exact_int(record["encoding"]) and record["encoding"] == 2):
        failures.append("the record's encoding is malformed or unknown")
    ints = lambda value: isinstance(value, list) and all(_exact_int(k) and k >= 0 for k in value)
    if record.get("schema") != SCHEMA or type(record.get("problem_sha256")) is not str:
        failures.append("the record does not name its schema and problem")
    if record.get("status") not in ("unrealizable", "realizable", "inconclusive", "partial"):
        failures.append("the record's status is unknown")
    if record.get("objective") not in ("instructions", "bytes"):
        failures.append("the record's objective is unknown")
    if record.get("bound") is not None and not (_exact_int(record["bound"]) and 0 <= record["bound"] <= MAX_COST_BOUND):
        failures.append("the record's bound is not an integer cost")
    if not ints(record.get("excluded_by_cost")) or not ints(record.get("excluded_by_empty_palette", [])) \
            or not ints(record.get("skipped_lengths", [])):
        failures.append("the record's length lists are not lists of integer lengths")
    if "encoding" in record and not ints(record.get("excluded_by_zero_state")):
        failures.append("the record's zero-state exclusions are not a list of integer lengths")
    if "solver_ms" in record and not (_exact_int(record["solver_ms"]) and record["solver_ms"] >= 1):
        failures.append("the record's solver time is not a positive integer")
    entries = record.get("lengths")
    if not isinstance(entries, list):
        return failures + ["the record's lengths are not a list"]
    for k, entry in enumerate(entries):
        where = f"entry {k}"
        if not isinstance(entry, dict) or not _exact_int(entry.get("length")) or entry["length"] < 0:
            failures.append(f"{where}: not an entry with an integer length")
            continue
        status = entry.get("status")
        if status not in ("unrealizable", "realizable", "inconclusive"):
            failures.append(f"{where}: unknown status")
        elif status == "realizable" and not canonical_hex(entry.get("code_hex")):
            failures.append(f"{where}: a realizable entry without canonical lowercase code")
        if "examples" in entry and (not isinstance(entry["examples"], list)
                                     or not all(_example_shape(e) for e in entry["examples"])):
            failures.append(f"{where}: malformed examples")
        if status == "unrealizable" or "subspaces" in entry:
            parts = entry.get("subspaces") if "subspaces" in entry else [entry]
            if (not isinstance(parts, list) or (status == "unrealizable" and
                    (type(entry.get("statement")) is not str or not parts))):
                failures.append(f"{where}: an unrealizable entry without its statement and queries")
                continue
            for part in parts:
                ranges = part.get("ranges") if isinstance(part, dict) and "subspaces" in entry else None
                box_shape = lambda value: isinstance(value, (list, tuple)) and all(
                    isinstance(r, (list, tuple)) and len(r) == 2 and all(_exact_int(x) for x in r) for r in value)
                if (not isinstance(part, dict) or part.get("status") != "unrealizable"
                        or not isinstance(part.get("examples"), list)
                        or not all(_example_shape(e) for e in part["examples"])
                        or ("subspaces" in entry and not box_shape(ranges))
                        or (part.get("query_ranges") is not None and not box_shape(part["query_ranges"]))
                        or (part.get("bound") is not None and not (_exact_int(part["bound"])
                                                                 and 0 <= part["bound"] <= 1 << 16))):
                    failures.append(f"{where}: a query is malformed")
                    break
                if "exclusion" in part:
                    valid = (part["exclusion"] == "bytes" and _exact_int(part.get("minimum_bytes"))
                             and part["minimum_bytes"] >= 0 and not part["examples"]
                             and "query_sha256" not in part and "query_ranges" not in part)
                else:
                    valid = type(part.get("query_sha256")) is str
                if not valid:
                    failures.append(f"{where}: a query is malformed")
                    break
    return failures


def replay(problem, record, timeout_ms=COSTS["REPLAY_SOLVER_MS"], partial=False):
    """Re-establish a record's whole claim, not only its queries.

    A record that skipped lengths covers only the lengths it asked; it replays only with `partial`, and then claims
    `partial` instead of `unrealizable` (a caller combining records must cover the skipped lengths itself).

    The eligible and excluded lengths are recomputed from the problem, objective and bound. Every eligible length
    must appear once, in order, with the record's status following from its entries; a realizable record may end at
    its realizable length. Each unrealizable entry must carry the exact statement and either one query or subspaces
    that exactly cover the palette space; each query is rebuilt from its examples, must have the recorded hash and
    must stay unsat. A realizable entry's bytes must recheck equivalent, at that length and below the bound. A query
    that runs out of `timeout_ms` makes the replay inconclusive; the record's `solver_ms` says how long its queries
    were given."""
    import z3 as z
    from .session import _checker, _validated, valid_example
    problem = _validated(problem)
    if is_v4(problem):
        raise ValueError("NotAvailableForProfile4")
    refused = lambda reasons: {"schema": SCHEMA, "status": "failed", "claim": None, "failures": reasons,
                               "unsettled": [], "replayed": [], "authority": "none"}
    malformed = record_shape(record)
    if malformed:
        return refused(malformed)
    if record["problem_sha256"] != digest(canonical(problem)):
        return refused(["the record does not bind this problem"])
    examples = [e for entry in record["lengths"] for part in [entry] + entry.get("subspaces", [])
                for e in part.get("examples", [])]
    if not all(valid_example(problem, e) for e in examples):
        return refused(["an example does not have this problem's arguments or regions"])
    bound = record.get("bound")
    failures, unsettled, replayed = [], [], []
    if record.get("objective") != problem["objective"]:
        failures.append("objective differs from the problem's")
    skipped = record.get("skipped_lengths") or []
    if skipped and not partial:
        failures.append("the record skips lengths, so it alone does not cover them")
    encoding = record.get("encoding", 1)
    asked, excluded, empty = _lengths(problem, bound, encoding)
    if encoding == 2 and record["excluded_by_zero_state"] != _zero_exclusions(problem, bound):
        failures.append("zero-state exclusions differ from the problem's")
    if not isinstance(skipped, list) or not all(type(k) is int and k in asked for k in skipped):
        failures.append("skipped lengths are not lengths this record would ask")
        skipped = []
    asked = [length for length in asked if length not in skipped]
    if record.get("excluded_by_cost") != excluded:
        failures.append("cost-excluded lengths differ from the bound's")
    if record.get("excluded_by_empty_palette", []) != empty:
        failures.append("empty-palette lengths differ from the problem's")
    entries = record["lengths"]
    labels = [e["length"] for e in entries]  # exact integers: record_shape refused anything else
    statuses = [e.get("status") for e in entries]
    if labels != asked[:len(labels)]:
        failures.append("lengths are missing, repeated, relabelled or out of order")
    if any(status not in ("unrealizable", "realizable", "inconclusive") for status in statuses):
        failures.append("unknown entry status")
    if "realizable" in statuses[:-1]:
        failures.append("an entry follows a realizable length")
    if _derived_status(statuses) != "realizable" and len(entries) != len(asked):
        failures.append("not every eligible length is present")
    derived = _derived_status(statuses)
    if record.get("status") != ("partial" if skipped and derived == "unrealizable" else derived):
        failures.append("record status does not follow from its entries")
    partitioned = "partition" in record
    rules = "rules" in record
    if rules and record["rules"] != footprint_scheme():
        failures.append("rules scheme differs from this source's")
    undecided = []  # lengths the record itself leaves open: they settle nothing, so the record alone is unsettled
    for entry in entries:
        length = entry["length"]
        if length not in asked:
            continue  # already a failure above: a label the bound or problem does not ask
        if entry.get("status") == "inconclusive":
            undecided.append(length)
        if entry.get("status") == "realizable":
            try:
                code = bytes.fromhex(entry.get("code_hex", ""))
            except (TypeError, ValueError):
                failures.append(f"length {length}: entry is malformed")
                continue
            verification = _checker(problem).check(problem, code, timeout_ms=timeout_ms)
            cost = verification.get("cost") or {}
            primary = cost.get("bytes") if problem["objective"] == "bytes" else cost.get("instructions")
            # The decoded cost is established even when the solver did not answer, so a mismatch fails first.
            if cost and (cost.get("instructions") != length or (bound is not None and not primary < bound)):
                failures.append(f"length {length}: the recorded bytes are not a program of this length below the "
                                f"bound")
            elif verification["status"] == "inconclusive":
                unsettled.append(f"length {length}: the recorded bytes' recheck was inconclusive")
            elif verification["status"] != "equivalent":
                failures.append(f"length {length}: the recorded bytes do not recheck equivalent")
        if entry.get("status") != "unrealizable" and "subspaces" not in entry:
            continue
        if entry.get("status") == "unrealizable" and entry.get("statement") != (
                RULES_STATEMENT if rules else STATEMENT).format(
                    length=length, objective=problem["objective"], bound="infinity" if bound is None else bound):
            failures.append(f"length {length}: statement does not match the bound")
        if (partitioned != ("subspaces" in entry) or ("subspaces" in entry and
                ("query_sha256" in entry or "exclusion" in entry))):
            failures.append(f"length {length}: entry shape does not match the record's mode")
            continue
        parts = entry.get("subspaces", [entry])
        covered = "subspaces" not in entry or _covers(entry, len(problem["grammar"]))
        if entry["status"] == "unrealizable" and not covered:
            failures.append(f"length {length}: subspaces do not cover the palette space exactly once")
        for part in parts:
            ranges = part.get("ranges", [[0, len(problem["grammar"])]] * length)
            original = part.get("query_ranges", ranges)
            original_box = original if original is not None else [[0, len(problem["grammar"])]] * length
            proved = part.get("bound", bound)
            if (not _valid_box(ranges, length, len(problem["grammar"]))
                    or not _valid_box(original_box, length, len(problem["grammar"]))
                    or not all(a <= c < d <= b for (a, b), (c, d) in zip(original_box, ranges))):
                failures.append(f"length {length}: invalid leaf or original query box")
                continue
            if not _sufficient(problem, proved, bound):
                failures.append(f"length {length}: leaf bound does not imply the requested bound")
                continue
            if "exclusion" in part:
                minimum = _minimum_bytes(problem, ranges)
                if (problem["objective"] != "bytes" or proved is None or minimum < proved
                        or minimum != part["minimum_bytes"]):
                    failures.append(f"length {length}: wrong arithmetic exclusion")
                else:
                    replayed.append({"length": length, "ranges": ranges, "coverage": covered,
                                     "query_hash_matches": True, "answer": "unsat", "exclusion": "bytes"})
                continue
            try:
                # Legacy single queries have no range assertions; replay keeps their exact text (reuse refuses them).
                query_box = original if "ranges" in part or "query_ranges" in part else None
                solver, _, _ = query(z, problem, length, proved, [_example(e) for e in part["examples"]],
                                     None if query_box is None else [tuple(r) for r in query_box], rules, encoding)
            except (AttributeError, IndexError, KeyError, OverflowError, TypeError, ValueError) as error:
                failures.append(f"length {length}: a query cannot be rebuilt ({type(error).__name__})")
                continue
            same = _query_hash(solver, encoding) == part["query_sha256"]
            solver.set(timeout=timeout_ms)
            answer = solver.check()
            replayed.append({"length": length, "ranges": None if "subspaces" not in entry else ranges,
                             "coverage": covered, "query_hash_matches": same, "answer": str(answer)})
    for r in replayed:
        where = f"length {r['length']}" + ("" if r["ranges"] is None else f" subspace {r['ranges']}")
        if not r["query_hash_matches"]:
            failures.append(f"{where}: rebuilt query differs from the recorded one")
        if r["answer"] == "sat":
            failures.append(f"{where}: the recorded query is satisfiable, so its claimed unsat evidence does not "
                            f"replay")
        elif r["answer"] != "unsat":  # out of solver time: settles nothing either way
            unsettled.append(f"{where}: the query was not decided in {timeout_ms} ms")
    # `status` says whether the record's evidence re-establishes; `undecided` lists the lengths the record itself
    # leaves open, so its settled parts can still serve a proof that covers those lengths with other records. The
    # command line reports a record with undecided lengths as inconclusive.
    return {"schema": SCHEMA, "status": outcome(failures, unsettled), "claim": record.get("status"),
            "failures": failures, "unsettled": unsettled, "undecided": undecided, "replayed": replayed,
            "z3_version": z.get_version_string(), "authority": "none"}


def outcome(failures, unsettled) -> str:
    """The one rule for replay outcomes: an established failure wins, then anything unsettled, else replayed."""
    return "failed" if failures else "inconclusive" if unsettled else "replayed"


def realize_session(directory, timeout_ms=COSTS["SOLVER_MS"], max_rounds=MAX_ROUNDS,
                    deadline_ms=COSTS["REALIZE_DEADLINE_MS"], groups=COSTS["GROUPS"], workers=COSTS["WORKERS"],
                    split_ms=None, rules=False, skip=(), frontier_path=None, example_path=None):
    """Ask below the session's best checked candidate, after rechecking it now."""
    from .session import _best, _checker, _load, _locked, _rank
    with _locked(directory):
        problem, _, events = _load(directory)
        if is_v4(problem):
            raise ValueError("NotAvailableForProfile4")
        best = _best(directory, problem, events)
    if not best:
        return {"status": "inconclusive", "reason": "session has no checked candidate", "authority": "none"}
    _, _, receipt, code = best
    fresh = _checker(problem).check(problem, code, timeout_ms=timeout_ms)
    if fresh["status"] != "equivalent" or fresh != receipt["verification"]:
        return {"status": "inconclusive", "reason": "session incumbent did not recheck", "authority": "none"}
    bound = _rank(problem, fresh, code)[0]
    record = realize(problem, bound, timeout_ms, max_rounds, deadline_ms, groups=groups, workers=workers,
                     split_ms=split_ms, rules=rules, skip=[k for k in skip if k in _lengths(problem, bound)[0]],
                     frontier_path=frontier_path or directory / "exclusions.json",
                     example_path=example_path or directory / "examples.json")
    record["incumbent"] = {"code_hex": code.hex(), "cost": fresh["cost"], "recheck": "equivalent"}
    return record
