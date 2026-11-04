#!/usr/bin/env python3
"""Generated narrow Rust validation/scale driver; invoke under the heavy lock.

One crate at a time, offline, four compiler jobs, with an eight-GB address-space
cap. Logs retain complete commands, results and RSS. Measurements state their
scope: some are complete semantic checks, others only storage or parser costs.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import resource
import subprocess
import time

ROOT = Path(__file__).resolve().parents[1]
COUNTS = (1 << 16, 1 << 18, 1 << 20)  # Owner's requested observations.
MEMORY_BYTES = 8_000_000_000  # Owner's decimal eight-GB measurement cap.

# Package, test target, test filter. Each command builds only this package's
# selected target; dependent library compilation remains Cargo's responsibility.
CASES = {
    "synthesis": ("zeno-fcis-synthesis", [
        ("example:system_input_cost", "system-and-synthesis"),
        ("completion", "measure_completion_inputs"),
    ]),
    "doors": ("zeno-fcis-loop-doors", [
        ("input_limits", "measure_door_input_preparation"),
        ("lib", "measure_knowledge_bytes"),
    ]),
    "project": ("zeno-fcis-project", [("lib", "measure_registry_items")]),
    "catalog": ("zeno-fcis-catalog", [("lib", "measure_definition_items")]),
    "spec": ("zeno-fcis-spec", [("lib", "measure_declaration_items")]),
    "contract": ("zeno-fcis-contract", [
        ("input_limits", "measure_preparation_nodes"),
        ("collection_judges", "measure_snapshot_items"),
    ]),
    "sqlite": ("zeno-fcis-shell-sqlite", [("data_migration", "measure_payload_inputs")]),
    "formal": ("zeno-fcis-formal-tools", [("lib", "measure_manifest_bytes")]),
    "ingress": ("zeno-fcis-ingress", [
        ("lib", "measure_http_input_bytes"), ("lib", "measure_configuration_bytes"),
    ]),
    "cli": ("zeno-fcis-cli", [
        ("bin", "measure_signature_inputs"),
        ("bin", "measure_map_values"),
        ("bin", "measure_guard_rows"),
        ("bin", "measure_destination_bytes"),
        ("bin", "measure_conformance_coverage"),
        ("bin", "measure_door_documents_and_inputs"),
        ("service_runtime", "measure_journal_item_scan"),
        ("compliance_input_limits", "measure_compliance_inputs"),
        ("optimize_cli", "measure_optimizer_strategy_bytes"),
    ]),
}


def source_identity():
    files = subprocess.check_output(["git", "diff", "--name-only", "--", "*.rs"], cwd=ROOT, text=True).splitlines()
    files += subprocess.check_output(["git", "ls-files", "--others", "--exclude-standard", "--", "*.rs"], cwd=ROOT, text=True).splitlines()
    return {name: hashlib.sha256((ROOT / name).read_bytes()).hexdigest() for name in sorted(files)}


def target_args(target):
    return ["--lib"] if target == "lib" else ["--bin", "zeno-fcis"] if target == "bin" else ["--test", target]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--crate", choices=CASES, required=True)
    parser.add_argument("--filter", help="one measurement filter within the selected crate")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--logs", type=Path, required=True)
    args = parser.parse_args()
    if args.out.exists() or args.logs.exists():
        parser.error("choose new evidence paths")
    args.logs.mkdir(parents=True)
    resource.setrlimit(resource.RLIMIT_AS, (MEMORY_BYTES, MEMORY_BYTES))
    env = dict(os.environ, CARGO_TARGET_DIR=str(ROOT.parent / "cargo-target"),
               CARGO_PROFILE_DEV_DEBUG="0", CARGO_PROFILE_TEST_DEBUG="0",
               TMPDIR=str(ROOT.parent / "tmp"))
    package, cases = CASES[args.crate]
    if args.filter:
        cases = [(target, name) for target, name in cases if name == args.filter]
        if not cases:
            parser.error("filter not found")
    identity = source_identity()
    result = {"source_commit": subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip(),
              "modified_rust_sources": identity, "memory_cap_bytes": MEMORY_BYTES,
              "crate": package, "observations": [], "authority": "none"}
    for target, name in cases:
        for count in COUNTS:
            log = args.logs / f"{name}-{count}.log"
            command = (["/usr/bin/time", "-v", "cargo", "run", "--offline", "-p", package, "-j", "4",
                        "--example", target.split(":", 1)[1], "--", str(count)] if target.startswith("example:") else
                       ["/usr/bin/time", "-v", "cargo", "test", "--offline", "-p", package, "-j", "4",
                        *target_args(target), name, "--", "--ignored", "--nocapture", "--test-threads=1"])
            began = time.monotonic()
            with log.open("w") as stream:
                stream.write(json.dumps({"command": command, "CAPS_SWEEP_COUNT": count}) + "\n")
                stream.flush()
                completed = subprocess.run(command, cwd=ROOT, env=dict(env, CAPS_SWEEP_COUNT=str(count)),
                                           stdout=stream, stderr=subprocess.STDOUT)
            text = log.read_text()
            rows = [json.loads(row) for row in re.findall(r"CAPS_MEASURE (\{[^\n]+\})", text)]
            peak = re.search(r"Maximum resident set size \(kbytes\): (\d+)", text)
            observation = {"target": target, "filter": name, "count": count, "exit": completed.returncode,
                           "elapsed_seconds": time.monotonic() - began, "rows": rows,
                           "peak_rss_kib": int(peak[1]) if peak else None, "log": str(log)}
            result["observations"].append(observation)
            args.out.write_text(json.dumps(result, indent=2) + "\n")
            print(json.dumps(observation), flush=True)
            if completed.returncode or not rows:
                raise RuntimeError(f"failed or absent measurement: {log}")
            if source_identity() != identity:
                raise RuntimeError("Rust source changed during measurement")


if __name__ == "__main__":
    main()
