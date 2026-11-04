"""Stochastic search (after STOKE, Schkufza, Sharma and Aiken, ASPLOS 2013) for profile-2 register problems.

A Markov chain over programs drawn from the session's palette. A move replaces, inserts, deletes or swaps
instructions. The cost of a program is the Hamming distance between its results and the specified results on the
session's concrete states (its seed states and up to `session.RETAINED_COUNTEREXAMPLES` retained counterexamples),
computed with the checker's own concrete semantics under the problem's limits (each program decoded once with
`verify2.decode`, then run on every state with `verify2.run_decoded`), plus the program's length once that
distance is zero, so that correct programs then shrink. A worse program is accepted with probability
exp(-beta * increase) (Metropolis).

Unique programs with distance zero go to the session as candidates until one checks, then only strictly shorter
ones, so the independent checker decides each; a counterexample becomes a new concrete state. Instruction count is
the only cost it lowers. The chain is a proposer: it claims neither equivalence nor minimality.
"""
from __future__ import annotations

from .costs import VALUES as COSTS

import json
import math
from pathlib import Path
import random
import tempfile
import time

from . import profile2, session
from .model import family, positive
from .targets import encode_program

# Inverse temperature: an increase of one differing result bit is accepted with probability exp(-1) (STOKE's beta).
BETA = 1.0
# Distance charged to a program the concrete semantics refuses (for example one that reads an undefined flag): above
# any reachable Hamming distance of two 64-bit results on one state.
REFUSED_PER_STATE = 2 * 64 + 1


def _states(directory: Path, problem: dict):
    with session._locked(directory):
        _, _, events = session._load(directory)
        _, witnesses = session._filters(directory, problem, events)
    expected = [[profile2.evaluate(output, dict(zip(problem["inputs"], arguments))) for output in problem["outputs"]]
                for arguments, _, _ in witnesses]
    return witnesses, expected


def _energy(distance, length, max_length):
    """One energy for every program, the starting one included: the distance, plus the length once the distance is
    zero (so correct programs shrink) or the length bound before (so any correct program beats any incorrect one)."""
    return distance + (length if distance == 0 else max_length)


def _distance(problem, forms, witnesses, expected):
    """(Hamming distance on every state, code), decoding the program once (`verify2.run_decoded` steps it per state
    exactly as `run_concrete` would)."""
    from .verify import limits_for
    from .verify2 import RESULTS, decode, entry_state, require_defined_flag_reads, run_decoded
    target, results = problem["target"], len(problem["outputs"])
    try:
        code = encode_program(target, forms, session.limits(problem))
    except ValueError:
        return REFUSED_PER_STATE * len(witnesses), None
    try:
        instructions = decode(target, code, limits_for(problem["schema"]))
        require_defined_flag_reads(target, instructions)
    except ValueError:
        return REFUSED_PER_STATE * len(witnesses), code
    total = 0
    for (arguments, initial, flags), want in zip(witnesses, expected):
        try:
            registers, entry_flags = entry_state(target, list(arguments), initial, flags)
            final, _ = run_decoded(target, instructions, registers, entry_flags)
        except ValueError:
            return REFUSED_PER_STATE * len(witnesses), code
        total += sum(bin(final[name] ^ w).count("1") for name, w in zip(RESULTS[target][:results], want))
    return total, code


def _move(rng, program, palette_size, max_length):
    program = list(program)
    kinds = ["replace", "swap"] if program else []
    if len(program) < max_length:
        kinds.append("insert")
    if program:
        kinds.append("delete")
    kind = rng.choice(kinds)
    if kind == "replace":
        program[rng.randrange(len(program))] = rng.randrange(palette_size)
    elif kind == "swap" and len(program) > 1:
        i, j = rng.sample(range(len(program)), 2)
        program[i], program[j] = program[j], program[i]
    elif kind == "insert":
        program.insert(rng.randrange(len(program) + 1), rng.randrange(palette_size))
    elif kind == "delete":
        del program[rng.randrange(len(program))]
    return program


def stochastic(directory: Path, deadline_ms: int, timeout_ms: int =COSTS["SOLVER_MS"], seed: int = 0, beta: float = BETA,
               start=None) -> dict:
    """Run the chain on the session at `directory` until `deadline_ms`, from the program `start` (palette indices)
    or from the empty program; returns what it proposed and the program it stopped at, to resume from."""
    positive(deadline_ms, "deadline")
    positive(timeout_ms, "solver timeout")
    with session._locked(directory):
        problem, _, _ = session._load(directory)
    if family(problem) != profile2.SCHEMA:
        return {"status": "not-applicable", "reason": "stochastic search covers profile-2 register problems",
                "authority": "none"}
    palette, max_length = problem["grammar"], problem["max_instructions"]
    rng = random.Random(seed)
    witnesses, expected = _states(directory, problem)
    began = time.monotonic()
    current = list(start or [])
    if len(current) > max_length or not all(type(i) is int and 0 <= i < len(palette) for i in current):
        raise ValueError("start must be palette indices within the length bound")
    steps, submitted, verdicts = 0, set(), []
    current_cost = _energy(_distance(problem, [palette[i] for i in current], witnesses, expected)[0], len(current),
                           max_length)
    best_length = None
    while (time.monotonic() - began) * 1000 < deadline_ms:
        steps += 1
        proposal = _move(rng, current, len(palette), max_length)
        distance, code = _distance(problem, [palette[i] for i in proposal], witnesses, expected)
        cost = _energy(distance, len(proposal), max_length)
        if cost <= current_cost or rng.random() < math.exp(-beta * (cost - current_cost)):
            current, current_cost = proposal, cost
        if distance == 0 and code is not None and code not in submitted and (best_length is None or
                                                                              len(proposal) < best_length):
            submitted.add(code)
            with tempfile.TemporaryDirectory(prefix="zeno-stochastic-") as scratch:
                path = Path(scratch) / "proposal.json"
                path.write_text(json.dumps({"schema": "zeno-fcis/machine-proposal/1", "code_hex": code.hex(),
                                            "provenance": {"kind": "local-search", "name": "stochastic/1",
                                                           "note": f"Metropolis chain, seed {seed}"}}))
                result = session.submit(directory, path, timeout_ms)
            verdicts.append({"step": steps, "length": len(proposal), "status": result["status"]})
            if result["status"] == "equivalent":
                best_length = len(proposal)
            else:  # a counterexample joins the concrete states
                witnesses, expected = _states(directory, problem)
                current_cost = _energy(_distance(problem, [palette[i] for i in current], witnesses, expected)[0],
                                       len(current), max_length)
    return {"status": "checked-candidate" if best_length is not None else "no-checked-candidate",
            "best_length": best_length, "steps": steps, "checker_verdicts": verdicts, "program": current,
            "states": len(witnesses), "seconds": round(time.monotonic() - began, 2), "authority": "none"}
