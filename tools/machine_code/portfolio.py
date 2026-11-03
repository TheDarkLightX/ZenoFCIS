"""Portfolio: run the synthesis methods on one session, each building on what the others found.

First the index: the specification is looked up among checked library kernels (`index.lookup`), and every hit usable
within the session's palette is submitted as a candidate. Then rounds: in each round split search, search, stochastic
search and realize each get the same time slice, and the slice doubles every round, until realize proves that nothing cheaper than the
best checked candidate exists or the deadline passes. Doubling needs no tuned shares: whichever method solves the
problem first, the portfolio spends at most about twice the number of methods times that method's time.

- Split search: per-result decomposition and joins (two-result problems).
- Search: length-ordered enumeration with exact pruning; it skips every length that cannot beat the best checked
  candidate.
- Stochastic search: a Metropolis chain over palette programs scored on the session's concrete states
  (`stochastic.py`), with a different seed each round; it submits each program that agrees on every state.
- Realize: from scratch while nothing is checked, then below the best checked candidate. A cheaper program it finds is
  submitted. Nothing cheaper exists when realize answers unrealizable below the best candidate's cost, or, for the
  instruction objective, when it found the best candidate's length after showing every shorter length unrealizable.
  Search also settles it when it exhausts the palette up to the length bound: its exact pruning skips only programs
  that are never equivalent or have a kept equivalent of no greater cost.

All methods share the session's checked candidates and counterexamples. Only the independent checker decides
equivalence, and only realize or an exhausted search decides that no cheaper program exists; the portfolio claims
nothing itself.
"""
from __future__ import annotations

import json
from pathlib import Path
import sys
import tempfile
import time

from . import index, realize, session, stochastic
from .model import positive

# The first round's slice per method; each round doubles it. One second resolves the cheapest problems in round one.
FIRST_SLICE_MS = 1000


def _submit(directory: Path, code_hex: str, name: str, note: str, timeout_ms: int) -> dict:
    with tempfile.TemporaryDirectory(prefix="zeno-portfolio-") as scratch:
        path = Path(scratch) / "proposal.json"
        path.write_text(json.dumps({"schema": "zeno-fcis/machine-proposal/1", "code_hex": code_hex,
                                    "provenance": {"kind": "local-search", "name": name, "note": note[:200]}}))
        return session.submit(directory, path, timeout_ms)


def _best_cost(directory: Path):
    with session._locked(directory):
        problem, _, events = session._load(directory)
        best = session._best(directory, problem, events)
    return None if not best else best[2]["verification"]["cost"]


def _realize(directory: Path, problem: dict, ms: int, timeout_ms: int, workers: int, settled: set):
    """One realize run within `ms`: (nothing cheaper proved, status). Submits any cheaper program it finds. For the
    instruction objective, `settled` holds the lengths earlier runs showed unrealizable; they are skipped and
    this run's unrealizable lengths are added."""
    skip = sorted(settled) if problem["objective"] == "instructions" else []
    try:
        if _best_cost(directory) is None:
            record = realize.realize(problem, None, timeout_ms, deadline_ms=ms, workers=workers, rules=True,
                                     skip=skip)
        else:
            record = realize.realize_session(directory, timeout_ms=timeout_ms, deadline_ms=ms, workers=workers,
                                             rules=True, skip=skip)
    except ValueError as refused:  # for example a palette form without a derivable footprint
        return False, f"refused: {refused}"
    lengths = record.get("lengths", [])
    if problem["objective"] == "instructions":
        settled.update(entry["length"] for entry in lengths if entry["status"] == "unrealizable")
    found = next((entry for entry in lengths if entry["status"] == "realizable"), None)
    if found:
        submitted = _submit(directory, found["code_hex"], "realize/1", "a program realize found", timeout_ms)
        # The instruction objective: every shorter length unrealizable, in this run or an earlier one, makes this
        # length the least.
        least = (problem["objective"] == "instructions" and submitted["status"] == "equivalent"
                 and set(range(found["length"])) <= settled)
        return least, "realizable"
    best = _best_cost(directory)
    if problem["objective"] == "instructions" and best is not None:
        return set(range(best["instructions"])) <= settled, record.get("status")
    return record.get("status") == "unrealizable" and best is not None and not skip, record.get("status")


def portfolio(directory: Path, deadline_ms: int, timeout_ms: int = 1000, directories=(), workers: int = 1) -> dict:
    """Run the stages on the session at `directory` within `deadline_ms`; `directories` are kernel libraries."""
    positive(deadline_ms, "deadline")
    positive(timeout_ms, "solver timeout")
    began = time.monotonic()
    left_ms = lambda: max(1, int(deadline_ms - (time.monotonic() - began) * 1000))
    stages = []
    with session._locked(directory):
        problem, _, _ = session._load(directory)
    if directories:
        t0 = time.monotonic()
        found = index.lookup(problem, directories, timeout_ms)
        submitted = [hit["name"] for hit in found["hits"] if hit["in_palette"] and
                     _submit(directory, hit["code_hex"], "component-index/1", f"library kernel {hit['name']}",
                             timeout_ms)["status"] == "equivalent"]
        stages.append({"stage": "index", "status": found["status"], "hits": [h["name"] for h in found["hits"]],
                       "submitted": submitted, "seconds": round(time.monotonic() - t0, 2)})
    budget = sys.maxsize  # the deadline bounds the searches, not a candidate or check count
    proved, proof, rounds, slice_ms, settled = False, None, [], FIRST_SLICE_MS, set()
    while not proved and left_ms() > 1:
        done = {}
        for name in ("split-search", "search", "stochastic", "realize"):
            if proved or left_ms() <= 1:
                break
            ms, t0 = min(slice_ms, left_ms()), time.monotonic()
            if name == "split-search":
                result = session.split_search(directory, budget, budget, ms, timeout_ms)
                done[name] = result["status"]
            elif name == "search":
                result = session.search(directory, budget, budget, ms, timeout_ms)
                done[name] = result["status"]
                if result.get("stop_reason") == "grammar-exhausted" and _best_cost(directory) is not None:
                    proved, proof = True, "search exhausted the palette up to the length bound"
            elif name == "stochastic":
                result = stochastic.stochastic(directory, ms, timeout_ms, seed=len(rounds))
                done[name] = result["status"]
            else:
                proved, done[name] = _realize(directory, problem, ms, timeout_ms, workers, settled)
                proof = "realize: no program cheaper than the best candidate" if proved else proof
            done[name + "_seconds"] = round(time.monotonic() - t0, 2)
        rounds.append({"slice_ms": slice_ms, **done, "best_cost": _best_cost(directory)})
        slice_ms *= 2
    stages.append({"stage": "rounds", "rounds": rounds})
    best = _best_cost(directory)
    return {"status": "checked-candidate" if best else "no-checked-candidate", "best_cost": best,
            "nothing_cheaper": proved, "proof": proof, "stages": stages, "seconds": round(time.monotonic() - began, 2),
            "scope": "best_cost is the session's best checked candidate; nothing_cheaper holds within the palette "
                     "and length bound, by the method named in proof",
            "authority": "none"}
