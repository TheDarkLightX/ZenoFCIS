"""Coverage and family regressions, with a round-6 fixture adapter for the red run."""
from types import MappingProxyType
import unittest
from unittest.mock import patch

import meta_gate
import meta_gate_scores as scores
from test_meta_gate_round6 import ALL, MODELS, ONE, TWO, WORLDS, problem
from test_meta_gate_support import Fixture, finite_score_enumeration, reflected_problem


class ScoredCoverage(unittest.TestCase):
    def setUp(self):
        self.fx = Fixture()

    def prepare_independent(self, source, target):
        if 'accepted_count' in scores.ScoreAdmission._fields:
            return self.fx.prepare(source, target, ALL, target_variant='independent-frame')
        return self.fx.prepare(source, target, ALL)

    def test_two_way_bound_requires_reverse_score_coverage(self):
        source = problem(((0, 0), (1, 1)))
        case = self.prepare_independent(source, problem(((-1, 1),)))
        for question, zero in (('one-optimum', False), ('bound', False), ('bound', True)):
            with self.subTest(question=question, zero=zero):
                self.assertEqual(self.fx.ask(TWO, question, case, ALL, zero=zero),
                                 'score-coverage-mismatch')

    def test_full_target_is_checked_before_a_pruned_target_can_be_used(self):
        source = problem(((0, 0), (1, 1)))
        full = self.prepare_independent(source, problem(((0, 10), (-1, 1))))
        for checker in (ONE, TWO):
            with self.subTest(checker=checker):
                self.assertEqual(self.fx.ask(checker, 'one-optimum', full, ALL), 'score-mismatch')
        pruned = self.prepare_independent(source, problem(((-1, 1),)))
        for checker in (ONE, TWO):
            with self.subTest(checker=checker):
                self.assertEqual(self.fx.ask(checker, 'one-optimum', pruned, ALL),
                                 'score-coverage-mismatch')

    def test_source_count_must_be_an_integer_for_reverse_coverage(self):
        source = problem(((0, 0), (1, 1)))
        case = self.prepare_independent(source, problem(((-1, 1),)))
        key = (case.source.definition, case.source.receipt, ALL, scores.REFLECTED_INTEGER, 'source')
        admission = self.fx.receipts[key]
        # The target covers one of two witnesses. True and 1.0 compare equal to its size.
        for count in (None, True, 1.0, '1'):
            receipts = MappingProxyType({**self.fx.receipts, key: admission._replace(accepted_count=count)})
            with patch.object(self.fx, 'receipts', receipts):
                for checker in (ONE, TWO):
                    with self.subTest(count=count, checker=checker):
                        self.assertEqual(self.fx.ask(checker, 'one-optimum', case, ALL),
                                         'score-coverage-mismatch')

    def test_equal_cardinality_does_not_license_repeated_decoded_witnesses(self):
        source = problem(((0, 0), (1, 0)))
        case = self.fx.prepare(source, reflected_problem(source), ALL)
        name = scores.REFLECTED_INTEGER
        encodings = {name: scores.ENCODINGS[name]._replace(decode=lambda _: 0)}
        # Substitute a non-injective registration while exercising the real gate path.
        gate_module = getattr(self.fx, 'gate', meta_gate)
        with patch.object(gate_module, 'ENCODINGS', encodings):
            self.assertEqual(self.fx.ask(ONE, 'all-ties', case, ALL), 'score-coverage-mismatch')

    def test_target_family_filter_commutes_with_reflection(self):
        # A rejected witness is the cheapest in both frames. Only witness 9 wins both
        # zero-budget tests; witnesses 7 and 9 stay within the world budgets.
        objective = ((4, None), (7, 8), (9, 2), (-3, 5))
        costs = (((4, -8), (7, 3), (9, 2), (-3, 7)), ((4, -9), (7, 0), (9, 0), (-3, 1)))
        for family, budgets, expected in (
            (ALL, (), ((7, 8), (9, 2), (-3, 5))),
            (MODELS, (0, 0), ((9, 2),)),
            (WORLDS, (1, 0), ((7, 8), (9, 2))),
        ):
            with self.subTest(family=family):
                source = problem(objective, tuple(zip(budgets, costs)))
                rows = tuple((w, score, tuple(dict(frame)[w] for frame in costs[:len(budgets)]))
                             for w, score in objective)
                reflected_rows = tuple((-w, score, cost) for w, score, cost in rows)
                self.assertEqual(finite_score_enumeration(source, family), expected)
                self.assertEqual(scores.target_scores(budgets, rows, family), expected)
                self.assertEqual(scores.target_scores(budgets, reflected_rows, family),
                                 tuple((-w, score) for w, score in expected))
                case = self.fx.prepare(source, reflected_problem(source), family)
                result = self.fx.ask(ONE, 'all-ties', case, family)
                self.assertIsInstance(result, dict)
                self.assertEqual(result['answer'], (9,))
