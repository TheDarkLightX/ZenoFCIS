"""Fault injection for the actual operations helper; native replay is qualified
separately by check_generated_operations.py using a real generated application.
"""
import errno
import importlib.util
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("generated_operations", ROOT / "crates/zeno-fcis-cli/contract-app/tools/operations.py")
ops = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ops)


class OperationsFaults(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="operations-fault-")
        self.root = Path(self.temp.name)
        self.database = self.root / "original.sqlite"
        self.journal = Path(str(self.database) + ".submissions")
        with sqlite3.connect(self.database) as connection:
            connection.execute("CREATE TABLE v2_deliveries(sequence,lane,ordinal,delivery_id,entry_hash,acknowledged)")
        self.journal.write_bytes(b"")
        self.app = self.root / "auditor.py"
        self.app.write_text('#!/usr/bin/env python3\nprint(\'{"status":"history","contract_version":1,"commits":0,"pending":0,"upgrades":0}\')\n')
        self.app.chmod(0o700)
        self.bundle = self.root / "snapshot"

    def tearDown(self):
        self.temp.cleanup()

    def snapshot(self):
        return ops.snapshot(self.app, self.database, self.bundle, ops.MAX_BYTES)

    def test_enospc_before_snapshot_publication_preserves_original(self):
        before = self.database.read_bytes(), self.journal.read_bytes()
        with mock.patch.object(ops, "write_new", side_effect=OSError(errno.ENOSPC, "planted disk full")):
            with self.assertRaises(OSError):
                self.snapshot()
        self.assertFalse(self.bundle.exists())
        self.assertEqual((self.database.read_bytes(), self.journal.read_bytes()), before)

    def test_restore_interruption_cannot_publish_database_without_journal_or_reuse_snapshot(self):
        self.snapshot()
        self.database.rename(self.root / "retired.sqlite")
        self.journal.rename(self.root / "retired.submissions")
        real_link = ops.os.link
        def fail_database(source, destination):
            if destination == self.database:
                raise OSError(errno.ENOSPC, "planted interruption before database publication")
            return real_link(source, destination)
        with mock.patch.object(ops.os, "link", side_effect=fail_database):
            with self.assertRaises(OSError):
                ops.restore(self.app, self.bundle, self.database, ops.MAX_BYTES)
        self.assertFalse(self.database.exists())
        self.assertTrue(self.journal.exists())
        with self.assertRaisesRegex(ops.Refused, "SnapshotConsumed"):
            ops.restore(self.app, self.bundle, self.database, ops.MAX_BYTES)

    def test_boolean_and_duplicate_metadata_are_refused_before_replay(self):
        self.snapshot()
        path = self.bundle / "snapshot.json"
        original = path.read_text()
        boolean = json.loads(original)
        boolean["head"]["pending"] = False
        for control in (json.dumps(boolean), original.replace('"schema":', '"schema":"forged","schema":', 1)):
            path.write_text(control)
            with mock.patch.object(ops, "describe", side_effect=AssertionError("invalid metadata reached replay")):
                with self.assertRaises(ops.Refused):
                    ops.verified(self.app, self.bundle, ops.MAX_BYTES)

    def test_active_submission_lock_refuses_without_waiting(self):
        with self.journal.open("rb") as lock:
            ops.fcntl.flock(lock, ops.fcntl.LOCK_EX | ops.fcntl.LOCK_NB)
            with self.assertRaises(BlockingIOError):
                with ops.locked_source(self.database, ops.MAX_BYTES):
                    self.fail("busy submission lock admitted")

    def test_active_wal_is_copied_without_retaining_or_needing_sidecars(self):
        with sqlite3.connect(self.database) as writer:
            writer.execute("PRAGMA journal_mode=WAL")
            writer.execute("INSERT INTO v2_deliveries VALUES(1,1,0,?,?,0)", (bytes([1]) * 32, bytes([2]) * 32))
            writer.commit()
            self.app.write_text('#!/usr/bin/env python3\nprint(\'{"status":"history","contract_version":1,"commits":1,"pending":1,"upgrades":0}\')\n')
            self.snapshot()
            checked = ops.verified(self.app, self.bundle, ops.MAX_BYTES)
            self.assertEqual(checked["head"]["pending"], 1)
            self.assertEqual({p.name for p in self.bundle.iterdir()}, {*ops.FILES, "snapshot.json"})

    def test_deep_json_is_a_named_refusal(self):
        self.snapshot()
        (self.bundle / "snapshot.json").write_text("[" * 1200 + "0" + "]" * 1200)
        with self.assertRaisesRegex(ops.Refused, "SnapshotSchema"):
            ops.verified(self.app, self.bundle, ops.MAX_BYTES)

    def test_streaming_copy_and_hash_enforce_the_quota_while_reading(self):
        source = self.root / "oversize"
        source.write_bytes(b"ab")
        with self.assertRaisesRegex(ops.Refused, "ResourceLimit"):
            ops.copy_new(source, self.root / "copy", 1)
        with self.assertRaisesRegex(ops.Refused, "ResourceLimit"):
            ops.digest(source, 1)
        self.assertLessEqual((self.root / "copy").stat().st_size, 1)


if __name__ == "__main__":
    unittest.main()
