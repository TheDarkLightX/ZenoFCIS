"""Retry recorded inconclusive operator candidates without changing their contracts.

CLI invocations acquire the supplied heavy lock, or share the caller's explicit
serial batch lock. The prior run, output,
library and per-query budget are explicit inputs; old evidence is never edited.
This is an evidence driver, not a checker or a search implementation.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import shutil
import subprocess
import sys
import time

from build_operator_library import ROOT, sha, write
from tools.machine_code import session


class LockedCommands:
    def __init__(self, output, lock, solver_ms, already_locked=False, overhead_seconds=60):
        self.output, self.lock, self.solver_ms = output, lock, solver_ms
        self.already_locked = already_locked
        if overhead_seconds <= 0:
            raise ValueError("command overhead must be positive")
        self.overhead_seconds = overhead_seconds
        self.count = 0
        (output / "commands").mkdir()

    def run(self, *arguments):
        self.count += 1
        # Profile 4 may ask a precondition and a failure query. Allow both,
        # plus caller-adjustable front-end/host overhead. Its default retains
        # the first-run driver's 60 s command envelope in addition to queries.
        command_seconds = self.overhead_seconds + 2 * self.solver_ms / 1000
        prefix = [] if self.already_locked else ["flock", str(self.lock), "nice", "-n", "10", "taskset", "-c", "0-11"]
        cmd = [*prefix, "timeout", str(command_seconds), sys.executable, "-B", "-m",
               "tools.machine_code.run", *map(str, arguments)]
        start = time.monotonic()
        stamp = datetime.now(timezone.utc).isoformat()
        done = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True)
        try:
            result = json.loads(done.stdout)
        except json.JSONDecodeError:
            result = {"status": "inconclusive", "reason": "command-did-not-return-json"}
        log = self.output / "commands" / f"{self.count:04d}.json"
        write(log, {"command": cmd, "cwd": str(ROOT), "started_utc": stamp,
                    "wall_seconds_including_lock_wait": time.monotonic() - start,
                    "command_timeout_seconds_after_lock": command_seconds,
                    "solver_ms_per_query": self.solver_ms,
                    "external_batch_lock": str(self.lock) if self.already_locked else None,
                    "exit": done.returncode, "stdout": done.stdout, "stderr": done.stderr})
        return result, str(log.relative_to(self.output)), done.returncode


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prior", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--library", required=True, type=Path)
    parser.add_argument("--lock", required=True, type=Path)
    parser.add_argument("--solver-ms", required=True, type=int)
    parser.add_argument("--command-overhead-seconds", type=int, default=60,
                        help="positive allowance beyond two solver queries; default retains the prior 60 s driver envelope")
    parser.add_argument("--case", action="append", default=[], help="operation.arch; omitted: every unresolved pair")
    parser.add_argument("--batch-lock-held", action="store_true",
                        help="caller wraps this entire serial driver in flock, nice -n 10 and taskset -c 0-11")
    args = parser.parse_args()
    # The owner's second-run query ceiling is 300 s. Never clamp silently.
    if not 5000 < args.solver_ms <= 300000:
        parser.error("retry solver budget must be above the prior 5000 ms and at most the owner's 300000 ms ceiling")
    if args.command_overhead_seconds <= 0:
        parser.error("command overhead must be positive")
    prior, out, library = args.prior.resolve(), args.out.resolve(), args.library.resolve()
    old = json.loads((prior / "summary.json").read_text())
    binding = session.identity()
    if binding != old["identity"]:
        raise ValueError("prior checker/proposer/solver identity differs; review drift before retrying")
    pending = [c for c in old["cases"] if c["status"] != "checked"]
    keys = {c["operation"] + "." + c["arch"] for c in pending}
    if set(args.case) - keys:
        parser.error("selected case is not an unresolved prior pair")
    out.mkdir()
    commands = LockedCommands(out, args.lock.resolve(), args.solver_ms, args.batch_lock_held,
                              args.command_overhead_seconds)
    report = {"schema": "operator-library-retry/1", "source_head": subprocess.check_output(
        ["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip(),
        "prior_summary_sha256": sha((prior / "summary.json").read_bytes()),
        "identity": binding, "solver_ms_per_query": args.solver_ms,
        "selection": "fewest body instructions, then bytes, among prior admitted candidates",
        "authority": "none", "cases": [], "status": "in-progress"}
    write(out / "summary.json", report)
    for case in pending:
        key = case["operation"] + "." + case["arch"]
        if args.case and key not in args.case:
            continue
        eligible = [a for a in case["attempts"] if a.get("status") == "inconclusive" and "cost" in a]
        chosen = min(eligible, key=lambda a: (a["cost"]["instructions"], a["cost"]["bytes"]))
        source = prior / "cases" / key / chosen["candidate"]
        folder = out / key
        folder.mkdir()
        for filename in ("problem.json", "code.bin", "proposal.json"):
            shutil.copyfile(source / filename, folder / filename)
        code = (folder / "code.bin").read_bytes()
        if sha(code) != chosen["code_sha256"]:
            raise ValueError("prior candidate bytes differ: " + key)
        row = {"operation": case["operation"], "arch": case["arch"], "target": case["target"],
               "candidate": chosen["candidate"], "cost": chosen["cost"],
               "scratch_words": chosen["scratch_words"], "code_sha256": sha(code),
               "problem_file_sha256": sha((folder / "problem.json").read_bytes()),
               "solver_ms_per_query": args.solver_ms, "commands": []}
        report["cases"].append(row)
        opened, log, rc = commands.run("open", "--problem", folder / "problem.json", "--session", folder / "session")
        row["commands"].append(log)
        if rc or opened.get("status") != "opened":
            raise ValueError("cannot open retry session: " + log)
        verdict, log, rc = commands.run("candidate", "--session", folder / "session", "--proposal",
                                        folder / "proposal.json", "--solver-ms", args.solver_ms)
        row["commands"].append(log)
        row.update(status=verdict["status"], verification=verdict.get("verification", verdict), candidate_exit=rc)
        if verdict["status"] == "equivalent" and rc == 0:
            entry = "op-" + case["operation"].replace("_", "-") + "-" + case["arch"]
            for command in [
                ("emit", "--session", folder / "session", "--out", folder / "artifact"),
                ("replay", "--artifact", folder / "artifact"),
                ("library", "add", "--artifact", folder / "artifact", "--dir", library,
                 "--name", entry, "--summary", f"{case['operation']}: {chosen['candidate']}; checked retry.",
                 "--route", "proposal")]:
                result, log, rc = commands.run(*command, "--solver-ms", args.solver_ms)
                row["commands"].append(log)
                if rc or result.get("status") not in ("emitted", "replayed", "added"):
                    row.update(status="qualification-incomplete", failed_stage=result)
                    write(out / "summary.json", report)
                    raise ValueError("qualification did not finish: " + log)
            row.update(status="checked", entry=entry, artifact=str((folder / "artifact").relative_to(out)))
        elif verdict["status"] == "inconclusive":
            # The owner's requested next route is probed, not assumed to work.
            result, log, rc = commands.run("search", "--session", folder / "session",
                "--solver-ms", args.solver_ms, "--deadline-ms", args.solver_ms)
            row["commands"].append(log)
            row["search"] = {"exit": rc, "result": result}
        print(key, row["candidate"], row["status"], row["verification"].get("reason", ""), flush=True)
        write(out / "summary.json", report)
    report["status"] = "attempted-all-selected"
    report["checked_count"] = sum(c["status"] == "checked" for c in report["cases"])
    write(out / "summary.json", report)
    print("FINISHED", len(report["cases"]), "retried; checked", report["checked_count"], flush=True)


if __name__ == "__main__":
    main()
