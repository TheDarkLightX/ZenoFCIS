#!/usr/bin/env python3
"""Prepare/check an inactive evaluator-v2 candidate and recorded predecessors.

No runtime, approved closure pin or generated evaluator is changed. Activation
requires the maintainer decisions and 19 gate requalifications in F27-31.
Candidate output must be outside the source tree and in a new directory.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import sys

from check_authority_v2 import APPROVED_SOURCE_CLOSURE_SHA256
import evaluator_identity_v2_prototype as prototype

ROOT = Path(__file__).resolve().parents[1]
SCHEMA = "zeno-fcis/evaluator-predecessors-candidate/1"
RECORD = "evaluator-predecessors.json"
RUST = "evaluator-candidate.rs"
# A relation needs only earlier releases; cap metadata parsing and review work.
MAX_RECORD_BYTES = 1024 * 1024
MAX_PREDECESSORS = 64


def approved(root, commit=None):
    payload = prototype.read_files(root, commit, [prototype.MANIFEST])[prototype.MANIFEST]
    if hashlib.sha256(payload).hexdigest() != APPROVED_SOURCE_CLOSURE_SHA256:
        raise prototype.Refused("MaintainerApprovalRequired: source closure pin differs")
    return payload


def relation(root, predecessors):
    if len(predecessors) > MAX_PREDECESSORS:
        raise prototype.Refused("PredecessorLimit: at most 64 reviewed earlier releases")
    manifest = approved(root)
    now = prototype.measure(root, "WORKTREE")
    rows = []
    seen = set()
    for reference in predecessors:
        then = prototype.measure(root, reference)
        approved(root, then["commit"])
        if then["commit"] in seen:
            raise prototype.Refused("DuplicatePredecessor: commit listed twice")
        seen.add(then["commit"])
        changed = prototype.changed_rows(then, now, "_normalized")
        if changed:
            raise prototype.Refused("ChangedEvaluator: " + ", ".join(changed))
        rows.append({"commit": then["commit"], "release": then["release_version"],
                     "evaluator_v1": then["v1"]})
    # Re-read actual source bytes and observer premises after the computation.
    after = prototype.measure(root, "WORKTREE")
    if (manifest != approved(root) or now["_files"] != after["_files"]
            or now["_pins"] != after["_pins"] or now["v2"] != after["v2"]
            or now["v1_equals_compiled"] != after["v1_equals_compiled"]):
        raise prototype.Refused("SourceChanged: working tree changed during preparation")
    return {"schema": SCHEMA, "activation": "maintainer-approval-required",
            "closure_manifest_sha256": APPROVED_SOURCE_CLOSURE_SHA256,
            "current": {"release": now["release_version"], "evaluator_v1": now["v1"],
                        "evaluator_v2": now["v2"], "compiled_v1_matches": now["v1_equals_compiled"]},
            "predecessors": sorted(rows, key=lambda row: row["commit"])}


def rust(record):
    def array(value):
        return "[" + ", ".join("0x" + value[i:i + 2] for i in range(0, 64, 2)) + "]"
    predecessors = ",\n    ".join(array(row["evaluator_v1"]) for row in record["predecessors"])
    return ("// Inactive candidate. No runtime consumer may use this before F27-31 approval/requalification.\n"
            "pub const CANDIDATE_ENCODING: u32 = 2;\n"
            f"pub const CANDIDATE_EVALUATOR: [u8; 32] = {array(record['current']['evaluator_v2'])};\n"
            f"pub const CANDIDATE_PREDECESSORS: &[[u8; 32]] = &[\n    {predecessors}\n];\n")


def unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise prototype.Refused("DuplicateRecordKey: " + key)
        result[key] = value
    return result


def read_record(path):
    data = prototype.read_files(path.parent, None, [path.name])[path.name]
    if len(data) > MAX_RECORD_BYTES:
        raise prototype.Refused("RecordLimit: predecessor metadata exceeds 1 MiB")
    try:
        record = json.loads(data, object_pairs_hook=unique)
        if type(record) is not dict or set(record) != {
                "schema", "activation", "closure_manifest_sha256", "current", "predecessors"}:
            raise ValueError("record fields")
        if record["schema"] != SCHEMA or record["activation"] != "maintainer-approval-required":
            raise ValueError("schema or activation")
        rows = record["predecessors"]
        if type(rows) is not list or len(rows) > MAX_PREDECESSORS:
            raise ValueError("predecessor rows")
        for row in rows:
            if type(row) is not dict or set(row) != {"commit", "release", "evaluator_v1"}:
                raise ValueError("predecessor fields")
            if any(type(row[k]) is not str for k in row):
                raise ValueError("predecessor types")
        return record
    except (ValueError, KeyError, TypeError, RecursionError) as error:
        raise prototype.Refused(f"InvalidPredecessorRecord: {error}") from error


def check(root, directory):
    record = read_record(directory / RECORD)
    expected = relation(root, [row["commit"] for row in record["predecessors"]])
    if record != expected:
        raise prototype.Refused("PredecessorRecordMismatch: recomputation differs")
    actual = prototype.read_files(directory, None, [RUST])[RUST].decode()
    if actual != rust(expected):
        raise prototype.Refused("CandidateSourceMismatch: recomputation differs")
    return expected


def prepare(root, directory, predecessors):
    directory = directory.resolve()
    if directory.is_relative_to(root.resolve()):
        raise prototype.Refused("MaintainerApprovalRequired: candidate output must be outside the source tree")
    record = relation(root, predecessors)
    directory.mkdir()
    (directory / RECORD).write_text(json.dumps(record, indent=2, sort_keys=True) + "\n")
    (directory / RUST).write_text(rust(record))
    check(root, directory)
    return record


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    make = commands.add_parser("prepare")
    make.add_argument("--out", type=Path, required=True)
    make.add_argument("--predecessor", action="append", default=[])
    verify = commands.add_parser("check")
    verify.add_argument("directory", type=Path)
    commands.add_parser("activate", help="refused until maintainer approval and runtime qualification")
    args = parser.parse_args()
    try:
        if args.command == "activate":
            raise prototype.Refused("MaintainerApprovalRequired: decide closure/encoding, predecessor authority, receipt migration and rerun the 19 gates; runtime activation is not implemented")
        record = prepare(ROOT, args.out, args.predecessor) if args.command == "prepare" else check(ROOT, args.directory)
        print(json.dumps({"status": "candidate-checked", "active": False, "record": record}, sort_keys=True))
        return 0
    except (OSError, ValueError, KeyError, TypeError, RecursionError) as error:
        print(json.dumps({"status": "refused", "active": False, "reason": str(error)}, sort_keys=True))
        return 2 if "MaintainerApprovalRequired" in str(error) else 1


if __name__ == "__main__":
    raise SystemExit(main())
