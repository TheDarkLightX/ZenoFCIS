"""Exact instruction footprints and the search prunings they justify.

Each grammar instruction runs once through its profile checker's own symbolic semantics, from an entry state in
which every register (and, on x86, every modelled flag) is a distinct variable. For profile 3 every region word is
a location too, named `<region>[<index>]`, and a load or store also reads the base register it addresses through,
because admission requires that register to still hold its region's base. Each load or store also writes, and
overwrites, its own observed location `admitted:<form>`: removing an access could turn a refused candidate (an
access through a redefined base) into an admitted one, so an access is never dead unless an identical access
follows it. After simplification:

- an instruction *writes* every location whose value is not syntactically its entry variable (over-approximate);
- it *reads* every entry variable that occurs in a written value, plus the flags it is declared to read
  (over-approximate);
- it *overwrites* a written location whose own entry variable does not occur in the new value, and every x86 flag
  it leaves undefined (under-approximate).

Four candidate classes are then skipped during enumeration:

- **duplicate**: an instruction that another palette entry matches exactly (Z3-proved equal final state, the same
  declared flag reads) with a shorter or byte-smaller encoding. Substituting that entry keeps results and
  admission and lowers the rank.
- **order**: two neighbouring instructions are independent (neither writes what the other reads or writes) and
  their bytes are out of order. Swapping them preserves the results, the admission and the cost, and gives
  byte-smaller code. At least the byte-least ordering of each class is kept; other orderings may be kept too.
- **lost**: a required input (one the specification semantically depends on, by a Z3 query per input) is no longer
  held by any register or flag. No extension can recover it, so no extension is equivalent. This is the bits-lost
  pruner of McSynth++ made exact by computing "required" semantically, not syntactically.
- **dead**: one instruction's every write is overwritten before it is read, or reaches the end unread and
  unobserved. Deleting it from an *admitted* candidate gives an admitted, strictly cheaper sequence with the same
  results, which the length-ordered enumeration has already proposed. (A refused candidate may become admitted by
  the deletion, for example a dead conditional move reading an undefined flag; refused candidates are never
  accepted, so skipping them loses nothing.)

So every skipped admitted candidate is either never equivalent (lost) or has an admitted candidate of strictly lower
rank (cost, then bytes) with the same observed results; following those steps ends at a kept candidate. A search
that exhausts its grammar therefore reports the same cost-then-bytes optimum with or without pruning, provided no
solver answer was unknown. Footprint pruning is part of the minimality argument (a pruned candidate is never
checked); every accepted program still needs a checker verdict. A footprint that cannot be derived is never pruned
against.
"""

from __future__ import annotations

from .profile_bounds import WORD_BITS

from .costs import VALUES as COSTS

from . import model as profile_model

from dataclasses import dataclass
import hashlib

from . import profile2
from .model import canonical, family
from .targets import encode_instruction, encode_program

SCHEME = "exact-footprint/2"


@dataclass(frozen=True)
class Footprint:
    reads: frozenset
    writes: frozenset
    overwrites: frozenset
    # (location, entry locations its new value may depend on) for every write with a defined value
    sources: tuple = ()


def _variables(z, term) -> set:
    """Names of the uninterpreted constants in one Z3 term."""
    seen, found, stack = set(), set(), [term]
    while stack:
        node = stack.pop()
        if node.get_id() in seen:
            continue
        seen.add(node.get_id())
        if z.is_const(node) and node.decl().kind() == z.Z3_OP_UNINTERPRETED:
            found.add(node.decl().name())
        else:
            stack.extend(node.children())
    return found


def _effects(z, entry: dict, final: dict, declared_reads=()):
    """(Footprint, simplified final values) from entry variables `loc_<name>`; None marks an undefined flag."""
    reads, writes, overwrites, sources, values = set(declared_reads), set(), set(), [], {}
    for name, start in entry.items():
        value = final[name]
        if value is None:
            writes.add(name)
            overwrites.add(name)
            values[name] = None
            continue
        value = values[name] = z.simplify(value)
        if value.eq(start):
            continue
        used = frozenset(variable[4:] for variable in _variables(z, value))
        writes.add(name)
        reads |= used
        sources.append((name, used))
        if name not in used:
            overwrites.add(name)
    return Footprint(frozenset(reads), frozenset(writes), frozenset(overwrites), tuple(sorted(sources))), values


def _profile1(z, context, problem: dict, form: list) -> Footprint:
    from . import verify
    target = problem["target"]
    x86 = target == verify.X86
    arguments = ("rdi", "rsi") if x86 else ("a0", "a1")
    inputs = {key: z.BitVec("loc_" + name, WORD_BITS, ctx=context) for key, name in zip(("x", "y"), arguments)}
    scratch = {name: z.BitVec("loc_" + name, WORD_BITS, ctx=context) for name in verify._SCRATCH[target]}
    entry = {**scratch, **{name: inputs[key] for key, name in zip(("x", "y"), arguments)}}
    decoded = verify.decode(target, encode_program(target, [form], profile_model.limits(problem)),
                            verify.limits_for(problem["schema"]))
    if len(decoded) != 2:
        raise ValueError("grammar entry did not decode to one instruction")
    final = {}
    for name in entry:
        # Profile 1 returns only its result register, so a move of `name` into it reads the final value.
        probe = (verify.Instruction("mov", ("rax", name), 0, 0) if x86
                 else verify.Instruction("add", ("a0", name, "zero"), 0, 0))
        final[name] = verify._machine_smt(z, target, [decoded[0], probe, decoded[1]], inputs, scratch)
    return (*_effects(z, entry, final), ())


def _profile2(z, context, problem: dict, form: list) -> Footprint:
    from . import verify2
    target = problem["target"]
    entry = {name: z.BitVec("loc_" + name, WORD_BITS, ctx=context) for name in verify2.REGISTERS[target]}
    flags = ({name: z.Bool("loc_" + name, ctx=context) for name in verify2.FLAGS}
             if target == verify2.X86 else {})
    decoded = verify2.decode(target, encode_program(target, [form], profile_model.limits(problem)),
                             verify2.limits_for(problem["schema"]))
    if len(decoded) != 2:
        raise ValueError("grammar entry did not decode to one instruction")
    final, final_flags = verify2.machine_smt(z, target, decoded, entry, flags, context)
    declared = verify2.flag_effects(decoded[0])[0] if target == verify2.X86 else ()
    return (*_effects(z, {**entry, **flags}, {**final, **final_flags}, declared), tuple(sorted(declared)))


def _same(z, context, first: dict, second: dict) -> bool:
    """Whether two single-instruction final states are equal for every entry state (Z3 unsat), with equal
    undefined flags."""
    differences = []
    for name, value in first.items():
        other = second[name]
        if (value is None) != (other is None):
            return False
        if value is not None and not value.eq(other):
            differences.append(value != other)
    if not differences:
        return True
    solver = z.Solver(ctx=context)
    solver.set(timeout=COSTS["SOLVER_MS"])
    solver.add(z.Or(differences))
    return solver.check() == z.unsat


# Fixed entry assignments for the dominance screen: final states that differ on one of them differ for some entry
# state, so `_same` would answer false; only forms with equal fingerprints are asked. Measured 2026-11-03: four
# assignments separated every pair in palettes of 105, 120, 204 and 225 RV64 forms and three x86 library palettes,
# so no pair reached Z3 and preparation fell from 19.6, 27.7, 67.8 and 88.1 s to 1.6, 1.7, 2.9 and 3.2 s with the
# same dominated sets. The screen skips only pairs whose fingerprints differ, which can never be equal; every
# dominance still needs Z3's exact equality, so a solver timeout can still leave a true dominance unfound.
FINGERPRINT_SAMPLES = COSTS["FINGERPRINT_SAMPLES"]


def _fingerprint(z, context, final: dict):
    """The final state's values at FINGERPRINT_SAMPLES fixed entry assignments (by variable name, so that every form
    sees the same values); None where a value cannot be evaluated, which makes the fingerprint unique."""
    import hashlib
    names = sorted(final)
    terms = [final[name] for name in names]
    variables = {}
    for term in terms:
        if term is None:
            continue
        stack, seen = [term], set()
        while stack:
            node = stack.pop()
            if node.get_id() in seen:
                continue
            seen.add(node.get_id())
            if z.is_const(node) and node.decl().kind() == z.Z3_OP_UNINTERPRETED:
                variables[node.decl().name()] = node
            else:
                stack.extend(node.children())
    rows = []
    for sample in range(FINGERPRINT_SAMPLES):
        pairs = []
        for name, node in variables.items():
            word = int.from_bytes(hashlib.sha256(f"{name}:{sample}".encode()).digest()[:COSTS["FINGERPRINT_BYTES"]], "big")
            if z.is_bv(node):
                pairs.append((node, z.BitVecVal(word % (1 << node.size()), node.size(), context)))
            elif z.is_bool(node):
                pairs.append((node, z.BoolVal(bool(word & 1), context)))
            else:
                return None
        row = []
        for term in terms:
            if term is None:
                row.append(None)
                continue
            value = z.simplify(z.substitute(term, *pairs)) if pairs else z.simplify(term)
            if z.is_bv_value(value):
                row.append(value.as_long())
            elif z.is_true(value) or z.is_false(value):
                row.append(z.is_true(value))
            else:
                return None
        rows.append(tuple(row))
    return tuple(names), tuple(rows)


def _required(z, context, problem: dict) -> frozenset:
    """Argument registers whose input the specification semantically depends on (one Z3 query per input).

    An input is required when two input vectors that differ only in it give different results; an unknown answer
    counts as not required, which only prunes less.
    """
    if family(problem) == profile2.SCHEMA:
        from . import verify2
        names = problem["inputs"]
        registers = verify2.ARGUMENTS[problem["target"]][:len(names)]
        smt = lambda node, inputs: verify2._ast_smt(z, node, inputs, context)
        outputs = problem["outputs"]
    else:
        from . import verify
        names = ("x", "y")
        registers = ("rdi", "rsi") if problem["target"] == verify.X86 else ("a0", "a1")
        smt = lambda node, inputs: verify._ast_smt(z, node, inputs)
        outputs = [problem["expression"]]
    inputs = {name: z.BitVec("spec_" + name, WORD_BITS, ctx=context) for name in names}
    required = set()
    for name, register in zip(names, registers):
        changed = dict(inputs, **{name: z.BitVec("spec_other_" + name, WORD_BITS, ctx=context)})
        solver = z.Solver(ctx=context)
        solver.set(timeout=COSTS["SOLVER_MS"])
        solver.add(z.Or([smt(output, inputs) != smt(output, changed) for output in outputs]))
        if solver.check() == z.sat:
            required.add(register)
    return frozenset(required)


def _derive(z, context, problem: dict):
    """(footprints, final states, declared flag reads, encodings), one per grammar form; None where underivable."""
    if family(problem) == "zeno-fcis/machine-problem/3":
        derive = _profile3
    else:
        derive = _profile2 if family(problem) == profile2.SCHEMA else _profile1
    prints, values, declared, encoded = [], [], [], []
    for form in problem["grammar"]:
        try:
            footprint, final, reads = derive(z, context, problem, form)
            code = encode_instruction(problem["target"], form)
        except (ValueError, KeyError, TypeError, IndexError):
            footprint = final = reads = code = None
        prints.append(footprint); values.append(final); declared.append(reads); encoded.append(code)
    return prints, values, declared, encoded


def derived(problem: dict) -> list:
    """One Footprint per grammar form, None where it cannot be derived, without the dominance and input queries."""
    import z3 as z
    return _derive(z, z.Context(), problem)[0]


_LAST_ANALYSIS = {}  # canonical problem digest -> analysis; one entry: a process works on one problem at a time


def analyse(problem: dict):
    """(footprints, dominated grammar indices, required input locations) for one problem.

    An entry is dominated when another entry has the same final state for every entry state, the same declared
    flag reads, and a shorter or byte-smaller encoding. The result depends only on the problem, so the last one is
    kept: search, split search's streams and realize's rules in one process prepare once.
    """
    key = hashlib.sha256(canonical(problem)).hexdigest()
    if key not in _LAST_ANALYSIS:
        _LAST_ANALYSIS.clear()
        _LAST_ANALYSIS[key] = _analyse(problem)
    prints, dominated, required = _LAST_ANALYSIS[key]
    return list(prints), dominated, required


def _analyse(problem: dict):
    size = len(problem["grammar"])
    import z3 as z
    context = z.Context()
    prints, values, declared, encoded = _derive(z, context, problem)
    dominated = set()
    marks = [_fingerprint(z, context, values[i]) if prints[i] is not None else None for i in range(size)]
    for b in range(size):
        for a in range(size):
            if (a != b and prints[a] is not None and prints[b] is not None and declared[a] == declared[b]
                    and (len(encoded[a]), encoded[a]) < (len(encoded[b]), encoded[b])
                    and (marks[a] is None or marks[b] is None or marks[a] == marks[b])
                    and _same(z, context, values[a], values[b])):
                dominated.add(b)
                break
    try:
        required = _required(z, context, problem)
    except (ValueError, KeyError, TypeError, IndexError, z.Z3Exception):
        required = frozenset()  # an unreadable specification prunes nothing for lost inputs
    return prints, frozenset(dominated), required


def _word(region: str, index: int) -> str:
    return f"{region}[{index}]"


def _admitted(form: list) -> str:
    return "admitted:" + " ".join(map(str, form))


def _profile3(z, context, problem: dict, form: list) -> Footprint:
    from . import verify2, verify3
    target = problem["target"]
    word = lambda name: z.BitVec("loc_" + name, WORD_BITS, ctx=context)
    entry = {name: word(name) for name in verify3.REGISTERS[target]}
    flags = {name: z.Bool("loc_" + name, ctx=context) for name in verify3.FLAGS} if target == verify3.X86 else {}
    memory = {r["name"]: [word(_word(r["name"], i)) for i in range(r["words"])] for r in problem["regions"]}
    decoded = verify3.decode(target, encode_program(target, [form], limits=profile_model.limits(problem)), limits=verify3.limits_for(problem["schema"]))
    if len(decoded) != 2:
        raise ValueError("grammar entry did not decode to one instruction")
    registers, final_flags = dict(entry), dict(flags)
    if target == verify3.RV64:
        registers["zero"] = z.BitVecVal(0, WORD_BITS, ctx=context)
    final_memory = {name: list(words) for name, words in memory.items()}
    regions = {r["base"]: r["name"] for r in problem["regions"]}
    verify3._step_smt(z, target, decoded[0], registers, final_flags, final_memory, regions, context)
    registers.pop("zero", None)
    declared = verify2.flag_effects(decoded[0])[0] if target == verify3.X86 else ()
    if decoded[0].op in verify3.MEMORY:
        declared = (*declared, verify3._access(decoded[0].form())[0])
    locations = {_word(name, i): v for name, words in memory.items() for i, v in enumerate(words)}
    finals = {_word(name, i): v for name, words in final_memory.items() for i, v in enumerate(words)}
    effects, values = _effects(z, {**entry, **flags, **locations}, {**registers, **final_flags, **finals}, declared)
    # Admission history is state the register values do not show: `or rdi, rdi` leaves rdi unchanged, yet admission
    # then refuses an access through rdi. Each base the instruction marks as written becomes a written `based:<base>`
    # location, and each access reads its base's, so such pairs are never reordered, deleted or merged.
    marks = {"based:" + r["base"] for r in problem["regions"] if _marks_base(problem, decoded, r["base"])}
    uses = {"based:" + verify3._access(decoded[0].form())[0]} if decoded[0].op in verify3.MEMORY else set()
    extra = marks | ({_admitted(decoded[0].form())} if decoded[0].op in verify3.MEMORY else set())
    # Admission locations also keep distinct accesses, and base-marking instructions, from counting as duplicates.
    return (Footprint(effects.reads | uses, effects.writes | extra, effects.overwrites | extra, effects.sources),
            values, (*sorted(declared), *sorted(extra), *sorted(uses)))


def _marks_base(problem: dict, decoded: list, base: str) -> bool:
    """Whether verify3's admission counts the instruction as writing `base`: it would refuse a later access."""
    from . import verify3
    access = verify3.Instruction("load", (verify3.REGISTERS[problem["target"]][0], base, 0), 0, 0)
    try:
        verify3.admit(problem, [decoded[0], access, decoded[-1]])
    except ValueError:
        return True  # RedefinedRegionBase, or any other refusal, which is treated as marked (prunes less)
    return False


def footprints(problem: dict) -> list:
    """One Footprint per grammar entry, in grammar order; None where it cannot be derived."""
    return analyse(problem)[0]


def observed(problem: dict) -> frozenset:
    """Registers, and for profile 3 read-write region words, the checker compares at the end."""
    if family(problem) == "zeno-fcis/machine-problem/3":
        from . import verify3
        words = {_word(r["name"], i) for r in problem["regions"] if r["access"] == "read-write"
                 for i in range(r["words"])}
        accesses = {_admitted(form) for form in problem["grammar"] if form[0] in verify3.MEMORY}
        return frozenset({*verify3.RESULTS[problem["target"]][:len(problem["outputs"])], *words, *accesses})
    if family(problem) == profile2.SCHEMA:
        from . import verify2
        return frozenset(verify2.RESULTS[problem["target"]][:len(problem["outputs"])])
    from . import verify
    return frozenset({"rax" if problem["target"] == verify.X86 else "a0"})


class Pruner:
    """Judges index prefixes for `sequences`; see the module docstring for why each refusal is exact."""

    def __init__(self, problem: dict, encoded: list):
        self.prints, self.dominated, self.required = analyse(problem)
        if all(footprint is not None and not footprint.writes & self.required for footprint in self.prints):
            self.required = frozenset()  # no entry can overwrite a required input, so none is ever lost
        self.observed = observed(problem)
        self._states = {}
        size = len(encoded)
        self.order = [[False] * size for _ in range(size)]
        for a, first in enumerate(self.prints):
            for b, second in enumerate(self.prints):
                if first is None or second is None:
                    continue
                independent = (not first.writes & (second.reads | second.writes)
                               and not second.writes & first.reads)
                self.order[a][b] = independent and encoded[b] + encoded[a] < encoded[a] + encoded[b]

    def dead(self, prefix, complete: bool) -> bool:
        """Some instruction's writes are all overwritten unread (or, when complete, also unobserved at the end)."""
        for position, index in enumerate(prefix):
            footprint = self.prints[index]
            if footprint is None:
                continue
            live = False
            for location in footprint.writes:
                for later in prefix[position + 1:]:
                    after = self.prints[later]
                    if after is None or location in after.reads:
                        live = True
                        break
                    if location in after.overwrites:
                        break
                else:
                    live = not complete or location in self.observed
                if live:
                    break
            if not live:
                return True
        return False

    def _depends(self, prefix):
        """Written location -> entry locations its value may depend on after `prefix`; None if underivable.

        Enumeration extends prefixes one index at a time, so the parent's state is usually cached.
        """
        key = tuple(prefix)
        if key in self._states:
            return self._states[key]
        parent = self._depends(key[:-1]) if key else {}
        footprint = self.prints[key[-1]] if key else None
        if parent is None or (key and footprint is None):
            state = None
        elif not key:
            state = {}
        else:
            update = {location: frozenset().union(*(parent.get(source, {source}) for source in used))
                      for location, used in footprint.sources}
            for location in footprint.writes:
                update.setdefault(location, frozenset())  # left undefined
            state = {**parent, **update}
        if len(self._states) >= COSTS["DEPENDENCY_CACHE"]:
            self._states.clear()
        self._states[key] = state
        return state

    def lost(self, prefix) -> bool:
        """Some required input is no longer held by any register or flag, so no extension can be equivalent."""
        if not self.required:
            return False
        depends = self._depends(prefix)
        if depends is None:
            return False
        held = frozenset().union(*depends.values()) if depends else frozenset()
        return any(location in depends and location not in held for location in self.required)

    def judge(self, prefix, length: int):
        """None to keep the prefix, else the reason every extension of it is skipped."""
        if prefix[-1] in self.dominated:
            return "duplicate"
        if len(prefix) >= 2 and self.order[prefix[-2]][prefix[-1]]:
            return "order"
        if self.lost(prefix):
            return "lost"
        if self.dead(prefix, len(prefix) == length):
            return "dead"
        return None


class Expired(Exception):
    """The caller's deadline passed while enumeration was still skipping prefixes."""


def sequences(size: int, length: int, judge, skipped: dict, expired=None):
    """Index tuples in itertools.product order, omitting every extension of a prefix that `judge` refuses.

    `skipped` counts the omitted complete sequences by reason. `expired()` is polled at every prefix, because a
    long run of skipped prefixes yields nothing the caller could time; when it returns true, Expired is raised.
    """
    prefix = []

    def walk():
        if len(prefix) == length:
            yield tuple(prefix)
            return
        for index in range(size):
            if expired is not None and expired():
                raise Expired()
            prefix.append(index)
            reason = judge(prefix, length)
            if reason:
                skipped[reason] = skipped.get(reason, 0) + size ** (length - len(prefix))
            else:
                yield from walk()
            prefix.pop()

    yield from walk()
