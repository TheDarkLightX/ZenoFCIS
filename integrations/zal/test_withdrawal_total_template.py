"""Offline QA: the supplied total withdrawal template differs only outside reachable states."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import behavior2 as B
from test_domain_caps import OLD_TUPLES
import shift_check as judge
from test_shift_check import expr
from test_withdrawal_template import TEMPLATE as ORIGINAL, limits
from finite_evidence import sha

HERE = Path(__file__).resolve().parent
TEMPLATE = HERE/'examples/templates/withdrawal-pause-total.zal'
SOURCE_SHA256 = '2011ae3e6560e9486ca91255ea1e3bd8d2f80304640e4d52b3fa43d9db69cf8a'
# Development: lower endpoint and original. Held out: lead controls and parser maximum.
DEVELOPMENT = (1, 2)
HELD_OUT = (3, 4, 21)
CHECK_VALUES = DEVELOPMENT + HELD_OUT
# Endpoint refusal is pre-verification; this budget cannot authorize a fault.
QA_BUDGET = 1_000_000


def identity(path):
    reference = {'kind':'zal-model','path':str(path),'sha256':sha(path.read_bytes()),
                 'accepting_output':{'program':expr(['const',True]),'semantic_bound':{'steps':1,'reason':'QA: one constant term'}}}
    return {'schema':judge.PROFILE,'source':reference,'target':reference,
            'encoder':expr(['var','x']),'decoder':{'interface':"g: Y' -> Y",'program':expr(['var','z'])},
            'strength':'exact','required':['nonvacuity'],'semantic_bound':{'steps':1,'reason':'QA: each identity map visits one term'}}


class TotalWithdrawalTests(unittest.TestCase):
    def template(self):
        self.assertTrue(TEMPLATE.is_file(), 'the supplied guarded template must be shipped')
        self.assertEqual(hashlib.sha256(TEMPLATE.read_bytes()).hexdigest(), SOURCE_SHA256)
        return B.parse_template(TEMPLATE.read_text())

    def test_supplied_bytes_and_both_surfaces(self):
        template=self.template()
        for english in (False,True):
            self.assertEqual(B.parse_template(template.render(english),'english' if english else 'symbolic'),template)

    def test_check_and_every_cli_diff_witness_at_all_declared_values(self):
        template=self.template();original=B.parse_template(ORIGINAL.read_text())
        with tempfile.TemporaryDirectory() as tmp:
            for c in CHECK_VALUES:
                with self.subTest(C=c):
                    model=template.instantiate({'C':c})
                    checked=B.check(model,'offline QA')
                    self.assertEqual(checked['status'],'pass-with-scope')
                    self.assertEqual(checked['checks']['reachable_invariants'],'pass-with-scope')
                    self.assertIn('reserve_covered',dict(model.invariants))
                    before=Path(tmp)/f'before-{c}.zal';after=Path(tmp)/f'after-{c}.zal'
                    before.write_text(original.instantiate({'C':c}).render());after.write_text(model.render())
                    result=subprocess.run([sys.executable,'-B',str(HERE/'run.py'),'diff',str(before),str(after)],capture_output=True,text=True)
                    self.assertEqual(result.returncode,1,result.stderr)
                    packet=json.loads(result.stdout)
                    self.assertEqual(packet['comparison'],'different')
                    self.assertTrue(packet['domain_same'])
                    self.assertTrue(packet['witnesses'])
                    for witness in packet['witnesses']:
                        self.assertGreater(witness['variables']['reserved'],witness['variables']['balance'])

    def test_actual_parser_maximum_on_both_sides(self):
        template=self.template();fixed,fresh,_,maximum=limits(template)
        self.assertEqual(maximum,max(HELD_OUT))
        self.assertEqual(maximum,OLD_TUPLES//(fixed*fresh)-1)
        template.instantiate({'C':maximum})
        with B.domain_caps(tuples=OLD_TUPLES), self.assertRaisesRegex(B.Refusal,'input tuples'):
            template.instantiate({'C':maximum+1})
        self.assertIsInstance(template.instantiate({'C':maximum+1}), B.Machine)

    def test_original_endpoint_uses_the_admissible_domain(self):
        template=B.parse_template(ORIGINAL.read_text())
        with tempfile.TemporaryDirectory() as tmp:
            # These are every lead probe value that fits the historical endpoint allowance.
            for c in (1,2,3,4):
                with self.subTest(C=c):
                    path=Path(tmp)/f'original-{c}.zal';path.write_text(template.instantiate({'C':c}).render())
                    result=judge.check(identity(path),budget_work=QA_BUDGET)
                    self.assertEqual(result['status'],'Found')
                    # From the four invariants: idle has 5(C+1) states;
                    # waiting has 7(C+1)+7, including must-serve at pause zero.
                    admitted=12*c+19
                    self.assertEqual(result['evidence_card']['problem']['domains']['admissible_configurations'],admitted)

if __name__=='__main__':unittest.main()
