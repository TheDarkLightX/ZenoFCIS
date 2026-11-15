"""Scoped hard-negative replay and pending KB transport controls (N1-N4/T1-T5)."""
from copy import deepcopy
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import negative_memory as N
import loop_language as Z
import loop_workspace as W
from finite_evidence import sha
from test_negative_memory import NegativeTests,soft
from test_loop_workspace import REFUTED,ACCEPTED


class PruningTests(NegativeTests):
    def seed(self):
        self.f.fake.reports.append(REFUTED);self.f.submit('program bad out0 = 0;\n')
        return self.records()[0]

    def invoke(self,sketch=False,expression='0'):
        state=self.workspace.load();ctx=Z.Context(state['subject'])
        act=Z.parse_statement('program bad out0 = '+expression+';',ctx,False)
        path=self.f.dir/'replay-proposal.json';path.write_text('{}')
        return N.precheck(self.workspace,state,[act],path,sketch)

    def replay(self,code=1,report=None):
        return code,deepcopy(report or REFUTED),{'fresh_session':True,'native_attempts':1,'tool':'offline QA fixture'}

    def test_same_scope_hard_witness_replays_before_exact_candidate_prune(self):
        record=self.seed()
        with patch.object(N,'native_replay',return_value=self.replay()) as replay:
            audit,proof=self.invoke()
        self.assertEqual(replay.call_count,1);self.assertIsNotNone(proof)
        self.assertEqual(audit['pruned_by_hard'][0]['record'],record['id'])
        self.assertTrue(audit['pruned_by_hard'][0]['scope_match'])
        self.assertEqual(audit['not_applied'],[])
        self.assertEqual(audit['pruned_by_hard'][0]['replay_sha256'],N.digest({'fresh_session':True,'native_attempts':1,'tool':'offline QA fixture'}))
        self.assertTrue(audit['budget_stops_never_prune'])

    def test_N1_soft_and_N3_budget_records_do_not_even_start_replay(self):
        self.submit_soft('bad')
        self.f.fake.reports.append({'status':'UNKNOWN','detail':{'reason':'verification-budget-exhausted'}})
        self.f.submit('program bad out0 = 0;\n')
        with patch.object(N,'native_replay') as replay:
            audit,proof=self.invoke()
        self.assertIsNone(proof);replay.assert_not_called()
        self.assertEqual(audit['pruned_by_hard'],[])
        self.assertEqual({r['reason'] for r in audit['not_applied']},{'soft-never-prunes','budget-stop'})

    def test_N2_every_context_component_and_numeric_type_are_exact(self):
        record=self.seed();current=N.context(self.workspace.load())
        for field,key in (('problem','version_sha256'),('candidate_scope','scope_sha256'),
                          ('semantics','checker_identity'),('semantics','profile'),('semantics','bounds')):
            changed=deepcopy(current);changed[field][key]='different'
            with self.subTest(field=field,key=key),patch.object(N,'context',return_value=changed),patch.object(N,'native_replay') as replay:
                # Mock the already validated retrieval, leaving the real scope gate.
                with patch.object(N,'records',return_value={'records':[record]}):audit,proof=self.invoke()
                replay.assert_not_called();self.assertIsNone(proof)
                self.assertTrue(audit['not_applied'])
        record=deepcopy(record);record['semantics']['bounds']['input_ranges'][0][0]=False
        self.assertEqual(N.applicability(record,current)['reason'],'semantics-or-bound')

    def test_N2_superseded_record_keeps_the_actual_scope_mismatch_reason(self):
        record=self.seed();record['status']='superseded'
        original=N.context(self.workspace.load())
        changed=deepcopy(original);changed['problem']['version_sha256']='changed'
        for context,reason in ((changed,'problem-version'),(original,'record-not-active')):
            with patch.object(N,'records',return_value={'records':[record]}),patch.object(N,'context',return_value=context),patch.object(N,'native_replay') as replay:
                audit,proof=self.invoke()
                self.assertIsNone(proof);replay.assert_not_called()
                self.assertEqual(audit['not_applied'][0]['reason'],reason)
                self.assertFalse(audit['not_applied'][0]['prune'])

    def test_T1_missing_provenance_and_T3_refused_or_changed_replay_never_prune(self):
        self.seed()
        for code,packet in ((2,{'status':'UNKNOWN','detail':{'reason':'verification-budget-exhausted'}}),
                            (0,ACCEPTED),(1,{'status':'different','detail':{'door':{},'outcome':{'outcome':'different'}}})):
            with self.subTest(code=code,packet=packet),patch.object(N,'native_replay',return_value=self.replay(code,packet)):
                audit,proof=self.invoke();self.assertIsNone(proof);self.assertEqual(audit['pruned_by_hard'],[])
        packet=deepcopy(REFUTED);packet['detail']['outcome']['witness']['input'][0]='6'
        with patch.object(N,'native_replay',return_value=self.replay(1,packet)):
            self.assertIsNone(self.invoke()[1])
        with patch.object(N,'native_replay',side_effect=W.Refusal('inconclusive')):
            audit,proof=self.invoke();self.assertIsNone(proof);self.assertIn('replay-refused',audit['not_applied'][0]['reason'])

    def test_counterexample_never_excludes_a_family_or_a_different_candidate(self):
        self.seed()
        with patch.object(N,'native_replay') as replay:
            audit,proof=self.invoke(sketch=True)
            self.assertIsNone(proof);replay.assert_not_called()
            self.assertEqual(audit['not_applied'][0]['reason'],'counterexample-is-not-a-family-certificate')
            audit,proof=self.invoke(expression='1')
            self.assertIsNone(proof);replay.assert_not_called()
            self.assertEqual(audit['not_applied'][0]['reason'],'different-exact-candidate')

    def test_T2_impossibility_applies_only_to_exact_native_covered_sketch(self):
        certificate={'status':'unrealizable','reason':'complete-space-exhausted','evidence':{'kind':'complete-space','candidates':2}}
        packet={'status':'unrealizable','detail':{'door':certificate}}
        self.f.fake.reports.append(packet);self.f.submit('program bad out0 = ?c;\n')
        record=self.records()[0];self.assertEqual(record['kind'],'impossibility')
        with patch.object(N,'native_replay',return_value=self.replay(1,packet)):
            audit,proof=self.invoke(sketch=True,expression='?c')
            self.assertIsNotNone(proof);self.assertEqual(audit['pruned_by_hard'][0]['kind'],'impossibility')
        with patch.object(N,'native_replay') as replay:
            audit,proof=self.invoke(sketch=True,expression='?c + 1')
            self.assertIsNone(proof);replay.assert_not_called()

    def test_T4_unknown_replay_keeps_existing_incumbent_and_judges_current_candidate(self):
        self.seed();before=deepcopy(self.workspace.load()['incumbent'])
        self.f.fake.reports.append(ACCEPTED)
        with patch.object(N,'native_replay',return_value=self.replay(2,{'status':'UNKNOWN','detail':{}})):
            events=self.f.submit('program bad out0 = 0;\n')
        self.assertIn('accepted',[e['act']['kind'] for e in events])
        self.assertEqual(self.workspace.load()['incumbent'],before)
        audit=next(e['detail']['negative_precheck'] for e in events if e.get('detail',{}).get('negative_precheck'))
        self.assertEqual(audit['pruned_by_hard'],[])
        self.assertTrue(audit['not_applied'])

    def test_KB_packaging_pins_bytes_and_refuses_existing_or_linked_destination(self):
        self.seed();exported=N.export_kb(self.workspace,self.workspace.load())
        destination=self.f.dir/'kb-layer';written=N.write_kb(exported,destination)
        descriptor=json.loads(Path(written['descriptor']).read_text())
        self.assertEqual(descriptor['schema'],'zeno-fcis/kb-layer/2')
        self.assertEqual(descriptor['state']['sha256'],sha(Path(written['state']).read_bytes()))
        with self.assertRaisesRegex(W.Refusal,'already exists'):N.write_kb(exported,destination)
        link=self.f.dir/'link';link.symlink_to(self.f.dir,target_is_directory=True)
        with self.assertRaisesRegex(W.Refusal,'symbolic link'):N.write_kb(exported,link/'new')

    def test_T1_proposed_table_is_not_an_importable_workspace(self):
        path=self.f.dir/'proposal.json';path.write_text('{"impossible": true}')
        with self.assertRaises((W.Refusal,KeyError,ValueError)):N.source_workspace(path)

    def test_kb_export_has_shared_fields_pending_artifacts_and_no_certified_facts(self):
        self.seed();self.submit_soft('idea')
        exported=N.export_kb(self.workspace,self.workspace.load())
        self.assertEqual(exported['layer']['schema'],'zeno-fcis/kb-state/2')
        self.assertEqual(exported['exported'],1);self.assertEqual(exported['layer']['facts'],{})
        self.assertEqual(exported['layer']['candidates'],[])
        artifact=next(iter(exported['layer']['outputs'].values()))
        self.assertEqual(artifact['status'],'pending');self.assertTrue(artifact['replay_required']);self.assertFalse(artifact['prune'])
        for field in N.FIELDS:self.assertIn(field,artifact['shared_fields'])
        self.assertEqual(artifact['shared_fields']['verdict']['quote'],'refuted')
        changed=deepcopy(self.workspace.load());changed['subject']['revision']='d'*64
        self.assertFalse(N.applicability(artifact['record'],N.context(changed))['prune'])
        self.assertEqual(exported['authority'],'none')


class NativePruningTests(unittest.TestCase):
    @unittest.skipUnless(os.environ.get('ZAL_LOWERING_TEST_CLI'),'caller supplies pinned release CLI')
    def test_import_native_replay_and_KB_layer_read(self):
        import instantiate_core
        from check_loop_workspace import WRONG
        cli=Path(os.environ['ZAL_LOWERING_TEST_CLI'])
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);contract=root/'contract';instantiate_core.instantiate('bounded-counter',{'C':8},contract,include_proof=False)
            first=W.LoopWorkspace(root/'first.json',cli);first.init(contract=contract)
            def submit(ws,text):
                ctx=Z.Context(ws.load()['subject']);header=Z.HEADER['symbolic']+'\n'+Z.subject_line(ctx.subject_ref,False)+'\nauthor model;\n'
                return ws.submit(header+text+'\n','model')
            submit(first,'program bad out0 = '+WRONG+';')
            second=W.LoopWorkspace(root/'second.json',cli);second.init(contract=contract)
            imported=second.import_negatives(first.path)
            self.assertEqual(len(imported['imported']),1)
            before=deepcopy(second.load()['incumbent'])
            events=submit(second,'program bad out0 = '+WRONG+';')
            audit=next(e['detail']['negative_precheck'] for e in events if e.get('detail',{}).get('negative_precheck'))
            self.assertEqual(len(audit['pruned_by_hard']),1);self.assertEqual(audit['replays'][0]['native_attempts'],1)
            self.assertEqual(second.load()['incumbent'],before)
            exported=N.export_kb(first,first.load());written=N.write_kb(exported,root/'kb');layer=written['descriptor']
            done=subprocess.run([str(cli),'kb','facts','--subject',first.load()['subject']['revision']],
                                env={**os.environ,'ZENO_FCIS_KB':str(layer)},capture_output=True,text=True)
            self.assertEqual(done.returncode,0,done.stdout+done.stderr)
            packet=json.loads(done.stdout);self.assertEqual(packet.get('facts'),[])
            # A changed source snapshot loses import provenance before any reuse.
            first.path.write_text(first.path.read_text()+' ')
            result=N.records(second,second.load())
            imported_records=[r for r in result['records'] if '_imported_request_acts' in r]
            self.assertTrue(imported_records[0].get('_origin_issue'))
