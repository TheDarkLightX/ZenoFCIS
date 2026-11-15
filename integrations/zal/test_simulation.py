"""QA for interpreted trace simulation, changed alphabets and bounded evidence."""
from copy import deepcopy
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import finite_machine as M
import simulation as S
from finite_evidence import sha
from finite_program import Work
from test_shift_check import BUDGET,expr

HERE=Path(__file__).parent
BASE="""zal 1;
machine simple;
states a, b;
events tick;
context none;
initial a;
step atomic; frame control_only;
default reject closed unchanged;
rule a_tick: a + tick [true] -> accept a;
rule b_tick: b + tick [true] -> accept b;
"""
ABSTRACT="""zal 2;
machine transfer;
states ready, unused;
events transfer;
context none;
var left in 0..=3 initially 2;
var right in 0..=3 initially 0;
initial ready;
step atomic; frame control_and_variables;
default reject closed unchanged;
rule transfer_once: ready + transfer [(left > 0 & right < 3)] -> accept ready, left -= 1, right += 1;
"""
CONCRETE="""zal 2;
machine split_transfer;
states ready, pending;
events debit, credit;
context none;
var left in 0..=3 initially 2;
var right in 0..=3 initially 0;
initial ready;
step atomic; frame control_and_variables;
default reject closed unchanged;
rule debit_once: ready + debit [(left > 0 & right < 3)] -> accept pending, left -= 1;
rule credit_once: pending + credit [right < 3] -> accept ready, right += 1;
"""


def letter(event):return {'event':event,'context':{}}


def bounds(macro=0,tau=0):
    return {'macro':{'steps':macro,'reason':'QA declared maximum number of macro letters'},
            'tau':{'steps':tau,'reason':'QA declared maximum number of consecutive accepted silent steps'}}


class SimulationTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name)
        self.abstract=self.root/'abstract.zal';self.concrete=self.root/'concrete.zal'
        self.abstract.write_text(BASE);self.concrete.write_text(BASE)

    def tables(self):return [M.table(M.read_source(p),Work(BUDGET)) for p in (self.abstract,self.concrete)]

    def identity_map(self):
        a,c=self.tables()
        return {'schema':S.PROFILE,'state_map':[json.loads(v) for v in c.configurations],
                'letters':[{'concrete':json.loads(v),'image':json.loads(v)} for v in c.letters],
                'macros':[],'observe':['class','reason'],'semantic_bounds':bounds(),'required':['C1','C2','nonvacuity']}

    def run_map(self,document,budget=BUDGET):return S.check(self.abstract,self.concrete,document,budget_work=budget)

    def ledger_map(self):
        self.abstract.write_text(ABSTRACT);self.concrete.write_text(CONCRETE)
        a,c=self.tables();mapping=[]
        for text in c.configurations:
            cfg=json.loads(text);cfg['variables']['left']+=int(cfg['state']=='pending');cfg['state']='ready';mapping.append(cfg)
        return {'schema':S.PROFILE,'state_map':mapping,
                'letters':[{'concrete':letter('debit'),'image':{'macro':'transfer','position':0}},
                           {'concrete':letter('credit'),'image':{'macro':'transfer','position':1}}],
                'macros':[{'id':'transfer','abstract':letter('transfer'),'sequences':[[letter('debit'),letter('credit')]]}],
                'observe':['class','reason'],'semantic_bounds':bounds(macro=2),'required':['C1','C2','nonvacuity']}

    def test_identity_profiles_one_and_two_and_renamed_alphabet(self):
        for source in (BASE,(HERE/'examples/order.zal').read_text(),(HERE/'examples/order2.zal').read_text()):
            self.abstract.write_text(source);self.concrete.write_text(source)
            result=self.run_map(self.identity_map())
            self.assertEqual(result['status'],'Found',result['failures'])
            self.assertTrue(result['evidence_card']['shift_obligations']['total_transfer'])
        self.abstract.write_text(BASE);self.concrete.write_text(BASE.replace('tick','push'))
        document=self.identity_map()
        for row in document['letters']:row['image']['event']='tick'
        self.assertEqual(self.run_map(document)['status'],'Found')

    def test_declared_projection_fault_is_checked_even_without_C1(self):
        self.concrete.write_text(BASE.replace('states a, b;','states ready, pending, bad;').replace('events tick;','events debit, credit;').replace('initial a;','initial ready;').split('rule a_tick:')[0]+"""rule begin: ready + debit [true] -> accept pending;
rule finish: pending + credit [true] -> accept ready;
rule unexpected: ready + credit [true] -> accept bad;
""")
        concrete=M.table(M.read_source(self.concrete),Work(BUDGET))
        for required in (['C2'],['nonvacuity']):
            document={'schema':S.PROFILE,'state_map':[{'state':'a'} for _ in concrete.configurations],
                      'letters':[{'concrete':letter('debit'),'image':{'macro':'m','position':0}},
                                 {'concrete':letter('credit'),'image':{'macro':'m','position':1}}],
                      'macros':[{'id':'m','abstract':letter('tick'),'sequences':[[letter('debit'),letter('credit')]]}],
                      'observe':['class','reason'],'semantic_bounds':bounds(macro=2),'required':required}
            result=self.run_map(document)
            self.assertEqual(result['status'],'Refuted',required)
            failure=next(f for f in result['failures'] if f['obligation']=='projection')
            self.assertEqual(failure['reason'],'macro-out-of-order')
            self.assertEqual(failure['trace'],[letter('credit')]);self.assertEqual(failure['projection_undefined_at'],0)
            self.assertEqual(failure['concrete_final_configuration']['state'],'bad')
            self.assertEqual(result['evidence_card']['result']['validity'],'invalid')
            self.assertFalse(result['evidence_card']['shift_obligations']['total_transfer'])
            self.assertEqual(result['claims'][required[0]]['status'],'blocked')
            self.assertIn('bad',{c['state'] for c in result['reached']})
            self.assertIn('projection-fault-blocks:'+required[0],result['evidence_card']['result']['unresolved_obligations'])
            from oracles import simulation_oracle as oracle
            reference_abstract={s:{'tick':(True,s,None)} for s in ('a','b')}
            reference_concrete={'ready':{'debit':(True,'pending',None),'credit':(True,'bad',None)},
                      'pending':{'debit':(False,'pending','closed'),'credit':(True,'ready',None)},
                      'bad':{'debit':(False,'bad','closed'),'credit':(False,'bad','closed')}}
            bad,vacuous=oracle.check(reference_abstract,reference_concrete,'a','ready',{s:'a' for s in reference_concrete},
                                    {'debit':('m',0),'credit':('m',1)},
                                    {'m':('tick',(('debit','credit'),))},set(required),2,0)
            self.assertEqual(bad,{'projection'});self.assertEqual(vacuous,set())
            work=result['evidence_card']['evidence']['coverage']['work']
            for budget in range(work):
                partial=self.run_map(document,budget)
                self.assertNotEqual(partial['status'],'Found')
                self.assertEqual(partial['evidence_card']['evidence']['coverage']['work'],budget)
        # A C2-only map can still pass when its defined projection realises all
        # enabled abstract letters, even where C1 would fail.
        self.abstract.write_text(BASE.replace('rule b_tick: b + tick [true] -> accept b;',''))
        good=deepcopy(document);good['required']=['C2'];good['macros']=[]
        good['letters']=[{'concrete':letter(e),'image':letter('tick')} for e in ('debit','credit')]
        good['state_map']=[{'state':'b' if json.loads(c)['state']=='bad' else 'a'} for c in concrete.configurations]
        self.assertEqual(self.run_map(good)['status'],'Found')
        c1=deepcopy(good);c1['required']=['C1']
        self.assertEqual(self.run_map(c1)['status'],'Refuted')
        for label,proposal in (('known',good),('bad-projection',{**document,'required':['C2']})):
            (self.root/(label+'.json')).write_text(json.dumps(proposal))
        scope=self.root/'projection-list.json';scope.write_text(json.dumps({'schema':'zal/simulation-candidates/1',
            'candidates':[{'id':n,'path':n+'.json','budget_work':BUDGET} for n in ('known','bad-projection')]}))
        result=S.candidates(self.abstract,self.concrete,scope,budget_work=BUDGET)
        self.assertEqual(result['status'],'Found');self.assertEqual(result['selected_candidate'],'known')
        evidence=result['evidence_card']['evidence']
        self.assertEqual([e['candidate'] for e in evidence['exclusions']],['bad-projection'])
        self.assertTrue(all(w['candidate']=='bad-projection' for w in evidence['witnesses']))
        self.assertTrue(evidence['coverage']['completed'])

    def test_T1_no_proposed_outcomes_and_bad_successor(self):
        document=self.identity_map();document['outcomes']=[]
        with self.assertRaisesRegex(ValueError,'unknown keys'):self.run_map(document)
        document=self.identity_map();document['state_map'][0]={'state':'b'}
        result=self.run_map(document)
        self.assertEqual(result['status'],'Refuted');self.assertEqual(result['failures'][0]['obligation'],'genesis')
        document=self.ledger_map();self.concrete.write_text(CONCRETE.replace('right += 1','right += 0'))
        result=self.run_map(document)
        self.assertEqual(result['status'],'Refuted')
        self.assertIn('C1',{f['obligation'] for f in result['failures']})
        self.assertTrue(next(f for f in result['failures'] if f['obligation']=='C1')['trace'])

    def test_macro_ledger_and_second_debit_control(self):
        document=self.ledger_map();result=self.run_map(document)
        self.assertEqual(result['status'],'Found',result['failures'])
        self.assertEqual(len(result['reached']),5)
        self.concrete.write_text(CONCRETE+'rule another_debit: pending + debit [left > 0] -> accept pending, left -= 1;\n')
        result=self.run_map(document)
        self.assertEqual(result['status'],'Refuted')
        self.assertEqual(next(f for f in result['failures'] if f['obligation']=='C1')['reason'],'macro-out-of-order')
        self.assertEqual(result['claims']['C2']['status'],'blocked')

    def test_T2_missing_realisation_deadlock_and_vacuity(self):
        self.abstract.write_text(BASE.replace('events tick;','events tick, reset;')+'rule reset_a: a + reset [true] -> accept a;\n')
        document=self.identity_map();document['required']=['C2']
        result=self.run_map(document)
        self.assertEqual(result['status'],'Refuted')
        self.assertEqual(result['failures'][0]['abstract_letter']['event'],'reset')
        self.abstract.write_text(BASE);self.concrete.write_text(BASE[:BASE.index('rule a_tick')])
        document=self.identity_map();document['required']=['nonvacuity']
        result=self.run_map(document)
        self.assertEqual(result['status'],'Refuted');self.assertEqual(result['failures'][0]['reason'],'concrete-deadlock')
        self.abstract.write_text(BASE[:BASE.index('rule a_tick')]);self.concrete.write_text(BASE[:BASE.index('rule a_tick')])
        document=self.identity_map();document['required']=['C2']
        result=self.run_map(document)
        self.assertEqual(result['status'],'Unknown');self.assertEqual(result['claims']['C2']['status'],'vacuous')

    def tau_map(self,cycle=False):
        self.abstract.write_text(BASE)
        source=BASE.replace('states a, b;','states a, b, c;').replace('events tick;','events tick, wait;')
        source+='rule c_tick: c + tick [true] -> accept c;\nrule a_wait: a + wait [true] -> accept b;\nrule b_wait: b + wait [true] -> accept c;\n'
        if cycle:source+='rule c_wait: c + wait [true] -> accept a;\n'
        self.concrete.write_text(source);a,c=self.tables()
        return {'schema':S.PROFILE,'state_map':[{'state':'a'} for _ in c.configurations],
                'letters':[{'concrete':letter('tick'),'image':letter('tick')},{'concrete':letter('wait'),'image':'tau'}],
                'macros':[],'observe':['class','reason'],'semantic_bounds':bounds(tau=2),'required':['C1','C2','nonvacuity']}

    def test_T3_tau_and_macro_bounds_and_silent_divergence(self):
        document=self.tau_map();self.assertEqual(self.run_map(document)['status'],'Found')
        document['semantic_bounds']['tau']['steps']=1
        result=self.run_map(document)
        self.assertEqual(result['status'],'Refuted');self.assertEqual(result['failures'][0]['reason'],'semantic-bound-exceeded')
        document=self.tau_map(True);document['semantic_bounds']['tau']['steps']=S.behavior2.MAX_TRACE
        result=self.run_map(document)
        self.assertEqual(result['status'],'Refuted');self.assertIn('divergence',{f['reason'] for f in result['failures']})
        document=self.ledger_map();document['semantic_bounds']['macro']['steps']=1
        result=self.run_map(document)
        self.assertEqual(result['status'],'Refuted');self.assertEqual(result['failures'][0]['reason'],'semantic-bound-exceeded')

    def test_tau_observed_image_and_missing_state_map_fail(self):
        document=self.tau_map();document['state_map'][1]={'state':'b'}
        result=self.run_map(document)
        self.assertEqual(result['status'],'Refuted');self.assertIn('tau-changes-abstract-image',{f['reason'] for f in result['failures']})
        self.abstract.write_text(BASE);self.concrete.write_text(BASE)
        document=self.identity_map();document['state_map']=[]
        result=self.run_map(document);self.assertEqual(result['status'],'Refuted')
        self.assertIn('state-map',{f['obligation'] for f in result['failures']})

    def test_expression_map_bound_and_budget_are_separate(self):
        document=self.identity_map();document['state_map']={'program':expr(['var','c']),'semantic_bound':{'steps':1,'reason':'one variable visit'}}
        self.assertEqual(self.run_map(document)['status'],'Found')
        full=self.run_map(document);work=full['evidence_card']['evidence']['coverage']['work']
        for budget in (0,work-1):
            result=self.run_map(document,budget)
            self.assertEqual(result['status'],'Unknown');self.assertFalse(result['evidence_card']['evidence']['coverage']['completed'])
            self.assertEqual(result['evidence_card']['evidence']['coverage']['work'],budget)
        document['state_map']['program']=expr(['if',['const',True],['var','c'],['var','c']])
        result=self.run_map(document);self.assertEqual(result['status'],'Refuted')
        self.assertEqual(result['failures'][0]['reason'],'semantic-bound-exceeded')

    def test_file_versions_evidence_ownership_and_cli_mcp(self):
        document=self.identity_map();document['abstract_sha256']=sha(self.abstract.read_bytes());document['concrete_sha256']=sha(self.concrete.read_bytes())
        mapping=self.root/'map.json';mapping.write_text(json.dumps(document));expected=S.check_path(self.abstract,self.concrete,mapping,budget_work=BUDGET)
        from mcp import Bridge
        actual=Bridge(None).call('zal_simulate_check',{'abstract':str(self.abstract),'concrete':str(self.concrete),'map':str(mapping),'budget_work':BUDGET})
        self.assertEqual(actual,expected)
        call=subprocess.run([sys.executable,'-B',str(HERE/'run.py'),'simulate-check',str(self.abstract),str(self.concrete),'--map',str(mapping),'--budget-work',str(BUDGET),'--out',str(self.root/'out')],capture_output=True,text=True)
        self.assertEqual(call.returncode,0,call.stderr);self.assertEqual(json.loads(call.stdout),expected)
        evidence=expected['evidence_card']
        self.assertEqual(evidence['problem']['version_sha256'],sha(self.abstract.read_bytes()))
        self.assertEqual(evidence['shift_obligations']['target_relation']['version_sha256'],sha(self.concrete.read_bytes()))
        self.assertEqual(evidence['candidate_scope']['scope_sha256'],expected['candidate_sha256'])
        self.assertEqual(evidence['result']['optimality'],'not-claimed');self.assertEqual(evidence['cost']['kind'],'none')
        evidence['execution_semantics']['semantic_bound']['tau']['steps']=99
        self.assertEqual(document['semantic_bounds']['tau']['steps'],0)
        document['abstract_sha256']='0'*64
        with self.assertRaisesRegex(ValueError,'abstract digest mismatch'):self.run_map(document,0)

    def test_T4_list_keeps_found_and_T5_never_claims_cost_or_optimum(self):
        document=self.identity_map();mapping=self.root/'good.json';mapping.write_text(json.dumps(document))
        manifest=self.root/'list.json';manifest.write_text(json.dumps({'schema':'zal/simulation-candidates/1','candidates':[
            {'id':'unresolved','path':'good.json','budget_work':0},{'id':'known','path':'good.json','budget_work':BUDGET}]}))
        result=S.candidates(self.abstract,self.concrete,manifest,budget_work=BUDGET)
        self.assertEqual(result['status'],'Found');self.assertEqual(result['selected_candidate'],'known')
        evidence=result['evidence_card'];self.assertFalse(evidence['evidence']['coverage']['completed'])
        self.assertEqual(evidence['result']['optimality'],'unresolved');self.assertEqual(evidence['cost']['kind'],'none')
        self.assertEqual(evidence['evidence']['coverage']['work'],sum(r['result']['evidence_card']['evidence']['coverage']['work'] for r in result['candidates']))
        result=S.candidates(self.abstract,self.concrete,manifest,budget_work=0)
        self.assertEqual([r['result']['status'] for r in result['candidates']],['NotEvaluated','NotEvaluated'])
        document['cost']={'kind':'estimated'}
        with self.assertRaisesRegex(ValueError,'unknown keys'):self.run_map(document)

    def test_scope_limits_malformed_maps_and_symlink_sources_fail_closed(self):
        document=self.identity_map()
        for field,value in (('letters',[]),('observe',[]),('required',[]),('macros',[{'id':'x','abstract':letter('tick'),'sequences':[]}])):
            bad=deepcopy(document);bad[field]=value
            with self.subTest(field=field),self.assertRaises(ValueError):self.run_map(bad)
        for value in (False,-1,S.behavior2.MAX_TRACE+1):
            bad=deepcopy(document);bad['semantic_bounds']['tau']['steps']=value
            with self.subTest(bound=value),self.assertRaises(ValueError):self.run_map(bad)
        bad=deepcopy(document);bad['letters'][0]['image']={'macro':'missing','position':0}
        with self.assertRaisesRegex(ValueError,'undeclared'):self.run_map(bad)
        bad=deepcopy(document);bad['letters'].append(deepcopy(bad['letters'][0]))
        with self.assertRaisesRegex(ValueError,'duplicate'):self.run_map(bad)
        link=self.root/'linked.zal';link.symlink_to(self.abstract)
        with self.assertRaisesRegex(ValueError,'ordinary source file'):S.check(link,self.concrete,document,budget_work=0)
        self.concrete.write_text(BASE.replace('zal 1;','zal 3;').replace('control_only','control_and_variables'))
        with self.assertRaisesRegex(ValueError,'profiles 1 and 2 only'):self.run_map(document)

    def test_list_exclusions_witness_tags_refusals_and_shared_budget(self):
        document=self.identity_map()
        for label in ('good','bad','refused'):
            candidate=deepcopy(document)
            if label=='bad':candidate['state_map'][0]={'state':'b'}
            if label=='refused':candidate['outcomes']=[]
            (self.root/(label+'.json')).write_text(json.dumps(candidate))
        path=self.root/'list.json'
        path.write_text(json.dumps({'schema':'zal/simulation-candidates/1','candidates':[
            {'id':label,'path':label+'.json','budget_work':BUDGET} for label in ('good','bad','refused')]}))
        result=S.candidates(self.abstract,self.concrete,path,budget_work=BUDGET)
        self.assertEqual(result['status'],'Found')
        detail=result['evidence_card']['evidence']
        self.assertEqual([x['candidate'] for x in detail['exclusions']],['bad'])
        self.assertTrue(all(w['candidate']=='bad' for w in detail['witnesses']))
        for w in detail['witnesses']:
            self.assertEqual(w['candidate_sha256'],result['candidates'][1]['result']['candidate_sha256'])
        self.assertFalse(detail['coverage']['completed'])
        cost=result['candidates'][0]['result']['evidence_card']['evidence']['coverage']['work']
        stopped=S.candidates(self.abstract,self.concrete,path,budget_work=cost)
        self.assertEqual([r['result']['status'] for r in stopped['candidates']],['Found','NotEvaluated','NotEvaluated'])
        self.assertEqual(stopped['evidence_card']['evidence']['coverage']['work'],cost)

    @unittest.skipUnless(os.environ.get('ZAL_LOWERING_TEST_CLI'),'pinned native CLI supplied by the caller')
    def test_identity_agrees_with_pinned_native_refinement(self):
        import behavior2,factory
        source=(HERE/'examples/order2.zal').read_text()
        self.abstract.write_text(source);self.concrete.write_text(source)
        result=self.run_map(self.identity_map());self.assertEqual(result['status'],'Found')
        model=behavior2.parse_any(source);directory=self.root/'native'
        factory.write_new(factory.lower(model),directory)
        native,code=factory.refine_check(model,directory,Path(os.environ['ZAL_LOWERING_TEST_CLI']))
        self.assertEqual((code,native['status']),(0,'refines'),native)
        self.abstract.write_text(BASE);wrong=BASE.replace('-> accept a;','-> accept b;')
        self.concrete.write_text(wrong)
        self.assertEqual(self.run_map(self.identity_map())['status'],'Refuted')
        abstract_model=behavior2.parse_any(BASE);concrete_model=behavior2.parse_any(wrong)
        altered=self.root/'altered';factory.write_new(factory.lower(concrete_model),altered)
        native,code=factory.refine_check(abstract_model,altered,Path(os.environ['ZAL_LOWERING_TEST_CLI']))
        self.assertEqual((code,native['status']),(1,'counterexample'),native)


    def test_independent_oracle_agrees_on_ledger_and_tau_controls(self):
        from oracles import simulation_oracle as oracle
        from itertools import product
        def reference_ledger(second=False,wrong_credit=False):
            a={};c={};images={}
            for state,left,right in product(('ready','unused'),range(4),range(4)):
                x=(state,left,right);ok=state=='ready' and left>0 and right<3
                a[x]={'transfer':(True,('ready',left-1,right+1),None) if ok else (False,x,'closed')}
            for state,left,right in product(('ready','pending'),range(4),range(4)):
                x=(state,left,right);images[x]=('ready',left+int(state=='pending'),right)
                debit=(state=='ready' or second) and left>0 and right<3
                credit=state=='pending' and right<3
                c[x]={'debit':(True,('pending',left-1,right),None) if debit else (False,x,'closed'),
                      'credit':(True,('ready',left,right+int(not wrong_credit)),None) if credit else (False,x,'closed')}
            return a,c,images
        for second,wrong in ((False,False),(True,False),(False,True)):
            document=self.ledger_map()
            if second:self.concrete.write_text(CONCRETE+'rule another_debit: pending + debit [left > 0] -> accept pending, left -= 1;\n')
            if wrong:self.concrete.write_text(CONCRETE.replace('right += 1','right += 0'))
            result=self.run_map(document);a,c,images=reference_ledger(second,wrong)
            expected,vacuous=oracle.check(a,c,('ready',2,0),('ready',2,0),images,
                                         {'debit':('transfer',0),'credit':('transfer',1)},
                                         {'transfer':('transfer',(('debit','credit'),))},set(document['required']),2,0)
            self.assertEqual({f['obligation'] for f in result['failures']},expected)
        for cycle,bound,changed in ((False,2,False),(False,1,False),(True,64,False),(False,2,True)):
            document=self.tau_map(cycle);document['semantic_bounds']['tau']['steps']=bound
            if changed:document['state_map'][1]={'state':'b'}
            result=self.run_map(document)
            a={s:{'tick':(True,s,None)} for s in ('a','b')};c={}
            for s in ('a','b','c'):
                target={'a':'b','b':'c','c':'a' if cycle else 'c'}[s]
                c[s]={'tick':(True,s,None),'wait':(True,target,None) if s!='c' or cycle else (False,s,'closed')}
            images={s:'b' if changed and s=='b' else 'a' for s in c}
            expected,vacuous=oracle.check(a,c,'a','a',images,{'tick':'tick','wait':'tau'},{},set(document['required']),0,bound)
            self.assertEqual({f['obligation'] for f in result['failures']},expected)

    def test_witnesses_replay_concrete_and_abstract_images(self):
        document=self.ledger_map();self.concrete.write_text(CONCRETE.replace('right += 1','right += 0'))
        result=self.run_map(document);a,c=self.tables()
        for witness in result['failures']:
            if 'trace' not in witness:continue
            ci=c.initial
            for value in witness['trace']:ci=c.rows[ci][c.letters.index(json.dumps(value,sort_keys=True,separators=(',',':')))].successor
            self.assertEqual(json.loads(c.configurations[ci]),witness['concrete_final_configuration'])
            ai=a.initial;images=[json.loads(a.configurations[ai])]
            for value in witness['abstract_trace']:
                ai=a.rows[ai][a.letters.index(json.dumps(value,sort_keys=True,separators=(',',':')))].successor
                images.append(json.loads(a.configurations[ai]))
            self.assertEqual(images,witness['abstract_image'])

    def test_every_budget_boundary_retains_truthful_partial_evidence(self):
        document=self.identity_map();full=self.run_map(document)
        cost=full['evidence_card']['evidence']['coverage']['work']
        for budget in range(cost):
            result=self.run_map(document,budget)
            self.assertEqual(result['status'],'Unknown')
            coverage=result['evidence_card']['evidence']['coverage']
            self.assertFalse(coverage['completed']);self.assertEqual(coverage['work'],budget)
            self.assertEqual(result['failures'],[])
        # A missing image is a known failure even if later work is stopped.
        document['state_map']=[];full=self.run_map(document)
        for budget in range(full['evidence_card']['evidence']['coverage']['work']):
            result=self.run_map(document,budget)
            self.assertEqual(result['status'],'Refuted' if result['failures'] else 'Unknown')
            self.assertEqual(result['evidence_card']['evidence']['witnesses'],result['failures'])

    def test_complete_observations_and_multiple_macro_sequences(self):
        self.abstract.write_text(BASE[:BASE.index('rule a_tick')]);self.concrete.write_text(BASE[:BASE.index('rule a_tick')].replace('closed','different'))
        document=self.identity_map();document['required']=['C1']
        self.assertEqual(self.run_map(document)['status'],'Refuted')
        # The same abstract letter has two concrete one-letter realisations.
        self.abstract.write_text(BASE);self.concrete.write_text(BASE.replace('events tick;','events tick, push;')+'rule a_push: a + push [true] -> accept a;\nrule b_push: b + push [true] -> accept b;\n')
        document=self.identity_map()
        document['letters']=[{'concrete':letter(e),'image':{'macro':'one','position':0}} for e in ('tick','push')]
        document['macros']=[{'id':'one','abstract':letter('tick'),'sequences':[[letter('tick')],[letter('push')]]}]
        document['semantic_bounds']=bounds(macro=1)
        self.assertEqual(self.run_map(document)['status'],'Found')


if __name__=='__main__':unittest.main()
