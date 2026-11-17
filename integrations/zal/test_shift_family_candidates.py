"""Proposers supply cards; output quality is reported without a proposer label."""
from copy import deepcopy
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import shift_family as tool
from zal_notation.reasoning import MAX_CASES
from finite_evidence import read_json, sha
from test_shift_check import expr
from test_shift_family import inputs, write, QA_BUDGET, DEVELOPMENT, HELD_OUT
from test_shift_family_card import family, HERE


class CandidateTests(unittest.TestCase):
    def run_candidates(self, *args, **kwargs):
        self.assertTrue(hasattr(tool, 'candidates'), 'the proposer slot must accept a family candidate file')
        return tool.candidates(*args, machine_row_allowance=MAX_CASES, **kwargs)

    def manifest(self, root):
        card,dev,held=inputs(root)
        fixed=family(root,target_template=False)
        fixed['id']='fixed-target'
        fixed['encoder']=expr(['let','unused',['param','C'],['const',0]])
        fixed_path=write(root/'fixed-family.json',fixed)
        entries=[{'id':'identity','path':card.name,'sha256':sha(card.read_bytes())},
                 {'id':'fixed','path':fixed_path.name,'sha256':sha(fixed_path.read_bytes())}]
        return write(root/'candidates.json',{'schema':'zal/shift-family-candidates/1','candidates':entries}),dev,held

    def test_quality_records_growth_nodes_verdicts_work_and_no_proposer_field(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); manifest,dev,held=self.manifest(root)
            result=self.run_candidates(manifest,development=dev,held_out=held,budget_work=QA_BUDGET,out=root/'checked')
            self.assertEqual(result['status'],'Found')
            self.assertEqual(result['manifest']['sha256'],sha(manifest.read_bytes()))
            self.assertEqual([c['id'] for c in result['candidates']],['identity','fixed'])
            identity,fixed=result['candidates']
            self.assertTrue(identity['target_grows_with_parameters'])
            self.assertFalse(fixed['target_grows_with_parameters'])
            self.assertEqual(identity['expression_nodes'],{'encoder':1,'decoder':1})
            self.assertEqual(fixed['expression_nodes'],{'encoder':3,'decoder':1})
            for entry in result['candidates']:
                self.assertNotIn('proposer',entry)
                for role,values in (('development',DEVELOPMENT),('held_out',HELD_OUT)):
                    self.assertEqual([r['bindings']['C'] for r in entry['result'][role]],list(values))
                    self.assertTrue(all(type(r['work']) is int for r in entry['result'][role]))
            self.assertEqual(identity['result']['status'],'Found')
            self.assertEqual(fixed['result']['status'],'Refuted')

    def test_cli_proposer_slot_and_single_card_exclusivity(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);manifest,dev,held=self.manifest(root)
            command=[sys.executable,'-B',str(HERE/'shift_family.py'),'check','--candidates',str(manifest),'--development',str(dev),'--held-out',str(held),'--budget-work',str(QA_BUDGET),'--machine-row-allowance',str(MAX_CASES),'--out',str(root/'checked')]
            result=subprocess.run(command,capture_output=True,text=True)
            self.assertEqual(result.returncode,0,result.stderr)
            self.assertEqual(read_json(root/'checked/result.json')['status'],'Found')
            for bad in (command+[str(root/'family.json')], [x for x in command if x not in ('--candidates',str(manifest))]):
                result=subprocess.run(bad,capture_output=True,text=True)
                self.assertEqual(result.returncode,2)
                self.assertIn('one family card or --candidates',result.stderr)

    def test_manifest_is_pinned_and_duplicates_and_proposer_labels_are_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);manifest,dev,held=self.manifest(root);document=read_json(manifest)
            for value,reason in (({**document,'proposer':'model'},'unknown keys'),({**document,'candidates':[]},'nonempty'),({**document,'candidates':[document['candidates'][0]]*2},'duplicate')):
                write(manifest,value)
                with self.subTest(reason=reason),self.assertRaisesRegex(ValueError,reason):
                    self.run_candidates(manifest,development=dev,held_out=held,budget_work=QA_BUDGET,out=root/'checked')
                self.assertFalse((root/'checked').exists())
            document['candidates'][0]['sha256']='0'*64;write(manifest,document)
            with self.assertRaisesRegex(ValueError,'candidate.*digest mismatch'):
                self.run_candidates(manifest,development=dev,held_out=held,budget_work=QA_BUDGET,out=root/'checked')

if __name__ == '__main__': unittest.main()
