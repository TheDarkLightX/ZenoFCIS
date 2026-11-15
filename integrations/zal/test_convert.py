"""Cross-profile inclusion, independent source decisions and native agreement."""
from dataclasses import replace
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import behavior as A
import behavior2 as B
import factory

HERE = Path(__file__).parent
SOURCE = (HERE / 'examples/order.zal').read_text()

class ConvertTests(unittest.TestCase):
    def test_T1_missing_rule_has_a_concrete_witness(self):
        a = A.parse(SOURCE); b = B.lift_profile1(a)
        self.assertEqual(B.profile1_comparison(a, b)['comparison'], 'same-functional-observations-on-declared-domain')
        bad = replace(b, rules=b.rules[1:])
        result = B.cross_profile_diff(a, bad)
        self.assertEqual(result['comparison'], 'different')
        self.assertTrue(result['witnesses'])
        self.assertEqual(B.cross_profile_diff(bad, a)['comparison'], 'different')
        with patch.object(B, 'lift_profile1', return_value=bad):
            self.assertEqual(B.cross_profile_diff(a, bad)['conversion'], 'refuted')

    def test_T2_unresolved_refuses(self):
        a = A.parse(SOURCE + 'unresolved fairness: needs progress;\n')
        with self.assertRaisesRegex(A.Refusal, 'unresolved'): B.lift_profile1(a)

    def test_T3_T4_T5_no_bound_cost_or_optimality_added(self):
        a = A.parse(SOURCE); b = B.lift_profile1(a)
        self.assertEqual(b.inputs, ()); self.assertEqual(b.variables, ())
        self.assertEqual(b.properties, ()); self.assertEqual(b.requirements, ())
        self.assertEqual(b.invariants, ())
        self.assertEqual(B.parse(b.render(True), 'english'), b)
        self.assertNotIn('cost', B.cross_profile_diff(a, b))
        self.assertNotIn('optimality', B.cross_profile_diff(a, b))
        self.assertEqual(B.cross_profile_diff(a, a), A.semantic_diff(a, a))
        self.assertEqual(B.cross_profile_diff(b, b), B.semantic_diff(b, b))

    def test_changed_initial_domain_and_overlap(self):
        a = A.parse(SOURCE); b = B.lift_profile1(a)
        self.assertEqual(B.cross_profile_diff(a, replace(b, initial='pending'))['comparison'], 'different')
        extra = B.parse(b.render().replace('context authorized;', 'context authorized, other;'))
        self.assertEqual(B.cross_profile_diff(a, extra)['comparison'], 'domain-changed')
        overlap = B.parse(b.render() + 'rule duplicate: draft + submit [true] -> accept draft;')
        self.assertEqual(B.cross_profile_diff(a, overlap)['comparison'], 'invalid-overlap')

    def test_cli_checks_before_exclusive_output_and_both_surfaces(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location("zal_convert_cli", HERE / "run.py")
        run = importlib.util.module_from_spec(spec); spec.loader.exec_module(run)
        import contextlib
        import io
        a = A.parse(SOURCE); b = B.lift_profile1(a)
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp)/'a.zal'; out = Path(tmp)/'b.zal'
            source.write_text(a.render(True))
            args = ['convert', str(source), '--syntax', 'english', '--to-profile', '2', '--out', str(out)]
            with contextlib.redirect_stdout(io.StringIO()) as captured:
                code = run.main(args)
            self.assertEqual(code, 0); self.assertEqual(B.parse(out.read_text()), b)
            card = json.loads(captured.getvalue())['card']
            self.assertIsNone(card['execution_semantics']['semantic_bound'])
            with contextlib.redirect_stderr(io.StringIO()): self.assertEqual(run.main(args), 2)
            out.unlink()
            bad = replace(b, rules=b.rules[1:])
            with patch.object(B, 'lift_profile1', return_value=bad), contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(run.main(args), 1)
            self.assertFalse(out.exists())

    @unittest.skipUnless(os.environ.get('ZAL_LOWERING_TEST_CLI'), 'pinned native CLI required')
    def test_native_order_agreement(self):
        a = A.parse(SOURCE); b = B.lift_profile1(a)
        with tempfile.TemporaryDirectory() as tmp:
            contract = Path(tmp)/'contract'; factory.write_new(factory.lower(a), contract)
            result, code = factory.refine_check(b, contract, Path(os.environ['ZAL_LOWERING_TEST_CLI']))
            self.assertEqual(code, 0, result); self.assertEqual(result['status'], 'refines')
            self.assertEqual(B.cross_profile_diff(a, b)['comparison'], 'same-functional-observations-on-declared-domain')

if __name__ == '__main__': unittest.main()
