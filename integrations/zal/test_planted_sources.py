"""Check the Python source staging used by the isolated planted controls."""
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


class PlantedSourceTests(unittest.TestCase):
    def test_both_control_suites_import_from_their_scratch_copy(self):
        from planted_sources import copy_scratch_sources

        source = Path(__file__).resolve().parent
        suites = (("test_ladder", "test_ladder_temporal"), ("test_withdrawal_pilot",))
        for modules in suites:
            with self.subTest(modules=modules), tempfile.TemporaryDirectory() as directory:
                scratch = Path(directory)
                copy_scratch_sources(source, scratch, *modules)
                # Isolated Python sees only the scratch directory and its installed libraries.
                script = ("import importlib, sys; sys.path.insert(0, sys.argv[1]); "
                          "[importlib.import_module(name) for name in sys.argv[2:]]")
                command = [sys.executable, "-I", "-B", "-c", script, str(scratch), *modules]
                result = subprocess.run(command, cwd=scratch, capture_output=True, text=True)
                self.assertEqual(result.returncode, 0, result.stderr)
                (scratch / "input_schema.py").unlink()
                missing = subprocess.run(command, cwd=scratch, capture_output=True, text=True)
                self.assertNotEqual(missing.returncode, 0)
                self.assertIn("FileNotFoundError", missing.stderr)
                self.assertIn(str(scratch / "input_schema.py"), missing.stderr)

    def test_missing_transitive_sibling_is_reported_during_staging(self):
        from planted_sources import copy_scratch_sources

        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "source"
            scratch = Path(directory) / "scratch"
            source.mkdir()
            scratch.mkdir()
            (source / "entry.py").write_text("from dependency import loaded\n")
            dependency = source / "dependency.py"
            dependency.write_text("import new_sibling\n")
            with self.assertRaisesRegex(FileNotFoundError, r"dependency\.py.*new_sibling\.py"):
                copy_scratch_sources(source, scratch, "entry")

            dependency.write_text("from pathlib import Path\nPath(__file__).with_name('validator.py')\n")
            with self.assertRaisesRegex(FileNotFoundError, r"dependency\.py.*validator\.py"):
                copy_scratch_sources(source, scratch, "entry")
