#!/usr/bin/env python3
"""Exercise generated snapshot/restore/health, pending IDs and receiver deduplication.

Offline, behind the heavy-work lock. Uses the spend-approval fixture and its
actual generated CLI, SQLite store, Authority replay and file destination.
"""
import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import tempfile
import tomllib
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]


def call(binary, *arguments, code=0, contains=None):
    command = [str(binary), *(str(a) for a in arguments), "--format", "json"]
    result = subprocess.run(command, cwd=ROOT, capture_output=True, text=True, timeout=120)
    if result.returncode != code:
        raise RuntimeError(f"{command}: exit {result.returncode}: {result.stdout}\n{result.stderr}")
    report = json.loads(result.stdout)
    if contains and contains not in json.dumps(report):
        raise RuntimeError(f"missing named control {contains}: {report}")
    return report


def file_hash(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def check(directory):
    subprocess.run(["cargo", "+1.97.1", "build", "-p", "zeno-fcis-cli", "-j", "4", "--locked", "--offline"], cwd=ROOT, check=True)
    cli = Path(os.environ["CARGO_TARGET_DIR"]) / "debug/zeno-fcis"
    app = directory / "app"
    subprocess.run([str(cli), "--no-kb", "new", str(app), "--contract",
                    str(ROOT / "crates/zeno-fcis-cli/tests/fixtures/spend-approval"),
                    "--source", str(ROOT)], cwd=ROOT, check=True)
    subprocess.run(["cargo", "+1.97.1", "build", "--manifest-path", str(app / "Cargo.toml"),
                    "--locked", "--offline", "-j", "4"], cwd=ROOT, check=True)
    package = tomllib.loads((app / "Cargo.toml").read_text())["package"]["name"]
    binary = Path(os.environ["CARGO_TARGET_DIR"]) / "debug" / package
    database, bundle = directory / "store.sqlite", directory / "snapshot"
    journal = Path(str(database) + ".submissions")
    call(binary, "init", database)
    # A tier-3 request collects both officers' approvals before execution.
    for action, tier, role, board in (("Create", 3, "Clerk", "false"),
                                      ("Approve", 0, "Cfo", "false"),
                                      ("Approve", 0, "Ceo", "false"),
                                      ("Execute", 0, "Clerk", "true")):
        call(binary, "submit", database, f"action={action}", f"tier_requested={tier}",
             f"role={role}", f"board={board}", "within_limit=true")
    pending = call(binary, "pending", database)
    identity = pending["next"]["delivery_id"]
    fake = directory / "planted-auditor.py"
    fake.write_text('#!/usr/bin/env python3\nimport sys,json\nprint(json.dumps({"status":"version","contract_version":1} if "version" in sys.argv else {"status":"history","contract_version":1,"commits":999,"pending":1,"upgrades":0}))\n')
    fake.chmod(0o700)
    call(binary, "health", database, "--app", fake, code=64, contains="Usage")
    # Keep a real WAL connection open with uncheckpointed pages. Flip the ACK
    # twice in the fixture so the final logical contents remain unchanged.
    live = sqlite3.connect(database)
    live.execute("PRAGMA journal_mode=WAL")
    for acknowledged in (1, 0):
        live.execute("UPDATE v2_deliveries SET acknowledged=?", (acknowledged,))
        live.commit()
    wal = Path(str(database) + "-wal")
    if not wal.exists() or wal.stat().st_size == 0:
        raise RuntimeError("the active-WAL regression was not planted")
    healthy = call(binary, "health", database)
    if healthy["head"]["pending"] != 1 or healthy["ready"] is not True:
        raise RuntimeError(f"backlog not reported: {healthy}")
    original = {str(p): file_hash(p) for p in (database, journal)}
    call(binary, "health", database, "--resume", code=64, contains="Usage")
    call(binary, "health", database, "--max-bytes", 1, code=1, contains="ResourceLimit")
    call(binary, "health", database, "--min-free-bytes", 2**64 - 1, code=1, contains="DiskSpaceBelowPolicy")
    call(binary, "snapshot", database, "--out", directory / "too-small", "--max-bytes", 1,
         code=1, contains="ResourceLimit")
    saved = call(binary, "snapshot", database, "--out", bundle)
    if saved["head"] != healthy["head"]:
        raise RuntimeError("snapshot changed the audited head")
    if original != {str(p): file_hash(p) for p in (database, journal)}:
        raise RuntimeError("health or snapshot changed store/journal bytes")
    live.close()
    call(binary, "restore", bundle, database, "--resume", code=1, contains="RestoreResumeMetadata")
    call(binary, "restore", bundle, database, code=1, contains="RestoreTargetExists")
    call(binary, "restore", bundle, directory / "clone.sqlite", code=1, contains="RestorePathMismatch")
    controls = ["auditor-override", "active-wal", "quota", "disk-policy", "existing-target", "clone-path",
                "resume-without-attempt", "resume-wrong-command"]
    for label in ("tampered-hash", "tampered-replay", "missing-journal", "boolean-count", "deep-json"):
        damaged = directory / label
        shutil.copytree(bundle, damaged)
        manifest_path = damaged / "snapshot.json"
        manifest = json.loads(manifest_path.read_text())
        image = damaged / "store.sqlite"
        if label == "deep-json":
            # A valid JSON value deeper than this host parser's recursion guard.
            import sys
            depth = 2 * sys.getrecursionlimit()
            manifest_path.write_text("[" * depth + "0" + "]" * depth)
        elif label == "missing-journal":
            # Retain the omitted journal under another name as the control's evidence.
            (damaged / "store.sqlite.submissions").rename(damaged / "omitted-journal")
        elif label == "boolean-count":
            manifest["head"]["pending"] = True
            manifest_path.write_text(json.dumps(manifest))
        else:
            with sqlite3.connect(image) as connection:
                connection.execute("UPDATE v2_deliveries SET delivery_id=zeroblob(32)")
            if label == "tampered-replay":
                manifest["files"]["store.sqlite"] = {"bytes": image.stat().st_size, "sha256": file_hash(image)}
                manifest_path.write_text(json.dumps(manifest))
        result = subprocess.run([str(binary), "restore", str(damaged), str(database), "--format", "json"],
                                cwd=ROOT, capture_output=True, text=True, timeout=120)
        if result.returncode == 0 or "RestoreTargetExists" in result.stdout:
            raise RuntimeError(f"corruption bypassed verification: {label}: {result.stdout}")
        if label == "tampered-replay" and "ReplayRefused" not in result.stdout:
            raise RuntimeError(f"native replay was not the control's rejecting gate: {result.stdout}")
        controls.append(label)
    # Recipient has applied the original delivery, but restore loses its ACK.
    # The original ID must be retried, and the destination must not append twice.
    destination = directory / "receiver.jsonl"
    delivered = call(binary, "deliver", database, "--to", destination)
    if delivered["deliveries"] != [identity]:
        raise RuntimeError(f"unexpected delivery: {delivered}")
    recipient_before = destination.read_bytes()
    retired = directory / "retired"
    retired.mkdir()
    for path in (database, journal, Path(str(database) + "-wal"), Path(str(database) + "-shm")):
        if path.exists():
            path.rename(retired / path.name)
    # Plant ENOSPC in the generated helper at database publication. Its auditor
    # remains the actual application. Repair through the ordinary compiled CLI.
    spec = importlib.util.spec_from_file_location("generated_ops", app / "tools/operations.py")
    operations = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(operations)
    real_link = operations.os.link
    def interrupt_database(source, target):
        if target == database:
            raise OSError(28, "planted disk full before database publication")
        return real_link(source, target)
    with mock.patch.object(operations.os, "link", side_effect=interrupt_database):
        try:
            operations.restore(binary, bundle, database, operations.MAX_BYTES)
        except OSError as error:
            if error.errno != 28:
                raise
        else:
            raise RuntimeError("restore publication cut did not fire")
    if database.exists() or not journal.exists() or not (bundle / "RESTORED.json").exists():
        raise RuntimeError("interrupted native restore published the wrong files")
    call(binary, "restore", bundle, database, code=1, contains="SnapshotConsumed")
    call(binary, "restore", bundle, directory / "clone.sqlite", "--resume", code=1, contains="RestorePathMismatch")
    original_journal = journal.read_bytes()
    journal.write_bytes(original_journal + b"changed")
    call(binary, "restore", bundle, database, "--resume", code=1, contains="RestoreResumeJournal")
    journal.write_bytes(original_journal)
    restored = call(binary, "restore", bundle, database, "--resume")
    controls += ["interrupted-publication", "resume-clone-path", "resume-changed-journal"]
    if restored["deliveries"] != saved["deliveries"] or restored["head"] != saved["head"]:
        raise RuntimeError("restore changed retained delivery identities or ACK state")
    waiting = call(binary, "pending", database)
    if waiting["next"]["delivery_id"] != identity:
        raise RuntimeError("pending identity changed across restore")
    retried = call(binary, "deliver", database, "--to", destination)
    if retried["deliveries"] != [identity] or destination.read_bytes() != recipient_before:
        raise RuntimeError("restore duplicated receiver effect identity/content")
    call(binary, "restore", bundle, database, code=1, contains="SnapshotConsumed")
    controls.append("single-use")
    call(binary, "restore", bundle, database, "--resume", code=1, contains="SnapshotConsumed")
    final = call(binary, "health", database)
    if final["head"]["commits"] != 4 or final["head"]["pending"] != 0:
        raise RuntimeError(f"restored store not ready: {final}")
    return {"status": "passed", "pending_delivery_id": identity, "receiver_records": 1,
            "commits": final["head"]["commits"], "controls": controls}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--keep", type=Path)
    args = parser.parse_args()
    if args.keep:
        args.keep.mkdir()
        result = check(args.keep.resolve())
    else:
        with tempfile.TemporaryDirectory(prefix="generated-operations-") as directory:
            result = check(Path(directory))
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
