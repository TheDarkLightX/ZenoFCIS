"""Value packets, checked proposal sessions, bounded search and receipt replay.

An LLM or any other proposer supplies data. Only verify.check decides semantic
equivalence. These development receipts grant no runtime or release authority.
"""

from __future__ import annotations

from .profile_bounds import WORD_BITS, WORD_SHIFT_MAX

from .costs import VALUES as COSTS

from contextlib import contextmanager
import hashlib
from itertools import islice, product
import json
import os
from pathlib import Path
import platform
import re
import sys
import tempfile
import time

from . import footprint, profile2, profile3, profile4
from .model import (SCHEMA as SCHEMA1, BOUNDED_LIMITS, MASK, MAX_BODY_INSTRUCTIONS, MAX_CODE_BYTES, MAX_JSON_BYTES,
                    canonical, digest, evaluate, family, integer, is_v4, limits, positive, read_json, read_json_profiled,
                    validate_problem)
from .targets import assembly_source, elf_object, encode_instruction, encode_program

MAX_EVENTS = COSTS["SESSION_EVENTS"]
# Bytes in a whole session as `_load` counts them, every file included. Chosen in 2.7 with no recorded reason. A
# submission is refused before any file is written, and before its solver runs, unless the session has room for it
# (`_session_room`), so a full session refuses new candidates but still resumes, emits and packs. At the budget
# profiles' bound an event can take about 68 KB (an x86 kernel of 1,024 ten-byte instructions: proposal 20,629 B,
# receipt 36,468 B, code 10,241 B), and a session of such events held 121 of them (measured in 2.8), not MAX_EVENTS.
MAX_SESSION_BYTES = COSTS["SESSION_BYTES"]
MAX_LEDGER_BYTES = COSTS["LEDGER_BYTES"]
# Bytes of the lock file at its longest: it holds the holder's decimal process ID, and `_load` counts it, so the room
# check counts the longest ID a 64-bit platform can report, not the current holder's.
MAX_LOCK_BYTES = len(str((1 << 64) - 1))
# Concrete states from earlier counterexamples that search and split search keep as filters, beside the fixed seed
# states; when there are more, the most recent are kept (`_retain`). This is the default of search's `retained`
# argument, adjustable by the caller (a caller-adjustable cost, model.py): it bounds filtering work and changes only
# how many candidates reach the checker, never a verdict. It is the 2.7 value; no measurement favours another.
RETAINED_COUNTEREXAMPLES = COSTS["RETAINED_COUNTEREXAMPLES"]
SIDECARS = {"exclusions.json", "examples.json", "rewrites.json"}  # advisory data; never an accepted program or receipt
EXAMPLE_SCHEMA = "zeno-fcis/machine-examples/1"
EXAMPLE_BYTES = COSTS["EXAMPLE_BYTES"]
# The event ledger's hash chain starts from an all-zero SHA-256 digest in hex.
GENESIS = "0" * (2 * hashlib.sha256().digest_size)
# Called with (code, verification) after every check this process records; set only by the portfolio in its worker
# processes, so that each checked program is reported when it is checked.
CHECKED = None
ASSURANCE = "SMT check under the registered ISA model, not a kernel proof or deployment grant"


def _cost(cost, bound):
    """A receipt or artifact cost within the problem profile's limits (`model.limits`)."""
    if not isinstance(cost, dict) or set(cost) != {"bytes", "instructions"}:
        raise ValueError("invalid receipt or artifact cost")
    if not bound.budget:
        integer(cost["bytes"], 1, MAX_CODE_BYTES, "receipt bytes")
        integer(cost["instructions"], 0, MAX_BODY_INSTRUCTIONS, "receipt instructions")
    elif (type(cost["bytes"]) is not int or not 1 <= cost["bytes"] <= bound.code_bytes
          or type(cost["instructions"]) is not int or not 0 <= cost["instructions"] <= bound.body_instructions):
        raise ValueError("receipt cost outside the profile's bounds")


def _receipt(receipt, bound):
    fields = {"schema", "authority", "problem_sha256", "code_sha256", "identity", "verification", "assurance"}
    if (not isinstance(receipt, dict) or set(receipt) != fields
            or receipt["schema"] != "zeno-fcis/machine-receipt/1" or receipt["authority"] != "none"
            or receipt["assurance"] != ASSURANCE or not isinstance(receipt["verification"], dict)
            or receipt["verification"].get("status") not in ("equivalent", "counterexample", "inconclusive", "refused")):
        raise ValueError("unregistered receipt schema, authority or assurance")
    cost = receipt["verification"].get("cost")
    if cost is not None:
        _cost(cost, bound)


def _file_limit(problem) -> int:
    """The JSON file bound of a problem's sessions and artifacts: MAX_JSON_BYTES except for profile 4."""
    return limits(problem).file_bytes if isinstance(problem, dict) else MAX_JSON_BYTES


def _session_limit(problem) -> int:
    bound = limits(problem) if isinstance(problem, dict) else BOUNDED_LIMITS
    return MAX_SESSION_BYTES if bound.session_bytes is None else bound.session_bytes


def _read(path: Path, governing=None) -> dict:
    """A session or artifact JSON file under the file bound of the problem governing it (profiles 1-3: `read_json`)."""
    schema = governing.get("schema") if isinstance(governing, dict) else None
    return read_json_profiled(path, lambda value: schema)


def _read_problem(path: Path) -> dict:
    """A problem file under its own schema's file bound (profiles 1-3: `read_json`)."""
    return read_json_profiled(path, lambda value: value.get("schema"))


def _validated(problem) -> dict:
    """A profile-2, profile-3 or profile-4 problem (or a budget version) names its schema; every other problem keeps
    the profile-1 validator."""
    if is_v4(problem):
        return profile4.validate_problem(problem)
    if isinstance(problem, dict) and problem.get("schema") in profile2.SCHEMAS:
        return profile2.validate_problem(problem)
    if isinstance(problem, dict) and problem.get("schema") in profile3.SCHEMAS:
        return profile3.validate_problem(problem)
    return validate_problem(problem)


def _checker(problem: dict):
    """The independent checker module registered for the problem's profile; a budget profile uses its base's."""
    if is_v4(problem):
        from . import verify4
        return verify4
    if family(problem) == profile2.SCHEMA:
        from . import verify2
        return verify2
    if family(problem) == profile3.SCHEMA:
        from . import verify3
        return verify3
    from . import verify
    return verify


def file_hash(path: Path, limit=None) -> str:
    with path.open("rb") as stream:
        if limit is not None:
            data = stream.read(limit + 1)
            if len(data) > limit:
                raise ValueError("artifact grew beyond its read limit")
            return digest(data)
        return hashlib.file_digest(stream, "sha256").hexdigest()


def identity() -> dict:
    """Pin checker/proposer sources and installed solver inputs, not just banners."""
    import z3
    here = Path(__file__).resolve().parent
    sources = {p.name: file_hash(p) for p in sorted(here.glob("*.py"))}
    package = Path(z3.__file__).resolve().parent
    solver = {p.name: file_hash(p) for p in sorted(package.glob("*.py"))}
    libraries = [p for p in sorted((package / "lib").iterdir())
                 if p.is_file() and any(s in p.name for s in (".so", ".dylib", ".dll"))]
    if not libraries:
        raise ValueError("cannot bind installed Z3 native library inputs")
    solver.update({"lib/" + p.name: file_hash(p) for p in libraries})
    return {"schema": "zeno-fcis/machine-checker-identity/1", "sources": sources,
            "python": platform.python_version(), "python_sha256": file_hash(Path(sys.executable)),
            "z3_version": z3.get_full_version(), "z3_inputs": solver,
            "loader_premise": "trusted Python/package loader and host; hashes are not authenticated origin"}


def _write(path: Path, data: bytes):
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0)
    descriptor = os.open(path, flags, 0o600)
    with os.fdopen(descriptor, "wb") as stream:
        stream.write(data)
        stream.flush()
        os.fsync(stream.fileno())


def _json(path: Path, value: object):
    _write(path, canonical(value) + b"\n")


def _replace(path: Path, value, limit=MAX_SESSION_BYTES):
    """Atomically replace bounded advisory data. One owner writes; readers see the old or new complete file.
    Staging is beside the session, so an interrupted write never adds an uncommitted artifact to its ledger."""
    positive(limit, "advisory store bytes")
    data = canonical(value) + b"\n"
    if len(data) > limit:
        raise ValueError(f"advisory store exceeds {limit} bytes")
    if path.is_symlink() or (path.exists() and not path.is_file()):
        raise ValueError("advisory store must be a regular file")
    if (path.parent / "session.json").exists():
        _session_room(path.parent, len(data) - (path.stat().st_size if path.exists() else 0))
    fd, name = tempfile.mkstemp(prefix=".machine-store-", dir=path.parent.parent)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(name, path)
    finally:
        if os.path.exists(name):
            os.unlink(name)


def _code(path: Path, bound) -> bytes:
    """Kernel bytes within the problem profile's code-byte limit (`model.limits`)."""
    limit = bound.code_bytes
    if path.is_symlink() or not path.is_file() or not 1 <= path.stat().st_size <= limit:
        raise ValueError("code must be a regular non-symlink file within the profile's code-byte bound" if bound.budget
                         else "code must be a regular non-symlink file of1..256 bytes")
    with path.open("rb") as stream:
        result = stream.read(limit + 1)
    if not 1 <= len(result) <= limit:
        raise ValueError("code grew beyond its byte limit")
    return result


def _grammar(problem: dict):
    if problem["grammar"] == "admitted":  # profile 4: no palette; the checker admits every admitted form
        return []
    encoded = [encode_instruction(problem["target"], item) for item in problem["grammar"]]
    if len(set(encoded)) != len(encoded):
        raise ValueError("grammar has duplicate instruction encodings")
    return encoded


def open_session(problem_path: Path, directory: Path, examples_from: Path | None = None) -> dict:
    problem = _validated(_read_problem(problem_path))
    _grammar(problem)
    binding = identity()
    directory.mkdir(mode=0o700)
    _json(directory / "problem.json", problem)
    _json(directory / "session.json", {"schema": "zeno-fcis/machine-session/1",
          "problem_sha256": digest(canonical(problem)), "identity": binding,
          "authority": "none", "storage_premise": "trusted local session storage; no anti-rollback claim"})
    _write(directory / "events.jsonl", b"")
    if examples_from is not None:
        from .realize import _example_json
        for state in example_states(examples_from, problem):
            remember_example(directory / "examples.json", problem, _example_json(state))
    return {"status": "opened", "target": problem["target"], "problem_sha256": digest(canonical(problem))}


@contextmanager
def _locked(directory: Path):
    if directory.is_symlink() or not directory.is_dir():
        raise ValueError("session must be an existing non-symlink directory")
    lock = directory / "lock"
    _write(lock, str(os.getpid()).encode("ascii"))
    try:
        yield
    finally:
        lock.unlink()


def _load(directory: Path):
    if directory.is_symlink() or not directory.is_dir():
        raise ValueError("session must be an existing non-symlink directory")
    files = list(islice(directory.iterdir(), 3 * MAX_EVENTS + 5 + len(SIDECARS)))
    if len(files) > 3 * MAX_EVENTS + 4 + len(SIDECARS):
        raise ValueError("session exceeds its file limit")
    if any(p.is_symlink() or not p.is_file() for p in files):
        raise ValueError("session contains a non-regular entry")
    if sum(p.stat().st_size for p in files) > _session_limit(_declared(directory)):
        raise ValueError("session exceeds its byte limit")
    problem = _validated(_read_problem(directory / "problem.json"))
    _grammar(problem)
    bound = limits(problem)
    manifest = read_json(directory / "session.json")
    if (manifest.get("schema") != "zeno-fcis/machine-session/1"
            or manifest.get("problem_sha256") != digest(canonical(problem))
            or manifest.get("identity") != identity() or manifest.get("authority") != "none"):
        raise ValueError("session problem/checker/solver binding drifted")
    ledger = directory / "events.jsonl"
    if ledger.stat().st_size > MAX_LEDGER_BYTES:
        raise ValueError("session ledger exceeds its byte limit")
    with ledger.open("rb") as stream:
        raw = stream.read(MAX_LEDGER_BYTES + 1)
    if len(raw) > MAX_LEDGER_BYTES:
        raise ValueError("session ledger grew beyond its byte limit")
    if raw and not raw.endswith(b"\n"):
        raise ValueError("incomplete session event")
    events = []; previous = GENESIS
    expected_files = {"problem.json", "session.json", "events.jsonl", "lock"} | SIDECARS
    for sequence, line in enumerate(raw.splitlines(), 1):
        if len(line) > MAX_JSON_BYTES or sequence > MAX_EVENTS:
            raise ValueError("session event count/size exceeds its limit")
        event = json.loads(line)
        if (set(event) != {"schema", "sequence", "previous", "proposal_sha256", "code_sha256", "receipt_sha256", "status", "hash"}
                or event["schema"] != "zeno-fcis/machine-event/1" or type(event["sequence"]) is not int
                or canonical(event) != line):
            raise ValueError("session event is not canonical JSON")
        hashed = {key: value for key, value in event.items() if key != "hash"}
        if (event.get("sequence") != sequence or event.get("previous") != previous
                or event.get("hash") != digest(canonical(hashed))):
            raise ValueError("session event chain changed")
        prefix = f"{sequence:04d}"
        paths = {"proposal": directory / (prefix + ".proposal.json"),
                 "code": directory / (prefix + ".bin"),
                 "receipt": directory / (prefix + ".receipt.json")}
        for kind, path in paths.items():
            if event.get(kind + "_sha256") != file_hash(path, bound.code_bytes if kind == "code" else bound.file_bytes):
                raise ValueError("session artifact identity changed")
            expected_files.add(path.name)
        proposal = _read(paths["proposal"], problem)
        if bytes.fromhex(proposal["code_hex"]) != _code(paths["code"], bound):
            raise ValueError("proposal and machine bytes disagree")
        receipt = _read(paths["receipt"], problem)
        _receipt(receipt, bound)
        if (receipt.get("problem_sha256") != manifest["problem_sha256"]
                or receipt.get("code_sha256") != event["code_sha256"]
                or receipt.get("identity") != manifest["identity"]
                or receipt.get("verification", {}).get("status") != event.get("status")):
            raise ValueError("receipt does not bind the event inputs")
        events.append(event); previous = event["hash"]
    if any(p.name not in expected_files for p in files):
        raise ValueError("session contains an uncommitted artifact; inspect the interrupted operation")
    return problem, manifest, events


def _least_rank(problem, grammar, terminal, length):
    """The least (first, second) cost any sequence of `length` grammar instructions can have."""
    least = {"bytes": length * min(map(len, grammar), default=0) + len(terminal), "instructions": length}
    first, second = ("bytes", "instructions") if problem["objective"] == "bytes" else ("instructions", "bytes")
    return least[first], least[second]


def _rank(problem, verification, code):
    first, second = ("bytes", "instructions") if problem["objective"] == "bytes" else ("instructions", "bytes")
    return verification["cost"][first], verification["cost"][second], code.hex()


def _best(directory, problem, events):
    accepted = []
    for event in events:
        if event["status"] == "equivalent":
            prefix = f"{event['sequence']:04d}"
            receipt = _read(directory / (prefix + ".receipt.json"), problem)
            code = _code(directory / (prefix + ".bin"), limits(problem))
            accepted.append((_rank(problem, receipt["verification"], code), event, receipt, code))
    return min(accepted, key=lambda row: row[0]) if accepted else None


def _proposal(value, bound):
    if not isinstance(value, dict) or set(value) != {"schema", "code_hex", "provenance"}:
        raise ValueError("proposal fields differ from the closed version1 schema")
    if value["schema"] != "zeno-fcis/machine-proposal/1":
        raise ValueError("unsupported proposal schema")
    code_hex = value["code_hex"]
    if (not isinstance(code_hex, str) or not 2 <= len(code_hex) <= 2 * bound.code_bytes
            or not re.fullmatch(r"(?:[0-9a-f]{2})+", code_hex)):
        raise ValueError("code_hex must hold lowercase canonical byte pairs within the profile's code-byte bound"
                         if bound.budget else "code_hex must contain1..256 lowercase canonical byte pairs")
    origin = value["provenance"]
    if (not isinstance(origin, dict) or set(origin) != {"kind", "name", "note"}
            or origin["kind"] not in ("llm", "human", "local-search")
            or not isinstance(origin["name"], str) or not 1 <= len(origin["name"]) <= COSTS["PROVENANCE_NAME_CHARS"]
            or not isinstance(origin["note"], str) or len(origin["note"]) > COSTS["PROVENANCE_NOTE_CHARS"]):
        raise ValueError("proposal provenance must be bounded descriptive data")
    return bytes.fromhex(code_hex)


def _session_room(directory: Path, added: int, limit: int = MAX_SESSION_BYTES) -> None:
    """Refuse when `added` more bytes would take the session past its byte bound as `_load` counts it."""
    held = sum(p.stat().st_size for p in directory.iterdir() if p.name != "lock")
    if held + MAX_LOCK_BYTES + added > limit:
        raise ValueError("session byte budget exhausted")


def _record(directory, problem, manifest, events, proposal, timeout_ms):
    """Check one proposal and append it as an event. Every limit `_load` applies is checked before any file is
    written, so a refusal leaves the session loadable: resume, emit and packet keep working on a full session."""
    check = _checker(problem).check
    if len(events) >= MAX_EVENTS:
        raise ValueError("session proposal budget exhausted")
    code = _proposal(proposal, limits(problem))
    proposal_bytes = canonical(proposal) + b"\n"
    # Before the solver runs: room for the proposal and the code, and for the receipt and the ledger line at the
    # largest sizes `_load` reads (both are refused below if larger), so no solver time is spent on an event that
    # could not be kept and the event, once written, always fits.
    _session_room(directory, len(proposal_bytes) + len(code) + 2 * _file_limit(problem), _session_limit(problem))
    verification = check(problem, code, timeout_ms=timeout_ms)
    receipt = {"schema": "zeno-fcis/machine-receipt/1", "authority": "none",
               "problem_sha256": manifest["problem_sha256"], "code_sha256": digest(code),
               "identity": manifest["identity"], "verification": verification,
               "assurance": ASSURANCE}
    sequence = len(events) + 1; prefix = f"{sequence:04d}"
    receipt_bytes = canonical(receipt) + b"\n"
    event = {"schema": "zeno-fcis/machine-event/1", "sequence": sequence,
             "previous": events[-1]["hash"] if events else GENESIS,
             "proposal_sha256": digest(proposal_bytes), "code_sha256": digest(code),
             "receipt_sha256": digest(receipt_bytes), "status": verification["status"]}
    event["hash"] = digest(canonical(event))
    line = canonical(event) + b"\n"
    file_bytes = _file_limit(problem)
    if len(proposal_bytes) > file_bytes or len(receipt_bytes) > file_bytes or len(line) > MAX_JSON_BYTES:
        raise ValueError("session event file exceeds its byte limit")
    if (directory / "events.jsonl").stat().st_size + len(line) > MAX_LEDGER_BYTES:
        raise ValueError("session ledger budget exhausted")
    _write(directory / (prefix + ".proposal.json"), proposal_bytes)
    _write(directory / (prefix + ".bin"), code)
    _write(directory / (prefix + ".receipt.json"), receipt_bytes)
    with (directory / "events.jsonl").open("ab") as stream:
        stream.write(line); stream.flush(); os.fsync(stream.fileno())
    events.append(event)
    if verification["status"] == "counterexample" and not is_v4(problem):
        from .realize import _example_json
        remember_example(directory / "examples.json", problem, _example_json(_witness(problem, verification)))
    if CHECKED is not None:
        CHECKED(code, verification)
    return {"status": verification["status"], "sequence": sequence, "verification": verification,
            "receipt": prefix + ".receipt.json", "event_sha256": event["hash"]}


def _solver_ms(timeout_ms, command: str, problem) -> None:
    """Refuse a solver time below 1 ms; any positive time is the caller's choice (a caller-adjustable cost).

    `command` and `problem` are kept for the callers' signatures; no profile has a ceiling.
    """
    positive(timeout_ms, "solver timeout")


def _declared(directory: Path):
    """The problem a session or artifact directory declares, read only to choose limits before validation."""
    try:
        return _read_problem(directory / "problem.json")
    except (OSError, ValueError):
        return None


def submit(directory: Path, proposal_path: Path, timeout_ms=COSTS["SOLVER_MS"]) -> dict:
    _solver_ms(timeout_ms, "candidate", _declared(directory))
    proposal = _read(proposal_path, _declared(directory))
    with _locked(directory):
        problem, manifest, events = _load(directory)
        _solver_ms(timeout_ms, "candidate", problem)
        return _record(directory, problem, manifest, events, proposal, timeout_ms)


def resume(directory: Path, timeout_ms=COSTS["SOLVER_MS"]) -> dict:
    _solver_ms(timeout_ms, "resume", _declared(directory))
    problem, _, events = _load(directory)
    _solver_ms(timeout_ms, "resume", problem)
    check = _checker(problem).check
    best = _best(directory, problem, events)
    if best is None:
        return {"status": "open", "events": len(events), "incumbent": None}
    _, event, receipt, code = best
    fresh = check(problem, code, timeout_ms=timeout_ms)
    if fresh["status"] != "equivalent":
        return {"status": "inconclusive", "reason": "incumbent did not recheck", "verification": fresh}
    if fresh != receipt["verification"]:
        raise ValueError("incumbent receipt disagrees with fresh byte interpretation")
    return {"status": "replayed", "events": len(events), "incumbent": event["sequence"],
            "code_hex": code.hex(), "verification": fresh, "global_optimality": False}


def packet(directory: Path) -> dict:
    problem, manifest, events = _load(directory)
    feedback = []
    for event in events[-COSTS["FEEDBACK_EVENTS"]:]:
        receipt = _read(directory / f"{event['sequence']:04d}.receipt.json", problem)
        row = {"sequence": event["sequence"], "verification": receipt["verification"]}
        if receipt["verification"].get("status") == "counterexample" and is_v4(problem):
            row["diagnosis"] = {"available": False, "reason": "NotAvailableForProfile4"}
        elif receipt["verification"].get("status") == "counterexample":
            try:
                from .diagnose import diagnose
                code = _code(directory / f"{event['sequence']:04d}.bin", limits(problem))
                row["diagnosis"] = diagnose(problem, code, receipt["verification"])
            except (ValueError, KeyError, TypeError, IndexError) as error:
                row["diagnosis"] = {"available": False, "reason": type(error).__name__}
        feedback.append(row)
    return {"schema": "zeno-fcis/machine-proposer-packet/1", "authority": "none",
            "problem": problem, "problem_sha256": manifest["problem_sha256"],
            "identity_sha256": digest(canonical(manifest["identity"])), "feedback": feedback,
            "proposal_schema": {"schema": "zeno-fcis/machine-proposal/1", "code_hex": "actual lowercase machine bytes",
                                "provenance": {"kind": "llm", "name": "proposer name", "note": "short public description"}},
            "instruction": "Propose data only. Use declared grammar and returned counterexamples. Each counterexample carries an advisory diagnosis: the register trace and the first specification subterm your code never computes. The checker decides."}


def _memory_seeds(problem):
    """Profile-3 filter states as (inputs, bases, initial scratch, initial flags, initial regions)."""
    inputs, bases = problem["inputs"], [region["name"] for region in problem["regions"]]
    pattern = lambda k: (0x9E3779B97F4A7C15 * (k + 1)) & MASK
    words = lambda fill: {r["name"]: tuple(fill(sum(x["words"] for x in problem["regions"][:j]) + i)
                                           for i in range(r["words"])) for j, r in enumerate(problem["regions"])}
    pointers = tuple(0x10000 * (j + 1) for j in range(len(bases)))
    rows = [(lambda k: 0, lambda k: 0), (lambda k: 1, lambda k: k + 1), (lambda k: MASK, lambda k: MASK),
            (lambda k: (1 << WORD_SHIFT_MAX) - k, lambda k: 1 << (WORD_SHIFT_MAX - k)), (pattern, lambda k: pattern(k + 7))]
    seeds = [(tuple(value(i) for i in range(len(inputs))), pointers, {}, {}, words(fill)) for value, fill in rows]
    from .verify3 import FLAGS, X86, _layout
    x86 = problem["target"] == X86
    seeds = [(inputs, bases, scratch, flags if x86 else None, memory) for inputs, bases, scratch, flags, memory in seeds]
    scratch = dict.fromkeys(_layout(problem)[2], MASK)
    return seeds + [(seeds[1][0], pointers, scratch, dict.fromkeys(FLAGS, 1) if x86 else None, words(lambda k: k + 1))]


def _seeds(problem):
    """Fixed concrete filter states as (arguments, initial scratch, initial flags)."""
    if family(problem) == profile3.SCHEMA:
        return _memory_seeds(problem)
    if family(problem) != profile2.SCHEMA:
        return [((x, y), {}, None) for x, y in
                ((0, 0), (1, 0), (0, 1), (MASK, 1), (MASK, MASK), (1 << WORD_SHIFT_MAX, (1 << WORD_SHIFT_MAX) - 1))]
    count = len(problem["inputs"])
    rows = [[0] * count, [1] + [0] * (count - 1), [MASK] * count, [MASK, 1] * 3, [1 << WORD_SHIFT_MAX, (1 << WORD_SHIFT_MAX) - 1] * 3,
            [(1 << WORD_SHIFT_MAX) - 1, 1 << WORD_SHIFT_MAX] * 3, [(0x9E3779B97F4A7C15 * (i + 1)) & MASK for i in range(count)]]
    x86 = problem["target"] == profile2.TARGETS[0]
    seeds = [(tuple(row[:count]), {}, {} if x86 else None) for row in rows]
    from .verify2 import ARGUMENTS, FLAGS, REGISTERS
    scratch = {name: MASK for name in REGISTERS[problem["target"]]
               if name not in ARGUMENTS[problem["target"]][:count]}
    return seeds + [(tuple(rows[1][:count]), scratch, dict.fromkeys(FLAGS, 1) if x86 else None)]


def _packed_seeds(problem):
    """Concrete bit lanes covering every Boolean assignment to participating entry registers, or None.

    This whitelist chooses examples, never an acceptance or exclusion rule. Even if it is too broad, each row is
    still an admissible word state; only the independent checker can accept a program fitting those states.
    """
    if family(problem) not in (SCHEMA1, profile2.SCHEMA):
        return None
    from . import verify2
    x86 = problem["target"].startswith("x86_")
    target = verify2.X86 if x86 else verify2.RV64
    count = len(problem["inputs"])
    arguments = verify2.ARGUMENTS[target][:count]
    results = verify2.RESULTS[target][:len(problem["outputs"]) if family(problem) == profile2.SCHEMA else 1]
    participating = set(arguments) | set(results)
    for form in problem["grammar"]:
        ins = verify2.decode(target, encode_program(problem["target"], [form], limits=limits(problem)), limits=verify2.limits_for(problem["schema"]))[0]
        op, operands = ins.op, ins.operands
        if x86:
            lane_wise = (op in ("and", "or", "xor", "mov") and
                         (type(operands[-1]) is str or operands[-1] in (0, -1)))
            lane_wise |= op == "imm" and operands[-1] in (0, MASK)
        else:
            lane_wise = (op in ("and", "or", "xor") or
                         op in ("andi", "ori", "xori") and operands[-1] in (0, -1) or
                         op == "addi" and operands[-1] == 0)
        if not lane_wise:
            return None
        participating.update(v for v in operands if type(v) is str and v in verify2.REGISTERS[target])
    names = sorted(participating)
    if -(-(1 << len(names)) // WORD_BITS) > len(_seeds(problem)):
        return None  # packing would need more examples than the default seeds, and each one widens every query
    examples = []
    for start in range(0, 1 << len(names), WORD_BITS):
        words = {name: sum((((start + lane) >> bit) & 1) << lane
                           for lane in range(min(WORD_BITS, (1 << len(names)) - start)))
                 for bit, name in enumerate(names)}
        examples.append((tuple(words[n] for n in arguments),
                         {n: v for n, v in words.items() if n not in arguments}, {} if x86 else None))
    return examples


def _profile2_results(problem, code, witness):
    """The profile-2 results of one concrete state: None when the checker's own static admission refuses the code
    (decoding under the problem's limits, undefined flag reads), "unknown" when the concrete evaluator fails."""
    from .verify import limits_for
    from .verify2 import RESULTS, decode, entry_state, require_defined_flag_reads, run_decoded
    arguments, initial, flags = witness
    try:
        instructions = decode(problem["target"], code, limits_for(problem["schema"]))
        require_defined_flag_reads(problem["target"], instructions)
    except ValueError:
        return None
    try:
        registers, entry_flags = entry_state(problem["target"], list(arguments), initial, flags)
        final, _ = run_decoded(problem["target"], instructions, registers, entry_flags)
    except ValueError:
        return "unknown"
    return [final[name] for name in RESULTS[problem["target"]][:len(problem["outputs"])]]


def _agrees(problem, code, witness):
    """Whether one concrete state can leave the candidate standing. It refutes only what the checker would also reject:
    a static refusal by the checker's own admission, or computed results that differ. A failure of the concrete
    evaluator refutes nothing; the candidate goes on to the checker."""
    if family(problem) == profile3.SCHEMA:
        from .verify import limits_for
        from .verify3 import admit, decode, run_concrete
        inputs, bases, initial, flags, memory = witness
        try:
            admit(problem, decode(problem["target"], code, limits_for(problem["schema"])))
        except ValueError:
            return False
        values = dict(zip(problem["inputs"], inputs))
        regions = [region["name"] for region in problem["regions"]]
        try:
            actual, final = run_concrete(problem, code, values, dict(zip(regions, bases)),
                                         {name: list(words) for name, words in memory.items()}, initial, flags)
        except ValueError:
            return True
        results, expected = profile3.expected(problem, values, memory)
        return actual == results and all(final[name] == words for name, words in expected.items())
    if family(problem) != profile2.SCHEMA:
        from .verify import decode, limits_for, run_concrete
        arguments, initial, _ = witness
        try:
            decode(problem["target"], code, limits_for(problem["schema"]))
        except ValueError:
            return False
        try:
            actual = run_concrete(problem["target"], code, {"x": arguments[0], "y": arguments[1]}, initial,
                                  limits=limits_for(problem["schema"]))
        except ValueError:
            return True
        return actual == evaluate(problem["expression"], *arguments)
    actual = _profile2_results(problem, code, witness)
    if actual is None or actual == "unknown":
        return actual is not None
    env = dict(zip(problem["inputs"], witness[0]))
    return actual == [profile2.evaluate(output, env) for output in problem["outputs"]]


def _retained(directory, problem, events):
    """Concrete states from this session's earlier counterexample receipts, oldest first, without repeats.

    `_load` has already bound every receipt to this problem and checker identity.
    """
    states = []
    for event in events:
        if event["status"] != "counterexample":
            continue
        try:
            state = _witness(problem, _read(directory / f"{event['sequence']:04d}.receipt.json", problem)["verification"])
        except (ValueError, KeyError, TypeError):
            continue
        if repr(state) not in map(repr, states):
            states.append(state)
    return states


def _retain(witnesses, seeds, retained=None):
    """The first `seeds` filter states, then at most `retained` (default RETAINED_COUNTEREXAMPLES) of the rest, the most
    recent kept."""
    retained = RETAINED_COUNTEREXAMPLES if retained is None else retained
    rest = witnesses[seeds:]
    return witnesses[:seeds] + rest[max(0, len(rest) - retained):]


def valid_example(problem, example):
    """An admissible entry state, independent of the output expression, palette or objective. No solver needed."""
    from . import realize
    if is_v4(problem) or not realize._example_shape(example) or not realize._example_fits(problem, example):
        return False
    try:
        state = realize._example(example)
        if family(problem) == profile3.SCHEMA:
            from . import verify3
            _, _, initial, flags, _ = state
            return (set(initial) <= set(verify3._layout(problem)[2]) and
                    (flags is None if problem["target"] != verify3.X86 else
                     flags is None or set(flags) <= set(verify3.FLAGS)))
        arguments, initial, flags = state
        if family(problem) == profile2.SCHEMA:
            from . import verify2
            verify2.entry_state(problem["target"], list(arguments), initial, flags)
        else:
            from . import verify
            if flags is not None:
                return False
            verify._arguments(problem["target"], dict(zip(("x", "y"), arguments)), initial)
        return True
    except (KeyError, TypeError, ValueError, IndexError):
        return False


def _example_key(problem):
    return digest(canonical({"family": family(problem), "target": problem["target"], "inputs": problem["inputs"],
                             "regions": problem.get("regions", [])}))


def _example_store(path):
    from . import realize
    if not path.exists():
        return []
    value = read_json(path, EXAMPLE_BYTES)
    if (not isinstance(value, dict) or set(value) != {"schema", "states"} or value["schema"] != EXAMPLE_SCHEMA
            or not isinstance(value["states"], list) or len(value["states"]) > RETAINED_COUNTEREXAMPLES
            or any(not isinstance(row, dict) or set(row) != {"key", "example"}
                   or type(row["key"]) is not str or not re.fullmatch("[0-9a-f]{64}", row["key"])
                   or not realize._example_shape(row["example"]) for row in value["states"])):
        raise ValueError("malformed example store")
    return value["states"]


def example_states(path, problem):
    """A fresh snapshot under RETAINED_COUNTEREXAMPLES. Missing is empty; an invalid matching state refuses."""
    from . import realize
    if path is None or is_v4(problem):
        return []
    selected = [row["example"] for row in _example_store(path) if row["key"] == _example_key(problem)]
    if not all(valid_example(problem, example) for example in selected):
        raise ValueError("shared example is not an admissible entry state")
    return [realize._example(example) for example in selected]


def remember_example(path, problem, example):
    """Retain the most recent distinct examples, bounded in count and bytes. Race workers report to the sole
    session owner; atomic replacement leaves readers no lock to hold. No proof depends on retaining an example."""
    if not valid_example(problem, example):
        raise ValueError("shared example is not an admissible entry state")
    row = {"key": _example_key(problem), "example": example}
    rows = [r for r in _example_store(path) if r != row] + [row]
    rows = rows[max(0, len(rows) - RETAINED_COUNTEREXAMPLES):]  # not rows[-N:], which keeps every row when N is 0
    value = {"schema": EXAMPLE_SCHEMA, "states": rows}
    while rows and len(canonical(value)) + 1 > EXAMPLE_BYTES:
        rows.pop(0)
    try:
        _replace(path, value, EXAMPLE_BYTES)
    except ValueError as error:
        if str(error) != "session byte budget exhausted":
            raise
        return False  # the checked event remains in its ledger; a full session loses only this cache update
    return row in rows


def _filters(directory, problem, events, retained=None):
    """Seed states plus the states retained from earlier counterexamples (`_retain`)."""
    seeds = _seeds(problem)
    states = _retained(directory, problem, events)
    states += [w for w in example_states(directory / "examples.json", problem) if w not in states]
    return seeds, _retain(seeds + states, len(seeds), retained)


def _witness(problem, verification):
    inputs = verification["inputs"]
    if family(problem) == profile3.SCHEMA:
        return (tuple(int(inputs[name]) for name in problem["inputs"]),
                tuple(int(verification["bases"][region["name"]]) for region in problem["regions"]),
                {key: int(value) for key, value in verification["initial_registers"].items()},
                verification["initial_flags"],
                {name: tuple(int(v) for v in words) for name, words in verification["initial_regions"].items()})
    names = problem["inputs"] if family(problem) == profile2.SCHEMA else ("x", "y")
    return (tuple(int(inputs[name]) for name in names),
            {key: int(value) for key, value in verification["initial_registers"].items()},
            verification.get("initial_flags"))


def search(directory: Path, max_candidates=COSTS["CANDIDATES"], max_checks=COSTS["CHECKS"], deadline_ms=COSTS["SEARCH_DEADLINE_MS"], timeout_ms=COSTS["SEARCH_SOLVER_MS"], prune=True,
           retained=None):
    """Length-ordered enumeration; `prune` skips only candidates footprint.py shows are never needed."""
    positive(max_candidates, "candidate budget")
    positive(max_checks, "checker budget")
    positive(deadline_ms, "deadline")
    _solver_ms(timeout_ms, "search", None)
    if retained is not None:
        positive(retained, "retained counterexamples")
    began = time.monotonic(); proposed = 0; checks = 0; filtered = 0; pruned = 0; stopped = "grammar-exhausted"
    unresolved = 0
    verdicts = []; current_checks = {}
    with _locked(directory):
        problem, manifest, events = _load(directory)
        if is_v4(problem):
            raise ValueError("NotAvailableForProfile4")
        check = _checker(problem).check
        seed_states, witnesses = _filters(directory, problem, events, retained); seeds = len(seed_states)
        incumbent = _best(directory, problem, events)
        bound = None
        if incumbent:
            _, event, receipt, code = incumbent
            remaining = deadline_ms / 1000 - (time.monotonic() - began)
            if remaining < .001:
                return {"status": "inconclusive", "reason": "budget prevents mandatory stored-incumbent recheck",
                        "stop_reason": "budget-exhausted", "proposed": 0, "solver_checks": 0, "authority": "none"}
            fresh = check(problem, code, timeout_ms=max(1, min(timeout_ms, int(remaining * 1000))))
            checks += 1
            if fresh["status"] != "equivalent":
                return {"status": "inconclusive", "reason": "stored incumbent did not recheck",
                        "verification": fresh, "proposed": 0, "solver_checks": checks, "authority": "none"}
            if fresh != receipt["verification"]:
                raise ValueError("incumbent receipt disagrees with fresh byte interpretation")
            current_checks[code] = fresh
            bound = _rank(problem, fresh, code)
        grammar = _grammar(problem)
        terminal = encode_program(problem["target"], [], limits=limits(problem))
        pruner = footprint.Pruner(problem, grammar) if prune else None
        skipped = {}
        expired = lambda: time.monotonic() - began >= deadline_ms / 1000
        for length in range(problem["max_instructions"] + 1):
            if pruner is not None and bound is not None and _least_rank(problem, grammar, terminal, length) > bound[:2]:
                skipped["bound"] = sum(len(grammar) ** rest for rest in range(length, problem["max_instructions"] + 1))
                break
            choices_in_order = (product(range(len(grammar)), repeat=length) if pruner is None
                                else footprint.sequences(len(grammar), length, pruner.judge, skipped, expired))
            stream = iter(choices_in_order)
            while True:
                try:
                    choices = next(stream)
                except StopIteration:
                    break
                except footprint.Expired:  # the deadline passed while pruning skipped prefixes
                    stopped = "budget-exhausted"; break
                remaining = deadline_ms / 1000 - (time.monotonic() - began)
                if remaining <= 0 or proposed >= max_candidates or checks >= max_checks or len(events) >= MAX_EVENTS:
                    stopped = "budget-exhausted"; break
                proposed += 1
                code = b"".join(grammar[index] for index in choices) + terminal
                estimated = {"cost": {"bytes": len(code), "instructions": length}}
                if bound is not None and _rank(problem, estimated, code) >= bound:
                    pruned += 1
                    continue
                if not all(_agrees(problem, code, witness) for witness in witnesses):
                    filtered += 1; continue
                remaining = deadline_ms / 1000 - (time.monotonic() - began)  # filtering takes time too
                if remaining <= 0:
                    stopped = "budget-exhausted"; break
                proposal = {"schema": "zeno-fcis/machine-proposal/1", "code_hex": code.hex(),
                            "provenance": {"kind": "local-search", "name": "bounded-enumerator/1",
                                           "note": "declared instruction-product enumeration with concrete counterexample filtering"}}
                result = _record(directory, problem, manifest, events, proposal,
                                 max(1, min(timeout_ms, int(remaining * 1000))))
                checks += 1
                if result["status"] == "equivalent":
                    current_checks[code] = result["verification"]
                    rank = _rank(problem, result["verification"], code)
                    bound = rank if bound is None else min(bound, rank)
                verdicts.append({"sequence": result["sequence"], "status": result["status"]})
                unresolved += result["status"] == "inconclusive"
                verification = result["verification"]
                if result["status"] == "counterexample":
                    witnesses = _retain(witnesses + [_witness(problem, verification)], seeds)
            if stopped != "grammar-exhausted":
                break
        best = _best(directory, problem, events)
        if best:
            _, event, receipt, code = best
            fresh = current_checks.get(code)
            if fresh is None:
                remaining = deadline_ms / 1000 - (time.monotonic() - began)
                if checks >= max_checks or remaining < .001:
                    return {"status": "inconclusive", "reason": "budget prevents mandatory stored-incumbent recheck",
                            "stop_reason": stopped, "proposed": proposed, "solver_checks": checks, "authority": "none"}
                fresh = check(problem, code, timeout_ms=max(1, min(timeout_ms, int(remaining * 1000))))
                checks += 1
            if fresh["status"] != "equivalent":
                return {"status": "inconclusive", "reason": "stored incumbent did not recheck",
                        "verification": fresh, "proposed": proposed, "solver_checks": checks, "authority": "none"}
            if fresh != receipt["verification"]:
                raise ValueError("incumbent receipt disagrees with fresh byte interpretation")
        return {"status": "checked-candidate" if best else "no-checked-candidate", "stop_reason": stopped,
                "proposed": proposed, "concrete_refutations": filtered, "objective_pruned": pruned,
                "pruning": footprint.SCHEME if prune else "off", "dead_pruned": skipped.get("dead", 0),
                "order_pruned": skipped.get("order", 0), "duplicate_pruned": skipped.get("duplicate", 0),
                "lost_pruned": skipped.get("lost", 0), "bound_skipped": skipped.get("bound", 0),
                "solver_checks": checks,
                "checker_verdicts": verdicts, "retained_counterexamples": len(witnesses) - seeds,
                # Complete: every program the enumeration kept up to the length bound was refuted, refused or
                # checked, so nothing cheaper than the incumbent exists; an inconclusive check leaves it open.
                "unresolved_checks": unresolved, "complete": stopped == "grammar-exhausted" and unresolved == 0,
                "incumbent": best[1]["sequence"] if best else None,
                "cost": best[2]["verification"]["cost"] if best else None,
                "elapsed_seconds": time.monotonic() - began, "global_optimality": False,
                "runtime_speedup": "unmeasured", "authority": "none"}


def _agrees_on(problem, code, witness, positions):
    """Whether one concrete state can leave the candidate standing at `positions` (as `_agrees`, profile 2)."""
    actual = _profile2_results(problem, code, witness)
    if actual is None or actual == "unknown":
        return actual is not None
    env = dict(zip(problem["inputs"], witness[0]))
    return all(actual[k] == profile2.evaluate(problem["outputs"][k], env) for k in positions)


def _joinable(prints, first, second, result):
    """Running `first` then `second` keeps `first`'s result and gives `second` its entry inputs.

    `second` must not read, before overwriting, anything `first` may write, and must not write `first`'s result
    register. Unknown footprints never join.
    """
    written, exposed, overwritten = set(), set(), set()
    for index in first:
        if prints[index] is None:
            return False
        written |= prints[index].writes
    for index in second:
        if prints[index] is None:
            return False
        exposed |= prints[index].reads - overwritten
        overwritten |= prints[index].overwrites
        if result in prints[index].writes:
            return False
    return not written & exposed


def split_search(directory: Path, max_candidates=COSTS["CANDIDATES"], max_checks=COSTS["CHECKS"], deadline_ms=COSTS["SEARCH_DEADLINE_MS"], timeout_ms=COSTS["SEARCH_SOLVER_MS"]):
    """Two-result problems: find each result alone, join two parts that cannot interfere, and check the join.

    Each part is enumerated with the exact pruning, observing only its own result register, and filtered on the
    concrete states. Two parts join when footprints show the second neither disturbs the first's result nor reads
    anything the first may write. A join that agrees on every state goes to the checker like any proposal; a
    counterexample joins the filter states. A joined kernel need not be optimal, but recorded as the incumbent it
    bounds a later `search`, which then skips every length that cannot beat it.
    """
    positive(max_candidates, "candidate budget")
    positive(max_checks, "checker budget")
    positive(deadline_ms, "deadline")
    _solver_ms(timeout_ms, "split-search", None)
    began = time.monotonic(); proposed = 0; checks = 0; joins = 0; stopped = "grammar-exhausted"; found = None
    verdicts = []
    with _locked(directory):
        problem, manifest, events = _load(directory)
        if is_v4(problem):
            raise ValueError("NotAvailableForProfile4")
        if family(problem) != profile2.SCHEMA or len(problem["outputs"]) != 2:
            return {"status": "not-applicable", "reason": "split search needs a two-result profile-2 problem",
                    "proposed": 0, "solver_checks": 0, "authority": "none"}
        from .verify2 import RESULTS
        results = RESULTS[problem["target"]][:2]
        grammar = _grammar(problem)
        terminal = encode_program(problem["target"], [], limits=limits(problem))
        seed_states, witnesses = _filters(directory, problem, events)
        limit = problem["max_instructions"]
        expired = lambda: time.monotonic() - began >= deadline_ms / 1000

        def stream(observed):
            pruner = footprint.Pruner(problem, grammar)
            pruner.observed = frozenset({observed})
            for length in range(1, limit + 1):
                yield from footprint.sequences(len(grammar), length, pruner.judge, {}, expired)

        streams, parts = [stream(results[0]), stream(results[1])], ([], [])
        prints = footprint.footprints(problem)
        code_of = lambda choices: b"".join(grammar[i] for i in choices) + terminal
        live = [True, True]
        while any(live) and found is None:
            for k in (0, 1):
                if not live[k] or found is not None:
                    continue
                remaining = deadline_ms / 1000 - (time.monotonic() - began)
                if remaining <= 0 or proposed >= max_candidates or checks >= max_checks or len(events) >= MAX_EVENTS:
                    stopped = "budget-exhausted"; live = [False, False]; break
                try:
                    choices = next(streams[k], None)
                except footprint.Expired:  # the deadline passed while pruning skipped prefixes
                    stopped = "budget-exhausted"; live = [False, False]; break
                if choices is None:
                    live[k] = False; continue
                proposed += 1
                if not all(_agrees_on(problem, code_of(choices), w, (k,)) for w in witnesses):
                    continue
                parts[k].append(choices)
                pairs = [(choices, other) if k == 0 else (other, choices) for other in parts[1 - k]]
                joined = [(a, b, 0) for a, b in pairs] + [(b, a, 1) for a, b in pairs]
                if all(_agrees_on(problem, code_of(choices), w, (0, 1)) for w in witnesses):
                    joined.insert(0, (choices, (), k))
                for first, second, first_result in joined:
                    if expired():
                        stopped = "budget-exhausted"; live = [False, False]; break
                    if len(first) + len(second) > limit or not _joinable(prints, first, second, results[first_result]):
                        continue
                    code = code_of(first + second)
                    if not all(_agrees_on(problem, code, w, (0, 1)) for w in witnesses):
                        continue
                    remaining = deadline_ms / 1000 - (time.monotonic() - began)
                    if checks >= max_checks or remaining <= 0 or len(events) >= MAX_EVENTS:
                        stopped = "budget-exhausted"; live = [False, False]; break
                    proposal = {"schema": "zeno-fcis/machine-proposal/1", "code_hex": code.hex(),
                                "provenance": {"kind": "local-search", "name": "split-search/1",
                                               "note": "two single-result parts joined where footprints show no interference"}}
                    result = _record(directory, problem, manifest, events, proposal,
                                     max(1, min(timeout_ms, int(remaining * 1000))))
                    checks += 1; joins += 1
                    verdicts.append({"sequence": result["sequence"], "status": result["status"]})
                    if result["status"] == "equivalent":
                        found = result; break
                    if result["status"] == "counterexample":
                        witnesses = _retain(witnesses + [_witness(problem, result["verification"])],
                                            len(seed_states))
                        for j in (0, 1):
                            parts[j][:] = [c for c in parts[j] if all(_agrees_on(problem, code_of(c), w, (j,))
                                                                      for w in witnesses[-1:])]
        best = _best(directory, problem, events)
        return {"status": "checked-candidate" if found else "no-checked-candidate",
                "stop_reason": "joined" if found else stopped, "proposed": proposed,
                "parts": [len(parts[0]), len(parts[1])], "joins_checked": joins, "solver_checks": checks,
                "checker_verdicts": verdicts, "retained_counterexamples": len(witnesses) - len(seed_states),
                "joined": found["sequence"] if found else None, "split": True,
                "minimality": "not proved: a joint search must exhaust every cheaper length",
                "cost": found["verification"]["cost"] if found else None,
                "incumbent": best[1]["sequence"] if best else None,
                "elapsed_seconds": time.monotonic() - began, "global_optimality": False, "authority": "none"}


def emit(directory: Path, output: Path, timeout_ms=COSTS["SOLVER_MS"]):
    with _locked(directory):
        problem, manifest, events = _load(directory)
        replayed = resume(directory, timeout_ms)
        if replayed["status"] != "replayed":
            return {"status": "inconclusive", "reason": "no freshly rechecked incumbent", "detail": replayed}
        _, event, receipt, code = _best(directory, problem, events)
        obj = elf_object(problem["target"], code, limits(problem))
        output.mkdir(mode=0o700)
        _write(output / "kernel.bin", code)
        _write(output / "kernel.o", obj)
        _write(output / "kernel.S", assembly_source(code))
        _json(output / "problem.json", problem)
        _json(output / "receipt.json", receipt)
        limit = _file_limit(problem)
        files = {p.name: {"sha256": file_hash(p, limit), "bytes": p.stat().st_size} for p in sorted(output.iterdir())}
        result = {"schema": "zeno-fcis/machine-artifact/1", "status": "emitted", "target": problem["target"],
                  "symbol": "zeno_kernel", "files": files, "event_sha256": event["hash"],
                  "problem_sha256": manifest["problem_sha256"], "cost": replayed["verification"]["cost"],
                  "assurance": ASSURANCE, "native_execution": "not established by emission",
                  "global_optimality": False, "runtime_speedup": "unmeasured", "authority": "none"}
        _json(output / "manifest.json", result)
        return result


def replay_artifact(directory: Path, timeout_ms=COSTS["SOLVER_MS"]):
    declared = _declared(directory) if not directory.is_symlink() and directory.is_dir() else None
    bound = limits(declared) if isinstance(declared, dict) else BOUNDED_LIMITS  # rechecked once validated below
    limit = bound.file_bytes
    _solver_ms(timeout_ms, "replay", declared)
    if directory.is_symlink() or not directory.is_dir():
        raise ValueError("artifact must be a non-symlink directory")
    manifest = read_json(directory / "manifest.json")
    fields = {"schema", "status", "target", "symbol", "files", "event_sha256", "problem_sha256", "cost",
              "assurance", "native_execution", "global_optimality", "runtime_speedup", "authority"}
    if (set(manifest) != fields or manifest.get("schema") != "zeno-fcis/machine-artifact/1"
            or manifest.get("authority") != "none" or manifest.get("status") != "emitted"
            or manifest.get("symbol") != "zeno_kernel" or manifest.get("assurance") != ASSURANCE
            or manifest.get("native_execution") != "not established by emission"
            or manifest.get("global_optimality") is not False or manifest.get("runtime_speedup") != "unmeasured"):
        raise ValueError("unsupported artifact manifest")
    _cost(manifest["cost"], bound)
    if not isinstance(manifest["event_sha256"], str) or not re.fullmatch(r"[0-9a-f]{64}", manifest["event_sha256"]):
        raise ValueError("invalid artifact event reference")
    expected = {"kernel.bin", "kernel.o", "kernel.S", "problem.json", "receipt.json"}
    entries = list(islice(directory.iterdir(), 7))
    if set(manifest.get("files", {})) != expected or {p.name for p in entries} != expected | {"manifest.json"}:
        raise ValueError("artifact file inventory changed")
    for name in expected:
        path = directory / name
        if path.is_symlink() or not path.is_file() or path.stat().st_size > limit:
            raise ValueError("invalid artifact file")
        row = manifest["files"][name]
        if not isinstance(row, dict) or set(row) != {"sha256", "bytes"}:
            raise ValueError("invalid artifact file descriptor")
        integer(row["bytes"], 1, limit, "artifact file bytes")
        if row != {"sha256": file_hash(path, limit), "bytes": path.stat().st_size}:
            raise ValueError("artifact bytes changed")
    problem = _validated(_read_problem(directory / "problem.json"))
    if limits(problem) is not bound:
        raise ValueError("artifact problem profile changed")
    check = _checker(problem).check
    code = _code(directory / "kernel.bin", bound)
    receipt = _read(directory / "receipt.json", problem)
    _receipt(receipt, bound)
    if (receipt.get("schema") != "zeno-fcis/machine-receipt/1" or receipt.get("authority") != "none"
            or receipt.get("problem_sha256") != digest(canonical(problem))
            or receipt.get("code_sha256") != digest(code) or receipt.get("identity") != identity()
            or receipt.get("verification", {}).get("status") != "equivalent"):
        raise ValueError("artifact receipt binding changed")
    with (directory / "kernel.o").open("rb") as stream:
        object_bytes = stream.read(limit + 1)
    if (manifest.get("target") != problem["target"] or manifest.get("problem_sha256") != receipt["problem_sha256"]
            or object_bytes != elf_object(problem["target"], code, bound)):
        raise ValueError("artifact target/object correspondence changed")
    with (directory / "kernel.S").open("rb") as stream:
        assembly_bytes = stream.read(limit + 1)
    if assembly_bytes != assembly_source(code):
        raise ValueError("artifact assembly source correspondence changed")
    fresh = check(problem, code, timeout_ms=timeout_ms)
    if fresh["status"] != "equivalent":
        return {"status": "inconclusive", "reason": "artifact did not recheck", "verification": fresh}
    if fresh != receipt["verification"] or fresh["cost"] != manifest["cost"]:
        raise ValueError("artifact cost binding changed")
    return {"status": "replayed", "target": problem["target"], "code_sha256": digest(code),
            "verification": fresh, "authority": "none"}
