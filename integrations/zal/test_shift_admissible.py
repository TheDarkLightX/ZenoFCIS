"""Offline QA of the invariant-defined state domain, including unreachable states."""
from copy import deepcopy
from pathlib import Path
import tempfile
import unittest

import behavior2 as B
import shift_check as judge
from test_shift_check import BUDGET, expr
from test_withdrawal_total_template import identity, ORIGINAL

MODEL = '''zal 2;
machine domain_control;
states ready;
events tick;
context flag;
var count in 0..=2 initially 0;
initial ready;
step atomic; frame control_and_variables;
default reject idle unchanged;
invariant admitted: count <= 1;
'''
# Complete declared domain: three counter values times two Boolean contexts.
DECLARED_ROWS = 3 * 2
DOMAIN_WORDS = 'admissible states: every declared invariant holds'


class AdmissibleShiftTests(unittest.TestCase):
    def setUp(self):
        self.scratch = tempfile.TemporaryDirectory()
        self.addCleanup(self.scratch.cleanup)
        self.root = Path(self.scratch.name)

    def source(self, text=MODEL, name='source.zal'):
        path = self.root/name
        path.write_text(text)
        return path

    def check(self, card, allowance=None):
        return judge.check(card, budget_work=BUDGET, witness_mode='first', machine_row_allowance=allowance)

    def test_domain_is_all_admissible_configurations_with_every_input(self):
        path = self.source()
        for allowance in (None, DECLARED_ROWS):
            with self.subTest(allowance=allowance):
                result = self.check(identity(path), allowance)
                self.assertEqual(result['status'], 'Found')
                self.assertEqual({(r['input']['variables']['count'], r['input']['context']['flag'])
                                  for r in result['rows']}, {(0,False),(0,True),(1,False),(1,True)})
                problem = result['evidence_card']['problem']
                self.assertIn(DOMAIN_WORDS, problem['assumptions'])
                self.assertEqual({k: problem['domains'][k] for k in
                                  ('declared_configurations','admissible_configurations','reachable_configurations')},
                                 dict(declared_configurations=3, admissible_configurations=2, reachable_configurations=1))
                target = result['evidence_card']['shift_obligations']['target_relation']
                self.assertEqual(target['domains'], problem['domains'])

    def test_model_relation_identity_binds_the_shift_domain_checker(self):
        result=self.check(identity(self.source()))
        card=result['evidence_card']
        self.assertEqual(card['problem']['semantics_version'],judge.identity())
        self.assertEqual(card['shift_obligations']['target_relation']['semantics_version'],judge.identity())

    def test_inadmissible_only_error_is_found(self):
        card = identity(self.source())
        card['decoder'] = {'interface': "g: D x Y' -> Y", 'program': expr(
            ['if', ['eq', ['get',['get',['var','x'],['const','variables']],['const','count']],['const',2]],
             ['const',None], ['var','z']])}
        card['semantic_bound'] = {'steps': 10, 'reason':'QA: the loop-free conditional has ten AST terms.'}
        self.assertEqual(self.check(card)['status'], 'Found')

    def test_admissible_unreachable_error_is_refuted(self):
        card = identity(self.source())
        card['decoder'] = {'interface': "g: D x Y' -> Y", 'program': expr(
            ['if', ['eq', ['get',['get',['var','x'],['const','variables']],['const','count']],['const',1]],
             ['const',None], ['var','z']])}
        card['semantic_bound'] = {'steps':10,'reason':'QA: ten AST terms, with no iteration.'}
        result = self.check(card)
        self.assertEqual(result['status'], 'Refuted')
        self.assertEqual(result['failures'][0]['input']['variables']['count'], 1)

    def test_reachable_invariant_failure_refuses_both_endpoints_by_name(self):
        good = identity(self.source())
        bad = identity(self.source(MODEL.replace('initially 0','initially 2'), 'bad.zal'))['source']
        self.assertEqual(B.check(B.parse((self.root/'bad.zal').read_text()))['obligation'], 'invariant')
        for side in ('source','target'):
            with self.subTest(side=side):
                card = deepcopy(good); card[side] = bad
                with self.assertRaisesRegex(ValueError, side + ': reachable-invariants.*admitted'):
                    self.check(card)

    def test_encoded_input_must_be_an_admissible_target_state(self):
        card = identity(self.source())
        card['target'] = identity(self.source(MODEL.replace('count <= 1','count == 0'), 'target.zal'))['source']
        result = self.check(card)
        self.assertEqual(result['status'], 'Refuted')
        witness = result['failures'][0]
        self.assertEqual(witness['obligation'], 'encoder')
        self.assertEqual(witness['reason'], 'encoder-output-outside-admissible-target-domain')
        self.assertEqual(witness['input']['variables']['count'], 1)
        self.assertEqual(witness['encoded'], witness['input'])

    def test_target_invariant_preservation_must_pass_its_own_check(self):
        card = identity(self.source())
        bad = MODEL + 'rule escape: ready + tick [count == 1] -> accept ready, count = 2;\n'
        path = self.source(bad, 'target.zal')
        self.assertEqual(B.check(B.parse(bad))['obligation'], 'invariant-preservation')
        card['target'] = identity(path)['source']
        with self.assertRaisesRegex(ValueError, 'target: invariant-preservation.*admitted'):
            self.check(card)

    def test_reachable_successor_invariant_failure_refuses(self):
        bad = MODEL + 'rule escape: ready + tick [count == 0] -> accept ready, count = 2;\n'
        with self.assertRaisesRegex(ValueError, 'source: reachable-invariants.*admitted'):
            self.check(identity(self.source(bad)))

    def test_profile_one_also_uses_invariants(self):
        text = '''zal 1;
machine labels;
states ready, unused;
events tick;
context none;
initial ready;
step atomic; frame control_only;
default reject idle unchanged;
invariant admitted: state == ready;
'''
        result = self.check(identity(self.source(text)))
        self.assertEqual(result['status'], 'Found')
        self.assertEqual([r['input']['state'] for r in result['rows']], ['ready'])

    def test_profile_one_target_passes_its_own_raw_commit_invariant_check(self):
        from behavior import check, parse
        text = '''zal 1;
machine labels;
states ready, unused;
events tick;
context none;
initial ready;
step atomic; frame control_only;
default reject idle unchanged;
invariant admitted: state == ready;
'''
        bad = text + 'rule invalid_commit: unused + tick [true] -> accept unused;\n'
        self.assertEqual(check(parse(bad))['obligation'], 'invariant-preservation')
        good_card = identity(self.source(text))
        bad_ref = identity(self.source(bad, 'bad-target.zal'))['source']
        card = deepcopy(good_card); card['target'] = bad_ref
        with self.assertRaisesRegex(ValueError, 'target: invariant-preservation.*admitted'):
            self.check(card)
        # The source's precondition is specifically reachable invariants.
        card = deepcopy(good_card); card['source'] = bad_ref
        self.assertEqual(self.check(card)['status'], 'Found')

    def test_original_withdrawal_traps_only_outside_domain_do_not_refuse(self):
        path = self.source(B.parse_template(ORIGINAL.read_text()).instantiate({'C':2}).render())
        result = self.check(identity(path))
        self.assertEqual(result['status'], 'Found')
        self.assertEqual(result['evidence_card']['problem']['domains']['admissible_configurations'], 43)

    def test_trap_at_admissible_unreachable_state_refuses(self):
        text = MODEL + 'rule broken: ready + tick [count == 1] -> accept ready, count -= 2;\n'
        with self.assertRaisesRegex(ValueError, 'model decision fault'):
            self.check(identity(self.source(text)))

if __name__ == '__main__':
    unittest.main()
