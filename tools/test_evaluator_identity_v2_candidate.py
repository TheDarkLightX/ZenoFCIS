"""Production candidate-path controls. Synthetic git fixtures can be retained
with ZENO_IDENTITY_TEST_KEEP; the builder uses that option to preserve git data.
"""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
from unittest import mock
import unittest

import evaluator_identity_v2_candidate as candidate
import evaluator_identity_v2_prototype as prototype
from test_evaluator_identity_v2_prototype import PlantedRepository, RC, closure, edit


class CandidatePath(PlantedRepository):
    def setUp(self):
        super().setUp()
        self.files = closure(RC)
        self.old = self.commit(self.files)
        pin = hashlib.sha256(self.files[prototype.MANIFEST].encode()).hexdigest()
        patch = mock.patch.object(candidate, "APPROVED_SOURCE_CLOSURE_SHA256", pin)
        patch.start()
        self.addCleanup(patch.stop)
        self.out = self.root.parent / (self.root.name + "-candidate")

    def test_version_only_relation_is_recorded_and_both_artifacts_replay(self):
        self.commit(closure("2.7.0"))
        record = candidate.prepare(self.root, self.out, [self.old])
        self.assertEqual(record, candidate.check(self.root, self.out))
        self.assertEqual(record["current"]["evaluator_v2"], prototype.measure(self.root, self.old)["v2"])
        self.assertEqual(record["activation"], "maintainer-approval-required")
        altered = json.loads(json.dumps(record))
        altered["predecessors"][0]["evaluator_v1"] = "0" * 64
        path = self.out / candidate.RECORD
        path.write_text(json.dumps(altered))
        with self.assertRaisesRegex(prototype.Refused, "PredecessorRecordMismatch"):
            candidate.check(self.root, self.out)
        path.write_text(json.dumps(record))
        rust = self.out / candidate.RUST
        rust.write_text(rust.read_text().replace("0x", "0y", 1))
        with self.assertRaisesRegex(prototype.Refused, "CandidateSourceMismatch"):
            candidate.check(self.root, self.out)

    def test_changed_evaluator_is_refused_before_any_output(self):
        self.commit(edit(closure("2.7.0"), "crates/b/src/lib.rs", "    1\n", "    2\n"))
        with self.assertRaisesRegex(prototype.Refused, "ChangedEvaluator: crates/b/src/lib.rs"):
            candidate.prepare(self.root, self.out, [self.old])
        self.assertFalse(self.out.exists())

    def test_closure_pin_change_requires_approval(self):
        path = self.root / prototype.MANIFEST
        path.write_text(path.read_text() + "\n")
        with self.assertRaisesRegex(prototype.Refused, "MaintainerApprovalRequired"):
            candidate.prepare(self.root, self.out, [])
        self.assertFalse(self.out.exists())

    def test_working_tree_is_measured_and_dirty_observers_refuse(self):
        path = self.root / "crates/b/src/lib.rs"
        path.write_text("pub fn b() -> u8 {\n    2\n}\n")
        record = candidate.relation(self.root, [])
        self.assertNotEqual(record["current"]["evaluator_v2"], prototype.measure(self.root, "HEAD")["v2"])
        with self.assertRaisesRegex(prototype.Refused, "ChangedEvaluator"):
            candidate.relation(self.root, [self.old])
        path.write_text('pub const V: &str = env!("CARGO_PKG_VERSION");\n')
        with self.assertRaisesRegex(prototype.Refused, "can observe the release version"):
            candidate.relation(self.root, [])

    def test_source_drift_refuses_and_never_publishes(self):
        real_measure = prototype.measure
        changed = False
        def measure(root, revision):
            nonlocal changed
            result = real_measure(root, revision)
            if revision == "WORKTREE" and not changed:
                changed = True
                (self.root / "crates/b/src/lib.rs").write_text("pub fn b() -> u8 {\n    2\n}\n")
            return result
        with mock.patch.object(prototype, "measure", side_effect=measure):
            with self.assertRaisesRegex(prototype.Refused, "SourceChanged"):
                candidate.prepare(self.root, self.out, [self.old])
        self.assertFalse(self.out.exists())

    def test_output_inside_source_and_duplicate_predecessors_are_refused(self):
        with self.assertRaisesRegex(prototype.Refused, "MaintainerApprovalRequired"):
            candidate.prepare(self.root, self.root / "new-runtime", [])
        with self.assertRaisesRegex(prototype.Refused, "DuplicatePredecessor"):
            candidate.prepare(self.root, self.out, [self.old, self.old])


class ActivationGate(unittest.TestCase):
    def test_real_cli_refuses_activation_and_preserves_the_active_pin_and_constant(self):
        paths = [candidate.ROOT / prototype.MANIFEST, candidate.ROOT / prototype.GENERATED]
        before = [path.read_bytes() for path in paths]
        result = subprocess.run([sys.executable, "-B", str(Path(candidate.__file__)), "activate"],
                                capture_output=True, text=True, check=False)
        self.assertEqual(result.returncode, 2)
        report = json.loads(result.stdout)
        self.assertIs(report["active"], False)
        self.assertIn("MaintainerApprovalRequired", report["reason"])
        self.assertEqual([path.read_bytes() for path in paths], before)


if __name__ == "__main__":
    unittest.main()
