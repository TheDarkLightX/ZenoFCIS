"""Optional positive caller caps; default admission is bounded by measured work."""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import behavior2
from behavior import Refusal

HERE = Path(__file__).parent

# The 2.8 baseline geometric refusal thresholds. Tests also exercise them as caller policies.
OLD_CONFIGURATIONS = 4096
OLD_TUPLES = 16384
OLD_RANGE_VALUES = 64
OLD_STATEMENTS = 96
OLD_VARIABLES = 4
OLD_RULES = 32
OLD_FORMULA_NODES = 128

# 2 states x 9 x 9 values = 162 configurations; 162 x 1 event x 2 contexts x 9 x 9 inputs = 26244 tuples.
WIDE = """zal 2;
machine wide_slot;
states empty, holding;
events record;
context authorized;
input cmd_key in 0..=8;
input cmd_value in 0..=8;
var key in 0..=8 initially 0;
var value in 0..=8 initially 0;
initial empty;
step atomic; frame control_and_variables;
default reject r200_not_authorized unchanged;
rule first: empty + record [authorized] -> accept holding, key = cmd_key, value = cmd_value;
rule again: holding + record [authorized] -> accept holding, key = cmd_key, value = cmd_value;
"""


class DomainCapsTests(unittest.TestCase):
    def test_symmetry_generator_count_is_a_positive_caller_cap(self):
        source = ("zal 2;\nmachine symmetries;\nstates idle, waiting, ready;\nevents tick;\n"
                  "context none;\ninitial idle;\nstep atomic; frame control_and_variables;\n"
                  "default reject closed unchanged;\n"
                  + "".join(f"symmetry swap_{i}: swap (waiting ready);\n" for i in range(5)))
        with self.assertRaisesRegex(Refusal, "finiteness"):
            behavior2.parse(source)
        with behavior2.domain_caps(symmetry_generators=4), self.assertRaisesRegex(Refusal, "4 symmetry generators"):
            behavior2.parse(source)
        with behavior2.domain_caps(symmetry_generators=5):
            model = behavior2.parse(source)
            self.assertEqual(len(model.symmetries), 5)
            self.assertEqual(behavior2.check(model)["status"], "pass-with-scope")
        with self.assertRaises(Refusal), behavior2.domain_caps(symmetry_generators=0):
            pass

    def test_legacy_nested_guard_keeps_canonical_admission(self):
        # Each pair adds two parser depth levels. At the old formula depth
        # boundary, a negation before the leaf adds no formula recursion.
        groups = behavior2.MAX_PARSE_DEPTH // 2
        guard = "(" * groups + "!false" + ")" * groups
        small = WIDE.replace("..=8", "..=1")
        source = small.replace("[authorized]", f"[{guard}]", 1)
        nested = behavior2.parse(source)
        canonical = behavior2.parse(small.replace("[authorized]", "[!false]", 1))
        self.assertEqual(nested.revision, canonical.revision)
        self.assertEqual(behavior2.check(nested), behavior2.check(canonical))
        with self.assertRaisesRegex(Refusal, "Formula nesting"):
            behavior2.parse(source.replace(f"[{guard}]", f"[({guard})]"))

    def test_default_work_budget_and_explicit_caps_admit(self):
        self.assertEqual(behavior2.check(behavior2.parse(WIDE))["status"], "pass-with-scope")
        with behavior2.domain_caps(162, 26244):
            model = behavior2.parse(WIDE)
            report = behavior2.check(model)
            self.assertEqual(report["status"], "pass-with-scope")
            self.assertEqual(report["input_tuples"], 26244)
        # The absence of caller caps is restored after the context.
        self.assertEqual(behavior2.parse(WIDE).name, "wide_slot")

    def test_a_cap_below_the_domain_still_refuses(self):
        with behavior2.domain_caps(162, 26243), self.assertRaisesRegex(Refusal, "refuses more than 162 and 26243"):
            behavior2.parse(WIDE)

    def test_variable_cap(self):
        five = WIDE.replace("var value in 0..=8 initially 0;\n",
                            "var value in 0..=8 initially 0;\nvar v3 in 0..=0 initially 0;\n"
                            "var v4 in 0..=0 initially 0;\nvar v5 in 0..=0 initially 0;\n")
        with behavior2.domain_caps(162, 26244, OLD_VARIABLES), self.assertRaisesRegex(Refusal, "4 variables"):
            behavior2.parse(five)
        with behavior2.domain_caps(162, 26244, 5):
            self.assertEqual(behavior2.check(behavior2.parse(five))["status"], "pass-with-scope")
        with self.assertRaises(Refusal), behavior2.domain_caps(162, 26244, 0):
            pass

    def test_formula_node_cap(self):
        wide_guard = " | ".join(f"(key == {k} & value == {k})" for k in range(9)) + " | " + \
            " | ".join(f"(cmd_key == {k} & cmd_value == {k})" for k in range(9))
        source = WIDE.replace("rule first: empty + record [authorized]", f"rule first: empty + record [authorized & ({wide_guard})]")
        with behavior2.domain_caps(162, 26244, formula_nodes=OLD_FORMULA_NODES), self.assertRaisesRegex(Refusal, "exceeds 128 nodes"):
            behavior2.parse(source)
        with behavior2.domain_caps(162, 26244, 4, 256):
            self.assertEqual(behavior2.check(behavior2.parse(source))["status"], "pass-with-scope")

    def test_formula_node_cap_covers_invariants(self):
        # 27 distinct pairs (about 190 canonical nodes): above the default 128, below 256.
        wide = " | ".join(f"(key == {k} & value == {(k + shift) % 9})" for shift in range(3) for k in range(9)) + " | key >= 0"
        source = WIDE + f"invariant wide_true: {wide};\n"
        with behavior2.domain_caps(162, 26244, formula_nodes=OLD_FORMULA_NODES), self.assertRaisesRegex(Refusal, "exceeds 128 nodes"):
            behavior2.parse(source)
        with behavior2.domain_caps(162, 26244, 4, 256):
            self.assertEqual(behavior2.check(behavior2.parse(source))["status"], "pass-with-scope")

    def test_export_of_more_than_four_variables_keeps_type_ids_distinct(self):
        import re
        from factory import lower
        six = WIDE.replace("var value in 0..=8 initially 0;\n",
                           "var value in 0..=8 initially 0;\nvar v3 in 0..=0 initially 0;\n"
                           "var v4 in 0..=0 initially 0;\nvar v5 in 0..=0 initially 0;\nvar v6 in 0..=0 initially 0;\n")
        with behavior2.domain_caps(162, 26244, 6):
            files = lower(behavior2.parse(six))
        types = [int(t) for t in re.findall(r"(?m)^type ([0-9]+) ", files["project.zeno"])]
        self.assertEqual(len(types), len(set(types)))
        # The first four variable types keep the frozen layout.
        self.assertIn("type 107 int Variable0 in 0..=8;", files["project.zeno"])
        self.assertIn("type 113 int Variable4 in 0..=0;", files["project.zeno"])

    def test_rule_cap(self):
        many = WIDE + "".join(f"rule spare_{k}: holding + record [!authorized & key == {k % 9} & value == {k // 9}] -> "
                              f"reject r201_spare unchanged;\n" for k in range(31))
        with behavior2.domain_caps(162, 26244, rules=OLD_RULES), self.assertRaisesRegex(Refusal, "32 rules"):
            behavior2.parse(many)
        with behavior2.domain_caps(162, 26244, 4, 128, 33):
            self.assertEqual(behavior2.check(behavior2.parse(many))["status"], "pass-with-scope")

    def test_caps_must_be_positive_integers(self):
        for bad in (0, -1, 1.5, True, "10"):
            with self.subTest(bad=bad), self.assertRaises(Refusal):
                with behavior2.domain_caps(bad, 10):
                    pass

    def test_cli_flags(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "wide.zal"
            source.write_text(WIDE, encoding="ascii")
            run = [sys.executable, "-B", str(HERE / "run.py"), "check", str(source)]
            plain = subprocess.run(run, capture_output=True, text=True, cwd=HERE.parents[1])
            self.assertEqual(plain.returncode, 0, plain.stderr)
            wide = subprocess.run(run + ["--max-configurations", "162", "--max-tuples", "26244"],
                                  capture_output=True, text=True, cwd=HERE.parents[1])
            self.assertEqual(wide.returncode, 0, wide.stderr)
            self.assertEqual(json.loads(wide.stdout)["status"], "pass-with-scope")
            bad = subprocess.run(run + ["--max-tuples", "0"], capture_output=True, text=True, cwd=HERE.parents[1])
            self.assertEqual(bad.returncode, 2)
            self.assertIn("positive integers", bad.stderr)


if __name__ == "__main__":
    unittest.main()
