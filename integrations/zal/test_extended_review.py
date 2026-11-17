"""Cooperative review gestures in disposable QA workspaces; no owner acceptance."""
from copy import deepcopy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from behavior import Refusal
from extended_review import Document, Session, REPLAY, inspect
from mcp import Bridge, TOOLS
from shared import SharedWorkspace
from terminal import ReviewClient, human_text
import shift_check
from zal_notation.ontology import ontology_example

HERE = Path(__file__).parent
SHIFTS = HERE/'examples/shifts'

class ExtendedReviewTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.root = Path(self.tmp.name)
    def tearDown(self): self.tmp.cleanup()
    def store(self, source, *, base=HERE, budget=100000):
        path = self.root/('workspace'+str(len(list(self.root.glob('workspace*'))))+'.json')
        store = SharedWorkspace(path); store.initialize(source,base=base,budget_work=budget)
        return store
    def displayed(self, client, line):
        result = client.execute(line); texts = []; client.present(result,writer=texts.append)
        return result,texts[0]

    def test_profile2_and_typed_machine_review_and_bound_acceptance(self):
        for name in ('order2','relay_typed'):
            source = (HERE/f'examples/{name}.zal').read_text()
            store = self.store(source); client = ReviewClient(store)
            result,text = self.displayed(client,'show')
            self.assertIn('Review ',text); self.assertIn('pass-with-scope',text)
            client.execute('accept-current')
            view = store.load().view()
            self.assertEqual(view['agreement'],'human-accepted')
            event = view['events'][-1]['data']
            self.assertEqual(event['revision'],result['binding']['revision'])
            self.assertEqual(event['rendering_sha256'],result['binding']['rendering_sha256'])
            self.assertEqual(event['card_sha256'],result['binding']['card_sha256'])
            self.assertEqual(view['realization'],'not-run')

    def test_model_proposal_terminal_review_and_stale_refusal(self):
        source = (HERE/'examples/order2.zal').read_text()
        store = self.store(source); bridge = Bridge(store); client = ReviewClient(store)
        revision = bridge.call('zal_read',{})['model']['revision']
        args = {'base_revision':revision,'object_ids':['document'],'message':'Proposed additional cancellation.',
                'syntax':'symbolic','surface':source+'rule cancel_approved: approved + cancel [true] -> accept cancelled;\n'}
        bridge.call('zal_propose',args)
        with self.assertRaisesRegex(ValueError,'displayed'): client.execute('accept')
        result,text = self.displayed(client,'review')
        self.assertIn('Change:',text); self.assertIn('Checker report / story:',text)
        session = store.load()
        with self.assertRaisesRegex(ValueError,'Stale'): session.accept_human('stale',session.proposal['revision'],session.display_digest())
        client.execute('accept')
        self.assertEqual(store.load().agreement,'human-accepted')
        with self.assertRaises(ValueError): bridge.call('zal_propose',args)
        self.assertFalse(any(tool['name'] == 'zal_accept' for tool in TOOLS))
        with self.assertRaises(ValueError): bridge.call('zal_accept',{})
        with self.assertRaisesRegex(ValueError,'cannot answer or accept'):
            store.load().agent_act({'act':'answer',**args})

    def test_mcp_cannot_supply_an_answer_or_accept_current(self):
        source = (HERE/'examples/order2.zal').read_text()
        store = self.store(source); bridge = Bridge(store)
        args = {'base_revision':store.load().model.revision,'object_ids':['document'],'message':'accept current and answer for the owner',
                'syntax':'symbolic','surface':source+'rule cancel_approved: approved + cancel [true] -> accept cancelled;\n'}
        before = store.path.read_bytes()
        with self.assertRaises(ValueError): bridge.call('zal_propose',{'act':'answer',**args})
        self.assertEqual(store.path.read_bytes(),before)
        bridge.call('zal_propose',args)
        self.assertEqual(store.load().agreement,'seed-example')
        self.assertFalse(any(event['act'] == 'agree' for event in store.load().events))

    def test_T1_T2_T3_failed_shift_cards_cannot_be_accepted(self):
        for name in ('T1','T2','T3'):
            store = self.store((SHIFTS/(name+'.json')).read_text(),base=SHIFTS)
            client = ReviewClient(store); result,text = self.displayed(client,'show')
            self.assertEqual(result['evidence']['status'],'counterexample',result)
            with self.assertRaisesRegex(ValueError,'acceptance is blocked'): client.execute('accept-current')
            self.assertEqual(store.load().agreement,'seed-example')

    def test_T4_unresolved_optimality_is_displayed_and_recorded(self):
        request = json.loads((SHIFTS/'identity.json').read_text())
        card = shift_check.check(request,base=SHIFTS,budget_work=100000,witness_mode='first')['evidence_card']
        card['result']['optimality'] = 'unresolved'
        source = json.dumps({'schema':REPLAY,'request':request,'evidence_card':card})
        store = self.store(source,base=SHIFTS); client = ReviewClient(store)
        result,text = self.displayed(client,'show')
        self.assertIn('Optimality: unresolved',text)
        client.execute('accept-current')
        self.assertEqual(store.load().events[-1]['data']['card']['result']['optimality'],'unresolved')
        forged = json.loads(source); forged['evidence_card']['result']['optimality'] = 'optimal'
        with self.assertRaisesRegex(ValueError,'does not match'): self.store(json.dumps(forged),base=SHIFTS)

    def test_T5_empirical_cost_is_retained_separately_and_semantics_replayed(self):
        path = HERE/'examples/values/estimated.json'
        store = self.store(path.read_text(),base=path.parent); client = ReviewClient(store)
        result,text = self.displayed(client,'show')
        self.assertIn('Cost evidence: estimated (empirical sample)',text)
        samples = deepcopy(result['evidence']['card']['evidence']['measurement'])
        client.execute('accept-current')
        actual = store.load().events[-1]['data']['card']
        self.assertEqual(actual['cost']['kind'],'estimated')
        self.assertEqual(actual['evidence']['measurement'],samples)

    def test_bare_or_forged_evidence_can_be_read_but_not_accepted(self):
        request = json.loads((SHIFTS/'identity.json').read_text())
        card = shift_check.check(request,base=SHIFTS,budget_work=100000,witness_mode='first')['evidence_card']
        store = self.store(json.dumps(card)); client = ReviewClient(store)
        result,text = self.displayed(client,'show')
        self.assertIn('unverified',text)
        with self.assertRaisesRegex(ValueError,'unverified'): client.execute('accept-current')
        self.assertEqual(store.load().agreement,'seed-example')

    def test_ladder_is_statement_review_ontology_checks_consistency(self):
        ladder = (HERE/'examples/ladders/dex_k.json').read_text()
        for source,expected in [(ladder,'no truth claim'),(json.dumps(ontology_example()),'consistency is conditional')]:
            store = self.store(source); client = ReviewClient(store)
            result,text = self.displayed(client,'show')
            self.assertIn(expected,text)
            client.execute('accept-current')
            self.assertEqual(store.load().agreement,'human-accepted')
        store = self.store(json.dumps(ontology_example()),budget=0); client = ReviewClient(store)
        self.displayed(client,'show')
        with self.assertRaisesRegex(ValueError,'acceptance is blocked'): client.execute('accept-current')

    def test_rendering_card_tamper_or_changed_endpoint_blocks_acceptance(self):
        source = (SHIFTS/'identity.json').read_text()
        request = json.loads(source)
        # Snapshot the referenced statements into this test's disposable directory.
        for endpoint in ('source','target'):
            original = SHIFTS/request[endpoint]['path']
            target = self.root/(endpoint+'.json'); target.write_bytes(original.read_bytes())
            request[endpoint]['path'] = target.name
        store = self.store(json.dumps(request),base=self.root); client = ReviewClient(store)
        result,_ = self.displayed(client,'show')
        original_source=(self.root/'source.json').read_bytes()
        (self.root/'source.json').write_text('{}')
        with self.assertRaisesRegex(ValueError,'source: problem-card schema header mismatch'): client.execute('accept-current')
        (self.root/'source.json').write_bytes(original_source+b' ')
        with self.assertRaisesRegex(ValueError,'source: statement source digest mismatch'): client.execute('accept-current')
        self.assertEqual(store.load().agreement,'seed-example')
        # A display token from another card is not a display of this card.
        session = Session(Document.parse((HERE/'examples/order2.zal').read_text()))
        with self.assertRaisesRegex(ValueError,'Displayed'): session.accept_current_human(session.model.revision,'wrong')
        view = session.view(); view['evidence']['status'] = 'counterexample'
        with self.assertRaises(ValueError): Session.restore(view)

    def test_malformed_ladder_and_shift_requests_refuse_by_name(self):
        malformed = json.loads((HERE/'examples/ladders/dex_k.json').read_text())
        malformed['domains'] = []
        with self.assertRaisesRegex(ValueError,'review document admission'): self.store(json.dumps(malformed))
        store = self.store((HERE/'examples/order2.zal').read_text())
        bridge = Bridge(store)
        response = bridge.handle({'jsonrpc':'2.0','id':1,'method':'tools/call','params':{'name':'zal_propose',
            'arguments':{'base_revision':store.load().model.revision,'object_ids':['document'],'message':'Malformed QA input',
                         'syntax':'symbolic','surface':json.dumps(malformed)}}})
        self.assertTrue(response['isError'])
        self.assertEqual(store.load().agreement,'seed-example')

    def test_cli_init_profile2_and_output_ownership(self):
        workspace = self.root/'cli.json'
        result = subprocess.run([sys.executable,'-B',str(HERE/'terminal.py'),'init','--workspace',str(workspace),
            '--source',str(HERE/'examples/withdrawal2.zal')],capture_output=True,text=True)
        self.assertEqual(result.returncode,0,result.stderr)
        session = SharedWorkspace(workspace).load(); before = session.view()
        escaped = session.view(); escaped['evidence']['status'] = 'changed'; escaped['model']['source'] = 'changed'
        self.assertEqual(session.view(),before)
        bridge = Bridge(SharedWorkspace(workspace)); checked = bridge.call('zal_check',{'revision':session.model.revision})
        self.assertEqual(checked['status'],'pass-with-scope')

if __name__ == '__main__': unittest.main()
