"""Regression cases for registered scored transport, runnable against the round-5 API."""
import itertools
import subprocess
import sys
import unittest
from hashlib import sha256
from pathlib import Path
from types import MappingProxyType
from unittest.mock import patch

import meta_gate
import meta_gate_registry as registry
import meta_gate_scores as scores

BASELINE = not hasattr(scores, 'ScoreEndpoint')
ONE = 'meta-gate:one-to-one-keeps-scores'
TWO = 'meta-gate:two-way-keeps-scores'
ALL = 'all-candidates'
MODELS = 'optimal-in-every-model'
WORLDS = 'within-budget-in-every-world'

if BASELINE:
    from meta_gate_scores import FiniteScoreProblem as P
else:
    from test_meta_gate_support import Fixture, FiniteScoreProblem as P


def problem(rows, conditions=()):
    return P(tuple(x for x, _ in rows), tuple(rows), conditions)


def reflected(p):
    return P(tuple(-x for x in p.domain), tuple((-x, s) for x, s in p.objective),
             tuple((b, tuple((-x, v) for x, v in c)) for b, c in p.conditions))


class RegisteredScoredTransport(unittest.TestCase):
    def setUp(self):
        self.source = problem(((4, 5), (7, 1), (9, 1)))
        if not BASELINE:
            self.fx = Fixture()

    def ask(self, question, *, source=None, target=None, checker=ONE, family=ALL,
            variant=None, side='source', pin='compute', production=False, zero=False, raw=None):
        source = self.source if source is None else source
        target = reflected(source) if target is None else target
        kwargs = dict(family=family, zero_gap_bound=zero)
        if BASELINE:
            decode = tuple((-x, x) for x in dict.fromkeys(source.domain))
            encode = tuple((x, -x) for x in dict.fromkeys(source.domain)) if checker == TWO else None
            case = scores.ScoredCase('fixture', source, target, decode, encode)
            require = meta_gate.require
            scope = scores.scored_scope(case, family)
        else:
            case = self.fx.prepare(source, target, family, variant=variant, side=side,
                                   target_variant='independent-frame' if target != reflected(source) else None)
            require = meta_gate.require if production else self.fx.require
            scope = self.fx.pin(checker, case, family) if pin == 'compute' else None
        if pin == 'compute':
            pin = scope
        try:
            admission = require(checker, question, score_context=case if raw is None else raw,
                                recorded_scope=pin, **kwargs)
        except meta_gate.MetaMoveRefused as error:
            return error.rule
        return admission

    def answer(self, admission):
        self.assertIsInstance(admission, dict)
        return admission.get('answer')

    def test_registered_decoder_supplies_the_licensed_answer(self):
        for question, answer in (('one-optimum', 7), ('all-ties', (7, 9)), ('count', 2),
                                 ('bound', 1), ('existence', 4)):
            with self.subTest(question=question):
                self.assertEqual(self.answer(self.ask(question)), answer)
        bounded = self.ask('bound', checker=TWO, zero=True)
        self.assertEqual(self.answer(bounded), 1)
        self.assertEqual(bounded['gap'], 0)
        empty = problem(())
        for question, answer in (('one-optimum', None), ('all-ties', ()), ('count', 0),
                                 ('bound', None), ('existence', None)):
            with self.subTest(empty=question):
                self.assertIn('answer', self.ask(question, source=empty))
                self.assertEqual(self.ask(question, source=empty)['answer'], answer)
        self.assertEqual(self.ask('bound', source=empty, zero=True), 'score-answer-missing')

    def test_d1_checks_nonminima_and_reports_score_mismatch(self):
        target = reflected(self.source)
        for checker, question in ((ONE, 'one-optimum'), (TWO, 'bound')):
            for witness, old_score in target.objective:
                with self.subTest(checker=checker, witness=witness):
                    mismatch = target._replace(objective=tuple(
                        (w, old_score + 1 if w == witness else value) for w, value in target.objective))
                    self.assertEqual(self.ask(question, target=mismatch, checker=checker), 'score-mismatch')

    def test_decoding_to_a_rejected_candidate_has_its_own_rule(self):
        source = problem(((4, None), (7, 1)))
        target = problem(((-4, 0), (-7, 1)))
        self.assertEqual(self.ask('existence', source=source, target=target), 'score-map-outside-family')

    def test_incomplete_definitions_have_their_own_rule(self):
        for side in ('source', 'target'):
            for obj in ((), ((4, 0),), ((4, 0), (4, 0), (7, 1), (9, 1)),
                        (*self.source.objective, (100, 1))):
                with self.subTest(side=side, obj=obj):
                    bad = self.source._replace(objective=obj)
                    kw = {'source': bad} if side == 'source' else {'target': reflected(bad)}
                    self.assertEqual(self.ask('count', **kw), 'score-definition-incomplete')

    def test_duplicate_accepted_witnesses_refuse_both_scored_declarations(self):
        dup = self.source._replace(domain=(4, *self.source.domain))
        for checker, question in ((ONE, 'count'), (TWO, 'existence')):
            for side in ('source', 'target'):
                with self.subTest(checker=checker, side=side):
                    kw = {'source': dup, 'target': reflected(self.source)} if side == 'source' else {
                        'target': reflected(dup)}
                    self.assertEqual(self.ask(question, checker=checker, **kw),
                                     'duplicate-accepted-witness')

    def test_unregistered_runtime_encoding_is_refused(self):
        selected = registry if BASELINE else self.fx.registry
        entries = {**selected.REGISTRY, ONE: {**selected.REGISTRY[ONE], 'encoding': 'unknown'}}
        for encoding in (None, 'unknown'):
            entries[ONE]['encoding'] = encoding
            with self.subTest(encoding=encoding), patch.object(selected, 'REGISTRY', entries):
                self.assertEqual(self.ask('one-optimum', pin={}), 'score-encoding-not-registered')

    def test_exact_replay_is_an_endpoint_certificate(self):
        for side in ('source', 'target'):
            self.assertEqual(self.answer(self.ask('bound', variant='exact-replay', side=side)), 1)

    def test_legacy_tuple_contexts_are_refused_for_all_scored_questions(self):
        for checker, family, question, values in itertools.product(
                (ONE, TWO), meta_gate.FAMILIES, meta_gate.QUESTIONS, ((0, 1), (0, 0, 1), (1,), ())):
            transport = registry.REGISTRY[checker]['transport']
            if not meta_gate.transport_carries(question, 'positive', transport):
                continue
            for zero in ((False, True) if question == 'bound' else (False,)):
                ordinals = tuple(range(len(values)))
                context = (values, values, ordinals)
                if checker == TWO:
                    context += (ordinals,)
                with self.subTest(checker=checker, family=family, question=question, values=values, zero=zero):
                    self.assertEqual(self.ask(question, checker=checker, family=family, raw=context,
                                              zero=zero), 'score-case-invalid')
        if not BASELINE:
            self.assertEqual(self.fx.ask(ONE, 'count', None, ALL), 'score-context-required')

    def test_exact_endpoint_admissions_are_checked_on_both_sides(self):
        for side in ('source', 'target'):
            for variant in ('unregistered', 'unchecked', 'bounded', 'weak-certificate',
                            'wrong-family', 'wrong-scope', 'unissued-receipt'):
                with self.subTest(side=side, variant=variant):
                    self.assertEqual(self.ask('one-optimum', variant=variant, side=side),
                                     'score-source-not-exact')

    def test_producer_refusals_use_gate_rule_names(self):
        for side in ('source', 'target'):
            for variant in ('producer-refusal', 'reader-refusal'):
                with self.subTest(side=side, variant=variant):
                    self.assertEqual(self.ask('one-optimum', variant=variant, side=side),
                                     'score-source-not-exact')

    def test_altered_target_definition_bytes_are_refused(self):
        target = problem(((-4, 5), (-9, 1)))
        for checker in (ONE, TWO):
            for side in ('source', 'target'):
                with self.subTest(checker=checker, side=side):
                    self.assertEqual(self.ask('bound', checker=checker, target=target,
                                              variant='other-definition', side=side),
                                     'score-encoding-mismatch')

    def test_returned_consistency_pin_can_be_used_again(self):
        first = self.ask('one-optimum')
        self.assertIsInstance(first, dict)
        self.assertIsInstance(first['score_scope'], MappingProxyType)
        if not BASELINE:
            case = self.fx.prepare(self.source, reflected(self.source), ALL)
            encoding = registry.REGISTRY[ONE]['encoding']
            self.assertIn('licensing_statement_sha256', first['score_scope'])
            self.assertEqual(dict(first['score_scope']), {
                'format': 'meta-gate/scored-case/9', 'family': ALL, 'encoding': encoding,
                'licensing_statement_sha256': scores.ENCODINGS[encoding].licensing_statement_sha256,
                'licensing_declaration_sha256': scores.ENCODINGS[encoding].licensing_declaration_sha256,
                'source_sha256': sha256(case.source.definition).hexdigest(),
                'target_sha256': sha256(case.target.definition).hexdigest(),
                'source_producer': case.source.producer, 'target_producer': case.target.producer,
            })
        with self.assertRaises(TypeError):
            first['score_scope']['family'] = MODELS
        self.assertIsInstance(self.ask('one-optimum', pin=first['score_scope']), dict)
        self.assertEqual(self.ask('one-optimum', pin={}), 'scope-changed')
        self.assertEqual(self.ask('one-optimum', pin=None), 'score-scope-required')
        self.assertEqual(self.ask('one-optimum', family=MODELS, pin=first['score_scope']),
                         'scope-changed')
        altered = problem(((4, 6), (7, 1), (9, 1)))
        self.assertEqual(self.ask('one-optimum', source=altered, pin=first['score_scope']),
                         'scope-changed')

    def test_source_is_queried_only_at_decoded_accepted_targets(self):
        source = problem(((4, 3), (7, None), (9, 9)))
        if BASELINE:
            seen = []
            checker = registry.REGISTRY[ONE]
            provider = checker['score_provider']

            def count_enumerations(p, family):
                if p == source:
                    seen.append(p)
                return provider(p, family)

            replacement = {**registry.REGISTRY, ONE: {**checker, 'score_provider': count_enumerations}}
            with patch.object(registry, 'REGISTRY', replacement):
                self.assertIsInstance(self.ask('count', source=source), dict)
            self.assertEqual(seen, [], 'source provider scanned the full source')
        else:
            self.assertEqual(self.answer(self.ask('count', source=source)), 1)
            self.assertEqual(self.fx.reads, [('target', None), ('source', 4), ('source', 9)])

    def test_production_cannot_use_an_unregistered_producer(self):
        self.assertEqual(self.ask('existence', production=True), 'score-source-not-exact')
        if not BASELINE:
            with self.assertRaises(TypeError):
                registry.SCORE_PRODUCERS['test:score-producer'] = self.fx.producer
            with patch.object(registry, 'SCORE_PRODUCERS', self.fx.producers):
                self.assertEqual(self.ask('existence', production=True), 'score-source-not-exact')
            # Rebinding the exported view before the first gate import must be equally inert.
            code = """
import sys
sys.path.insert(0, sys.argv[1])
import meta_gate_registry as registry
assert 'meta_gate' not in sys.modules
def proposed(*args):
    raise RuntimeError('unregistered producer was invoked')

registry.SCORE_PRODUCERS = {'proposed': proposed}
if len(sys.argv) > 2:
    registry._score_producer = registry.SCORE_PRODUCERS.get
try:
    import meta_gate
except RuntimeError as error:
    print(error)
    raise SystemExit(0)
from meta_gate_scores import ENCODINGS, REFLECTED_INTEGER, ScoreEndpoint, ScoredCase, scored_scope
source = ScoreEndpoint('proposed', b'definition', b'receipt')
definition = ENCODINGS[REFLECTED_INTEGER].target_definition(source.definition)
target = ScoreEndpoint('proposed', definition, b'receipt')
case = ScoredCase(source, target)
family = 'all-candidates'
try:
    meta_gate.require('meta-gate:one-to-one-keeps-scores', 'existence', family=family,
                      score_context=case, recorded_scope=scored_scope(case, family, REFLECTED_INTEGER))
except meta_gate.MetaMoveRefused as refusal:
    print(refusal.rule)
"""
            child = subprocess.run([sys.executable, '-I', '-B', '-c', code,
                                    str(Path(__file__).resolve().parent)], capture_output=True, text=True)
            self.assertEqual((child.returncode, child.stdout.strip()), (0, 'score-source-not-exact'),
                             child.stderr)
            child = subprocess.run([sys.executable, '-I', '-B', '-O', '-c', code,
                                    str(Path(__file__).resolve().parent), 'private'],
                                   capture_output=True, text=True)
            self.assertEqual((child.returncode, child.stdout.strip()),
                             (0, 'invalid frozen score producer lookup'), child.stderr)

    def test_world_regret_reference_excludes_rejected_candidates(self):
        p = problem(((4, None), (7, 8), (9, 2)), ((1, ((4, 0), (7, 3), (9, 4))),))
        self.assertEqual(self.answer(self.ask('all-ties', source=p, family=WORLDS)), (9,))

    def test_common_optimum_refuses_a_nonzero_model_budget(self):
        p = problem(((4, 8), (7, 2)), ((0, ((4, 0), (7, 1))),))
        bad = p._replace(conditions=((1, p.conditions[0][1]),))
        self.assertEqual(self.ask('existence', source=p, target=reflected(bad), family=MODELS),
                         'score-definition-incomplete')

    def test_a_rejected_witness_never_receives_a_zero_score(self):
        p = problem(((4, None), (7, -1)))
        self.assertEqual(self.answer(self.ask('all-ties', source=p)), (7,))

    def test_invalid_registry_entry_raises_value_error(self):
        try:
            registry.entry('missing encoding', (ALL,), 'full-enumeration', 'literal-filter',
                           transport='one-to-one-keeps-scores')
        except (AssertionError, ValueError) as error:
            self.assertIs(type(error), ValueError)
        else:
            self.fail('scored entry without an encoding was constructed')


if __name__ == '__main__':
    unittest.main()
