"""Every fuzz harness is registered, built and run by CI and states its oracle.

The harnesses compile only under the pinned nightly with cargo-fuzz, which
the fuzz-build workflow installs; this test keeps the three registrations
(source file, Cargo binary, workflow build step) consistent without building.
The ZAL route fuzzer (tools/zal_route_fuzz.py) is registered here too: its
route set, stated oracle, mutation classes and kept reproductions.
"""
from pathlib import Path
import re
import base64
import json
import unittest
import run_decoder_fuzz
import zal_route_fuzz

ROOT = Path(__file__).resolve().parents[1]
FUZZ = ROOT / "fuzz"
WORKFLOW = ROOT / ".github/workflows/fuzz.yml"
# The untrusted-input decoders the 2.7 gap register (F27-26) names.
REQUIRED = {"codec_roundtrip", "candidate_bundle", "zeno_parser", "codec2_envelope", "schema2_envelope", "worker_channel_frames"}
# Harnesses with a differential oracle; zeno_parser is a crash-only harness by design.
DIFFERENTIAL = {"codec_roundtrip", "candidate_bundle", "codec2_envelope", "schema2_envelope", "worker_channel_frames"}


def sources():
    return {path.stem: path for path in (FUZZ / "fuzz_targets").glob("*.rs")}


def registered_bins():
    manifest = (FUZZ / "Cargo.toml").read_text()
    names = re.findall(r'^\[\[bin\]\]\nname = "([a-z0-9_]+)"\npath = "fuzz_targets/\1\.rs"\ntest = false\ndoc = false\nbench = false$',
                       manifest, re.M)
    return set(names), manifest.count("[[bin]]")


class FuzzTargets(unittest.TestCase):
    def test_every_source_is_a_registered_binary_and_vice_versa(self):
        names, count = registered_bins()
        self.assertEqual(count, len(names), "a [[bin]] entry deviates from the fixed shape")
        self.assertEqual(names, set(sources()))

    def test_required_decoders_have_harnesses(self):
        self.assertLessEqual(REQUIRED, set(sources()))

    def test_workflow_builds_every_harness(self):
        built = set(re.findall(r"cargo \+nightly-\d{4}-\d{2}-\d{2} fuzz build ([a-z0-9_]+)", WORKFLOW.read_text()))
        self.assertEqual(built, set(sources()))

    def test_workflow_runs_every_harness_and_retains_failures(self):
        self.assertEqual(set(run_decoder_fuzz.TARGETS), set(sources()))
        workflow = WORKFLOW.read_text()
        self.assertIn("python3 -B tools/run_decoder_fuzz.py", workflow)
        self.assertIn("if: always()", workflow)
        self.assertIn("if-no-files-found: error", workflow)
        self.assertIn("path: ${{ runner.temp }}/decoder-fuzz", workflow)

    def test_every_harness_states_its_oracle_and_uses_no_unwrap_on_input(self):
        for name, path in sorted(sources().items()):
            text = path.read_text()
            with self.subTest(target=name):
                self.assertTrue(text.startswith("#![no_main]\n"))
                self.assertIn("fuzz_target!(", text)
                if name in DIFFERENTIAL:
                    self.assertIn("assert", text, "a differential harness compares against its oracle")
                    self.assertNotIn(".unwrap()", text, "refusals on fuzz input are expected; use let-else with a message")

    def test_new_harnesses_depend_only_on_workspace_crates(self):
        manifest = (FUZZ / "Cargo.toml").read_text()
        dependencies = re.findall(r"^([a-z0-9-]+) = \{", manifest.split("[dependencies]", 1)[1].split("\n\n", 1)[0], re.M)
        for name in dependencies:
            with self.subTest(dependency=name):
                self.assertTrue(name == "libfuzzer-sys" or (ROOT / "crates" / name).is_dir(), "no new external dependency")
        self.assertRegex(manifest, r'libfuzzer-sys = "=0\.4\.13"', "the fuzz runtime stays pinned")


# The mutation classes the 2.8 allowlist direction names (owner 2026-11-26, lead decision 9019104a84af).
REQUIRED_MUTATIONS = {"depth-below-bound", "depth-above-bound", "wrong-type", "wrong-top-level", "extra-key",
                      "missing-key", "size-below-cap", "size-at-cap", "size-above-cap", "invalid-utf8",
                      "control-character", "lone-surrogate", "huge-integer", "nan"}


class ZalRouteFuzzer(unittest.TestCase):
    """The ZAL route fuzzer is registered like a harness: its routes, oracle, mutations and kept reproductions."""

    def test_route_fuzzer_runs_every_registered_route_by_default_and_states_its_oracle(self):
        registered = {row[0] for row in zal_route_fuzz.routes.registered_routes()}
        self.assertTrue(registered)
        for name, (module, attribute, names) in zal_route_fuzz.FORMATS.items():
            with self.subTest(format=name):
                self.assertLessEqual(set(names), registered, "a format names an unregistered route")
        text = zal_route_fuzz.__doc__
        for clause in ("never prints a traceback", "same stdout, stderr and", "documented refusal",
                       "seed and the budget are the caller's", "the mean time of one execution"):
            self.assertIn(clause, text)

    def test_route_fuzzer_mutations_cover_the_registered_classes(self):
        self.assertLessEqual(REQUIRED_MUTATIONS, set(zal_route_fuzz.MUTATIONS))

    def test_kept_reproductions_name_registered_routes(self):
        registered = {row[0] for row in zal_route_fuzz.routes.registered_routes()}
        directory = zal_route_fuzz.REGRESSIONS
        for path in sorted(directory.glob("*.json")) if directory.is_dir() else ():
            with self.subTest(reproduction=path.name):
                record = json.loads(path.read_text())
                self.assertEqual(record["schema"], "zal/route-fuzz-regression/1")
                self.assertIn(record["route"], registered)
                self.assertTrue(record["failures"])
                base64.b64decode(record["payload_base64"], validate=True)


if __name__ == "__main__":
    unittest.main()
