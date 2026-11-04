"""Native runs of profile-4 kernels: x86 on this processor, RV64 under the pinned user-mode QEMU.

This executes; it never decides equivalence. Results and every caller-region word are compared with the problem's
integer reference (`profile4.Dag.expected`), not with the checker's model. States:

- only states for which `requires` evaluates to 1 under the integer reference: edge and pseudo-random states are
  filtered, then topped up with at most V4_NATIVE_TOPUP solver models under random bit constraints within
  V4_NATIVE_TOPUP_MS, each confirmed by the integer reference;
- a state the concrete model shows to reach an unsafe access or a division fault, or one where the specification is
  undefined, is skipped and counted (a kernel that checked as equivalent has none), so a runner never reads outside
  its buffers;
- constant regions are loaded from their table entries by the reference packing (`profile4.image_words`), never from
  the checker's packing, into read-only arrays;
- the declared CPU features must be present on this processor (lzcnt is reported as abm), or the run is not-run;
- zero valid states give not-run, never agreed.

RV64 kernels run under the pinned QEMU named by ZENO_FCIS_RV64_ORACLE (RV64_ORACLE.json), as emulator evidence, not
hardware; without it they are not-run.
"""

from __future__ import annotations

from .profile_bounds import WORD_BITS

from .costs import VALUES as COSTS

import os
from pathlib import Path
import random
import shutil
import struct
import subprocess
import time

from . import profile4, verify4
from .model import MASK, V4_NATIVE_TOPUP, V4_NATIVE_TOPUP_MS, limits
from .targets import elf_object

EDGE = (0, 1, 2, MASK, 1 << 63, (1 << 63) - 1, MASK - 1, 195)
# The same state counts as the profiles 1-3 native runs (native.py): edge states, then pseudo-random states.
EDGE_STATES = COSTS["NATIVE_EDGE_STATES"]
RANDOM_STATES = COSTS["NATIVE_RANDOM_STATES"]
FEATURE_FLAGS = {"adx": "adx", "bmi1": "bmi1", "bmi2": "bmi2", "lzcnt": "abm", "popcnt": "popcnt"}
SCOPE = ("Profile-4 native results compare every result word and every caller-region word with the problem's integer "
         "reference, on states that satisfy requires, with constant tables loaded from their entries; x86 on this "
         "processor, RV64 under the pinned QEMU (emulator, not hardware). Not a proof and not timing.")


def host_features() -> set:
    try:
        rows = Path("/proc/cpuinfo").read_text().splitlines()
    except OSError:
        return set()
    flags = next((row.split(":", 1)[1].split() for row in rows if row.startswith("flags")), [])
    return set(flags)


def _layout(problem):
    caller = [r for r in problem["regions"] if r["access"] != "constant"]
    return caller, [r for r in problem["regions"] if r["access"] == "constant"]


def _draw(problem, caller, draw):
    inputs = {name: draw() for name in problem["inputs"]}
    return inputs, {r["name"]: [draw() for _ in range(r["words"])] for r in caller}


def _topup(problem, dag, have, seed):
    """Up to V4_NATIVE_TOPUP states satisfying requires from solver models under random bit constraints."""
    import z3 as z
    context = z.Context()
    caller, _ = _layout(problem)
    variables = {n: z.BitVec("in_" + n, WORD_BITS, ctx=context) for n in problem["inputs"]}
    words = {r["name"]: [z.BitVec(f"w_{r['name']}_{j}", WORD_BITS, ctx=context) for j in range(r["words"])] for r in caller}
    env = dict(variables)
    env.update({("initial", n, j): t for n, ws in words.items() for j, t in enumerate(ws)})
    terms, _ = verify4.specification(z, context, dag, env, problem)
    requires = z.And([terms[i] == z.BitVecVal(1, 1, ctx=context) for i in dag.requires])
    pool = list(variables.values()) + [t for ws in words.values() for t in ws]
    rng, found = random.Random("topup:" + seed), []
    deadline = time.monotonic() + V4_NATIVE_TOPUP_MS / 1000
    while len(found) < V4_NATIVE_TOPUP and time.monotonic() < deadline and pool:
        solver = z.Solver(ctx=context)
        solver.set(timeout=max(1, int((deadline - time.monotonic()) * 1000)))
        solver.add(requires)
        for _ in range(COSTS["NATIVE_TOPUP_BITS"]):
            term, bit = rng.choice(pool), rng.randrange(WORD_BITS)
            solver.add(z.Extract(bit, bit, term) == z.BitVecVal(rng.getrandbits(1), 1, ctx=context))
        if solver.check() != z.sat:
            continue
        model = solver.model()
        value = lambda t: model.eval(t, model_completion=True).as_long()
        state = ({n: value(t) for n, t in variables.items()}, {n: [value(t) for t in ws] for n, ws in words.items()})
        if dag.satisfies(profile4.environment(problem, *state)) and state not in have and state not in found:
            found.append(state)
    return found


def states(problem, dag, instructions, accesses, seed):
    """(rows, counts): each row (inputs, caller words, expected results, expected caller words)."""
    caller, _ = _layout(problem)
    picker, rng = random.Random("edge:" + seed), random.Random("random:" + seed)
    drawn = ([_draw(problem, caller, lambda: picker.choice(EDGE)) for _ in range(EDGE_STATES)],
             [_draw(problem, caller, lambda: rng.getrandbits(WORD_BITS)) for _ in range(RANDOM_STATES)])
    counts = {"edge_vectors": 0, "random_vectors": 0, "solver_vectors": 0, "filtered_by_requires": 0,
              "skipped_unsafe": 0, "skipped_undefined": 0}
    kept = []
    for kind, batch in zip(("edge_vectors", "random_vectors"), drawn):
        for state in batch:
            if dag.satisfies(profile4.environment(problem, *state)):
                kept.append((kind, state))
            else:
                counts["filtered_by_requires"] += 1
    if problem["requires"]:
        kept += [("solver_vectors", s) for s in _topup(problem, dag, [s for _, s in kept], seed)]
    bases = {r["name"]: 0x100000 * (j + 1) for j, r in enumerate(problem["regions"])}
    rows = []
    for kind, (inputs, words) in kept:
        try:
            want, want_words = dag.expected(profile4.environment(problem, inputs, words))
        except profile4.Undefined:
            counts["skipped_undefined"] += 1
            continue
        try:
            verify4.execute(problem, instructions, accesses, {"inputs": inputs, "bases": bases, "registers": {},
                                                             "flags": {}, "regions": words})
        except verify4.Unsafe:
            counts["skipped_unsafe"] += 1
            continue
        counts[kind] += 1
        expected_words = {r["name"]: want_words.get(r["name"], words[r["name"]]) for r in caller}
        rows.append((inputs, words, want, expected_words))
    return rows, counts


def _arguments(problem):
    """Argument registers in order with what each carries: ("input", name) or ("region", index in regions)."""
    inputs, bases = profile4.registers(problem)
    order = profile4.ARGUMENTS[problem["target"]]
    carried = {register: ("input", name) for name, register in inputs.items()}
    carried.update({register: ("region", j) for j, r in enumerate(problem["regions"])
                    for name, register in [(r["name"], bases[r["name"]])]})
    count = 1 + max((order.index(r) for r in carried), default=-1)
    return [carried.get(order[k]) for k in range(count)]


def _x86_runner(problem) -> str:
    caller, _ = _layout(problem)
    outputs = len(problem["outputs"])
    arguments = _arguments(problem)
    lines = ["#include <stdint.h>", "#include <stdio.h>", "typedef struct { uint64_t r0, r1; } pair;",
             f"extern {'pair' if outputs == 2 else 'uint64_t'} zeno_kernel({', '.join(['uint64_t'] * len(arguments)) or 'void'});"]
    for j, r in enumerate(problem["regions"]):
        if r["access"] == "constant":
            words = profile4.image_words(problem, r)
            lines.append(f"static const uint64_t region{j}[{len(words)}] __attribute__((aligned(64))) = "
                         "{" + ",".join(f"{w}ULL" for w in words) + "};")
        else:
            lines.append(f"static uint64_t region{j}[{r['words']}] __attribute__((aligned(64)));")
    count_inputs = len(problem["inputs"])
    lines += ["int main(void) {", '    FILE *in = fopen("vectors.bin", "rb"), *out = fopen("results.bin", "wb");',
              f"    uint64_t count, a[{count_inputs + 1}];",
              "    if (!in || !out || fread(&count, 8, 1, in) != 1) return 2;",
              "    for (uint64_t k = 0; k < count; k++) {"]
    if count_inputs:
        lines.append(f"        if (fread(a, 8, {count_inputs}, in) != {count_inputs}) return 3;")
    for j, r in enumerate(problem["regions"]):
        if r["access"] != "constant":
            lines.append(f"        if (fread(region{j}, 8, {r['words']}, in) != {r['words']}) return 3;")
    passed = []
    for item in arguments:
        if item is None:
            passed.append("0")
        elif item[0] == "input":
            passed.append(f"a[{problem['inputs'].index(item[1])}]")
        else:
            passed.append(f"(uint64_t)(uintptr_t)region{item[1]}")
    lines.append(f"        {'pair' if outputs == 2 else 'uint64_t'} r = zeno_kernel({', '.join(passed)});")
    lines.append(f"        uint64_t words[2] = {{{'r.r0, r.r1' if outputs == 2 else 'r, 0'}}};")
    lines.append(f"        if ({outputs} && fwrite(words, 8, {outputs}, out) != {outputs}) return 4;")
    for j, r in enumerate(problem["regions"]):
        if r["access"] != "constant":
            lines.append(f"        if (fwrite(region{j}, 8, {r['words']}, out) != {r['words']}) return 4;")
    lines += ["    }", "    return fclose(out) ? 5 : 0;", "}"]
    return "\n".join(lines) + "\n"


def _rv64_program(problem, code, rows) -> str:
    """A static RV64 program: per state, copy the caller words in, call the kernel, store results and words."""
    caller, _ = _layout(problem)
    arguments = _arguments(problem)
    registers = profile4.ARGUMENTS[problem["target"]]
    outputs = len(problem["outputs"])
    in_block = 8 * (len(problem["inputs"]) + sum(r["words"] for r in caller))
    out_block = 8 * (outputs + sum(r["words"] for r in caller))
    lines = [".option norvc", ".text", ".globl _start", "_start:", "la s0, vectors", "la s1, results",
             f"li s2, {len(rows)}", "beqz s2, 9f", "1:"]
    at = 8 * len(problem["inputs"])
    for j, r in enumerate(problem["regions"]):
        if r["access"] != "constant":
            lines.append(f"la s3, region{j}")
            for w in range(r["words"]):
                lines += [f"li t1, {at + 8 * w}", "add t1, t1, s0", "ld t0, 0(t1)", f"sd t0, {8 * w}(s3)"]
            at += 8 * r["words"]
    for k, item in enumerate(arguments):
        if item is None:
            lines.append(f"li {registers[k]}, 0")
        elif item[0] == "input":
            lines.append(f"ld {registers[k]}, {8 * problem['inputs'].index(item[1])}(s0)")
        else:
            lines.append(f"la {registers[k]}, region{item[1]}")
    lines.append("call zeno_kernel")
    for k in range(outputs):
        lines.append(f"sd a{k}, {8 * k}(s1)")
    at = 8 * outputs
    for j, r in enumerate(problem["regions"]):
        if r["access"] != "constant":
            lines.append(f"la s3, region{j}")
            for w in range(r["words"]):
                lines += [f"ld t0, {8 * w}(s3)", f"li t1, {at + 8 * w}", "add t1, t1, s1", "sd t0, 0(t1)"]
            at += 8 * r["words"]
    lines += [f"li t0, {in_block}", "add s0, s0, t0", f"li t0, {out_block}", "add s1, s1, t0", "addi s2, s2, -1",
              "bnez s2, 1b", "9:", "la a1, results", f"li a2, {out_block * len(rows)}", "beqz a2, 3f",
              "2:", "li a0, 1", "li a7, 64", "ecall", "blez a0, 4f", "add a1, a1, a0", "sub a2, a2, a0", "bnez a2, 2b",
              "3:", "li a0, 0", "li a7, 93", "ecall", "4:", "li a0, 3", "li a7, 93", "ecall",
              ".balign 4", "zeno_kernel:"]
    lines += [".word " + hex(int.from_bytes(code[k:k + 4], "little")) for k in range(0, len(code), 4)]
    lines += [".section .rodata", ".balign 64"]
    for j, r in enumerate(problem["regions"]):
        if r["access"] == "constant":
            lines.append(f"region{j}: .quad " + ",".join(str(w) for w in profile4.image_words(problem, r)))
    lines += [".data", ".balign 64", "vectors:"]
    for inputs, words, _, _ in rows:
        values = [inputs[n] for n in problem["inputs"]] + [w for r in caller for w in words[r["name"]]]
        if values:
            lines.append(".quad " + ",".join(map(str, values)))
    for j, r in enumerate(problem["regions"]):
        if r["access"] != "constant":
            lines += [".balign 64", f"region{j}: .skip {8 * r['words']}"]
    lines += [".bss", ".balign 64", f"results: .skip {max(8, out_block * len(rows))}"]
    return "\n".join(lines) + "\n"


def _run(arguments, cwd, env=None, timeout=COSTS["EXTENDED_PROCESS_MS"] / 1000):
    result = subprocess.run(arguments, cwd=cwd, capture_output=True, timeout=timeout, check=False,
                            env=env or {"PATH": "/usr/bin:/bin", "LANG": "C", "LC_ALL": "C"})
    if result.returncode:
        raise ValueError(f"{Path(arguments[0]).name} exited {result.returncode}: "
                         f"{result.stderr.decode(errors='replace')[-COSTS["STDERR_CHARS"]:]}")
    return result.stdout


def _compare(problem, rows, data):
    caller, _ = _layout(problem)
    outputs = len(problem["outputs"])
    width = outputs + sum(r["words"] for r in caller)
    if len(data) != 8 * width * len(rows):
        return {"status": "error", "reason": "runner wrote a short result file"}
    mismatches, first = 0, None
    for index, (inputs, words, want, want_words) in enumerate(rows):
        values = list(struct.unpack_from(f"<{width}Q", data, 8 * width * index))
        actual, rest, final = values[:outputs], values[outputs:], {}
        for r in caller:
            final[r["name"]], rest = rest[:r["words"]], rest[r["words"]:]
        if actual != want or final != want_words:
            mismatches += 1
            if first is None:
                text = lambda vs: [str(v) for v in vs]
                first = {"inputs": {n: str(v) for n, v in inputs.items()},
                         "initial_regions": {n: text(v) for n, v in words.items()},
                         "expected": text(want), "actual": text(actual),
                         "expected_regions": {n: text(v) for n, v in want_words.items()},
                         "actual_regions": {n: text(v) for n, v in final.items()}}
    result = {"status": "agreed" if mismatches == 0 else "mismatch"}
    if mismatches:
        result.update(mismatches=mismatches, first_mismatch=first)
    return result


def execute(problem: dict, code: bytes, work: Path, seed: str) -> dict:
    """Run a profile-4 kernel natively (x86) or under the pinned QEMU (RV64) and compare with the integer reference."""
    problem = profile4.validate_problem(problem)
    target = problem["target"]
    try:
        instructions = verify4.decode(target, code, limits=verify4.V4)
        accesses = verify4.admit(problem, instructions)
    except ValueError as error:
        return {"status": "not-run", "reason": "kernel not admitted: " + str(error)}
    if target == profile4.X86:
        if shutil.which("gcc", path="/usr/bin:/bin") is None or os.uname().machine != "x86_64":
            return {"status": "not-run", "reason": "needs a Linux x86-64 host with gcc"}
        absent = [f for f in problem["features"] if FEATURE_FLAGS[f] not in host_features()]
        if absent:
            return {"status": "not-run", "reason": "this processor lacks " + ",".join(absent)}
    else:
        oracle = os.environ.get("ZENO_FCIS_RV64_ORACLE")
        if not oracle or not (Path(oracle) / "usr/bin/qemu-riscv64-static").is_file():
            return {"status": "not-run", "reason": "needs the pinned RV64 oracle (ZENO_FCIS_RV64_ORACLE)"}
    dag = profile4.compile_problem(problem)
    rows, counts = states(problem, dag, instructions, accesses, seed)
    summary = dict(counts, vectors=len(rows), features=list(problem["features"]),
                   execution="this processor" if target == profile4.X86 else "pinned QEMU 8.2.2 (emulator)")
    if not rows:
        return dict(summary, status="not-run", reason="no valid state satisfies requires and runs safely")
    caller, _ = _layout(problem)
    work.mkdir(mode=0o700)
    try:
        if target == profile4.X86:
            (work / "kernel.o").write_bytes(elf_object(target, code, limits(problem)))
            (work / "runner.c").write_text(_x86_runner(problem))
            with open(work / "vectors.bin", "wb") as stream:
                stream.write(struct.pack("<Q", len(rows)))
                for inputs, words, _, _ in rows:
                    values = [inputs[n] for n in problem["inputs"]] + [w for r in caller for w in words[r["name"]]]
                    stream.write(struct.pack(f"<{len(values)}Q", *values))
            _run([shutil.which("gcc", path="/usr/bin:/bin"), "-std=c11", "-O2", "-fno-lto", "-Wl,-z,noexecstack",
                  "runner.c", "kernel.o", "-o", "runner"], work)
            _run([str(work / "runner")], work)
            data = (work / "results.bin").read_bytes()
        else:
            root = Path(os.environ["ZENO_FCIS_RV64_ORACLE"])
            env = {"PATH": "/usr/bin:/bin", "LANG": "C", "LC_ALL": "C",
                   "LD_LIBRARY_PATH": str(root / "usr/lib/x86_64-linux-gnu")}
            (work / "program.s").write_text(_rv64_program(problem, code, rows))
            _run([str(root / "usr/bin/riscv64-linux-gnu-as"), "-march=rv64im_zbb", "program.s", "-o", "program.o"],
                 work, env)
            _run([str(root / "usr/bin/riscv64-linux-gnu-ld"), "-static", "--no-relax", "program.o", "-o", "program"],
                 work, env)
            features = ",".join(["zbb=true" if "zbb" in problem["features"] else "zbb=false"])
            data = _run([str(root / "usr/bin/qemu-riscv64-static"), "-cpu", "rv64," + features, "./program"], work, env)
    except (ValueError, OSError, subprocess.TimeoutExpired) as error:
        return dict(summary, status="error", reason=str(error)[:COSTS["ERROR_CHARS"]])
    return dict(summary, **_compare(problem, rows, data))
