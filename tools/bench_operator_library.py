"""Paired native call timing for checked operators and relocation-free rustc copies.

Run under the shared heavy lock. Uses exact bytes, not recompilation of either
kernel. A finite reference comparison precedes timing; it grants no authority.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import statistics
import struct
import subprocess
import sys

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools.build_operator_library import Commands, ROOT, packet_modules, sha, write
from tools.machine_code import native4, profile4

# Each small harness should finish quickly; this allows compiler startup and
# shared-host delays but bounds a hung compile or executable separately.
NATIVE_COMMAND_TIMEOUT_SECONDS = 120
# Match the existing bench command's repeat range; three permits a median,
# and its 101-repeat ceiling prevents accidental lengthy timing campaigns.
MIN_REPEATS, MAX_REPEATS = 3, 101
MIN_TIMING_ITERATIONS = 1000  # Amortize the two timer reads in each sample.

HARNESS = r'''
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <x86intrin.h>
#define A ARG_WORDS
#define O OUT_WORDS
#define R RESULT_WORDS
#define BOOL_FIRST FIRST_BOOL
// A bounded feedback precheck beyond short Boolean/overflow cycles, not an
// exhaustive trace claim. Keep it small compared with each timing sample.
#define CHAIN_STEPS 2048
// Warm up with one tenth of a sample before recording any timings.
#define WARMUP_DIVISOR 10
typedef void (*fn)(const uint64_t*, uint64_t*);
extern void candidate(const uint64_t*, uint64_t*);
extern void baseline(const uint64_t*, uint64_t*);
static fn volatile functions[2] = {candidate, baseline};
static uint64_t *vectors, count;
static volatile uint64_t sink;
static uint64_t tick(void) {
  _mm_lfence(); uint64_t x=__rdtsc(); _mm_lfence(); return x;
}
static double measure(fn f, unsigned long n, int chain) {
  uint64_t a[A], out[O], sum=0;
  memcpy(a, vectors, sizeof a); memset(out, 0, sizeof out);
  uint64_t begin=tick();
  for (unsigned long i=0; i<n; i++) {
    f(chain ? a : vectors+(i%count)*(A+R), out);
    if (chain) a[0]=BOOL_FIRST ? out[0]&1 : out[0];
    sum^=out[0];
  }
  uint64_t end=tick(); sink=sum;
  return (double)(end-begin)/n;
}
int main(int argc, char **argv) {
  if (argc!=4) return 10;
  unsigned long n=strtoul(argv[2],0,10), repeats=strtoul(argv[3],0,10);
  FILE *in=fopen(argv[1],"rb");
  if (!in || fread(&count,8,1,in)!=1 || !count) return 11;
  vectors=malloc(count*(A+R)*sizeof(uint64_t));
  if (!vectors || fread(vectors,8,count*(A+R),in)!=count*(A+R) || fgetc(in)!=EOF) return 12;
  fclose(in);
  for (uint64_t i=0; i<count; i++) {
    const uint64_t *v=vectors+i*(A+R);
    for (int j=0; j<2; j++) {
      uint64_t a[A], output[O+2];
      memcpy(a,v,sizeof a);
      for (int k=0;k<O+2;k++) output[k]=UINT64_C(0x9e3779b97f4a7c15)^i;
      functions[j](a,output+1);
      if (memcmp(a,v,sizeof a) || memcmp(output+1,v+A,R*8) ||
          output[0]!=(UINT64_C(0x9e3779b97f4a7c15)^i) ||
          output[O+1]!=(UINT64_C(0x9e3779b97f4a7c15)^i)) {
        fprintf(stderr,"reference/canary mismatch: vector %llu function %d\n",(unsigned long long)i,j);
        return 3;
      }
      if (j==0) for (int k=R;k<O;k++) if (output[k+1]!=0) return 4;
    }
  }
  // Check an output-dependent chain as well as the stored vector corpus.
  uint64_t a[A], b[A], x[O], y[O];
  memcpy(a,vectors,sizeof a); memcpy(b,a,sizeof a);
  for (int i=0;i<CHAIN_STEPS;i++) {
    functions[0](a,x); functions[1](b,y);
    if (memcmp(x,y,R*8)) return 5;
    a[0]=b[0]=BOOL_FIRST ? x[0]&1 : x[0];
  }
  for (int j=0;j<2;j++) { measure(functions[j],n/WARMUP_DIVISOR,0); measure(functions[j],n/WARMUP_DIVISOR,1); }
  printf("{\"vectors\":%llu,\"chain_vectors\":%d,\"rows\":[",(unsigned long long)count,CHAIN_STEPS);
  for (unsigned long r=0;r<repeats;r++) {
    double v[4];
    // Reverse function order every repeat; retain each raw observation.
    for (int mode=0;mode<2;mode++) for (int k=0;k<2;k++) {
      int j=(r&1) ? 1-k : k;
      v[2*mode+j]=measure(functions[j],n,mode==0);
    }
    printf("%s[%.6f,%.6f,%.6f,%.6f]",r?",":"",v[0],v[1],v[2],v[3]);
  }
  puts("]}"); free(vectors); return 0;
}
'''


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--packet", type=Path, required=True)
    parser.add_argument("--build", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--scratch", type=Path, required=True)
    parser.add_argument("--iterations", type=int, default=100000)
    parser.add_argument("--repeats", type=int, default=11)
    args = parser.parse_args()
    if args.iterations < MIN_TIMING_ITERATIONS or not MIN_REPEATS <= args.repeats <= MAX_REPEATS:
        parser.error("use at least 1000 calls and 3..101 repeats")
    packet, build, out, scratch = [p.resolve() for p in (args.packet, args.build, args.out, args.scratch)]
    out.mkdir(); scratch.mkdir()
    commands = Commands(out)
    templates, opspec = packet_modules(packet)
    ops = {o.name: o for o in opspec.OPS}
    source = json.loads((packet / "records/kernels.json").read_text())
    summary = json.loads((build / "summary.json").read_text())
    # Use one allowed CPU for every pair, avoiding migration inside a sample.
    os.sched_setaffinity(0, {min(os.sched_getaffinity(0))})
    cpu = next((l.split(":", 1)[1].strip() for l in Path("/proc/cpuinfo").read_text().splitlines()
                if l.startswith("model name")), "unknown")
    report = {"schema": "operator-paired-bench/1", "iterations": args.iterations, "repeats": args.repeats,
              "cpu": cpu, "affinity": sorted(os.sched_getaffinity(0)), "load_start": os.getloadavg(),
              "compiler": subprocess.check_output(["gcc", "--version"], text=True).splitlines()[0],
              "compiler_sha256": sha(Path("/usr/bin/gcc").resolve().read_bytes()), "kernels": [],
              "scope": "Finite reference agreement and paired RDTSC call costs on this CPU and load. "
                       "Includes call, input-selection and output-read overhead. Not a proof or portable speedup.",
              "authority": "none"}
    for case in summary["cases"]:
        if case["arch"] != "x86" or case["status"] != "checked":
            continue
        op = ops[case["operation"]]
        row = {"operation": op.name, "status": "not-run"}
        report["kernels"].append(row)
        copies = source["kernels"][op.name]["x86"]
        # Prefer the inlined compiler baseline: the copied operation's whole
        # body is then present without requiring unresolved helper relocations.
        variant = next((n for n in ("inlined", "release")
                        if not copies[n]["relocations"] and not copies[n]["calls"]), None)
        if variant is None:
            row["reason"] = "rustc copies require linked helpers/relocations"
            continue
        artifact = build / case["artifact"]
        checked, log, rc = commands.run("replay", "--artifact", artifact, "--solver-ms", summary["solver_ms"])
        if rc or checked["status"] != "replayed":
            raise ValueError(f"artifact did not replay before timing: {op.name}")
        problem = json.loads((artifact / "problem.json").read_text())
        if any(native4.FEATURE_FLAGS[f] not in native4.host_features() for f in problem["features"]):
            row["reason"] = "CPU lacks a declared feature"
            continue
        directory, temp = out / op.name, scratch / op.name
        directory.mkdir(); temp.mkdir()
        code = (artifact / "kernel.bin").read_bytes()
        baseline = bytes.fromhex(copies[variant]["code_hex"])
        if sha(baseline) != copies[variant]["sha256"]:
            raise ValueError("baseline bytes fail source hash")
        row.update(baseline_variant=variant, kernel_sha256=sha(code), baseline_sha256=sha(baseline),
                   kernel_bytes=len(code), baseline_bytes=len(baseline), replay_command=log)
        assembly = [".text"]
        for name, data in (("candidate", code), ("baseline", baseline)):
            assembly += [".p2align 4", f".globl {name}", f".type {name}, @function", name + ":",
                         ".byte " + ",".join(str(b) for b in data), f".size {name}, .-{name}"]
        assembly += ['.section .note.GNU-stack,"",@progbits']
        (directory / "kernels.S").write_text("\n".join(assembly) + "\n")
        total = problem["regions"][1]["words"]
        harness = HARNESS.replace("ARG_WORDS", str(op.arg_words)).replace("OUT_WORDS", str(total)).replace(
            "RESULT_WORDS", str(op.out_words)).replace("FIRST_BOOL", str(int(op.operands[0] == "bool")))
        (directory / "harness.c").write_text(harness)
        vectors = templates.X.vectors(op)
        dag = profile4.Dag(problem)
        with (directory / "vectors.bin").open("wb") as stream:
            stream.write(struct.pack("<Q", len(vectors)))
            for values in vectors:
                words = opspec.encode_args(op, values)
                env = {("initial", "args", k): w for k, w in enumerate(words)}
                env.update({("initial", "out", k): 0 for k in range(total)})
                if not dag.satisfies(env):
                    raise ValueError("benchmark vector violates requires")
                expected = dag.expected(env)[1]["out"][:op.out_words]
                stream.write(struct.pack(f"<{len(words) + len(expected)}Q", *words, *expected))
        cmd = ["gcc", "-O2", "-fno-lto", "-Wl,-z,noexecstack", str(directory / "harness.c"),
               str(directory / "kernels.S"), "-o", str(temp / "bench")]
        done = subprocess.run(cmd, capture_output=True, text=True, timeout=NATIVE_COMMAND_TIMEOUT_SECONDS)
        write(directory / "compile.json", {"command": cmd, "exit": done.returncode, "stdout": done.stdout,
                                            "stderr": done.stderr})
        if done.returncode:
            raise ValueError("native harness compilation failed")
        row["executable_sha256"] = sha((temp / "bench").read_bytes())
        cmd = [str(temp / "bench"), str(directory / "vectors.bin"), str(args.iterations), str(args.repeats)]
        done = subprocess.run(cmd, capture_output=True, text=True, timeout=NATIVE_COMMAND_TIMEOUT_SECONDS)
        write(directory / "execution.json", {"command": cmd, "exit": done.returncode, "stdout": done.stdout,
                                              "stderr": done.stderr})
        if done.returncode:
            raise ValueError(f"native reference check/timing failed for {op.name}")
        result = json.loads(done.stdout)
        medians = [statistics.median(r[i] for r in result["rows"]) for i in range(4)]
        ratios = [[r[0] / r[1], r[2] / r[3]] for r in result["rows"]]
        row.update(status="measured", **result, median_ticks=medians,
                   ratio={"latency": medians[0] / medians[1], "throughput": medians[2] / medians[3]},
                   pair_ratio_range={"latency": [min(r[0] for r in ratios), max(r[0] for r in ratios)],
                                     "throughput": [min(r[1] for r in ratios), max(r[1] for r in ratios)]})
        print(op.name, "measured", row["ratio"], flush=True)
        report["load_end"] = os.getloadavg()
        write(out / "report.json", report)
    report["load_end"] = os.getloadavg()
    write(out / "report.json", report)


if __name__ == "__main__":
    main()
