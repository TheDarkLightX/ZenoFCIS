"""Portfolio: run the synthesis methods on one problem at once, and keep a proof that can be replayed.

1. Index: the specification is looked up among checked library kernels (`index.lookup`); every hit inside the
   session's palette and length is submitted as a candidate.
2. Race: search, stochastic search, realize and the state search run at once until the deadline or a proof. Each
   is a separate process (`race_worker`) on its own copy of the session, in its own session and process group. With
   fewer processors than methods the operating system shares them; no method is stopped and started again.
   - Reports: each worker writes length-prefixed JSON frames to its own pipe, which the race reads without blocking:
     each program once its session has recorded a check of it as equivalent, each realize or state-search record, and
     a final summary. A report is handled only once all of it has arrived; an incomplete frame at end of file is
     listed in `interrupted` (an inherited write end can delay end of file past the drain; such a worker is still
     named in `truncated`). Anything else a worker prints goes to a log, never into the pipe.
   - Checks: each distinct program the race first handles before the deadline, and before a proof that stops the
     race, is submitted to this session, whose checker decides it again (a refusal by the session is recorded, not
     raised); a repeated program reuses that verdict, and one first handled after the deadline is recorded unchecked
     (a report sent before the deadline can be handled after it while the race is busy with another check). A checked
     program cheaper than an assembled proof allows withdraws the proof and is listed in `contradicted` (never
     expected).
   - Shared values: two files that only the race writes, replaced atomically, pass the other way: the session's best
     cost (seeded from this session's incumbent), which realize and the state search read when they pick their next
     question, and the stop flag. No lock is shared, and a stale read changes only what a worker asks next, never
     what a proof needs.
   - Stopping: at a proof or the deadline the workers are asked to stop at their next check and get one check's
     solver time to report and exit. One still running gets SIGTERM to its process group, then SIGKILL
     (`terminated`); one still not exited REAP_SECONDS after that is `unreaped`. Then one finalization rule runs on
     every path, also when stopping fails or is interrupted: SIGKILL is attempted for every original process group
     first, also of a worker that has exited, and the race reaps only workers whose exit it has confirmed, so a group
     id is never reused before it is signalled. A denied signal is reported, after every worker's cleanup has been
     attempted; a process that left its group, or one that cannot yet exit, is not guaranteed gone. Any worker that
     did not report done is named in `truncated`.
   - Bounds: past the deadline the race starts no new check; it finishes the check in progress, reads reports, stops
     the workers and reads its own session. Stopping and closing run even if handling a report fails. Nothing it waits
     on is held by a worker, and a subprocess is never joined at interpreter exit. Local file I/O, process start and
     the solver's own internals are trusted to return, so give unattended runs an outer limit.
   The workers share the machine and stop together at a proof, so a method's record inside the race is not a
   measured standalone run (`stop_at_proof=False` keeps them running to the deadline).

Realize, for the instruction objective, asks one length at a time from zero upward, only below the best program found
so far by any method or by itself; a length whose query ran out of solver time is asked again in the next round with
SOLVER_GROWTH times the solver time. For the byte objective it asks below the best byte count (with no program yet, it
first looks for one), again retrying open boxes with more time while inconclusive. Settled leaves are retained before they are reported.
Either way it stops when nothing it could
still ask is open, or at the deadline. Which lengths it asks never changes what a proof needs.

Only three things decide that nothing cheaper exists within the palette and length bound, and each is kept as the
result's `proof`, which `replay_proof` re-establishes:
- realize records: their settled leaves cover every eligible length below the best program's cost. Byte leaves
  may come from larger bounds; overlapping records are refined into a disjoint cover. All shorter lengths are still
  required with footprint rules. The program may come from another method. Replay re-solves every original query
  and recomputes arithmetic exclusions.
- a complete search: it exhausted the palette up to the length bound with no inconclusive check, at the best program's
  cost. Replay runs the search again.
- an exhausted state quotient (`statesearch`) at exactly the best program's cost: no machine state on its examples
  gives the specified results below that cost. It applies to profile-2 palettes that read no flag; it waits for a
  first program from any method. Replay explores again and compares every layer.
For the instruction objective, nothing cheaper means no program with fewer instructions; ties in bytes are not
decided. The portfolio decides nothing itself: the independent checker decides equivalence, realize or search
exhaustion decides minimality.

The result keeps `found` (each delivered program report: the method, its cost, this session's verdict, when the
worker reported it and when the race had handled it, after its check if one ran), `events` (each improvement of this session's best),
`realize_records` and `state_records` (each delivered record, with or without a proof), the methods' summaries and
`reports`: `complete` only when every expected worker reported done, otherwise `truncated`. Every `seconds` is the
race's own clock when it had handled a report, so `proof_seconds` is when the race assembled the proof, after every
report the proof needs; `reported_seconds` is the worker's clock when it sent the report. Reports from different
workers can arrive in another order than they were sent.
"""
from __future__ import annotations

from .costs import VALUES as COSTS

import json
import os
from pathlib import Path
import selectors
import signal
import struct
import subprocess
import sys
import tempfile
import time

from . import index, realize, session, statesearch, stochastic
from .model import canonical, positive

# Split search left the race after a held-out study in which it was never the only finder of a best program nor
# the source of a proof before the race ended (2.8); the command remains.
METHODS = ("search", "stochastic", "realize", "statesearch")
# By default each retry doubles the query allowance, so attempts sum to less than twice the last one.
# The caller may choose another positive factor; the invocation deadline always ends retries.
SOLVER_GROWTH = COSTS["SOLVER_GROWTH"]
# Longest wait for report bytes before the race looks at its deadline and stop conditions again; short against
# checks that take seconds.
WAIT_SECONDS = COSTS["POLL_MS"] / 1000
# After the workers are stopped, how long the race keeps starting reads of their pipes for bytes written before. This
# bounds the drain's polling, not the handling of what it reads; a program first read after a proof that stops the
# race is recorded unchecked.
DRAIN_SECONDS = COSTS["DRAIN_MS"] / 1000
# How long the race waits for a killed worker to exit. SIGKILL can stay pending, for example while a process is in
# uninterruptible kernel I/O; a worker that outlives this is listed in `unreaped`.
REAP_SECONDS = COSTS["REAP_MS"] / 1000
# How often the race looks whether a stopped worker has exited.
EXIT_POLL_SECONDS = COSTS["EXIT_POLL_MS"] / 1000
# The worker function each race process runs, as `module:function`; a test names another with the same signature.
WORKER = "machine_code.portfolio:_method"
# The directory from which `machine_code` imports, the workers' working directory.
TOOLS = Path(__file__).resolve().parents[1]
# Each report is one frame on the worker's own pipe: an 8-byte big-endian length, then that many bytes of JSON.
_FRAME = struct.Struct(">Q")
_READ_BYTES = COSTS["PIPE_READ_BYTES"]


def _send(fd: int, message) -> None:
    """Write one whole frame to a worker's pipe, however many writes it takes."""
    data = json.dumps(message).encode()
    view = memoryview(_FRAME.pack(len(data)) + data)
    while view:
        view = view[os.write(fd, view):]


class _Reader:
    """The race's end of one worker's pipe. Reading never blocks: bytes are buffered and only complete frames are
    returned. End of file means every write end is closed, the worker's and any a process it started inherited; the
    race confirms a worker's exit separately. Bytes left over at end of file are an interrupted report."""

    def __init__(self, connection):
        self.connection, self.buffer, self.closed = connection, bytearray(), False
        os.set_blocking(connection.fileno(), False)

    def read(self) -> list:
        try:
            chunk = os.read(self.connection.fileno(), _READ_BYTES)
        except BlockingIOError:
            return []
        if not chunk:
            self.closed = True
        self.buffer += chunk
        frames = []
        while len(self.buffer) >= _FRAME.size:
            (size,) = _FRAME.unpack_from(self.buffer)
            if len(self.buffer) < _FRAME.size + size:
                break
            frames.append(json.loads(bytes(self.buffer[_FRAME.size:_FRAME.size + size])))
            del self.buffer[:_FRAME.size + size]
        return frames

    @property
    def interrupted(self) -> bool:
        return self.closed and bool(self.buffer)


def _submit(directory: Path, code_hex: str, name: str, note: str, timeout_ms: int) -> dict:
    with tempfile.TemporaryDirectory(prefix="zeno-portfolio-") as scratch:
        path = Path(scratch) / "proposal.json"
        path.write_text(json.dumps({"schema": "zeno-fcis/machine-proposal/1", "code_hex": code_hex,
                                    "provenance": {"kind": "local-search", "name": name, "note": note[:COSTS["NOTE_CHARS"]]}}))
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


def _owner(directory):
    owner = directory.parent / "owner.json"
    return Path(json.loads(owner.read_text())["session"]) if owner.exists() else directory


def _realize(problem: dict, deadline_ms: int, timeout_ms: int, directory: Path, report, best, stop=None,
             example_path=None) -> dict:
    """Realize as the module docstring says. `report(kind, payload)` sends each record as it is made; `best.value` is
    the race's best cost under the problem's objective, or -1 before any program; `stop`, once set, ends it before
    its next question (a question already asked is not interrupted)."""
    began, solver_ms, settled, record, own = time.monotonic(), timeout_ms, set(), None, None
    retained = _owner(directory)
    stopped = lambda: stop is not None and stop.is_set()
    left = lambda: 0 if stopped() else deadline_ms - int((time.monotonic() - began) * 1000)

    def below():
        """The cost to beat: the race's best or realize's own program, whichever is lower; None before either."""
        known = [c for c in (None if best.value < 0 else best.value, own) if c is not None]
        return min(known) if known else None

    def ask(bound, skip):
        nonlocal record, own
        record = realize.realize(problem, bound, solver_ms, deadline_ms=left(), rules=True, skip=skip,
                                 workers=1, split_ms=solver_ms, frontier_path=retained / "exclusions.json",
                                 on_settle=lambda fragment: report("record", fragment), example_path=example_path)
        report("record", record)
        found = next((e for e in record["lengths"] if e["status"] == "realizable"), None)
        if found:
            _submit(directory, found["code_hex"], "realize/1", "a program realize found", solver_ms)
            cost = found["verification"]["cost"][problem["objective"]]
            own = cost if own is None else min(own, cost)
        return record

    if problem["objective"] == "instructions":
        lengths = realize._lengths(problem, None)[0]
        while left() > 0:
            open_lengths = False
            for k in lengths:
                limit = below()
                if left() <= 0 or (limit is not None and k >= limit):
                    break
                if k in settled:
                    continue
                entry = ask(k + 1, [j for j in lengths if j < k])["lengths"]  # asks length k alone
                status = entry[0]["status"] if entry else "inconclusive"
                if status == "unrealizable":
                    settled.add(k)
                elif status == "realizable":
                    break
                else:
                    open_lengths = True
            limit = below()
            if not open_lengths or (limit is not None and set(range(limit)) <= settled):
                break
            solver_ms *= SOLVER_GROWTH
    else:
        while left() > 0:
            limit = below()
            status = ask(limit, ())["status"]
            if status == "unrealizable":
                break
            if status == "inconclusive":
                solver_ms *= SOLVER_GROWTH
    status = "stopped" if stopped() else record["status"] if record else "inconclusive"
    return {"status": status, "solver_ms": solver_ms}


class Channel:
    """A worker's end of its report pipe: the descriptor `_send` writes frames to."""

    def __init__(self, descriptor: int):
        self.descriptor = descriptor

    def fileno(self) -> int:
        return self.descriptor


class SharedWord:
    """A number only the race writes, in a file it replaces atomically; workers read it without any lock. A missing or
    unreadable file reads as `default`, which changes only what a worker asks next, never what a proof needs."""

    def __init__(self, path: Path, default: int):
        self.path, self.default = Path(path), default

    @property
    def value(self) -> int:
        try:
            return int(self.path.read_text())
        except (OSError, ValueError):
            return self.default

    @value.setter
    def value(self, number: int) -> None:
        staged = self.path.with_name(self.path.name + ".next")
        staged.write_text(str(number))
        os.replace(staged, self.path)


class StopFile:
    """The race's stop flag: a file that exists once the race asks its workers to stop."""

    def __init__(self, path: Path):
        self.path = Path(path)

    def is_set(self) -> bool:
        return self.path.exists()

    def set(self) -> None:
        self.path.touch()


def _start(name: str, scratch: Path, deadline_ms: int, timeout_ms: int, seed: int) -> subprocess.Popen:
    """Start one worker in its own session and process group, so that signalling the group reaches every process it
    started that stays in that group. Its standard error goes to a log in the scratch directory."""
    with open(scratch / f"{name}.stderr", "wb") as log:
        return subprocess.Popen([sys.executable, "-B", "-m", "machine_code.race_worker", WORKER, name, str(scratch),
                                 str(deadline_ms), str(timeout_ms), str(seed)], cwd=TOOLS, stdin=subprocess.DEVNULL,
                                stdout=subprocess.PIPE, stderr=log, start_new_session=True)


def _exited(process: subprocess.Popen) -> bool:
    """Whether the worker has exited, without reaping it: until it is reaped its process-group id cannot be reused, so
    signalling that group reaches only processes the worker started."""
    try:
        return os.waitid(os.P_PID, process.pid, os.WEXITED | os.WNOHANG | os.WNOWAIT) is not None
    except ChildProcessError:
        return True


def _wait_exit(process: subprocess.Popen, seconds: float) -> bool:
    end = time.monotonic() + seconds
    while not _exited(process):
        if time.monotonic() >= end:
            return False
        time.sleep(EXIT_POLL_SECONDS)
    return True


def _signal_group(process: subprocess.Popen, signum: int) -> None:
    try:
        os.killpg(process.pid, signum)
    except ProcessLookupError:  # a missing group is harmless; a denied signal (PermissionError) is a cleanup failure
        pass


def _close(process: subprocess.Popen) -> None:
    process.stdout.close()


def _reap(name: str, process: subprocess.Popen, unreaped: list) -> None:
    if _exited(process):
        process.wait()  # it has exited, so this only reaps it
    elif name not in unreaped:
        unreaped.append(name)


def _finalize(processes: dict, unreaped: list) -> None:
    """The race's one finalization rule, on every path: first attempt SIGKILL on every worker's original process
    group, also of a worker that has exited (it is not yet reaped, so its group id still names only what it started;
    a denied signal is a failure, and a delivered one does not guarantee exit); then close each
    report pipe and reap a worker only once its exit is confirmed. Any other stays in `unreaped` and is never waited
    on. Every step is attempted for every worker even when one fails; the first failure is raised afterwards."""
    failures = []

    def attempt(step, *args):
        try:
            step(*args)
        except BaseException as error:  # an interrupt too: finish the rule for every worker first
            failures.append(error)
    for process in processes.values():
        attempt(_signal_group, process, signal.SIGKILL)
    for name, process in processes.items():
        attempt(_close, process)
        attempt(_reap, name, process, unreaped)
    if failures:
        raise failures[0]


class _Stopped(BaseException):
    """Raised in a worker at its next check once the race has asked it to stop. A BaseException, so that no method's
    own error handling takes it for a failure of the method."""


def _statesearch(problem: dict, deadline_ms: int, timeout_ms: int, directory: Path, report, best, stop,
                 example_path=None) -> dict:
    """The state quotient below the race's best cost: it waits for a first program from any method (or finds none),
    searches below the best, and searches again below each cheaper program it finds. Each record is reported."""
    reason = statesearch.qualifies(problem)
    if reason:
        return {"status": "not-applicable", "reason": reason}
    began, own, record = time.monotonic(), None, None
    left = lambda: 0 if stop.is_set() else deadline_ms - int((time.monotonic() - began) * 1000)
    while left() > 0:
        known = [c for c in (None if best.value < 0 else best.value, own) if c is not None]
        if not known:
            time.sleep(WAIT_SECONDS)  # the state search needs a cost to stay below
            continue
        record = statesearch.search(problem, min(known), timeout_ms, left(), statesearch.STATE_LIMIT,
                                    example_path=example_path)
        report("record", record)
        if record["status"] != "realizable":
            break
        _submit(directory, record["code_hex"], "statesearch/1", "a program the state search found", timeout_ms)
        own = record["verification"]["cost"][problem["objective"]]
    status = "stopped" if stop.is_set() else record["status"] if record else "inconclusive"
    return {"status": status}


def _method(name: str, problem: dict, deadline_ms: int, timeout_ms: int, scratch: str, channel, seed: int,
            best, stop) -> None:
    """One method in its own worker process and session (`race_worker` calls it there; tests also call it directly).
    Writes frames [kind, method, payload, monotonic time] to `channel`, its own pipe: ("program", name, [code hex,
    cost]) once its session has recorded a check of a program as equivalent, ("example", name, state) for each checker
    counterexample, ("record", name, record) for each realize or state-search record, then ("done", name, summary)
    exactly once, also when `stop` was set (status "stopped"). The race keeps examples only with `share_examples`."""
    report = lambda kind, payload: _send(channel.fileno(), [kind, name, payload, time.monotonic()])

    def checked(code, verification):
        if verification["status"] == "equivalent":
            report("program", (code.hex(), verification["cost"]))
        elif verification["status"] == "counterexample":
            report("example", realize._example_json(session._witness(problem, verification)))
        if stop.is_set():
            raise _Stopped
    session.CHECKED = checked
    try:
        directory = Path(scratch) / name
        options = Path(scratch) / "race.json"  # absent when a test calls a method directly
        shared = json.loads(options.read_text()).get("share_examples") if options.exists() else False
        examples = _owner(directory) / "examples.json" if shared else None
        (Path(scratch) / f"{name}.json").write_bytes(canonical(problem))
        session.open_session(Path(scratch) / f"{name}.json", directory, examples_from=examples)
        if name == "realize":
            report("done", _realize(problem, deadline_ms, timeout_ms, directory, report, best, stop, examples))
            return
        if name == "statesearch":
            report("done", _statesearch(problem, deadline_ms, timeout_ms, directory, report, best, stop, examples))
            return
        budget = sys.maxsize  # the deadline bounds the searches, not a candidate or check count
        result = (session.search(directory, budget, budget, deadline_ms, timeout_ms) if name == "search"
                  else stochastic.stochastic(directory, deadline_ms, timeout_ms, seed=seed))
        cost, _, _ = _best(directory)
        report("done", {"status": result["status"], "stop_reason": result.get("stop_reason"),
                        "complete": result.get("complete", False), "cost": cost})
    except _Stopped:
        report("done", {"status": "stopped"})
    except Exception as error:  # a method failing is an outcome, never a verdict
        report("done", {"status": "error", "reason": f"{type(error).__name__}: {error}"[:COSTS["REPORT_CHARS"]]})
    finally:
        session.CHECKED = None


def _covered(problem: dict, records: list, cost: dict) -> bool:
    """Whether the realize records show that nothing cheaper than `cost` exists (see the module docstring)."""
    return realize.covered(problem, records, cost[problem["objective"]])


def portfolio(directory: Path, deadline_ms: int, timeout_ms: int =COSTS["SOLVER_MS"], directories=(), seed: int = 0,
              stop_at_proof: bool = True, share_examples: bool = False, rewrite: bool = False) -> dict:
    """Run the index and the race on the session at `directory`, with a race deadline of `deadline_ms` (index lookup,
    preparation and cleanup can overrun it, so it is not a wall-time bound); `directories` are kernel libraries,
    `seed` the stochastic chain's seed. With `stop_at_proof` false the methods run to the deadline even
    after a proof (for measurements).

    Two policies whose benefit is not established are off unless asked for. `share_examples` keeps the checker's
    counterexamples in the session's `examples.json` and starts the workers from them; in one registered measurement
    it slowed the state search. `rewrite` first tries checked rewrites on the incumbent; it is unmeasured on real
    problems. Neither can stand in for a check."""
    positive(deadline_ms, "deadline")
    positive(timeout_ms, "solver timeout")
    began = time.monotonic()
    left_ms = lambda: max(1, int(deadline_ms - (time.monotonic() - began) * 1000))
    now = lambda: round(time.monotonic() - began, 2)  # the race's own clock
    stages, improvements, found, records, states, outcomes, checked = [], [], [], [], [], {}, {}
    proof, proof_seconds = None, None
    with session._locked(directory):
        problem, _, _ = session._load(directory)
    records.extend(realize.frontier(directory / "exclusions.json"))

    shared = None  # the workers' copy of the best cost under the objective (`SharedWord`), once the race starts
    contradicted = []

    def best_now(method):
        """This session's best; an improvement is recorded with the race's time and the method that caused it."""
        cost, code_hex, source = _best(directory)
        if cost is not None and (not improvements or improvements[-1]["cost"] != cost):
            improvements.append({"seconds": now(), "cost": cost, "from": source, "method": method})
            if shared is not None:
                shared.value = cost[problem["objective"]]
        return cost, code_hex

    best_now("session")  # an incumbent the session already holds bounds realize from the start

    if directories:
        t0 = time.monotonic()
        lookup = index.lookup(problem, directories, timeout_ms)
        submitted = [hit["name"] for hit in lookup["hits"] if hit["in_palette"] and
                     _submit(directory, hit["code_hex"], "component-index/1", f"library kernel {hit['name']}",
                             timeout_ms)["status"] == "equivalent"]
        best_now("index")
        stages.append({"stage": "index", "status": lookup["status"], "hits": [h["name"] for h in lookup["hits"]],
                       "submitted": submitted, "seconds": round(time.monotonic() - t0, 2)})

    if rewrite and improvements and (time.monotonic() - began) * 1000 < deadline_ms:  # an incumbent to rewrite
        from . import rewrites
        rewritten = rewrites.improve(directory, directories, timeout_ms=timeout_ms,
                                     deadline_ms=min(COSTS["REWRITE_MS"], left_ms()))
        best_now("rewrite")
        stages.append(dict(rewritten, stage="rewrite"))
    end = time.monotonic() + left_ms() / 1000  # the race's deadline

    def handle(kind, method, payload, at):
        nonlocal proof, proof_seconds
        reported = round(at - began, 2)  # the worker's clock when it sent the report
        if kind == "program":
            code_hex, cost = payload
            if code_hex not in checked:  # each distinct program is checked here once, and only before the deadline
                if time.monotonic() >= end:
                    checked[code_hex] = "unchecked: after the deadline"
                elif proof is not None and stop_at_proof:  # the race is ending: the proof's program stays the best
                    checked[code_hex] = "unchecked: after the proof"
                else:
                    try:
                        checked[code_hex] = _submit(directory, code_hex, f"portfolio-{method}/1",
                                                    f"found by {method}", timeout_ms)["status"]
                    except (OSError, ValueError) as error:  # the session refuses it, e.g. its budget is spent
                        checked[code_hex] = f"refused: {error}"[:COSTS["NOTE_CHARS"]]
            found.append({"seconds": now(), "reported_seconds": reported, "method": method, "cost": cost,
                          "here": checked[code_hex]})
        elif kind == "record":
            (states if payload.get("schema") == statesearch.SCHEMA else records).append(payload)
        elif kind == "example":
            if share_examples:
                session.remember_example(directory / "examples.json", problem, payload)
        elif kind == "done":
            outcomes[method] = dict(payload, seconds=now(), reported_seconds=reported)
        else:
            raise ValueError(f"unknown worker report {kind!r}")
        cost, code_hex = best_now(method)
        if proof is not None and cost is not None \
                and cost[problem["objective"]] < proof["best"]["cost"][problem["objective"]]:
            # A checked program cheaper than the proof allows: never expected, so the proof is withdrawn, not kept.
            contradicted.append({"proof": proof, "cheaper": {"code_hex": code_hex, "cost": cost}, "seconds": now()})
            proof, proof_seconds = None, None
            return
        if proof is not None or cost is None:
            return
        search = outcomes.get("search", {})
        if search.get("complete") and search.get("cost") == cost:
            proof = {"kind": "search", "best": {"code_hex": code_hex, "cost": cost}, "summary": search}
        elif _covered(problem, records, cost):
            proof = {"kind": "realize", "best": {"code_hex": code_hex, "cost": cost}, "records": list(records)}
        else:
            exhausted = next((r for r in states if r.get("status") == "unrealizable"
                              and r.get("bound") == cost[problem["objective"]]), None)
            if exhausted is not None:
                proof = {"kind": "state", "best": {"code_hex": code_hex, "cost": cost}, "record": exhausted}
        if proof is not None:
            proof_seconds = now()

    with tempfile.TemporaryDirectory(prefix="zeno-portfolio-") as scratch:
        scratch = Path(scratch)
        (scratch / "problem.json").write_bytes(canonical(problem))
        (scratch / "race.json").write_text(json.dumps({"share_examples": share_examples}))
        shared, stop = SharedWord(scratch / "best", -1), StopFile(scratch / "stop")
        if improvements:
            shared.value = improvements[-1]["cost"][problem["objective"]]
        # Only realize writes the persistent frontier, before reporting a leaf; even an interrupted report leaves
        # that leaf available for a later invocation. The other workers do not write this file.
        session._json(scratch / "owner.json", {"session": str(directory.resolve())})
        processes, readers, selector = {}, {}, selectors.DefaultSelector()

        def pump(seconds):
            """Handle every complete report that arrives within `seconds`; never blocks on a partial one."""
            for key, _ in selector.select(timeout=max(0.0, seconds)):
                reader = readers[key.data]
                for frame in reader.read():
                    handle(*frame)
                if reader.closed:
                    selector.unregister(key.fd)

        # A worker is accounted for once it has reported done, or once its pipe is closed (it exited or never started).
        accounted = lambda: all(name in outcomes or name not in readers or readers[name].closed for name in METHODS)

        def receive(until):
            while not accounted() and time.monotonic() < until:
                if proof and stop_at_proof and not stop.is_set():
                    break
                pump(min(WAIT_SECONDS, until - time.monotonic()))
        terminated, unreaped = [], []
        try:
            for name in METHODS:
                processes[name] = _start(name, scratch, left_ms(), timeout_ms, seed)
                readers[name] = _Reader(processes[name].stdout)  # the worker holds the write end
                selector.register(processes[name].stdout.fileno(), selectors.EVENT_READ, name)
            receive(end)
        finally:
            # Ask the workers to stop at their next check and give them one check's solver time to report and exit.
            # A worker still running then gets SIGTERM to its process group, then SIGKILL; finally every group gets
            # SIGKILL (a process that left its group is not reached). Reading stays safe, because a partial report is
            # buffered, never waited for, and nothing a worker holds is waited on.
            try:
                stop.set()  # inside the guard: an I/O error writing the stop file must not skip termination
                receive(time.monotonic() + timeout_ms / 1000)
            finally:  # stopping and closing run even if handling a report failed; that failure is raised after
                try:
                    for name, process in processes.items():
                        if name in outcomes:  # its last report is in: it is exiting
                            _wait_exit(process, timeout_ms / 1000)
                        if not _exited(process):
                            terminated.append(name)
                            _signal_group(process, signal.SIGTERM)
                            _wait_exit(process, timeout_ms / 1000)
                        if not _exited(process):
                            _signal_group(process, signal.SIGKILL)
                            _wait_exit(process, REAP_SECONDS)
                        if not _exited(process):
                            unreaped.append(name)
                    drained = time.monotonic() + DRAIN_SECONDS
                    while not all(reader.closed for name, reader in readers.items() if name not in unreaped) \
                            and time.monotonic() < drained:
                        pump(drained - time.monotonic())
                finally:
                    try:
                        selector.close()
                    finally:
                        _finalize(processes, unreaped)  # the one finalization rule, on every path
    interrupted = [name for name in METHODS if name in readers and readers[name].interrupted]
    # Reports are complete only if every expected worker reported done; a worker that died or was terminated first
    # may have lost its last reports.
    truncated = [name for name in METHODS if name not in outcomes]
    stages.append({"stage": "race", "outcomes": outcomes, "truncated": truncated, "terminated": terminated,
                   "interrupted": interrupted, "unreaped": unreaped, "contradicted": contradicted})
    cost, _, source = _best(directory)
    return {"status": "checked-candidate" if cost else "no-checked-candidate", "best_cost": cost,
            "best_from": source, "nothing_cheaper": proof is not None, "proof": proof, "proof_seconds": proof_seconds,
            "events": improvements, "found": found, "realize_records": records, "state_records": states,
            "stages": stages,
            "reports": "complete" if not truncated else "truncated",
            "seconds": round(time.monotonic() - began, 2),
            "scope": "best_cost is the session's best checked candidate; nothing_cheaper holds within the palette and "
                     "length bound, by the proof kept in `proof` (replay with replay_proof)",
            "authority": "none"}


def replay_proof(problem: dict, proof: dict, timeout_ms: int =COSTS["REPLAY_SOLVER_MS"], deadline_ms: int | None = None) -> dict:
    """Re-establish a portfolio proof. Its program must recheck equivalent at its cost, and
    - realize: every record replays (one that skipped lengths as partial; each query gets at least the record's own
      `solver_ms`) and together they show nothing cheaper (`_covered`);
    - search: a new session holding the program, searched again within `deadline_ms`, is complete at the same cost;
    - state: the state-search record is at exactly the program's cost and explores again within `deadline_ms` to the
      same layers (`statesearch.replay`).
    The outcome follows `realize.outcome`: an established failure wins over anything unsettled (a check or query that
    ran out of time, or a search or state proof without `deadline_ms`), which wins over replayed."""
    problem = session._validated(problem)
    failures, unsettled = [], []
    result = lambda: {"status": realize.outcome(failures, unsettled), "failures": failures, "unsettled": unsettled,
                      "authority": "none"}
    best = proof.get("best") if isinstance(proof, dict) else None
    cost = best.get("cost") if isinstance(best, dict) else None
    try:
        code = bytes.fromhex(best["code_hex"]) if realize.canonical_hex(best.get("code_hex")) else None
    except (AttributeError, TypeError, ValueError):
        code = None
    kind = proof.get("kind") if isinstance(proof, dict) else None
    if code is None or not isinstance(cost, dict) or set(cost) != {"bytes", "instructions"} \
            or not all(type(v) is int for v in cost.values()) or kind not in ("realize", "search", "state"):
        failures.append("the proof is malformed (kind, canonical lowercase code hex and integer cost are required)")
        return result()
    verdict = session._checker(problem).check(problem, code, timeout_ms)
    # The decoded cost is established even when the solver did not answer, so a mismatch fails first.
    if verdict.get("cost") is not None and verdict["cost"] != cost:
        failures.append("the program's decoded cost is not the proof's")
    elif verdict["status"] == "inconclusive":
        unsettled.append("the program's recheck was inconclusive")
    elif verdict["status"] != "equivalent":
        failures.append("the program does not recheck equivalent")
    if kind == "realize":
        records = proof.get("records")
        if not isinstance(records, list):
            failures.append("no realize records")
            return result()
        for k, record in enumerate(records):
            own = record.get("solver_ms") if isinstance(record, dict) else None
            given = max(timeout_ms, own) if type(own) is int else timeout_ms  # a bad value fails in replay
            replayed = realize.replay(problem, record, given, partial=True)
            failures += [f"record {k}: {reason}" for reason in replayed["failures"]]
            unsettled += [f"record {k}: {reason}" for reason in replayed.get("unsettled", [])]
        if not _covered(problem, records, cost):  # empty only where nothing is cheaper anyway: zero instructions
            failures.append("the records do not cover every cheaper length")
    elif kind == "state":  # an exhausted state quotient at exactly the proof's cost bound
        record = proof.get("record")
        invalid = statesearch.validate(problem, record)  # decidable without exploring, so checked first
        if invalid:
            failures += invalid
        elif record["bound"] != cost[problem["objective"]]:
            failures.append("the state-search record is not at the proof's cost bound")
        elif deadline_ms is None:
            unsettled.append("a state-search proof replays by exploring again, which needs a deadline")
        else:
            replayed = statesearch.replay(problem, record, deadline_ms)
            failures += replayed["failures"]
            unsettled += replayed["unsettled"]
    else:  # search
        summary = proof.get("summary")
        if not isinstance(summary, dict) or summary.get("complete") is not True or summary.get("cost") != cost:
            failures.append("the search proof's summary does not claim a complete search at the proof's cost")
        elif deadline_ms is None:
            unsettled.append("a search proof replays by searching again, which needs a deadline")
        elif not failures:
            with tempfile.TemporaryDirectory(prefix="zeno-replay-") as scratch:
                path = Path(scratch) / "problem.json"
                path.write_bytes(canonical(problem))
                session.open_session(path, Path(scratch) / "s")
                _submit(Path(scratch) / "s", best["code_hex"], "replay/1", "the proof's program", timeout_ms)
                again = session.search(Path(scratch) / "s", sys.maxsize, sys.maxsize, deadline_ms, timeout_ms)
            found = again.get("cost")
            if isinstance(found, dict) and found.get(problem["objective"], cost[problem["objective"]]) \
                    < cost[problem["objective"]]:
                failures.append("the search again checks a program cheaper than the proof's")  # refuted outright
            elif again.get("complete") and again.get("cost") == cost:
                pass
            elif again.get("stop_reason") == "grammar-exhausted" and not again.get("unresolved_checks") \
                    and again.get("status") == "checked-candidate":
                failures.append("the search again exhausts the palette at a different cost")
            else:
                unsettled.append("the search again did not finish, or had inconclusive checks")
    return result()
