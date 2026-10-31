"""Independent adversarial review of the closed finite composition checker."""
import copy
import hashlib
import itertools
import unittest
from core import engine
from core.strict import Refusal, canonical, loads
import zal_adapter

class IndependentCoreReview(unittest.TestCase):
    def req(self, goal='membership', candidate=None, budget=32):
        e = next(e for e in zal_adapter.examples() if e['id'] == goal)
        return dict(example_id=goal, zal_source=e['zal_source'], candidate_id=candidate,max_candidates=budget)
    def test_all_declared_pipeline_outcomes_against_independent_observations(self):
        for goal in ('membership','first-original-index'):
            result=engine.run_request(self.req(goal))
            for row in result['candidates']:
                outcomes=[]
                for n in range(4):
                    for a in itertools.product((-1,0,1), repeat=n):
                        for key in (-1,0,1):
                            expected=(key in a) if goal=='membership' else (a.index(key) if key in a else -1)
                            try: actual=engine.evaluate(row['steps'],a,key)
                            except Refusal: outcomes.append('refused'); break
                            outcomes.append('equivalent' if type(actual) is type(expected) and actual==expected else 'refuted')
                            if outcomes[-1]!='equivalent': break
                        if outcomes[-1]!='equivalent': break
                    if outcomes[-1]!='equivalent': break
                self.assertEqual(row['outcome'],outcomes[-1])
                if row['outcome']=='equivalent': self.assertEqual(len(outcomes),120)
    def test_index_loss_and_safe_index_preservation(self):
        bad=engine.run_request(self.req('first-original-index','sort_values>binary_index'))
        self.assertEqual(bad['outcome'],'refuted')
        witness=bad['candidates'][0]['counterexample']
        self.assertNotEqual(witness['expected'],witness['actual'])
        good=engine.run_request(self.req('first-original-index','enumerate_items>stable_sort_pairs>binary_find_pair>project_original_index'))
        self.assertEqual(good['outcome'],'equivalent')
        self.assertEqual(good['candidates'][0]['checked_cases'],120)
    def test_asserted_sorted_fact_cannot_qualify_unsorted_behavior(self):
        req=self.req(candidate='binary_contains')
        req['zal_source']+='Fact "misleading": "request" is "RequiresSorted".\n'
        result=engine.run_request(req)
        self.assertEqual(result['outcome'],'refused')
        self.assertEqual(result['zal']['behavioral_authority'],'none')
    def test_rehashed_false_evidence_is_semantically_rejected(self):
        req=self.req('first-original-index')
        doc=engine.receipt(req,engine.run_request(req))
        forged=copy.deepcopy(doc)
        forged['result']['candidates'][2]['outcome']='equivalent'
        body={k:v for k,v in forged.items() if k!='receipt_sha256'}
        forged['receipt_sha256']=hashlib.sha256(canonical(body)).hexdigest()
        with self.assertRaisesRegex(Refusal,'semantic replay mismatch'): engine.replay(forged)
    def test_budget_not_found_is_unknown_not_refutation(self):
        r=engine.run_request(self.req(budget=1))
        self.assertEqual(r['outcome'],'unknown')
        self.assertFalse(r['counts']['search_complete'])
    def test_cancel_before_or_during_check(self):
        with self.assertRaises(engine.Cancelled): engine.run_request(self.req(),cancelled=lambda:True)
        count=0
        def cancel():
            nonlocal count
            count+=1
            return count>=12
        with self.assertRaises(engine.Cancelled): engine.run_request(self.req(),cancelled=cancel)
    def test_closed_schema_and_exact_numeric_types(self):
        for field,value in [('max_candidates',True),('max_candidates',1.0),('candidate_id',[]),('example_id',False)]:
            req=self.req();req[field]=value
            with self.assertRaises(Refusal): engine.validate_request(req)
        for raw in (b'{"a":1,"a":2}',b'{"a":NaN}',b'{"a":1.0}', b'{"a":'+b'9'*5000+b'}', b'{"a":"\\ud800"}', b'['*1000+b']'*1000):
            with self.assertRaises(Refusal): loads(raw)
    def test_complete_real_zal_replay(self):
        for goal in ('membership','first-original-index'):
            req=self.req(goal);result=engine.run_request(req)
            self.assertTrue(result['zal']['ontology_receipt']['replay']['matches_replay'])
            self.assertEqual(engine.replay(engine.receipt(req,result))['outcome'],'replayed')

if __name__=='__main__': unittest.main()
