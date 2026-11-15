"""The collections note is a proposal; current tools must refuse its syntax."""
from copy import deepcopy
from pathlib import Path
import unittest
import ladder as L
from test_ladder import small_data

class DesignBoundaryTests(unittest.TestCase):
    def test_proposed_collections_do_not_acquire_an_unchecked_meaning(self):
        ctx=L.Context.from_data(small_data())
        for text in ('sum {x in D where P(x): f(x)} = 1',
                     'forall xs in List(D): sorted(xs)',
                     'fold c in schedule with acc = xs: compare_exchange(acc, c)',
                     '[0, 1, 2] = [0, 1, 2]'):
            with self.subTest(text=text),self.assertRaises(L.Refusal):L.parse(text,'typed',ctx)
        for text in ('The total weight of selected members equals the budget.',
                     'The comparator sequence sorts every input list and preserves its values.'):
            with self.subTest(text=text),self.assertRaises(L.Refusal):L.parse(text,'plain',ctx)
        self.assertNotIn('sum',L.BIND);self.assertNotIn('fold',L.ARITH)

    def test_design_note_names_every_rung_and_does_not_claim_implementation(self):
        note=Path(L.__file__).resolve().parents[1]/'..'/'docs/zal/ladder/COLLECTIONS_DESIGN.md'
        if not note.is_file():self.skipTest('design note not yet written; baseline checks only existing parser')
        text=note.read_text()
        for name in L.RUNGS:self.assertIn('| '+name+' |',text)
        for phrase in ('PROPOSED; NOT IMPLEMENTED','weighted','comparator','parse-back','empty','overflow','finite checked on the declared domain'):
            self.assertIn(phrase,text)
