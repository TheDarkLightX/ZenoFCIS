"""Record paired kernel timings under the frozen performance protocol, calibrate the instrument, and analyse.

`performance.py` analyses paired rows that someone supplies and measures nothing. This module supplies them. For
each x86 register kernel of a library that rechecks now, it times the kernel against GCC's `-O2` code for the same
expression, under one preregistered `zeno-fcis/machine-performance-plan/1` plan per kernel and mode: 20 sessions of
6 pairs, 3 AB and 3 BA, in an order schedule derived from the seed. Every session is a fresh process (with
`--cpu K`, pinned to CPU K), and the sessions of all comparisons are interleaved, so slow drift is spread over every
comparison instead of landing on one. The frozen analysis then classifies each comparison against the 1/50 margin
at family alpha 1/20, with m = every comparison in the campaign, controls included.

Two controls run interleaved with the kernels, in every mode, and decide whether that mode's classifications may be
read at all:
- null: GCC's code for `x + y` against a byte-identical copy at another address. The mode is calibrated only if
  this is `practically_equivalent`: identical code shows no difference beyond the margin on this host.
- planted: the same code against itself followed by eight dependent, value-preserving `imul` instructions. The mode
  is calibrated only if this is `regressed`: a known slowdown is detected, in the right direction.
In an uncalibrated mode every kernel classification is withheld: the readout's point estimate and interval move
under `uncalibrated_observation` and are shown only labelled as uncalibrated observations, which are not speed
claims. The same rule holds for the saved report of every kernel comparison (`reports/`, schema
`zeno-fcis/machine-performance-campaign/1#report`). Every saved report is written only after its mode's calibration
is decided and names that decision. A control's report keeps its classification and ratios, because they are the
calibration check. `performance.py` run alone on a plan and its rows prints an analysis-only report (schema
`zeno-fcis/machine-performance-report/1`), which carries no calibration decision and is not a campaign result.

Each session process compares the bytes at the candidate's entry with the expected bytes before and after its pairs
(`artifact_unchanged`), compares candidate and baseline outputs on 1024 vectors before timing, and checks that each
pair's two arms folded to the same value (`outputs_agreed`). Time is CLOCK_MONOTONIC_RAW nanoseconds around each
arm's loop of `call_count` calls through a function pointer, so call overhead is included equally on both sides.
Baselines and controls are compiled with `-fcf-protection=none`, so they do not start with an `endbr64` that the
library kernels lack; an object that still does stops the build (exit 3).

    python3 -B -m tools.machine_qualification.record --library DIR [--library DIR]... --out NEW_DIR
        [--kernel NAME]... [--mode latency|throughput]... [--calls N] [--seed S] [--cpu K [--realtime]]

With `--cpu K` every session runs only on CPU K and the recorder itself runs on the other CPUs; `--realtime` also
runs each session under SCHED_FIFO priority 1, ahead of ordinary (SCHED_OTHER) tasks. Higher-priority real-time
threads, real-time throttling and the hypervisor can still take the CPU. Both settings, the compiler flags, the UTC
date and the SHA-256 of the recorder sources are recorded in the summary.

Exit 0: every comparison valid and every requested mode calibrated. 1: an invalid comparison or an uncalibrated
mode. 2: inconclusive (not a Linux x86-64 host, or no gcc). 3: an I/O error or a failed build or tool step.
64: usage. 65: refused input.

Results hold for the recording machine, its load, its compiler and this call ABI only. They are not a portable
speedup, an instruction latency or an application saving, and the interval's coverage additionally needs
independent, identically distributed, representative sessions, which no recorder can establish.
"""

from __future__ import annotations

import argparse
import datetime
from fractions import Fraction
import hashlib
from importlib import import_module
import json
import os
from pathlib import Path
import platform
import struct
import subprocess
import sys

try:  # tests put tools/ on the path; `-m tools.machine_qualification.record` runs from the repository root
    import machine_code as _package
except ImportError:
    import tools.machine_code as _package

from . import performance


def _module(name: str):
    return import_module(_package.__name__ + "." + name)


bench, library, targets = _module("bench"), _module("library"), _module("targets")

SCHEMA = "zeno-fcis/machine-performance-campaign/1"
REPORT_SCHEMA = SCHEMA + "#report"
MODES = ("latency", "throughput")
CALLS = 2_000_000
CALL_RANGE = (10_000, 100_000_000)
MAX_SEED = (1 << 63) - 1
SESSION_TIMEOUT_S = 300
CONTROL_PROBLEM = {"target": "x86_64-sysv-register/1", "expression": ["add", ["input", "x"], ["input", "y"]]}
CONTROLS = ("control-null-copy", "control-planted-imul8")
EXPECTED_CONTROL = {"control-null-copy": "practically_equivalent", "control-planted-imul8": "regressed"}
ENVIRONMENT = {"PATH": "/usr/bin:/bin", "LANG": "C", "LC_ALL": "C"}
# The library kernels carry no `endbr64`; distribution compilers often default to -fcf-protection=full, which would
# put one at the start of every baseline and of both control arms.
COMPILE_FLAGS = ("-std=gnu11", "-O2", "-fno-lto", "-fno-asynchronous-unwind-tables", "-fcf-protection=none")
LINK_FLAGS = ("-std=gnu11", "-O2", "-fno-lto", "-Wl,-z,noexecstack")
ENDBR64 = bytes.fromhex("f30f1efa")
SCOPE = ("Median paired elapsed-time ratio of the kernel over GCC -O2 code for the same expression, called through "
         "a function pointer, on the recording machine, load, compiler and call ABI only. A null and a planted "
         "control run in each mode; a mode is calibrated only when both pass (see calibration and status). In an "
         "uncalibrated mode no kernel is classified and its ratios are uncalibrated observations. Not a portable "
         "speedup, an instruction latency or an application saving.")
NONCLAIMS = ("Measured by the recorder on the recording machine, its load, compiler and call ABI only. The "
             "interval's coverage needs independent, identically distributed, representative sessions, which the "
             "recorder cannot establish, and a calibrated mode is calibrated for this run only. Not mean execution "
             "time, application savings, instruction latency, amortization, universal optimality or a portable "
             "speedup claim.")
# What a saved report copies from its comparison's analysis: identity always, at the top level; the computed values
# (every ratio, the interval and the classification's inputs) under `analysis` with the classification, or, for a
# kernel in an uncalibrated mode, only under `uncalibrated_observation`. Nothing else is copied: in particular not the
# analyser's schema, authority or nonclaims, which describe an analysis-only report, not a campaign result.
IDENTITY_FIELDS = ("plan_id", "plan_sha256", "observations_sha256", "candidate", "baseline", "baseline_label")
OBSERVED_FIELDS = ("metric", "pair_ratios", "session_summaries", "point_estimate", "comparisons", "family_alpha",
                   "practical_margin", "interval")
WITHHELD_REASON = "this mode's controls did not pass"

HARNESS = r'''
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <unistd.h>
typedef struct { uint64_t r0, r1; } pair;
typedef RESULT (*fn_t)(PARAMETERS);
extern RESULT zeno_kernel(PARAMETERS);
extern RESULT zeno_baseline(PARAMETERS);
static fn_t volatile candidate_ptr = zeno_kernel, baseline_ptr = zeno_baseline;
static const unsigned char expected[] = {EXPECTED_BYTES};
static uint64_t inputs[1024];
static inline uint64_t fold(RESULT r) { return FOLD; }
static uint64_t now(void) {
    struct timespec t; clock_gettime(CLOCK_MONOTONIC_RAW, &t);
    return (uint64_t)t.tv_sec * 1000000000ULL + (uint64_t)t.tv_nsec;
}
static int unchanged(void) {
    return memcmp((const void *)(uintptr_t)zeno_kernel, expected, sizeof expected) == 0;
}
static uint64_t arm(fn_t f, int latency, unsigned long n, uint64_t *elapsed) {
    uint64_t t0, out;
    if (latency) {
        uint64_t x = inputs[0]; LATENCY_SETUP
        t0 = now();
        for (unsigned long i = 0; i < n; i++) x = fold(f(LATENCY_ARGUMENTS));
        out = x;
    } else {
        uint64_t sum = 0;
        t0 = now();
        for (unsigned long i = 0; i < n; i++) sum ^= fold(f(THROUGHPUT_ARGUMENTS));
        out = sum;
    }
    *elapsed = now() - t0;
    return out;
}
int main(int argc, char **argv) {
    if (argc != 4) return 64;
    int latency = strcmp(argv[1], "latency") == 0;
    unsigned long n = strtoul(argv[2], 0, 10);
    const char *orders = argv[3];
    uint64_t s = 0x9e3779b97f4a7c15ULL, ignored;
    for (int i = 0; i < 1024; i++) { s = s * 6364136223846793005ULL + 1442695040888963407ULL; inputs[i] = s; }
    int before = unchanged();
    for (int i = 0; i < 1024; i++) {
        RESULT a = candidate_ptr(CHECK_ARGUMENTS), b = baseline_ptr(CHECK_ARGUMENTS);
        if (!(SAME)) { printf("{\"error\": \"candidate and baseline outputs differ\"}\n"); return 3; }
    }
    arm(candidate_ptr, latency, n / 10, &ignored); arm(baseline_ptr, latency, n / 10, &ignored);
    printf("{\"pid\": %ld, \"pairs\": [", (long)getpid());
    for (int p = 0; orders[p]; p++) {
        uint64_t cn, bn, co, bo;
        if (orders[p] == 'A') { co = arm(candidate_ptr, latency, n, &cn); bo = arm(baseline_ptr, latency, n, &bn); }
        else { bo = arm(baseline_ptr, latency, n, &bn); co = arm(candidate_ptr, latency, n, &cn); }
        printf("%s[%llu, %llu, %s]", p ? ", " : "", (unsigned long long)cn, (unsigned long long)bn,
               co == bo ? "true" : "false");
    }
    int after = unchanged();
    printf("], \"unchanged\": %s}\n", before && after ? "true" : "false");
    return 0;
}
'''


class Refused(ValueError):
    """Input the recorder will not measure."""


def _need(value, reason):
    if not value:
        raise Refused(reason)


def _run(arguments, cwd: Path, timeout=600) -> str:
    result = subprocess.run(arguments, cwd=cwd, capture_output=True, text=True, timeout=timeout, check=False,
                            env=ENVIRONMENT)
    if result.returncode:
        raise ValueError(f"{Path(arguments[0]).name} failed: {(result.stderr or result.stdout)[-1500:]}")
    return result.stdout


def text_section(data: bytes) -> bytes:
    """The bytes of the `.text` section of an ELF64 little-endian relocatable object."""
    _need(data[:4] == b"\x7fELF" and data[4] == 2 and data[5] == 1, "not an ELF64 little-endian object")
    shoff, = struct.unpack_from("<Q", data, 0x28)
    shentsize, shnum, shstrndx = struct.unpack_from("<HHH", data, 0x3A)
    headers = [struct.unpack_from("<IIQQQQIIQQ", data, shoff + index * shentsize) for index in range(shnum)]
    names_offset = headers[shstrndx][4]
    for header in headers:
        start = names_offset + header[0]
        if data[start:data.index(b"\0", start)] == b".text":
            return data[header[4]:header[4] + header[5]]
    raise Refused("object has no .text section")


def schedule(seed: int, plan_id: str) -> list:
    """Six pairs per session, exactly three AB and three BA, ordered by SHA-256 of the seed, plan and position."""
    rows = []
    for session in range(performance.SESSIONS):
        ranked = sorted(range(performance.PAIRS),
                        key=lambda pair: hashlib.sha256(f"{seed}:{plan_id}:{session}:{pair}".encode()).digest())
        first = set(ranked[:performance.EACH_ORDER])
        rows.append(["AB" if pair in first else "BA" for pair in range(performance.PAIRS)])
    return rows


def plan(campaign: str, subject: str, mode: str, calls: int, comparisons: int, seed: int, label: str) -> dict:
    plan_id = f"{campaign}.{subject}.{mode}"
    value = {"schema": performance.PLAN_SCHEMA, "plan_id": plan_id, "candidate": f"{subject}.{mode}",
             "baseline": f"gcc-O2.{subject}.{mode}", "baseline_label": label[:200], "sessions": performance.SESSIONS,
             "pairs_per_session": performance.PAIRS, "ab_pairs_per_session": performance.EACH_ORDER,
             "ba_pairs_per_session": performance.EACH_ORDER, "call_count": str(calls), "comparisons": comparisons,
             "alpha": {"numerator": 1, "denominator": 20}, "practical_margin": {"numerator": 1, "denominator": 50},
             "schedule_seed": str(seed), "schedule": schedule(seed, plan_id)}
    return performance.validate_plan(value)


def _harness(problem: dict, expected: bytes) -> tuple:
    """(baseline C source, harness C source, baseline expression) with the candidate's expected bytes embedded."""
    baseline, fields, expression = bench.baseline_and_fields(problem)
    fields = dict(fields, EXPECTED_BYTES=", ".join(f"0x{byte:02x}" for byte in expected))
    harness = HARNESS
    for key in sorted(fields, key=len, reverse=True):
        harness = harness.replace(key, fields[key])
    return baseline, harness, expression


def _compile(gcc: str, work: Path, name: str, source: str) -> Path:
    """Compile one baseline or control object; a build step failure when its code starts with `endbr64`."""
    (work / f"{name}.c").write_text(source)
    _run([gcc, *COMPILE_FLAGS, "-c", f"{name}.c", "-o", f"{name}.o"], work)
    if text_section((work / f"{name}.o").read_bytes()).startswith(ENDBR64):
        raise ValueError(f"{name}.o starts with endbr64, which the library kernels lack; "
                         "the compiler did not apply -fcf-protection=none")
    return work / f"{name}.o"


def _link(gcc: str, work: Path, harness: str, objects: list) -> Path:
    (work / "harness.c").write_text(harness)
    _run([gcc, *LINK_FLAGS, "harness.c", *[str(path) for path in objects], "-o", "pair"], work)
    return work / "pair"


def _planted(problem: dict) -> str:
    """The control baseline followed by eight dependent `imul $1` on the result: same value, known extra work."""
    _, _, expression = bench.baseline_and_fields(problem)
    chain = "\\n\\t".join(["imul $1, %0, %0"] * 8)
    return ("#include <stdint.h>\n__attribute__((noinline)) uint64_t zeno_kernel(uint64_t x, uint64_t y) { "
            f"uint64_t r = {expression}; __asm__ volatile (\"{chain}\" : \"+r\"(r)); return r; }}\n")


def build_kernel(gcc: str, work: Path, problem: dict, code: bytes) -> dict:
    work.mkdir(mode=0o700)
    (work / "kernel.o").write_bytes(targets.elf_object(problem["target"], code, _module("model").limits(problem)))
    baseline, harness, expression = _harness(problem, code)
    baseline_object = _compile(gcc, work, "baseline", baseline)
    binary = _link(gcc, work, harness, [baseline_object, work / "kernel.o"])
    return {"binary": binary, "expected": code, "baseline_c": expression}


def build_control(gcc: str, work: Path, name: str) -> dict:
    work.mkdir(mode=0o700)
    baseline, _, expression = bench.baseline_and_fields(CONTROL_PROBLEM)
    baseline_object = _compile(gcc, work, "baseline", baseline)
    if name == "control-null-copy":
        candidate_object = _compile(gcc, work, "candidate", baseline.replace("zeno_baseline", "zeno_kernel"))
        expected = text_section(candidate_object.read_bytes())
        _need(expected == text_section(baseline_object.read_bytes()), "the null control copy is not byte-identical")
    else:
        candidate_object = _compile(gcc, work, "candidate", _planted(CONTROL_PROBLEM))
        expected = text_section(candidate_object.read_bytes())
    _, harness, _ = _harness(CONTROL_PROBLEM, expected)
    binary = _link(gcc, work, harness, [baseline_object, candidate_object])
    return {"binary": binary, "expected": expected, "baseline_c": expression}


def _session(binary: Path, mode: str, calls: int, orders: list, cpu, realtime=False) -> dict:
    """One fresh process: six pairs in the scheduled order; raises ValueError when the session cannot be used.

    With `cpu` the process runs only there; with `realtime` it also runs under SCHED_FIFO priority 1, ahead of
    ordinary tasks. Higher-priority real-time threads, real-time throttling and the hypervisor can still take the
    CPU; the controls show how much that moves the readouts.
    """
    letters = "".join("A" if order == "AB" else "B" for order in orders)

    def prepare():
        if cpu is not None:
            os.sched_setaffinity(0, {cpu})
        if realtime:
            os.sched_setscheduler(0, os.SCHED_FIFO, os.sched_param(1))
    try:
        result = subprocess.run([str(binary), mode, str(calls), letters], capture_output=True, text=True,
                                timeout=SESSION_TIMEOUT_S, check=False, env=ENVIRONMENT,
                                preexec_fn=prepare if cpu is not None or realtime else None)
    except subprocess.SubprocessError as error:
        raise ValueError(f"session could not start as configured: {error}") from error
    try:
        value = json.loads(result.stdout)
    except ValueError:
        value = {}
    if result.returncode or "pairs" not in value:
        raise ValueError(value.get("error") or f"session process exited {result.returncode}")
    _need(len(value["pairs"]) == len(orders), "session returned a different number of pairs")
    return value


def environment(gcc: str, cpu) -> dict:
    flags = set()
    try:
        for line in Path("/proc/cpuinfo").read_text().splitlines():
            if line.startswith("flags"):
                flags = set(line.split(":", 1)[1].split())
                break
    except OSError:
        pass
    governor = Path("/sys/devices/system/cpu/cpu0/cpufreq/scaling_governor")
    return {"cpu": bench._cpu(), "logical_cpus": os.cpu_count(), "pinned_cpu": cpu,
            "timing_flags": sorted(flags & {"constant_tsc", "nonstop_tsc", "tsc_known_freq", "hypervisor"}),
            "governor": governor.read_text().strip() if governor.is_file() else "not exposed",
            "kernel": platform.release(), "python": platform.python_version(),
            "compiler": _run([gcc, "--version"], Path("/")).splitlines()[0],
            "compile_flags": {"baselines_and_controls": list(COMPILE_FLAGS), "harness": list(LINK_FLAGS)}}


def _sources_sha256() -> dict:
    here = Path(__file__).resolve()
    files = {"record.py": here, "performance.py": here.with_name("performance.py"),
             "bench.py": Path(bench.__file__).resolve(), "targets.py": Path(targets.__file__).resolve()}
    return {name: hashlib.sha256(path.read_bytes()).hexdigest() for name, path in sorted(files.items())}


def _decimal(value: str, direction: str) -> str:
    numerator, denominator = value.split("/")
    return performance.decimal(Fraction(int(numerator), int(denominator)), direction)


def _subjects(libraries: list, names: set) -> tuple:
    """(kernel subjects that recheck, skipped rows) across the given libraries; refuses a repeated kernel name."""
    subjects, skipped, seen = [], [], set()
    for folder in libraries:
        try:
            checked = library._recheck(folder, 1000)
        except ValueError as error:
            raise Refused(str(error)) from error
        for row, problem, code in checked:
            name = row.get("name", row["file"])
            if names and name not in names:
                continue
            _need(name not in seen, f"kernel {name} appears in more than one library")
            seen.add(name)
            if row["status"] != "equivalent":
                skipped.append({"kernel": name, "reason": "did not recheck: " + row["status"]})
            elif problem["target"] not in bench.X86_TARGETS:
                skipped.append({"kernel": name, "reason": "not an x86 register kernel; not executed on this host"})
            else:
                subjects.append({"name": name, "problem": problem, "code": code, "cost": row["cost"],
                                 "library": str(folder)})
    missing = names - seen
    _need(not missing, f"no such kernel: {', '.join(sorted(missing))}")
    return subjects, skipped


def record(libraries: list, output: Path, names=(), modes=MODES, calls=CALLS, seed=20261031, cpu=None,
           progress=None, realtime=False) -> dict:
    """Preregister, build, measure, analyse and summarise one campaign in the new directory `output`."""
    refused = bench.unsupported_host()
    if refused:
        return refused
    gcc, refused = bench.compiler()
    if refused:
        return refused
    _need(CALL_RANGE[0] <= calls <= CALL_RANGE[1], "calls must be 10,000..100,000,000")
    _need(0 <= seed <= MAX_SEED, "seed must be 0..2^63-1")
    _need(modes and all(mode in MODES for mode in modes) and len(set(modes)) == len(modes), "modes")
    _need(not realtime or cpu is not None, "realtime scheduling needs --cpu, so the other CPUs stay available")
    recorder_cpus = None
    if cpu is not None:
        allowed = os.sched_getaffinity(0)
        _need(cpu in allowed, "cpu must be one this process may run on")
        if len(allowed) > 1:  # keep this process's own work (launching, parsing) off the measured CPU
            recorder_cpus = sorted(allowed - {cpu})
    _need(not output.exists() and not output.is_symlink(), "out must name a new directory")
    subjects, skipped = _subjects(libraries, set(names))
    _need(subjects, "no kernel to measure")
    output.mkdir(mode=0o700)
    date = datetime.datetime.now(datetime.timezone.utc).date().isoformat()
    sources = _sources_sha256()
    campaign = f"c{seed}"
    comparisons = (len(subjects) + len(CONTROLS)) * len(modes)
    if recorder_cpus:
        os.sched_setaffinity(0, set(recorder_cpus))
    load_start = os.getloadavg()
    env = dict(environment(gcc, cpu), recorder_cpus=recorder_cpus,
               scheduling="SCHED_FIFO priority 1" if realtime else "default")
    plans = {}
    for name in [subject["name"] for subject in subjects] + list(CONTROLS):
        for mode in modes:
            label = ("GCC -O2 code for x + y" if name in CONTROLS else "GCC -O2 code for the same expression") \
                + f", {env['compiler']}, {mode}"
            plans[(name, mode)] = plan(campaign, name, mode, calls, comparisons, seed, label)
    for folder in ("plans", "observations", "reports", "build"):
        (output / folder).mkdir(mode=0o700)
    for value in plans.values():
        (output / "plans" / f"{value['plan_id']}.json").write_text(json.dumps(value, indent=1, sort_keys=True) + "\n")
    preregistration = {"schema": SCHEMA + "#preregistration", "campaign": campaign, "seed": seed, "calls": calls,
                       "modes": list(modes), "comparisons": comparisons, "sources_sha256": sources, "date": date,
                       "plans_sha256": {value["plan_id"]: performance.digest(value) for value in plans.values()},
                       "kernels": [{"kernel": s["name"], "code_sha256": hashlib.sha256(s["code"]).hexdigest(),
                                    "target": s["problem"]["target"]} for s in subjects],
                       "controls": dict(EXPECTED_CONTROL), "environment": env}
    (output / "campaign.json").write_text(json.dumps(preregistration, indent=1, sort_keys=True) + "\n")

    builds = {}
    for subject in subjects:
        builds[subject["name"]] = build_kernel(gcc, output / "build" / subject["name"], subject["problem"],
                                               subject["code"])
    for name in CONTROLS:
        builds[name] = build_control(gcc, output / "build" / name, name)
    digests = {name: hashlib.sha256(built["binary"].read_bytes()).hexdigest() for name, built in builds.items()}

    rows = {key: [] for key in plans}
    failures = []
    for session in range(performance.SESSIONS):
        order = sorted(plans, key=lambda key: hashlib.sha256(f"{seed}:{session}:{key[0]}:{key[1]}".encode()).digest())
        for key in order:
            name, mode = key
            frozen = plans[key]
            orders = frozen["schedule"][session]
            try:
                value = _session(builds[name]["binary"], mode, calls, orders, cpu, realtime)
            except (ValueError, OSError, subprocess.TimeoutExpired) as error:
                failures.append({"plan_id": frozen["plan_id"], "session": session, "reason": str(error)[:300]})
                continue
            unchanged = bool(value["unchanged"]) and hashlib.sha256(
                builds[name]["binary"].read_bytes()).hexdigest() == digests[name]
            for pair, (candidate_ns, baseline_ns, agreed) in enumerate(value["pairs"]):
                rows[key].append({"observation_id": f"s{session:02d}-p{pair}", "session": session,
                                  "session_id": f"s{session:02d}-pid{int(value['pid'])}", "pair": pair,
                                  "order": orders[pair], "candidate_calls": str(calls), "baseline_calls": str(calls),
                                  "candidate_elapsed_ns": str(int(candidate_ns)),
                                  "baseline_elapsed_ns": str(int(baseline_ns)), "outputs_agreed": agreed is True,
                                  "artifact_unchanged": unchanged})
        if progress:
            progress(session + 1, performance.SESSIONS)
    load_end = os.getloadavg()

    reports = {}
    for key, frozen in plans.items():
        observations = {"schema": performance.OBSERVATIONS_SCHEMA, "plan_sha256": performance.digest(frozen),
                        "rows": rows[key]}
        (output / "observations" / f"{frozen['plan_id']}.json").write_text(json.dumps(observations, sort_keys=True,
                                                                                         separators=(",", ":")) + "\n")
        reports[key] = performance.analyze(frozen, observations)
    summary = summarise(subjects, skipped, builds, reports, modes, calls, seed, comparisons, dict(
        env, load_average_start=list(load_start), load_average_end=list(load_end)), failures,
        date=date, sources_sha256=sources)
    for (name, mode), report in reports.items():  # only now is each mode's calibration decided
        saved = campaign_report(campaign, name, mode, report, summary["calibration"][mode]["calibrated"])
        (output / "reports" / f"{report['plan_id']}.json").write_text(json.dumps(saved, indent=1, sort_keys=True)
                                                                      + "\n")
    (output / "summary.json").write_text(json.dumps(summary, indent=1, sort_keys=True) + "\n")
    (output / "summary.md").write_text(table(summary))
    return summary


def _readout(report: dict) -> dict:
    if report["status"] != "valid":
        return {"status": "invalid", "classification": "invalid", "reasons": report.get("reasons", [])[:5]}
    interval = report["interval"]
    return {"status": "valid", "classification": report["classification"],
            "point": report["point_estimate"]["decimal_nearest"],
            "interval": ([interval["lower_decimal_down"], interval["upper_decimal_up"]]
                         if interval.get("ranks") else None),
            "observations_sha256": report["observations_sha256"]}


def withhold(readout: dict) -> dict:
    """A valid readout of an uncalibrated mode: no classification; point and interval only as an uncalibrated
    observation, so nothing reads them as a classified result."""
    return {"status": "valid", "classification": "withheld", "reason": WITHHELD_REASON,
            "uncalibrated_observation": {"point": readout["point"], "interval": readout["interval"]},
            "observations_sha256": readout["observations_sha256"]}


def calibrate(reports: dict, modes) -> dict:
    """Each mode's control readouts, and whether both controls gave their expected classification."""
    calibration = {}
    for mode in modes:
        controls = {name: _readout(reports[(name, mode)]) for name in CONTROLS}
        passed = all(controls[name]["classification"] == EXPECTED_CONTROL[name] for name in CONTROLS)
        calibration[mode] = {"calibrated": passed, "controls": controls}
    return calibration


def campaign_report(campaign: str, name: str, mode: str, analysis: dict, calibrated: bool) -> dict:
    """The saved report of one comparison, once its mode's calibration is decided, with that decision attached.

    A control keeps its computed values and classification, which are the calibration check. A kernel keeps them only
    in a calibrated mode; in an uncalibrated mode its classification is `withheld` and its computed values appear only
    under `uncalibrated_observation`. An invalid comparison keeps only its reasons.
    """
    role = "control" if name in CONTROLS else "kernel"
    report = {"schema": REPORT_SCHEMA, "authority": "none", "campaign": campaign, "subject": name, "mode": mode,
              "role": role, "mode_calibrated": calibrated, "status": analysis["status"],
              **{field: analysis[field] for field in IDENTITY_FIELDS}, "scope": SCOPE, "nonclaims": NONCLAIMS}
    if role == "control":
        report["control"] = {"expected": EXPECTED_CONTROL[name],
                             "passed": analysis.get("classification") == EXPECTED_CONTROL[name]}
    if analysis["status"] != "valid":
        return dict(report, classification="invalid", reasons=analysis["reasons"])
    if role == "kernel" and not calibrated:
        return dict(report, classification="withheld", reason=WITHHELD_REASON,
                    uncalibrated_observation={field: analysis[field] for field in OBSERVED_FIELDS})
    return dict(report, classification=analysis["classification"],
                analysis={field: analysis[field] for field in (*OBSERVED_FIELDS, "classification")})


def summarise(subjects, skipped, builds, reports, modes, calls, seed, comparisons, env, failures, *, date,
              sources_sha256) -> dict:
    calibration = calibrate(reports, modes)
    kernels = []
    for subject in subjects:
        line = {"kernel": subject["name"], "target": subject["problem"]["target"], "cost": subject["cost"],
                "code_sha256": hashlib.sha256(subject["code"]).hexdigest(),
                "baseline_c": builds[subject["name"]]["baseline_c"]}
        for mode in modes:
            readout = _readout(reports[(subject["name"], mode)])
            if readout["status"] == "valid" and not calibration[mode]["calibrated"]:
                readout = withhold(readout)
            line[mode] = readout
        kernels.append(line)
    valid = all(report["status"] == "valid" for report in reports.values())
    calibrated = all(calibration[mode]["calibrated"] for mode in modes)
    k = performance.rank(performance.SESSIONS, comparisons)
    coverage = performance.coverage(performance.SESSIONS, k) if k else None
    return {"schema": SCHEMA, "authority": "none",
            "status": "calibrated" if valid and calibrated else ("invalid" if not valid else "uncalibrated"),
            "calibration": calibration, "kernels": kernels, "skipped": skipped, "failures": failures,
            "protocol": {"sessions": performance.SESSIONS, "pairs_per_session": performance.PAIRS,
                         "calls_per_arm": calls, "seed": seed, "comparisons": comparisons, "family_alpha": "1/20",
                         "practical_margin": "1/50", "interval_ranks": [k, performance.SESSIONS - k + 1] if k else None,
                         "coverage_per_comparison": (f"{coverage.numerator}/{coverage.denominator}"
                                                     if coverage is not None else None)},
            "environment": env, "date": date, "sources_sha256": sources_sha256, "scope": SCOPE,
            "nonclaims": NONCLAIMS}


def table(summary: dict) -> str:
    env, protocol = summary["environment"], summary["protocol"]
    modes = [mode for mode in MODES if mode in summary["calibration"]]
    lines = ["# Paired timing against GCC -O2", "",
             f"- Status: **{summary['status']}**. The recording machine, its load, compiler and call ABI only.",
             f"- CPU: {env['cpu']}, {env['logical_cpus']} logical CPUs; sessions pinned to {env['pinned_cpu']}, "
             f"the recorder to {env.get('recorder_cpus')}; scheduling {env.get('scheduling', 'default')}; "
             f"flags {', '.join(env['timing_flags']) or 'none reported'}; governor {env['governor']}.",
             f"- Kernel {env['kernel']}; {env['compiler']}; Python {env['python']}."]
    if summary.get("date"):
        lines.append(f"- Recorded {summary['date']} (UTC); baselines and controls compiled with "
                     f"`{' '.join(env['compile_flags']['baselines_and_controls'])}`.")
    lines += [f"- Load average {', '.join(f'{x:.2f}' for x in env['load_average_start'])} at the start and "
              f"{', '.join(f'{x:.2f}' for x in env['load_average_end'])} at the end.",
              f"- {protocol['sessions']} sessions of {protocol['pairs_per_session']} pairs, "
              f"{protocol['calls_per_arm']:,} calls per arm, seed {protocol['seed']}; m = {protocol['comparisons']} "
              f"comparisons, family alpha {protocol['family_alpha']}, margin {protocol['practical_margin']}, "
              f"interval ranks {protocol['interval_ranks']}.", ""]
    lines += ["| Mode | Null copy (want practically_equivalent) | Planted 8 imul (want regressed) | Calibrated |",
              "| --- | --- | --- | --- |"]
    for mode in modes:
        controls = summary["calibration"][mode]["controls"]
        cell = lambda r: (f"{r['classification']}, {r['point']} [{', '.join(r['interval'])}]"
                          if r["status"] == "valid" and r.get("interval") else r["classification"])
        lines.append(f"| {mode} | {cell(controls[CONTROLS[0]])} | {cell(controls[CONTROLS[1]])} | "
                     f"{'yes' if summary['calibration'][mode]['calibrated'] else 'no'} |")
    lines += ["", "Ratio is kernel time over GCC time: below 1 is faster. Intervals are rounded outward."]
    if not all(summary["calibration"][mode]["calibrated"] for mode in modes):
        lines += ["", "In a mode whose controls did not pass, no kernel is classified: each ratio there is shown only "
                  "as an uncalibrated observation, which is not a speed claim."]
    lines += ["",
              "| Kernel | Bytes | Instructions | " + " | ".join(mode.capitalize() for mode in modes) + " |",
              "| --- | --- | --- | " + " | ".join("---" for _ in modes) + " |"]
    for line in summary["kernels"]:
        cells = []
        for mode in modes:
            readout = line[mode]
            observed = readout.get("uncalibrated_observation")
            if readout["status"] == "valid" and observed and observed.get("interval"):
                cells.append(f"withheld; uncalibrated observation {observed['point']} "
                             f"[{', '.join(observed['interval'])}]")
            elif readout["status"] == "valid" and readout.get("interval"):
                cells.append(f"{readout['classification']} {readout['point']} [{', '.join(readout['interval'])}]")
            else:
                cells.append(readout["classification"])
        lines.append(f"| `{line['kernel']}` | {line['cost']['bytes']} | {line['cost']['instructions']} | "
                     + " | ".join(cells) + " |")
    if summary["skipped"]:
        lines += ["", "Not timed: " + "; ".join(f"`{s['kernel']}` ({s['reason']})" for s in summary["skipped"]) + "."]
    if summary["failures"]:
        lines += ["", f"{len(summary['failures'])} session(s) failed; their comparisons are invalid."]
    return "\n".join(lines) + "\n"


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--library", type=Path, action="append", required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--kernel", action="append", default=[])
    parser.add_argument("--mode", action="append", choices=MODES)
    parser.add_argument("--calls", type=int, default=CALLS)
    parser.add_argument("--seed", type=int, default=20261031)
    parser.add_argument("--cpu", type=int)
    parser.add_argument("--realtime", action="store_true",
                        help="run each session under SCHED_FIFO priority 1 on --cpu (needs CAP_SYS_NICE)")
    try:
        args = parser.parse_args(argv)
    except SystemExit as exit:
        return 0 if exit.code == 0 else 64
    try:
        summary = record(args.library, args.out, args.kernel, tuple(args.mode or MODES), args.calls, args.seed,
                         args.cpu, progress=lambda done, total: print(f"session {done}/{total}", file=sys.stderr),
                         realtime=args.realtime)
    except Refused as error:
        print(json.dumps({"status": "refused", "reason": str(error), "authority": "none"}, sort_keys=True))
        return 65
    except (OSError, ValueError, subprocess.SubprocessError) as error:  # a build or tool step failed on this host
        print(json.dumps({"status": "error", "reason": str(error) or type(error).__name__, "authority": "none"},
                         sort_keys=True))
        return 3
    if summary.get("status") == "inconclusive":
        print(json.dumps(summary, sort_keys=True))
        return 2
    print(json.dumps({key: summary[key] for key in ("status", "calibration", "protocol")}, sort_keys=True))
    return 0 if summary["status"] == "calibrated" else 1


if __name__ == "__main__":
    sys.exit(main())
