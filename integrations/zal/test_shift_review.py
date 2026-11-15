"""Regression checks for the independently reproduced shift review findings."""
from copy import deepcopy
import json
from pathlib import Path
import tempfile
import unittest

import shift_check as judge
from finite_evidence import read_json, sha
from test_shift_check import FIXTURES, BUDGET, expr, problem

REPROS = Path(__file__).parent / 'examples/shifts/review'


class DecoderReview(unittest.TestCase):
    def test_declared_decoder_is_checked_at_every_strength(self):
        for strength in judge.STRENGTH:
            for term, reason in ((['add', ['var', 'z'], ['const', 0]], 'semantic-bound-exceeded'),
                                 (['const', 9], 'decoder-output-outside-source-universe')):
                with self.subTest(strength=strength, reason=reason):
                    card = read_json(FIXTURES / 'identity.json')
                    card.update(strength=strength, required=[])
                    card['semantic_bound']['steps'] = 2
                    card['decoder']['program'] = expr(term)
                    result = judge.check(card, base=FIXTURES, budget_work=BUDGET)
                    self.assertEqual(result['status'], 'Refuted')
                    self.assertEqual(result['failures'][0]['obligation'], 'decoder')
                    self.assertEqual(result['failures'][0]['reason'], reason)
                    self.assertGreater(result['checked_parts']['decoder']['attempted_answers'], 0)

    def test_c2_repro_and_no_decoder_control(self):
        card = read_json(REPROS / 'c2_broken_decoder.json')
        result = judge.check(card, base=REPROS, budget_work=BUDGET)
        self.assertEqual(result['status'], 'Refuted')
        self.assertEqual(result['failures'][0]['obligation'], 'decoder')
        del card['decoder']
        result = judge.check(card, base=REPROS, budget_work=BUDGET)
        self.assertEqual(result['status'], 'Found')
        self.assertEqual(result['checked_parts']['decoder'],
                         {'declared': False, 'status': 'no decoder was declared', 'attempted_answers': 0})
        self.assertEqual(result['evidence_card']['shift_obligations']['decoder'], {'declared': False})

    def test_C1_requires_decoder_and_C2_does_not_claim_sound_decoding(self):
        card = read_json(FIXTURES / 'T1.json')
        del card['decoder']
        with self.assertRaisesRegex(ValueError, 'C1 requires a decoder'):
            judge.check(card, base=FIXTURES, budget_work=BUDGET)
        card.update(strength='sound-for-no', required=['C2'])
        result = judge.check(card, base=FIXTURES, budget_work=BUDGET)
        self.assertEqual(result['status'], 'Found')
        self.assertEqual(result['checked_parts']['obligations'], ['C2'])
        self.assertFalse(result['evidence_card']['shift_obligations']['total_transfer'])

    def test_decoder_checks_all_target_answers_even_without_C1(self):
        card = read_json(FIXTURES / 'T1.json')
        card.update(strength='sound-for-no', required=['C2'])
        result = judge.check(card, base=FIXTURES, budget_work=BUDGET)
        self.assertEqual(result['status'], 'Found')
        self.assertEqual(result['checked_parts']['decoder']['attempted_answers'], 4)
        self.assertEqual([d['target_answer'] for d in result['rows'][0]['decodings']], [0, 1])
