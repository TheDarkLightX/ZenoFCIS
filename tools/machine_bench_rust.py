"""Measure a replayed profile-4 x86 artifact against an explicit Rust reference.

The caller must replay the artifact first. The reference is supplied source,
not a proved baseline. Both functions must agree with the profile's integer
reference on the retained vectors before the harness emits any timing rows.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import statistics
import struct
import subprocess

from tools.bench_operator_library import HARNESS
from tools.machine_code import native4, profile4, verify4
from tools.machine_code.bench import _cpu


def interface(problem):
    """Only the two explicitly implemented C ABIs; no inferred smaller profile."""
    if problem["target"] != profile4.X86:
        raise ValueError("Rust timing requires an x86-64 profile-4 artifact")
    if problem["requires"] or problem["tables"]:
        raise ValueError("Rust timing does not implement constrained inputs or constant tables")
    if (len(problem["inputs"]) == 1 and not problem["regions"]
            and len(problem["outputs"]) == 1 and not problem["memory"]):
        return "word", 1, 1
    regions = problem["regions"]
    if (not problem["inputs"] and not problem["outputs"] and len(regions) == 2
            and regions[0]["base"] == "rdi" and regions[0]["access"] == "read-only"
            and regions[1]["base"] == "rsi" and regions[1]["access"] == "read-write"):
        output_name = regions[1]["name"]

        def reads_output(node):
            return isinstance(node, list) and (
                node[:2] == ["initial", output_name] or any(reads_output(n) for n in node))

        if any(reads_output(n) for _, n in problem["let"]) or any(
                reads_output(n) for n in problem["memory"][output_name]):
            raise ValueError("Rust timing requires an output independent of its initial contents")
        return "memory", regions[0]["words"], regions[1]["words"]
    raise ValueError("Rust timing supports u64(u64) or void(const u64*, u64*) with two regions")


def wrappers(kind):
    if kind == "word":
        declarations = "extern uint64_t zeno_kernel(uint64_t), zeno_baseline(uint64_t);\n"
        body = "out[0] = FUNCTION(a[0]);"
    else:
        declarations = "extern void zeno_kernel(const uint64_t*, uint64_t*);\nextern void zeno_baseline(const uint64_t*, uint64_t*);\n"
        body = "FUNCTION(a, out);"
    return "#include <stdint.h>\n" + declarations + "\n".join(
        f"void {name}(const uint64_t *a, uint64_t *out) {{ {body.replace('FUNCTION', symbol)} }}"
        for name, symbol in (("candidate", "zeno_kernel"), ("baseline", "zeno_baseline"))) + "\n"


def measure(problem, artifact, output, source, rustc, iterations, repeats, gcc):
    kind, arguments, outputs = interface(problem)
    missing = [f for f in problem["features"] if native4.FEATURE_FLAGS[f] not in native4.host_features()]
    if missing:
        return {"status": "refused", "reason": "CPU lacks declared features", "features": missing}
    source = Path(source).resolve()
    # A rustup proxy picks its tool from argv[0], so resolving its symlink yields rustup itself. Pin and run the
    # selected toolchain's own compiler, found through its sysroot.
    sysroot = subprocess.run([str(rustc), "--print", "sysroot"], capture_output=True, text=True, check=True).stdout
    rustc = (Path(sysroot.strip()) / "bin" / "rustc").resolve()
    source_bytes = source.read_bytes()
    compiler_bytes = rustc.read_bytes()
    output = output.resolve()
    output.mkdir(mode=0o700)
    sha = lambda b: hashlib.sha256(b).hexdigest()
    commands = []

    def run(cmd):
        # An explicit caller budget bounds compilation and execution. No
        # subprocess inherits an unrelated smaller-profile instruction limit.
        done = subprocess.run(list(map(str, cmd)), cwd=output, capture_output=True,
                              text=True, check=False)
        commands.append({"command": list(map(str, cmd)), "exit": done.returncode,
                         "stdout": done.stdout, "stderr": done.stderr})
        (output / "commands.json").write_text(json.dumps(commands, indent=1) + "\n")
        if done.returncode:
            raise ValueError("Rust benchmark command failed; see " + str(output / "commands.json"))
        return done.stdout

    (output / "baseline.rs").write_bytes(source_bytes)
    (output / "wrappers.c").write_text(wrappers(kind))
    harness = HARNESS.replace("ARG_WORDS", str(arguments)).replace("OUT_WORDS", str(outputs)).replace(
        "RESULT_WORDS", str(outputs)).replace("FIRST_BOOL", "0")
    # Caller regions stay outside the stack, matching the artifact premise.
    # This harness is serial; each invocation resets its exclusively owned
    # buffers before timing. The first-run harness remains unchanged.
    harness = harness.replace("uint64_t a[A], out[O], sum=0;",
                              "static uint64_t a[A], out[O]; uint64_t sum=0;")
    harness = harness.replace("uint64_t a[A], output[O+2];", "static uint64_t a[A], output[O+2];")
    harness = harness.replace("uint64_t a[A], b[A], x[O], y[O];", "static uint64_t a[A], b[A], x[O], y[O];")
    (output / "harness.c").write_text(harness)
    code = (artifact / "kernel.bin").read_bytes()
    dag = profile4.Dag(problem)
    instructions = verify4.decode(problem["target"], code, limits=verify4.V4)
    accesses = verify4.admit(problem, instructions)
    rows, counts = native4.states(problem, dag, instructions, accesses, sha(code))
    if not rows or any(counts[k] for k in ("filtered_by_requires", "skipped_unsafe", "skipped_undefined")):
        raise ValueError("Rust benchmark vectors are empty or invalid")
    with (output / "vectors.bin").open("wb") as stream:
        stream.write(struct.pack("<Q", len(rows)))
        for inputs, initial, want, final in rows:
            if kind == "word":
                words = [inputs[problem["inputs"][0]], want[0]]
            else:
                words = initial[problem["regions"][0]["name"]] + final[problem["regions"][1]["name"]]
            stream.write(struct.pack(f"<{arguments + outputs}Q", *words))
    compiler_version = run([rustc, "--version", "--verbose"])
    compile_command = [rustc, "--edition=2021", "--crate-type=lib", "--emit=obj",
                       "-C", "panic=abort", "-C", "opt-level=3", "baseline.rs", "-o", "baseline.o"]
    if problem["features"]:
        compile_command += ["-C", "target-feature=" + ",".join("+" + f for f in problem["features"])]
    run(compile_command)
    symbols = run(["/usr/bin/nm", "-S", "-P", "--defined-only", "baseline.o"])
    sizes = [int(line.split()[3], 16) for line in symbols.splitlines()
             if len(line.split()) == 4 and line.split()[:2] == ["zeno_baseline", "T"]]
    if len(sizes) != 1:
        raise ValueError("Rust baseline must export exactly one sized zeno_baseline function")
    (output / "baseline-disassembly.txt").write_text(run(
        ["/usr/bin/objdump", "-dr", "--disassemble=zeno_baseline", "baseline.o"]))
    run([gcc, "-O2", "-fno-lto", "-Wl,-z,noexecstack", "harness.c", "wrappers.c", "baseline.o",
         (artifact / "kernel.o").resolve(), "-o", "bench"])
    old_affinity = os.sched_getaffinity(0)
    # Use one already allowed CPU; restore the caller's affinity afterwards.
    os.sched_setaffinity(0, {min(old_affinity)})
    try:
        affinity = sorted(os.sched_getaffinity(0))
        load_start = os.getloadavg()
        result = json.loads(run([output / "bench", "vectors.bin", iterations, repeats]))
    finally:
        os.sched_setaffinity(0, old_affinity)
    medians = [statistics.median(row[i] for row in result["rows"]) for i in range(4)]
    paired = [[r[0] / r[1], r[2] / r[3]] for r in result["rows"]]
    report = {"schema": "zeno-fcis/machine-rust-bench/1", "status": "measured", "authority": "none",
              "artifact": str(artifact.resolve()), "artifact_code_hex": code.hex(),
              "artifact_manifest_sha256": sha((artifact / "manifest.json").read_bytes()),
              "baseline_source_path": str(source), "baseline_source_sha256": sha(source_bytes),
              "baseline_object_sha256": sha((output / "baseline.o").read_bytes()),
              "baseline_function_bytes": sizes[0],
              "executable_sha256": sha((output / "bench").read_bytes()), "baseline_compiler": compiler_version,
              "baseline_compiler_sha256": sha(compiler_bytes), "baseline_compiler_path": str(rustc),
              "harness_compiler": run([gcc, "--version"]).splitlines()[0],
              "harness_compiler_sha256": sha(Path(gcc).resolve().read_bytes()),
              "measurement_sources_sha256": {
                  "machine_bench_rust.py": sha(Path(__file__).read_bytes()),
                  "harness.c": sha((output / "harness.c").read_bytes()),
                  "wrappers.c": sha((output / "wrappers.c").read_bytes())},
              "interface": kind, "iterations": iterations, "repeats": repeats,
              "vectors": len(rows), "vector_counts": counts, "chain_vectors": result["chain_vectors"],
              "rows": result["rows"], "median_ticks": medians,
              "ratio_kernel_over_baseline": {"latency": medians[0] / medians[1], "throughput": medians[2] / medians[3]},
              "paired_ratio_range": {"latency": [min(r[0] for r in paired), max(r[0] for r in paired)],
                                     "throughput": [min(r[1] for r in paired), max(r[1] for r in paired)]},
              "environment": {"cpu": _cpu(), "affinity": affinity, "load_start": load_start, "load_end": os.getloadavg()},
              "scope": "Exact artifact replay precedes this measurement. Supplied Rust reference passes finite integer-reference "
                       "and feedback checks, not a proof. Paired RDTSC call costs include wrappers, input selection and "
                       "output reads on this CPU and load; no portable speedup or global optimality."}
    (output / "report.json").write_text(json.dumps(report, indent=1, sort_keys=True) + "\n")
    return report
