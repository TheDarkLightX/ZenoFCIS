"""Planted failures through the actual serial fuzz runner, without a build."""
from pathlib import Path
import tempfile
import unittest

import run_decoder_fuzz as fuzz


class FuzzRunner(unittest.TestCase):
    def run_planted(self, text, code=0, **budgets):
        with tempfile.TemporaryDirectory(prefix="decoder-fuzz-control-") as directory:
            root = Path(directory)
            binary = root / "planted"
            binary.write_text(f"#!/usr/bin/env python3\nimport sys,time\n{text}\nraise SystemExit({code})\n")
            binary.chmod(0o700)
            return fuzz.run_target(binary, "codec_roundtrip", root, seconds=1, max_len=8192,
                                   rss_mb=1024, input_timeout=1, wall_seconds=budgets.get("wall", 2), seed=1,
                                   disable_leak_detection=budgets.get("disable_leaks", False))

    def test_leak_coverage_change_is_explicit_and_recorded(self):
        result = self.run_planted("import os\nassert 'detect_leaks=0' in os.environ['ASAN_OPTIONS']\nassert '-detect_leaks=0' in sys.argv\nprint('Done 12 runs in 1 second(s)', file=sys.stderr)", disable_leaks=True)
        self.assertEqual((result["status"], result["leak_detection_disabled"]), ("passed", True))

    def test_requires_successful_nonempty_completion(self):
        self.assertEqual(self.run_planted("print('Done 12 runs in 1 second(s)', file=sys.stderr)")["status"], "passed")
        for text in ("pass", "print('Done 0 runs in 1 second(s)', file=sys.stderr)"):
            self.assertEqual(self.run_planted(text)["status"], "failed")

    def test_crash_timeout_and_failure_artifacts_are_retained_and_fail(self):
        crash = self.run_planted("print('planted decoder panic', file=sys.stderr)", 77)
        self.assertEqual((crash["status"], crash["exit_code"]), ("failed", 77))
        timeout = self.run_planted("time.sleep(2)", wall=0.02)
        self.assertEqual((timeout["status"], timeout["timed_out"]), ("failed", True))
        artifact = self.run_planted("from pathlib import Path\nprefix=next(x.split('=',1)[1] for x in sys.argv if x.startswith('-artifact_prefix='))\nPath(prefix+'crash-input').write_bytes(b'bad')\nprint('Done 12 runs in 1 second(s)', file=sys.stderr)")
        self.assertEqual(artifact["status"], "failed")
        self.assertEqual(artifact["artifacts"][0]["bytes"], 3)

    def test_smaller_profile_cannot_silently_drop_a_seed(self):
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaisesRegex(ValueError, "exclude"):
                fuzz.run_target(Path("unused"), "zeno_parser", Path(directory), seconds=1,
                                max_len=1, rss_mb=1024, input_timeout=1, wall_seconds=2, seed=1)


if __name__ == "__main__":
    unittest.main()
