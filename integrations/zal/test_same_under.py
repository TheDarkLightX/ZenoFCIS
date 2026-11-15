"""Finite model enumeration, bound faults and nonvacuity without supplied tables."""
from copy import deepcopy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import ladder as L
import ladder_same_under as S

HERE = Path(__file__).parent


def fixture():
    a = json.loads((HERE/'examples/ladders/dex_k.json').read_text())
    a['fixtures'] = []
    b = deepcopy(a); b['id'] = 'reserve_product'; b['definitions'] = []
    b['symbols'] = {'S': a['symbols']['S'], 'k': {'kind':'function','arity':1,'args':['T'],'state':True,'noun':'reserve product'}}
    b['formula'] = "forall t in T: S(t) => k'(t) >= k(t)"
    bound = {'steps': 500, 'reason': 'caller bound for these finite formulas'}
    interpretation = {'schema': S.SCHEMA, 'domain_map': {'T':'T'}, 'integer_values':[0,1], 'premises':[], 'b':bound,
        'definitions': {'S':{'params':['t'],'body':'S(t)','b':bound}, 'k':{'params':['t'],'body':'x(t)*y(t)','b':bound}}}
    return a, b, interpretation


class SameUnderTests(unittest.TestCase):
    def test_T1_closed_count_and_reserve_product_agreement(self):
        try: result = S.check(*fixture(), 2, 1000000)
        except ValueError as error: self.fail('complete enumeration refused: ' + str(error))
        self.assertEqual(result['result']['answer'], 'Found', result)
        self.assertEqual(result['comparison'], 'same-on-models-up-to-2')
        coverage = result['evidence']['coverage']
        self.assertEqual(coverage['closed_form_models'], 2**5 + 2**10)
        self.assertEqual(coverage['visited_models'], coverage['closed_form_models'])
        self.assertEqual(coverage['premise_models'], coverage['visited_models'])
        self.assertEqual(result['problem']['integer_function_values'], [0,1])
        self.assertEqual(result['result']['optimality'], 'not-claimed'); self.assertEqual(result['cost']['kind'], 'none')

    def test_wrong_interpretation_gives_replayable_model(self):
        a,b,i = fixture(); i['definitions']['k']['body'] = 'x(t)'
        result = S.check(a,b,i,1,100000)
        self.assertEqual(result['result']['answer'], 'Refuted')
        witness = result['evidence']['witnesses'][0]
        spec = S.prepare(a,b,i)
        self.assertEqual(L.evaluate(spec.left,spec.a,witness['model']),witness['a'])
        expanded_right = L.syntax("forall t in T: S(t) => x'(t) >= x(t)")
        self.assertEqual(L.evaluate(expanded_right,spec.a,witness['model']),witness['b'])
        self.assertNotEqual(witness['a'],witness['b'])

    def test_T2_unsatisfiable_premises_are_vacuous(self):
        a,b,i = fixture(); i['premises'] = ['0 = 1']
        result = S.check(a,b,i,1,10000)
        self.assertEqual(result['comparison'], 'vacuous')
        self.assertEqual(result['result']['answer'], 'Unknown')
        self.assertEqual(result['evidence']['coverage']['premise_models'], 0)

    def test_T3_interpretation_bound_is_semantic_failure(self):
        a,b,i = fixture(); i['definitions']['k']['b'] = {'steps':1,'reason':'intentional one-node declared bound'}
        result = S.check(a,b,i,1,10000)
        self.assertEqual(result['result']['answer'], 'Refuted', result)
        self.assertEqual(result['comparison'], 'semantic-fault')
        self.assertEqual(result['evidence']['witnesses'][0]['fault'], 'semantic-evaluation-bound')

    def test_T4_preflight_and_runtime_budget_stop_are_unknown(self):
        a,b,i = fixture()
        for maximum,budget in [(1000000000000,10),(2,100),(1,180)]:
            result = S.check(a,b,i,maximum,budget)
            self.assertEqual(result['result']['answer'], 'Unknown',result)
            self.assertTrue(result['result']['unresolved_obligations'])
            self.assertNotEqual(result['comparison'],'vacuous')

    def test_missing_or_duplicate_model_refuses_coverage(self):
        a,b,i = fixture(); original = S.models
        def missing(*args):
            iterator = original(*args); next(iterator); yield from iterator
        with patch.object(S,'models',missing), self.assertRaisesRegex(ValueError,'closed-form model count'):
            S.check(a,b,i,1,100000)
        def repeated(*args):
            iterator = original(*args); first = next(iterator); yield first; yield first; yield from iterator
        with patch.object(S,'models',repeated), self.assertRaisesRegex(ValueError,'repeated model'):
            S.check(a,b,i,1,100000)

    def test_evaluation_agrees_with_existing_ladder_on_every_small_model(self):
        a,b,i = fixture(); spec = S.prepare(a,b,i); work = S.Work(100000)
        layout, count = S.plans(spec,1,100000); seen = 0
        for plan in layout:
            for domains,tables in S.models(spec,plan,work):
                shown = S.model_json(domains,tables)
                self.assertEqual(S.evaluate(spec.left,spec,domains,tables,work)[0], L.evaluate(spec.left,spec.a,shown))
                seen += 1
        self.assertEqual(seen,count)
        before = deepcopy((a,b,i)); result = S.check(a,b,i,1,100000)
        result['problem']['integer_function_values'].append(2)
        self.assertEqual((a,b,i),before)

    def test_domain_map_and_function_ranges_are_explicit(self):
        a,b,i = fixture()
        for field,value in [('integer_values',[]),('integer_values',[False,1]),('domain_map',{}),('definitions',{})]:
            wrong = deepcopy(i); wrong[field] = value
            with self.assertRaises(ValueError): S.prepare(a,b,wrong)
        c = deepcopy(b); c['domains']['U'] = c['domains'].pop('T')
        for symbol in c['symbols'].values(): symbol['args'] = ['U']
        c['formula'] = c['formula'].replace(' in T:', ' in U:')
        i['domain_map'] = {'U':'T'}
        self.assertEqual(S.check(a,c,i,1,100000)['result']['answer'],'Found')

    def test_revision_bound_tool_route(self):
        import ladder_tools
        a,b,i = fixture()
        with tempfile.TemporaryDirectory() as tmp:
            for name,value in [('left',a),('right',b)]: (Path(tmp)/(name+'.json')).write_text(json.dumps(value))
            with patch.dict('os.environ', {'ZAL_LADDER_DIR': tmp}):
                ids = {entry['id']:entry['revision'] for entry in ladder_tools.read_catalogue()['statements']}
                result = ladder_tools.same_under('project:left',ids['project:left'],'project:right',ids['project:right'],i,1,100000)
                self.assertEqual(result['result']['answer'],'Found')
                with self.assertRaisesRegex(ValueError,'Stale'):
                    ladder_tools.same_under('project:left','stale','project:right',ids['project:right'],i,1,100000)

    def test_isolated_cli_has_finite_claim_and_exit(self):
        with tempfile.TemporaryDirectory() as tmp:
            paths = [Path(tmp)/(name+'.json') for name in ('a','b','i')]
            for path,value in zip(paths,fixture()): path.write_text(json.dumps(value))
            run = subprocess.run([sys.executable,'-I','-B',str(HERE/'ladder.py'),'same-under',str(paths[0]),str(paths[1]),
                '--interpretation',str(paths[2]),'--max-domain','1','--budget-work','100000'],capture_output=True,text=True)
            self.assertEqual(run.returncode,0,run.stdout+run.stderr)
            self.assertEqual(json.loads(run.stdout)['comparison'],'same-on-models-up-to-1')
            malformed = fixture()[0]; malformed['domains'] = []
            paths[0].write_text(json.dumps(malformed))
            refused = subprocess.run(run.args,capture_output=True,text=True)
            self.assertEqual(refused.returncode,2,refused.stdout+refused.stderr)
            self.assertIn('same-under:',json.loads(refused.stdout)['reason'])
            self.assertNotIn('Traceback',refused.stderr)

if __name__=='__main__': unittest.main()
