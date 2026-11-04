#!/usr/bin/env python3
"""Bounded local operations for generated scalar SQLite applications.

The application supplies its own executable; history replays through its actual
Authority. SQLite backup and the existing submission-journal lock give one
consistent image, including ACK state and original delivery identities. Restore
is single-use, to the original absent path. It never creates a second store.
"""
from __future__ import annotations

import argparse
from contextlib import closing, contextmanager
import hashlib
import json
import os
from pathlib import Path
import shutil
import sqlite3
import stat
import subprocess
import sys
import tempfile

try:
    import fcntl
    import resource
except ImportError:
    fcntl = None

SCHEMA = "zeno-fcis/application-snapshot/1"
# Bound local copy/replay work. Larger deployments need a separately qualified
# operations profile; --max-bytes can select a smaller operator quota.
MAX_BYTES = 64 * 1024 * 1024
# Metadata contains hashes/counts, never history or an unbounded delivery list.
MANIFEST_BYTES = 64 * 1024
# A stuck auditor/lock cannot hang an operator indefinitely.
AUDIT_SECONDS = 30
# Limit the child replay's address space and reports as well as its duration.
# Large histories require another operations profile rather than an OOM/hang.
AUDIT_MEMORY_BYTES = 768 * 1024 * 1024
AUDIT_REPORT_BYTES = 8 * 1024 * 1024
# Stream file hashing/copying with a bounded 64 KiB working buffer.
CHUNK_BYTES = 64 * 1024
# A readiness floor for SQLite journal/metadata headroom, not a reservation
# against concurrent disk users or a guarantee that every future write fits.
MIN_FREE_BYTES = 1024 * 1024
FILES = ("store.sqlite", "store.sqlite.submissions")


class Refused(ValueError):
    pass


def regular(path, cap):
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        raise Refused(f"NonregularOrAliasedFile: {path}")
    if info.st_size > cap:
        raise Refused(f"ResourceLimit: {path} exceeds the {cap}-byte operations quota")
    return info.st_size


def chunks(path, cap):
    """Enforce the byte quota during streaming even if a source grows."""
    with path.open("rb") as stream:
        remaining = cap
        while chunk := stream.read(min(CHUNK_BYTES, remaining + 1)):
            remaining -= len(chunk)
            if remaining < 0:
                raise Refused(f"ResourceLimit: {path} grew beyond the {cap}-byte operations quota")
            yield chunk


def digest(path, cap=MAX_BYTES):
    value = hashlib.sha256()
    for chunk in chunks(path, cap):
        value.update(chunk)
    return value.hexdigest()


def sync_directory(path):
    descriptor = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


def write_new(path, data):
    with path.open("xb") as stream:
        stream.write(data)
        stream.flush()
        os.fsync(stream.fileno())


def copy_new(source, target, cap=MAX_BYTES):
    with target.open("xb") as outgoing:
        for chunk in chunks(source, cap):
            outgoing.write(chunk)
        outgoing.flush()
        os.fsync(outgoing.fileno())


def connect(path, mode):
    # sqlite3.Connection's own context manager ends a transaction but does not
    # close the connection. A completed image must have no live WAL handles.
    return closing(sqlite3.connect(path.resolve().as_uri() + f"?mode={mode}", uri=True, timeout=AUDIT_SECONDS))


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise Refused(f"DuplicateManifestKey: {key}")
        result[key] = value
    return result


def app_report(app, arguments):
    def limits():
        # Keep crash diagnostics in the bounded reports, without large core files.
        resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
        resource.setrlimit(resource.RLIMIT_AS, (AUDIT_MEMORY_BYTES, AUDIT_MEMORY_BYTES))
        resource.setrlimit(resource.RLIMIT_FSIZE, (AUDIT_REPORT_BYTES, AUDIT_REPORT_BYTES))
    with tempfile.TemporaryFile() as output, tempfile.TemporaryFile() as errors:
        result = subprocess.run([str(app), *arguments, "--format", "json"],
                                stdout=output, stderr=errors, timeout=AUDIT_SECONDS, preexec_fn=limits)
        output.seek(0)
        errors.seek(0)
        text, diagnostic = output.read(AUDIT_REPORT_BYTES).decode(), errors.read(AUDIT_REPORT_BYTES).decode()
    if result.returncode:
        raise Refused(f"ReplayRefused: {diagnostic.strip() or text.strip()}")
    return json.loads(text, object_pairs_hook=unique_object)


def audit(app, database):
    # history is read-only and checks the journal against every retained commit,
    # all lineage bindings and actual Authority replay. It performs no delivery.
    report = app_report(app, ["history", str(database)])
    if report.get("status") != "history":
        raise Refused("InvalidAuditReport: expected history")
    return {key: report[key] for key in ("contract_version", "commits", "pending", "upgrades")}


def delivery_state(database):
    # A compact digest of every identity/content/ACK row, in stable order.
    # The native audit checks these identities against retained publications.
    value = hashlib.sha256(b"zeno-fcis/snapshot-deliveries/1\0")
    pending = 0
    with connect(database, "ro") as connection:
        for identity, entry, acknowledged in connection.execute(
                "SELECT delivery_id,entry_hash,acknowledged FROM v2_deliveries ORDER BY sequence,lane,ordinal"):
            if len(identity) != 32 or len(entry) != 32 or acknowledged not in (0, 1):
                raise Refused("InvalidDeliveryRow")
            value.update(identity + entry + bytes([acknowledged]))
            pending += 1 - acknowledged
    return {"sha256": value.hexdigest(), "pending": pending}


@contextmanager
def locked_source(database, cap):
    if fcntl is None:
        raise Refused("PlatformUnsupported: POSIX journal locking is required")
    journal = Path(str(database) + ".submissions")
    regular(database, cap)
    regular(journal, cap)
    with journal.open("rb") as stream:
        # The same shared lock as native history blocks submit's exclusive lock.
        fcntl.flock(stream, fcntl.LOCK_SH | fcntl.LOCK_NB)
        with connect(database, "rw") as fence:
            fence.execute("BEGIN IMMEDIATE")
            try:
                for path in (database, journal, Path(str(database) + "-wal")):
                    if os.path.lexists(path):
                        regular(path, cap)
                yield journal
            finally:
                fence.rollback()


def describe(app, database):
    head = audit(app, database)
    deliveries = delivery_state(database)
    if head["pending"] != deliveries["pending"]:
        raise Refused("SnapshotChanged: pending count differs from audited store")
    return {"head": head, "deliveries": deliveries}


def snapshot(app, database, destination, cap):
    if os.path.lexists(destination):
        raise Refused("SnapshotExists: choose a new snapshot directory")
    regular(database, cap)
    regular(Path(str(database) + ".submissions"), cap)
    database = database.resolve(strict=True)
    staging = Path(tempfile.mkdtemp(prefix=".snapshot-partial-", dir=destination.parent))
    # A failure leaves the private staging directory for diagnosis. The named
    # destination is published only after all checks and synchronization.
    with locked_source(database, cap) as journal:
        required = sum(path.stat().st_size for path in
                       (database, journal, Path(str(database) + "-wal")) if path.exists()) + MIN_FREE_BYTES
        if shutil.disk_usage(destination.parent).free < required:
            raise Refused("DiskSpaceBelowPolicy: insufficient snapshot copy headroom")
        image = staging / FILES[0]
        with connect(database, "ro") as source, closing(sqlite3.connect(image)) as target:
            source.backup(target)
            # Only the copy changes journal mode. The bundle must be complete
            # without sidecars, even when the live source has an active WAL.
            if target.execute("PRAGMA journal_mode=DELETE").fetchone() != ("delete",):
                raise Refused("SnapshotJournalMode: cannot make a standalone backup image")
        regular(image, cap)
        with image.open("rb") as stream:
            os.fsync(stream.fileno())
        copy_new(journal, staging / FILES[1], cap)
        description = describe(app, image)
        manifest = {"schema": SCHEMA, "source": str(database),
                    "files": {name: {"bytes": regular(staging / name, cap),
                                     "sha256": digest(staging / name, cap)} for name in FILES},
                    **description}
        write_new(staging / "snapshot.json", (json.dumps(manifest, sort_keys=True) + "\n").encode())
        sync_directory(staging)
        # mkdir reserves the absent name. A snapshot without its final manifest
        # cannot restore; publishing each file never overwrites another bundle.
        destination.mkdir(mode=0o700)
        for name in (*FILES, "snapshot.json"):
            os.link(staging / name, destination / name)
            (staging / name).unlink()
        sync_directory(destination)
        sync_directory(destination.parent)
    staging.rmdir()
    return {"status": "snapshot", "path": str(destination), **description}


def verified(app, bundle, cap):
    if bundle.is_symlink() or not bundle.is_dir():
        raise Refused("NonregularSnapshotDirectory")
    regular(bundle / "snapshot.json", MANIFEST_BYTES)
    try:
        text = b"".join(chunks(bundle / "snapshot.json", MANIFEST_BYTES)).decode("utf-8")
        manifest = json.loads(text, object_pairs_hook=unique_object)
    except (json.JSONDecodeError, RecursionError) as error:
        raise Refused("SnapshotSchema: malformed or too deeply nested manifest") from error
    if (type(manifest) is not dict or set(manifest) != {"schema", "source", "files", "head", "deliveries"}
            or manifest["schema"] != SCHEMA or not isinstance(manifest["source"], str)
            or not Path(manifest["source"]).is_absolute()
            or type(manifest["files"]) is not dict or set(manifest["files"]) != set(FILES)):
        raise Refused("SnapshotSchema: unsupported snapshot manifest")
    head, deliveries = manifest["head"], manifest["deliveries"]
    hexadecimal = lambda value: type(value) is str and len(value) == 64 and all(c in "0123456789abcdef" for c in value)
    if (type(head) is not dict or set(head) != {"contract_version", "commits", "pending", "upgrades"}
            or any(type(v) is not int or v < 0 for v in head.values()) or head["contract_version"] == 0
            or type(deliveries) is not dict or set(deliveries) != {"sha256", "pending"}
            or not hexadecimal(deliveries["sha256"]) or type(deliveries["pending"]) is not int
            or deliveries["pending"] != head["pending"]):
        raise Refused("SnapshotSchema: invalid counts or delivery commitment")
    for name in FILES:
        item = manifest["files"][name]
        if (type(item) is not dict or set(item) != {"bytes", "sha256"}
                or type(item["bytes"]) is not int or item["bytes"] < 0 or not hexadecimal(item["sha256"])):
            raise Refused("SnapshotSchema: invalid file metadata")
        size = regular(bundle / name, cap)
        if manifest["files"][name] != {"bytes": size, "sha256": digest(bundle / name, cap)}:
            raise Refused(f"SnapshotDigestMismatch: {name}")
    description = describe(app, bundle / FILES[0])
    if any(description[key] != manifest[key] for key in description):
        raise Refused("SnapshotReplayMismatch: manifest differs from checked contents")
    return manifest


def finish_restore(app, bundle, database, staging, manifest, cap):
    """Finish only the retained, consumed attempt while its marker is locked.

    An existing database is never replaced. Once the staging image has been
    detached, this attempt cannot publish again. Operators must preserve any
    published database and journal, even when a later step reports failure.
    """
    journal = Path(str(database) + ".submissions")
    for path in (database, Path(str(database) + "-wal"), Path(str(database) + "-shm")):
        if os.path.lexists(path):
            raise Refused(f"RestoreTargetExists: cannot resume over a store or sidecar: {path}")
    if staging.is_symlink() or not staging.is_dir():
        raise Refused("RestoreResumeStaging: retained attempt directory is missing or aliased")
    image, staged_journal = (staging / name for name in FILES)
    regular(image, cap)
    if digest(image, cap) != manifest["files"][FILES[0]]["sha256"]:
        raise Refused("RestoreResumeStaging: database differs from consumed attempt")
    if os.path.lexists(journal):
        if os.path.lexists(staged_journal):
            # A crash can cut the link/unlink pair. Admit only this exact pair
            # of links, then finish detaching the retained staging name.
            source, target = staged_journal.lstat(), journal.lstat()
            if (stat.S_ISREG(source.st_mode) and stat.S_ISREG(target.st_mode)
                    and source.st_nlink == 2 and target.st_nlink == 2
                    and (source.st_dev, source.st_ino) == (target.st_dev, target.st_ino)):
                staged_journal.unlink()
            else:
                # A prior replay refusal can retain its separate audit copy.
                regular(staged_journal, cap)
                if digest(staged_journal, cap) != manifest["files"][FILES[1]]["sha256"]:
                    raise Refused("RestoreResumeJournal: retained audit journal differs")
        regular(journal, cap)
    else:
        regular(staged_journal, cap)
        if digest(staged_journal, cap) != manifest["files"][FILES[1]]["sha256"]:
            raise Refused("RestoreResumeJournal: retained journal differs")
        os.link(staged_journal, journal)
        staged_journal.unlink()
    with journal.open("rb") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if digest(journal, cap) != manifest["files"][FILES[1]]["sha256"]:
            raise Refused("RestoreResumeJournal: published journal differs")
        # Audit needs the journal beside the staged image. Copy it temporarily;
        # it is the already checked exact bytes, not a new publication identity.
        if not staged_journal.exists():
            copy_new(journal, staged_journal, cap)
        description = describe(app, image)
        if description != {key: manifest[key] for key in ("head", "deliveries")}:
            raise Refused("SnapshotChangedDuringRestore")
        staged_journal.unlink()
        # No overwrite: a competing publication makes this link fail closed.
        os.link(image, database)
        image.unlink()
        sync_directory(database.parent)
        write_new(bundle / "RESTORE_COMPLETE.json", b'{"status":"restored"}\n')
        sync_directory(bundle)
    staging.rmdir()
    sync_directory(database.parent)
    return {"status": "restored", "path": str(database),
            **{key: manifest[key] for key in ("head", "deliveries")}}


def resume_restore(app, bundle, database, cap):
    if os.path.lexists(bundle / "RESTORE_COMPLETE.json"):
        raise Refused("SnapshotConsumed: the restore already completed")
    manifest = verified(app, bundle, cap)
    database = database.resolve(strict=False)
    if str(database) != manifest["source"]:
        raise Refused("RestorePathMismatch: resume only the original deployment path")
    marker = bundle / "RESTORED.json"
    try:
        regular(marker, MANIFEST_BYTES)
    except FileNotFoundError as error:
        raise Refused("RestoreResumeMetadata: no consumed attempt marker") from error
    with marker.open("rb") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        try:
            attempt = json.loads(lock.read(MANIFEST_BYTES).decode(), object_pairs_hook=unique_object)
        except (UnicodeError, json.JSONDecodeError, RecursionError) as error:
            raise Refused("RestoreResumeMetadata: malformed attempt marker") from error
        if (type(attempt) is not dict or set(attempt) != {"source", "snapshot_sha256", "staging"}
                or attempt["source"] != str(database)
                or attempt["snapshot_sha256"] != digest(bundle / "snapshot.json", MANIFEST_BYTES)
                or type(attempt["staging"]) is not str
                or not attempt["staging"].startswith(".restore-partial-")
                or Path(attempt["staging"]).name != attempt["staging"]):
            raise Refused("RestoreResumeMetadata: marker does not bind a retained attempt")
        if os.path.lexists(bundle / "RESTORE_COMPLETE.json"):
            raise Refused("SnapshotConsumed: the restore already completed")
        return finish_restore(app, bundle, database, database.parent / attempt["staging"], manifest, cap)


def restore(app, bundle, database, cap, *, resume=False):
    if fcntl is None:
        raise Refused("PlatformUnsupported: POSIX journal locking is required")
    if resume:
        return resume_restore(app, bundle, database, cap)
    if os.path.lexists(bundle / "RESTORED.json") or os.path.lexists(bundle / "RESTORE_COMPLETE.json"):
        raise Refused("SnapshotConsumed: this snapshot has already been used for restore")
    manifest = verified(app, bundle, cap)
    database = database.resolve(strict=False)
    if str(database) != manifest["source"]:
        raise Refused("RestorePathMismatch: restore only the original deployment path")
    journal = Path(str(database) + ".submissions")
    for path in (database, journal, Path(str(database) + "-wal"), Path(str(database) + "-shm")):
        if os.path.lexists(path):
            raise Refused(f"RestoreTargetExists: retire the original store and sidecars first: {path}")
    if shutil.disk_usage(database.parent).free < sum(item["bytes"] for item in manifest["files"].values()) + MIN_FREE_BYTES:
        raise Refused("DiskSpaceBelowPolicy: insufficient restore copy headroom")
    staging = Path(tempfile.mkdtemp(prefix=".restore-partial-", dir=database.parent))
    for name in FILES:
        copy_new(bundle / name, staging / name, cap)
    # Verify the copied bytes too. A changed bundle cannot race the first check.
    for name in FILES:
        if digest(staging / name, cap) != manifest["files"][name]["sha256"]:
            raise Refused("SnapshotChangedDuringRestore")
    if describe(app, staging / FILES[0]) != {key: manifest[key] for key in ("head", "deliveries")}:
        raise Refused("SnapshotChangedDuringRestore")
    # Persist the exact retained attempt before consumption, so --resume can
    # finish this attempt without recreating a consumed snapshot or a live DB.
    sync_directory(staging)
    sync_directory(database.parent)
    write_new(bundle / "RESTORED.json", (json.dumps({"source": str(database),
              "snapshot_sha256": digest(bundle / "snapshot.json", MANIFEST_BYTES),
              "staging": staging.name}, sort_keys=True) + "\n").encode())
    sync_directory(bundle)
    return resume_restore(app, bundle, database, cap)


def health(app, database, cap, min_free):
    with locked_source(database, cap):
        description = describe(app, database)
        version = app_report(app, ["version"])
        if version.get("status") != "version" or version.get("contract_version") != description["head"]["contract_version"]:
            raise Refused("UpgradeRequired: this application cannot submit to the retained store version")
        free = shutil.disk_usage(database.parent).free
        required = max(MIN_FREE_BYTES, min_free)
        if free < required:
            raise Refused(f"DiskSpaceBelowPolicy: {free} free bytes, {required} required")
        return {"status": "healthy", "ready": True, "free_bytes": free,
                "database_bytes": regular(database, cap), **description}


class Parser(argparse.ArgumentParser):
    def error(self, message):
        raise Refused(f"Usage: {message}")


def main():
    parser = Parser(description=__doc__)
    # The generated CLI inserts its own executable before all caller arguments.
    # This positional binding cannot be replaced by a repeated --app option.
    parser.add_argument("app", type=Path)
    parser.add_argument("command", choices=("snapshot", "restore", "health"))
    parser.add_argument("paths", nargs="+", type=Path)
    parser.add_argument("--out", type=Path)
    parser.add_argument("--resume", action="store_true", help="finish only a consumed restore whose database is still absent")
    parser.add_argument("--max-bytes", type=int, default=MAX_BYTES)
    parser.add_argument("--min-free-bytes", type=int, default=0)
    parser.add_argument("--format", choices=("json", "human"), default="human")
    try:
        args = parser.parse_args()
        if fcntl is None:
            raise Refused("PlatformUnsupported: POSIX operations are required")
        if not 0 < args.max_bytes <= MAX_BYTES or args.min_free_bytes < 0:
            raise Refused(f"Usage: --max-bytes must be in 1..={MAX_BYTES}; free-byte policy is nonnegative")
        if args.command == "snapshot" and len(args.paths) == 1 and args.out and not args.min_free_bytes and not args.resume:
            report = snapshot(args.app, args.paths[0], args.out, args.max_bytes)
        elif args.command == "restore" and len(args.paths) == 2 and args.out is None and not args.min_free_bytes:
            report = restore(args.app, args.paths[0], args.paths[1], args.max_bytes, resume=args.resume)
        elif args.command == "health" and len(args.paths) == 1 and args.out is None and not args.resume:
            report = health(args.app, args.paths[0], args.max_bytes, args.min_free_bytes)
        else:
            raise Refused("Usage: snapshot DB --out DIR | restore DIR DB [--resume] | health DB")
        print(json.dumps(report, sort_keys=True) if args.format == "json" else
              f"{report['status']}: contract version {report['head']['contract_version']}, "
              f"{report['head']['commits']} commits, {report['head']['pending']} pending deliveries")
        return 0
    except (OSError, ValueError, sqlite3.Error, subprocess.SubprocessError, KeyError, TypeError) as error:
        code = 64 if str(error).startswith("Usage:") else 1 if isinstance(error, Refused) else 3
        print(json.dumps({"status": "error", "error": {"code": "refused" if code != 3 else "io-error", "message": str(error)}}))
        print(str(error), file=sys.stderr)
        return code


if __name__ == "__main__":
    raise SystemExit(main())
