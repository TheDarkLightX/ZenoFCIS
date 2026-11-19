"""Round-six controls using literal grammar members and whole-card receipts as oracles."""
from copy import deepcopy
import json
import os
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

import shift_check as native
import shift_family as family
import shift_joint as joint
import shift_search as fixed
import shift_value
import shift_verdict as kernel
import test_shift_adoption as fixtures
from finite_evidence import read_json
from zal_notation.core import canonical


class LiteralVerdictTests(unittest.TestCase):
    def setUp(self):
        self.f = fixtures.AdoptionTests()
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)
        self.out = self.f.root
        self.card = fixtures.SHIFTS / 'T1.json'
        self.base = self.card.parent
        self.options = dict(budget_work=100, witness_mode='first')

    def only_safe(self, run, forbidden):
        try:
            result = run()
        except ValueError:
            return
        self.assertNotEqual(result['status'], forbidden)

    def test_01_no_exclusion_certificate(self):
        # The optional C1 difference on a sound-for-no card cannot exclude its grammar.
        path = self.f.counter(strength='sound-for-no')
        a = fixed.admit(path)
        run = fixed.search_path(path, out=self.out/'positive')
        self.assertEqual(run['status'], 'Found')
        # A request for enumeration starts from pinned grammar bytes, without probes.
        self.assertTrue(hasattr(kernel, 'enumerate_grammar'), 'kernel has no literal enumeration entry')
        result = kernel.enumerate_grammar(a, self.out/'c2', kernel.Replay())
        self.assertNotEqual(result['status'], 'Refuted')
        self.assertGreater(result['designs_checked'], 0)

    def test_01_two_axis_literal_winner(self):
        path = fixtures.HERE/'examples/shift-joint/grid/request.json'
        req = read_json(path)
        req['base']['path'] = str(path.parent/req['base']['path'])
        req['values'] = {k: str(path.parent/v) for k,v in req['values'].items()}
        # One image at each axis and a constant returning menu reduce the grammar.
        # Use the registered Grid's full independent enumeration with an explicit allowance.
        req['enumeration_allowance'] = {'value': 216, 'reason': 'Two decoders times four by 27 tables.'}
        self.assertTrue(hasattr(kernel, 'enumerate_grammar'), 'missing independent enumerator')
        a = joint.admit(self.f.write('grid.json', req))
        verdict = kernel.enumerate_grammar(a, self.out/'grid', kernel.Replay())
        self.assertNotEqual(verdict['status'], 'Refuted')
        self.assertGreater(verdict['designs_checked'], 0)

    def test_02_concrete_endpoints(self):
        manifest = self.f.write('entry.json', {'schema':'zal/shift-candidates/1','candidates':[
            {'id':'entry','path':str(self.card),'budget_work':100}]})
        self.assertEqual(native.candidates(manifest, **self.options)['status'], 'Refuted')
        fn = kernel.ConcreteList.run
        def other(s, member, document, base, options, **kw):
            kw['_verified'] = native.verify_endpoints(read_json(self.base/'identity.json'), self.base)
            return fn(s, member, document, base, options, **kw)
        with patch.object(kernel.ConcreteList, 'run', other):
            self.only_safe(lambda: native.candidates(manifest, **self.options), 'Found')

    def test_03_common_compiler(self):
        req, base = self.f.complementary_stay(passing=False)
        good, _ = self.f.complementary_stay(passing=True)
        old = req['decoder']['menus']['b'][1]['expression']
        new = good['decoder']['menus']['b'][1]['expression']
        original = joint.card_document
        def change(term):
            if term == old:
                return deepcopy(new)
            if isinstance(term, dict):
                return {k:change(v) for k,v in term.items()}
            return [change(v) for v in term] if isinstance(term,list) else term
        def compiled(*args):
            card = original(*args)
            p = card['decoder']['program']
            p['expression'] = change(p['expression'])
            return card
        path = next(p for route, _, _, p in self.f.stay_routes(req, base) if route == 'whole-decoder')
        with patch.object(joint,'card_document',compiled):
            self.only_safe(lambda: joint.search_path(path,out=self.out/'lowering'), 'Found')

    def test_04_review_and_value(self):
        from extended_review import Document, inspect, REPLAY
        from test_shift_value import value_card
        identity = read_json(self.base/'identity.json')
        passing = native.check(identity, base=self.base, **self.options)
        with patch.object(native, 'check', return_value=passing):
            for source in (self.card.read_text(), json.dumps({'schema':REPLAY,'request':read_json(self.card),
                                                             'evidence_card':passing['evidence_card']})):
                with self.subTest(source=source[:15]):
                    self.only_safe(lambda:inspect(Document.parse(source,base=self.base,budget_work=100)),
                                   'pass-with-scope')
        original = Path.open
        reads = []
        def middle(p, *a, **kw):
            if p == self.card:
                reads.append(p)
                if len(reads) == 2:
                    p = self.base/'identity.json'
            return original(p,*a,**kw)
        value = value_card('T1')
        with patch.object(Path,'open',middle):
            self.only_safe(lambda:shift_value.check(value,budget_work=10000),'Found')

    def test_05_family_phase(self):
        d = fixtures.HERE/'examples/shift-families'
        fn = family.run_instance
        def incomplete(*args,**kw):
            row = fn(*args,**kw)
            row['coverage']['completed'] = False
            return row
        with patch.object(family,'run_instance',incomplete):
            try:
                result = family.check_path(d/'identity.json', development=d/'development.json',held_out=d/'held-out.json',
                           budget_work=391,machine_row_allowance=7,out=self.out/'phase',witness_mode='first')
            except ValueError:
                return
        self.assertTrue(all(r['coverage']['completed'] for r in result['development']+result['held_out']))

    def test_05_list_member(self):
        d = fixtures.HERE/'examples/shift-families'
        fn = family._check_path
        def wrong(path,**kw):
            r = fn(path,**kw)
            if path.name == 'wrong-only-at-5.json':
                r['status'] = 'Found'
            return r
        with patch.object(family,'_check_path',wrong):
            try:
                result = family.candidates(d/'candidates.json',development=d/'development.json',held_out=d/'held-out.json',
                      budget_work=391,machine_row_allowance=7,out=self.out/'members',witness_mode='first')
            except ValueError:
                return
        for item in result['candidates']:
            r = item['result']
            self.assertEqual(r['status'],kernel.design([v['verdict'] for v in r['development']+r['held_out']]))

    def test_05_selected_bindings(self):
        req,base = self.f.complementary_stay()
        p = next(p for route,_,_,p in self.f.stay_routes(req,base) if route=='branches')
        out = self.out/'selected'
        result = joint.search_path(p,out=out)
        self.assertEqual(result['status'],'Found')
        for change in ('binding','unchecked'):
            rows=deepcopy(result['replays'])
            if change=='binding':
                rows[0]['bindings']['{"C":99}']=rows[0]['bindings'].pop('{"C":1}')
            else:
                rows.append(dict(rows[0], agrees=False, card=str(out/'missing')))
            try:
                verdict,_,_=kernel.search(joint.admit(p),out,rows)
            except ValueError:
                continue
            self.assertNotEqual(verdict,'Found',change)

    def test_06_publish_pinned_receipt(self):
        req,base = self.f.complementary_stay()
        path = next(p for route,_,_,p in self.f.stay_routes(req,base) if route=='branches')
        out=self.out/'parent'
        original=family.check_family_sources
        def replace(files):
            p=out/'replays/0/development/0/evidence.json'
            p.write_bytes((out/'replays/0/held-out/0/evidence.json').read_bytes())
            return original(files)
        with patch.object(family,'check_family_sources',replace):
            self.only_safe(lambda:joint.search_path(path,out=out),'Found')
        self.assertFalse((out/'result.json').exists())

    def test_07_witness_bytes(self):
        original=native.check
        def wrong(*args,**kw):
            result=original(*args,**kw)
            result['evidence_card']['evidence']['witnesses'][0]['input']=False
            return result
        with patch.object(native,'check',wrong):
            try:
                r=native.check_path(self.card,**self.options)
            except ValueError:
                return
        self.assertEqual(canonical(r['evidence_card']['evidence']['witnesses'][0]['input']), '0')

    def test_08_list_fallback_witness(self):
        manifest=self.f.write('random.json',{'schema':'zal/shift-candidates/1','candidates':[
            {'id':'one','path':str(self.card),'budget_work':33}]})
        result=native.candidates(manifest,budget_work=33,witness_mode='random',witness_seed=1)
        witness=result['candidates'][0]['result']['evidence_card']['evidence']['counterexample']
        detail=result['evidence_card']['evidence']
        for ws in (detail['witnesses'],detail['exclusions'][0]['witnesses']):
            self.assertEqual(len(ws),1)
            self.assertEqual(canonical({k:ws[0][k] for k in witness}),canonical(witness))

    def test_09_policy(self):
        first=native.check_path(self.card,**self.options)
        for mode in ('repair','first-k-last','reasons'):
            options=dict(budget_work=100,witness_mode=mode)
            if mode=='first-k-last':
                options['witnesses']=1
            with self.subTest(mode=mode),self.assertRaises(ValueError):
                kernel.bind(first,first['candidate_sha256'],**options)
        rich=native.check_path(self.card,budget_work=100,witness_mode='reasons')
        rich['evidence_card']['evidence']['witness_policy']['implementation_sha256']='0'*64
        with self.assertRaises(ValueError):
            kernel.bind(rich,rich['candidate_sha256'],budget_work=100,witness_mode='reasons')

    def test_10_plan_bounds(self):
        req,base=self.f.complementary_stay()
        for route,_,_,p in self.f.stay_routes(req,base):
            for field,change in [('id','x'*128),('machine_row_allowance',{'value':native.MAX_MACHINE_ROWS+1,
                                                                        'reason':'First unsupported row.'})]:
                r=read_json(p)
                r[field]=change
                with self.subTest(route=route,field=field),self.assertRaises(ValueError):
                    fixed.plan_path(self.f.write(route+field+'.json',r))

    def test_11_piece_identity(self):
        grammar={'leaves':[{'text':'a','expression':['const',1]},{'text':'b','expression':['const',0]},
                           {'text':'(if g a b)','expression':['if',['const',True],['const',0],['const',1]]}],
                 'guards':[{'text':'g','expression':['const',True]}],'rules':[],'size_bound':{'nodes':4}}
        script='import json,sys,shift_search as s;print(json.dumps(s.enumerate_pieces(json.loads(sys.argv[1]),7)))'
        results=[subprocess.check_output([sys.executable,'-B','-c',script,json.dumps(grammar)],cwd=fixtures.HERE,
                 env={**os.environ,'PYTHONHASHSEED':str(seed)}) for seed in (0,11)]
        self.assertEqual(*results)
