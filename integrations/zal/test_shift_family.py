"""The unchanged judge decides every instance; family scope stays explicit."""
from copy import deepcopy
import importlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import behavior2
import shift_check as judge
from zal_notation.reasoning import MAX_CASES
from finite_evidence import read_json, sha
from test_shift_check import expr
from test_shift_family_card import family, HERE, PARAMETER_BRANCH_VISITS
from zal_notation.core import canonical

DEVELOPMENT = (1, 2)  # lower endpoint and original-design binding
HELD_OUT = (5, 6)    # includes a gap and a largest value, both larger than development
# A conservative accounting bound for these counter controls, not a default:
# N rows, at most N+1 outputs, at most b map visits. Two complete endpoint
# interpretations cost <=2*(1+3*N), core <=N*(1+encoder+decoder). Repair adds
# bookkeeping, input/option slots, fibre slots, and at most N*U*b decoder visits.
QA_INPUTS = max(HELD_OUT)+1
QA_OUTPUTS = QA_INPUTS+1
QA_VERIFICATION = 2*(1+3*QA_INPUTS)+QA_INPUTS*(1+1+PARAMETER_BRANCH_VISITS)
QA_REPORTING = 5*(QA_INPUTS+1)+QA_INPUTS*(QA_OUTPUTS+1)+(QA_INPUTS+1)+QA_INPUTS*QA_OUTPUTS*PARAMETER_BRANCH_VISITS
QA_BUDGET = max(QA_VERIFICATION, QA_REPORTING)


def write(path, document):
    path.write_text(canonical(document)+'\n'); return path


def inputs(root):
    root=Path(root)
    card=write(root/'family.json', family(root))
    paths=[]
    for role, values in (('development', DEVELOPMENT), ('held-out', HELD_OUT)):
        paths.append(write(root/(role+'.json'), {'schema':'zal/shift-family-values/1','id':role,'reason':'QA: '+str(values)+' test interpolation and extrapolation separately','values':[{'C':c} for c in values]}))
    return card, *paths


class FamilyCheckTests(unittest.TestCase):
    def tool(self):
        try: return importlib.import_module('shift_family')
        except ModuleNotFoundError: self.fail('the family check entry point must exist')

    def check(self, root, card, dev, held, **options):
        return self.tool().check_path(card, development=dev, held_out=held, budget_work=options.pop('budget_work', QA_BUDGET), machine_row_allowance=MAX_CASES, out=Path(root)/'checked', **options)

    def test_all_values_are_checked_development_first_and_judge_bytes_are_preserved(self):
        tool=self.tool()
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); card, dev, held=inputs(root); order=[]; real=judge._interpret_card
            def spy(document, **kwargs):
                order.append((Path(kwargs['base']).parent.name,document['source']['path']))
                return real(document, **kwargs)
            with patch.object(judge, '_interpret_card', spy): result=self.check(root, card, dev, held, witness_mode='first')
            self.assertEqual([role for role,_ in order], ['development']*len(DEVELOPMENT)+['held-out']*len(HELD_OUT))
            self.assertEqual(result['status'],'Found')
            self.assertEqual(result['scope'], 'finite checked at C in {1, 2, 5, 6}')
            for role, values, path in (('development',DEVELOPMENT,dev),('held_out',HELD_OUT,held)):
                self.assertEqual(result['value_sets'][role]['sha256'], sha(path.read_bytes()))
                self.assertEqual([r['bindings']['C'] for r in result[role]], list(values))
                for record in result[role]:
                    folder=root/'checked'/record['artifacts']
                    plain=judge.check_path(folder/'card.json', budget_work=QA_BUDGET, machine_row_allowance=MAX_CASES, witness_mode='first')
                    self.assertEqual((folder/'result.json').read_bytes(), (canonical(plain)+'\n').encode())
                    self.assertEqual(record['verdict'], plain['status'])
                    self.assertEqual(record['coverage'], plain['evidence_card']['evidence']['coverage'])
                    self.assertEqual(record['obligations'], plain['evidence_card']['shift_obligations'])

    def test_planted_wrong_only_at_k_including_largest_held_out(self):
        self.tool()
        for k in HELD_OUT:
            with self.subTest(k=k), tempfile.TemporaryDirectory() as tmp:
                root=Path(tmp); card, dev, held=inputs(root); document=read_json(card)
                document['decoder']['program']=expr(['if',['eq',['param','C'],['const',k]],['const',{}],['var','z']])
                write(card,document); result=self.check(root,card,dev,held)
                self.assertEqual([r['verdict'] for r in result['development']], ['Found']*len(DEVELOPMENT))
                self.assertEqual(result['status'],'Refuted')
                self.assertEqual([r['bindings']['C'] for r in result['held_out'] if r['verdict']=='Refuted'],[k])
                self.assertTrue(result['refutations'])
                for witness in result['refutations']:
                    self.assertEqual(witness['bindings'], {'C':k})
                    self.assertIn('input',witness['witness'])

    def test_unknown_never_reports_found_and_lists_its_values(self):
        self.tool()
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); card,dev,held=inputs(root)
            result=self.check(root,card,dev,held,budget_work=1)
            self.assertEqual(result['status'],'Unknown')
            self.assertEqual(result['unknown_values'], [{'C':c} for c in DEVELOPMENT+HELD_OUT])
            self.assertNotIn('finite checked at', result['scope'])
            self.assertTrue(all(r['work']==1 for role in ('development','held_out') for r in result[role]))

    def test_mixed_found_unknown_and_refuted_unknown_preserve_quantifiers(self):
        self.tool()
        for wrong in (False, True):
            with self.subTest(wrong=wrong), tempfile.TemporaryDirectory() as tmp:
                root=Path(tmp);card,dev,held=inputs(root)
                if wrong:
                    document=read_json(card)
                    document['decoder']['program']=expr(['if',['eq',['param','C'],['const',1]],['const',{}],['var','z']])
                    write(card,document)
                full=self.tool().check_path(card,development=dev,held_out=held,budget_work=QA_BUDGET, machine_row_allowance=MAX_CASES,out=root/'full')
                budget=full['development'][0]['work']
                partial=self.check(root,card,dev,held,budget_work=budget)
                self.assertEqual(partial['development'][0]['verdict'],'Refuted' if wrong else 'Found')
                self.assertTrue(partial['unknown_values'])
                self.assertEqual(partial['status'],'Refuted' if wrong else 'Unknown')
                self.assertEqual(partial['refuted_values'],[{'C':1}] if wrong else [])

    def test_changed_frozen_file_cannot_emit_a_family_result(self):
        self.tool()
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);card,dev,held=inputs(root);real=judge._interpret_card;calls=[]
            def change(path,**kwargs):
                result=real(path,**kwargs);calls.append(path)
                if len(calls)==len(DEVELOPMENT+HELD_OUT):
                    changed=read_json(held);changed['reason']='changed during run';write(held,changed)
                return result
            with patch.object(judge,'_interpret_card',change), self.assertRaisesRegex(ValueError,'registered input changed'):
                self.check(root,card,dev,held)
            self.assertFalse((root/'checked/result.json').exists())

    def test_default_and_selected_witness_modes_are_passed_through(self):
        self.tool()
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); card,dev,held=inputs(root)
            policies=({}, {'witness_mode':'first'}, {'witness_mode':'random','witness_seed':0}, {'witness_mode':'first-k','witnesses':1}, {'witness_mode':'first-k-last','witnesses':1}, {'witness_mode':'repair','witnesses':1}, {'witness_mode':'fibres'}, {'witness_mode':'reasons'})
            for index, options in enumerate(policies):
                with self.subTest(options=options), patch.object(judge, '_interpret_card', wraps=judge._interpret_card) as spy:
                    result=self.tool().check_path(card,development=dev,held_out=held,budget_work=QA_BUDGET, machine_row_allowance=MAX_CASES,out=root/str(index),**options)
                    self.assertEqual(spy.call_count,len(DEVELOPMENT)+len(HELD_OUT))
                    for call in spy.call_args_list:
                        self.assertEqual(call.kwargs['witness_mode'], options.get('witness_mode'))
                        self.assertEqual(call.kwargs['witnesses'], options.get('witnesses'))
                        self.assertEqual(call.kwargs['witness_seed'], options.get('witness_seed'))
                    self.assertEqual(result['status'],'Found')
                    evidence=read_json(root/str(index)/result['development'][0]['artifacts']/'evidence.json')
                    if not options: self.assertEqual(evidence['evidence']['witness_policy']['mode'],'repair')

    def test_no_defaults_for_value_sets_or_positive_budget_and_named_input_errors(self):
        self.tool()
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);card,dev,held=inputs(root)
            for value in (True, 0, -1):
                with self.subTest(budget=value),self.assertRaisesRegex(ValueError,'positive.*budget-work'):
                    self.check(root,card,dev,held,budget_work=value)
            original=read_json(held)
            for values, reason in (([], 'nonempty'),([{'C':1}],'overlap'),([{'C':5},{'C':5}],'duplicate'),([{}],'missing.*C'),([{'C':5,'D':1}],'extra.*D'),([{'C':False}],'integer.*C'),([{'C':0}],'range.*C')):
                write(held,{**original,'values':values})
                with self.subTest(reason=reason),self.assertRaisesRegex(ValueError,reason): self.check(root,card,dev,held)
                self.assertFalse((root/'checked').exists())
            command=[sys.executable,'-B',str(HERE/'shift_family.py'),'check',str(card),'--out',str(root/'cli')]
            refusal=subprocess.run(command,capture_output=True,text=True)
            self.assertEqual(refusal.returncode,2)
            self.assertIn('--budget-work',refusal.stderr)

    def test_target_instance_admission_is_preflighted_for_all_bindings(self):
        self.tool()
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);card,dev,held=inputs(root);document=read_json(card)
            text=(root/'source-template.zal').read_text()
            text=text.replace('states ready;', 'states ready, idle, waiting, paused;')
            # Four states and four C-width variables: C=2 has 324 configurations; C=5 has 5184.
            text=text.replace('initial ready;', ''.join('var copy_'+str(i)+' in 0..=C initially 0;\n' for i in range(3))+'initial ready;')
            target=root/'target-template.zal';target.write_text(text)
            document['target'].update(path=target.name,sha256=sha(target.read_bytes()));write(card,document)
            former_configuration_cap = 4096
            with (
                behavior2.domain_caps(configurations=former_configuration_cap),
                patch.object(judge, '_interpret_card', wraps=judge._interpret_card) as spy,
                self.assertRaisesRegex(ValueError, r'parameter binding {"C":5}: .*configurations'),
            ):
                self.check(root,card,dev,held)
            self.assertEqual(spy.call_count,0)
            self.assertFalse((root/'checked').exists())

    def test_judge_refusal_is_named_unknown_not_a_fabricated_refutation(self):
        self.tool()
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);card,dev,held=inputs(root)
            # This native refusal occurs before consuming any verification units.
            refusal = judge.EndpointRefusal('model decision fault; endpoint is not a total decision problem')
            with patch.object(judge, '_interpret_card', side_effect=refusal):
                result=self.check(root,card,dev,held)
            self.assertEqual(result['status'],'Unknown')
            self.assertFalse(result['refutations'])
            for role in ('development','held_out'):
                for record in result[role]:
                    self.assertEqual(record['work'], 0)
                    self.assertIn('model decision fault',record['refusal'])

if __name__ == '__main__': unittest.main()
