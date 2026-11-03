"""Portfolio: run the synthesis methods on one problem, each building on what the others found.

First the index: the specification is looked up among checked library kernels (`index.lookup`), and every hit usable
within the session's palette is submitted as a candidate. Then the methods run, by one of two schedules:

- parallel (the default when the machine has a processor for each method): split search, search, stochastic search
  and realize run at once, each in its own process on its own copy of the session, until the deadline or until one of
  them shows that nothing cheaper exists. Every checked program any of them finds is submitted to this session. The
  methods race; startup, contention, copying and restarts add overhead, and the deadline is soft around
  preparation and checking. With time left and no proof, realize then asks below
  the best candidate, skipping the lengths already settled.
- slices: in each round each method gets the same time slice on this session, and the slice doubles every round.
  It needs one processor, and restarts search and realize every round.

- Split search: per-result decomposition and joins (two-result problems).
- Search: length-ordered enumeration with exact pruning; it skips every length that cannot beat the best checked
  candidate.
- Stochastic search: a Metropolis chain over palette programs scored on the session's concrete states
  (`stochastic.py`), with a different seed each round, resuming from where the previous round's chain stopped;
  it submits programs that agree on every state until one checks, then only strictly shorter ones.
- Realize: from scratch while nothing is checked, then below the best checked candidate. A cheaper program it finds is
  submitted. Nothing cheaper exists when realize answers unrealizable below the best candidate's cost, or, for the
  instruction objective, when it found the best candidate's length after showing every shorter length unrealizable.
  Search also settles it when it exhausts the palette up to the length bound with no inconclusive check (its
  `complete` flag): its exact pruning skips only programs that are never equivalent or have a kept equivalent of no
  greater cost. For the instruction objective, nothing cheaper means no program with fewer instructions; ties in
  bytes are not decided.

Checked programs flow from each method's session to this one, and a restarted search receives the best program as
its incumbent; otherwise the methods keep their own states and do not exchange counterexamples. Only the
independent checker decides
equivalence, and only realize or an exhausted search decides that no cheaper program exists; the portfolio claims
nothing itself.
"""
from __future__ import annotations

import json
import multiprocessing
import os
from pathlib import Path
import queue
import sys
import tempfile
import time

from . import index, realize, session, stochastic
from .model import canonical, positive

# The first round's slice per method; each round doubles it. One second resolves the cheapest problems in round one.
FIRST_SLICE_MS = 1000
METHODS = ("split-search", "search", "stochastic", "realize")
# How often the parallel schedule copies programs the methods have checked into this session: short against
# searches that take seconds to minutes, and each copy is checked again here.
POLL_SECONDS = 1.0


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


def _best_source(directory: Path):
    """The provenance name of the session's best checked program: which method proposed it."""
    with session._locked(directory):
        problem, _, events = session._load(directory)
        best = session._best(directory, problem, events)
    if not best:
        return None
    proposal = directory / f"{best[1]['sequence']:04d}.proposal.json"
    return json.loads(proposal.read_text())["provenance"]["name"]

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


def _method(name: str, problem: dict, deadline_ms: int, timeout_ms: int, scratch: str, results,
            incumbent_hex: str | None = None, run: int = 0) -> None:
    """One method in its own process and session: puts (name, summary, best code hex, unrealizable lengths, least).
    `incumbent_hex` seeds the session with a checked program, so that search only asks what could beat it."""
    try:
        label = f"{name}-{run}"
        directory = Path(scratch) / label
        (Path(scratch) / f"{label}.json").write_bytes(canonical(problem))
        session.open_session(Path(scratch) / f"{label}.json", directory)
        if incumbent_hex:
            _submit(directory, incumbent_hex, "portfolio-incumbent/1", "best program so far", timeout_ms)
        unrealizable, least, code_hex = [], None, None
        if name == "realize":
            record = realize.realize(problem, None, timeout_ms, deadline_ms=deadline_ms, rules=True)
            lengths = record.get("lengths", [])
            unrealizable = [e["length"] for e in lengths if e["status"] == "unrealizable"]
            found = next((e for e in lengths if e["status"] == "realizable"), None)
            code_hex = found["code_hex"] if found else None
            least = found["length"] if found and set(range(found["length"])) <= set(unrealizable) else None
            summary = {"status": record["status"]}
        else:
            budget = sys.maxsize
            result = (session.split_search(directory, budget, budget, deadline_ms, timeout_ms) if name == "split-search"
                      else session.search(directory, budget, budget, deadline_ms, timeout_ms) if name == "search"
                      else stochastic.stochastic(directory, deadline_ms, timeout_ms, seed=0))
            summary = {"status": result["status"], "stop_reason": result.get("stop_reason"),
                       "complete": result.get("complete", False)}
            with session._locked(directory):
                own, _, events = session._load(directory)
                best = session._best(directory, own, events)
            code_hex = best[3].hex() if best else None
            summary["cost"] = best[2]["verification"]["cost"] if best else None
        results.put((name, summary, code_hex, unrealizable, least))
    except Exception as error:  # a method failing is an outcome, never a verdict
        results.put((name, {"status": "error", "reason": f"{type(error).__name__}: {error}"[:300]}, None, [], None))


def _harvest(scratch: str, seen: set, directory: Path, timeout_ms: int) -> None:
    """Submit to this session every program a method's own session checked as equivalent and not yet copied. The
    files are only proposals here: this session's checker decides each again."""
    for receipt in sorted(Path(scratch).glob("*/*.receipt.json")):
        if receipt in seen:
            continue
        try:
            status = json.loads(receipt.read_text())["verification"]["status"]
            code = receipt.with_name(receipt.name.replace(".receipt.json", ".bin")).read_bytes()
        except (OSError, ValueError, KeyError, TypeError):  # still being written: read it next time
            continue
        seen.add(receipt)
        if status == "equivalent":
            _submit(directory, code.hex(), f"portfolio-{receipt.parent.name}/1", f"found by {receipt.parent.name}",
                    timeout_ms)


def _parallel(directory: Path, problem: dict, deadline_ms: int, timeout_ms: int, workers: int, settled: set):
    """(proved, proof, outcomes): the methods at once, each in its own process and session copy."""
    context = multiprocessing.get_context("spawn")
    results = context.Queue()
    end = time.monotonic() + deadline_ms / 1000
    outcomes, proved, proof, seen = {}, False, None, set()
    with tempfile.TemporaryDirectory(prefix="zeno-portfolio-") as scratch:
        processes = {name: context.Process(target=_method, args=(name, problem, deadline_ms, timeout_ms, scratch,
                                                                     results), daemon=True) for name in METHODS}
        for process in processes.values():
            process.start()
        search_bound, restarts = None, 0
        try:
            while len(outcomes) < len(processes) and not proved and time.monotonic() < end:
                try:
                    item = results.get(timeout=min(POLL_SECONDS, max(0.01, end - time.monotonic())))
                except queue.Empty:
                    item = None
                _harvest(scratch, seen, directory, timeout_ms)
                best_now = _best_cost(directory)
                if best_now is not None and best_now != search_bound and "search" not in outcomes:
                    # A better program than search started with: restart search below it, so that it only has to
                    # exhaust the cheaper programs.
                    search_bound, restarts = best_now, restarts + 1
                    processes["search"].terminate()
                    processes["search"].join()
                    with session._locked(directory):
                        own, _, events = session._load(directory)
                        incumbent = session._best(directory, own, events)
                    left = max(1, int((end - time.monotonic()) * 1000))
                    processes["search"] = context.Process(
                        target=_method, args=("search", problem, left, timeout_ms, scratch, results,
                                              incumbent[3].hex(), restarts), daemon=True)
                    processes["search"].start()
                if item is None:
                    continue
                name, summary, code_hex, unrealizable, least = item
                summary["seconds"] = round(deadline_ms / 1000 - (end - time.monotonic()), 2)
                outcomes[name] = summary
                if code_hex:
                    _submit(directory, code_hex, f"portfolio-{name}/1", f"found by {name}", timeout_ms)
                if problem["objective"] == "instructions":
                    settled.update(unrealizable)
                best = _best_cost(directory)
                if best is None:
                    continue
                if name == "search" and summary.get("complete") and summary.get("cost") == best:
                    proved, proof = True, "search exhausted the palette up to the length bound"
                elif least is not None and problem["objective"] == "instructions" and best["instructions"] == least:
                    proved, proof = True, "realize: every shorter length unrealizable"
                elif problem["objective"] == "instructions" and set(range(best["instructions"])) <= settled:
                    proved, proof = True, "realize: every shorter length unrealizable"
            _harvest(scratch, seen, directory, timeout_ms)
        finally:
            for process in processes.values():
                if process.is_alive():
                    process.terminate()
                process.join()
    return proved, proof, outcomes


def portfolio(directory: Path, deadline_ms: int, timeout_ms: int = 1000, directories=(), workers: int = 1,
              schedule: str | None = None) -> dict:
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
    available = len(os.sched_getaffinity(0)) if hasattr(os, "sched_getaffinity") else os.cpu_count() or 1
    schedule = schedule or ("parallel" if available >= len(METHODS) else "slices")
    if schedule not in ("parallel", "slices"):
        raise ValueError("schedule must be parallel or slices")
    if schedule == "parallel":
        settled = set()
        proved, proof, outcomes = _parallel(directory, problem, left_ms(), timeout_ms, workers, settled)
        stages.append({"stage": "parallel", "outcomes": outcomes})
        if not proved and _best_cost(directory) is not None and left_ms() > 1:
            t0 = time.monotonic()
            proved, status = _realize(directory, problem, left_ms(), timeout_ms, workers, settled)
            proof = "realize: no program cheaper than the best candidate" if proved else None
            stages.append({"stage": "realize below the best", "status": status,
                           "seconds": round(time.monotonic() - t0, 2)})
        best = _best_cost(directory)
        return {"status": "checked-candidate" if best else "no-checked-candidate", "best_cost": best,
                "nothing_cheaper": proved, "proof": proof, "best_from": _best_source(directory), "schedule": schedule,
                "stages": stages, "seconds": round(time.monotonic() - began, 2),
                "scope": "best_cost is the session's best checked candidate; nothing_cheaper holds within the "
                         "palette and length bound, by the method named in proof", "authority": "none"}
    budget = sys.maxsize  # the deadline bounds the searches, not a candidate or check count
    proved, proof, rounds, slice_ms, settled, chain = False, None, [], FIRST_SLICE_MS, set(), None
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
                if result.get("complete") and _best_cost(directory) is not None:
                    proved, proof = True, "search exhausted the palette up to the length bound"
            elif name == "stochastic":
                result = stochastic.stochastic(directory, ms, timeout_ms, seed=len(rounds), start=chain)
                chain = result.get("program", chain)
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
            "nothing_cheaper": proved, "proof": proof, "best_from": _best_source(directory), "schedule": schedule,
            "stages": stages, "seconds": round(time.monotonic() - began, 2),
            "scope": "best_cost is the session's best checked candidate; nothing_cheaper holds within the palette "
                     "and length bound, by the method named in proof",
            "authority": "none"}
