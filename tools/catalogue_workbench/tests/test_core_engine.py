import copy
import hashlib
import unittest
from unittest.mock import patch
from core import engine
from core.strict import Refusal, canonical, loads
import zal_adapter

class CoreTests(unittest.TestCase):
    def request(self,goal='first-original-index',candidate=None,budget=32):
        example=next(x for x in zal_adapter.examples() if x['id']==goal)
        return dict(example_id=goal,zal_source=example['zal_source'],candidate_id=candidate,max_candidates=budget)
    def test_domain_and_grammar(self):
        self.assertEqual(len(list(engine.cases())),120)
        self.assertEqual(len(engine.plans('membership')),4)
        self.assertEqual(len(engine.plans('first-original-index')),7)
        self.assertTrue(all(len(p)<=4 and len(set(p))==len(p) for p in engine.plans('first-original-index')))
    def test_index_composition(self):
        result=engine.run_request(self.request())
        outcomes={c['id']:c for c in result['candidates']}
        correct=outcomes['enumerate_items>stable_sort_pairs>binary_find_pair>project_original_index']
        self.assertEqual(correct['outcome'],'equivalent')
        self.assertEqual(correct['checked_cases'],120)
        for name in ('sort_values>binary_index','sort_values>enumerate_items>binary_find_pair>project_original_index'):
            item=outcomes[name]
            self.assertEqual(item['outcome'],'refuted')
            self.assertNotEqual(item['counterexample']['expected'],item['counterexample']['actual'])
        self.assertEqual(outcomes['binary_index']['outcome'],'refused')
    def test_membership_composition(self):
        result=engine.run_request(self.request('membership','sort_values>binary_contains'))
        self.assertEqual(result['candidates'][0]['checked_cases'],120)
        self.assertEqual(result['outcome'],'equivalent')
    def test_budget_and_cancel(self):
        self.assertEqual(engine.run_request(self.request(budget=1))['outcome'],'unknown')
        with self.assertRaises(engine.Cancelled): engine.run_request(self.request(),lambda:True)
    def test_replay_forged_result_even_rehashed(self):
        request=self.request()
        receipt=engine.receipt(request,engine.run_request(request))
        self.assertEqual(engine.replay(receipt)['outcome'],'replayed')
        receipt['result']['candidates'][2]['outcome']='equivalent'
        receipt['receipt_sha256']=hashlib.sha256(canonical({k:v for k,v in receipt.items() if k!='receipt_sha256'})).hexdigest()
        with self.assertRaises(Refusal): engine.replay(receipt)
    def test_replay_source_binding(self):
        request=self.request()
        receipt=engine.receipt(request,engine.run_request(request))
        receipt['source_identity']['core_files_sha256']['engine.py']='0'*64
        receipt['receipt_sha256']=hashlib.sha256(canonical({k:v for k,v in receipt.items() if k!='receipt_sha256'})).hexdigest()
        with self.assertRaises(Refusal): engine.replay(receipt)
        with patch.object(engine,'_file_pins',return_value={}):
            with self.assertRaises(Refusal): engine.source_identity()
    def test_zal_mismatch_not_behavioral_authority(self):
        request=self.request()
        request['example_id']='membership'
        self.assertEqual(engine.run_request(request)['outcome'],'refused')
    def test_schema(self):
        for budget in (True,False,0,33,1.0,'1'):
            with self.assertRaises(Refusal): engine.validate_request(self.request(budget=budget))
        request=self.request();request['candidate_id']='exec:evil'
        with self.assertRaises(Refusal): engine.validate_request(request)
    def test_strict_json(self):
        for raw in (b'{"a":1,"a":2}',b'NaN',b'1.2',b'9'*4000,b'['*50+b'0'+b']'*50,b'{"x":"\\ud800"}'):
            with self.assertRaises(Refusal): loads(raw)
    def test_catalogue(self):
        entries=engine.catalogue()
        self.assertEqual(len(entries),24)
        self.assertTrue(all(not x['executable_in_prototype'] for x in entries))
        self.assertTrue(all(x['requires_status']=='not-normalized' for x in entries if not x['requires']))

if __name__=='__main__': unittest.main()
