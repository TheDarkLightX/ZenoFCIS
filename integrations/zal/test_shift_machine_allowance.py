"""Caller-adjustable machine rows, bounded by the admitted parser domain; offline QA."""
import inspect
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import behavior2 as B
import shift_check as judge
import shift_family as family
from finite_evidence import read_json
from test_domain_caps import OLD_TUPLES
from test_shift_check import BUDGET, expr, problem
from test_shift_family import inputs, QA_BUDGET
from test_withdrawal_total_template import identity, TEMPLATE
from zal_notation.reasoning import MAX_CASES


class MachineAllowanceTests(unittest.TestCase):
    def api(self):
        self.assertIn('machine_row_allowance',inspect.signature(judge.check).parameters,
                      'machine endpoint must accept a caller row allowance')

    def check_instance(self,c,allowance,root):
        path=root/f'{c}.zal';path.write_text(B.parse_template(TEMPLATE.read_text()).instantiate({'C':c}).render())
        return judge.check(identity(path),budget_work=BUDGET,witness_mode='first',machine_row_allowance=allowance)

    def test_one_row_over_caller_allowance_is_refused(self):
        self.api()
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaisesRegex(ValueError,'machine.*row allowance'):
                self.check_instance(1,720*(1+1)-1,Path(tmp))

    def test_large_allowances_are_admitted_and_nonpositive_values_are_refused(self):
        self.api()
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(self.check_instance(1, OLD_TUPLES + 1, Path(tmp))['status'], 'Found')
            for allowance in (0, -1, True, '4096'):
                with self.subTest(allowance=allowance),self.assertRaisesRegex(ValueError,'machine.*row allowance'):
                    self.check_instance(1,allowance,Path(tmp))

    def test_exact_allowance_passes_and_work_matches_default_capacity_path(self):
        self.api()
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);explicit=self.check_instance(1,720*2,root)
            plain=judge.check(identity(root/'1.zal'),budget_work=BUDGET,witness_mode='first')
            self.assertEqual(explicit['status'],'Found')
            # C=1: 1,440 declared tuples, 120 configurations, 31 admissible
            # and reachable configurations, each with 12 inputs. Four invariants
            # plus one configuration charge; one vertex plus 12 edge charges.
            expected_work=2+1440+5*120+13*31+5*(31*12)
            self.assertEqual(explicit['evidence_card']['evidence']['coverage']['work'],expected_work)
            self.assertEqual(explicit['evidence_card']['execution_semantics'].pop('machine_row_allowance'),720*2)
            self.assertEqual(explicit,plain)

    def test_no_allowance_uses_machine_profile_capacity(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'five.zal';path.write_text(B.parse_template(TEMPLATE.read_text()).instantiate({'C':5}).render())
            result=judge.check(identity(path),budget_work=BUDGET,witness_mode='first')
            self.assertEqual(result['status'],'Found')
            self.assertGreater(720*6,MAX_CASES)

    def test_problem_card_capacity_does_not_use_machine_allowance(self):
        self.api()
        with tempfile.TemporaryDirectory() as tmp:
            from zal_notation.core import canonical
            path=Path(tmp)/'problem.json';path.write_text(canonical(problem(['const',True],input_type=f'int 0..={MAX_CASES}')))
            card=identity(path)
            for side in ('source','target'):
                card[side]['kind']='problem-card';card[side].pop('accepting_output',None)
            with self.assertRaisesRegex(ValueError,'domain|allowance'):
                judge.check(card,budget_work=BUDGET,machine_row_allowance=OLD_TUPLES)

    def test_explicit_allowance_never_filters_an_admissible_source_fault(self):
        self.api()
        from test_shift_admissible import MODEL, DECLARED_ROWS
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'admissible-trap.zal'
            path.write_text(MODEL+'rule broken: ready + tick [count == 1] -> accept ready, count -= 2;\n')
            with self.assertRaisesRegex(ValueError,'model decision fault; endpoint is not a total decision problem'):
                judge.check(identity(path),budget_work=BUDGET,machine_row_allowance=DECLARED_ROWS)

    def test_replay_records_and_enforces_machine_allowance(self):
        self.api()
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);result=self.check_instance(1,720*2,root);card=identity(root/'1.zal')
            self.assertEqual(judge.replay(card,result['evidence_card'],budget_work=BUDGET,witness_mode='first'),result)
            with self.assertRaisesRegex(ValueError,'machine.*allowance.*mismatch'):
                judge.replay(card,result['evidence_card'],budget_work=BUDGET,machine_row_allowance=720*2+1)

    def test_replay_does_not_accept_boolean_alias_for_integer_allowance(self):
        # Equality alone would accept True for a recorded integer 1. Caller
        # admission must check exact type before comparing replay options.
        self.api()
        evidence={'execution_semantics':{'machine_row_allowance':1}}
        with self.assertRaisesRegex(ValueError,'machine.*row allowance'):
            judge._replay_machine_allowance(evidence,True)

    def test_malformed_replay_semantics_is_a_named_refusal(self):
        self.api()
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);result=self.check_instance(1,720*2,root);card=identity(root/'1.zal')
            for malformed in (None,[],True,1,'invalid'):
                with self.subTest(semantics=malformed):
                    from copy import deepcopy
                    evidence=deepcopy(result['evidence_card']);evidence['execution_semantics']=malformed
                    with self.assertRaisesRegex(ValueError,'execution semantics.*object'):
                        judge.replay(card,evidence,budget_work=BUDGET,witness_mode='first')

    def test_family_has_no_default_and_passes_allowance_in_both_phases(self):
        self.assertIn('machine_row_allowance',inspect.signature(family.check_path).parameters,
                      'family callers must name the row allowance')
        self.assertIs(inspect.signature(family.check_path).parameters['machine_row_allowance'].default,inspect.Parameter.empty)
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);card,dev,held=inputs(root)
            with patch.object(judge,'_interpret_card',wraps=judge._interpret_card) as spy:
                result=family.check_path(card,development=dev,held_out=held,budget_work=QA_BUDGET,
                                         machine_row_allowance=MAX_CASES,out=root/'result')
            self.assertEqual(result['status'],'Found')
            self.assertEqual(len(spy.call_args_list),len(result['development'])+len(result['held_out']))
            for call in spy.call_args_list:self.assertEqual(call.kwargs.get('machine_row_allowance'),MAX_CASES)

if __name__=='__main__':unittest.main()
