"""Round 13 regressions at the real gate and isolated replay boundaries."""
from collections.abc import Mapping
from dataclasses import replace
from tempfile import TemporaryDirectory
import unittest

import finite_program
import meta_gate
import meta_gate_registry as registry
import meta_gate_scores as scores
import shift_reason_check
import shift_reason_spec
import test_meta_gate_support as support
from test_meta_gate_round6 import ALL, ONE, problem
from test_meta_gate_support import Fixture, finite_score_enumeration, reflected_problem
from test_shift_check import BUDGET, expr
from test_shift_fibres import generated
from test_shift_reasons import records, report


# A singleton target makes changing only the encoder flip the original K1 verdict.
SINGLETON_TARGET = 1


class Round13(unittest.TestCase):
    def test_scored_sweep_oracle_requires_wire_types_and_labels(self):
        accepted = {0: 0}
        for question, answer in (('one-optimum', False), ('existence', 0.0),
                                 ('all-ties', (False,)), ('bound', 0.0)):
            with self.subTest(question=question):
                self.assertFalse(support.answer_agrees(question, answer, accepted))
        agrees = getattr(support, 'scored_admission_agrees', None)
        self.assertTrue(callable(agrees), 'sweeps must check ordinary admission labels')
        exact = {'answer': 0, 'evidence': 'exact', 'claim': 'exact'}
        self.assertTrue(agrees('bound', exact, accepted, zero=False))
        self.assertFalse(agrees('bound', {**exact, 'claim': 'bounded'}, accepted, zero=False))
        self.assertFalse(agrees('bound', {**exact, 'evidence': 'unchecked'}, accepted, zero=False))
        self.assertFalse(agrees('bound', {**exact, 'gap': 0}, accepted, zero=False))
        self.assertTrue(agrees('bound', {**exact, 'claim': 'bounded', 'gap': 0}, accepted, zero=True))
        self.assertFalse(agrees('bound', {**exact, 'claim': 'bounded', 'gap': False}, accepted, zero=True))

    def test_hard_record_scope_covers_encoder_and_target_relation(self):
        checker = 'nm:hard-record'
        scope = registry.REGISTRY[checker]['scope_function']
        with TemporaryDirectory() as directory:
            # One input per endpoint. Encoder 1 is outside target domain {0}.
            old = generated(directory, sets=({0},), encoding=(1,), target_inputs=SINGLETON_TARGET)
            old_result = report(old)
            self.assertEqual(old_result['status'], 'Refuted')
            old_receipt, = records(old_result, 'K1')
            self.assertEqual(shift_reason_check.validate(old_receipt, budget_work=BUDGET), old_receipt)
            self.assertEqual(old_receipt['certificate']['witness']['obligation'], 'encoder')
            new = {**old, 'encoder': expr(['const', 0])}
            self.assertEqual(report(new)['status'], 'Found')

            frozen = old_receipt['frozen']
            ctx = shift_reason_spec.context(old, frozen, finite_program.Work(BUDGET))
            original = scope(old, frozen, ctx.target)
            with self.subTest(change='encoder'):
                changed_scope = scope(new, frozen, ctx.target)
                self.assertEqual(meta_gate.scope_relation(original, changed_scope), 'changed')
                self.assertNotEqual(original.get('encoder_id'), changed_scope.get('encoder_id'))
                require = meta_gate._make_gate({}.get)
                with self.assertRaisesRegex(meta_gate.MetaMoveRefused, 'scope-changed'):
                    require(checker, 'existence', recorded_scope=original,
                            scope_context=(new, frozen, ctx.target), answer=b'witness',
                            checker_receipt=b'receipt')
            # The target answer universe is identical, but one relation row changes.
            changed = replace(ctx.target, answers=((),))
            with self.subTest(change='target relation'):
                self.assertEqual(meta_gate.scope_relation(original, scope(old, frozen, changed)),
                                 'changed')

    def test_hard_record_receipt_binds_current_candidate(self):
        checker = 'nm:hard-record'
        scope = registry.REGISTRY[checker]['scope_function']
        with TemporaryDirectory() as directory:
            document = generated(directory, sets=({0},), encoding=(1,), target_inputs=SINGLETON_TARGET)
            row, = records(report(document), 'K1')
            different = {**document, 'encoder': expr(['const', 2])}
            other_row, = records(report(different), 'K1')
            self.assertEqual(shift_reason_check.validate(other_row, budget_work=BUDGET), other_row)
            frozen = row['frozen']
            ctx = shift_reason_spec.context(document, frozen, finite_program.Work(BUDGET))
            inputs = (document, frozen, ctx.target)
            current = scope(*inputs)
            canonical = meta_gate._canonical_scope(current)
            verdict = registry.CheckerVerdict(checker, 'accepted', 'existence', ALL, canonical, b'witness')
            # Use an otherwise matching replay and vary only the checked candidate.
            arguments = dict(recorded_scope=current, scope_context=inputs,
                             checker_receipt=b'receipt', answer=b'witness')
            for checked in (None, other_row['candidate_sha256'], row['candidate_sha256']):
                with self.subTest(checked=checked):
                    bound = (verdict._replace(candidate_sha256=checked)
                             if 'candidate_sha256' in verdict._fields else verdict)
                    require = meta_gate._make_gate({}.get, {checker: lambda _: bound}.get)
                    if checked == row['candidate_sha256']:
                        self.assertEqual(require(checker, 'existence', **arguments).get('bound_scope'),
                                         canonical)
                    else:
                        with self.assertRaisesRegex(meta_gate.MetaMoveRefused,
                                                    'checker-verdict-mismatch:candidate_sha256'):
                            require(checker, 'existence', **arguments)
            # A checked counterexample is a positive existence witness without an objective.
            optimum = verdict._replace(question='one-optimum')
            if 'candidate_sha256' in verdict._fields:
                optimum = optimum._replace(candidate_sha256=row['candidate_sha256'])
            require = meta_gate._make_gate({}.get, {checker: lambda _: optimum}.get)
            with self.assertRaisesRegex(meta_gate.MetaMoveRefused, 'certificate-does-not-serve-question'):
                require(checker, 'one-optimum', **arguments)

    def test_source_rejects_two_minimizing_occurrences_sharing_an_id(self):
        fixture = Fixture()
        distinct = problem(((7, 1),))
        repeated = distinct._replace(domain=(7, 7))
        self.assertEqual(finite_score_enumeration(repeated, ALL), ((7, 1), (7, 1)))
        case = fixture.prepare(repeated, reflected_problem(distinct), ALL,
                               target_variant='independent-frame')
        self.assertEqual(fixture.ask(ONE, 'count', case, ALL), 'duplicate-accepted-witness')
        self.assertEqual(fixture.reads, [])

    def test_consumer_binds_versioned_producer_and_definition(self):
        fixture = Fixture()
        source = problem(((7, 1),))
        case = fixture.prepare(source, reflected_problem(source), ALL)

        def checked_bound(version, producer):
            versioned_case = scores.ScoredCase(*(endpoint._replace(producer=version) for endpoint in case))
            require = meta_gate._make_gate({version: producer}.get)
            try:
                return require(ONE, 'bound', family=ALL, score_context=versioned_case,
                               recorded_scope=fixture.pin(ONE, versioned_case, ALL))
            except meta_gate.MetaMoveRefused as refused:
                self.fail(f'valid binding fixture refused: {refused.rule}')

        versioned = 'test:score-producer/1'
        normal = checked_bound(versioned, fixture.producer)
        self.assertEqual(normal['answer'], 1)

        alternate = 'test:alternate-score-producer/2'

        def producer(definition, receipt, family, encoding, side):
            checked = fixture.producer(definition, receipt, family, encoding, side)
            # This fixture's second interpretation assigns a different valid score to the same bytes.
            read = (lambda w: 2 if w == 7 else None) if side == 'source' else (
                lambda: ((), ((-7, 2, ()),)))
            return checked._replace(read=read)

        result = checked_bound(alternate, producer)
        self.assertEqual(result['answer'], 2)
        self.assertEqual(normal['score_scope']['source_sha256'], result['score_scope']['source_sha256'])
        matches = getattr(scores, 'matches_source_definition', None)
        self.assertTrue(callable(matches), 'consumer must have a producer-and-hash binding check')
        expected = dict(producer=versioned, definition=case.source.definition, family=ALL)
        self.assertTrue(matches(normal['score_scope'], **expected))
        self.assertFalse(matches(result['score_scope'], **expected))
        self.assertFalse(matches(normal['score_scope'], **{**expected, 'definition': b'elsewhere'}))

    def test_expected_adapter_errors_are_typed_refusals(self):
        source = problem(((7, 1),))
        fixture = Fixture()
        case = fixture.prepare(source, reflected_problem(source), ALL)

        class BrokenScope(Mapping):
            def __getitem__(self, key):
                fail()
            def __iter__(self):
                return iter(('definition',))
            def __len__(self):
                return 1

        for error in (ValueError, OSError, KeyError, AttributeError, TypeError):
            def fail(*args):
                raise error('fixture adapter failure')

            for stage, rule in (('producer', 'score-source-not-exact'),
                                ('source', 'score-source-not-exact'),
                                ('target', 'score-definition-incomplete')):
                def producer(definition, receipt, family, encoding, side):
                    verdict = fixture.producer(definition, receipt, family, encoding, side)
                    return verdict._replace(read=fail) if side == stage else verdict

                with self.subTest(stage=stage, error=error):
                    require = meta_gate._make_gate(
                        {fixture.PRODUCER: fail if stage == 'producer' else producer}.get)
                    with self.assertRaises(Exception) as caught:
                        require(ONE, 'bound', family=ALL, score_context=case,
                                recorded_scope=fixture.pin(ONE, case, ALL))
                    self.assertIs(type(caught.exception), meta_gate.MetaMoveRefused)
                    self.assertEqual(caught.exception.rule, rule)

            checker = 'zeno-adp:StateChart::solve-within-check'
            for stage, rule in (('replay', 'checker-verdict-refused'), ('scope', 'scope-objects-required')):
                with self.subTest(stage=stage, error=error):
                    require = meta_gate._make_gate({}.get, {checker: fail}.get)
                    with self.assertRaises(Exception) as caught:
                        require(checker, 'existence', answer=b'witness', checker_receipt=b'receipt',
                                current_scope=BrokenScope() if stage == 'scope' else {'definition': 'test'})
                    self.assertIs(type(caught.exception), meta_gate.MetaMoveRefused)
                    self.assertEqual(caught.exception.rule, rule)
