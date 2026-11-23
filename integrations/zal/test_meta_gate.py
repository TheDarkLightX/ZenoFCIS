"""The Python gate against the Lean-computed decision tables, and its planted defects.

`proofs/meta-kernel/gate-table.json` is printed by the Lean definitions that the exactness theorems
are about (`tools/check_meta_kernel_proofs.py` regenerates and compares it). The differential here
covers every well-formed move: 7 * 4 * 2 * 4 * 4 * 2 * 3 * 2 * 3 = 32,256.
"""
import itertools
import json
from pathlib import Path
import unittest

import meta_gate

TABLE = json.loads((Path(__file__).resolve().parents[2] / 'proofs' / 'meta-kernel' /
                    'gate-table.json').read_text())
ORDER = ('question', 'certificate', 'shape', 'evidence', 'claim', 'bridge', 'scope', 'polarity',
         'transport')
BRIDGE_WORDS = {'no-bridge': False, 'bridge': True}
GOOD = {'question': 'one-optimum', 'certificate': 'weak', 'shape': 'set-level', 'evidence': 'exact',
        'claim': 'exact', 'bridge': False, 'scope': 'same', 'polarity': 'positive', 'transport': 'none'}


def moves():
    axes = (TABLE['questions'], TABLE['certificates'], TABLE['shapes'], TABLE['labels'], TABLE['labels'],
            [BRIDGE_WORDS[word] for word in TABLE['bridges']], TABLE['scopes'], TABLE['polarities'],
            TABLE['transports'])
    for values in itertools.product(*axes):
        yield dict(zip(ORDER, values))


class Differential(unittest.TestCase):
    def test_the_vocabulary_is_the_lean_vocabulary_in_the_same_order(self):
        self.assertEqual(list(meta_gate.QUESTIONS), TABLE['questions'])
        self.assertEqual(list(meta_gate.CERTIFICATES), TABLE['certificates'])
        self.assertEqual(list(meta_gate.SHAPES), TABLE['shapes'])
        self.assertEqual(list(meta_gate.LABELS), TABLE['labels'])
        self.assertEqual(list(meta_gate.SCOPES), TABLE['scopes'])
        self.assertEqual(list(meta_gate.POLARITIES), TABLE['polarities'])
        self.assertEqual(list(meta_gate.TRANSPORTS), TABLE['transports'])
        self.assertEqual(tuple(meta_gate.FIELDS), ORDER)

    def test_every_move_gets_the_lean_verdict(self):
        expected = TABLE['moves']
        names = TABLE['verdict_codes']
        count = 0
        for move, code in zip(moves(), expected, strict=True):
            self.assertEqual(meta_gate.gate(move), names[code], move)
            count += 1
        self.assertEqual(count, 32256)
        self.assertEqual(expected.count('A'), 496)

    def test_each_rule_table_equals_the_lean_table(self):
        q, c, s, l = (TABLE[k] for k in ('questions', 'certificates', 'shapes', 'labels'))
        kinds = ''.join('1' if meta_gate.certificate_serves(*row) else '0'
                        for row in itertools.product(q, c, s))
        self.assertEqual(kinds, TABLE['kinds'])
        label = ''.join('1' if meta_gate.label_carries(*row) else '0'
                        for row in itertools.product(l, l, (False, True)))
        self.assertEqual(label, TABLE['label_rule'])
        scope = ''.join('1' if meta_gate.scope_carries(row) else '0' for row in TABLE['scopes'])
        self.assertEqual(scope, TABLE['scope_rule'])
        transport = ''.join('1' if meta_gate.transport_carries(*row) else '0'
                            for row in itertools.product(q, TABLE['polarities'], TABLE['transports']))
        self.assertEqual(transport, TABLE['transport_rule'])


class NamedCases(unittest.TestCase):
    def test_a_weak_certificate_for_all_ties_is_refused(self):
        move = {**GOOD, 'question': 'all-ties'}
        self.assertEqual(meta_gate.gate(move), 'certificate-does-not-serve-question')
        with self.assertRaises(meta_gate.MetaMoveRefused) as refused:
            meta_gate.require(move)
        self.assertEqual(refused.exception.rule, 'certificate-does-not-serve-question')

    def test_a_strict_certificate_serves_all_ties_and_one_optimum(self):
        for question in ('all-ties', 'one-optimum'):
            self.assertEqual(meta_gate.gate({**GOOD, 'question': question, 'certificate': 'strict'}), 'admitted')

    def test_count_and_identity_need_a_literal_filter_or_an_exact_replay(self):
        for question in ('count', 'witness-identity', 'ordered-minimizers'):
            base = {**GOOD, 'question': question}
            self.assertEqual(meta_gate.gate({**base, 'certificate': 'strict'}),
                             'certificate-does-not-serve-question')
            self.assertEqual(meta_gate.gate({**base, 'certificate': 'strict', 'shape': 'literal-filter'}),
                             'admitted')
            self.assertEqual(meta_gate.gate({**base, 'certificate': 'full-enumeration'}),
                             'certificate-does-not-serve-question')
            self.assertEqual(meta_gate.gate({**base, 'certificate': 'exact-replay'}), 'admitted')

    def test_a_bound_is_not_an_answer_and_never_becomes_exact(self):
        bounded = {**GOOD, 'evidence': 'bounded', 'claim': 'bounded', 'bridge': True}
        self.assertEqual(meta_gate.gate(bounded), 'claim-is-not-an-answer')
        self.assertEqual(meta_gate.gate({**bounded, 'question': 'bound'}), 'admitted')
        self.assertEqual(meta_gate.gate({**bounded, 'question': 'bound', 'bridge': False}), 'label-refused')
        self.assertEqual(meta_gate.gate({**GOOD, 'evidence': 'bounded'}), 'label-refused')

    def test_unknown_is_not_evidence(self):
        self.assertEqual(meta_gate.gate({**GOOD, 'evidence': 'unchecked', 'claim': 'unchecked', 'bridge': True}),
                         'unchecked-evidence')

    def test_a_changed_scope_needs_a_new_check(self):
        self.assertEqual(meta_gate.gate({**GOOD, 'scope': 'changed'}), 'scope-changed')
        self.assertEqual(meta_gate.gate({**GOOD, 'scope': 'revalidated'}), 'admitted')

    def test_a_one_way_transport_carries_a_witness_and_not_an_absence(self):
        base = {**GOOD, 'question': 'existence', 'transport': 'one-way'}
        self.assertEqual(meta_gate.gate(base), 'admitted')
        self.assertEqual(meta_gate.gate({**base, 'polarity': 'negative'}), 'transport-refused')
        self.assertEqual(meta_gate.gate({**base, 'polarity': 'negative', 'transport': 'two-way'}), 'admitted')
        self.assertEqual(meta_gate.gate({**base, 'question': 'count', 'certificate': 'exact-replay'}),
                         'transport-refused')


class Malformed(unittest.TestCase):
    """Planted misuse: each must fail closed."""

    def test_a_missing_an_extra_or_an_unknown_field_is_refused(self):
        self.assertEqual(meta_gate.gate({k: v for k, v in GOOD.items() if k != 'scope'}), 'malformed-move')
        self.assertEqual(meta_gate.gate({**GOOD, 'authority': 'checked'}), 'malformed-move')
        self.assertEqual(meta_gate.gate([GOOD]), 'malformed-move')
        self.assertEqual(meta_gate.gate(None), 'malformed-move')

    def test_a_word_outside_the_vocabulary_is_refused(self):
        for field in GOOD:
            self.assertEqual(meta_gate.gate({**GOOD, field: 'proved'}), 'malformed-move', field)
            self.assertEqual(meta_gate.gate({**GOOD, field: None}), 'malformed-move', field)

    def test_an_integer_does_not_pass_as_the_bridge_flag(self):
        self.assertEqual(meta_gate.gate({**GOOD, 'bridge': 1}), 'malformed-move')
        self.assertEqual(meta_gate.gate({**GOOD, 'bridge': 0}), 'malformed-move')

    def test_an_unhashable_value_is_refused_not_raised(self):
        self.assertEqual(meta_gate.gate({**GOOD, 'question': ['count']}), 'malformed-move')


if __name__ == '__main__':
    unittest.main()
