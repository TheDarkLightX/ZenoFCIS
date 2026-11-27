"""Source identity controls run fresh processes on independent checkout copies."""

import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from test_input_schema import HERE, ROOT, WATCHDOG_SECONDS


class SourceBindingTests(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.zal = root / "checkout/integrations/zal"
        shutil.copytree(HERE, self.zal, ignore=shutil.ignore_patterns("__pycache__", "qa"))
        shutil.copytree(ROOT / "tools/trace_game", root / "checkout/tools/trace_game",
                        ignore=shutil.ignore_patterns("__pycache__"))
        self.out = root / "bundle"

    def call(self, *args, cwd=None):
        result = subprocess.run([sys.executable, "-B", *map(str, args)], text=True, capture_output=True,
                                cwd=cwd or self.zal, timeout=WATCHDOG_SECONDS)
        self.assertIn(result.returncode, (0, 1, 2), result.stderr)
        self.assertNotIn("Traceback (most recent call last)", result.stderr)
        return result

    def mutate_validator(self):
        validator = self.zal / "input_schema.py"
        with validator.open("ab") as stream:
            stream.write(b"\n# Admission source change control.\n")

    def test_observation_bundle_replay_refuses_a_changed_admission_source(self):
        args = ("examples/observations/delivery.zal", "examples/observations/delivery.partial.json", "--out", self.out)
        for command in ("game", "verify"):
            result = self.call("observations.py", command, *args)
            self.assertEqual((result.returncode, json.loads(result.stdout)["status"]), (1, "UNREALIZABLE"),
                             result.stdout + result.stderr)
        self.mutate_validator()
        result = self.call("observations.py", "verify", *args)
        self.assertEqual((result.returncode, json.loads(result.stdout)["status"]), (2, "UNKNOWN"))
        self.assertIn("source", json.loads(result.stdout)["reason"])

    def test_relational_and_ladder_bind_the_admission_source(self):
        code = """import json, ladder_same_under as same, lift, relational_observation as obs, temporal_lowering as temporal
print(json.dumps({'same': same.identity(), 'lift': lift.identity(), 'obs': obs.identities(),
                  'temporal': temporal.IMPLEMENTATION_ID}))"""
        arguments = ("-m", "relational_profile", "lower", "--context",
                     "relational_profile/vendor/examples/owner_cars_context.json", "--text", "exists x in D: Owner(x)",
                     "--domain-size", "2")

        def read():
            ids = json.loads(self.call("-c", code).stdout)
            result = self.call(*arguments)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            lowered = json.loads(result.stdout)
            return ids, lowered

        before, left = read()
        self.mutate_validator()
        after, right = read()
        digest = hashlib.sha256((self.zal / "input_schema.py").read_bytes()).hexdigest()
        for key in before:
            with self.subTest(identity=key):
                self.assertNotEqual(before[key], after[key])
        self.assertEqual(after["obs"].get("input_schema.py"), digest)
        self.assertNotEqual(left["query"]["context_id"], right["query"]["context_id"])
        self.assertEqual(left["query"]["formula"], right["query"]["formula"])
        self.assertEqual(right["bindings"].get("input_schema_sha256"), digest)
        self.assertEqual(right["bindings"]["context_identity"].get("input_schema_sha256"), digest)

    def test_machine_lens_and_simulation_identities_survive_relocation(self):
        code = """import json, machine_lenses, simulation
print(json.dumps([[(module.identity()), sorted(module._LOADED)] for module in (machine_lenses, simulation)]))"""
        here = json.loads(self.call("-c", code, cwd=HERE).stdout)
        copied = json.loads(self.call("-c", code).stdout)
        for (local_identity, paths), (copied_identity, copied_paths) in zip(here, copied, strict=True):
            with self.subTest(sources=paths):
                self.assertEqual(local_identity, copied_identity)
                self.assertEqual(paths, copied_paths)
                self.assertTrue(all(path.startswith("integrations/zal/") for path in paths), paths)
