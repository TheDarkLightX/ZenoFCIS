"""The Python gate against the Lean-computed decision tables, its registry, and misuse.

`proofs/meta-kernel/gate-table.json` is printed by the Lean definitions that the exactness theorems
are about (`tools/check_meta_kernel_proofs.py` regenerates and compares it). The differential here
covers every well-formed move: 7 * 4 * 2 * 4 * 4 * 2 * 3 * 2 * 6 = 64,512.
"""
import itertools
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import MappingProxyType
import unittest

import meta_gate
import meta_gate_registry
from meta_gate_scores import ENCODINGS
from test_meta_gate_round6 import RegisteredScoredTransport  # include scored regressions in this suite
from test_meta_gate_round7 import ScoredCoverage
from test_meta_gate_round9 import Round9
from test_meta_gate_round13 import Round13
from test_meta_gate_round14 import Round14
from test_meta_gate_support import Fixture, FiniteScoreProblem, finite_score_enumeration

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


def fixture_require(checker, question, *, checked_scope=None, checked_question='existence', **keywords):
    """Replay a fixture receipt on the gate path used by a wired unscored checker."""
    answer, receipt = b'fixture answer', b'fixture receipt'
    scope = {'definition': 'fixture'} if checked_scope is None else checked_scope
    entry = meta_gate_registry.REGISTRY.get(checker) if type(checker) is str else None
    family = keywords.get('family') or (entry['family'][0] if entry else 'all-candidates')
    if checker == meta_gate_registry.ZERO_REGRET and checked_scope is None:
        scope['world_budgets'] = ['0']
    verdict = meta_gate_registry.CheckerVerdict(
        checker, 'accepted', checked_question, family,
        json.dumps(scope, sort_keys=True, separators=(',', ':')).encode(), answer,
        1 if checked_question == 'one-optimum' else None, scope.get('candidate_sha256'))
    lookup = {checker: {receipt: verdict}.get}.get if type(checker) is str else {}.get
    if entry and entry['scope'] != 'compare':
        keywords.setdefault('current_scope', scope)
    require = meta_gate._make_gate({}.get, lookup)
    return require(checker, question, answer=answer, checker_receipt=receipt, **keywords)


def refusal(checker, question, **keywords):
    try:
        fixture_require(checker, question, **keywords)
    except meta_gate.MetaMoveRefused as refused:
        return refused.rule
    return meta_gate.ADMITTED


class Differential(unittest.TestCase):
    def test_family_and_transport_readings_state_their_scope(self):
        family = 'The answer is read over the retained family members'
        self.assertIn(family, meta_gate.__doc__)
        self.assertIn(family, meta_gate_registry.__doc__)
        self.assertIn('an unscored transport serves existence only', meta_gate.__doc__)
        self.assertIn('uses `reflected_coverage` and score-preserving permutation', meta_gate.__doc__)
        self.assertIn('The accepted-witness count table is a separate result.', meta_gate.__doc__)
        count = meta_gate.MEANINGS['question']['count']
        self.assertIn('minimizing occurrences', count)
        self.assertIn('optional first minimizing value', meta_gate.MEANINGS['question']['witness-identity'])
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

    def test_f3_estimated_evidence_cannot_use_a_scored_transport(self):
        for transport in self.SCORED_CHECKERS:
            self.assertEqual(meta_gate.kind_verdict({**GOOD, 'question': 'bound', 'transport': transport,
                                                     'evidence': 'estimated', 'claim': 'estimated',
                                                     'bridge': True}), 'claim-is-not-an-answer')

    def test_family_cost_coverage_and_both_eligible_regret_families(self):
        fixture = Fixture()
        checker = self.SCORED_CHECKERS['one-to-one-keeps-scores']
        model = ((0, 0), (1, 1), (2, 2))
        other = ((0, 0), (1, 1), (2, 0))
        for family, conditions in (
            ('optimal-in-every-model', ((0, model), (0, other))),
            ('within-budget-in-every-world', ((1, model), (0, other))),
        ):
            domain = (0, 1, 2)
            source = FiniteScoreProblem(domain, tuple(zip(domain, domain)), conditions)
            def target_of(p):
                return FiniteScoreProblem(tuple(-x for x in p.domain),
                                          tuple((-x, v) for x, v in p.objective),
                                          tuple((b, tuple((-x, v) for x, v in rows))
                                                for b, rows in p.conditions))
            target = target_of(source)
            self.assertEqual(finite_score_enumeration(source, family), ((0, 0),))
            admitted = fixture.ask(checker, 'all-ties', fixture.prepare(source, target, family), family)
            self.assertIsInstance(admitted, dict)
            self.assertEqual(admitted['answer'], (0,))
            bad = source._replace(conditions=((0, model[:-1]),))
            for src, tgt in ((bad, target), (source, target_of(bad)), (bad, target_of(bad))):
                case = fixture.prepare(src, tgt, family, target_variant='independent-frame')
                self.assertEqual(fixture.ask(checker, 'all-ties', case, family), 'score-definition-incomplete')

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
        checker = 'zeno-adp:StateChart::solve-within-check'
        admitted = fixture_require(checker, 'bound', zero_gap_bound=True, checked_question='one-optimum')
        self.assertEqual((admitted['evidence'], admitted['claim'], admitted['gap']),
                         ('exact', 'bounded', 0))
        self.assertEqual(refusal(checker, 'count', zero_gap_bound=True), 'claim-is-not-an-answer')
        self.assertEqual(refusal(checker, 'bound', zero_gap_bound=1), 'malformed-move')
        self.assertEqual(refusal('zeno-adp:StateChart::solve-beyond-check', 'bound', zero_gap_bound=True),
                         'unchecked-evidence')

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
    def test_scored_declarations_require_the_registered_encoding(self):
        for encoding in (None, 'unknown-encoding'):
            with self.subTest(encoding=encoding), self.assertRaises(ValueError):
                meta_gate_registry.entry('Wrong encoding', ('all-candidates',), 'full-enumeration',
                                         'literal-filter', transport='one-to-one-keeps-scores',
                                         encoding=encoding)

    def test_the_complete_registry_matches_the_reviewed_declarations(self):
        expected = Path(__file__).with_name('test_meta_gate_registry.json').read_text()
        actual = {}
        for checker, entry in meta_gate_registry.REGISTRY.items():
            declaration = dict(entry)
            for name in ('scope_function',):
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
                      'scope', 'polarity', 'transport', 'scope_function', 'revision',
                      'questions', 'zero_budget_only'}
            if entry['transport'] in meta_gate.SCORED_TRANSPORTS:
                fields.add('encoding')
                self.assertIn(entry['encoding'], ENCODINGS, checker)
                self.assertLessEqual(set(entry['family']), set(ENCODINGS[entry['encoding']].families))
            self.assertEqual(set(entry), fields, checker)
            self.assertTrue(type(entry['checks']) is str and len(entry['checks']) > 40, checker)
            self.assertTrue(entry['family'] and set(entry['family']) <= set(meta_gate.FAMILIES), checker)
            self.assertIn(entry['scope'], ('same', 'revalidated', 'compare'), checker)
            if entry['scope_function'] is not None:
                self.assertIs(entry['scope_function'], meta_gate_registry.hard_record_scope, checker)
                self.assertEqual(entry['scope'], 'compare', checker)
            fixed = {**{word: entry[word] for word in meta_gate.FIELDS if word != 'question'},
                     'question': 'existence', 'scope': 'same'}
            self.assertNotEqual(meta_gate.kind_verdict(fixed), 'malformed-move', checker)
            self.assertLessEqual(set(entry['questions']), set(meta_gate.QUESTIONS), checker)
            if checker.startswith('zeno-adp:'):
                self.assertEqual(entry['revision'], meta_gate_registry.ZENO_ADP_RELEASE, checker)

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
                move = {**GOOD, 'question': question, 'certificate': entry['certificate'],
                        'shape': entry['shape']}
                self.assertEqual(meta_gate.kind_verdict(move), 'admitted')
                if question in entry['questions']:
                    admitted = fixture_require(checker, question, checked_question=question)
                    self.assertEqual((admitted['family'], admitted['checker']), (family, checker))
                else:
                    self.assertEqual(refusal(checker, question), 'certificate-does-not-serve-question')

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
            self.assertEqual(refusal(checker, 'count', recorded_scope=kept, current_scope=dict(kept),
                                     checked_scope=kept, checked_question='count'),
                             'admitted')

    def test_a_feature_set_replay_does_not_check_the_order_of_the_sets(self):
        # FeatureSets::verify compares the listed sets with the sufficient sets as sets.
        entry = meta_gate_registry.REGISTRY['zeno-adp:FeatureSets::verify']
        self.assertEqual((entry['certificate'], entry['shape'], entry['family'], entry['scope']),
                         ('strict', 'set-level', ('all-candidates',), 'same'))
        for question in ('one-optimum', 'all-ties', 'existence'):
            self.assertEqual(refusal('zeno-adp:FeatureSets::verify', question, checked_question=question),
                             'admitted', question)
        for question in ('ordered-minimizers', 'count', 'witness-identity'):
            self.assertEqual(refusal('zeno-adp:FeatureSets::verify', question),
                             'certificate-does-not-serve-question', question)

    def test_the_exact_label_beyond_the_checked_scorer_rests_on_a_named_revision(self):
        entry = meta_gate_registry.REGISTRY['zeno-adp:StateChart::solve-within-check']
        self.assertIn("check's table with its own by pointer", entry['checks'])
        self.assertEqual(entry['revision'], meta_gate_registry.ZENO_ADP_RELEASE)


class Require(unittest.TestCase):
    def test_the_caller_cannot_supply_the_declaration(self):
        admitted = fixture_require('zeno-adp:StateChart::solve-within-check', 'count', checked_question='count')
        self.assertEqual(admitted, {'checker': 'zeno-adp:StateChart::solve-within-check', 'family': 'all-candidates',
                                    'question': 'count', 'certificate': 'exact-replay', 'shape': 'literal-filter',
                                    'evidence': 'exact', 'claim': 'exact', 'bridge': False, 'scope': 'same',
                                    'polarity': 'positive', 'transport': 'none',
                                    'answer': b'fixture answer', 'bound_scope': b'{"definition":"fixture"}'})
        for word in ('certificate', 'shape', 'evidence', 'claim', 'bridge', 'scope', 'polarity', 'transport'):
            with self.assertRaises(TypeError, msg=word):
                meta_gate.require('zeno-adp:StateChart::solve-within-check', 'count', **{word: 'exact-replay'})

    def test_an_unregistered_checker_is_refused(self):
        self.assertEqual(refusal('my-own-checker', 'count'), 'unregistered-checker')
        self.assertEqual(refusal(None, 'count'), 'unregistered-checker')
        self.assertEqual(refusal(['nm:hard-record'], 'existence'), 'unregistered-checker')

    def test_a_question_outside_the_vocabulary_is_refused(self):
        self.assertEqual(refusal('zeno-adp:StateChart::solve-within-check', 'proved'), 'malformed-move')
        self.assertEqual(refusal('zeno-adp:StateChart::solve-within-check', None), 'malformed-move')

    def test_one_re_checked_witness_serves_existence_and_not_a_count(self):
        for checker in ('zeno-adp:Violation::replay', 'zeno-adp:Refusal::replay', 'zeno-adp:Collision::verify'):
            self.assertEqual(refusal(checker, 'existence'), 'admitted')
            self.assertEqual(refusal(checker, 'count'), 'certificate-does-not-serve-question')
            self.assertEqual(refusal(checker, 'all-ties'), 'certificate-does-not-serve-question')

    def test_the_family_is_fixed_by_the_checker(self):
        self.assertEqual(refusal('zeno-adp:Common::verify_for', 'count', family='all-candidates'),
                         'family-not-declared-by-checker')
        self.assertEqual(refusal('zeno-adp:enumeration', 'count'), 'family-not-declared-by-checker')
        admitted = fixture_require('zeno-adp:enumeration', 'count', family='optimal-in-every-model',
                                   checked_question='count')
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
        # Even a receipt that matches the current selection cannot make the recorded scope match.
        self.assertEqual(refusal(checker, 'count', recorded_scope=recorded, current_scope=current,
                                 checked_scope=current, checked_question='count'), 'scope-changed')
        self.assertEqual(refusal(checker, 'count', recorded_scope=recorded,
                                 current_scope={'selection': recorded['selection']}),
                         'scope-changed')
        self.assertEqual(refusal(checker, 'count', recorded_scope='same', current_scope='same'),
                         'scope-changed')
        admitted = fixture_require(checker, 'count', recorded_scope=recorded, checked_scope=recorded,
                                   current_scope=json.loads(json.dumps(recorded)), checked_question='count')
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
        current = meta_gate_registry.hard_record_scope(*scope_context)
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
        admitted = fixture_require(checker, 'existence', recorded_scope=current, scope_context=scope_context,
                                   checked_scope=current)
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
            meta_gate.require('zeno-adp:StateChart::solve-within-check', 'bound', bridge=True)
        self.assertEqual(meta_gate.gate({**GOOD, 'question': 'bound', 'evidence': 'bounded', 'claim': 'bounded',
                                         'bridge': True}), 'unregistered-declaration')

    def test_an_answer_beyond_the_checked_length_is_unchecked(self):
        self.assertEqual(refusal('zeno-adp:StateChart::solve-beyond-check', 'one-optimum'), 'unchecked-evidence')
        self.assertEqual(refusal('zeno-adp:StateChart::solve-within-check', 'one-optimum',
                                 checked_question='one-optimum'), 'admitted')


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
