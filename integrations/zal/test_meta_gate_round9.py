"""Regression checks for checked unscored answers and the scored license."""
from pathlib import Path
import subprocess
import sys
from types import MappingProxyType
import unittest
from unittest.mock import Mock

import meta_gate
import meta_gate_registry as registry
from meta_gate_scores import ENCODINGS, REFLECTED_INTEGER
from test_meta_gate_round6 import MODELS, ONE, problem
from test_meta_gate_support import Fixture, finite_score_enumeration, reflected_problem


class Round9(unittest.TestCase):
    def test_unscored_lookup_import_guard_runs_under_optimization(self):
        code = """
import sys
sys.path.insert(0, sys.argv[1])
import meta_gate_registry
meta_gate_registry._unscored_verifier = {'proposed': object()}.get
try:
    import meta_gate
except RuntimeError as error:
    print(error)
"""
        child = subprocess.run([sys.executable, '-I', '-B', '-O', '-c', code,
                                str(Path(__file__).resolve().parent)],
                               capture_output=True, text=True)
        self.assertEqual((child.returncode, child.stdout.strip()),
                         (0, 'invalid frozen unscored verifier lookup'), child.stderr)

    def test_unscored_declaration_without_a_verdict_is_refused(self):
        checker = 'zeno-adp:StateChart::solve-within-check'
        for question, options in (('count', {}), ('bound', {'zero_gap_bound': True})):
            with self.subTest(question=question), self.assertRaises(meta_gate.MetaMoveRefused):
                meta_gate.require(checker, question, **options)

    def test_unscored_verdict_must_bind_the_request(self):
        checker = 'zeno-adp:StateChart::solve-within-check'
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
            with self.subTest(field=field):
                with self.assertRaises(meta_gate.MetaMoveRefused) as refused:
                    require(checker, 'count', **request)
                self.assertEqual(refused.exception.rule, f'checker-verdict-mismatch:{field}')

    def test_unscored_scope_requires_string_keys_and_finite_numbers(self):
        numeric_key = {1: 'frame'}
        string_key = {'1': 'frame'}
        for recorded, current in ((numeric_key, string_key), (string_key, numeric_key),
                                  ({'rows': [numeric_key]}, {'rows': [string_key]})):
            with self.subTest(recorded=recorded, current=current):
                self.assertEqual(meta_gate.scope_relation(recorded, current), 'changed')

        checker = 'zeno-adp:StateChart::solve-within-check'
        verdict = registry.CheckerVerdict(checker, 'accepted', 'count', 'all-candidates',
                                          b'{"1":"frame"}', b'count:2')
        replay = Mock(return_value=verdict)
        require = meta_gate._make_gate({}.get, {checker: replay}.get)
        for scope in (numeric_key, {'rows': [{'score': float('nan')}]},
                      {'score': float('inf')}, {'score': float('-inf')}):
            with self.subTest(scope=scope):
                self.assertEqual(meta_gate.scope_relation(scope, scope), 'changed')
                with self.assertRaises(meta_gate.MetaMoveRefused) as refused:
                    require(checker, 'count', answer=verdict.answer, checker_receipt=b'receipt',
                            current_scope=scope)
                self.assertEqual(refused.exception.rule, 'scope-objects-required')
        # An integer key and its string spelling must not bind the same verdict.
        replay.assert_not_called()

    def test_unscored_scope_binds_the_canonical_json_bytes(self):
        checker = 'zeno-adp:StateChart::solve-within-check'
        scope = MappingProxyType({'z': (True, -2, 1, None), 'a': {'é': 'frame', 'b': 0}})
        verdict = registry.CheckerVerdict(
            checker, 'accepted', 'count', 'all-candidates',
            br'{"a":{"b":0,"\u00e9":"frame"},"z":[true,-2,1,null]}', b'count:2')
        require = meta_gate._make_gate({}.get, {checker: Mock(return_value=verdict)}.get)
        self.assertEqual(require(checker, 'count', answer=verdict.answer, checker_receipt=b'receipt',
                                 current_scope=scope)['answer'], verdict.answer)

    def test_unscored_scope_requires_unicode_scalar_values(self):
        scalar = '\U0001f600'
        pair = '\ud83d\ude00'
        lone = '\ud800'
        checker = 'zeno-adp:StateChart::solve-within-check'
        valid = {scalar: scalar}
        verdict = registry.CheckerVerdict(
            checker, 'accepted', 'count', 'all-candidates',
            br'{"\ud83d\ude00":"\ud83d\ude00"}', b'count:2')
        replay = Mock(return_value=verdict)
        require = meta_gate._make_gate({}.get, {checker: replay}.get)
        request = {'answer': verdict.answer, 'checker_receipt': b'receipt'}
        result = require(checker, 'count', current_scope=valid, **request)
        self.assertEqual(result['answer'], verdict.answer)
        self.assertEqual(meta_gate.scope_relation(valid, valid), 'same')
        replay.assert_called_once_with(b'receipt')
        replay.reset_mock()

        paired_value = {scalar: pair}
        for recorded, current in ((valid, paired_value), (paired_value, valid)):
            with self.subTest(recorded=recorded, current=current):
                self.assertEqual(meta_gate.scope_relation(recorded, current), 'changed')
        for scope in (paired_value, {'rows': [{scalar: 'scalar', pair: 'surrogates'}]},
                      {'rows': [{lone: 'frame'}]}, {'rows': [lone]}):
            with self.subTest(scope=scope):
                with self.assertRaises(meta_gate.MetaMoveRefused) as refused:
                    require(checker, 'count', current_scope=scope, **request)
                self.assertEqual(refused.exception.rule, 'scope-objects-required')
                self.assertEqual(meta_gate.scope_relation(scope, scope), 'changed')
        replay.assert_not_called()

    def test_unscored_scope_numbers_are_interoperable_integers(self):
        checker = 'zeno-adp:StateChart::solve-within-check'
        # RFC 8259 section 6 endpoint, also the expected base-ten bytes on the wire.
        endpoint = b'9007199254740991'
        limit = int(endpoint)
        verdict = registry.CheckerVerdict(
            checker, 'accepted', 'count', 'all-candidates',
            b'{"rows":[-' + endpoint + b',' + endpoint + b']}', b'count:2')
        replay = Mock(return_value=verdict)
        require = meta_gate._make_gate({}.get, {checker: replay}.get)
        request = {'answer': verdict.answer, 'checker_receipt': b'receipt'}
        endpoints = {'rows': (-limit, limit)}
        try:
            result = require(checker, 'count', current_scope=endpoints, **request)
        except meta_gate.MetaMoveRefused as refused:
            self.fail(f'interoperable integer endpoints were refused: {refused.rule}')
        self.assertEqual(result['answer'], verdict.answer)
        self.assertEqual(meta_gate.scope_relation(endpoints, {'rows': [-limit, limit]}), 'same')
        replay.assert_called_once_with(b'receipt')
        replay.reset_mock()
        for value in (limit + 1, -(limit + 1), 1.5):
            with self.subTest(value=value):
                scope = {'rows': [value]}
                self.assertEqual(meta_gate.scope_relation(scope, scope), 'changed')
                with self.assertRaises(meta_gate.MetaMoveRefused) as refused:
                    require(checker, 'count', current_scope=scope, **request)
                self.assertEqual(refused.exception.rule, 'scope-objects-required')
        replay.assert_not_called()

    def test_zero_gap_bound_requires_an_attained_exact_optimum(self):
        checker = 'zeno-adp:StateChart::solve-within-check'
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
        with self.assertRaisesRegex(meta_gate.MetaMoveRefused, 'checker-verdict-mismatch:question'):
            require(checker, 'bound', **request)

    def test_scored_scope_binds_the_licensing_declaration_closure(self):
        source = problem(((0, 0),))
        fixture = Fixture()
        case = fixture.prepare(source, reflected_problem(source), MODELS)
        scope = fixture.pin(ONE, case, MODELS)
        self.assertEqual(scope['format'], 'meta-gate/scored-case/9')
        self.assertIn('licensing_declaration_sha256', scope)
        self.assertEqual(scope['licensing_declaration_sha256'],
                         ENCODINGS[REFLECTED_INTEGER].licensing_declaration_sha256)
        self.assertNotIn('statement_sha256', scope)
        for version in ('meta-gate/scored-case/4', 'meta-gate/scored-case/5',
                        'meta-gate/scored-case/6', 'meta-gate/scored-case/7',
                        'meta-gate/scored-case/8'):
            with self.subTest(version=version):
                old_format = {**scope, 'format': version}
                self.assertEqual(fixture.ask(ONE, 'count', case, MODELS, pin=old_format), 'scope-changed')
        for key in ('licensing_statement_sha256', 'licensing_declaration_sha256'):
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
