#!/usr/bin/env python3
"""Generated resource-cost ladder. Run the entire command under the shared lock.

These observations measure preparation, finite sampling and I/O. They neither
prove an optimum nor grant acceptance authority. Each case runs in a new process
with the requested cost settings and the owner's eight-GB address-space cap.
"""
from __future__ import annotations
import argparse
import json
import os
from pathlib import Path
import resource
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
MEMORY_CAP_BYTES = 8_000_000_000  # Owner's measurement cap, decimal GB.
FACTORS = (1, 4, 16)  # Geometric observations expose growth, without claiming a knee outside this ladder.


def timed(name, function, rows, **dimensions):
    began = time.perf_counter()
    result = function()
    rows.append(dict(name=name, seconds=time.perf_counter() - began, result=result, **dimensions))


def worker(case, scale, work):
    resource.setrlimit(resource.RLIMIT_AS, (MEMORY_CAP_BYTES, MEMORY_CAP_BYTES))
    sys.path.insert(0, str(ROOT / "tools"))
    from machine_code import costs, model, targets
    rows = []
    p = {"schema": model.SCHEMA, "target": model.TARGETS[0], "inputs": ["x", "y"],
         "expression": ["add", ["input", "x"], ["input", "y"]],
         "grammar": [["lea", "rax", "rdi", "rsi", 1]], "max_instructions": 1, "objective": "bytes"}
    if case == "sampling":
        from machine_code import index, diagnose, footprint, native
        import z3
        timed("index-probes", lambda: len(index.probes(2)), rows, probes=costs.VALUES["INDEX_PROBES"])
        code = targets.encode_program(p["target"], p["grammar"], model.limits(p))
        timed("diagnostic-samples", lambda: diagnose._generic_failure(p, code, ()) is None, rows,
              samples=costs.VALUES["DIAGNOSTIC_SAMPLES"])
        z = z3.Context()
        final = {"r": z3.BitVec("r", 64, ctx=z) + 1}
        timed("footprint-fingerprint", lambda: len(footprint._fingerprint(z3, z, final)), rows,
              samples=costs.VALUES["FINGERPRINT_SAMPLES"])
        timed("native-register-vectors", lambda: sum(map(len, native.vectors(6, "caps-measurement"))), rows,
              random_vectors=costs.VALUES["NATIVE_RANDOM_STATES"], edge_vectors=costs.VALUES["NATIVE_EDGE_VECTORS"])
    elif case == "models":
        from machine_code import native4, profile4
        problem = {"schema": profile4.SCHEMA, "target": profile4.X86, "features": [], "inputs": ["x"],
                   "regions": [], "tables": [], "let": [], "requires": [["eq", "x", "x"]], "outputs": ["x"],
                   "memory": {}, "secret": [], "grammar": "admitted", "max_instructions": 1, "objective": "bytes"}
        problem = profile4.validate_problem(problem)
        dag = profile4.Dag(problem)
        timed("precondition-models", lambda: len(native4._topup(problem, dag, [], "caps-measurement")), rows,
              models=costs.VALUES["NATIVE_TOPUP"], milliseconds=costs.VALUES["NATIVE_TOPUP_MS"],
              random_bit_constraints=costs.VALUES["NATIVE_TOPUP_BITS"])
    elif case == "record":
        from machine_code import realize
        size = scale * (1 << 20)
        record = {"measurement_padding": "x" * size}
        path = work / "record.json"
        timed("record-write", lambda: (realize.write_record(path, record), path.stat().st_size)[1], rows, payload_bytes=size)
        timed("record-read", lambda: len(realize.read_record(path)["measurement_padding"]), rows, payload_bytes=size)
    elif case == "session":
        from machine_code import session, verify
        count = scale * 8
        problem = dict(p, schema=model.BUDGET_SCHEMAS[model.SCHEMA], expression=["const", "1"],
                       grammar=[["imm", "rax", "1"]], max_instructions=model.BUDGET_MAX_BODY_INSTRUCTIONS)
        code = targets.encode_program(problem["target"], problem["grammar"] * problem["max_instructions"], model.limits(problem))
        problem_path = work / "problem.json"
        problem_path.write_bytes(model.canonical(problem))
        directory = work / "session"
        session.open_session(problem_path, directory)
        proposal = work / "proposal.json"
        def submit_all():
            for i in range(count):
                proposal.write_bytes(model.canonical({"schema": "zeno-fcis/machine-proposal/1", "code_hex": code.hex(),
                    "provenance": {"kind": "local-search", "name": "caps-measurement", "note": str(i)}}))
                verdict = session.submit(directory, proposal)
                if verdict["status"] != "equivalent":
                    raise RuntimeError(verdict)
            return sum(p.stat().st_size for p in directory.iterdir())
        timed("session-append-and-readback", submit_all, rows, events=count, instructions=problem["max_instructions"])
    elif case == "process":
        from machine_code import bench, native, native4
        gcc = bench.compiler()[0]
        if not gcc:
            raise RuntimeError("gcc is required to measure process allowances")
        (work / "small.c").write_text("int main(void) { return 0; }\n")
        for name, runner in (("native-process", native._run), ("extended-process", bench._run), ("v4-process", native4._run)):
            def run(runner=runner):
                try:
                    runner([gcc, "small.c", "-o", "small"], work)
                    return "completed"
                except subprocess.TimeoutExpired:
                    return "timed-out"
            timed(name, run, rows, milliseconds=costs.VALUES["NATIVE_PROCESS_MS"])
    else:
        raise ValueError(case)
    return {"case": case, "scale": scale, "rows": rows, "memory_cap_bytes": MEMORY_CAP_BYTES,
            "peak_rss_kib": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
            "costs": dict(costs.VALUES), "authority": "none"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path)
    parser.add_argument("--work", type=Path, required=True)
    parser.add_argument("--case", choices=("sampling", "models", "record", "session", "process"))
    parser.add_argument("--scale", type=int, default=1)
    args = parser.parse_args()
    if args.case:
        print(json.dumps(worker(args.case, args.scale, args.work), sort_keys=True))
        return
    if args.out is None or args.out.exists() or args.work.exists():
        parser.error("give a new --out file and a new --work directory")
    args.work.mkdir(parents=True)
    observations = []
    for case in ("sampling", "models", "record", "session", "process"):
        for scale in FACTORS:
            work = args.work / f"{case}-{scale}"
            work.mkdir()
            env = dict(os.environ)
            values = {}
            if case == "sampling":
                values = {"INDEX_PROBES": 64 * scale, "DIAGNOSTIC_SAMPLES": 64 * scale,
                          "FINGERPRINT_SAMPLES": 4 * scale, "NATIVE_RANDOM_STATES": 4096 * scale,
                          "NATIVE_EDGE_VECTORS": 4096 * scale}
            elif case == "models":
                values = {"NATIVE_TOPUP": 64 * scale}
            elif case == "record":
                values = {"RECORD_BYTES": scale * (1 << 20) + 1024}
            elif case == "session":
                values = {"SESSION_EVENTS": 8 * scale, "SESSION_BYTES": 64 << 20}
            elif case == "process":
                values = {"NATIVE_PROCESS_MS": scale * 10, "EXTENDED_PROCESS_MS": scale * 10}
            env.update({"ZENO_FCIS_MACHINE_" + key: str(value) for key, value in values.items()})
            result = subprocess.run([sys.executable, "-B", str(Path(__file__).resolve()), "--case", case,
                                     "--scale", str(scale), "--work", str(work)],
                                    env=env, capture_output=True, text=True, cwd=ROOT)
            if result.returncode:
                raise RuntimeError(f"{case}/{scale} failed: {result.stderr}")
            observation = json.loads(result.stdout)
            observations.append(observation)
            print(json.dumps({"case": case, "scale": scale, "rows": observation["rows"]}), flush=True)
    args.out.write_text(json.dumps({"observations": observations, "authority": "none"}, indent=2) + "\n")


if __name__ == "__main__":
    main()
