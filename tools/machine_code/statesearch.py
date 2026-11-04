"""State-quotient search: decide whether any palette program cheaper than a bound exists by exhausting machine states
on finite examples, instead of instruction strings (design round 1, D1).

At depth k the frontier holds every machine state (each example's whole register file) that some palette program of
exactly k instructions reaches, with the least cost of reaching it. Two programs that reach the same state on every
example continue identically, so only the cheaper is kept. By induction on depth, every program of cost below the
bound leaves a frontier state at each depth with a cost no greater than its own prefix. So if no frontier state, at
any depth up to the length bound, gives the specified results on every example, no program meets even the examples,
and no program below the bound meets the specification: nothing cheaper exists in the palette and length bound.

A state that does give them is turned back into its program and decided by the independent checker. An equivalent
program is a cheaper candidate; a counterexample becomes one more example and the search starts again; anything else
is inconclusive. A frontier over the caller's state limit, or the deadline, is inconclusive, never a pass.

Applies to profile-2 register problems whose palette never reads a flag: flags then never reach a register, so a
state is the register file alone. The record replays by exploring again with its examples and comparing every
layer's size and digest (`replay`).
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
# completed exploration so far was 1,302,967 states (the comparator step, 721 MB peak); the RV64 byte reversal passed
# 2,000,000 at 1.3 GB, so this keeps one exploration well inside a worker's share of an 8 GB cap.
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
    """Exhaust the states of `witnesses` (session witness tuples) below `bound`. Status `exhausted` (no state gives the
    specified results), `goal` (with the palette choices of a program that does), `capped` or `deadline`."""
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
            if time.time() > deadline:
                return {"status": "deadline", "layers": layers}
            files = [dict(base, **dict(zip(names, row))) for base, row in zip(bases, state)]
            for index, (instructions, charge) in enumerate(zip(forms, costs)):
                if cost + charge >= bound:
                    continue
                successor = tuple(tuple(_step(target, instructions[0], registers, flags)[n] for n in names)
                                  for registers in files)
                if successor not in following or cost + charge < following[successor]:
                    following[successor] = cost + charge
                    back[successor] = (state, index)
            if len(following) > max_states:
                return {"status": "capped", "layers": layers + [len(following)]}
        frontier = following
        parents.append(back)
    return {"status": "exhausted", "layers": layers, "digest": hasher.hexdigest()}


def search(problem: dict, bound: int, timeout_ms: int, deadline_ms: int, max_states: int, example_path=None) -> dict:
    """A record: `unrealizable` (no palette program with cost below `bound`, under the stated model), `realizable`
    (a checked cheaper program), or `inconclusive`."""
    problem = session._validated(problem)
    reason = qualifies(problem)
    if reason:
        return {"schema": SCHEMA, "status": "not-applicable", "reason": reason, "authority": "none"}
    for name, value in (("cost bound", bound), ("solver timeout", timeout_ms), ("deadline", deadline_ms),
                        ("state limit", max_states)):
        positive(value, name)
    began, deadline = time.monotonic(), time.time() + deadline_ms / 1000
    # Start from one example and let the checker's counterexamples add more: fewer examples merge more states, and a
    # quotient on fewer examples is equally sound (no program meeting even them means none meets the specification).
    # The first has mixed-bit arguments, the session's pseudo-random seed words, and zero scratch.
    mixed = tuple((MIXED * (i + 1)) & MASK for i in range(len(problem["inputs"])))
    witnesses = [(mixed, {}, {} if problem["target"] == verify2.X86 else None)]
    rounds = 0
    record = {"schema": SCHEMA, "problem_sha256": digest(canonical(problem)), "objective": problem["objective"],
              "bound": bound, "max_states": max_states, "authority": "none"}
    while True:
        # One recent shared state per restart limits the extra width of this quotient. Local counterexamples stay.
        witnesses += [w for w in session.example_states(example_path, problem)[-1:] if w not in witnesses]
        rounds += 1
        found = explore(problem, witnesses, bound, max_states, deadline)
        if found["status"] != "goal":
            break
        program = [problem["grammar"][i] for i in found["choices"]]
        code = encode_program(problem["target"], program, limits(problem))
        left = int((deadline - time.time()) * 1000)
        if left <= 0:
            found = {"status": "deadline", "layers": found["layers"]}
            break
        verdict = session._checker(problem).check(problem, code, timeout_ms=max(1, min(timeout_ms, left)))
        if verdict["status"] == "equivalent":
            return dict(record, status="realizable", code_hex=code.hex(), verification=verdict, rounds=rounds,
                        examples=[realize._example_json(w) for w in witnesses],
                        elapsed_seconds=round(time.monotonic() - began, 2))
        if verdict["status"] != "counterexample":
            found = {"status": "inconclusive", "layers": found["layers"], "reason": verdict.get("reason")}
            break
        witness = session._witness(problem, verdict)
        witnesses.append(witness)
        if session.CHECKED is not None:
            session.CHECKED(code, verdict)
        elif example_path is not None:
            session.remember_example(example_path, problem, realize._example_json(witness))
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


def replay(problem: dict, record, deadline_ms: int, max_states: int | None = None) -> dict:
    """Explore again with the record's examples: `replayed` when the exploration is exhausted with the same layer
    sizes and digest; `failed` when the record is malformed, does not bind the problem, or a state reaches the
    specified results (the claim is false); `inconclusive` at the state limit or the deadline."""
    problem = session._validated(problem)
    result = lambda status, failures=(): {"schema": SCHEMA, "status": status, "failures": list(failures),
                                          "authority": "none"}
    if not isinstance(record, dict) or record.get("schema") != SCHEMA or record.get("status") != "unrealizable":
        return result("failed", ["the record is not an unrealizable state-search record"])
    bound, examples, layers = record.get("bound"), record.get("examples"), record.get("layers")
    if record.get("problem_sha256") != digest(canonical(problem)) or record.get("objective") != problem["objective"]:
        return result("failed", ["the record does not bind this problem"])
    if not (type(bound) is int and bound >= 1) or not isinstance(layers, list) \
            or not all(type(n) is int for n in layers) or type(record.get("digest")) is not str \
            or not isinstance(examples, list) or not examples \
            or not all(realize._example_shape(e) and realize._example_fits(problem, e) for e in examples):
        return result("failed", ["the record is malformed"])
    if qualifies(problem):
        return result("failed", [qualifies(problem)])
    limit = max_states if max_states is not None else max(layers + [1])
    again = explore(problem, [realize._example(e) for e in examples], bound, limit,
                    time.time() + deadline_ms / 1000)
    if again["status"] == "goal":
        return result("failed", ["a state reaches the specified results: a program meets the recorded examples"])
    if again["status"] == "capped" and max_states is None:
        # The limit was the record's own largest layer: an exploration that outgrows it has other layers.
        return result("failed", ["the exploration's layers differ from the record's"])
    if again["status"] != "exhausted":
        return result("inconclusive", [f"the exploration stopped: {again['status']}"])
    if again["layers"] != layers or again["digest"] != record["digest"]:
        return result("failed", ["the exploration's layers differ from the record's"])
    return result("replayed")
