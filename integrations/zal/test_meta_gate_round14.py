"""Adoption-review regressions on checked receipt and consumer boundaries."""
import inspect
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock

import finite_program
from finite_evidence import sha
import meta_gate
import meta_gate_registry as registry
import meta_gate_scores as scores
import shift_reason_check
import shift_reason_spec
from test_meta_gate_round6 import MODELS, ONE, WORLDS, problem
from test_meta_gate_support import Fixture, reflected_problem
from test_shift_check import BUDGET, expr
from test_shift_fibres import generated
from test_shift_reasons import records, report


ZERO_REGRET = 'zeno-adp:ZeroRegret::verify'
WITHIN_BUDGET = 'zeno-adp:WithinBudget::verify_for'
# Astra's checked Rust three-world example. No whole plan is optimal in all
# three worlds, but the scan prefix has credit 5 and completes in each world.
THREE_WORLD_BUDGETS = ('0', '0', '0')
SCAN_STEPS = ((2, 3), (1, 0))
SCAN_PREFIX = b'[[2,3],[1,0]]'
SCAN_CREDIT = 5
THREE_WORLD_PLANS = (
    (((2, 0),), (0, 8, 8)),
    (((2, 1),), (8, 0, 8)),
    (((2, 2),), (8, 8, 0)),
    (SCAN_STEPS + ((0, 0),), (0, 0, 2)),
    (SCAN_STEPS + ((0, 1),), (2, 0, 0)),
    (SCAN_STEPS + ((0, 2),), (0, 2, 0)),
)
# The two-step Rust example spends 2 in each world and exits with credit 5.
TWO_STEP_BUDGETS = ('2', '2')
TWO_STEP_PREFIX = b'[[1,0],[0,1]]'
# Model optimality permits zero regret. The world budget permits the second ID's unit regret.
MODEL_BUDGET = 0
WORLD_BUDGET = 1
# First magnitude above the RFC 8259 interoperability range, still a valid ADT value.
WIDE_ADT_VALUE = 1 << 53
SINGLETON_TARGET = 1  # a one-input chart suffices for the K1 encoder witness


def canonical_scope(scope):
    return json.dumps(scope, sort_keys=True, separators=(',', ':')).encode()


class Round14(unittest.TestCase):
    def test_zero_regret_presence_uses_the_checked_prefix(self):
        paths, cost_vectors = zip(*THREE_WORLD_PLANS, strict=True)
        optimal_plans = [{path for path, cost in zip(paths, costs, strict=True) if cost == min(costs)}
                         for costs in zip(*cost_vectors, strict=True)]
        self.assertEqual(set.intersection(*optimal_plans), set())
        prefix_sets = [{path[:size] for path in plans for size in range(len(path) + 1)}
                       for plans in optimal_plans]
        self.assertEqual(set.intersection(*prefix_sets), {(), SCAN_STEPS[:1], SCAN_STEPS})
        self.assertEqual(canonical_scope(SCAN_STEPS), SCAN_PREFIX)
        mapping = getattr(registry, 'robust_prefix_verdicts', None)
        self.assertTrue(callable(mapping), 'ZeroRegret needs a checked prefix projection')
        for prefix in (SCAN_PREFIX, b'[]'):
            with self.subTest(prefix=prefix):
                scope = {'chart': 'three-world', 'world_budgets': THREE_WORLD_BUDGETS}
                verdict = mapping(ZERO_REGRET, canonical_scope(scope), prefix=prefix,
                                  best_credit=SCAN_CREDIT if prefix == SCAN_PREFIX else 0,
                                  count=b'1')['existence']
                replay = Mock(return_value=verdict)
                require = meta_gate._make_gate({}.get, {ZERO_REGRET: replay}.get)
                request = dict(answer=prefix, checker_receipt=b'checked prefix')
                admitted = require(ZERO_REGRET, 'existence', current_scope=scope, **request)
                self.assertEqual(admitted['answer'], prefix)
                replay.assert_called_once_with(b'checked prefix')
                replay.reset_mock()
                for other in (('0', '1', '0'), (), (False, '0', '0'), None):
                    with self.subTest(budgets=other):
                        other_scope = {**scope, 'world_budgets': other}
                        replay.return_value = verdict._replace(scope=canonical_scope(other_scope))
                        with self.assertRaises(meta_gate.MetaMoveRefused) as caught:
                            require(ZERO_REGRET, 'existence', current_scope=other_scope, **request)
                        self.assertEqual(caught.exception.rule, 'zero-world-budgets-required')
                replay.assert_not_called()

    def test_robust_prefix_minimum_is_negative_credit(self):
        mapping = getattr(registry, 'robust_prefix_verdicts', None)
        self.assertTrue(callable(mapping), 'Robust prefixes need a signed numeric projection')
        for checker, budgets, prefix in ((ZERO_REGRET, THREE_WORLD_BUDGETS, SCAN_PREFIX),
                                         (WITHIN_BUDGET, TWO_STEP_BUDGETS, TWO_STEP_PREFIX)):
            with self.subTest(checker=checker):
                scope = {'chart': 'checked fixture', 'world_budgets': budgets}
                verdicts = mapping(checker, canonical_scope(scope), prefix=prefix,
                                   best_credit=SCAN_CREDIT, count=b'1')
                self.assertEqual(verdicts['one-optimum'].optimum_score, -5)
                for question, value in (('one-optimum', prefix), ('count', b'1'),
                                        ('bound', b'-5')):
                    replay = {question.encode(): verdicts[question]}.get
                    require = meta_gate._make_gate({}.get, {checker: replay}.get)
                    admitted = require(checker, question, current_scope=scope, answer=value,
                                       checker_receipt=question.encode())
                    self.assertEqual(admitted['answer'], value)
                require = meta_gate._make_gate(
                    {}.get, {checker: lambda _: verdicts['one-optimum']}.get)
                admitted = require(checker, 'bound', current_scope=scope, answer=prefix,
                                   checker_receipt=b'one-optimum', zero_gap_bound=True)
                self.assertEqual((admitted['answer'], admitted['gap']), (-5, 0))
                self.assertNotIn('all-ties', verdicts)  # Rust returns the count and first, not the list.

        # A producer that enumerates distinct prefixes can apply the same sign to
        # every score. Two credit-5 prefixes tie, while stopping wins no minimum.
        score = registry.robust_prefix_score
        source = problem(((0, score(0)), (1, score(SCAN_CREDIT)), (2, score(SCAN_CREDIT))))
        fixture = Fixture()
        case = fixture.prepare(source, reflected_problem(source), WORLDS)
        maximizing_witnesses = {1, 2}
        optimum = fixture.ask(ONE, 'one-optimum', case, WORLDS)
        self.assertIsInstance(optimum, dict, optimum)
        self.assertIn(optimum['answer'], maximizing_witnesses)
        for question, expected in (('all-ties', maximizing_witnesses),
                                   ('count', len(maximizing_witnesses)), ('bound', -5)):
            with self.subTest(question=question):
                admitted = fixture.ask(ONE, question, case, WORLDS)
                self.assertIsInstance(admitted, dict, admitted)
                answer = admitted['answer']
                if question == 'all-ties':
                    self.assertIsInstance(answer, tuple)
                    answer = set(answer)
                self.assertEqual(answer, expected)

    def test_consumer_binds_family_for_shared_definition_bytes(self):
        # Model optimality keeps only ID 7. A budget of one admits both IDs.
        costs = ((7, 0), (9, 1))
        definitions = {MODELS: problem(((7, 1), (9, 0)), ((MODEL_BUDGET, costs),)),
                       WORLDS: problem(((7, 1), (9, 0)), ((WORLD_BUDGET, costs),))}
        shared = json.dumps(definitions, sort_keys=True, separators=(',', ':')).encode()
        encoded = scores.ENCODINGS[scores.REFLECTED_INTEGER].target_definition(shared)
        fixture = Fixture()
        case = scores.ScoredCase(scores.ScoreEndpoint(fixture.PRODUCER, shared, b'source'),
                                 scores.ScoreEndpoint(fixture.PRODUCER, encoded, b'target'))
        by_family = {}
        for family in (MODELS, WORLDS):
            source = definitions[family]
            original = fixture.prepare(source, reflected_problem(source), family)

            def replay(definition, receipt, checked_family, encoding, side):
                endpoint = getattr(case, side)
                if (definition, receipt, checked_family) != (endpoint.definition, endpoint.receipt, family):
                    return None
                local = getattr(original, side)
                verdict = fixture.producer(local.definition, receipt, checked_family, encoding, side)
                return verdict._replace(recorded_scope=scores.definition_sha256(definition))

            require = meta_gate._make_gate({fixture.PRODUCER: replay}.get)
            try:
                by_family[family] = require(ONE, 'bound', family=family, score_context=case,
                                            recorded_scope=fixture.pin(ONE, case, family))
            except meta_gate.MetaMoveRefused as refused:
                self.fail(f'valid {family} frame refused: {refused.rule}')
        model, world = (by_family[family] for family in (MODELS, WORLDS))
        self.assertEqual((model['answer'], world['answer']), (1, 0))
        self.assertEqual(model['score_scope']['source_sha256'], world['score_scope']['source_sha256'])
        matches = scores.matches_source_definition
        expected = dict(producer=fixture.PRODUCER, definition=case.source.definition)
        if 'family' not in inspect.signature(matches).parameters:
            # Reproduce the wrong acceptance against the old signature.
            self.assertFalse(matches(world['score_scope'], **expected))
        self.assertTrue(matches(model['score_scope'], family=MODELS, **expected))
        self.assertFalse(matches(world['score_scope'], family=MODELS, **expected))
        self.assertTrue(matches(world['score_scope'], family=WORLDS, **expected))

    def test_witness_receipts_serve_existence_only(self):
        for checker in ('zeno-adp:Violation::replay', 'zeno-adp:Refusal::replay',
                        'zeno-adp:Collision::verify', 'zeno-adp:RawModel::check'):
            verdict = registry.CheckerVerdict(checker, 'accepted', 'existence',
                                              'all-candidates', b'{}', b'checked')
            replay = Mock(return_value=verdict)
            require = meta_gate._make_gate({}.get, {checker: replay}.get)
            request = dict(current_scope={}, answer=verdict.answer, checker_receipt=b'existence')
            with self.subTest(checker=checker):
                self.assertEqual(require(checker, 'existence', **request)['answer'], verdict.answer)
                replay.reset_mock()
                for question in (q for q in meta_gate.QUESTIONS if q != 'existence'):
                    with self.assertRaises(meta_gate.MetaMoveRefused) as caught:
                        require(checker, question, **request)
                    self.assertEqual(caught.exception.rule, 'certificate-does-not-serve-question')
                replay.assert_not_called()

    def test_empty_frozen_problem_card_source_is_typed_scope_refusal(self):
        checker = registry.HARD_RECORD
        with TemporaryDirectory() as directory:
            doc = generated(directory, sets=({0},), encoding=(1,), target_inputs=SINGLETON_TARGET)
            row, = records(report(doc), 'K1')
            frozen = row['frozen']
            ctx = shift_reason_spec.context(doc, frozen, finite_program.Work(BUDGET))
            with self.assertRaises(Exception) as caught:
                meta_gate.require(checker, 'existence', recorded_scope={},
                                  scope_context=(doc, {**frozen, 'source': []}, ctx.target))
            self.assertIs(type(caught.exception), meta_gate.MetaMoveRefused)
            self.assertEqual(caught.exception.rule, 'scope-computation-failed')

    def test_hard_record_accepts_wide_canonical_adt_value(self):
        checker = registry.HARD_RECORD
        with TemporaryDirectory() as directory:
            doc = generated(directory, sets=({0},), encoding=(1,), target_inputs=SINGLETON_TARGET)
            path = Path(doc['target']['path'])
            target = json.loads(path.read_bytes())
            target['types']['Answer'] = f'int {WIDE_ADT_VALUE}..={WIDE_ADT_VALUE}'
            target['predicate'] = expr(['eq', ['var', 'y'], ['const', WIDE_ADT_VALUE]])
            path.write_text(json.dumps(target))
            doc['target']['sha256'] = sha(path.read_bytes())
            result = report(doc)
            self.assertEqual(result['status'], 'Refuted')
            row, = records(result, 'K1')
            self.assertEqual(shift_reason_check.validate(row, budget_work=BUDGET), row)
            frozen = row['frozen']
            ctx = shift_reason_spec.context(doc, frozen, finite_program.Work(BUDGET))
            scope = registry.REGISTRY[checker]['scope_function'](doc, frozen, ctx.target)
            self.assertEqual(meta_gate.scope_relation(scope, scope), 'same')
            self.assertEqual(scope['target_answer_universe'], [str(WIDE_ADT_VALUE)])
            verdict = registry.CheckerVerdict(checker, 'accepted', 'existence', 'all-candidates',
                                              canonical_scope(scope), b'checked',
                                              candidate_sha256=row['candidate_sha256'])
            require = meta_gate._make_gate({}.get, {checker: lambda _: verdict}.get)
            admitted = require(checker, 'existence', recorded_scope=scope,
                               scope_context=(doc, frozen, ctx.target), answer=verdict.answer,
                               checker_receipt=b'validated K1')
            self.assertEqual(admitted['bound_scope'], verdict.scope)
