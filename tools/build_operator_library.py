"""Import supplied rustc copies, then supplied templates, through the existing CLI.

Run offline under packet/RULES.md's heavy lock. This is a proposer/evidence
driver, not a checker. The packet is an explicit input; no historical build
script's main function is invoked and no historical checker is imported.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools.machine_code import profile4, session, verify4

# Allows front-end work and two five-second queries (precondition and failure),
# while preventing a stuck command from consuming the whole active-work budget.
COMMAND_TIMEOUT_SECONDS = 60


def sha(data):
    return hashlib.sha256(data).hexdigest()


def write(path, value):
    path.write_text(json.dumps(value, indent=1, sort_keys=True) + "\n")


def packet_modules(packet):
    sys.path.insert(0, str(packet / "tools"))
    import build_kernels
    # These modules only define functions at import. Redirect their model import
    # to the current checkout before importing either template dependency.
    build_kernels.V4_SNAPSHOT = ROOT
    import templates
    if Path(templates.verify4.__file__).resolve() != Path(verify4.__file__).resolve():
        raise ValueError("template decoder is not from this checkout")
    return templates, templates.opspec


class Commands:
    def __init__(self, output):
        self.output, self.count = output, 0
        (output / "commands").mkdir()

    def run(self, *arguments):
        cmd = [sys.executable, "-B", "-m", "tools.machine_code.run", *map(str, arguments)]
        self.count += 1
        start = time.monotonic()
        # A solver query has its own budget. This outer limit also bounds
        # parsing, hashing and up to two queries for non-vacuous preconditions.
        done = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, timeout=COMMAND_TIMEOUT_SECONDS)
        path = self.output / "commands" / f"{self.count:04d}.json"
        record = {"command": cmd, "cwd": str(ROOT), "exit": done.returncode,
                  "seconds": time.monotonic() - start, "stdout": done.stdout, "stderr": done.stderr}
        write(path, record)
        result = json.loads(done.stdout)
        return result, str(path.relative_to(self.output)), done.returncode


def admission(problem, code):
    try:
        ins = verify4.decode(problem["target"], code, limits=verify4.V4)
        verify4.admit(problem, ins)
        return {"status": "admitted", "cost": {"instructions": len(ins) - 1, "bytes": len(code)}}
    except ValueError as error:
        return {"status": "refused", "reason": str(error)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--packet", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--library", type=Path, required=True)
    parser.add_argument("--solver-ms", type=int, default=5000)
    parser.add_argument("--seconds", type=int, default=1800,
                        help="active work budget, excluding time waiting for the external lock")
    args = parser.parse_args()
    if args.solver_ms <= 0 or args.seconds <= 0:
        parser.error("budgets must be positive")
    packet, out, library = args.packet.resolve(), args.out.resolve(), args.library.resolve()
    out.mkdir()
    library.mkdir()
    (out / "cases").mkdir()
    commands = Commands(out)
    start = time.monotonic()
    templates, opspec = packet_modules(packet)
    copied = json.loads((packet / "records/kernels.json").read_text())
    old_templates = json.loads((packet / "records/templates.json").read_text())
    provenance = {"source_commit": copied["sources"]["commit"], "sources": copied["sources"],
                  "builds": copied["builds"], "tools": copied["tools"],
                  "input_sha256": {str(p.relative_to(packet)): sha(p.read_bytes()) for p in
                                   [packet / "records/kernels.json", packet / "records/templates.json",
                                    *sorted((packet / "tools").glob("*.py"))]},
                  "copies": {}}
    summary = {"schema": "operator-library-build/1", "source_head": subprocess.check_output(
        ["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip(),
        "identity": session.identity(), "solver_ms": args.solver_ms,
        "budget_seconds": args.seconds, "cases": [], "authority": "none"}
    write(out / "inputs.json", provenance)
    order = {"cast": 0, "compare": 0, "logic": 0, "select": 0, "add/sub": 1, "legacy 0/1": 2,
             "mul": 3, "div": 4, "mul_div": 5, "products_ge": 6}
    for op in sorted(opspec.OPS, key=lambda o: (order[o.family], o.name)):
        for arch in ("x86", "rv64"):
            if time.monotonic() - start >= args.seconds:
                raise TimeoutError("active build budget exhausted; partial summary retained")
            key = f"{op.name}.{arch}"
            folder = out / "cases" / key
            folder.mkdir()
            problem = json.loads((packet / "records/problems" / (key + ".json")).read_text())
            if problem != opspec.problem(op, problem["target"]):
                raise ValueError(f"specification generator differs from supplied problem: {key}")
            profile4.validate_problem(problem)
            row = {"operation": op.name, "operands": op.operands, "result": op.result,
                   "target": problem["target"], "arch": arch, "attempts": [], "copies": [],
                   "status": "unchecked", "minimal": False}
            summary["cases"].append(row)
            candidates = []
            seen = set()
            provenance["copies"][key] = {}
            for variant in ("release", "inlined"):
                record = copied["kernels"][op.name][arch][variant]
                code = bytes.fromhex(record["code_hex"])
                if sha(code) != record["sha256"] or len(code) != record["bytes"]:
                    raise ValueError(f"copied bytes differ from packet hash or size: {key}/{variant}")
                saved = {k: record[k] for k in ("code_hex", "sha256", "bytes", "relocations", "closure")}
                provenance["copies"][key][variant] = saved
                admitted = admission(problem, code)
                if record["relocations"]:
                    admitted = {"status": "refused", "reason": "UnresolvedRelocations",
                                "decoder": admitted}
                row["copies"].append({"variant": variant, "sha256": sha(code), **admitted})
                if admitted["status"] == "admitted" and code not in seen:
                    candidates.append(("copied-" + variant, problem, code, admitted["cost"], 0))
                seen.add(code)
            candidates.sort(key=lambda c: (c[3]["instructions"], c[3]["bytes"]))

            def attempt(candidate):
                name, spec, code, cost, scratch = candidate
                directory = folder / name
                directory.mkdir()
                write(directory / "problem.json", spec)
                (directory / "code.bin").write_bytes(code)
                write(directory / "proposal.json", {
                    "schema": "zeno-fcis/machine-proposal/1", "code_hex": code.hex(),
                    "provenance": {"kind": "local-search", "name": name,
                                   "note": "Deterministic selection from supplied rustc copies/templates; "
                                           "no instruction search. See inputs.json for source hashes."}})
                evidence = {"candidate": name, "code_sha256": sha(code), "cost": cost,
                            "scratch_words": scratch, "commands": []}
                row["attempts"].append(evidence)
                result, log, rc = commands.run("open", "--problem", directory / "problem.json",
                                               "--session", directory / "session")
                evidence["commands"].append(log)
                if rc or result["status"] != "opened":
                    raise ValueError(f"cannot open session: {key}: {result}")
                result, log, rc = commands.run("candidate", "--session", directory / "session",
                                               "--proposal", directory / "proposal.json",
                                               "--solver-ms", args.solver_ms)
                evidence["commands"].append(log)
                evidence["status"] = result["status"]
                evidence["verification"] = result.get("verification", result)
                if result["status"] != "equivalent":
                    print(key, name, result["status"], flush=True)
                    return False
                if rc:
                    raise ValueError(f"equivalent command failed: {key}")
                entry_name = "op-" + op.name.replace("_", "-") + "-" + arch
                for cmd in [
                    ("emit", "--session", directory / "session", "--out", directory / "artifact"),
                    ("replay", "--artifact", directory / "artifact"),
                    ("library", "add", "--artifact", directory / "artifact", "--dir", library,
                     "--name", entry_name, "--summary", f"{op.name}: {name}; value and refusal in out memory.",
                     "--route", "proposal")]:
                    result, log, rc = commands.run(*cmd, "--solver-ms", args.solver_ms)
                    evidence["commands"].append(log)
                    if rc or result["status"] not in ("emitted", "replayed", "added"):
                        raise ValueError(f"qualification stage failed: {key}: {result}")
                row.update(status="checked", selected=name, cost=cost, scratch_words=scratch,
                           entry=entry_name, artifact=str((directory / "artifact").relative_to(out)))
                print(key, name, "checked", cost, flush=True)
                return True

            for candidate in candidates:
                if attempt(candidate):
                    break
            if row["status"] != "checked":
                generated = []
                for name, family, fx, fr, sx, sr, features in templates.candidates(op):
                    scratch, fn, klass = (sx, fx, templates.X86) if arch == "x86" else (sr, fr, templates.RV)
                    kernel = klass(op, scratch)
                    fn(op, kernel)
                    code = templates.assemble(arch, kernel.lines, folder / name)
                    expected = old_templates["kernels"][op.name][name][arch]["code_sha256"]
                    if sha(code) != expected:
                        raise ValueError(f"regenerated template differs from supplied hash: {key}/{name}")
                    spec = templates.problem_for(op, arch, scratch, features)
                    # The only specification changes permitted are declared
                    # CPU features and zeroed scratch after the original results.
                    original = json.loads(json.dumps(spec))
                    original["regions"][1]["words"] -= scratch
                    original["memory"]["out"] = original["memory"]["out"][:op.out_words]
                    original["features"] = problem["features"]
                    if original != problem:
                        raise ValueError(f"template changed operation semantics: {key}/{name}")
                    admitted = admission(spec, code)
                    if admitted["status"] != "admitted":
                        row["attempts"].append({"candidate": name, **admitted})
                    else:
                        generated.append((name, spec, code, admitted["cost"], scratch))
                generated.sort(key=lambda c: (c[3]["instructions"], c[3]["bytes"]))
                for candidate in generated:
                    if attempt(candidate):
                        break
            summary["seconds"] = time.monotonic() - start
            write(out / "summary.json", summary)
            write(out / "inputs.json", provenance)
    summary["status"] = "attempted-all"
    write(out / "summary.json", summary)
    print("FINISHED", len(summary["cases"]), "cases; checked",
          sum(r["status"] == "checked" for r in summary["cases"]), flush=True)


if __name__ == "__main__":
    main()
