"""The Python gate against the Lean-computed decision tables, its registry, and misuse.

`proofs/meta-kernel/gate-table.json` is printed by the Lean definitions that the exactness theorems
are about (`tools/check_meta_kernel_proofs.py` regenerates and compares it). The differential here
covers every well-formed move: 7 * 4 * 2 * 4 * 4 * 2 * 3 * 2 * 6 = 64,512.
"""
import itertools
import json
from collections import namedtuple
from pathlib import Path
from tempfile import TemporaryDirectory
from types import MappingProxyType
import unittest
from unittest.mock import patch

import meta_gate
import meta_gate_registry
from meta_gate_scores import FiniteScoreProblem, ScoredCase, finite_score_enumeration, scored_scope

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


def refusal(checker, question, **keywords):
    try:
        meta_gate.require(checker, question, **keywords)
    except meta_gate.MetaMoveRefused as refused:
        return refused.rule
    return meta_gate.ADMITTED


class Differential(unittest.TestCase):
    def test_family_and_transport_readings_state_their_scope(self):
        family = 'The answer is read over the retained family members'
        self.assertIn(family, meta_gate.__doc__)
        self.assertIn(family, meta_gate_registry.__doc__)
        self.assertIn('an unscored transport serves existence only', meta_gate.__doc__)
        self.assertIn('uses the accepted-witness count theorem only with the score check', meta_gate.__doc__)
        count = meta_gate.MEANINGS['question']['count']
        self.assertIn('minimizing occurrences', count)
        self.assertIn('every accepted target witness',
                      meta_gate.MEANINGS['transport']['one-to-one-keeps-scores'])
        for transport in ('one-way', 'two-way', 'one-to-one'):
            self.assertIn('existence only', meta_gate.MEANINGS['transport'][transport])

    def test_the_vocabulary_is_the_lean_vocabulary_in_the_same_order(self):
        self.assertEqual(list(meta_gate.QUESTIONS), TABLE['questions'])
        self.assertEqual(list(meta_gate.CERTIFICATES), TABLE['certificates'])
        self.assertEqual(list(meta_gate.SHAPES), TABLE['shapes'])
        self.assertEqual(list(meta_gate.LABELS), TABLE['labels'])
        self.assertEqual(list(meta_gate.SCOPES), TABLE['scopes'])
        self.assertEqual(list(meta_gate.POLARITIES), TABLE['polarities'])
        self.assertEqual(list(meta_gate.TRANSPORTS), TABLE['transports'])
        self.assertEqual(list(meta_gate.FAMILIES), TABLE['families'])
        self.assertEqual(tuple(meta_gate.FIELDS), ORDER)

    def test_every_word_has_the_sentence_the_lean_table_tool_prints(self):
        self.assertEqual(meta_gate.MEANINGS, TABLE['meanings'])
        words = {'question': meta_gate.QUESTIONS, 'certificate': meta_gate.CERTIFICATES,
                 'shape': meta_gate.SHAPES, 'label': meta_gate.LABELS, 'bridge': tuple(BRIDGE_WORDS),
                 'scope': meta_gate.SCOPES, 'polarity': meta_gate.POLARITIES,
                 'transport': meta_gate.TRANSPORTS, 'family': meta_gate.FAMILIES}
        self.assertEqual({group: tuple(sentences) for group, sentences in meta_gate.MEANINGS.items()}, words)
        self.assertIn('The retained list is the original list', meta_gate.MEANINGS['certificate']['exact-replay'])
        self.assertIn('exactly the members', meta_gate.MEANINGS['certificate']['full-enumeration'])

    def test_every_move_gets_the_lean_verdict(self):
        expected = TABLE['moves']
        names = TABLE['verdict_codes']
        count = 0
        for move, code in zip(moves(), expected, strict=True):
            self.assertEqual(meta_gate.kind_verdict(move), names[code], move)
            count += 1
        self.assertEqual(count, 64512)
        self.assertEqual(expected.count('A'), 1280)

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


class KindTable(unittest.TestCase):
    def test_a_weak_certificate_for_all_ties_is_refused(self):
        self.assertEqual(meta_gate.kind_verdict({**GOOD, 'question': 'all-ties'}),
                         'certificate-does-not-serve-question')

    def test_count_and_identity_need_a_literal_filter_or_an_exact_replay(self):
        for question in ('count', 'witness-identity', 'ordered-minimizers'):
            base = {**GOOD, 'question': question}
            self.assertEqual(meta_gate.kind_verdict({**base, 'certificate': 'strict'}),
                             'certificate-does-not-serve-question')
            self.assertEqual(meta_gate.kind_verdict({**base, 'certificate': 'strict', 'shape': 'literal-filter'}),
                             'admitted')
            self.assertEqual(meta_gate.kind_verdict({**base, 'certificate': 'full-enumeration'}),
                             'certificate-does-not-serve-question')
            self.assertEqual(meta_gate.kind_verdict({**base, 'certificate': 'exact-replay'}), 'admitted')

    def test_a_bound_is_not_an_answer_and_never_becomes_exact(self):
        bounded = {**GOOD, 'evidence': 'bounded', 'claim': 'bounded', 'bridge': True}
        self.assertEqual(meta_gate.kind_verdict(bounded), 'claim-is-not-an-answer')
        self.assertEqual(meta_gate.kind_verdict({**bounded, 'question': 'bound'}), 'admitted')
        self.assertEqual(meta_gate.kind_verdict({**GOOD, 'evidence': 'bounded'}), 'label-refused')

    def test_a_one_way_transport_carries_a_witness_and_not_an_absence(self):
        base = {**GOOD, 'question': 'existence', 'transport': 'one-way'}
        self.assertEqual(meta_gate.kind_verdict(base), 'admitted')
        self.assertEqual(meta_gate.kind_verdict({**base, 'polarity': 'negative'}), 'transport-refused')
        self.assertEqual(meta_gate.kind_verdict({**base, 'polarity': 'negative', 'transport': 'two-way'}), 'admitted')

    def test_no_transport_carries_a_count_of_minimizing_occurrences(self):
        # Lean Gate.count_is_not_sound_over_a_one_to_one_transport. Source and target accept the
        # witnesses 0 and 1, the decoder is the identity (one-to-one and onto). Source scores (0, 1),
        # target scores (0, 0). The target answers with its own score and the answer is decoded.
        accepted, decode = [0, 1], {0: 0, 1: 1}
        source, target = {0: 0, 1: 1}, {0: 0, 1: 0}

        def minimizers(score, xs):
            least = min(score[x] for x in xs)
            return [x for x in xs if score[x] == least]

        through_target = [decode[w] for w in minimizers(target, accepted)]
        # Accepted witnesses are kept (Transport.oneToOne_count), minimizing occurrences are not.
        self.assertEqual(len([decode[w] for w in accepted]), len(accepted))
        self.assertEqual((len(through_target), len(minimizers(source, accepted))), (2, 1))
        count = {**GOOD, 'question': 'count', 'certificate': 'exact-replay'}
        for transport in ('one-way', 'two-way', 'one-to-one'):
            for polarity in meta_gate.POLARITIES:
                self.assertEqual(meta_gate.kind_verdict({**count, 'transport': transport, 'polarity': polarity}),
                                 'transport-refused', (transport, polarity))

    def test_a_transport_serves_existence_only(self):
        move = {**GOOD, 'certificate': 'exact-replay'}
        for question in meta_gate.QUESTIONS:
            for transport in ('one-way', 'two-way', 'one-to-one'):
                verdict = meta_gate.kind_verdict({**move, 'question': question, 'transport': transport})
                self.assertEqual(verdict == 'admitted', question == 'existence', (question, transport))


class OwnerDecisions(unittest.TestCase):
    SCORED_CHECKERS = {
        'two-way-keeps-scores': 'meta-gate:two-way-keeps-scores',
        'one-to-one-keeps-scores': 'meta-gate:one-to-one-keeps-scores',
    }

    @staticmethod
    def case(context):
        source, target, decode, *encode = context
        return ScoredCase('test scope',
                          FiniteScoreProblem(tuple(range(len(source))), tuple(enumerate(source))),
                          FiniteScoreProblem(tuple(range(len(target))), tuple(enumerate(target))),
                          tuple(enumerate(decode)), tuple(enumerate(encode[0])) if encode else None)

    def checked_refusal(self, transport, question, case, *, family='all-candidates', **keywords):
        return refusal(self.SCORED_CHECKERS[transport], question, family=family, score_context=case,
                       recorded_scope=scored_scope(case, family), **keywords)

    def test_f1_a_caller_ordinals_cannot_replace_the_decoder(self):
        # Real decoder swaps u and v, so u (score 0) decodes to b (score 1).
        checker = self.SCORED_CHECKERS['one-to-one-keeps-scores']
        for question in ('one-optimum', 'all-ties'):
            with self.subTest(question=question):
                self.assertNotEqual(self.scored_refusal(checker, question,
                                                        score_context=((0, 1), (0, 1), (0, 1))),
                                    meta_gate.ADMITTED)

    def test_f1_b_repeated_source_witness_cannot_count_twice(self):
        # [a, a, b] assigns distinct ordinals to the same accepted minimum a.
        checker = self.SCORED_CHECKERS['one-to-one-keeps-scores']
        self.assertNotEqual(self.scored_refusal(checker, 'count',
                                                score_context=((0, 0, 1), (0, 0, 1), (0, 1, 2))),
                            meta_gate.ADMITTED)

    def test_f1_c_truncated_or_empty_context_cannot_answer_any_served_question(self):
        for transport, checker in self.SCORED_CHECKERS.items():
            for question, family in itertools.product(meta_gate.QUESTIONS, meta_gate.FAMILIES):
                if not meta_gate.transport_carries(question, 'positive', transport):
                    continue
                for values in ((1,), ()):
                    for zero_gap in ((False, True) if question == 'bound' else (False,)):
                        with self.subTest(transport=transport, question=question, family=family,
                                          scores=values, zero_gap=zero_gap):
                            ordinals = tuple(range(len(values)))
                            context = (values, values, ordinals)
                            if transport == 'two-way-keeps-scores':
                                context += (ordinals,)
                            self.assertNotEqual(refusal(checker, question, family=family,
                                                        score_context=context, zero_gap_bound=zero_gap),
                                                meta_gate.ADMITTED)

    def test_f1_d_weaker_score_evidence_cannot_be_declared_exact(self):
        for label, values in (('unchecked', (0,)), ('bounded', (1,))):
            with self.subTest(label=label):
                self.assertNotEqual(self.scored_refusal(self.SCORED_CHECKERS['two-way-keeps-scores'],
                                                        'bound', score_context=(values, values, (0,), (0,))),
                                    meta_gate.ADMITTED)

    def test_f3_target_pruning_cannot_hide_a_score_mismatch(self):
        # Strict target pruning [u, v] -> [v] keeps the target optimum (1 < 10).
        # Keeping only the matching images of v hides that the source optimum a scores 0.
        self.assertNotEqual(self.scored_refusal(self.SCORED_CHECKERS['one-to-one-keeps-scores'],
                                                'one-optimum', score_context=((1,), (1,), (0,))),
                            meta_gate.ADMITTED)

    def test_f3_estimated_evidence_cannot_use_a_scored_transport(self):
        for transport in self.SCORED_CHECKERS:
            self.assertEqual(meta_gate.kind_verdict({**GOOD, 'question': 'bound', 'transport': transport,
                                                     'evidence': 'estimated', 'claim': 'estimated',
                                                     'bridge': True}), 'claim-is-not-an-answer')

    def test_the_gate_evaluates_the_pinned_decoder(self):
        case = self.case(((0, 1), (0, 1), (1, 0)))
        for question in ('one-optimum', 'all-ties'):
            self.assertEqual(self.checked_refusal('one-to-one-keeps-scores', question, case),
                             'score-check-refused')

    def test_each_side_of_a_bijection_has_distinct_witnesses(self):
        case = self.case(((0, 1), (0, 1), (0, 1)))
        for side in ('source', 'target'):
            with self.subTest(side=side):
                problem = getattr(case, side)
                duplicate = problem._replace(domain=(0, *problem.domain))
                self.assertEqual(self.checked_refusal('one-to-one-keeps-scores', 'count',
                                                       case._replace(**{side: duplicate})),
                                 'duplicate-accepted-witness')

    def test_the_pinned_maps_must_land_in_the_accepted_families(self):
        # Witness 1 is in the domain and is rejected. Witness 0 is accepted with score 0.
        case = self.case(((0, None), (0, None), (0,), (0,)))
        for name in ('decode', 'encode'):
            with self.subTest(map=name):
                invalid = case._replace(**{name: ((0, 1),)})
                self.assertEqual(self.checked_refusal('two-way-keeps-scores', 'existence', invalid),
                                 'score-check-refused')

    def test_the_registered_provider_requires_full_score_tables(self):
        case = self.case(((0, 1), (0, 1), (0, 1)))
        for side in ('source', 'target'):
            for rows in ((), ((0, 0),), ((0, 0), (0, 0), (1, 1)), ((0, 0), (1, 1), (2, 2))):
                with self.subTest(side=side, rows=rows):
                    problem = getattr(case, side)._replace(objective=rows)
                    self.assertEqual(self.checked_refusal('one-to-one-keeps-scores', 'count',
                                                           case._replace(**{side: problem})),
                                     'score-check-refused')
        for rows in ((), ((0, 0),)):
            incomplete = case.source._replace(objective=rows)
            self.assertEqual(self.checked_refusal('one-to-one-keeps-scores', 'count',
                                                   case._replace(source=incomplete, target=incomplete)),
                             'score-check-refused')

    def test_encoder_presence_matches_the_transport(self):
        for transport, context in (
            ('two-way-keeps-scores', ((), (), ())),
            ('one-to-one-keeps-scores', ((), (), (), ())),
        ):
            self.assertEqual(self.checked_refusal(transport, 'existence', self.case(context)),
                             'score-check-refused')

    def test_weaker_artifacts_cannot_supply_the_endpoint_definition(self):
        case = self.case(((0,), (0,), (0,), (0,)))
        for label in ('Unchecked', 'Bounded'):
            score_report = namedtuple(label, 'domain objective conditions')(*case.source)
            with self.subTest(label=label):
                self.assertEqual(self.checked_refusal('two-way-keeps-scores', 'bound',
                                                       case._replace(source=score_report)),
                                 'score-check-refused')

    def test_scored_admission_pins_each_input_and_the_family(self):
        transport = 'two-way-keeps-scores'
        checker = self.SCORED_CHECKERS[transport]
        case = self.case(((0, 0), (0, 0), (0, 1), (0, 1)))
        family = 'all-candidates'
        pins = scored_scope(case, family)
        self.assertEqual(refusal(checker, 'bound', score_context=case, family=family),
                         'score-scope-required')
        self.assertEqual(refusal(checker, 'bound', score_context=case, family=family, recorded_scope={}),
                         'scope-changed')
        admitted = meta_gate.require(checker, 'bound', score_context=case, family=family,
                                     recorded_scope=pins, zero_gap_bound=True)
        self.assertEqual(dict(admitted['score_scope']), pins)
        self.assertEqual((admitted['evidence'], admitted['claim'], admitted['gap']),
                         ('exact', 'bounded', 0))
        with self.assertRaises(TypeError):
            admitted['score_scope']['family'] = 'optimal-in-every-model'

        # Each substitution preserves the score check, so it must be rejected by the scope pin.
        for changed_case, changed_family in (
            (case._replace(scope='another scope'), family),
            (case._replace(source=case.source._replace(domain=(1, 0))), family),
            (case._replace(target=case.target._replace(domain=(1, 0))), family),
            (case._replace(decode=((0, 1), (1, 0))), family),
            (case._replace(encode=((0, 1), (1, 0))), family),
            (case, 'optimal-in-every-model'),
        ):
            with self.subTest(case=changed_case, family=changed_family):
                self.assertEqual(refusal(checker, 'bound', score_context=changed_case,
                                         family=changed_family, recorded_scope=pins,
                                         current_scope=pins), 'scope-changed')
        empty = self.case(((), (), (), ()))
        self.assertEqual(refusal(checker, 'existence', family=family, score_context=empty,
                                 recorded_scope=pins), 'scope-changed')
        self.assertEqual(self.checked_refusal(transport, 'existence', empty), 'admitted')

    def test_the_provider_judges_models_and_world_budgets_on_each_full_domain(self):
        case = self.case(((0, 1, 2), (0, 1, 2), (0, 1, 2)))
        model = ((0, 0), (1, 1), (2, 2))
        other = ((0, 0), (1, 1), (2, 0))
        for family, conditions, expected in (
            ('optimal-in-every-model', ((0, model), (0, other)), ((0, 0),)),
            ('within-budget-in-every-world', ((1, model), (0, other)), ((0, 0),)),
        ):
            with self.subTest(family=family):
                case_with_conditions = case._replace(source=case.source._replace(conditions=conditions),
                                                     target=case.target._replace(conditions=conditions),
                                                     decode=((0, 0),))
                self.assertEqual(finite_score_enumeration(case_with_conditions.source, family), expected)
                self.assertEqual(self.checked_refusal('one-to-one-keeps-scores', 'all-ties',
                                                       case_with_conditions, family=family), 'admitted')
                incomplete = case_with_conditions.source._replace(conditions=((0, model[:-1]),))
                self.assertEqual(self.checked_refusal('one-to-one-keeps-scores', 'all-ties',
                                                       case_with_conditions._replace(source=incomplete),
                                                       family=family), 'score-check-refused')
                self.assertEqual(self.checked_refusal('one-to-one-keeps-scores', 'all-ties',
                                                       case._replace(source=incomplete, target=incomplete),
                                                       family=family), 'score-check-refused')

    def test_full_target_is_checked_before_a_pruned_target_can_be_used(self):
        # Holding only v would be valid target pruning but would conceal the bad score of u.
        for transport, context in (
            ('one-to-one-keeps-scores', ((0, 1), (10, 1), (0, 1))),
            ('two-way-keeps-scores', ((0, 1), (10, 1), (0, 1), (0, 1))),
        ):
            self.assertEqual(self.checked_refusal(transport, 'one-optimum', self.case(context)),
                             'score-check-refused')

    def scored_refusal(self, checker, question, **keywords):
        return refusal(checker, question, family='all-candidates', **keywords)

    def test_score_keeping_transports_serve_only_the_specified_questions(self):
        by_transport = {
            'two-way-keeps-scores': {'existence', 'one-optimum', 'bound'},
            'one-to-one-keeps-scores': {'existence', 'one-optimum', 'bound', 'count', 'all-ties'},
        }
        for transport, served in by_transport.items():
            for question, polarity in itertools.product(meta_gate.QUESTIONS, meta_gate.POLARITIES):
                move = {**GOOD, 'question': question, 'certificate': 'exact-replay',
                        'polarity': polarity, 'transport': transport}
                self.assertEqual(meta_gate.kind_verdict(move),
                                 'admitted' if question in served else 'transport-refused', move)

    def test_scored_admission_requires_the_registered_score_check(self):
        for checker in self.SCORED_CHECKERS.values():
            declaration = meta_gate_registry.REGISTRY[checker]
            registry = {**meta_gate_registry.REGISTRY, checker: {**declaration, 'score_check': None}}
            with patch.object(meta_gate_registry, 'REGISTRY', registry):
                self.assertEqual(self.scored_refusal(checker, 'one-optimum',
                                                     score_context=((0,), (0,), (0,))),
                                 'score-check-not-registered')

    def test_scored_admission_requires_the_registered_provider(self):
        transport = 'one-to-one-keeps-scores'
        checker = self.SCORED_CHECKERS[transport]
        declaration = meta_gate_registry.REGISTRY[checker]
        registry = {**meta_gate_registry.REGISTRY, checker: {**declaration, 'score_provider': None}}
        with patch.object(meta_gate_registry, 'REGISTRY', registry):
            self.assertEqual(self.checked_refusal(transport, 'existence', self.case(((), (), ()))),
                             'score-provider-not-registered')

    def test_scored_admission_refuses_a_mismatch_at_any_accepted_target(self):
        cases = (
            ('one-to-one-keeps-scores', 'count', ((1, 4), (4, 1), (1, 0))),
            ('two-way-keeps-scores', 'bound', ((1, 4), (4, 1, 4), (1, 0, 1), (1, 0))),
        )
        for transport, question, context in cases:
            checker = self.SCORED_CHECKERS[transport]
            self.assertEqual(self.scored_refusal(checker, question), 'score-context-required')
            self.assertEqual(self.checked_refusal(transport, question, self.case(context)), 'admitted')
            source, target, *maps = context
            # Each position is perturbed in turn, including a non-minimum and a duplicate image.
            for index in range(len(target)):
                mismatch = target[:index] + (target[index] + 1,) + target[index+1:]
                self.assertEqual(self.checked_refusal(transport, question, self.case((source, mismatch, *maps))),
                                 'score-check-refused')
            self.assertEqual(self.checked_refusal(transport, question,
                                                   self.case((source, target, (0,), *maps[1:]))),
                             'score-check-refused')
        self.assertEqual(self.checked_refusal('one-to-one-keeps-scores', 'count',
                                               self.case(((1, 1), (1, 1), (0, 0)))),
                         'score-check-refused')
        self.assertEqual(self.checked_refusal('one-to-one-keeps-scores', 'count',
                                               self.case(((1, 2), (1,), (0,)))),
                         'score-check-refused')

    def test_two_way_bound_requires_reverse_score_coverage(self):
        # Decode keeps the target score, but the encoder skips the source minimum.
        for question in ('one-optimum', 'bound'):
            self.assertEqual(self.checked_refusal('two-way-keeps-scores', question,
                                                   self.case(((0, 1), (1,), (1,), (0, 0)))),
                             'score-check-refused')

    def test_exact_can_claim_a_bound_and_labels_cannot_upgrade(self):
        for bridge in meta_gate.BRIDGES:
            for evidence, claim in itertools.product(meta_gate.LABELS, repeat=2):
                if evidence != claim:
                    self.assertEqual(meta_gate.label_carries(evidence, claim, bridge),
                                     (evidence, claim) == ('exact', 'bounded'))
        for question in meta_gate.QUESTIONS:
            move = {**GOOD, 'question': question, 'claim': 'bounded'}
            self.assertEqual(meta_gate.kind_verdict(move),
                             'admitted' if question == 'bound' else 'claim-is-not-an-answer')
        checker = 'zeno-adp:Quotient::verify'
        admitted = meta_gate.require(checker, 'bound', zero_gap_bound=True)
        self.assertEqual((admitted['evidence'], admitted['claim'], admitted['gap']),
                         ('exact', 'bounded', 0))
        self.assertEqual(refusal(checker, 'count', zero_gap_bound=True), 'claim-is-not-an-answer')
        self.assertEqual(refusal(checker, 'bound', zero_gap_bound=1), 'malformed-move')
        self.assertEqual(refusal('zeno-adp:StateChart::solve-beyond-check', 'bound', zero_gap_bound=True),
                         'unchecked-evidence')
        self.assertEqual(self.checked_refusal('two-way-keeps-scores', 'bound',
                                               self.case(((0,), (1,), (0,), (0,))), zero_gap_bound=True),
                         'score-check-refused')

    def test_slice_registry_only_trusts_the_full_frame_replayed_witness(self):
        prefix = 'zenofcis:contract-judge-'
        witness = prefix + 'replayed-witness'
        self.assertEqual(meta_gate_registry.REGISTRY[witness]['evidence'], 'exact')
        for question in meta_gate.QUESTIONS:
            self.assertEqual(refusal(witness, question),
                             'admitted' if question == 'existence' else 'transport-refused')
        for result in ('count', 'tally', 'digest', 'absence'):
            checker = prefix + 'sliced-' + result
            entry = meta_gate_registry.REGISTRY[checker]
            self.assertEqual(entry['evidence'], 'unchecked')
            self.assertEqual(entry['polarity'], 'negative' if result == 'absence' else 'positive')
            for question in meta_gate.QUESTIONS:
                self.assertEqual(refusal(checker, question), 'unchecked-evidence', (result, question))
            self.assertEqual(refusal(checker, 'bound', zero_gap_bound=True), 'unchecked-evidence', result)


class Registry(unittest.TestCase):
    def test_f4_scored_entries_require_the_expected_score_check_at_construction(self):
        for check in (None, meta_gate.check_two_way_scores):
            with self.subTest(check=check), self.assertRaises(AssertionError):
                meta_gate_registry.entry('Wrong check', ('all-candidates',), 'full-enumeration',
                                         'literal-filter', transport='one-to-one-keeps-scores',
                                         score_check=check, score_provider=finite_score_enumeration)

    def test_the_complete_registry_matches_the_reviewed_declarations(self):
        expected = Path(__file__).with_name('test_meta_gate_registry.json').read_text()
        actual = {}
        for checker, entry in meta_gate_registry.REGISTRY.items():
            declaration = dict(entry)
            for name in ('scope_function', 'score_check', 'score_provider'):
                function = declaration.get(name)
                if function is not None:
                    declaration[name] = f'{function.__module__}.{function.__qualname__}'
            actual[checker] = declaration
        self.assertEqual(json.dumps(actual, indent=2, sort_keys=True) + '\n', expected)

    def test_registry_and_entries_are_immutable(self):
        registry = meta_gate_registry.REGISTRY
        checker = 'nm:hard-record'
        declaration = registry[checker]
        with self.assertRaises(TypeError):
            declaration['certificate'] = declaration['certificate']
        with self.assertRaises(TypeError):
            registry[checker] = declaration
        with self.assertRaises(TypeError):
            registry['new-checker'] = declaration
        self.assertIsInstance(registry, MappingProxyType)

    def test_every_entry_uses_the_fixed_vocabulary(self):
        for checker, entry in meta_gate_registry.REGISTRY.items():
            fields = {'checks', 'family', 'certificate', 'shape', 'evidence', 'claim', 'bridge',
                      'scope', 'polarity', 'transport', 'scope_function', 'revision'}
            score_check = meta_gate.SCORE_CHECKS.get(entry['transport'])
            if score_check is not None:
                fields.update(('score_check', 'score_provider'))
                self.assertIs(entry['score_check'], score_check, checker)
                self.assertIs(entry['score_provider'], finite_score_enumeration, checker)
            self.assertEqual(set(entry), fields, checker)
            self.assertTrue(type(entry['checks']) is str and len(entry['checks']) > 40, checker)
            self.assertTrue(entry['family'] and set(entry['family']) <= set(meta_gate.FAMILIES), checker)
            self.assertIn(entry['scope'], ('same', 'revalidated', 'compare'), checker)
            if entry['scope_function'] is not None:
                self.assertIn(entry['scope_function'], (meta_gate_registry.reason_scope,), checker)
                self.assertEqual(entry['scope'], 'compare', checker)
            fixed = {**entry, 'question': 'existence', 'scope': 'same'}
            del fixed['checks'], fixed['family'], fixed['scope_function'], fixed['revision']
            fixed.pop('score_check', None)
            fixed.pop('score_provider', None)
            self.assertNotEqual(meta_gate.kind_verdict(fixed), 'malformed-move', checker)

    def test_no_registered_checker_declares_a_bridge_or_a_label_change(self):
        for checker, entry in meta_gate_registry.REGISTRY.items():
            self.assertIs(entry['bridge'], False, checker)
            self.assertEqual(entry['claim'], entry['evidence'], checker)

    def test_exact_replay_is_registered_only_for_lists_that_are_reproduced(self):
        exact = {c for c, e in meta_gate_registry.REGISTRY.items() if e['certificate'] == 'exact-replay'}
        self.assertEqual(exact, {'zeno-adp:Quotient::verify', 'zeno-adp:StateChart::solve-within-check',
                                 'zeno-adp:StateChart::solve-beyond-check'})

    def test_a_rule_restriction_is_strict_with_a_literal_filter_over_its_family(self):
        for checker, family in (('zeno-adp:Common::verify_for', 'optimal-in-every-model'),
                                ('zeno-adp:count_common_rescan', 'optimal-in-every-model'),
                                ('zeno-adp:panel-dp', 'optimal-in-every-model'),
                                ('zeno-adp:ZeroRegret::verify', 'within-budget-in-every-world'),
                                ('zeno-adp:WithinBudget::verify_for', 'within-budget-in-every-world')):
            entry = meta_gate_registry.REGISTRY[checker]
            self.assertIn('and keeps no other derivation', entry['checks'], checker)
            self.assertEqual((entry['certificate'], entry['shape'], entry['family'], entry['scope']),
                             ('strict', 'literal-filter', (family,), 'same'), checker)
            for question in meta_gate.QUESTIONS:
                admitted = meta_gate.require(checker, question)
                self.assertEqual((admitted['family'], admitted['checker']), (family, checker))

    def test_a_certificate_answers_a_selection_or_budget_only_through_verify_for(self):
        # Common::verify and WithinBudget::verify check the answer to the selection or budget recorded
        # in the certificate, not the one asked about; verify_for compares the two first.
        for checker in ('zeno-adp:Common::verify', 'zeno-adp:WithinBudget::verify'):
            self.assertNotIn(checker, meta_gate_registry.REGISTRY)
            self.assertEqual(refusal(checker, 'count'), 'unregistered-checker')
        for checker in ('zeno-adp:Common::verify_for', 'zeno-adp:WithinBudget::verify_for'):
            self.assertIn('verify_for', meta_gate_registry.REGISTRY[checker]['checks'], checker)

    def test_a_count_from_kept_masks_or_optima_needs_the_chart_they_were_kept_for(self):
        # Neither function reads a check of the kept data against the chart it is given.
        kept = {'chart': 'R2-000', 'models': 12}
        for checker in ('zeno-adp:WinnerMasks::count_common', 'zeno-adp:Optima::count_common'):
            entry = meta_gate_registry.REGISTRY[checker]
            self.assertEqual((entry['certificate'], entry['shape'], entry['family'], entry['scope']),
                             ('strict', 'literal-filter', ('optimal-in-every-model',), 'compare'), checker)
            self.assertEqual(refusal(checker, 'count'), 'scope-objects-required')
            self.assertEqual(refusal(checker, 'count', recorded_scope=kept,
                                     current_scope={**kept, 'chart': 'R2-001'}), 'scope-changed')
            self.assertEqual(refusal(checker, 'count', recorded_scope=kept, current_scope=dict(kept)),
                             'admitted')

    def test_a_feature_set_replay_does_not_check_the_order_of_the_sets(self):
        # FeatureSets::verify compares the listed sets with the sufficient sets as sets.
        entry = meta_gate_registry.REGISTRY['zeno-adp:FeatureSets::verify']
        self.assertEqual((entry['certificate'], entry['shape'], entry['family'], entry['scope']),
                         ('strict', 'set-level', ('all-candidates',), 'same'))
        for question in ('one-optimum', 'all-ties', 'existence'):
            self.assertEqual(refusal('zeno-adp:FeatureSets::verify', question), 'admitted', question)
        for question in ('ordered-minimizers', 'count', 'witness-identity'):
            self.assertEqual(refusal('zeno-adp:FeatureSets::verify', question),
                             'certificate-does-not-serve-question', question)

    def test_the_exact_label_beyond_the_checked_scorer_rests_on_a_named_revision(self):
        # From Zeno-ADP 9d54d72 the scorer label is tied to the same RawModel::read; at 3e44915 it was not.
        self.assertIn('9d54d72', meta_gate_registry.REGISTRY['zeno-adp:StateChart::solve-within-check']['checks'])


class Require(unittest.TestCase):
    def test_the_caller_supplies_only_the_question(self):
        admitted = meta_gate.require('zeno-adp:Quotient::verify', 'count')
        self.assertEqual(admitted, {'checker': 'zeno-adp:Quotient::verify', 'family': 'all-candidates',
                                    'question': 'count', 'certificate': 'exact-replay', 'shape': 'literal-filter',
                                    'evidence': 'exact', 'claim': 'exact', 'bridge': False, 'scope': 'same',
                                    'polarity': 'positive', 'transport': 'none'})
        for word in ('certificate', 'shape', 'evidence', 'claim', 'bridge', 'scope', 'polarity', 'transport'):
            with self.assertRaises(TypeError, msg=word):
                meta_gate.require('zeno-adp:Quotient::verify', 'count', **{word: 'exact-replay'})

    def test_an_unregistered_checker_is_refused(self):
        self.assertEqual(refusal('my-own-checker', 'count'), 'unregistered-checker')
        self.assertEqual(refusal(None, 'count'), 'unregistered-checker')
        self.assertEqual(refusal(['nm:hard-record'], 'existence'), 'unregistered-checker')

    def test_a_question_outside_the_vocabulary_is_refused(self):
        self.assertEqual(refusal('zeno-adp:Quotient::verify', 'proved'), 'malformed-move')
        self.assertEqual(refusal('zeno-adp:Quotient::verify', None), 'malformed-move')

    def test_one_re_checked_witness_serves_existence_and_not_a_count(self):
        for checker in ('zeno-adp:Violation::replay', 'zeno-adp:Refusal::replay', 'zeno-adp:Collision::verify'):
            self.assertEqual(refusal(checker, 'existence'), 'admitted')
            self.assertEqual(refusal(checker, 'count'), 'certificate-does-not-serve-question')
            self.assertEqual(refusal(checker, 'all-ties'), 'certificate-does-not-serve-question')

    def test_the_family_is_fixed_by_the_checker(self):
        self.assertEqual(refusal('zeno-adp:Common::verify_for', 'count', family='all-candidates'),
                         'family-not-declared-by-checker')
        self.assertEqual(refusal('zeno-adp:enumeration', 'count'), 'family-not-declared-by-checker')
        admitted = meta_gate.require('zeno-adp:enumeration', 'count', family='optimal-in-every-model')
        self.assertEqual(admitted['family'], 'optimal-in-every-model')
        self.assertEqual(refusal('zeno-adp:enumeration', 'count', family='my-family'),
                         'family-not-declared-by-checker')


class CarelessDeclarations(unittest.TestCase):
    """The declarations of the adoption review (Opus, A1 to A6): each refused or inexpressible."""

    def test_a1_a_free_form_declaration_is_refused(self):
        pruned_as_replay = {**GOOD, 'question': 'count', 'certificate': 'exact-replay'}
        self.assertEqual(meta_gate.kind_verdict(pruned_as_replay), 'admitted')  # the table alone admits the words
        self.assertEqual(meta_gate.gate(pruned_as_replay), 'unregistered-declaration')
        for move in moves():
            self.assertEqual(meta_gate.gate(move), 'unregistered-declaration')
            break
        self.assertEqual(meta_gate.gate({**GOOD, 'authority': 'checked'}), 'malformed-move')

    def test_a2_a_sliced_count_is_unchecked_evidence(self):
        for question in ('count', 'existence', 'all-ties'):
            self.assertEqual(refusal('zenofcis:contract-judge-sliced-table', question), 'unchecked-evidence')
        self.assertEqual(refusal('zenofcis:contract-judge-replayed-witness', 'existence'), 'admitted')
        self.assertEqual(refusal('zenofcis:contract-judge-replayed-witness', 'count'), 'transport-refused')

    def test_a3_the_scope_relation_is_computed_from_two_scope_objects(self):
        checker = 'zeno-adp:AnswerTable::get'
        recorded = {'chart_sha256': 'aa', 'selection': [1, 3]}
        current = {**recorded, 'selection': [1, 2]}
        self.assertEqual(refusal(checker, 'count'), 'scope-objects-required')
        self.assertEqual(refusal(checker, 'count', recorded_scope=recorded), 'scope-objects-required')
        self.assertEqual(refusal(checker, 'count', current_scope=current), 'scope-objects-required')
        self.assertEqual(refusal(checker, 'count', recorded_scope=recorded, current_scope=current),
                         'scope-changed')
        self.assertEqual(refusal(checker, 'count', recorded_scope=recorded,
                                 current_scope={'selection': recorded['selection']}),
                         'scope-changed')
        self.assertEqual(refusal(checker, 'count', recorded_scope='same', current_scope='same'),
                         'scope-changed')
        admitted = meta_gate.require(checker, 'count', recorded_scope=recorded,
                                     current_scope=json.loads(json.dumps(recorded)))
        self.assertEqual(admitted['scope'], 'same')

    def test_a_caller_cannot_reuse_a_hard_record_by_supplying_its_scope_twice(self):
        import finite_program
        import shift_check
        import shift_reason_spec
        from test_shift_check import BUDGET
        from test_shift_fibres import generated

        with TemporaryDirectory() as directory:
            document = generated(directory)
            frozen = shift_reason_spec.freeze(shift_check.verify_endpoints(document, '.'))
            context = shift_reason_spec.context(document, frozen, finite_program.Work(BUDGET))
        scope_context = (document, frozen, context.target)
        current = shift_reason_spec.scope(*scope_context)
        stale = dict(current, judge_build='40c698163fccc50d9c61e5294c4fb9ca083b70fa299a915d3d39ef47e413ed92')
        checker = 'nm:hard-record'
        self.assertEqual(refusal(checker, 'existence', recorded_scope=stale, current_scope=stale),
                         'scope-objects-required')
        self.assertEqual(refusal(checker, 'existence', recorded_scope=stale, current_scope=stale,
                                 scope_context=scope_context), 'scope-changed')
        self.assertEqual(refusal(checker, 'existence', recorded_scope=dict(current, card_sha256='other'),
                                 scope_context=scope_context), 'scope-changed')
        self.assertEqual(refusal(checker, 'existence', recorded_scope=current, scope_context=()),
                         'scope-computation-failed')
        admitted = meta_gate.require(checker, 'existence', recorded_scope=current, scope_context=scope_context)
        self.assertEqual(admitted['scope'], 'same')
        self.assertEqual(refusal(checker, 'count', recorded_scope=current, scope_context=scope_context),
                         'certificate-does-not-serve-question')

    def test_a4_revalidated_is_a_word_of_the_registry_not_of_the_caller(self):
        revalidating = {c for c, e in meta_gate_registry.REGISTRY.items() if e['scope'] == 'revalidated'}
        self.assertEqual(revalidating, {'zenofcis:contract-judge-replayed-witness', 'zeno-adp:Violation::replay',
                                        'zeno-adp:Refusal::replay', 'zeno-adp:Collision::verify'})
        with self.assertRaises(TypeError):
            meta_gate.require('nm:hard-record', 'existence', scope='revalidated')

    def test_a5_a6_no_caller_can_declare_a_bridge(self):
        with self.assertRaises(TypeError):
            meta_gate.require('zeno-adp:Quotient::verify', 'bound', bridge=True)
        self.assertEqual(meta_gate.gate({**GOOD, 'question': 'bound', 'evidence': 'bounded', 'claim': 'bounded',
                                         'bridge': True}), 'unregistered-declaration')

    def test_an_answer_beyond_the_checked_length_is_unchecked(self):
        self.assertEqual(refusal('zeno-adp:StateChart::solve-beyond-check', 'one-optimum'), 'unchecked-evidence')
        self.assertEqual(refusal('zeno-adp:StateChart::solve-within-check', 'one-optimum'), 'admitted')


class Malformed(unittest.TestCase):
    """Misuse of the table function: each must fail closed."""

    def test_a_missing_an_extra_or_an_unknown_field_is_refused(self):
        self.assertEqual(meta_gate.kind_verdict({k: v for k, v in GOOD.items() if k != 'scope'}), 'malformed-move')
        self.assertEqual(meta_gate.kind_verdict({**GOOD, 'authority': 'checked'}), 'malformed-move')
        self.assertEqual(meta_gate.kind_verdict([GOOD]), 'malformed-move')
        self.assertEqual(meta_gate.kind_verdict(None), 'malformed-move')

    def test_a_word_outside_the_vocabulary_is_refused(self):
        for field in GOOD:
            self.assertEqual(meta_gate.kind_verdict({**GOOD, field: 'proved'}), 'malformed-move', field)
            self.assertEqual(meta_gate.kind_verdict({**GOOD, field: None}), 'malformed-move', field)

    def test_an_integer_does_not_pass_as_the_bridge_flag(self):
        self.assertEqual(meta_gate.kind_verdict({**GOOD, 'bridge': 1}), 'malformed-move')
        self.assertEqual(meta_gate.kind_verdict({**GOOD, 'bridge': 0}), 'malformed-move')

    def test_an_unhashable_value_is_refused_not_raised(self):
        self.assertEqual(meta_gate.kind_verdict({**GOOD, 'question': ['count']}), 'malformed-move')


if __name__ == '__main__':
    unittest.main()
