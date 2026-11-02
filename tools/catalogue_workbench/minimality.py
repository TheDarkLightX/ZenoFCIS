"""Library minimality: does any program below a library kernel's recorded cost exist in a palette?

For each register kernel in `test-data/machine-code/kernels/` and each palette of its target and input/output shape,
the machine-code tool's own `realize` command decides, length by length, whether an admitted program whose cost on
the kernel's objective is below the kernel's recorded cost exists in that palette. The palettes are the family
palettes of `test-data/machine-code/palettes/` and, as one more palette named `kernel-grammar`, the kernel's own
grammar. A family-palette query keeps the library problem's specification, length bound and objective and replaces
its grammar by the palette, as `palettes.py measure` does.

    python3 -B tools/catalogue_workbench/minimality.py plan [--kernel NAME]... [--palette NAME]...
    python3 -B tools/catalogue_workbench/minimality.py run --out DIR [--kernel NAME]... [--palette NAME]...
        [--jobs N] [--deadline-ms MS] [--solver-ms MS] [--workers W] [--groups G] [--split-ms MS] [--rules]
        [--budget-s S] [--replay-solver-ms MS] [--lengths library|cost-closed] [--cvc5 PATH] [--native]
    python3 -B tools/catalogue_workbench/minimality.py verify --run DIR --out FILE [--solver-ms MS] [--memory-gib G]
    python3 -B tools/catalogue_workbench/minimality.py summarize --run DIR

Every query writes its own directory `DIR/queries/KERNEL/PALETTE/` and nothing is ever overwritten: the problem,
realize's record, the replay answer, the library-route recheck of a candidate and the driver's outcome. Each outcome
keeps realize's status as realize reported it and derives one result:

- `no-program-below`: realize reported every asked length unrealizable, and `realize --replay` rebuilt and
  re-solved the record. It is stated as "no program below N <objective> in palette P under the registered model",
  with the length bound whenever that bound, not the cost, ends the lengths asked, and with the footprint rules
  whenever the queries were rule-constrained (`--rules`), since the unsat then rests on those rules being exact.
  It says nothing about instructions outside the palette, other instruction sets or global optimality.
- `cheaper-kernel`: realize found bytes below the bound, the record replayed, and the candidate passed the library
  route in a scratch directory: a proposal into a fresh session, `emit`, `library add` and `library check` at the
  checked cost, then the pinned cvc5 (`second-solver`) when one is configured and the calling-convention obligations
  A-01 to A-07. The repository library is never changed; adopting a candidate stays a reviewed step.
- `unknown`: realize was inconclusive, its process ran out of time or it failed. Never a claim.
- `unreplayed`: realize answered, but the replay did not decide (solver `unknown`, a timeout, or a record larger
  than the replay command reads). No claim.
- `replay-failed`, `recheck-failed`: the answer did not survive its replay or the library route. No claim; a defect
  to investigate.
- `refused`: the tool refused the query. `not-run`: the global budget was spent before the query started.

`run` exits 0 when every query is a claim, 2 when some are not, 1 on any defect or driver error, and 65 for a
refused request (nothing is written then). `verify` rebuilds each answered or claimed query from the library and
the run's settings, checks that the problem, record, outcome and summary state that query, and replays the record
again, by default with the run's replay solver limit and address-space limit; it exits 0 only when every such row
holds. `summarize` writes the summary of a run that stopped before writing one. Relative paths are taken from the
caller's directory.

The tool runs in child processes from the repository root, each in its own process group (killed whole on a
timeout) under an address-space limit. Niceness and processor affinity are inherited from the caller.
"""
from __future__ import annotations

import argparse
import concurrent.futures
import datetime
import hashlib
import importlib.util
import json
import os
import re
import signal
import subprocess
import sys
import threading
import time
from dataclasses import dataclass
from pathlib import Path

try:  # a direct script run and the unittest discovery both put this directory on sys.path
    import palettes
except ImportError:  # pragma: no cover - any other loader
    _spec = importlib.util.spec_from_file_location("zeno_minimality_palettes", Path(__file__).with_name("palettes.py"))
    palettes = importlib.util.module_from_spec(_spec)
    _spec.loader.exec_module(palettes)

ROOT = palettes.ROOT
KERNELS = palettes.KERNELS
PALETTES = ROOT / "test-data" / "machine-code" / "palettes"
KERNEL_GRAMMAR = "kernel-grammar"
QUERY_SCHEMA = "zeno-fcis/machine-minimality-query/1"
RUN_SCHEMA = "zeno-fcis/machine-minimality-run/1"
SUMMARY_SCHEMA = "zeno-fcis/machine-minimality-summary/1"
VERIFY_SCHEMA = "zeno-fcis/machine-minimality-verify/1"
RESULTS = ("no-program-below", "cheaper-kernel", "unknown", "unreplayed", "replay-failed", "recheck-failed",
           "refused", "not-run")
CLAIMS = ("no-program-below", "cheaper-kernel")
DEFECTS = ("replay-failed", "recheck-failed")
REALIZE_EXITS = {"unrealizable": 0, "realizable": 0, "inconclusive": 2, "refused": 65}
_MODEL = palettes._machine("model")  # the machine-code tool's own limits
MAX_LENGTH = _MODEL.MAX_SEARCH_INSTRUCTIONS  # realize's search limit, equal to the profiles 1-3 body limit
# The library route's candidate and emit steps (emit rechecks through resume) take at most this many milliseconds per
# check; library add replays through replay, which allows more. One solver limit serves all three steps.
RECHECK_MS = min(_MODEL.SOLVER_MS_CEILINGS[command] for command in ("candidate", "resume", "replay"))
PROCESS_MARGIN_S = 120  # query building and process start-up beyond realize's own deadline
MIN_START_S = 1.0  # a query is started only with at least this much of the global budget left
# solver_ms and split_ms go to realize; replay_solver_ms to realize --replay and library check, whose rechecks the
# independent checkers bound.
_CEILINGS = _MODEL.SOLVER_MS_CEILINGS
LIMITS = {"jobs": (1, 64), "deadline_ms": (1, 3_600_000), "solver_ms": (1, _CEILINGS["realize"]), "workers": (1, 4),
          "groups": (1, 32), "split_ms": (1, _CEILINGS["realize --split-ms"]), "max_rounds": (1, 1024),
          "budget_s": (1, 604_800), "replay_solver_ms": (1, _CEILINGS["check"]), "memory_gib": (1, 256)}
SCOPE = ("Each row asks whether a program whose cost on the kernel's objective is below the library kernel's "
         "recorded cost exists in one palette, within the query's instruction bound, under the registered ISA model. "
         "A 'no program below' statement rests on a realize record whose every asked length is unsat and which "
         "replayed. It says nothing about instructions outside the palette, about longer programs where an "
         "instruction bound is stated, or about other instruction sets, and it is not global optimality; a program "
         "with the same cost on the objective and a lower cost on the other measure is not asked about. 'Unknown', "
         "'unreplayed' and 'not run' are never claims. A cheaper kernel is a candidate rechecked through the library "
         "route in a scratch directory, not an adopted library entry. The palette `kernel-grammar` is the "
         "kernel's own problem grammar; for a kernel whose grammar is exactly its own instructions it asks only "
         "about subsets and orders of them.")
RULES_CLAUSE = (", with rule-constrained queries (rests on the exactness of the exact-footprint/2 duplicate, order "
                "and dead rules)")
_NAME = re.compile(r"[a-z0-9][a-z0-9-]{0,63}")
_LAUNCH = ("import os, resource, sys; limit = int(sys.argv[1]); "
           "resource.setrlimit(resource.RLIMIT_AS, (limit, limit)); "
           "os.execv(sys.executable, [sys.executable, *sys.argv[2:]])")
_ABI = """
import json, sys, tempfile
from pathlib import Path
from tools.machine_qualification import abi
entry = json.loads(Path(sys.argv[1]).read_text(encoding="ascii"))
problem, code = entry["problem"], bytes.fromhex(entry["code_hex"])
answer = abi.obligations(problem, code)
if sys.argv[2] == "native":
    with tempfile.TemporaryDirectory(prefix="zeno-minimality-native-") as folder:
        answer["native"] = abi.native(problem, code, Path(folder) / "work", 512)
print(json.dumps(answer, sort_keys=True))
"""
_TOOL = ("-B", "-m", "tools.machine_code.run")
_PRINT = threading.Lock()


class MinimalityRefused(ValueError):
    """A request that is refused with a stated reason; nothing is run or written."""


def _require(condition: bool, reason: str):
    if not condition:
        raise MinimalityRefused(reason)


@dataclass(frozen=True)
class Query:
    """One question: is there a program below `bound` on `objective` in this palette, for this kernel's problem?"""
    kernel: str
    palette: str
    kind: str  # "family" or "kernel-grammar"
    problem: dict
    bound: int
    objective: str
    library_cost: dict
    library_max_instructions: int
    length_bound_limits_claim: bool

    def row(self) -> dict:
        return {"kernel": self.kernel, "palette": self.palette, "palette_kind": self.kind,
                "target": self.problem["target"], "objective": self.objective, "bound": self.bound,
                "library_cost": self.library_cost, "library_max_instructions": self.library_max_instructions,
                "max_instructions": self.problem["max_instructions"], "forms": len(self.problem["grammar"]),
                "length_bound_limits_claim": self.length_bound_limits_claim}


def _write(path: Path, value) -> None:
    """Exclusive create: an existing file is never replaced."""
    with Path(path).open("xb") as stream:
        stream.write(palettes.canonical(value) + b"\n")


def _read(path: Path, limit: int = 64 << 20):
    path = Path(path)
    _require(not path.is_symlink() and path.is_file() and path.stat().st_size <= limit,
             f"{path.name}: expected a regular non-symlink file of at most {limit} bytes")
    return json.loads(path.read_text(encoding="ascii"), object_pairs_hook=palettes._pairs,
                      parse_constant=palettes._bad_constant)


def _lengths(problem: dict, bound: int) -> tuple:
    """(asked, excluded by cost, empty), by the realize module's own arithmetic."""
    return palettes._machine("realize")._lengths(problem, bound)


def cost_closed(problem: dict, bound: int) -> bool:
    """True when the cost bound, not the instruction bound, ends the lengths asked: one more instruction can no
    longer cost less than `bound` (or has no candidate), so neither can any longer program."""
    longer = dict(problem, max_instructions=problem["max_instructions"] + 1)
    _, excluded, empty = _lengths(longer, bound)
    return longer["max_instructions"] in excluded or longer["max_instructions"] in empty


def _length_bound(problem: dict, bound: int, mode: str) -> tuple:
    """(problem, closed). `library` keeps the library's instruction bound; `cost-closed` raises it, up to the
    validator's 16, to the least bound past which the cost bound excludes every length."""
    if mode == "cost-closed":
        for length in range(problem["max_instructions"], MAX_LENGTH + 1):
            candidate = dict(problem, max_instructions=length)
            if cost_closed(candidate, bound):
                return candidate, True
        problem = dict(problem, max_instructions=max(problem["max_instructions"], MAX_LENGTH))
    return problem, cost_closed(problem, bound)


def plan(kernels: Path = KERNELS, palette_dir: Path = PALETTES, kernel_names=None, palette_names=None,
         lengths: str = "library") -> list:
    """Every query for the register kernels and palettes the filters select, sorted by kernel then palette."""
    _require(lengths in ("library", "cost-closed"), "lengths must be library or cost-closed")
    known = palettes.library(kernels)
    register = {name: kernel for name, kernel in known.items()
                if kernel["target"] in palettes.PROFILE1 + palettes.PROFILE2}
    family = palettes.load(palette_dir)
    _require(KERNEL_GRAMMAR not in family, f"a family palette may not be named {KERNEL_GRAMMAR}")
    shaped = {}
    for name, entry in family.items():
        draft = {key: value for key, value in entry.items() if key != "measured"}
        palettes.validate(draft, kernels, draft=True)
        shaped[name] = set(palettes.shaped_problems(entry, kernels))
    for name in kernel_names or ():
        _require(name in register, f"--kernel {name}: no register kernel of that name in the library")
    for name in palette_names or ():
        _require(name == KERNEL_GRAMMAR or name in family, f"--palette {name}: no such palette")
    queries = []
    for kernel_name in sorted(register):
        if kernel_names and kernel_name not in kernel_names:
            continue
        kernel = register[kernel_name]
        choices = [(KERNEL_GRAMMAR, KERNEL_GRAMMAR, kernel["problem"]["grammar"])]
        choices += [(name, "family", family[name]["forms"]) for name in sorted(family) if kernel_name in shaped[name]]
        for palette_name, kind, forms in choices:
            if palette_names and palette_name not in palette_names:
                continue
            bound = kernel["cost"][kernel["objective"]]
            problem, closed = _length_bound(dict(kernel["problem"], grammar=forms), bound, lengths)
            queries.append(Query(kernel_name, palette_name, kind, problem, bound, kernel["objective"],
                                 kernel["cost"], kernel["problem"]["max_instructions"], not closed))
    _require(queries, "the filters select no query")
    return queries


def settings(args) -> dict:
    """The validated run settings; raises MinimalityRefused before anything is written."""
    values = {key: getattr(args, key) for key in LIMITS}
    if values["replay_solver_ms"] is None:
        values["replay_solver_ms"] = values["solver_ms"]
    for key, (low, high) in LIMITS.items():
        value = values[key]
        if value is None and key == "split_ms":
            continue
        _require(type(value) is int and low <= value <= high, f"--{key.replace('_', '-')} must be {low}..{high}")
    partitioned = values["groups"] > 1 or values["split_ms"] is not None
    processes = values["jobs"] * (values["workers"] if partitioned else 1)
    available = len(os.sched_getaffinity(0)) if hasattr(os, "sched_getaffinity") else os.cpu_count() or 1
    _require(processes <= available, f"--jobs times --workers asks for {processes} solver processes; "
                                     f"this process may use {available} processors")
    cvc5 = args.cvc5 if args.cvc5 is not None else os.environ.get("ZENO_FCIS_CVC5") or None
    if cvc5 is not None:
        _require(Path(cvc5).is_file(), "the cvc5 path (--cvc5 or ZENO_FCIS_CVC5) names no file")
    values.update(lengths=args.lengths, rules=bool(args.rules),
                  cvc5=None if cvc5 is None else str(Path(cvc5).resolve()),
                  native=bool(args.native))
    return values


def _kill(child) -> None:
    try:
        os.killpg(child.pid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError):
        pass


def _process(argv: list, timeout: float, memory_gib: int) -> tuple:
    """(exit status or None on a timeout, parsed JSON object or None, wall seconds, stderr tail) for one child
    Python started from the repository root in its own process group, under an address-space limit."""
    command = [sys.executable, "-B", "-c", _LAUNCH, str(memory_gib << 30), *[str(item) for item in argv]]
    began = time.monotonic()
    child = subprocess.Popen(command, cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                             start_new_session=True)
    try:
        out, err = child.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        _kill(child)
        _, err = child.communicate()
        return None, None, time.monotonic() - began, (err or "")[-2000:]
    finally:
        _kill(child)  # no worker process outlives its command
    try:
        parsed = json.loads(out) if out.strip() else None
    except json.JSONDecodeError:
        parsed = None
    return child.returncode, parsed if type(parsed) is dict else None, time.monotonic() - began, (err or "")[-2000:]


def _length_rows(record: dict) -> dict:
    entries = record.get("lengths", [])
    pick = lambda status: [e.get("length") for e in entries if e.get("status") == status]
    return {"unsat": pick("unrealizable"), "inconclusive": pick("inconclusive"), "realizable": pick("realizable"),
            "excluded_by_cost": record.get("excluded_by_cost"),
            "excluded_by_empty_palette": record.get("excluded_by_empty_palette")}


def realize_answer(status, parsed, record_path: Path, stderr: str = "") -> dict:
    """realize's answer exactly as it reported it: its status, exit and per-length statuses; any disagreement between
    exit status, printed answer and written record is a tool error, and a timeout is a process timeout."""
    if status is None:
        return {"status": "process-timeout", "exit": None}
    if parsed is None or parsed.get("status") not in REALIZE_EXITS:
        return {"status": "tool-error", "exit": status, "reason": "no realize answer on stdout",
                "stderr": stderr[-500:]}
    reported = parsed["status"]
    if REALIZE_EXITS[reported] != status:
        return {"status": "tool-error", "exit": status, "reported": reported,
                "reason": "exit status disagrees with the reported status"}
    answer = {"status": reported, "exit": status}
    if reported == "refused":
        answer["reason"] = str(parsed.get("reason", ""))[:500]
        return answer
    try:
        record = _read(record_path)
    except (MinimalityRefused, ValueError, OSError) as error:
        return {"status": "tool-error", "exit": status, "reported": reported, "reason": f"record unreadable: {error}"}
    if record != parsed:
        return {"status": "tool-error", "exit": status, "reported": reported,
                "reason": "the written record differs from the printed answer"}
    answer.update(lengths=_length_rows(record), elapsed_seconds=record.get("elapsed_seconds"),
                  z3_version=record.get("z3_version"), record_bytes=Path(record_path).stat().st_size)
    if reported == "inconclusive":
        answer["reasons"] = sorted({str(r) for e in record.get("lengths", []) if e.get("status") == "inconclusive"
                                    for r in (e["reason"] if type(e.get("reason")) is list else [e.get("reason")])})
    if reported == "realizable":
        last = record["lengths"][-1]
        answer["candidate"] = {"length": last["length"], "code_hex": last["code_hex"], "forms": last["forms"],
                               "cost": last["verification"]["cost"]}
    return answer


def _replay_queries(record_path: Path) -> int:
    try:
        record = _read(record_path)
        return max(1, sum(len(e["subspaces"]) if "subspaces" in e else 1 for e in record["lengths"]
                          if e.get("status") == "unrealizable"))
    except (MinimalityRefused, ValueError, OSError, KeyError, TypeError, AttributeError):
        return 1


def replay_verdict(status, parsed) -> str:
    """`replayed`; `failed` (a failure, a refusal, a sat answer or a changed query hash); `undecided` (every
    rebuilt query matched and none was sat, but some solver answer was not unsat); `process-timeout`; `tool-error`."""
    if status is None:
        return "process-timeout"
    if parsed is None:
        return "tool-error"
    reported = parsed.get("status")
    if reported == "replayed" and status == 0:
        return "replayed"
    if reported == "refused" and status == 65:
        return "failed"
    if reported != "failed" or status != 1:
        return "tool-error"
    rows = parsed.get("replayed")
    if (not parsed.get("failures") and type(rows) is list and rows
            and all(type(r) is dict and r.get("coverage") is True and r.get("query_hash_matches") is True
                    and r.get("answer") in ("unsat", "unknown") for r in rows)
            and any(r.get("answer") == "unknown" for r in rows)):
        return "undecided"
    return "failed"


def replay(problem_path: Path, record_path: Path, solver_ms: int, memory_gib: int = 3,
           destination: Path = None) -> dict:
    """`realize --replay` on one record, with the verdict and the tool's answer; written to `destination` if given."""
    problem_path, record_path = Path(problem_path).resolve(), Path(record_path).resolve()  # the child runs in ROOT
    size = record_path.stat().st_size if record_path.is_file() else 0
    limit = palettes._machine("realize").MAX_RECORD_BYTES  # what `realize --replay` reads
    if size > limit:
        result = {"status": None, "exit": None, "verdict": "too-large", "seconds": 0.0,
                  "reason": f"the record is {size} bytes; the realize command reads at most {limit}"}
    else:
        timeout = _replay_queries(record_path) * (solver_ms / 1000 + 5) + PROCESS_MARGIN_S
        status, parsed, seconds, err = _process(
            [*_TOOL, "realize", "--problem", problem_path, "--replay", record_path, "--solver-ms", solver_ms],
            timeout, memory_gib)
        result = {"status": None if parsed is None else parsed.get("status"), "exit": status,
                  "verdict": replay_verdict(status, parsed), "seconds": round(seconds, 3)}
        if parsed is not None:
            answers = [r.get("answer") for r in parsed.get("replayed", []) if type(r) is dict]
            result.update(failures=parsed.get("failures", []) if parsed.get("status") != "refused"
                          else [str(parsed.get("reason", ""))[:500]],
                          answers={answer: answers.count(answer) for answer in sorted(set(map(str, answers)))})
        else:
            result["stderr"] = err[-500:]
    if destination is not None:
        _write(destination, result)
    return result


def _route(problem: dict, forms: list) -> str:
    """`search` when the palette holds a form the candidate does not use (search over a palette broader than the
    kernel's own instructions found it); otherwise `proposal`."""
    return "search" if len({json.dumps(f) for f in problem["grammar"]}) > len({json.dumps(problem["grammar"][i])
                                                                              for i in forms}) else "proposal"


def recheck(query: Query, candidate: dict, folder: Path, values: dict) -> dict:
    """The library route for a realize candidate, in a scratch directory: session proposal, emit, library add and
    library check at the checked cost; then cvc5 (when configured) and the calling-convention obligations."""
    folder = Path(folder).resolve()  # every step runs in a child started from ROOT
    folder.mkdir()
    problem_path = folder.parent / "problem.json"
    session, artifact, library = folder / "session", folder / "artifact", folder / "library"
    library.mkdir()
    ms, memory = min(values["replay_solver_ms"], RECHECK_MS), values["memory_gib"]
    route = _route(query.problem, candidate["forms"])
    summary = f"Below {query.kernel} ({query.bound} {query.objective}) by realize over {query.palette}."[:200]
    _write(folder / "proposal.json", {"schema": "zeno-fcis/machine-proposal/1", "code_hex": candidate["code_hex"],
                                      "provenance": {"kind": "local-search", "name": "realize",
                                                     "note": f"realize below {query.bound} {query.objective} "
                                                             f"in palette {query.palette}"}})
    steps = []

    def step(name: str, argv: list, wanted: str, timeout: float = 900):
        status, parsed, seconds, err = _process(argv, timeout, memory)
        reported = (parsed or {}).get("status") or ("process-timeout" if status is None else "tool-error")
        _write(folder / f"{name}.json", {"exit": status, "answer": parsed, "stderr": "" if parsed else err[-500:]})
        steps.append({"step": name, "status": reported, "exit": status, "seconds": round(seconds, 3)})
        return parsed if reported == wanted else None

    tool = list(_TOOL)
    passed = (step("open", tool + ["open", "--problem", problem_path, "--session", session], "opened")
              and step("candidate", tool + ["candidate", "--session", session, "--proposal", folder / "proposal.json",
                                            "--solver-ms", ms], "equivalent")
              and step("emit", tool + ["emit", "--session", session, "--out", artifact, "--solver-ms", ms], "emitted")
              and step("add", tool + ["library", "add", "--artifact", artifact, "--dir", library, "--name",
                                      query.kernel, "--summary", summary, "--route", route, "--solver-ms", ms],
                       "added"))
    result = {"status": "failed", "route": route, "code_hex": candidate["code_hex"], "cost": None,
              "second_solver": "not-run", "calling_convention": "not-run", "native": "not-run", "steps": steps}
    if not passed:
        return result
    checked = step("check", tool + ["library", "check", "--dir", library, "--solver-ms", values["replay_solver_ms"]],
                   "checked")
    rows = (checked or {}).get("kernels") or []
    if not (checked and len(rows) == 1 and rows[0].get("status") == "equivalent"):
        return result
    cost = rows[0]["cost"]
    result["cost"] = cost
    below = cost[query.objective] < query.bound and cost == candidate["cost"]
    gates = True
    if values["cvc5"] is not None:
        confirmed = step("second-solver", tool + ["second-solver", "--dir", library, "--cvc5", values["cvc5"],
                                                  "--solver-ms", 10_000], "confirmed")
        result["second_solver"] = "confirmed" if confirmed else steps[-1]["status"]
        gates = gates and confirmed is not None
    native = values["native"] and query.problem["target"].startswith("x86_64")
    abi = step("abi", ["-B", "-c", _ABI, library / f"{query.kernel}.json", "native" if native else "obligations"],
               "qualified")
    result["calling_convention"] = "qualified" if abi else steps[-1]["status"]
    gates = gates and abi is not None
    if native:
        run = (abi or {}).get("native") or {}
        result["native"] = run.get("status", "not-run")
        gates = gates and result["native"] == "conforms"
    result["status"] = "checked" if below and gates else "failed"
    return result


def result_of(outcome: dict) -> str:
    """The one result an outcome supports (see the module documentation)."""
    realize = outcome["realize"]["status"]
    if realize == "not-run":
        return "not-run"
    if realize == "refused":
        return "refused"
    if realize not in ("unrealizable", "realizable"):
        return "unknown"
    verdict = (outcome.get("replay") or {}).get("verdict")
    if verdict == "failed":
        return "replay-failed"
    if verdict != "replayed":
        return "unreplayed"
    if realize == "unrealizable":
        return "no-program-below"
    return "cheaper-kernel" if (outcome.get("recheck") or {}).get("status") == "checked" else "recheck-failed"


def _spans(values: list) -> str:
    values, parts, start = sorted(values), [], None
    for index, value in enumerate(values):
        if start is None:
            start = value
        if index + 1 == len(values) or values[index + 1] != value + 1:
            parts.append(str(start) if start == value else f"{start} to {value}")
            start = None
    return ", ".join(parts) if parts else "none"


def statement(row: dict) -> str:
    """The outcome at its true strength, from the query fields and the result."""
    unit, where, result = row["objective"], f"in palette {row['palette']}", row["result"]
    within = f" of at most {row['max_instructions']} instructions" if row["length_bound_limits_claim"] else ""
    lengths = (row["realize"].get("lengths") or {})
    if result == "no-program-below":
        rules = RULES_CLAUSE if row.get("rules") else ""
        return f"no program{within} below {row['bound']} {unit} {where} under the registered model{rules}"
    if result == "cheaper-kernel":
        check = row["recheck"]
        gates = [f"second solver {check['second_solver']}", f"calling convention {check['calling_convention']}"]
        if check["native"] != "not-run":
            gates.append(f"native {check['native']}")
        return (f"a program of {check['cost']['bytes']} bytes and {check['cost']['instructions']} instructions {where} "
                f"is below the library's {row['bound']} {unit} and passed the library route ({', '.join(gates)}); "
                "a candidate, not adopted")
    if result == "not-run":
        reason = row["realize"].get("reason", "the global budget was spent before it started")
        return f"not run: {reason}; no claim"
    if result == "refused":
        return f"refused by the tool: {row['realize'].get('reason', '')}; no claim"
    if result == "unknown":
        detail = ""
        if lengths:
            detail = f"; lengths unsat: {_spans(lengths['unsat'])}, inconclusive: {_spans(lengths['inconclusive'])}"
        return f"unknown (realize {row['realize']['status']}{detail}); no claim"
    verdict = (row.get("replay") or {}).get("verdict")
    if result == "unreplayed":
        return f"realize reported {row['realize']['status']}, but its replay was {verdict}; no claim"
    if result == "replay-failed":
        return f"realize reported {row['realize']['status']}, but the record failed its replay; no claim, investigate"
    failed = [s["step"] for s in row["recheck"]["steps"] if s["status"] not in
              ("opened", "equivalent", "emitted", "added", "checked", "confirmed", "qualified")]
    return (f"realize found bytes below {row['bound']} {unit}, but they did not pass the library route "
            f"(at {', '.join(failed) or 'the cost or gate check'}); no claim, investigate")


def _progress(outcome: dict) -> None:
    with _PRINT:
        print(json.dumps({key: outcome[key] for key in ("kernel", "palette", "result", "seconds")}, sort_keys=True),
              file=sys.stderr, flush=True)


def run_query(query: Query, out: Path, values: dict, stop_at: float) -> dict:
    """Decide one query into its own new directory and return its outcome (also written as outcome.json)."""
    folder = out / "queries" / query.kernel / query.palette
    folder.mkdir(parents=True)
    _write(folder / "problem.json", query.problem)
    outcome = {"schema": QUERY_SCHEMA, **query.row(), "rules": values["rules"], "realize": None, "replay": None,
               "recheck": None, "deadline_ms": None, "seconds": 0.0, "authority": "none", "global_optimality": False}
    began = time.monotonic()
    remaining = stop_at - began
    if remaining < MIN_START_S:
        outcome["realize"] = {"status": "not-run", "reason": "the global budget was spent before the query started"}
    else:
        deadline_ms = max(1, min(values["deadline_ms"], int(remaining * 1000)))
        outcome["deadline_ms"] = deadline_ms
        argv = [*_TOOL, "realize", "--problem", folder / "problem.json", "--below", query.bound,
                "--out", folder / "realize.json", "--solver-ms", values["solver_ms"], "--max-rounds",
                values["max_rounds"], "--deadline-ms", deadline_ms, "--groups", values["groups"],
                "--workers", values["workers"]]
        if values["split_ms"] is not None:
            argv += ["--split-ms", values["split_ms"]]
        if values["rules"]:
            argv.append("--rules")
        status, parsed, _, err = _process(argv, deadline_ms / 1000 + PROCESS_MARGIN_S, values["memory_gib"])
        outcome["realize"] = realize_answer(status, parsed, folder / "realize.json", err)
        if outcome["realize"]["status"] in ("unrealizable", "realizable"):
            outcome["replay"] = replay(folder / "problem.json", folder / "realize.json", values["replay_solver_ms"],
                                       values["memory_gib"], folder / "replay.json")
        if outcome["realize"]["status"] == "realizable":
            outcome["recheck"] = recheck(query, outcome["realize"]["candidate"], folder / "recheck", values)
    outcome["seconds"] = round(time.monotonic() - began, 3)
    outcome["result"] = result_of(outcome)
    outcome["statement"] = statement(outcome)
    _write(folder / "outcome.json", outcome)
    return outcome


def _now() -> str:
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def execute(queries: list, out: Path, values: dict, progress=_progress) -> dict:
    """Run every query into the new directory `out` and write the summary; returns the summary."""
    out = Path(out).resolve()  # the children run in ROOT, so every path handed to them is absolute
    _require(not out.exists(), f"{out}: already exists; a run never overwrites")
    out.mkdir(parents=True)
    started = time.monotonic()
    _write(out / "run.json", {"schema": RUN_SCHEMA, "started": _now(), "settings": values,
                              "checker_sources_sha256": palettes.checker_sources(),
                              "queries": [{"kernel": q.kernel, "palette": q.palette} for q in queries]})
    stop_at = started + values["budget_s"]
    with concurrent.futures.ThreadPoolExecutor(max_workers=values["jobs"]) as pool:
        futures = {pool.submit(run_query, query, out, values, stop_at): query for query in queries}
        errors = []
        for future in concurrent.futures.as_completed(futures):
            try:
                outcome = future.result()
            except Exception as error:  # one failed query must not lose the others; it is reported below
                query = futures[future]
                errors.append({"kernel": query.kernel, "palette": query.palette,
                               "error": f"{type(error).__name__}: {error}"[:500]})
                continue
            if progress is not None:
                progress(outcome)
    errors.sort(key=lambda error: (error["kernel"], error["palette"]))
    return summarize(out, round(time.monotonic() - started, 3), errors)


def _outcomes(out: Path) -> tuple:
    """(run record, outcomes in planned order); a planned query without an outcome record is reported not run."""
    run = _read(Path(out) / "run.json")
    _require(run.get("schema") == RUN_SCHEMA, "run.json is not a minimality run record")
    outcomes = []
    for item in run["queries"]:
        _require(_NAME.fullmatch(item["kernel"]) is not None and _NAME.fullmatch(item["palette"]) is not None,
                 "run.json names a query outside the name pattern")
        path = Path(out) / "queries" / item["kernel"] / item["palette"] / "outcome.json"
        if path.exists():
            outcomes.append(_read(path))
        else:
            outcomes.append({"kernel": item["kernel"], "palette": item["palette"], "result": "not-run",
                             "realize": {"status": "not-run", "reason": "no outcome record: the run stopped first"},
                             "statement": "not run: no outcome record (the run stopped first); no claim"})
    return run, outcomes


def _markdown(summary: dict) -> str:
    values = summary["settings"]
    rules = "on (an unsat then also rests on the exactness of the footprint rules)" if values.get("rules") else "off"
    lines = ["# Library minimality", "", summary["scope"], "",
             f"Run started {summary['started']}, {summary['elapsed_seconds']} s. Per query: realize deadline "
             f"{values['deadline_ms']} ms, solver {values['solver_ms']} ms, {values['groups']} group(s), "
             f"{values['workers']} worker(s), split {values['split_ms'] or 'off'}, at most {values['max_rounds']} "
             f"rounds, rule-constrained queries {rules}; replay solver {values['replay_solver_ms']} ms; "
             f"instruction bounds `{values['lengths']}`; "
             f"{values['jobs']} job(s), global budget {values['budget_s']} s.", "",
             "| Result | Queries |", "| --- | --- |"]
    lines += [f"| {name} | {count} |" for name, count in summary["counts"].items() if count]
    if summary["driver_errors"]:
        lines += ["", "Driver errors (no outcome record; investigate):", ""]
        lines += [f"- {e['kernel']} / {e['palette']}: {e['error']}" for e in summary["driver_errors"]]
    lines += ["", "| Kernel | Palette | Bound | Lengths asked | realize | Replay | Result |",
              "| --- | --- | --- | --- | --- | --- | --- |"]
    for row in summary["queries"]:
        lengths = (row.get("realize") or {}).get("lengths") or {}
        asked = _spans(lengths.get("unsat", []) + lengths.get("inconclusive", []) + lengths.get("realizable", []))
        bound = f"{row['bound']} {row['objective']}" if "bound" in row else ""
        replayed = (row.get("replay") or {}).get("verdict") or ""
        lines.append(f"| {row['kernel']} | {row['palette']} | {bound} | {asked if lengths else ''} | "
                     f"{row['realize']['status']} | {replayed} | {row['statement']} |")
    return "\n".join(lines) + "\n"


def summarize(out: Path, elapsed=None, errors=()) -> dict:
    """Write summary.json and summary.md for a run directory (never overwriting) and return the summary."""
    out = Path(out)
    for name in ("summary.json", "summary.md"):
        _require(not (out / name).exists(), f"{out / name}: already exists")
    run, outcomes = _outcomes(out)
    counts = {name: sum(o["result"] == name for o in outcomes) for name in RESULTS}
    summary = {"schema": SUMMARY_SCHEMA, "started": run["started"], "finished": _now(), "elapsed_seconds": elapsed,
               "settings": run["settings"], "checker_sources_sha256": run["checker_sources_sha256"],
               "counts": counts, "claims": sum(counts[name] for name in CLAIMS),
               "defects": sum(counts[name] for name in DEFECTS) + len(errors), "driver_errors": list(errors),
               "queries": outcomes, "scope": SCOPE, "global_optimality": False, "authority": "none"}
    _write(out / "summary.json", summary)
    with (out / "summary.md").open("x", encoding="ascii") as stream:
        stream.write(_markdown(summary))
    return summary


VERIFY_CHECKS = ("problem_matches_query", "outcome_matches_query", "record_matches_outcome", "result_follows")


def _bound_evidence(outcome: dict, folder: Path, query, rules: bool) -> dict:
    """Whether the problem, record and outcome on disk state the query rebuilt from the library and the run settings:
    problem.json is that query's problem and the record binds it; the outcome carries the query's fields (bound,
    instruction bound, objective, palette, whether that bound limits the claim) and the run's rules setting; the
    record states the outcome's bound, status and rules, and a realizable record the candidate the outcome rechecked."""
    checks = dict.fromkeys(VERIFY_CHECKS[:3], False)
    if query is None:
        return checks
    try:
        record = _read(folder / "realize.json")
        checks["problem_matches_query"] = (
            _read(folder / "problem.json") == query.problem
            and record.get("problem_sha256") == hashlib.sha256(palettes.canonical(query.problem)).hexdigest())
        checks["outcome_matches_query"] = (all(outcome.get(key) == value for key, value in query.row().items())
                                           and outcome.get("rules", False) is rules)
        realize = outcome["realize"]
        same = (record.get("bound") == outcome["bound"] and record.get("status") == realize["status"]
                and ("rules" in record) is (outcome.get("rules", False) is True))
        if same and realize["status"] == "realizable":
            code = record["lengths"][-1]["code_hex"]
            same = code == realize["candidate"]["code_hex"] == (outcome.get("recheck") or {}).get("code_hex")
        checks["record_matches_outcome"] = same
    except (MinimalityRefused, ValueError, OSError, KeyError, IndexError, TypeError, AttributeError):
        pass
    return checks


def _result_follows(outcome: dict, answer: dict) -> bool:
    """A claim must follow from the fresh replay (and the recorded recheck); any other result from the outcome's
    recorded answers. Either way the recorded statement must be the one the outcome's fields give."""
    try:
        expected = result_of(dict(outcome, replay=answer)) if outcome.get("result") in CLAIMS else result_of(outcome)
        return expected == outcome["result"] and statement(outcome) == outcome["statement"]
    except (KeyError, IndexError, TypeError, AttributeError):
        return False


def verify(run_dir: Path, out_file: Path, solver_ms: int = None, memory_gib: int = None, kernels: Path = KERNELS,
           palette_dir: Path = PALETTES) -> dict:
    """Check a run's evidence against the queries it states, and replay it again.

    Every query is rebuilt from `kernels`, `palette_dir` and the run's instruction-bound setting. Each outcome whose
    realize status is unrealizable or realizable, and each outcome whose result is a claim, becomes a row; the row
    holds only if every check of `_bound_evidence` holds, the record replays again and the recorded result and
    statement follow (`_result_follows`). A claim without a decided realize answer is a failed row. When the run has
    a summary, it must list exactly the outcomes and their counts. The replay uses `solver_ms` and `memory_gib`,
    by default the run's own replay solver limit and address-space limit. Writes `out_file` (new) and returns the
    report."""
    run_dir, out_file = Path(run_dir).resolve(), Path(out_file).resolve()
    _require(not out_file.exists(), f"{out_file}: already exists")
    run, outcomes = _outcomes(run_dir)
    recorded = run.get("settings")
    _require(type(recorded) is dict and type(recorded.get("rules")) is bool
             and recorded.get("lengths") in ("library", "cost-closed")
             and all(type(recorded.get(key)) is int for key in ("replay_solver_ms", "memory_gib")),
             "run.json lacks the settings verify rebuilds and replays the queries with (rules, lengths, "
             "replay_solver_ms, memory_gib)")
    solver_ms = recorded["replay_solver_ms"] if solver_ms is None else solver_ms
    memory_gib = recorded["memory_gib"] if memory_gib is None else memory_gib
    for key, value in (("replay_solver_ms", solver_ms), ("memory_gib", memory_gib)):
        low, high = LIMITS[key]
        name = "--solver-ms" if key == "replay_solver_ms" else "--memory-gib"
        _require(type(value) is int and low <= value <= high, f"{name} must be {low}..{high}")
    rules = recorded["rules"] is True
    planned = {(q.kernel, q.palette): q for q in plan(kernels, palette_dir, lengths=recorded["lengths"])}
    rows = []
    for item, outcome in zip(run["queries"], outcomes):
        realize = (outcome.get("realize") or {}).get("status")
        answered = realize in ("unrealizable", "realizable")
        if not answered and outcome.get("result") not in CLAIMS:
            continue
        key = (item["kernel"], item["palette"])
        folder = run_dir / "queries" / key[0] / key[1]
        row = {"kernel": key[0], "palette": key[1], "result": outcome.get("result"),
               **_bound_evidence(outcome, folder, planned.get(key), rules)}
        if key not in planned:
            row["reason"] = "the kernels and palettes given plan no such query"
        if answered:
            answer = replay(folder / "problem.json", folder / "realize.json", solver_ms, memory_gib)
        else:
            answer = {"verdict": "not-run", "failures": [f"a claim without a decided realize answer ({realize})"]}
        row.update(result_follows=_result_follows(outcome, answer), replay=answer["verdict"],
                   failures=answer.get("failures", []))
        rows.append(row)
    summary_matches = None
    if (run_dir / "summary.json").exists():
        try:
            summary = _read(run_dir / "summary.json")
            summary_matches = (summary.get("queries") == outcomes and summary.get("counts") ==
                               {name: sum(o.get("result") == name for o in outcomes) for name in RESULTS})
        except (MinimalityRefused, ValueError, OSError):
            summary_matches = False
    passed = (bool(rows) and summary_matches is not False
              and all(r["replay"] == "replayed" and all(r[check] for check in VERIFY_CHECKS) for r in rows))
    report = {"schema": VERIFY_SCHEMA, "status": "replayed" if passed else "failed", "date": _now(),
              "solver_ms": solver_ms, "memory_gib": memory_gib, "lengths": recorded["lengths"],
              "summary_matches_outcomes": summary_matches, "rows": rows, "authority": "none"}
    out_file.parent.mkdir(parents=True, exist_ok=True)
    _write(out_file, report)
    return report


def _filters(parser):
    parser.add_argument("--kernel", action="append", help="only this library kernel; repeatable")
    parser.add_argument("--palette", action="append",
                        help=f"only this palette (a family palette name or {KERNEL_GRAMMAR}); repeatable")
    parser.add_argument("--kernels-dir", type=Path, default=KERNELS, help=argparse.SUPPRESS)
    parser.add_argument("--palettes-dir", type=Path, default=PALETTES, help=argparse.SUPPRESS)
    parser.add_argument("--lengths", choices=("library", "cost-closed"), default="library",
                        help="keep the library's instruction bound, or raise it until the cost bound ends the lengths")


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Ask realize whether any palette program is below each library "
                                                 "kernel's recorded cost.")
    commands = parser.add_subparsers(dest="command", required=True)
    planned = commands.add_parser("plan", help="list the queries the filters select; runs nothing")
    _filters(planned)
    ran = commands.add_parser("run", help="decide every selected query into a new directory")
    _filters(ran)
    ran.add_argument("--out", required=True, type=Path, help="new directory; never overwrites")
    ran.add_argument("--jobs", type=int, default=1, help="queries decided at once (each its own process)")
    ran.add_argument("--deadline-ms", type=int, default=120_000, help="realize deadline per query")
    ran.add_argument("--solver-ms", type=int, default=20_000, help="realize solver limit per query check")
    ran.add_argument("--max-rounds", type=int, default=64)
    ran.add_argument("--workers", type=int, default=1, help="realize worker processes per query (at most 4)")
    ran.add_argument("--groups", type=int, default=1, help="realize palette groups per slot")
    ran.add_argument("--split-ms", type=int, help="realize adaptive split probe")
    ran.add_argument("--rules", action="store_true",
                     help="realize --rules: restrict queries to the candidates the exact footprint rules keep")
    ran.add_argument("--budget-s", type=int, default=3600, help="no query starts after this many seconds")
    ran.add_argument("--replay-solver-ms", type=int, help="replay solver limit per query (default: --solver-ms)")
    ran.add_argument("--memory-gib", type=int, default=3, help="address-space limit of every child process")
    ran.add_argument("--cvc5", help="pinned cvc5 for the second solver (default: ZENO_FCIS_CVC5)")
    ran.add_argument("--native", action="store_true", help="also run x86 candidates natively (needs gcc)")
    checked = commands.add_parser("verify", help="check a run's evidence against its queries and replay it again")
    checked.add_argument("--run", required=True, type=Path)
    checked.add_argument("--out", required=True, type=Path, help="new file; never overwrites")
    checked.add_argument("--solver-ms", type=int, help="replay solver limit (default: the run's replay solver limit)")
    checked.add_argument("--memory-gib", type=int,
                         help="address-space limit of every replay (default: the run's --memory-gib)")
    checked.add_argument("--kernels-dir", type=Path, default=KERNELS, help=argparse.SUPPRESS)
    checked.add_argument("--palettes-dir", type=Path, default=PALETTES, help=argparse.SUPPRESS)
    summed = commands.add_parser("summarize", help="write the summary of a run directory that has none")
    summed.add_argument("--run", required=True, type=Path)
    args = parser.parse_args(argv)
    for name in ("out", "run"):  # child processes run in ROOT; a relative path means the caller's directory
        if getattr(args, name, None) is not None:
            setattr(args, name, getattr(args, name).resolve())
    try:
        if args.command == "verify":
            report = verify(args.run, args.out, args.solver_ms, args.memory_gib, args.kernels_dir, args.palettes_dir)
            print(json.dumps({"status": report["status"], "rows": len(report["rows"])}, sort_keys=True))
            return 0 if report["status"] == "replayed" else 1
        if args.command == "summarize":
            summary = summarize(args.run)
            print(json.dumps({"status": "summarized", "counts": summary["counts"]}, sort_keys=True))
            return 0
        values = settings(args) if args.command == "run" else None
        if args.command == "run":
            _require(not args.out.exists(), f"{args.out}: already exists; a run never overwrites")
        queries = plan(args.kernels_dir, args.palettes_dir, args.kernel, args.palette, args.lengths)
        if args.command == "plan":
            print(json.dumps({"status": "planned", "count": len(queries), "queries": [q.row() for q in queries]},
                             sort_keys=True))
            return 0
        summary = execute(queries, args.out, values)
    except (MinimalityRefused, palettes.PaletteRefused, ValueError, OSError, KeyError, TypeError) as error:
        print(json.dumps({"status": "refused", "reason": str(error)}, sort_keys=True))
        return 65
    print(json.dumps({"status": "ran", "counts": summary["counts"], "claims": summary["claims"],
                      "defects": summary["defects"], "summary": str(args.out / "summary.md")}, sort_keys=True))
    if summary["defects"]:
        return 1
    return 0 if summary["claims"] == len(summary["queries"]) else 2


if __name__ == "__main__":
    sys.exit(main())
