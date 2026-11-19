"""Regression checks for the independently reproduced shift review findings."""
from copy import deepcopy
import json
from pathlib import Path
import tempfile
import unittest

import shift_check as judge
from finite_evidence import read_json, sha
from test_shift_check import FIXTURES, BUDGET, expr, problem

REPROS = Path(__file__).parent / 'examples/shifts/review'


class DecoderReview(unittest.TestCase):
    def test_declared_decoder_is_checked_at_every_strength(self):
        for strength in judge.STRENGTH:
            for term, reason in ((['add', ['var', 'z'], ['const', 0]], 'semantic-bound-exceeded'),
                                 (['const', 9], 'decoder-output-outside-source-universe')):
                with self.subTest(strength=strength, reason=reason):
                    card = read_json(FIXTURES / 'identity.json')
                    card.update(strength=strength, required=[])
                    card['semantic_bound']['steps'] = 2
                    card['decoder']['program'] = expr(term)
                    result = judge.check(card, base=FIXTURES, budget_work=BUDGET, witness_mode='first')
                    self.assertEqual(result['status'], 'Refuted')
                    self.assertEqual(result['failures'][0]['obligation'], 'decoder')
                    self.assertEqual(result['failures'][0]['reason'], reason)
                    self.assertGreater(result['checked_parts']['decoder']['attempted_answers'], 0)

    def test_c2_repro_and_no_decoder_control(self):
        card = read_json(REPROS / 'c2_broken_decoder.json')
        result = judge.check(card, base=REPROS, budget_work=BUDGET, witness_mode='first')
        self.assertEqual(result['status'], 'Refuted')
        self.assertEqual(result['failures'][0]['obligation'], 'decoder')
        del card['decoder']
        result = judge.check(card, base=REPROS, budget_work=BUDGET, witness_mode='first')
        self.assertEqual(result['status'], 'Found')
        self.assertEqual(result['checked_parts']['decoder'],
                         {'declared': False, 'status': 'no decoder was declared', 'attempted_answers': 0})
        self.assertEqual(result['evidence_card']['shift_obligations']['decoder'], {'declared': False})

    def test_C1_requires_decoder_and_C2_does_not_claim_sound_decoding(self):
        card = read_json(FIXTURES / 'T1.json')
        del card['decoder']
        with self.assertRaisesRegex(ValueError, 'C1 requires a decoder'):
            judge.check(card, base=FIXTURES, budget_work=BUDGET, witness_mode='first')
        card.update(strength='sound-for-no', required=['C2'])
        result = judge.check(card, base=FIXTURES, budget_work=BUDGET, witness_mode='first')
        self.assertEqual(result['status'], 'Found')
        self.assertEqual(result['checked_parts']['obligations'], ['C2'])
        self.assertFalse(result['evidence_card']['shift_obligations']['total_transfer'])

    def test_decoder_checks_all_target_answers_even_without_C1(self):
        card = read_json(FIXTURES / 'T1.json')
        card.update(strength='sound-for-no', required=['C2'])
        result = judge.check(card, base=FIXTURES, budget_work=BUDGET, witness_mode='first')
        self.assertEqual(result['status'], 'Found')
        self.assertEqual(result['checked_parts']['decoder']['attempted_answers'], 4)
        self.assertEqual([d['target_answer'] for d in result['rows'][0]['decodings']], [0, 1])


class FunctionalReview(unittest.TestCase):
    def card(self, kind='zal-model'):
        card = read_json(REPROS / 'zal_model_vacuous_c2.json')
        card.pop('decoder')
        card['required'] = ['C2']
        return card

    def accepting(self, reference, term=None):
        reference['accepting_output'] = {
            'program': expr(term or ['eq', ['get', ['var', 'y'], ['const', 'class']], ['const', 'Accept']]),
            'semantic_bound': {'steps': 5, 'reason': 'five expression visits to compare outcome class'}}

    def test_functional_existence_without_predicate_is_refused(self):
        for strength in ('exact', 'sound-for-no', 'sound-for-yes'):
            card = self.card()
            card['strength'] = strength
            if strength != 'sound-for-no':
                card['decoder'] = {'interface': "g: Y' -> Y", 'program': expr(['var', 'z'])}
            with self.subTest(strength=strength), self.assertRaisesRegex(ValueError, 'accepting-output predicate'):
                judge.check(card, base=REPROS, budget_work=BUDGET, witness_mode='first')

    def test_accepting_outcomes_and_vacuous_reverse_are_honest(self):
        card = self.card()
        for side in ('source', 'target'): self.accepting(card[side])
        result = judge.check(card, base=REPROS, budget_work=BUDGET, witness_mode='first')
        self.assertEqual(result['status'], 'Refuted')
        self.assertEqual(result['failures'][0]['obligation'], 'C2')
        self.assertTrue(result['rows'][0]['source_answers'])
        self.assertEqual(result['rows'][0]['target_answers'], [])
        card['source'], card['target'] = card['target'], card['source']
        result = judge.check(card, base=REPROS, budget_work=BUDGET, witness_mode='first')
        self.assertEqual(result['status'], 'Unknown')
        self.assertEqual(result['checked_parts']['claims']['C2']['status'], 'vacuous')
        self.assertIn('vacuous:C2', result['evidence_card']['result']['unresolved_obligations'])
        card['source'] = deepcopy(card['target'])
        self.assertEqual(judge.check(card, base=REPROS, budget_work=BUDGET, witness_mode='first')['status'], 'Found')

    def test_C1_outcomes_use_canonical_records_and_empty_targets_are_vacuous(self):
        card = self.card()
        card.update(strength='sound-for-yes', required=['C1'])
        card['decoder'] = {'interface': "g: Y' -> Y", 'program': expr(['var', 'z'])}
        result = judge.check(card, base=REPROS, budget_work=BUDGET, witness_mode='first')
        # Reject records differ from Accept records even when both are total functions.
        self.assertEqual(result['status'], 'Refuted')
        self.assertEqual(result['failures'][0]['obligation'], 'decoder')
        card['target'] = deepcopy(card['source'])
        self.assertEqual(judge.check(card, base=REPROS, budget_work=BUDGET, witness_mode='first')['status'], 'Found')
        self.accepting(card['target'], ['const', False])
        result = judge.check(card, base=REPROS, budget_work=BUDGET, witness_mode='first')
        self.assertEqual(result['status'], 'Unknown')
        self.assertEqual(result['checked_parts']['claims']['C1']['status'], 'vacuous')

    def test_export_predicate_and_fault_refusal(self):
        import behavior2
        import table_export
        from factory import lower, write_new
        from zal_notation.core import digest
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            source = root / 'source.zal'
            source.write_bytes((REPROS / 'always_accept.zal').read_bytes())
            directory = root / 'export'
            write_new(lower(behavior2.parse_any(source.read_text())), directory)
            table = table_export.generate(directory, model_source=source)
            ref = {'kind': 'zal-export', 'path': str(directory), 'model_source': str(source),
                   'sha256': table['origin']['source_sha256']}
            card = self.card()
            card.update(source=deepcopy(ref), target=deepcopy(ref))
            with self.assertRaisesRegex(ValueError, 'accepting-output predicate'):
                judge.check(card, budget_work=BUDGET, witness_mode='first')
            for side in ('source', 'target'):
                self.accepting(card[side], ['eq', ['get', ['var', 'y'], ['const', 'class']], ['const', 'accept']])
            self.assertEqual(judge.check(card, budget_work=BUDGET, witness_mode='first')['status'], 'Found')
            self.accepting(card['source'], ['const', 1])
            with self.assertRaisesRegex(ValueError, 'accepting-output predicate.*Boolean'):
                judge.check(card, budget_work=BUDGET, witness_mode='first')
            self.accepting(card['source'], ['eq', ['const', 0], ['div', ['const', 1], ['const', 0]]])
            with self.assertRaisesRegex(ValueError, 'accepting-output predicate fault'):
                judge.check(card, budget_work=BUDGET, witness_mode='first')


class AdmissionReview(unittest.TestCase):
    def test_endpoints_verified_before_zero_budget(self):
        for side in ('source', 'target'):
            for change, reason in (({'path': 'missing.json'}, 'ordinary source file'),
                                   ({'sha256': '0' * 64}, 'digest mismatch')):
                card = read_json(FIXTURES / 'identity.json')
                card[side].update(change)
                with self.subTest(side=side, change=change), self.assertRaisesRegex(ValueError, side + '.*' + reason):
                    judge.check(card, base=FIXTURES, budget_work=0, witness_mode='first')
        card=read_json(FIXTURES / 'identity.json')
        result=judge.check(card,base=FIXTURES,budget_work=0,witness_mode='first')
        for info in (result['evidence_card']['problem'],result['evidence_card']['shift_obligations']['target_relation']):
            self.assertEqual(info['version_sha256'],sha((FIXTURES/'only-zero.json').read_bytes()))
            self.assertEqual(info['statement']['kind'],'problem-card')

    def test_wrong_header_and_symlink_components_refused_before_search(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            document=problem(['const', True]); document['schema']='another/schema'
            target=root/'wrong.json';target.write_text(json.dumps(document))
            card=read_json(FIXTURES/'identity.json')
            card['target']={'kind':'problem-card','path':str(target),'sha256':sha(target.read_bytes())}
            with self.assertRaisesRegex(ValueError,'target.*schema'):
                judge.check(card,base=FIXTURES,budget_work=0,witness_mode='first')
            link=root/'link'; link.symlink_to(FIXTURES,target_is_directory=True)
            card['target']={'kind':'problem-card','path':str(link/'only-zero.json'),'sha256':read_json(FIXTURES/'identity.json')['target']['sha256']}
            with self.assertRaisesRegex(ValueError,'target.*ordinary source file'):
                judge.check(card,base=FIXTURES,budget_work=0,witness_mode='first')
            filelink=root/'card.json';filelink.symlink_to(FIXTURES/'identity.json')
            with self.assertRaisesRegex(ValueError,'ordinary source file'):
                judge.check_path(filelink,budget_work=0,witness_mode='first')

    def test_every_list_candidate_is_admitted_and_source_versions_match(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            base=read_json(FIXTURES/'identity.json')
            for side in ('source','target'):base[side]['path']=str(FIXTURES/base[side]['path'])
            good=root/'good.json';good.write_text(json.dumps(base))
            bad=deepcopy(base);bad['source']['sha256']='0'*64
            candidate=root/'bad.json';candidate.write_text(json.dumps(bad))
            manifest=root/'manifest.json'
            manifest.write_text(json.dumps({'schema':'zal/shift-candidates/1','candidates':[
                {'id':'good','path':'good.json','budget_work':1000},
                {'id':'bad','path':'bad.json','budget_work':0}]}))
            with self.assertRaisesRegex(ValueError,'bad.*source.*digest mismatch'):
                judge.candidates(manifest,budget_work=BUDGET,witness_mode='first')
            bad['source']={'kind':'problem-card','path':str(FIXTURES/'zero-or-one.json'),'sha256':sha((FIXTURES/'zero-or-one.json').read_bytes())}
            candidate.write_text(json.dumps(bad))
            with self.assertRaisesRegex(ValueError,'same source problem kind and version'):
                judge.candidates(manifest,budget_work=BUDGET,witness_mode='first')

    def test_review_manifests_refused_by_name(self):
        for path in ('manifest_mismatch.json','unverified_target.json'):
            with self.subTest(path=path),self.assertRaisesRegex(ValueError,'(cand_mismatch|target)'):
                fn=judge.candidates if path.startswith('manifest') else judge.check_path
                fn(REPROS/path,budget_work=0,witness_mode='first')


class CandidateFaultReview(unittest.TestCase):
    def test_value_blowup_refutes_and_preserves_incumbent(self):
        result=judge.check_path(REPROS/'let_blowup_shift.json',budget_work=BUDGET,witness_mode='first')
        self.assertEqual(result['status'],'Refuted')
        self.assertEqual(result['failures'][0]['obligation'],'encoder')
        self.assertEqual(result['failures'][0]['reason'],'value-size-bound-exceeded')
        result=judge.candidates(REPROS/'let_blowup_candidates.json',budget_work=BUDGET,witness_mode='first')
        self.assertEqual(result['status'],'Found')
        self.assertEqual(result['selected_candidate'],'valid-incumbent')
        self.assertEqual(result['candidates'][1]['result']['status'],'Refuted')

    def test_intermediate_blowup_is_fault_even_if_result_small(self):
        from finite_program import Work,Fault,compile_program,evaluate,MAX_VALUE_NODES
        term=['const',0]
        # The reproduction builds a value then compares it, producing a scalar.
        card=read_json(REPROS/'let_blowup_shift.json')
        with self.assertRaisesRegex(Fault,'value-size-bound-exceeded'):
            evaluate(compile_program(card['encoder'],{'x'}),{'x':0},1000,Work(BUDGET))
        self.assertGreater(MAX_VALUE_NODES,0)

    def test_candidate_program_refusal_keeps_another_found(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            card=read_json(FIXTURES/'identity.json')
            for side in ('source','target'):card[side]['path']=str(FIXTURES/card[side]['path'])
            (root/'good.json').write_text(json.dumps(card))
            card['encoder']=expr(['unknown-op'])
            (root/'bad.json').write_text(json.dumps(card))
            manifest={'schema':'zal/shift-candidates/1','candidates':[
                {'id':i,'path':i+'.json','budget_work':BUDGET} for i in ('good','bad')]}
            (root/'list.json').write_text(json.dumps(manifest))
            result=judge.candidates(root/'list.json',budget_work=BUDGET,witness_mode='first')
            self.assertEqual(result['status'],'Found')
            self.assertEqual(result['selected_candidate'],'good')
            self.assertEqual(result['candidates'][1]['result']['status'],'Unknown')
            self.assertIn('unknown operation',result['candidates'][1]['result']['refusal'])


class ListEvidenceReview(unittest.TestCase):
    def assert_card(self,result,budget):
        evidence=result['evidence_card'];detail=evidence['evidence'];children=result['candidates']
        coverage=detail['coverage']
        child_coverage=[r['result']['evidence_card']['evidence']['coverage'] for r in children]
        self.assertEqual(coverage['completed'],all(c['completed'] for c in child_coverage))
        self.assertEqual(coverage['work'],sum(c['work'] for c in child_coverage))
        self.assertLessEqual(coverage['work'],budget)
        self.assertEqual(coverage['budget_work'],budget)
        self.assertEqual({e['candidate'] for e in detail['exclusions']},
                         {r['id'] for r in children if r['result']['status']=='Refuted'})
        for w in detail['witnesses']:
            child=next(r for r in children if r['id']==w['candidate'])
            self.assertEqual(w['candidate_sha256'],child['result']['candidate_sha256'])
            self.assertIn({k:v for k,v in w.items() if k not in ('candidate','candidate_sha256')},
                          child['result'].get('failures',[]))
        self.assertEqual(detail['membership']['found'],[r['id'] for r in children if r['result']['status']=='Found'])
        self.assertNotEqual(evidence['result']['optimality'],'optimal')
        self.assertEqual(evidence['result']['emptiness'],'not-claimed')
        self.assertEqual(evidence['cost']['kind'],'none')
        self.assertEqual(evidence['result']['authority'],'none')

    def test_corrupted_evidence_regression(self):
        result=judge.candidates(REPROS/'corrupted_evidence_candidates.json',budget_work=1000,witness_mode='first')
        self.assertEqual(result['status'],'Unknown')
        self.assertFalse(result['evidence_card']['evidence']['coverage']['completed'])
        self.assert_card(result,1000)
        self.assertEqual(result['evidence_card']['evidence']['exclusions'][0]['candidate'],'first-refuted')

    def test_shared_work_budget_and_never_reached_candidates(self):
        full=judge.check_path(FIXTURES/'identity.json',budget_work=BUDGET,witness_mode='first')
        work=full['evidence_card']['evidence']['coverage']['work']
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'list.json'
            path.write_text(json.dumps({'schema':'zal/shift-candidates/1','candidates':[
                {'id':i,'path':str(FIXTURES/'identity.json'),'budget_work':BUDGET} for i in ('a','b','c')]}))
            for budget,expected in ((0,['NotEvaluated']*3),(work,['Found','NotEvaluated','NotEvaluated']),
                                    (work+1,['Found','Unknown','NotEvaluated']),
                                    (work*3,['Found']*3)):
                with self.subTest(budget=budget):
                    result=judge.candidates(path,budget_work=budget,witness_mode='first')
                    self.assertEqual([r['result']['status'] for r in result['candidates']],expected)
                    self.assert_card(result,budget)
                    if budget <= work+1:
                        self.assertEqual(result['evidence_card']['evidence']['coverage']['work'],budget)
                    self.assertEqual(result['status'],'Unknown' if budget==0 else 'Found')

    def test_refuted_scope_and_every_refutation_are_listed(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'list.json'
            path.write_text(json.dumps({'schema':'zal/shift-candidates/1','candidates':[
                {'id':str(i),'path':str(FIXTURES/'T1.json'),'budget_work':BUDGET} for i in range(2)]}))
            result=judge.candidates(path,budget_work=BUDGET,witness_mode='first')
            self.assertEqual(result['status'],'Refuted')
            self.assertTrue(result['evidence_card']['evidence']['coverage']['completed'])
            self.assert_card(result,BUDGET)


class StructureReview(unittest.TestCase):
    def test_2500_and_full_profile_result_can_be_serialized(self):
        from zal_notation.core import canonical,loads
        import subprocess,sys
        path=REPROS/'shift_2500.json'
        # Preserve the review card's pinned bytes as an actual CLI regression.
        with tempfile.TemporaryDirectory() as tmp:
            output=Path(tmp)/'out'
            call=subprocess.run([sys.executable,'-B',str(Path(judge.__file__).with_name('run.py')),
                                 'shift-check',str(path),'--witness-mode','first','--budget-work','100000','--out',str(output)],capture_output=True,text=True)
            self.assertEqual(call.returncode,0,call.stderr)
            result=loads(call.stdout)
            self.assertEqual(result['status'],'Found')
            self.assertEqual(len(result['rows']),2500)
            self.assertTrue(result['evidence_card']['evidence']['coverage']['completed'])
            self.assertEqual(loads((output/'result.json').read_text()),result)
            self.assertEqual(loads((output/'evidence.json').read_text()),result['evidence_card'])
        from zal_notation.reasoning import MAX_CASES
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);document=problem(['const',True],input_type=f'int 0..={MAX_CASES-1}',answer_type='int 0..=0')
            p=root/'full.json';p.write_text(json.dumps(document))
            card=read_json(FIXTURES/'identity.json')
            for side in ('source','target'):card[side]={'kind':'problem-card','path':str(p),'sha256':sha(p.read_bytes())}
            result=judge.check(card,budget_work=BUDGET,witness_mode='first')
            self.assertEqual(len(result['rows']),MAX_CASES)
            self.assertEqual(loads(canonical(result)),result)

    def test_structural_limits_are_explicit_and_fail_closed(self):
        from zal_notation.core import canonical,loads
        for limit in (False,0,-1):
            with self.subTest(limit=limit),self.assertRaisesRegex(ValueError,'positive.*JSON'):
                canonical({},max_nodes=limit)
        with self.assertRaisesRegex(ValueError,'structure budget'):
            canonical({'x':[0]},max_nodes=2)
        with self.assertRaisesRegex(ValueError,'structure budget'):
            canonical({'x':[0]},max_depth=1)
        self.assertEqual(loads(canonical({'x':[0]},max_nodes=4,max_depth=2)),{'x':[0]})


class FixtureLimitReview(unittest.TestCase):
    def test_six_vertex_subset_is_not_an_all_graph_domain(self):
        from finite_program import compile_program,evaluate,Work,Fault
        from zal_notation.reasoning import MAX_CASES
        p=expr(['even-or-two-odd',['var','x'],['const',6]])
        document=problem(['eq',['var','y'],p['expression']],input_type='int 0..=1',answer_type='bool')
        import problem_card
        self.assertEqual(problem_card.assessment(document,budget_work=BUDGET)['status'],'Found')
        document['types']['Input']='int 0..=32767'
        with self.assertRaisesRegex(ValueError,'D x Y'):
            problem_card.admit(document)
        # An enormous vertex count consumes b before allocating an enormous graph.
        p=expr(['edge-connected',['const',0],['const',1 << 100]])
        with self.assertRaisesRegex(Fault,'semantic-bound'):
            evaluate(compile_program(p,set()),{},4,Work(10))

    def test_every_shipped_problem_bound_is_its_measured_maximum(self):
        import problem_card
        from finite_program import compile_program,evaluate,Work
        for path in sorted(FIXTURES.glob('*.json')):
            document=read_json(path)
            if document['schema']!='zal/problem-card/1':continue
            with self.subTest(path=path.name):
                admitted=problem_card.admit(document)
                maximum=0
                for x in admitted.inputs:
                    for y in admitted.universe:
                        _,used=evaluate(admitted.predicate,{'x':json.loads(x),'y':json.loads(y)},BUDGET,Work(BUDGET))
                        maximum=max(maximum,used)
                self.assertEqual(document['semantic_bound']['steps'],maximum)
                self.assertIn(document['id'],document['semantic_bound']['reason'])


class PolishReview(unittest.TestCase):
    def test_sum_checks_intermediate_overflow_and_reverse_range_is_empty(self):
        from finite_program import compile_program,evaluate,Fault,Work,INTEGER_MAX
        term=['sum','i',['const',[INTEGER_MAX,1,-1]],['var','i']]
        with self.assertRaisesRegex(Fault,'integer-type-or-range'):
            evaluate(compile_program(expr(term),set()),{},BUDGET,Work(BUDGET))
        for a,b in ((5,3),(3,3)):
            self.assertEqual(evaluate(compile_program(expr(['range',['const',a],['const',b]]),set()),{},3,Work(3)),([],3))

    def test_oracle_aliases_and_graph_bounds_match_interpreter(self):
        from finite_program import compile_program,evaluate,Fault,Work
        from oracles import shift_oracle as oracle
        term=['eq',['const',{'nested':[True]}],['const',{'nested':[1]}]]
        self.assertFalse(oracle.expression(term,{},3))
        for op in ('trail-exists','even-or-two-odd','edge-connected'):
            for mask in range(64):
                term=[op,['const',mask],['const',4]]
                value,steps=evaluate(compile_program(expr(term),set()),{},BUDGET,Work(BUDGET))
                self.assertEqual(oracle.expression(term,{},steps),value)
                with self.assertRaises(oracle.BoundExceeded):oracle.expression(term,{},steps-1)
        source=problem(['eq',['var','y'],['const',False]],answer_type='bool')
        target=problem(['const',True],answer_type='int 0..=0')
        card=read_json(FIXTURES/'identity.json');card['decoder']['program']=expr(['var','z'])
        self.assertIn('decoder',oracle.check(source,target,card))

    def test_all_finite_file_readers_reject_symlinks(self):
        import table_export,problem_card,shift_value
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            for name,source,read in (
                ('model.zal',REPROS/'always_accept.zal',lambda p:table_export.generate(p)),
                ('problem.json',FIXTURES/'only-zero.json',lambda p:problem_card.generate(p,budget_work=BUDGET)),
                ('value.json',FIXTURES.parent/'values/certified.json',lambda p:shift_value.check_path(p,budget_work=BUDGET))):
                link=root/name;link.symlink_to(source)
                with self.subTest(name=name),self.assertRaisesRegex(ValueError,'ordinary source file'):
                    read(link)

    def test_mcp_duplicate_keys_refuse_without_losing_the_server(self):
        import subprocess,sys
        with tempfile.TemporaryDirectory() as tmp:
            inputs=['{"jsonrpc":"2.0","id":1,"method":"ping","method":"tools/list"}',
                    '{"jsonrpc":"2.0","id":2,"method":"ping"}']
            call=subprocess.run([sys.executable,'-B',str(Path(judge.__file__).with_name('mcp.py')),'--workspace',str(Path(tmp)/'w.json')],input='\n'.join(inputs)+'\n',capture_output=True,text=True)
            self.assertEqual(call.returncode,0,call.stderr)
            replies=[json.loads(line) for line in call.stdout.splitlines()]
            self.assertIn('duplicate JSON key',replies[0]['error']['message'])
            self.assertEqual(replies[1]['result'],{})


class FrictionReview(unittest.TestCase):
    def test_relational_and_variadic_boolean_operations_are_typed_and_eager(self):
        from finite_program import compile_program,evaluate,Fault,Work
        for term,expected,steps in ((['gt',['const',2],['const',1]],True,3),
                                    (['ge',['const',2],['const',2]],True,3),
                                    (['and',['const',True],['const',True],['const',False]],False,4),
                                    (['or',['const',False],['const',False],['const',True]],True,4),
                                    (['and'],True,1),(['or'],False,1)):
            with self.subTest(term=term):self.assertEqual(evaluate(compile_program(expr(term),set()),{},steps,Work(steps)),(expected,steps))
        term=['or',['const',True],['div',['const',1],['const',0]]]
        with self.assertRaisesRegex(Fault,'division-by-zero'):
            evaluate(compile_program(expr(term),set()),{},BUDGET,Work(BUDGET))
        with self.assertRaisesRegex(Fault,'Boolean-required'):
            evaluate(compile_program(expr(['and',['const',True],['const',0]]),set()),{},3,Work(3))

    def test_digest_refusal_shows_actual_and_ids_are_consistent(self):
        card=read_json(FIXTURES/'identity.json');card['id']='named-shift'
        result=judge.check(card,base=FIXTURES,budget_work=BUDGET,witness_mode='first')
        self.assertEqual(result['id'],'named-shift')
        actual=card['source']['sha256'];card['source']['sha256']='0'*64
        with self.assertRaisesRegex(ValueError,'actual '+actual):judge.check(card,base=FIXTURES,budget_work=0,witness_mode='first')
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'list.json'
            path.write_text(json.dumps({'schema':'zal/shift-candidates/1','id':'named-scope','candidates':[
                {'id':'named-candidate','path':str(FIXTURES/'identity.json'),'budget_work':BUDGET}]}))
            self.assertEqual(judge.candidates(path,budget_work=BUDGET,witness_mode='first')['id'],'named-scope')

    def test_tables_cached_only_within_verified_invocation(self):
        import problem_card
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'list.json'
            path.write_text(json.dumps({'schema':'zal/shift-candidates/1','candidates':[
                {'id':str(i),'path':str(FIXTURES/'euler4.json'),'budget_work':BUDGET} for i in range(10)]}))
            with patch.object(problem_card,'interpret',wraps=problem_card.interpret) as counted:
                result=judge.candidates(path,budget_work=BUDGET,witness_mode='first')
                self.assertEqual(result['status'],'Found')
                # Two endpoint tables for each of the native delivery and independent kernel replay.
                self.assertEqual(counted.call_count,4)
                judge.candidates(path,budget_work=BUDGET,witness_mode='first')
                self.assertEqual(counted.call_count,8)


class GeminiExampleReview(unittest.TestCase):
    def test_signed_root_proposal_and_sign_forgetting_countercontrol(self):
        folder=FIXTURES/'signed-isqrt'
        good=judge.check_path(folder/'z2_symmetry_shift.json',budget_work=BUDGET,witness_mode='first')
        self.assertEqual(good['status'],'Found')
        self.assertTrue(good['evidence_card']['shift_obligations']['total_transfer'])
        self.assertEqual(good['evidence_card']['evidence']['coverage']['visited_inputs'],61)
        for row in good['rows']:
            self.assertEqual(row['encoded'],abs(row['input']))
            import math
            expected=(-1 if row['input']<0 else 1)*math.isqrt(abs(row['input']))
            self.assertEqual(row['source_answers'],[expected])
            self.assertEqual(len(row['target_answers']),1)
            self.assertEqual(row['decodings'][0]['decoded'],row['source_answers'][0])
        bad=judge.check_path(folder/'z2_symmetry_bad_decoder.json',budget_work=BUDGET,witness_mode='first')
        self.assertEqual(bad['status'],'Refuted')
        self.assertEqual(bad['failures'][0],{'obligation':'C1','input':-30,'target_answer':5,'decoded':5,'reason':'decoded-answer-not-in-source'})
        result=judge.candidates(folder/'z2_symmetry_candidates.json',budget_work=BUDGET,witness_mode='first')
        self.assertEqual(result['status'],'Found')
        self.assertEqual(result['selected_candidate'],'sign-restoring-decoder')
        self.assertEqual(len(result['evidence_card']['evidence']['exclusions']),1)


class DecisionFormReview(unittest.TestCase):
    def decision(self,term):
        document=problem(['const',False],answer_type='bool')
        document.pop('predicate');document.update(form='decision',decision=expr(term))
        return document

    def test_negative_decisions_are_answers_and_total_transfer_is_exact(self):
        import problem_card
        document=self.decision(['eq',['var','x'],['const',0]])
        p=problem_card.admit(document)
        from finite_program import Work
        relation=problem_card.interpret(p,Work(BUDGET))
        self.assertEqual(relation.answers,(('true',),('false',)))
        result=problem_card.assessment(document,budget_work=BUDGET)
        self.assertEqual(result['status'],'Found')
        self.assertEqual(result['no_answer'],[])
        self.assertTrue(result['pointwise_realizable'])
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'decision.json';path.write_text(json.dumps(document))
            card=read_json(FIXTURES/'identity.json')
            for side in ('source','target'):card[side]={'kind':'problem-card','path':str(path),'sha256':sha(path.read_bytes())}
            result=judge.check(card,budget_work=BUDGET,witness_mode='first')
            self.assertEqual(result['status'],'Found')
            self.assertTrue(result['evidence_card']['shift_obligations']['total_transfer'])
            self.assertEqual(result['rows'][1]['source_answers'],[False])
            card['decoder']['program']=expr(['not',['var','z']]);card['semantic_bound']['steps']=2
            result=judge.check(card,budget_work=BUDGET,witness_mode='first')
            self.assertEqual(result['status'],'Refuted')
            self.assertEqual(result['failures'][0]['obligation'],'C1')
            self.assertEqual(result['failures'][0]['decoded'],False)

    def test_forms_and_decisions_fail_closed(self):
        import problem_card
        for term,reason in ((['const',1],'Boolean'),(['div',['const',1],['const',0]],'division-by-zero')):
            result=problem_card.assessment(self.decision(term),budget_work=BUDGET)
            self.assertEqual(result['status'],'Refuted')
            self.assertFalse(result['interpretation_defined'])
            self.assertEqual(result['no_answer_count'],0)
            self.assertEqual(result['no_answer'],[])
            self.assertTrue(all(reason in f['reason'] for f in result['faults']))
        document=self.decision(['eq',['var','x'],['const',0]])
        document['semantic_bound']['steps']=2
        self.assertEqual(problem_card.assessment(document,budget_work=BUDGET)['status'],'Refuted')
        self.assertEqual(problem_card.assessment(document,budget_work=0)['status'],'Unknown')
        for edit in ({'form':'mystery'},{'predicate':expr(['const',True])},{'answer_type':'Input'},
                     {'decision':expr(['var','y'])}):
            changed=deepcopy(self.decision(['const',False]));changed.update(edit)
            with self.subTest(edit=edit),self.assertRaises(ValueError):problem_card.admit(changed)
        witness=problem(['eq',['var','y'],['const',0]])
        witness['form']='witness-search'
        self.assertEqual(problem_card.assessment(witness,budget_work=BUDGET)['status'],'Found')

    def test_decision_file_table_provenance_cli_and_mcp(self):
        import problem_card,table_export
        from mcp import Bridge
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'decision.json';path.write_text(json.dumps(self.decision(['const',False])))
            table,result=problem_card.generate(path,budget_work=BUDGET,with_evidence=True)
            self.assertEqual(table['outputs'],[{'kind':'answer','value':False}])
            table_export.require_provenance(table)
            result=Bridge(None).call('zal_problem_check',{'card_path':str(path),'budget_work':BUDGET})
            self.assertEqual(result['evidence_card']['problem']['version_sha256'],sha(path.read_bytes()))
            self.assertEqual(result['evidence_card']['problem']['statement']['sha256'],sha(path.read_bytes()))
            self.assertEqual(result['evidence_card']['evidence']['coverage']['pairs'],4)
            self.assertEqual(result['evidence_card']['result']['optimality'],'not-claimed')
            self.assertEqual(result['evidence_card']['cost']['kind'],'none')


class DecisionExampleReview(unittest.TestCase):
    def test_euler_decision_total_transfer_and_degree_countercontrol(self):
        result=judge.check_path(FIXTURES/'decision/euler4.json',budget_work=BUDGET,witness_mode='first')
        self.assertEqual(result['status'],'Found')
        self.assertTrue(result['evidence_card']['shift_obligations']['total_transfer'])
        self.assertTrue(any(row['source_answers']==[False] for row in result['rows']))
        result=judge.check_path(FIXTURES/'decision/degree5-control.json',budget_work=BUDGET,witness_mode='first')
        self.assertEqual(result['status'],'Refuted')
        self.assertEqual(result['failures'][0]['obligation'],'C1')
        self.assertEqual(result['failures'][0]['decoded'],True)
