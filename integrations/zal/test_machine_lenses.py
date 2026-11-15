"""Independent coverage, restoration and public-route controls for machine lenses."""
from copy import deepcopy
from dataclasses import replace
import itertools
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import behavior2
import finite_machine as M
import machine_lenses as ML
from finite_evidence import sha
from finite_program import Work,BudgetStop
from test_shift_check import BUDGET
from test_simulation import BASE
from zal_notation import lenses as L,lens_library as V
from zal_notation.core import canonical
from zal_notation.tests.test_lens_library import library_entry

HERE=Path(__file__).parent
TOGGLE=BASE.replace('events tick;','events tick, flip;')+'rule a_flip: a + flip [true] -> accept b;\nrule b_flip: b + flip [true] -> accept a;\n'


class MachineLensTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name)
        self.path=self.root/'source.zal';self.path.write_text(TOGGLE)
        self.source=ML.make_source(self.path)

    def test_declared_symmetry_matches_existing_checker_and_restores_all_rows(self):
        source=L.make_model_source(HERE/'examples/ladder_symmetry2.zal')
        app=L.apply(source,'automorphism-group',{},budget=BUDGET)
        result=L.check(source,app,BUDGET)
        self.assertEqual(result['status'],'checked',result.get('failures'))
        reference=behavior2.check(behavior2.parse_any((HERE/'examples/ladder_symmetry2.zal').read_text()))
        self.assertEqual(app['payload']['orbits'],reference['symmetry']['orbits'])
        self.assertEqual((app['payload']['configurations'],app['payload']['orbits']),(54,36))
        self.assertTrue(app['payload']['reduction'])
        restored=L.zoom_back(source,app,budget=BUDGET)
        self.assertEqual(len(restored['restored_table']),54*4)
        self.assertEqual(restored['source_context'],source)
        self.assertTrue(L.verify_receipt(source,app,result))

    def test_T1_generator_tables_refused_and_four_obligations_enforced(self):
        source=ML.make_source(HERE/'examples/ladder_symmetry2.zal')
        with self.assertRaisesRegex(ValueError,'unknown keys'):
            ML.apply(source,'automorphism-group',{'generators':[],'orbits':[]},budget_work=BUDGET)
        for swap,obligation in (('(bob carol)','automorphism'),('(alice bob) (pledge_alice pledge_bob)','claim-invariance')):
            with self.subTest(swap=swap),self.assertRaisesRegex(ValueError,obligation):
                ML.apply(source,'automorphism-group',{'generators':[{'id':'proposal','swap':swap}]},budget_work=BUDGET)
        self.path.write_text(BASE.replace('zal 1;','zal 2;').replace('control_only','control_and_variables').replace('states a, b;','states a, b, c;')+'rule c_tick: c + tick [true] -> accept c;\nplayer one moves in b;\nplayer two moves in c;\n')
        source=ML.make_source(self.path)
        with self.assertRaisesRegex(ValueError,'players'):
            ML.apply(source,'automorphism-group',{'generators':[{'id':'different_owner','swap':'(b c)'}]},budget_work=BUDGET)
        with self.assertRaisesRegex(ValueError,'generator count'):
            ML.apply(source,'automorphism-group',{'generators':[{'id':str(i),'swap':'(a b)'} for i in range(ML.symmetry2.MAX_GENERATORS+1)]},budget_work=BUDGET)

    def test_T2_trivial_group_reports_no_reduction(self):
        app=ML.apply(self.source,'automorphism-group',{'generators':[]},budget_work=BUDGET)
        self.assertEqual(app['payload']['orbits'],app['payload']['configurations'])
        self.assertFalse(app['payload']['reduction'])
        result=ML.check(self.source,app,budget_work=BUDGET)
        self.assertEqual(result['status'],'checked')
        self.assertNotIn('quotient found',canonical(result))
        self.assertEqual(result['evidence_card']['result']['optimality'],'not-claimed')

    def test_value_input_and_name_generators_restore_outcomes(self):
        from test_symmetry_values import BASE as VALUE
        examples=[(VALUE,{'id':'values','swap':'values value (1 2)'}),
                  (VALUE.replace('var value in 0..=2 initially 0;','input left in 0..=1;\ninput right in 0..=1;'),
                   {'id':'fresh','swap':'inputs (left right)'})]
        for text,generator in examples:
            self.path.write_text(text);source=ML.make_source(self.path)
            app=ML.apply(source,'automorphism-group',{'generators':[generator]},budget_work=BUDGET)
            self.assertEqual(ML.check(source,app,budget_work=BUDGET)['status'],'checked')

    def test_execution_tree_independent_paths_and_folded_restore(self):
        for depth in (0,1,3):
            app=ML.apply(self.source,'execution-tree',{'depth':depth},budget_work=BUDGET)
            result=ML.check(self.source,app,budget_work=BUDGET)
            self.assertEqual(result['status'],'checked',result['failures'])
            view=app['payload'];nodes=view['nodes']
            self.assertEqual(len(nodes),sum(2**d for d in range(depth+1)))
            expected={word for d in range(depth+1) for word in itertools.product(range(2),repeat=d)}
            self.assertEqual({tuple(n['trace']) for n in nodes},expected)
            table=M.table(M.read_source(self.path),Work(BUDGET))
            for node in nodes:
                # Independent equation for the QA toggle machine: flips toggle,
                # ticks do not. No production interpreter supplies this answer.
                flips=sum(json.loads(table.letters[i])['event']=='flip' for i in node['trace'])
                self.assertEqual(json.loads(table.configurations[node['configuration']])['state'],'b' if flips%2 else 'a')
            reached={n['configuration'] for n in nodes}
            self.assertEqual(len(result['restored_table']),len(reached)*2)

    def test_independent_tree_audit_catches_constructor_omission(self):
        original=ML.execution_view
        def omitted(*args):
            view=original(*args);view['nodes'].pop();return view
        with patch.object(ML,'execution_view',side_effect=omitted):
            app=ML.apply(self.source,'execution-tree',{'depth':3},budget_work=BUDGET)
            result=ML.check(self.source,app,budget_work=BUDGET)
        self.assertEqual(result['status'],'refuted')
        self.assertIn('path count',result['failures'][0]['reason'])

    def test_independent_orbit_audit_catches_wrong_constructor_counts(self):
        original=ML.symmetry_view
        def counted(*args):
            view=original(*args);view['orbits']-=1;return view
        with patch.object(ML,'symmetry_view',side_effect=counted):
            app=ML.apply(self.source,'automorphism-group',{'generators':[]},budget_work=BUDGET)
            result=ML.check(self.source,app,budget_work=BUDGET)
        self.assertEqual(result['status'],'refuted')
        self.assertIn('counts',result['failures'][0]['reason'])

    def test_restore_rejects_altered_representative_rows_and_tree_aliases(self):
        source=ML.make_source(HERE/'examples/ladder_symmetry2.zal')
        app=ML.apply(source,'automorphism-group',{},budget_work=BUDGET)
        app['payload']['representative_rows'][0]['successor']=0
        with self.assertRaisesRegex(ValueError,'complete checked lens'):ML.restore(source,app,budget_work=BUDGET)
        app=ML.apply(self.source,'execution-tree',{'depth':1},budget_work=BUDGET)
        app['payload']['nodes'][0]['configuration']=False
        self.assertEqual(ML.check(self.source,app,budget_work=BUDGET)['status'],'refuted')

    def test_T3_depth_claims_and_B_stops_are_separate(self):
        for params in ({'depth':1,'claim_depth':2},{'depth':True},{'depth':-1},{'depth':behavior2.MAX_TRACE+1}):
            with self.subTest(params=params),self.assertRaises(ValueError):ML.apply(self.source,'execution-tree',params,budget_work=BUDGET)
        app=ML.apply(self.source,'execution-tree',{'depth':2},budget_work=BUDGET)
        for budget in (0,1):
            result=ML.check(self.source,app,budget_work=budget)
            self.assertEqual(result['status'],'incomplete');self.assertEqual(result['work'],budget)
            self.assertFalse(result['evidence_card']['evidence']['coverage']['completed'])
        with self.assertRaises(BudgetStop):ML.apply(self.source,'execution-tree',{'depth':behavior2.MAX_TRACE},budget_work=BUDGET)
        with self.assertRaisesRegex(ValueError,'explicit caller budget'):L.apply(self.source,'execution-tree',{'depth':1})

    def test_source_pins_preparation_handles_and_result_ownership(self):
        app=ML.apply(self.source,'execution-tree',{'depth':1},budget_work=BUDGET)
        result=ML.check(self.source,app,budget_work=BUDGET)
        self.assertEqual(result['evidence_card']['problem']['version_sha256'],sha(self.path.read_bytes()))
        self.assertEqual(result['candidate_sha256'],result['evidence_card']['candidate_scope']['scope_sha256'])
        original=deepcopy(app)
        for row in result['restored_table']:row['outcome']['state']='local-change'
        self.assertEqual(app,original)
        prepared=M.read_source(self.path);forged=replace(prepared,model=replace(prepared.model,initial='b'))
        with self.assertRaisesRegex(ValueError,'prepared machine'):M.table(forged,Work(BUDGET))
        self.path.write_text(TOGGLE+'# changed source version\n')
        with self.assertRaisesRegex(ValueError,'digest mismatch'):ML.check(self.source,app,budget_work=0)

    def test_library_cli_and_MCP_use_source_bound_checker(self):
        library,key=library_entry(self.source)
        app=V.apply(library,key,'execution-tree',{'depth':2},budget=BUDGET)
        result=V.check(library,key,app,BUDGET)
        self.assertEqual(result['status'],'checked',result.get('reason'))
        self.assertTrue(V.verify_receipt(library,key,app,result))
        self.assertEqual(V.restore(library,key,app,budget=BUDGET),library['entries'][0])
        from mcp import Bridge
        bridge=Bridge(None)
        source=bridge.call('zal_lens_model_source',{'model_path':str(self.path)})['result']
        self.assertEqual(source,self.source)
        applied=bridge.call('zal_lens_apply',{'source':source,'lens_id':'execution-tree','parameters':{'depth':2},'budget_work':BUDGET})['result']
        checked=bridge.call('zal_lens_check',{'source':source,'application':applied,'budget_work':BUDGET})
        self.assertEqual(checked['evidence_card']['problem']['version_sha256'],sha(self.path.read_bytes()))
        self.assertEqual(checked['result']['status'],'checked')
        call=subprocess.run([sys.executable,'-B',str(HERE/'run.py'),'lens','check',str(self.path),'--lens','execution-tree','--depth','2','--budget-work',str(BUDGET)],capture_output=True,text=True)
        self.assertEqual(call.returncode,0,call.stderr)
        self.assertEqual(json.loads(call.stdout)['result']['status'],'checked')

    def test_T4_candidate_incumbent_and_all_evidence_fields(self):
        app=ML.apply(self.source,'execution-tree',{'depth':2},budget_work=BUDGET)
        broken=deepcopy(app);broken['payload']['nodes'].pop()
        manifest={'schema':'zal/machine-lens-candidates/1','candidates':[
            {'id':'unknown','lens_id':'automorphism-group','parameters':{'generators':[]},'budget_work':0},
            {'id':'valid','lens_id':'execution-tree','parameters':{'depth':2},'budget_work':BUDGET},
            {'id':'bad','application':broken,'budget_work':BUDGET}]}
        path=self.root/'scope.json';path.write_text(json.dumps(manifest))
        result=ML.candidates(self.source,path,budget_work=BUDGET)
        self.assertEqual(result['status'],'Found');self.assertEqual(result['selected_candidate'],'valid')
        detail=result['evidence_card']['evidence'];self.assertFalse(detail['coverage']['completed'])
        self.assertEqual(detail['coverage']['work'],sum(r['result']['work'] if 'work' in r['result'] else r['result']['evidence_card']['evidence']['coverage']['work'] for r in result['candidates']))
        self.assertEqual([x['candidate'] for x in detail['exclusions']],['bad'])
        self.assertTrue(all(w['candidate']=='bad' for w in detail['witnesses']))
        self.assertEqual(result['evidence_card']['result']['optimality'],'unresolved')
        self.assertEqual(result['evidence_card']['cost']['kind'],'none')
        result=ML.candidates(self.source,path,budget_work=0)
        self.assertEqual([r['result']['status'] for r in result['candidates']],['NotEvaluated']*3)

    def test_receipt_status_work_and_metadata_cannot_be_promoted(self):
        app=ML.apply(self.source,'execution-tree',{'depth':2},budget_work=BUDGET)
        result=ML.check(self.source,app,budget_work=1)
        self.assertEqual(result['status'],'incomplete')
        self.assertTrue(ML.verify(self.source,app,result))
        for field,value in (('status','checked'),('work',0),('budget',BUDGET)):
            bad=deepcopy(result);bad[field]=value
            self.assertFalse(ML.verify(self.source,app,bad))
        broken=deepcopy(app);broken['payload']['branching']=False
        result=ML.check(self.source,broken,budget_work=BUDGET)
        self.assertEqual(result['status'],'refuted')
        self.assertTrue(ML.verify(self.source,broken,result))
        self.assertFalse(result['evidence_card']['shift_obligations']['total_transfer'] is True)


if __name__=='__main__':unittest.main()
