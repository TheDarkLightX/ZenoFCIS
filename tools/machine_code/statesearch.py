"""State-quotient search: decide whether any palette program cheaper than a bound exists by exhausting machine states
on finite examples, instead of instruction strings (design round 1, D1).

At depth k the frontier holds every machine state that some palette program of exactly k instructions reaches below
the bound, with the least cost of reaching it. A state is the tuple of the registers some palette form writes, and the
result registers, on each example; every other register keeps its entry value. Two programs that reach the same state
on every example continue identically, so only the cheaper is kept. By induction on depth, every program of cost below
the bound leaves a frontier state at each depth with a cost no greater than its own prefix. So if no frontier state, at
any depth up to the length bound, gives the specified results on every example, no program within the length bound
and below the cost meets even the examples, and so none meets the specification: nothing cheaper exists in the
palette and length bound.

A state that does give them is turned back into its program and decided by the independent checker. An equivalent
program is a cheaper candidate; a counterexample becomes one more example and the search starts again; anything else
is inconclusive. A frontier over the state limit, or the deadline, is inconclusive, never a pass.

Applies to profile-2 register problems whose palette never reads a flag: flags then never reach a register, so a
state is the register file alone. The record replays by exploring again with its examples and comparing every
layer's size and one cumulative digest of the frontier sequence (`replay`), after `validate` has checked every field
it reads.
"""
from __future__ import annotations

import hashlib
import time

from . import footprint, profile2, realize, session, verify2
from .model import canonical, digest, family, is_v4, limits, positive
from .targets import encode_instruction, encode_program

SCHEMA = "zeno-fcis/machine-statesearch/1"
MASK = (1 << 64) - 1
MIXED = 0x9E3779B97F4A7C15  # the golden-ratio word the session's pseudo-random seed uses
# States per layer at which a search stops inconclusive unless the caller gives another limit. The largest layer of a
# completed exploration so far was 1,302,967 states (the comparator step, 721 MB peak). It limits states, not memory,
# which also grows with the examples, the registers kept and the predecessor layers retained.
STATE_LIMIT = 2_000_000


def qualifies(problem: dict):
    """None when the state quotient applies to the problem, else the reason it does not."""
    if is_v4(problem) or family(problem) != profile2.SCHEMA:
        return "the state quotient needs a profile-2 register problem"
    for form in problem["grammar"]:
        instruction = verify2.decode(problem["target"], encode_program(problem["target"], [form], limits(problem)))[0]
        if verify2.flag_effects(instruction)[0]:
            return "a palette form reads a flag"
    return None


def _setup(problem):
    target = problem["target"]
    # The state is the registers some palette form writes (from the checker-derived footprints; all registers when a
    # footprint cannot be derived). Every other register keeps its entry value in every state, so leaving it out of
    # the state merges nothing that differs.
    prints = footprint.derived(problem)
    written = set().union(*(fp.writes for fp in prints)) if all(fp is not None for fp in prints) else None
    outputs = set(verify2.RESULTS[target][:len(problem["outputs"])])
    names = tuple(n for n in verify2.REGISTERS[target] if written is None or n in written or n in outputs)
    forms = [verify2.decode(target, encode_program(target, [form], limits(problem))) for form in problem["grammar"]]
    if problem["objective"] == "bytes":
        costs = [len(encode_instruction(target, form)) for form in problem["grammar"]]
        terminal = len(encode_program(target, [], limits(problem)))
    else:
        costs, terminal = [1] * len(forms), 0
    results = [names.index(n) for n in verify2.RESULTS[target][:len(problem["outputs"])]]
    flags = dict.fromkeys(verify2.FLAGS, 0) if target == verify2.X86 else None  # never read: any values will do
    return target, names, forms, costs, terminal, results, flags


def _step(target, instruction, registers, flags):
    """One instruction on a whole register file: the step `verify2.run_decoded` applies to each instruction, without
    its per-call input checks (the states here are made from checked entry states)."""
    r = dict(registers)
    if target == verify2.X86:
        verify2._x86_concrete(instruction, r, dict(flags))
    else:
        r["zero"] = 0
        verify2._rv_concrete(instruction, r)
    return r


def explore(problem: dict, witnesses: list, bound: int, max_states: int, deadline: float) -> dict:
    """Exhaust the states of `witnesses` (session witness tuples) below `bound`, by the monotonic `deadline`. Status
    `exhausted` (no state gives the specified results), `goal` (with the palette choices of a program that does),
    `capped` (with `capped_at`, the size the unfinished layer had reached) or `deadline`. `layers` holds the sizes of
    the completed layers only."""
    target, names, forms, costs, terminal, results, flags = _setup(problem)
    rows, expected, bases = [], [], []
    for arguments, initial, _ in witnesses:
        registers, _ = verify2.entry_state(target, list(arguments), initial, flags)
        bases.append(registers)
        rows.append(tuple(registers[n] for n in names))
        env = dict(zip(problem["inputs"], arguments))
        expected.append(tuple(profile2.evaluate(output, env) for output in problem["outputs"]))
    expected = tuple(expected)
    reached = lambda state: tuple(tuple(row[i] for i in results) for row in state) == expected
    frontier = {tuple(rows): terminal} if terminal < bound else {}
    parents, layers, hasher = [], [], hashlib.sha256()
    for depth in range(problem["max_instructions"] + 1):
        layers.append(len(frontier))
        hasher.update(repr(sorted(frontier.items())).encode())
        goal = next((state for state in frontier if reached(state)), None)
        if goal is not None:
            choices, state = [], goal
            for back in reversed(parents):
                state, choice = back[state]
                choices.append(choice)
            return {"status": "goal", "choices": choices[::-1], "layers": layers}
        if depth == problem["max_instructions"] or not frontier:
            break
        following, back = {}, {}
        for state, cost in frontier.items():
            if time.monotonic() > deadline:
                return {"status": "deadline", "layers": layers}
            files = [dict(base, **dict(zip(names, row))) for base, row in zip(bases, state)]
            for index, (instructions, charge) in enumerate(zip(forms, costs)):
                if cost + charge >= bound:
                    continue
                stepped = [_step(target, instructions[0], registers, flags) for registers in files]
                successor = tuple(tuple(after[n] for n in names) for after in stepped)
                if successor not in following or cost + charge < following[successor]:
                    following[successor] = cost + charge
                    back[successor] = (state, index)
                    if reached(successor):
                        choices, previous = [index], state
                        for earlier in reversed(parents):
                            previous, choice = earlier[previous]
                            choices.append(choice)
                        # This layer is unfinished. Exhaustions still visit and hash exactly the old frontiers.
                        return {"status": "goal", "choices": choices[::-1], "layers": layers}
            if len(following) > max_states:
                return {"status": "capped", "layers": layers, "capped_at": len(following)}
        frontier = following
        parents.append(back)
    return {"status": "exhausted", "layers": layers, "digest": hasher.hexdigest()}


def search(problem: dict, bound: int, timeout_ms: int, deadline_ms: int, max_states: int) -> dict:
    """A record: `unrealizable` (no palette program with cost below `bound`, under the stated model), `realizable`
    (a checked cheaper program), or `inconclusive`."""
    problem = session._validated(problem)
    reason = qualifies(problem)
    if reason:
        return {"schema": SCHEMA, "status": "not-applicable", "reason": reason, "authority": "none"}
    for name, value in (("cost bound", bound), ("solver timeout", timeout_ms), ("deadline", deadline_ms),
                        ("state limit", max_states)):
        positive(value, name)
    began = time.monotonic()
    deadline = began + deadline_ms / 1000
    # Start from one example and let the checker's counterexamples add more: fewer examples merge more states, and a
    # quotient on fewer examples is equally sound (no program meeting even them means none meets the specification).
    # The first has mixed-bit arguments, the session's pseudo-random seed words, and zero scratch.
    mixed = tuple((MIXED * (i + 1)) & MASK for i in range(len(problem["inputs"])))
    witnesses = [(mixed, {}, {} if problem["target"] == verify2.X86 else None)]
    rounds = 0
    record = {"schema": SCHEMA, "problem_sha256": digest(canonical(problem)), "objective": problem["objective"],
              "bound": bound, "max_states": max_states, "authority": "none"}
    while True:
        rounds += 1
        found = explore(problem, witnesses, bound, max_states, deadline)
        if found["status"] != "goal":
            break
        program = [problem["grammar"][i] for i in found["choices"]]
        code = encode_program(problem["target"], program, limits(problem))
        left = int((deadline - time.monotonic()) * 1000)
        if left <= 0:
            found = {"status": "deadline", "layers": found["layers"]}
            break
        verdict = session._checker(problem).check(problem, code, timeout_ms=max(1, min(timeout_ms, left)))
        if verdict["status"] == "equivalent":
            return dict(record, status="realizable", code_hex=code.hex(), verification=verdict, rounds=rounds,
                        elapsed_seconds=round(time.monotonic() - began, 2))
        if verdict["status"] != "counterexample":
            found = {"status": "inconclusive", "layers": found["layers"], "reason": verdict.get("reason")}
            break
        witnesses.append(session._witness(problem, verdict))
    status = "unrealizable" if found["status"] == "exhausted" else "inconclusive"
    record.update(status=status, rounds=rounds, layers=found["layers"],
                  examples=[realize._example_json(w) for w in witnesses],
                  elapsed_seconds=round(time.monotonic() - began, 2))
    if status == "unrealizable":
        record["digest"] = found["digest"]
        record["statement"] = (f"no palette program of at most {problem['max_instructions']} instructions with "
                               f"{problem['objective']} cost below {bound} gives the specified results on the "
                               f"recorded examples, so none meets the specification")
    else:
        record["reason"] = found.get("reason") or found["status"]
    return record


def validate(problem: dict, record) -> list:
    """Every way `record` is not an unrealizable state-search record of this validated problem, checked without
    exploring: its fields with their exact types, its binding to the problem, and every example as an entry state of
    the problem's target. Empty when replay may explore."""
    if not isinstance(record, dict) or record.get("schema") != SCHEMA or record.get("status") != "unrealizable":
        return ["the record is not an unrealizable state-search record"]
    if record.get("problem_sha256") != digest(canonical(problem)) or record.get("objective") != problem["objective"]:
        return ["the record does not bind this problem"]
    bound, examples, layers = record.get("bound"), record.get("examples"), record.get("layers")
    if not (type(bound) is int and bound >= 1) or not isinstance(layers, list) or not layers \
            or not all(type(n) is int and n >= 0 for n in layers) or type(record.get("digest")) is not str \
            or not isinstance(examples, list) or not examples \
            or not all(realize._example_shape(e) and realize._example_fits(problem, e) for e in examples):
        return ["the record is malformed"]
    for k, example in enumerate(examples):
        arguments, initial, flags = realize._example(example)
        try:
            verify2.entry_state(problem["target"], list(arguments), initial, flags)
        except ValueError as error:
            return [f"example {k} is not an entry state of the target: {error}"]
    reason = qualifies(problem)
    return [reason] if reason else []


def replay(problem: dict, record, deadline_ms: int, max_states: int | None = None) -> dict:
    """Explore again with the record's examples, after `validate`. The outcome follows `realize.outcome`: `failed` when
    something established contradicts the record (it is invalid, a state reaches the specified results, a completed
    layer differs from the record's, or the exploration outgrows the record's own largest layer when no limit is
    given), otherwise `inconclusive` when the deadline or the caller's state limit stopped it, otherwise `replayed`."""
    problem = session._validated(problem)
    failures, unsettled = validate(problem, record), []
    result = lambda: {"schema": SCHEMA, "status": realize.outcome(failures, unsettled), "failures": failures,
                      "unsettled": unsettled, "authority": "none"}
    if failures:
        return result()
    layers = record["layers"]
    limit = max(layers) if max_states is None else max_states
    again = explore(problem, [realize._example(e) for e in record["examples"]], record["bound"], max(1, limit),
                    time.monotonic() + deadline_ms / 1000)
    if again["status"] == "goal":
        failures.append("a state reaches the specified results: a program meets the recorded examples")
    elif again["layers"] != layers[:len(again["layers"])]:
        failures.append("a completed layer differs from the record's")
    elif again["status"] == "capped" and max_states is None:
        failures.append("the exploration outgrows the record's own largest layer")  # so its layers differ
    elif again["status"] != "exhausted":
        unsettled.append(f"the exploration stopped: {again['status']}")
    elif again["layers"] != layers or again["digest"] != record["digest"]:
        failures.append("the exploration's layers differ from the record's")
    return result()
