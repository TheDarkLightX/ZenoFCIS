"""Portfolio: run the synthesis methods on one problem at once, and keep a proof that can be replayed.

1. Index: the specification is looked up among checked library kernels (`index.lookup`); every hit inside the
   session's palette and length is submitted as a candidate.
2. Race: search, stochastic search and realize run at once, one process each on its own copy of the session, until
   the deadline or a proof. With fewer processors than methods the operating system shares them; no
   method is stopped and started again. Every POLL_SECONDS the portfolio submits to this session each program a
   method's session has checked, and this session's checker decides it again. Only checked programs flow, and only
   to this session: the methods keep their own states and counterexamples, so what any subset of them finds by a
   given time is the best of its members' findings (`found` lists every checked program each method produced, with
   its time). The methods race with startup, contention and copying overhead, and the deadline is soft around
   preparation and checking.

Realize asks the lengths from zero upward and stops at the first realizable one, so its record already shows that
nothing shorter exists (instruction objective). A length whose query ran out of solver time is asked again with
twice the time, skipping the settled lengths, until the deadline. For the byte objective realize then asks below its
own program's byte count in its own session. A proof may combine realize's unrealizable lengths with a program
another method found.

Only two things decide that nothing cheaper exists within the palette and length bound, and either is kept as the
result's `proof`, which `replay_proof` re-establishes:
- realize records: their unrealizable lengths cover every length below the best program's instruction count
  (instruction objective), or a record without skipped lengths is unrealizable below the best program's byte count
  (byte objective). Replay re-runs every query.
- a complete search: it exhausted the palette up to the length bound with no inconclusive check, at the best program's
  cost. Replay runs the search again.
For the instruction objective, nothing cheaper means no program with fewer instructions; ties in bytes are not
decided. The portfolio decides nothing itself: the independent checker decides equivalence, realize or search
exhaustion decides minimality.

The result also lists every improvement of the best program (`events`: seconds, cost and the method that proposed it).
"""
from __future__ import annotations

import json
import multiprocessing
from pathlib import Path
import queue
import sys
import tempfile
import time

from . import index, realize, session, stochastic
from .model import canonical, positive

# Split search left the default race after a held-out study in which it never contributed (HELDOUT-RESULTS, 2.8);
# the `split-search` command remains.
METHODS = ("search", "stochastic", "realize")
# Each retry of an inconclusive realize length doubles the solver time, so all attempts together take less than twice
# the last one; the deadline ends the retries.
SOLVER_GROWTH = 2
# How often the race copies programs the methods have checked into this session: short against searches that take
# seconds to minutes, and each copy is checked again here.
POLL_SECONDS = 1.0


def _submit(directory: Path, code_hex: str, name: str, note: str, timeout_ms: int) -> dict:
    with tempfile.TemporaryDirectory(prefix="zeno-portfolio-") as scratch:
        path = Path(scratch) / "proposal.json"
        path.write_text(json.dumps({"schema": "zeno-fcis/machine-proposal/1", "code_hex": code_hex,
                                    "provenance": {"kind": "local-search", "name": name, "note": note[:200]}}))
        return session.submit(directory, path, timeout_ms)


def _best(directory: Path):
    """(cost, code hex, the provenance name of the method that proposed it) of the session's best checked program."""
    with session._locked(directory):
        problem, _, events = session._load(directory)
        best = session._best(directory, problem, events)
    if not best:
        return None, None, None
    proposal = json.loads((directory / f"{best[1]['sequence']:04d}.proposal.json").read_text())
    return best[2]["verification"]["cost"], best[3].hex(), proposal["provenance"]["name"]


def _realize(problem: dict, deadline_ms: int, timeout_ms: int, directory: Path, results) -> dict:
    """Realize from zero upward. For the instruction objective, a length whose query ended inconclusive is asked again
    with SOLVER_GROWTH times the solver time, skipping the lengths already settled, while the deadline lasts. For the
    byte objective, after a program is found, below its byte count in this session. Each record is put as it is made,
    after any program it found is submitted here."""
    began, solver_ms, settled, record = time.monotonic(), timeout_ms, set(), None

    def ask(make):
        nonlocal record
        record = make()
        found = next((e for e in record.get("lengths", []) if e["status"] == "realizable"), None)
        if found:
            _submit(directory, found["code_hex"], "realize/1", "a program realize found", solver_ms)
        if "lengths" in record:
            results.put(("realize", record))
            settled.update(e["length"] for e in record["lengths"] if e["status"] == "unrealizable")
        return found

    while True:
        left = deadline_ms - int((time.monotonic() - began) * 1000)
        if left <= 0:
            break
        skip = sorted(settled) if problem["objective"] == "instructions" else []
        found = ask(lambda: realize.realize(problem, None, solver_ms, deadline_ms=left, rules=True, skip=skip))
        left = deadline_ms - int((time.monotonic() - began) * 1000)
        if problem["objective"] == "bytes":
            if found and left > 0:  # a shorter program may have fewer bytes
                ask(lambda: realize.realize_session(directory, timeout_ms=solver_ms, deadline_ms=left, rules=True))
            break
        if not any(e["status"] == "inconclusive" for e in record["lengths"]):
            break
        solver_ms *= SOLVER_GROWTH
    return {"status": record["status"] if record else "inconclusive", "solver_ms": solver_ms}


def _method(name: str, problem: dict, deadline_ms: int, timeout_ms: int, scratch: str, results, seed: int) -> None:
    """One method in its own process and session: puts (name, realize record) for each realize record as it is made,
    then (name, summary) once."""
    try:
        directory = Path(scratch) / name
        (Path(scratch) / f"{name}.json").write_bytes(canonical(problem))
        session.open_session(Path(scratch) / f"{name}.json", directory)
        if name == "realize":
            results.put((name, _realize(problem, deadline_ms, timeout_ms, directory, results)))
            return
        budget = sys.maxsize  # the deadline bounds the searches, not a candidate or check count
        result = (session.search(directory, budget, budget, deadline_ms, timeout_ms) if name == "search"
                  else stochastic.stochastic(directory, deadline_ms, timeout_ms, seed=seed))
        cost, _, _ = _best(directory)
        results.put((name, {"status": result["status"], "stop_reason": result.get("stop_reason"),
                            "complete": result.get("complete", False), "cost": cost}))
    except Exception as error:  # a method failing is an outcome, never a verdict
        results.put((name, {"status": "error", "reason": f"{type(error).__name__}: {error}"[:300]}))


def _harvest(scratch: str, seen: set, directory: Path, timeout_ms: int) -> list:
    """Submit to this session every program a method's own session checked as equivalent and not yet copied, and return
    them as (method, cost). The files are only proposals here: this session's checker decides each again."""
    found = []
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
            verdict = _submit(directory, code.hex(), f"portfolio-{receipt.parent.name}/1",
                              f"found by {receipt.parent.name}", timeout_ms)
            if verdict["status"] == "equivalent":
                found.append((receipt.parent.name, verdict["verification"]["cost"]))
    return found


def _covered(problem: dict, records: list, cost: dict) -> bool:
    """Whether the realize records show that nothing cheaper than `cost` exists (see the module docstring)."""
    if problem["objective"] == "instructions":
        settled = {e["length"] for r in records for e in r.get("lengths", []) if e["status"] == "unrealizable"}
        return set(range(cost["instructions"])) <= settled
    return any(r.get("status") == "unrealizable" and r.get("bound") == cost["bytes"] and not r.get("skipped_lengths")
               for r in records)


def portfolio(directory: Path, deadline_ms: int, timeout_ms: int = 1000, directories=(), seed: int = 0) -> dict:
    """Run the index and the race on the session at `directory` within `deadline_ms`; `directories` are kernel
    libraries, `seed` the stochastic chain's seed."""
    positive(deadline_ms, "deadline")
    positive(timeout_ms, "solver timeout")
    began = time.monotonic()
    left_ms = lambda: max(1, int(deadline_ms - (time.monotonic() - began) * 1000))
    stages, events = [], []
    with session._locked(directory):
        problem, _, _ = session._load(directory)

    def note(method):
        """Record the best program when it improves; `method` names the stage that submitted it."""
        cost, _, source = _best(directory)
        if cost is not None and (not events or events[-1]["cost"] != cost):
            events.append({"seconds": round(time.monotonic() - began, 2), "cost": cost, "from": source,
                           "stage": method})

    if directories:
        t0 = time.monotonic()
        found = index.lookup(problem, directories, timeout_ms)
        submitted = [hit["name"] for hit in found["hits"] if hit["in_palette"] and
                     _submit(directory, hit["code_hex"], "component-index/1", f"library kernel {hit['name']}",
                             timeout_ms)["status"] == "equivalent"]
        note("index")
        stages.append({"stage": "index", "status": found["status"], "hits": [h["name"] for h in found["hits"]],
                       "submitted": submitted, "seconds": round(time.monotonic() - t0, 2)})

    # Race.
    context = multiprocessing.get_context("spawn")
    results = context.Queue()
    end = time.monotonic() + left_ms() / 1000
    outcomes, records, proof, found = {}, [], None, []
    with tempfile.TemporaryDirectory(prefix="zeno-portfolio-") as scratch:
        processes = [context.Process(target=_method, args=(name, problem, left_ms(), timeout_ms, scratch, results,
                                                           seed), daemon=True) for name in METHODS]
        for process in processes:
            process.start()
        seen = set()

        def collect():
            at = round(time.monotonic() - began, 2)
            found.extend({"seconds": at, "method": method, "cost": cost}
                         for method, cost in _harvest(scratch, seen, directory, timeout_ms))
            note("race")

        try:
            while len(outcomes) < len(METHODS) and proof is None and time.monotonic() < end:
                try:
                    name, message = results.get(timeout=min(POLL_SECONDS, max(0.01, end - time.monotonic())))
                except queue.Empty:
                    name = None
                collect()
                if name is None:
                    continue
                if "schema" in message:          # a realize record, as soon as it is made
                    records.append(message)
                else:
                    outcomes[name] = dict(message, seconds=round(time.monotonic() - began, 2))
                cost, code_hex, _ = _best(directory)
                if cost is None:
                    continue
                if name == "search" and message.get("complete") and message.get("cost") == cost:
                    proof = {"kind": "search", "best": {"code_hex": code_hex, "cost": cost}, "summary": message}
                elif _covered(problem, records, cost):
                    proof = {"kind": "realize", "best": {"code_hex": code_hex, "cost": cost}, "records": records}
            collect()
            cost, code_hex, _ = _best(directory)
            if proof is None and cost is not None and _covered(problem, records, cost):
                proof = {"kind": "realize", "best": {"code_hex": code_hex, "cost": cost}, "records": records}
        finally:
            for process in processes:
                if process.is_alive():
                    process.terminate()
                process.join()
    stages.append({"stage": "race", "outcomes": outcomes})
    _, _, source = _best(directory)
    return {"status": "checked-candidate" if cost else "no-checked-candidate", "best_cost": cost,
            "best_from": source, "nothing_cheaper": proof is not None, "proof": proof, "events": events,
            "found": found, "proof_seconds": round(time.monotonic() - began, 2) if proof else None,
            "stages": stages, "seconds": round(time.monotonic() - began, 2),
            "scope": "best_cost is the session's best checked candidate; nothing_cheaper holds within the palette and "
                     "length bound, by the proof kept in `proof` (replay with replay_proof)",
            "authority": "none"}


def replay_proof(problem: dict, proof: dict, timeout_ms: int = 10_000, deadline_ms: int | None = None) -> dict:
    """Re-establish a portfolio proof: its program rechecks equivalent at its cost, and
    - realize: every record replays (one that skipped lengths as partial; each query gets at least the record's own
      `solver_ms`) and they show nothing cheaper (`_covered`); a query that runs out of time makes it inconclusive;
    - search: a new session holding the program, searched again within `deadline_ms`, is complete at the same cost
      (without `deadline_ms` the result is inconclusive)."""
    problem = session._validated(problem)
    failures = []
    try:
        best, kind = proof["best"], proof["kind"]
        code, cost = bytes.fromhex(best["code_hex"]), best["cost"]
    except (KeyError, TypeError, ValueError):
        return {"status": "failed", "failures": ["proof is malformed"], "authority": "none"}
    verdict = session._checker(problem).check(problem, code, timeout_ms)
    if verdict["status"] != "equivalent" or verdict["cost"] != cost:
        failures.append("the program does not recheck equivalent at its cost")
    if kind == "realize":
        records = proof.get("records")
        if not isinstance(records, list):  # empty only where nothing is cheaper anyway: zero instructions
            return {"status": "failed", "failures": failures + ["no realize records"], "authority": "none"}
        unsettled = []
        for k, record in enumerate(records):
            # Each record's queries get at least the solver time they had when they were answered.
            given = max(timeout_ms, record.get("solver_ms", 0) if isinstance(record, dict) else 0)
            replayed = realize.replay(problem, record, given, partial=True)
            if replayed["status"] == "inconclusive":
                unsettled.append(k)
            elif replayed["status"] != "replayed":
                failures.append(f"record {k} does not replay: {replayed['failures'][:3]}")
        if not _covered(problem, records, cost):
            failures.append("the records do not cover every cheaper length")
        status = "failed" if failures else "inconclusive" if unsettled else "replayed"
        return {"status": status, "failures": failures, "inconclusive_records": unsettled, "authority": "none"}
    if kind != "search":
        return {"status": "failed", "failures": failures + [f"unknown proof kind {kind!r}"], "authority": "none"}
    if deadline_ms is None:
        return {"status": "inconclusive", "failures": failures,
                "reason": "a search proof replays by searching again, which needs a deadline", "authority": "none"}
    with tempfile.TemporaryDirectory(prefix="zeno-replay-") as scratch:
        path = Path(scratch) / "problem.json"
        path.write_bytes(canonical(problem))
        session.open_session(path, Path(scratch) / "s")
        _submit(Path(scratch) / "s", best["code_hex"], "replay/1", "the proof's program", timeout_ms)
        again = session.search(Path(scratch) / "s", sys.maxsize, sys.maxsize, deadline_ms, timeout_ms)
    if not again.get("complete") or again.get("cost") != cost:
        if again.get("stop_reason") == "budget-exhausted":
            return {"status": "inconclusive", "failures": failures, "reason": "the search did not finish",
                    "authority": "none"}
        failures.append("the search again is not complete at the program's cost")
    return {"status": "failed" if failures else "replayed", "failures": failures, "authority": "none"}
