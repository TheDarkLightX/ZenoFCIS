"""Regression checks for checked unscored answers and the scored license."""
import unittest
from unittest.mock import Mock

import meta_gate
import meta_gate_registry as registry
from meta_gate_scores import ENCODINGS, REFLECTED_INTEGER
from test_meta_gate_round6 import MODELS, ONE, problem
from test_meta_gate_support import Fixture, finite_score_enumeration, reflected_problem


class Round9(unittest.TestCase):
    def test_unscored_declaration_without_a_verdict_is_refused(self):
        checker = 'zeno-adp:Quotient::verify'
        for question, options in (('count', {}), ('bound', {'zero_gap_bound': True})):
            with self.subTest(question=question), self.assertRaises(meta_gate.MetaMoveRefused):
                meta_gate.require(checker, question, **options)

    def test_unscored_verdict_must_bind_the_request(self):
        checker = 'zeno-adp:Quotient::verify'
        answer = b'count:2'
        scope = {'definition': 'fixture'}
        receipt = b'verified finite replay'
        expected = registry.CheckerVerdict(checker, 'accepted', 'count', 'all-candidates',
                                           b'{"definition":"fixture"}', answer)
        replay = Mock(return_value=expected)
        require = meta_gate._make_gate({}.get, {checker: replay}.get)
        request = {'answer': answer, 'checker_receipt': receipt, 'current_scope': scope}
        self.assertEqual(require(checker, 'count', **request)['answer'], answer)
        replay.assert_called_once_with(receipt)
        with self.assertRaisesRegex(meta_gate.MetaMoveRefused, 'checker-not-wired'):
            meta_gate.require(checker, 'count', **request)
        with self.assertRaisesRegex(meta_gate.MetaMoveRefused, 'checker-verdict-required'):
            require(checker, 'count', **{**request, 'checker_receipt': expected})
        with self.assertRaisesRegex(meta_gate.MetaMoveRefused, 'scope-objects-required'):
            require(checker, 'count', **{**request, 'current_scope': 'same'})
        for verdict in (None, tuple(expected), expected._replace(status='refused'),
                        expected._replace(status=True)):
            replay.return_value = verdict
            with self.subTest(verdict=verdict), self.assertRaisesRegex(
                meta_gate.MetaMoveRefused, 'checker-verdict-refused'
            ):
                require(checker, 'count', **request)
        for field, value in (('checker', 'other'), ('question', 'all-ties'),
                             ('family', MODELS), ('scope', b'{}'), ('answer', b'count:3'),
                             ('answer', bytearray(answer))):
            replay.return_value = expected._replace(**{field: value})
            with self.subTest(field=field), self.assertRaisesRegex(
                meta_gate.MetaMoveRefused, 'checker-verdict-mismatch'
            ):
                require(checker, 'count', **request)

    def test_zero_gap_bound_requires_an_attained_exact_optimum(self):
        checker = 'zeno-adp:Quotient::verify'
        optimum = b'witness:7'
        expected = registry.CheckerVerdict(checker, 'accepted', 'one-optimum', 'all-candidates',
                                           b'{}', optimum, -2)
        replay = Mock(return_value=expected)
        require = meta_gate._make_gate({}.get, {checker: replay}.get)
        request = {'answer': optimum, 'checker_receipt': b'checked', 'current_scope': {},
                   'zero_gap_bound': True}
        result = require(checker, 'bound', **request)
        self.assertEqual((result['answer'], result['optimum'], result['gap']), (-2, optimum, 0))
        for missing in (None, True, -2.0):
            replay.return_value = expected._replace(optimum_score=missing)
            with self.subTest(missing=missing), self.assertRaisesRegex(
                meta_gate.MetaMoveRefused, 'checker-optimum-required'
            ):
                require(checker, 'bound', **request)
        replay.return_value = expected._replace(question='bound')
        with self.assertRaisesRegex(meta_gate.MetaMoveRefused, 'checker-verdict-mismatch'):
            require(checker, 'bound', **request)

    def test_scored_scope_binds_the_licensing_definition_closure(self):
        source = problem(((0, 0),))
        fixture = Fixture()
        case = fixture.prepare(source, reflected_problem(source), MODELS)
        scope = fixture.pin(ONE, case, MODELS)
        self.assertIn('licensing_definition_sha256', scope)
        self.assertEqual(scope['licensing_definition_sha256'],
                         ENCODINGS[REFLECTED_INTEGER].licensing_definition_sha256)
        self.assertEqual(scope['format'], 'meta-gate/scored-case/5')
        self.assertNotIn('statement_sha256', scope)
        old_format = {**scope, 'format': 'meta-gate/scored-case/4'}
        self.assertEqual(fixture.ask(ONE, 'count', case, MODELS, pin=old_format), 'scope-changed')
        for key in ('licensing_statement_sha256', 'licensing_definition_sha256'):
            with self.subTest(key=key):
                stale = {**scope, key: 'stale'}
                self.assertEqual(fixture.ask(ONE, 'count', case, MODELS, pin=stale), 'scope-changed')

    def test_optimal_in_every_model_checks_both_selected_models(self):
        objective = ((128, 5), (-256, 5), (7, 0), (9, 0))
        conditions = (
            (0, ((128, 0), (-256, 0), (7, 1), (9, 0))),
            (0, ((128, 0), (-256, 0), (7, 0), (9, 1))),
        )
        source = problem(objective, conditions)
        for condition, extra in zip(conditions, (9, 7), strict=True):
            isolated = source._replace(conditions=(condition,))
            self.assertEqual(dict(finite_score_enumeration(isolated, MODELS)),
                             {128: 5, -256: 5, extra: 0})
        self.assertEqual(finite_score_enumeration(source, MODELS), ((128, 5), (-256, 5)))

        fixture = Fixture()
        case = fixture.prepare(source, reflected_problem(source), MODELS)
        result = fixture.ask(ONE, 'all-ties', case, MODELS)
        self.assertIsInstance(result, dict)
        self.assertEqual(result['answer'], (128, -256))
