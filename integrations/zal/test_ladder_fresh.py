"""Generated binders must read as variables even beside declared functions."""
from copy import deepcopy
import json
from pathlib import Path
import unittest
import ladder as L

BASE=json.loads(Path(__file__).with_name('test_ladder_aliases.json').read_text())['context']

class FreshTests(unittest.TestCase):
    def context(self):
        data=deepcopy(BASE)
        for name in ('w','w1','v','v1','_implicit0'):
            data['symbols'][name]={'kind':'function','arity':1,'args':['D'],'noun':'weight '+name,'state':False}
        data['definitions'].append({'name':'w2','params':[{'name':'a','domain':'D'}],'body':'1','noun':'constant weight'})
        data['domains']['w3']={'member':'cell','plural':'cells','noun':'cells'}
        return L.Context.from_data(data)

    def test_exists_exactly_one_expansion_avoids_every_declared_symbol(self):
        ctx=self.context();tree=L.parse('exists1 x in D: Car(x)','typed',ctx);expanded=L.expand(tree,ctx)
        self.assertEqual(expanded[3][2][1],'w4')
        generated=expanded[3][2][1]
        self.assertNotIn(generated,L.declared_names(ctx))
        self.assertEqual(L.normal(tree,ctx),L.normal(expanded,ctx))
        for rung in L.RUNGS:
            text=L.render(expanded,rung,ctx)
            self.assertIn('w4',text)
            parsed=L.parse(text,rung,ctx)
            self.assertEqual(L.normal(parsed,ctx),L.normal(tree,ctx),(rung,text))
        for original_fixture in BASE['fixtures']:
            fixture=deepcopy(original_fixture);fixture['domains']['w3']=[]
            self.assertEqual(L.evaluate(tree,ctx,fixture),L.evaluate(expanded,ctx,fixture))

    def test_implicit_binder_avoids_unused_declared_names(self):
        ctx=self.context()
        tree=('forall','@implicit','D',('call','Car',False,(('var','@implicit'),)))
        named=L.name_implicit(tree,ctx)
        self.assertEqual(named[1],'v2')
        self.assertEqual(L.free(named),set());self.assertNotIn(named[1],L.declared_names(ctx))

    def test_capture_renaming_avoids_reserved_names_and_used_call_symbols(self):
        ctx=self.context();tree=('forall','x','D',('=',('var','x'),('var','z')))
        renamed=L.substitute(tree,{'z':('var','x')},L.declared_names(ctx)|{'x1'})
        self.assertEqual(renamed[1],'x2');self.assertEqual(L.free(renamed),{'x'})
        self.assertIn('Car',L.names_in(('call','Car',False,(('var','x'),))))
        unique=L.parse('exists1 x in D: Has(x, x)','typed',ctx)
        original=L.normal(unique,ctx)
        more=deepcopy(BASE);more['symbols']['w']={'kind':'function','arity':1,'args':['D'],'noun':'weight','state':False}
        self.assertEqual(L.normal(unique,L.Context.from_data(more)),original)
