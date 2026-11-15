"""Quality assurance for value/input actions and their existing obligations."""
from dataclasses import replace
from pathlib import Path
import subprocess
import sys
import unittest

import behavior2 as B
import symmetry2 as S
import typed2

HERE = Path(__file__).parent
BASE = '''zal 2;
machine value_space;
states ready;
events tick;
context none;
var value in 0..=2 initially 0;
initial ready;
step atomic; frame control_and_variables;
default reject idle unchanged;
'''


class ValueSymmetryTests(unittest.TestCase):
    def test_T1_relay_variant_cases_preserve_all_checks(self):
        source = (HERE / 'examples/relay_typed.zal').read_text()
        model = typed2.parse(source + '\nsymmetry reports: swap values answer (not_sent unknown);\n')
        reduced = typed2.check(model)
        full = typed2.check(model, no_symmetry=True)
        self.assertEqual(reduced, full)
        self.assertEqual(reduced['status'], 'pass-with-scope')
        self.assertEqual(reduced['symmetry']['configurations'], reduced['symmetry']['orbits'])
        for english in (False, True):
            rendered = model.render(english)
            self.assertIn('not_sent', rendered)
            self.assertEqual(typed2.parse(rendered, 'english' if english else 'symbolic'), model)
        mutant = source.replace('answer != sent & tries <= 1', 'answer == unknown & tries <= 1')
        bad = typed2.parse(mutant + '\nsymmetry reports: swap values answer (not_sent unknown);\n')
        with self.assertRaisesRegex(B.Refusal, 'reports: automorphism: outcome changes'):
            typed2.check(bad)

    def test_T2_initial_value_must_be_fixed(self):
        good = B.parse(BASE + 'symmetry values: swap values value (1 2);\n')
        self.assertEqual(B.check(good)['symmetry'], {'generators': 1, 'configurations': 3, 'orbits': 2})
        bad = B.parse(BASE + 'symmetry values: swap values value (0 1);\n')
        with self.assertRaisesRegex(B.Refusal, 'initial configuration is moved'): B.check(bad)
        with self.assertRaisesRegex(B.Refusal, 'initial configuration is moved'): B.check(bad, no_symmetry=True)

    def test_T3_one_sided_trap_refuses(self):
        source = BASE + 'rule add: ready + tick [value != 0] -> accept ready, value += 1;\nsymmetry values: swap values value (1 2);\n'
        model = B.parse(source)
        self.assertEqual(model.outcome('ready', {'value': 2}, 'tick', {})[0], 'trap')
        with self.assertRaisesRegex(B.Refusal, 'automorphism: outcome changes'): B.check(model)

    def test_constant_comparisons_in_claims_must_be_invariant(self):
        model = B.parse(BASE + 'invariant sees_one: value <= 1;\nsymmetry values: swap values value (1 2);\n')
        with self.assertRaisesRegex(B.Refusal, 'claim-invariance: sees_one'): B.check(model)

    def test_input_swap_uses_full_context_in_rule_signatures(self):
        source = BASE.replace('var value in 0..=2 initially 0;', 'input x in 0..=1;\ninput y in 0..=1;')
        source += 'rule either: ready + tick [x + y == 1] -> accept ready;\nsymmetry inputs: swap inputs (x y);\n'
        model = B.parse(source)
        self.assertEqual(B.check(model), B.check(model, no_symmetry=True))
        for english in (False, True): self.assertEqual(B.parse(model.render(english), 'english' if english else 'symbolic'), model)
        asymmetric = B.parse(source.replace('x + y == 1', 'x == 1'))
        with self.assertRaisesRegex(B.Refusal, 'inputs: automorphism'): B.check(asymmetric)

    def test_prepared_batch_prefix_order_is_not_an_automorphism(self):
        source = (HERE / 'examples/prepared_batch3.zal').read_text() + '\nsymmetry reorder: swap inputs (second third);\n'
        model = B.parse(source)
        with self.assertRaises(B.Refusal) as caught: B.check(model)
        self.assertEqual(str(caught.exception), "Symmetry reorder: automorphism: outcome changes at high, {'count': 0}, apply, {'authorized': True, 'first': 0, 'second': -1, 'third': 1}")

    def test_value_maps_and_name_maps_generate_the_full_orbit(self):
        source = BASE.replace('var value in 0..=2 initially 0;', 'var aa in 0..=2 initially 0;\nvar bb in 0..=2 initially 0;')
        source += 'symmetry names: swap (aa bb);\nsymmetry values: swap values aa (1 2);\n'
        model = B.parse(source)
        report = B.check(model)
        self.assertEqual(report['symmetry']['orbits'], 3)
        full = B.check(model, no_symmetry=True)
        self.assertEqual(report, full)
        self.assertNotIn('optimality', report)

    def test_declarations_fail_closed_and_ir_is_owned(self):
        for tail in ('symmetry bad: swap values value (1 3);',
                     'symmetry bad: swap values value (1 2) (0 1);',
                     'symmetry bad: swap inputs (value missing);',
                     'symmetry bad: swap values missing (1 2);'):
            with self.assertRaises(B.Refusal): B.parse(BASE + tail)
        model = B.parse(BASE + 'symmetry values: swap values value (1 2);')
        with self.assertRaises(B.Refusal): replace(model, symmetries=(('values', ('values', 'value', [(1, 2)])),))
        before = model.revision
        report = B.check(model); report['symmetry']['orbits'] = 999
        self.assertEqual(model.revision, before)
        self.assertEqual(B.check(model)['symmetry']['orbits'], 2)

    def test_typed_inputs_require_the_same_type(self):
        source = BASE.replace('zal 2;', 'zal typed 1;').replace('var value in 0..=2 initially 0;',
            'type First = a | b;\ntype Second = c | d;\ninput x: First;\ninput y: Second;')
        with self.assertRaisesRegex(B.Refusal, 'typed input swap requires the same type'):
            typed2.parse(source + 'symmetry inputs: swap inputs (x y);')

    def test_export_keeps_the_complete_concrete_domain(self):
        from factory import lower
        model = B.parse(BASE.replace('states ready;', 'states ready, spare;') + 'symmetry values: swap values value (1 2);')
        plain = replace(model, symmetries=())
        self.assertEqual(lower(model)['tests/zal-authority-examples.txt'], lower(plain)['tests/zal-authority-examples.txt'])
        self.assertEqual(len(lower(model)['tests/zal-authority-examples.txt'].splitlines()), 6)

    def test_cli_typed_no_symmetry_agrees(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'relay.zal'
            path.write_text((HERE / 'examples/relay_typed.zal').read_text() + '\nsymmetry reports: swap values answer (not_sent unknown);\n')
            command = [sys.executable, '-B', str(HERE / 'run.py'), 'check', str(path)]
            reduced = subprocess.run(command, capture_output=True, text=True)
            full = subprocess.run(command + ['--no-symmetry'], capture_output=True, text=True)
            self.assertEqual(reduced.returncode, 0, reduced.stderr)
            self.assertEqual(full.returncode, 0, full.stderr)
            self.assertEqual(reduced.stdout, full.stdout)

if __name__ == '__main__': unittest.main()
