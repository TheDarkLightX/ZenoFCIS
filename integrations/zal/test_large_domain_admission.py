"""Exercise expanded integer domains through the public command."""
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

HERE = Path(__file__).parent
SOURCE = """zal {profile};
finite state machine larger;
states idle, ready;
events tick;
context none;
{declarations}
initial idle;
step atomic; frame control_and_variables;
default reject closed unchanged;
rule move: idle + tick [true] -> accept ready;
"""


class LargeDomainAdmissionTests(unittest.TestCase):
    def command(self, profile, declarations, *flags):
        with TemporaryDirectory() as directory:
            source = Path(directory) / "larger.zal"
            source.write_text(SOURCE.format(profile=profile, declarations=declarations), encoding="ascii")
            return subprocess.run([sys.executable, "-B", str(HERE / "run.py"), "check",
                                   str(source), *flags], capture_output=True, text=True)

    def test_default_admits_additional_inputs(self):
        for profile in (2, 3):
            with self.subTest(profile=profile):
                proc = self.command(profile, "\n".join(f"input i{i} in 0..=1;" for i in range(4)))
                self.assertEqual(proc.returncode, 0, proc.stderr)
                self.assertEqual(json.loads(proc.stdout)["input_tuples"], 32)

    def test_default_admits_additional_variables(self):
        proc = self.command(2, "\n".join(f"var v{i} in 0..=0 initially 0;" for i in range(5)))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(json.loads(proc.stdout)["input_tuples"], 2)

    def test_default_admits_a_wider_range(self):
        proc = self.command(2, "var amount in 0..=64 initially 0;")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(json.loads(proc.stdout)["input_tuples"], 130)

    def test_explicit_input_and_range_caps_refuse(self):
        for declarations, option, limit, diagnostic in (
            ("input a in 0..=0;\ninput b in 0..=0;", "--max-inputs", "1", "inputs"),
            ("var v in 0..=64 initially 0;", "--max-range-values", "64", "inclusive range"),
        ):
            with self.subTest(option=option):
                proc = self.command(2, declarations, option, limit)
                self.assertEqual(proc.returncode, 2)
                self.assertEqual(proc.stdout, "")
                self.assertIn(diagnostic, json.loads(proc.stderr)["diagnostic"])


class LargeDomainRouteTests(unittest.TestCase):
    def test_lens_source_honors_its_model_budget(self):
        from test_model_work import SMALL, cli
        with TemporaryDirectory() as directory:
            path = Path(directory) / "model.zal"
            path.write_text(SMALL, encoding="ascii")
            code, out, err = cli(["lens", "source", str(path), "--budget-work", "0"])
            self.assertEqual(code, 2, (out, err))
            self.assertEqual(err, "")
            self.assertEqual(json.loads(out)["status"], "UNKNOWN")
            self.assertEqual(json.loads(out)["work"], 0)

    def test_export_allocates_fields_after_the_legacy_input_slots(self):
        from behavior2 import parse
        from factory import lower
        declarations = "\n".join(f"input i{i} in 0..=0;" for i in range(7))
        declarations += "\nvar amount in 0..=0 initially 0;"
        source = SOURCE.format(profile=3, declarations=declarations)
        source = source.replace("[true] -> accept ready;", "[i6 == 0] -> accept ready, amount = i6;")
        files = lower(parse(source))
        mapping = json.loads(files["zal-source-map.json"])
        policy = json.loads(files["v2/policy.json"])
        self.assertEqual(mapping["input_fields"]["i0"], 164)
        self.assertEqual(mapping["variable_fields"]["amount"], 170)
        spilled = mapping["input_fields"]["i6"]
        self.assertNotIn(spilled, {170, *range(164, 170)})
        self.assertIn(f"context.102.{spilled}", policy["cases"][0]["when"])
        self.assertEqual(policy["cases"][0]["post"]["170"], f"context.102.{spilled}")

    def test_nested_size_policy_cannot_relax_the_enclosing_cap(self):
        import behavior2 as B
        source = SOURCE.format(profile=2, declarations="input a in 0..=0;\ninput b in 0..=0;")
        with B.domain_caps(inputs=1):
            with B.domain_caps(inputs=2), self.assertRaisesRegex(B.Refusal, "1 inputs"):
                B.parse(source)
        self.assertEqual(len(B.parse(source).inputs), 2)

    def test_nested_work_cannot_replace_the_enclosing_meter(self):
        from model_work import InvalidBudget, using
        from finite_program import Work
        with using(work=Work(0)):
            with self.assertRaises(InvalidBudget), using(work=Work(1)):
                self.fail("a nested meter replaced its parent's exhausted budget")
