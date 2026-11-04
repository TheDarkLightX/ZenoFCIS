#!/usr/bin/env python3
"""Run the six built libFuzzer harnesses serially and retain every outcome.

Build first with the pinned cargo-fuzz toolchain. On a shared host the caller
must hold the heavy-work lock for this command too. No network or build runs
here. All sampling/resource budgets are explicit caller policy, not decoder
limits. Nonzero exits, timeouts and missing completion reports fail the run.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import time

ROOT = Path(__file__).resolve().parents[1]
TARGETS = ("codec_roundtrip", "candidate_bundle", "zeno_parser", "codec2_envelope",
           "schema2_envelope", "worker_channel_frames")
TRIPLE = "x86_64-unknown-linux-gnu"
COMPLETED = re.compile(r"Done (\d+) runs in \d+ second")


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def inventory(directory):
    return [{"name": path.name, "bytes": path.stat().st_size, "sha256": sha(path)}
            for path in sorted(directory.iterdir()) if path.is_file()]


def seeds(target):
    # Wire-format examples, including truncation, trailing data and bad lengths.
    values = [b"\0", b"\1", b"\2", b"\2\0", b"\xff"]
    if target == "zeno_parser":
        return [(ROOT / "examples/guide-counter/project.zeno").read_bytes(), b"type", b"\xff"]
    if target == "candidate_bundle":
        # This harness constructs a complete valid bundle, then forges its ID.
        return [b"\0", bytes(range(131))]
    if target == "worker_channel_frames":
        return [bytes(25), bytes([255]) * 25,
                bytes(16) + b"\x0b\x01\0", bytes(16) + b"\x04\xff\xff"]
    if target in ("codec2_envelope", "schema2_envelope"):
        # Valid codec framing with zero schema pin: Schema2 must refuse this
        # pin. This is not a seed that Schema2 admits under its fixed schema.
        header = b"ZFCISV2\0" + (5).to_bytes(4, "big") + bytes(32)
        values += [header + (1).to_bytes(4, "big") + b"\0",
                   header + (2).to_bytes(4, "big") + b"\0",
                   header + (1).to_bytes(4, "big") + b"\0\0",
                   b"\x0d" + bytes(32), b"\x0e" + bytes([255]) * 32]
    return values


def run_target(binary, target, out, *, seconds, max_len, rss_mb, input_timeout, wall_seconds, seed,
               disable_leak_detection=False):
    work = out / target
    work.mkdir()
    corpus, artifacts = work / "corpus", work / "artifacts"
    corpus.mkdir()
    artifacts.mkdir()
    initial = seeds(target)
    regressions = ROOT / "fuzz/regressions" / target
    if regressions.exists():
        for path in sorted(regressions.iterdir()):
            if path.is_symlink() or not path.is_file():
                raise ValueError(f"nonregular regression input: {path}")
            initial.append(path.read_bytes())
    for data in initial:
        if len(data) > max_len:
            raise ValueError(f"--max-len would exclude a {target} seed/regression ({len(data)} bytes)")
        (corpus / hashlib.sha256(data).hexdigest()).write_bytes(data)
    before = inventory(corpus)
    command = [str(binary), str(corpus), f"-artifact_prefix={artifacts}/",
               f"-max_total_time={seconds}", f"-max_len={max_len}", f"-rss_limit_mb={rss_mb}",
               f"-timeout={input_timeout}", f"-seed={seed}", "-print_final_stats=1"]
    env = dict(os.environ)
    if disable_leak_detection:
        # Some sandbox hosts prohibit LeakSanitizer's thread inspection. This
        # is an explicit coverage change, never an automatic success fallback.
        command.append("-detect_leaks=0")
        env["ASAN_OPTIONS"] = env.get("ASAN_OPTIONS", "") + ":detect_leaks=0"
    start = time.monotonic()
    timed_out = False
    with (work / "stdout.log").open("wb") as stdout, (work / "stderr.log").open("wb") as stderr:
        try:
            result = subprocess.run(command, stdout=stdout, stderr=stderr, timeout=wall_seconds, env=env)
            code = result.returncode
        except subprocess.TimeoutExpired:
            code, timed_out = None, True
    diagnostic = (work / "stderr.log").read_text(errors="replace")
    match = COMPLETED.search(diagnostic)
    runs = int(match[1]) if match else 0
    report = {"target": target, "command": command, "binary_sha256": sha(binary),
              "exit_code": code, "timed_out": timed_out, "runs": runs,
              "leak_detection_disabled": disable_leak_detection,
              "elapsed_seconds": round(time.monotonic() - start, 3),
              "initial_corpus": before, "corpus": inventory(corpus), "artifacts": inventory(artifacts)}
    report["status"] = "passed" if code == 0 and runs > 0 and not report["artifacts"] else "failed"
    (work / "result.json").write_text(json.dumps(report, indent=2) + "\n")
    return report


def positive(value):
    number = int(value)
    if number <= 0:
        raise argparse.ArgumentTypeError("must be positive")
    return number


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--target-dir", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True, help="new evidence directory; never overwritten")
    parser.add_argument("--disable-leak-detection", action="store_true",
                        help="explicitly omit leak checks on hosts that cannot run LeakSanitizer; ASan remains enabled")
    for name in ("seconds", "max-len", "rss-mb", "input-timeout", "wall-seconds", "seed"):
        parser.add_argument("--" + name, type=positive, required=True)
    args = parser.parse_args()
    if args.wall_seconds <= args.seconds:
        parser.error("--wall-seconds must exceed --seconds to allow libFuzzer to finish")
    binaries = args.target_dir.resolve() / TRIPLE / "release"
    for target in TARGETS:
        if not (binaries / target).is_file():
            parser.error(f"build the pinned harness first: {binaries / target}")
    args.out.mkdir(parents=True)
    out = args.out.resolve()
    # Retain source provenance, including tracked dirty bytes; private paths and
    # corpora stay in the caller's evidence directory, outside publication inputs.
    head = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    difference = subprocess.check_output(["git", "diff", "HEAD", "--binary"], cwd=ROOT)
    (out / "source.diff").write_bytes(difference)
    shutil.copyfile(ROOT / "fuzz/Cargo.lock", out / "Cargo.lock")
    report = {"schema": "zeno-fcis/decoder-fuzz-run/1", "head": head,
              "source_diff_sha256": hashlib.sha256(difference).hexdigest(),
              "lock_sha256": sha(out / "Cargo.lock"), "results": [], "status": "incomplete"}
    result_file = out / "results.json"
    result_file.write_text(json.dumps(report, indent=2) + "\n")
    for target in TARGETS:
        result = run_target(binaries / target, target, out, seconds=args.seconds, max_len=args.max_len,
                            rss_mb=args.rss_mb, input_timeout=args.input_timeout,
                            wall_seconds=args.wall_seconds, seed=args.seed,
                            disable_leak_detection=args.disable_leak_detection)
        report["results"].append(result)
        result_file.write_text(json.dumps(report, indent=2) + "\n")
        print(f"{target}: {result['status']}, {result['runs']} runs", flush=True)
    report["status"] = "passed" if all(r["status"] == "passed" for r in report["results"]) else "failed"
    result_file.write_text(json.dumps(report, indent=2) + "\n")
    return 0 if report["status"] == "passed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
