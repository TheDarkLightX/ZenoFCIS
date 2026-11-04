"""Optional second-solver confirmation of an "equivalent" verdict.

The profile checker builds its mismatch query in Z3 and decides. This module reruns that same check while recording
the query, then asks the pinned cvc5 (the version the formal-tools workflow pins, 1.3.3) the same SMT-LIB question.
An "equivalent" verdict is confirmed only when cvc5 also answers unsat. Any other answer, a timeout or a version
mismatch reports a disagreement, which callers treat as inconclusive. The SMT-LIB text is Z3's own rendering of the
query, so both solvers read one formula. This strengthens the solver part of the trusted base; it does not check the
instruction models or the encoding.
"""

from __future__ import annotations

from .costs import VALUES as COSTS

import hashlib
from pathlib import Path
import subprocess
import threading

from .model import is_v4

VERSION = "1.3.3"
# Options for the profile-4 confirmation: cvc5's aggressive extended rewriter as one preprocessing pass, a mode cvc5
# documents (`--ext-rew-prep=help`, for experts). It brings both sides of add, xor and rotate chains to one term, as
# Z3's simplifier does. Without it cvc5 1.3.3 ran out of 60 s on the 120-instruction BLAKE2b-style and 127-instruction
# table-lookup ladder kernels; with it, it answered unsat in 0.02 s and 21 s. A confirmation still needs exactly unsat.
V4_OPTIONS = ("--ext-rew-prep=agg",)
# Recording replaces the global z3.Solver class for one checker call; one lock serializes every such call, so an
# overlapping call can neither record another call's query nor restore a stale class.
_HOOK = threading.Lock()


def recorded_check(problem: dict, code: bytes, timeout_ms: int):
    """(the checker's verdict, every Z3 solver it built), recorded under the module lock."""
    import z3
    from .session import _checker
    recorded = []
    with _HOOK:
        original = z3.Solver

        class Recording(original):
            def __init__(self, *args, **kwargs):
                super().__init__(*args, **kwargs)
                recorded.append(self)
        z3.Solver = Recording
        try:
            verdict = _checker(problem).check(problem, code, timeout_ms=timeout_ms)
        finally:
            z3.Solver = original
    return verdict, recorded


def _version(cvc5: Path) -> str:
    banner = subprocess.run([str(cvc5), "--version"], capture_output=True, text=True, timeout=COSTS["VERSION_PROCESS_MS"] / 1000).stdout
    first = banner.splitlines()[0] if banner else ""
    prefix = "This is cvc5 version "
    return first[len(prefix):].split()[0] if first.startswith(prefix) else ""


def confirm(problem: dict, code: bytes, cvc5: Path, timeout_ms: int =COSTS["REPLAY_SOLVER_MS"]) -> dict:
    """The checker's verdict, plus cvc5's answer to the same query when the verdict is equivalent."""
    cvc5 = Path(cvc5)
    version = _version(cvc5)
    identity = {"name": "cvc5", "version": version,
                "sha256": hashlib.sha256(cvc5.read_bytes()).hexdigest() if cvc5.is_file() else None}
    if version != VERSION:
        return {"status": "inconclusive", "reason": f"SecondSolverVersion:{version or 'unreadable'}",
                "second_solver": identity}
    # Both solvers get the caller's time; the checkers refuse a time below 1 ms.
    limit = timeout_ms
    if is_v4(problem):
        return _confirm_v4(problem, code, cvc5, limit, identity)
    verdict, recorded = recorded_check(problem, code, limit)
    result = dict(verdict, second_solver=identity)
    if verdict.get("status") != "equivalent":
        return result
    if len(recorded) != 1:
        return dict(result, status="inconclusive", reason=f"SecondSolverQueryCount:{len(recorded)}")
    text = "(set-logic ALL)\n" + recorded[0].to_smt2()
    try:
        answer = subprocess.run([str(cvc5), "--lang=smt2", f"--tlimit={limit}"], input=text,
                                capture_output=True, text=True, timeout=(limit + COSTS["SOLVER_PROCESS_GRACE_MS"]) / 1000)
        reply = answer.stdout.strip().splitlines()[-1] if answer.stdout.strip() else answer.stderr.strip()[:COSTS["NOTE_CHARS"]]
    except subprocess.TimeoutExpired:
        reply = "timeout"
    identity["answer"] = reply
    identity["query_sha256"] = hashlib.sha256(text.encode()).hexdigest()
    if reply != "unsat":
        return dict(result, status="inconclusive", reason="SecondSolverDisagrees:" + reply)
    return result


def _confirm_v4(problem: dict, code: bytes, cvc5: Path, limit: int, identity: dict) -> dict:
    """Profile 4: the checker exports the exact SMT-LIB text Z3 solved; cvc5 must answer exactly unsat on it, exit 0
    and write nothing to stderr, and the text must have the digest the verdict records. Anything else is
    inconclusive. A vacuity witness is certified by replay inside the check, not here."""
    from . import verify4
    verdict, text = verify4.check(problem, code, timeout_ms=limit, export=True)
    result = dict(verdict, second_solver=identity)
    if verdict.get("status") != "equivalent":
        return result
    if text is None or hashlib.sha256(text.encode()).hexdigest() != verdict.get("query_sha256"):
        return dict(result, status="inconclusive", reason="SecondSolverQueryDigestMismatch")
    identity["options"] = list(V4_OPTIONS)
    try:
        answer = subprocess.run([str(cvc5), "--lang=smt2", *V4_OPTIONS, f"--tlimit={limit}"], input=text,
                                capture_output=True, text=True, timeout=(limit + COSTS["SOLVER_PROCESS_GRACE_MS"]) / 1000)
        lines = answer.stdout.strip().splitlines()
        reply = lines[-1] if lines else answer.stderr.strip()[:COSTS["NOTE_CHARS"]]
        clean = answer.returncode == 0 and lines == ["unsat"] and not answer.stderr.strip()
    except subprocess.TimeoutExpired:
        reply, clean = "timeout", False
    identity["answer"] = reply
    identity["query_sha256"] = verdict["query_sha256"]
    if not clean:
        return dict(result, status="inconclusive", reason="SecondSolverDisagrees:" + reply)
    return result
