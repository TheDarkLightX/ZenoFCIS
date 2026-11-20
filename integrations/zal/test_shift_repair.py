"""Offline quality assurance for the opt-in repair report of our open-source shift judge.

The repair report holds a refuted shift's encoder and decoder fixed and says, for each target instance that fails,
which single target answer set passes the most source inputs, and which source inputs still fail under it. Every
verdict comes from the production judge. Expected values below follow from literal tables in the generated controls,
and the minimum is checked against the judge itself on every possible assignment of target answer sets.
"""
from copy import deepcopy
import itertools
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import shift_check as judge
import shift_repair
import shift_witness
from finite_evidence import read_bytes, read_json, sha
from test_shift_check import BUDGET, FIXTURES, expr, problem
from test_shift_witness import capture_cli, shipped_shifts
from zal_notation.core import MAX_BYTES, canonical
from zal_notation.reasoning import MAX_CASES

# Test populations, not production limits. The Boolean control has twelve inputs in four fibres of three (x mod 4),
# one fibre of each kind: passing, fixable with a wrong target answer, conflicting with the best answer kept, and
# conflicting with the best answer changed.
CONTROL_TRUTH = (1, 0, 1, 0, 1, 0, 0, 1, 1, 0, 1, 0)
CONTROL_FIBRES = 4
CONTROL_TARGET = (1, 1, 1, 1)
CONTROL_FAILING = (1, 3, 5, 6, 9, 11)       # inputs whose truth differs from the target answer of their fibre
CONTROL_EXCEPTIONS = (6, 7)                 # the minority input of each conflicting fibre under its best answer
CONTROL_CHANGED = (1, 3)                    # fibres whose best answer differs from the current one
CONTROL_SINGLE_FIBRE = 6                    # six inputs need answer 1 and six need answer 0
# Larger than the whole input domain and than any machine word, to show there is no hidden cap on K.
LARGE_K = 1 << 100
# First mode named on the command line. Since 2.8 a command with no mode runs repair mode (shift_witness.DEFAULT_MODE).
FIRST_CLI = ('--witness-mode', 'first')
# Fields that only feedback modes add or empty. Everything else must match first mode exactly.
FEEDBACK_ONLY = frozenset({'witness_policy', 'failure_counts', 'repair', 'repair_output', 'witness_work', 'total_work',
                           'last_witnesses', 'witness_output'})


def card(path, document):
    path.write_text(json.dumps(document))
    return {'kind': 'problem-card', 'path': str(path), 'sha256': sha(path.read_bytes())}


def table_problem(sets, answers):
    """A witness-search card whose answer set at instance i is the literal list sets[i]."""
    table = ['const', [list(s) for s in sets]]
    return {'schema': 'zal/problem-card/1', 'id': 'control', 'instance_type': 'Input', 'answer_type': 'Answer',
            'types': {'Input': f'int 0..={len(sets) - 1}', 'Answer': f'int 0..={answers - 1}'},
            'predicate': expr(['any', 'a', ['get', table, ['var', 'x']], ['eq', ['var', 'a'], ['var', 'y']]]),
            'semantic_bound': {'steps': 100, 'reason': 'QA table lookup visits fewer than 100 terms'},
            'assumptions': []}


def control(root, target_sets=None, encoder=None, required=('nonvacuity',), truth=CONTROL_TRUTH):
    """The Boolean control: identity decoding, encoder x mod 4 unless another is given."""
    root = Path(root)
    target_sets = [[a] for a in CONTROL_TARGET] if target_sets is None else target_sets
    return {'schema': judge.PROFILE,
            'source': card(root / 'source.json', table_problem([[t] for t in truth], 2)),
            'target': card(root / 'target.json', table_problem(target_sets, 2)),
            'encoder': expr(encoder or ['mod', ['var', 'x'], ['const', CONTROL_FIBRES]]),
            'decoder': {'interface': "g: Y' -> Y", 'program': expr(['var', 'z'])},
            'strength': 'exact', 'required': list(required),
            'semantic_bound': {'steps': 100, 'reason': 'QA encoder and decoder visit fewer than 100 terms'}}


def dependent_control(root, required=()):
    """Three answers, a decoder that reads the input, and two source inputs with no answer at all.

    Source: inputs 0..5; inputs 0..3 accept exactly answer 0, inputs 4 and 5 accept nothing.
    Encoder x div 2 gives fibres {0,1}, {2,3}, {4,5}. Target: every instance answers {0}.
    Decoder (z + x) mod 3, so input x passes with exactly z = (-x) mod 3: 0, 2, 1, 0 for x = 0..3.
    """
    root = Path(root)
    return {'schema': judge.PROFILE,
            'source': card(root / 'source.json', table_problem([[0], [0], [0], [0], [], []], 3)),
            'target': card(root / 'target.json', table_problem([[0], [0], [0]], 3)),
            'encoder': expr(['div', ['var', 'x'], ['const', 2]]),
            'decoder': {'interface': "g: D x Y' -> Y",
                        'program': expr(['mod', ['add', ['var', 'z'], ['var', 'x']], ['const', 3]])},
            'strength': 'exact', 'required': list(required),
            'semantic_bound': {'steps': 100, 'reason': 'QA encoder and decoder visit fewer than 100 terms'}}


def repair(document, k=LARGE_K, budget=BUDGET):
    return judge.check(document, budget_work=budget, witness_mode='repair', witnesses=k)


def detail(result):
    return result['evidence_card']['evidence']


def without_feedback(value):
    """Remove only the fields that feedback modes add; diagnostic rows are emptied by every opt-in mode."""
    if type(value) is dict:
        return {k: ([] if k == 'rows' else without_feedback(v)) for k, v in value.items() if k not in FEEDBACK_ONLY}
    if type(value) is list:
        return [without_feedback(v) for v in value]
    return value


def failing_inputs(document):
    """Distinct failing inputs under the current target, from the judge's own stage-1 first-k witnesses."""
    result = judge.check(document, budget_work=BUDGET, witness_mode='first-k', witnesses=LARGE_K)
    return result['status'], sorted({w['input'] for w in result['failures']})


class RepairReportTests(unittest.TestCase):
    def test_planted_fibres_give_the_exact_report(self):
        with tempfile.TemporaryDirectory() as tmp:
            document = control(tmp)
            original = deepcopy(document)
            first = judge.check(document, budget_work=BUDGET, witness_mode='first')
            result = repair(document)
            self.assertEqual(document, original)
            self.assertEqual(result['status'], 'Refuted')
            self.assertEqual(result['status'], first['status'])
            self.assertEqual(result['failures'], first['failures'])
            self.assertEqual(result['rows'], [])
            report = detail(result)['repair']
            self.assertTrue(report['completed'])
            self.assertEqual(report['fibres'], {'total': CONTROL_FIBRES, 'failing': 3, 'conflicting': 2, 'changed': 2})
            self.assertEqual(report['inputs'], {'failing': len(CONTROL_FAILING), 'exceptions': len(CONTROL_EXCEPTIONS),
                                                'unencodable': 0, 'single_fibre_exceptions': CONTROL_SINGLE_FIBRE})
            self.assertEqual(report['target_changes'], {'count': 2, 'complete': True, 'listed': [
                {'encoded': 1, 'first_input': 1, 'size': 3, 'failing': 3, 'exceptions': 0, 'current': [1], 'best': [0]},
                {'encoded': 3, 'first_input': 3, 'size': 3, 'failing': 2, 'exceptions': 1, 'current': [1], 'best': [0]}]})
            self.assertEqual(report['exceptions'], {'count': 2, 'complete': True, 'listed_through': None, 'last': 7, 'listed': [
                {'input': 6, 'encoded': 2, 'best': [1], 'passes_with': [[0]]},
                {'input': 7, 'encoded': 3, 'best': [0], 'passes_with': [[1]]}]})
            self.assertEqual(detail(result)['failure_counts'],
                             {'C1': len(CONTROL_FAILING), 'C2': 0, 'decoder': 0, 'encoder': 0, 'nonvacuity': 0})
            self.assertEqual(failing_inputs(document), ('Refuted', list(CONTROL_FAILING)))

    def test_lists_are_the_k_smallest_and_totals_stay_exact(self):
        with tempfile.TemporaryDirectory() as tmp:
            document = control(tmp)
            for k in (1, 2, 3, len(CONTROL_TRUTH), LARGE_K):
                result = repair(document, k)
                report = detail(result)['repair']
                self.assertEqual(report['exceptions']['count'], len(CONTROL_EXCEPTIONS), k)
                self.assertEqual([e['input'] for e in report['exceptions']['listed']], list(CONTROL_EXCEPTIONS[:k]), k)
                self.assertEqual(report['exceptions']['complete'], k >= len(CONTROL_EXCEPTIONS), k)
                self.assertEqual(report['exceptions']['listed_through'],
                                 None if k >= len(CONTROL_EXCEPTIONS) else CONTROL_EXCEPTIONS[k - 1], k)
                # The last exception is named at every K: nothing after it in source order is an exception.
                self.assertEqual(report['exceptions']['last'], CONTROL_EXCEPTIONS[-1], k)
                self.assertEqual(report['target_changes']['count'], len(CONTROL_CHANGED), k)
                self.assertEqual([c['encoded'] for c in report['target_changes']['listed']], list(CONTROL_CHANGED[:k]), k)
                self.assertEqual(report['target_changes']['complete'], k >= len(CONTROL_CHANGED), k)
                size = detail(result)['repair_output']
                self.assertEqual(size['entry_bound'], 2 * min(k, len(CONTROL_TRUTH)))
                self.assertEqual(size['entries'], min(k, len(CONTROL_EXCEPTIONS)) + min(k, len(CONTROL_CHANGED)))
                self.assertEqual(size['canonical_bytes'], len(canonical(report).encode()))
                self.assertEqual(size['exchange_byte_bound'], MAX_BYTES)
                self.assertEqual(detail(result)['witness_policy']['mode'], 'repair')
                self.assertEqual(detail(result)['witness_policy']['witnesses'], k)

    def test_exception_count_is_the_minimum_over_every_target_by_the_judge(self):
        # Every assignment of an answer set (empty, {0}, {1} or {0,1}) to each of the four target instances is run
        # through the production judge. Its smallest count of failing inputs must equal the reported exceptions.
        subsets = ([], [0], [1], [0, 1])
        for required in (('nonvacuity',), ()):
            with tempfile.TemporaryDirectory() as tmp, self.subTest(required=required):
                reported = detail(repair(control(tmp, required=required)))['repair']
                fewest = None
                for assignment in itertools.product(subsets, repeat=CONTROL_FIBRES):
                    _, failing = failing_inputs(control(tmp, target_sets=assignment, required=required))
                    fewest = len(failing) if fewest is None else min(fewest, len(failing))
                self.assertEqual(reported['inputs']['exceptions'], fewest)
                self.assertEqual(fewest, len(CONTROL_EXCEPTIONS))

    def test_applying_the_report_gives_a_shift_the_judge_finds(self):
        with tempfile.TemporaryDirectory() as tmp:
            report = detail(repair(control(tmp)))['repair']
            sets = [[a] for a in CONTROL_TARGET]
            for change in report['target_changes']['listed']:
                sets[change['encoded']] = change['best']
            # Send each exception to a fresh target instance that answers what the exception passes with.
            listed = report['exceptions']['listed']
            encoder = ['mod', ['var', 'x'], ['const', CONTROL_FIBRES]]
            for rank, entry in enumerate(listed):
                sets.append(entry['passes_with'][0])
                encoder = ['if', ['eq', ['var', 'x'], ['const', entry['input']]], ['const', CONTROL_FIBRES + rank], encoder]
            repaired = control(tmp, target_sets=sets, encoder=encoder)
            self.assertEqual(judge.check(repaired, budget_work=BUDGET, witness_mode='first')['status'], 'Found')
            # Dropping any one exception or any one target change leaves a refuted shift: nothing listed is spare.
            for rank in range(len(listed)):
                partial = ['mod', ['var', 'x'], ['const', CONTROL_FIBRES]]
                for other, entry in enumerate(listed):
                    if other != rank:
                        partial = ['if', ['eq', ['var', 'x'], ['const', entry['input']]], ['const', CONTROL_FIBRES + other], partial]
                self.assertEqual(judge.check(control(tmp, target_sets=sets, encoder=partial), budget_work=BUDGET, witness_mode='first')['status'], 'Refuted')
            for change in report['target_changes']['listed']:
                undone = [list(s) for s in sets]
                undone[change['encoded']] = change['current']
                self.assertEqual(judge.check(control(tmp, target_sets=undone, encoder=encoder), budget_work=BUDGET, witness_mode='first')['status'], 'Refuted')

    def test_input_dependent_decoder_empty_answer_sets_and_ties(self):
        with tempfile.TemporaryDirectory() as tmp:
            # Exact strength without nonvacuity: the empty answer set is the best answer where the source has none.
            report = detail(repair(dependent_control(tmp)))['repair']
            self.assertEqual(report['inputs'], {'failing': 4, 'exceptions': 2, 'unencodable': 0, 'single_fibre_exceptions': 4})
            self.assertEqual(report['fibres'], {'total': 3, 'failing': 3, 'conflicting': 2, 'changed': 1})
            self.assertEqual(report['target_changes']['listed'], [
                {'encoded': 2, 'first_input': 4, 'size': 2, 'failing': 2, 'exceptions': 0, 'current': [0], 'best': []}])
            # Ties keep the current answer: each of the first two fibres has one input passing with 0 and one without.
            self.assertEqual(report['exceptions']['listed'], [
                {'input': 1, 'encoded': 0, 'best': [0], 'passes_with': [[2]]},
                {'input': 2, 'encoded': 1, 'best': [0], 'passes_with': [[1]]}])
            # With nonvacuity required nothing passes for the inputs without a source answer.
            strict = detail(repair(dependent_control(tmp, required=('nonvacuity',))))['repair']
            self.assertEqual(strict['inputs']['exceptions'], 4)
            self.assertEqual(strict['target_changes']['count'], 0)
            self.assertEqual(strict['exceptions']['listed'][2:], [
                {'input': 4, 'encoded': 2, 'best': [0], 'passes_with': []},
                {'input': 5, 'encoded': 2, 'best': [0], 'passes_with': []}])

    def test_unencodable_inputs_are_exceptions_no_target_can_repair(self):
        with tempfile.TemporaryDirectory() as tmp:
            # Input 11 is sent outside the target domain; the rest keep x mod 4.
            encoder = ['if', ['eq', ['var', 'x'], ['const', 11]], ['const', CONTROL_FIBRES], ['mod', ['var', 'x'], ['const', CONTROL_FIBRES]]]
            document = control(tmp, encoder=encoder)
            first = judge.check(document, budget_work=BUDGET, witness_mode='first')
            result = repair(document)
            self.assertEqual(result['status'], first['status'])
            self.assertEqual(result['failures'], first['failures'])
            report = detail(result)['repair']
            self.assertEqual(report['inputs']['unencodable'], 1)
            # Fibre 3 is now inputs 3 and 7, a tie that keeps the current answer 1, so input 3 is its exception;
            # input 6 is the exception of fibre 2 as before; input 11 has no fibre at all.
            self.assertEqual([e['input'] for e in report['exceptions']['listed']], [3, 6, 11])
            self.assertEqual(report['exceptions']['last'], 11)
            self.assertEqual(report['inputs']['exceptions'], 3)
            self.assertEqual(report['target_changes']['listed'], [
                {'encoded': 1, 'first_input': 1, 'size': 3, 'failing': 3, 'exceptions': 0, 'current': [1], 'best': [0]}])
            self.assertEqual(report['exceptions']['listed'][-1],
                             {'input': 11, 'encoder_fault': 'encoder-output-outside-target-domain', 'passes_with': [[0]]})
            # The single-fibre figure counts an unplaced input as an exception too, as `exceptions` does: of the
            # eleven placed inputs six need answer 1 and five need answer 0, so five fail, plus input 11.
            self.assertEqual(report['inputs']['single_fibre_exceptions'], 6)

    def test_inputs_the_encoder_cannot_place_are_decoded_only_when_listed(self):
        # Measured on the unguided engine's candidates: most refuted ones place no input at all, and a decoder
        # that reads the input was then run for every input and answer to no purpose. Now nothing is decoded for
        # an unplaced input unless it is one of the K listed exceptions.
        with tempfile.TemporaryDirectory() as tmp:
            document = dependent_control(tmp)
            document['encoder'] = expr(['const', 7])           # outside the target domain 0..2 for every input
            first = judge.check(document, budget_work=BUDGET, witness_mode='first')
            for k, listed in ((1, 1), (2, 2), (LARGE_K, 6)):
                result = repair(document, k)
                self.assertEqual(result['status'], first['status'])
                self.assertEqual(result['failures'], first['failures'])
                report = detail(result)['repair']
                self.assertEqual(report['fibres'], {'total': 0, 'failing': 0, 'conflicting': 0, 'changed': 0})
                self.assertEqual(report['inputs'], {'failing': 6, 'exceptions': 6, 'unencodable': 6, 'single_fibre_exceptions': 6})
                self.assertEqual(len(report['exceptions']['listed']), listed)
                # Three answers per listed input, and one slot per listed input and option (three answers, the empty set).
                self.assertEqual(report['work']['decodings'], 3 * listed, k)
                self.assertEqual(report['work']['option_slots'], 4 * listed, k)
                coverage = detail(result)['coverage']
                self.assertEqual(coverage['witness_work'],
                                 len(shift_witness.FAILURE_OBLIGATIONS) * (coverage['visited_inputs'] + 1)
                                 + report['work']['option_slots'] + report['work']['fibre_slots'] + report['work']['decoder_work'])
            # Inputs 0..3 pass with answers 0, 2, 1, 0 as in the placed control; inputs 4 and 5 with the empty set.
            self.assertEqual([e['passes_with'] for e in report['exceptions']['listed']],
                             [[[0]], [[2]], [[1]], [[0]], [[]], [[]]])

    def test_found_shift_reports_nothing_to_repair(self):
        with tempfile.TemporaryDirectory() as tmp:
            truth = tuple(CONTROL_TARGET[x % CONTROL_FIBRES] for x in range(len(CONTROL_TRUTH)))
            result = repair(control(tmp, truth=truth))
            self.assertEqual(result['status'], 'Found')
            report = detail(result)['repair']
            self.assertEqual(report['reason'], 'nothing-to-repair')
            self.assertNotIn('fibres', report)  # no alternative-answer matrix was computed
            self.assertEqual(report['inputs']['failing'], 0)
            self.assertEqual(report['inputs']['exceptions'], 0)
            self.assertEqual(report['target_changes'], {'count': 0, 'complete': True, 'listed': []})
            self.assertEqual(report['exceptions'], {'count': 0, 'complete': True, 'listed_through': None, 'last': None, 'listed': []})


class RepairVerdictAndMeterTests(unittest.TestCase):
    def test_every_shipped_card_has_the_first_mode_verdict_and_fields(self):
        cases = 0
        for path, schema in shipped_shifts():
            run = judge.candidates if schema.endswith('candidates/1') else judge.check_path
            try:
                first = run(path, budget_work=BUDGET, witness_mode='first')
            except ValueError as refusal:
                for k in (1, LARGE_K):
                    with self.subTest(path=path, k=k), self.assertRaises(ValueError) as again:
                        run(path, budget_work=BUDGET, witness_mode='repair', witnesses=k)
                    self.assertEqual(str(again.exception), str(refusal))
                cases += 1
                continue
            for k in (1, LARGE_K):
                with self.subTest(path=path, k=k):
                    result = run(path, budget_work=BUDGET, witness_mode='repair', witnesses=k)
                    self.assertEqual(result['status'], first['status'])
                    self.assertEqual(canonical(without_feedback(result)), canonical(without_feedback(first)))
                    children = [r['result'] for r in result['candidates']] if 'candidates' in result else [result]
                    for child in children:
                        evidence = child['evidence_card']['evidence']
                        if 'repair' in evidence:
                            # The report's own reading of the current target must reproduce the judge's failures.
                            self.assertNotEqual(evidence['repair'].get('reason'), 'tabulation-disagrees-with-judge')
                            self.assertEqual(evidence['repair']['completed'], evidence['coverage']['completed'])
                            if evidence['repair']['completed']:
                                inputs = evidence['repair']['inputs']
                                self.assertLessEqual(inputs['exceptions'], inputs['failing'])
                                # The judge refutes exactly when some input fails; the report counts the same inputs.
                                self.assertEqual(inputs['failing'] > 0, child['status'] == 'Refuted')
            cases += 1
        self.assertEqual(cases, sum(1 for _ in shipped_shifts()))

    def test_first_mode_output_has_no_repair_fields(self):
        with tempfile.TemporaryDirectory() as tmp:
            for options in ({'witness_mode': 'first'},):
                evidence = detail(judge.check(control(tmp), budget_work=BUDGET, **options))
                self.assertTrue(FEEDBACK_ONLY.isdisjoint(evidence))
                self.assertTrue(FEEDBACK_ONLY.isdisjoint(evidence['coverage']))

    def test_reporting_work_formula_and_untouched_verification_meter(self):
        with tempfile.TemporaryDirectory() as tmp:
            # Two answers decoded once each; three answers decoded for each of six inputs.
            for build, answers, decodings in ((control, 2, 2), (dependent_control, 3, 18)):
                document = build(tmp)
                first = judge.check(document, budget_work=BUDGET, witness_mode='first')
                result = repair(document)
                coverage = detail(result)['coverage']
                self.assertEqual(coverage['work'], detail(first)['coverage']['work'])
                work = detail(result)['repair']['work']
                visited = coverage['visited_inputs']
                fibres = detail(result)['repair']['fibres']['total']
                # One slot per input and option (each single answer, and the empty set); one per fibre and one for
                # the single-fibre baseline; the decoder's own steps for each decoding the report needs.
                self.assertEqual(work['option_slots'], visited * (answers + 1))
                self.assertEqual(work['fibre_slots'], fibres + 1)
                self.assertEqual(work['decodings'], decodings)
                self.assertEqual(work['limit'], BUDGET)
                self.assertEqual(coverage['witness_work'],
                                 len(shift_witness.FAILURE_OBLIGATIONS) * (visited + 1)
                                 + work['option_slots'] + work['fibre_slots'] + work['decoder_work'])
                self.assertEqual(coverage['total_work'], coverage['work'] + coverage['witness_work'])
            # Identity decoding of two answers, independent of the input: two decodings of one step each.
            self.assertEqual(detail(repair(control(tmp)))['repair']['work']['decoder_work'], 2)

    def test_verdict_is_preserved_at_every_work_boundary_and_no_partial_table_is_classified(self):
        with tempfile.TemporaryDirectory() as tmp:
            document = control(tmp)
            used = detail(judge.check(document, budget_work=BUDGET, witness_mode='first'))['coverage']['work']
            for budget in range(used + 1):
                first = judge.check(document, budget_work=budget, witness_mode='first')
                result = repair(document, budget=budget)
                self.assertEqual(result['status'], first['status'], budget)
                self.assertEqual(result['failures'], first['failures'], budget)
                self.assertEqual(result['checked_parts'], first['checked_parts'], budget)
                for field, value in detail(first)['coverage'].items():
                    self.assertEqual(detail(result)['coverage'][field], value, (budget, field))
                # Every reporting charge, the per-input bookkeeping included, stays inside the caller's allowance.
                self.assertLessEqual(detail(result)['coverage']['witness_work'], budget, budget)
                if not detail(result)['coverage']['completed']:
                    self.assertEqual(detail(result)['repair'], {'completed': False, 'reason': 'verification-incomplete'})
                    self.assertIsNone(detail(result)['failure_counts'])
            self.assertFalse(detail(repair(document, budget=used - 1))['coverage']['completed'])

    def test_reporting_allowance_exhaustion_withholds_the_report_and_keeps_the_verdict(self):
        with tempfile.TemporaryDirectory() as tmp:
            document = dependent_control(tmp)
            # The current target answers 0 everywhere, so verification decodes only z = 0, which is one cheap branch.
            # The report must also decode z = 1 and z = 2, made costly here by a sum over a literal range.
            costly = ['sum', 'i', ['range', ['const', 0], ['const', 40]], ['var', 'i']]
            document['decoder']['program'] = expr(['if', ['eq', ['var', 'z'], ['const', 0]],
                                                   ['mod', ['var', 'x'], ['const', 3]],
                                                   ['mod', ['add', costly, ['var', 'x']], ['const', 3]]])
            document['semantic_bound'] = {'steps': 1000, 'reason': 'QA decoder sums forty terms'}
            first = judge.check(document, budget_work=BUDGET, witness_mode='first')
            used = detail(first)['coverage']['work']
            ample = repair(document)
            self.assertTrue(detail(ample)['repair']['completed'])
            self.assertGreater(detail(ample)['repair']['work']['decoder_work'], used)
            tight = repair(document, budget=used)
            self.assertEqual(tight['status'], first['status'])
            self.assertEqual(tight['failures'], judge.check(document, budget_work=used, witness_mode='first')['failures'])
            self.assertTrue(detail(tight)['coverage']['completed'])
            self.assertEqual(detail(tight)['coverage']['work'], used)
            self.assertEqual(detail(tight)['repair'], {'completed': False, 'reason': 'reporting-allowance-exhausted'})
            # One call: reporting work is at most the caller's allowance, and total work at most twice it.
            self.assertLessEqual(detail(tight)['coverage']['witness_work'], used)
            self.assertLessEqual(detail(tight)['coverage']['total_work'], 2 * used)

    def test_invalid_repair_arguments_are_refused_by_name(self):
        with tempfile.TemporaryDirectory() as tmp:
            document = control(tmp)
            # Since 2.8 an omitted K (None) takes shift_witness.DEFAULT_REPAIR_WITNESSES; test_shift_default checks it.
            for k in (0, -1, True, 1.0):
                with self.subTest(k=k), self.assertRaisesRegex(ValueError, 'positive.*witnesses'):
                    judge.check(document, budget_work=BUDGET, witness_mode='repair', witnesses=k)
            with self.assertRaisesRegex(ValueError, 'witness-seed'):
                judge.check(document, budget_work=BUDGET, witness_mode='repair', witnesses=1, witness_seed=0)


class RepairReplayAndCliTests(unittest.TestCase):
    def test_replay_reproduces_the_report_and_refuses_mismatches_by_name(self):
        with tempfile.TemporaryDirectory() as tmp:
            document = control(tmp)
            result = repair(document, 1)
            evidence = deepcopy(result['evidence_card'])
            self.assertEqual(judge.replay(document, evidence, budget_work=BUDGET, witness_mode='repair', witnesses=1), result)
            self.assertEqual(evidence, result['evidence_card'])
            for other in ({'witness_mode': 'first'}, {'witness_mode': 'first-k', 'witnesses': 1},
                          {'witness_mode': 'random', 'witness_seed': 0}):
                with self.subTest(other=other), self.assertRaisesRegex(ValueError, 'witness-mode mismatch'):
                    judge.replay(document, evidence, budget_work=BUDGET, **other)
            with self.assertRaisesRegex(ValueError, 'witnesses mismatch'):
                judge.replay(document, evidence, budget_work=BUDGET, witness_mode='repair', witnesses=2)
            tampered = deepcopy(evidence)
            tampered['evidence']['repair']['inputs']['exceptions'] = 0
            with self.assertRaisesRegex(ValueError, 'evidence replay mismatch'):
                judge.replay(document, tampered, budget_work=BUDGET, witness_mode='repair', witnesses=1)
            stored = judge.check(document, budget_work=BUDGET, witness_mode='first-k', witnesses=1)['evidence_card']
            with self.assertRaisesRegex(ValueError, 'witness-mode mismatch'):
                judge.replay(document, stored, budget_work=BUDGET, witness_mode='repair', witnesses=1)

    def test_cli_matches_the_keyword_interface_and_replays(self):
        for filename, schema, run in (('T1.json', judge.PROFILE, judge.check_path),
                                      ('T4.json', 'zal/shift-candidates/1', judge.candidates)):
            path = FIXTURES / filename
            options = ('--witness-mode', 'repair', '--witnesses', '3')
            expected = run(path, budget_work=BUDGET, witness_mode='repair', witnesses=3)
            code, outputs = capture_cli(path, schema, options)
            self.assertEqual(code, {'Found': 0, 'Refuted': 1, 'Unknown': 2}[expected['status']])
            self.assertEqual(json.loads(outputs['stdout']), expected)
            self.assertEqual(outputs['result.json'], (canonical(expected) + '\n').encode())
            with tempfile.TemporaryDirectory() as tmp:
                evidence_path = Path(tmp) / 'evidence.json'
                evidence_path.write_bytes(outputs['evidence.json'])
                replayed_code, replayed = capture_cli(path, schema, (*options, '--replay', str(evidence_path)))
                self.assertEqual((replayed_code, replayed), (code, outputs))
                bad_code, bad = capture_cli(path, schema, ('--witness-mode', 'first-k', '--witnesses', '3',
                                                           '--replay', str(evidence_path)))
                self.assertEqual(bad_code, 2)
                self.assertIn('witness-mode mismatch', json.loads(bad['stderr'])['reason'])
        # Since 2.8 repair mode with no K takes the K registered in H1d and H1e (shift_witness.DEFAULT_REPAIR_WITNESSES).
        code, outputs = capture_cli(FIXTURES / 'T1.json', judge.PROFILE, ('--witness-mode', 'repair'))
        self.assertEqual(code, 1)
        self.assertEqual(json.loads(outputs['evidence.json'])['evidence']['witness_policy']['witnesses'], 4)


def sets_control(root, name, source_sets, target_sets, answers, encoder, decoder=None, interface="g: Y' -> Y",
                 strength='exact', required=('nonvacuity',)):
    """A small control from literal answer sets, in its own folder."""
    folder = Path(root) / name
    folder.mkdir()
    return {'schema': judge.PROFILE,
            'source': card(folder / 'source.json', table_problem(source_sets, answers)),
            'target': card(folder / 'target.json', table_problem(target_sets, answers)),
            'encoder': expr(encoder),
            'decoder': {'interface': interface, 'program': expr(['var', 'z'] if decoder is None else decoder)},
            'strength': strength, 'required': list(required),
            'semantic_bound': {'steps': 100, 'reason': 'QA encoder and decoder visit fewer than 100 terms'}}


def oversize_control(root):
    """Every input unplaced, each passing with every one of many target answers: a complete report is too large.

    The input count is the profile's whole finite-case allowance. The answer count is the smallest for which the
    `passes_with` lists of all inputs alone exceed the shared exchange bound; nothing here is a tuning choice.
    """
    root = Path(root)
    answers = 1
    while MAX_CASES * len(canonical([[a] for a in range(answers)])) <= MAX_BYTES:
        answers += 1
    source = problem(['const', True], input_type=f'int 0..={MAX_CASES - 1}', answer_type='int 0..=0')
    target = problem(['eq', ['var', 'y'], ['const', 0]], input_type='int 0..=0', answer_type=f'int 0..={answers - 1}')
    document = {'schema': judge.PROFILE, 'source': card(root / 'source.json', source),
                'target': card(root / 'target.json', target),
                'encoder': expr(['const', 1]),                      # outside the one-instance target domain
                'decoder': {'interface': "g: Y' -> Y", 'program': expr(['const', 0])},
                'strength': 'exact', 'required': ['nonvacuity'],
                'semantic_bound': {'steps': 100, 'reason': 'QA encoder and decoder are single constants'}}
    (root / 'shift.json').write_text(json.dumps(document))
    return document, answers


def listed_work(listed, answers):
    """Reporting work of the oversize control with `listed` exceptions: bookkeeping, option slots, the single-fibre
    slot, and one one-step decoding per target answer (the decoder does not read the input)."""
    return len(shift_witness.FAILURE_OBLIGATIONS) * (MAX_CASES + 1) + listed * (answers + 1) + 1 + answers


def manifest(root, name, entries, budget):
    path = Path(root) / name
    path.write_text(json.dumps({'schema': 'zal/shift-candidates/1', 'candidates': [
        {'id': identity, 'path': str(shift), 'budget_work': budget} for identity, shift in entries]}))
    return path


class RepairReportingFailureTests(unittest.TestCase):
    """A reporting failure never changes a verdict or loses reporting work; it is withheld by name."""

    def test_an_oversized_report_is_withheld_by_name_and_the_verdict_and_work_stand(self):
        with tempfile.TemporaryDirectory() as tmp:
            document, answers = oversize_control(tmp)
            first = judge.check(document, budget_work=BUDGET, witness_mode='first')
            self.assertEqual(first['status'], 'Refuted')
            result = repair(document, MAX_CASES)
            self.assertEqual(result['status'], first['status'])
            self.assertEqual(result['failures'], first['failures'])
            self.assertEqual(result['checked_parts'], first['checked_parts'])
            self.assertEqual(detail(result)['repair'], {'completed': False, 'reason': 'report-exceeds-exchange-bound'})
            self.assertEqual(detail(result)['repair_output']['entries'], 0)
            self.assertEqual(detail(result)['coverage']['work'], detail(first)['coverage']['work'])
            self.assertEqual(detail(result)['coverage']['witness_work'], listed_work(MAX_CASES, answers))
            self.assertEqual(detail(result)['failure_counts']['encoder'], MAX_CASES)
            self.assertTrue(shift_repair.fits(result))
            # A short list of the same report fits and is given.
            self.assertTrue(detail(repair(document, 1))['repair']['completed'])

    def test_the_size_boundary_is_exact_and_every_result_on_either_side_fits(self):
        with tempfile.TemporaryDirectory() as tmp:
            document, _ = oversize_control(tmp)
            first = judge.check(document, budget_work=BUDGET, witness_mode='first')
            low, high = 1, MAX_CASES                                # given at 1, withheld at the whole domain
            while high - low > 1:
                middle = (low + high) // 2
                result = repair(document, middle)
                self.assertEqual(result['status'], first['status'], middle)
                self.assertTrue(shift_repair.fits(result), middle)
                if detail(result)['repair']['completed']:
                    low = middle
                else:
                    self.assertEqual(detail(result)['repair']['reason'], 'report-exceeds-exchange-bound')
                    high = middle
            given, withheld = repair(document, low), repair(document, high)
            self.assertTrue(detail(given)['repair']['completed'])
            self.assertEqual(len(detail(given)['repair']['exceptions']['listed']), low)
            self.assertFalse(detail(withheld)['repair']['completed'])
            # The largest result that is given is within one exception entry of the exchange bound.
            entry = len(canonical(detail(given)['repair']['exceptions']['listed'][-1]))
            self.assertGreater(len(canonical(given)) + entry + 1, MAX_BYTES - entry)
            self.assertLessEqual(len(canonical(given)), MAX_BYTES)

    def test_oversized_reports_in_a_candidate_list_keep_every_verdict_and_charge(self):
        with tempfile.TemporaryDirectory() as tmp:
            _, answers = oversize_control(tmp)
            shift = Path(tmp) / 'shift.json'
            one = manifest(tmp, 'one.json', [('only', shift)], BUDGET)
            first = judge.candidates(one, budget_work=BUDGET, witness_mode='first')
            self.assertEqual(first['status'], 'Refuted')
            code, output = capture_cli(one, 'zal/shift-candidates/1',
                                       ('--witness-mode', 'repair', '--witnesses', str(MAX_CASES)))
            reply = json.loads(output['stderr'] if code == 2 else output['stdout'])
            self.assertEqual((code, reply['status']), (1, 'Refuted'), reply.get('reason'))
            result = json.loads(output['result.json'])
            self.assertEqual(result, reply)
            self.assertEqual(result['status'], first['status'])
            child = result['candidates'][0]['result']
            self.assertEqual(child['status'], first['candidates'][0]['result']['status'])
            self.assertEqual(detail(child)['repair'], {'completed': False, 'reason': 'report-exceeds-exchange-bound'})
            self.assertEqual(detail(child)['coverage']['witness_work'], listed_work(MAX_CASES, answers))
            self.assertEqual(detail(result)['coverage']['witness_work'], listed_work(MAX_CASES, answers))
            self.assertTrue(shift_repair.fits(result))
            # Two reports that each fit alone but not together: both are withheld by name, nothing else changes.
            half, quarter = MAX_CASES // 2, MAX_CASES // 4
            self.assertTrue(detail(repair(json.loads(shift.read_text()), half))['repair']['completed'])
            two = manifest(tmp, 'two.json', [('a', shift), ('b', shift)], BUDGET)
            first = judge.candidates(two, budget_work=BUDGET, witness_mode='first')
            for k, reason in ((half, 'list-exceeds-exchange-bound'), (quarter, None)):
                result = judge.candidates(two, budget_work=BUDGET, witness_mode='repair', witnesses=k)
                self.assertEqual(result['status'], first['status'], k)
                self.assertTrue(shift_repair.fits(result), k)
                self.assertEqual(detail(result)['coverage']['witness_work'], 2 * listed_work(k, answers), k)
                for mine, theirs in zip(result['candidates'], first['candidates']):
                    self.assertEqual(mine['result']['status'], theirs['result']['status'], k)
                    self.assertEqual(detail(mine['result'])['coverage']['witness_work'], listed_work(k, answers), k)
                    report = detail(mine['result'])['repair']
                    self.assertEqual(report.get('reason'), reason, k)
                    self.assertEqual(report['completed'], reason is None, k)


class RepairAllowanceTests(unittest.TestCase):
    def test_a_candidate_list_shares_one_reporting_allowance(self):
        with tempfile.TemporaryDirectory() as tmp:
            document = dependent_control(tmp)
            costly = ['sum', 'i', ['range', ['const', 0], ['const', 40]], ['var', 'i']]
            document['decoder']['program'] = expr(['if', ['eq', ['var', 'z'], ['const', 0]],
                                                   ['mod', ['var', 'x'], ['const', 3]],
                                                   ['mod', ['add', costly, ['var', 'x']], ['const', 3]]])
            document['semantic_bound'] = {'steps': 1000, 'reason': 'QA decoder sums forty terms'}
            shift = Path(tmp) / 'shift.json'
            shift.write_text(json.dumps(document))
            used = detail(judge.check(document, budget_work=BUDGET, witness_mode='first'))['coverage']['work']
            alone = detail(repair(document))['coverage']['witness_work']
            self.assertGreater(alone, used)                         # one complete report costs more than verification
            # The list's allowance is three verifications; three complete reports would need more than that.
            budget = 3 * used
            self.assertGreater(3 * alone, budget)
            three = manifest(tmp, 'three.json', [(name, shift) for name in ('a', 'b', 'c')], budget)
            first = judge.candidates(three, budget_work=budget, witness_mode='first')
            result = judge.candidates(three, budget_work=budget, witness_mode='repair', witnesses=LARGE_K)
            self.assertEqual(result['status'], first['status'])
            coverage = detail(result)['coverage']
            self.assertEqual(coverage['work'], detail(first)['coverage']['work'])
            children = [detail(c['result']) for c in result['candidates']]
            self.assertEqual([c['result']['status'] for c in result['candidates']],
                             [c['result']['status'] for c in first['candidates']])
            self.assertEqual(coverage['witness_work'], sum(c['coverage']['witness_work'] for c in children))
            # The whole list's reporting work is inside the list's own allowance, and its total inside twice that.
            self.assertLessEqual(coverage['witness_work'], budget)
            self.assertLessEqual(coverage['total_work'], 2 * budget)
            # Each complete report costs `alone`; a candidate gets its report while the shared allowance still holds
            # that much, and is told by name when it does not.
            self.assertLessEqual(alone, budget)
            self.assertEqual([c['repair']['completed'] for c in children], [(i + 1) * alone <= budget for i in range(3)])
            self.assertEqual(children[0]['coverage']['witness_work'], alone)
            self.assertEqual(children[2]['repair'], {'completed': False, 'reason': 'reporting-allowance-exhausted'})
            self.assertEqual(children[0]['repair']['work']['limit'], budget)
            # The second candidate spends exactly what the first left, and nothing is left for the third.
            self.assertEqual([c['coverage']['witness_work'] for c in children], [alone, budget - alone, 0])


    def test_a_candidate_draws_at_most_its_own_allowance_from_a_larger_list_allowance(self):
        # The list's allowance would cover a complete report; the candidate's own allowance does not. The candidate's
        # allowance must win. (An independent review planted the removal of this cap and no earlier test noticed.)
        with tempfile.TemporaryDirectory() as tmp:
            document = dependent_control(tmp)
            costly = ['sum', 'i', ['range', ['const', 0], ['const', 40]], ['var', 'i']]
            document['decoder']['program'] = expr(['if', ['eq', ['var', 'z'], ['const', 0]],
                                                   ['mod', ['var', 'x'], ['const', 3]],
                                                   ['mod', ['add', costly, ['var', 'x']], ['const', 3]]])
            document['semantic_bound'] = {'steps': 1000, 'reason': 'QA decoder sums forty terms'}
            shift = Path(tmp) / 'shift.json'
            shift.write_text(json.dumps(document))
            own = detail(judge.check(document, budget_work=BUDGET, witness_mode='first'))['coverage']['work']
            alone = detail(repair(document))['coverage']['witness_work']
            self.assertGreater(alone, own)
            # The smallest multiple of the candidate's verification cost that holds one complete report.
            outer = ((alone + own - 1) // own) * own
            self.assertGreaterEqual(outer, alone)
            one = manifest(tmp, 'unequal.json', [('only', shift)], own)
            first = judge.candidates(one, budget_work=outer, witness_mode='first')
            result = judge.candidates(one, budget_work=outer, witness_mode='repair', witnesses=LARGE_K)
            child = detail(result['candidates'][0]['result'])
            self.assertEqual(result['status'], first['status'])
            self.assertLessEqual(child['coverage']['witness_work'], own)
            self.assertEqual(child['repair'], {'completed': False, 'reason': 'reporting-allowance-exhausted'})
            self.assertEqual(detail(result)['coverage']['witness_work'], child['coverage']['witness_work'])
            # With a candidate allowance as large as the list's, the same candidate gets its complete report.
            ample = manifest(tmp, 'equal.json', [('only', shift)], outer)
            result = judge.candidates(ample, budget_work=outer, witness_mode='repair', witnesses=LARGE_K)
            self.assertTrue(detail(result['candidates'][0]['result'])['repair']['completed'])


class RepairPremiseTests(unittest.TestCase):
    """The exception count is a count of failing inputs. A shift the judge finds needs more, stated here."""

    def test_applied_report_is_found_under_its_premises_and_not_promised_without_them(self):
        with tempfile.TemporaryDirectory() as tmp:
            # Premises hold: C1 and nonvacuity required, both lists complete, every exception has a passing answer.
            document = sets_control(tmp, 'strict', [[0], [1]], [[0]], 2, ['const', 0], strength='sound-for-yes')
            report = detail(repair(document))['repair']
            self.assertEqual(report['inputs']['exceptions'], 1)
            self.assertEqual(report['target_changes'], {'count': 0, 'complete': True, 'listed': []})
            self.assertEqual(report['exceptions']['listed'], [{'input': 1, 'encoded': 0, 'best': [0], 'passes_with': [[1]]}])
            applied = sets_control(tmp, 'strict-applied', [[0], [1]], [[0], [1]], 2, ['var', 'x'], strength='sound-for-yes')
            self.assertEqual(judge.check(applied, budget_work=BUDGET, witness_mode='first')['status'], 'Found')
            # Without nonvacuity the best answer set can be the empty one. No input then fails, but the obligation has
            # no case left, and the judge says Unknown, not Found.
            loose = sets_control(tmp, 'loose', [[0], [1]], [[0]], 2, ['const', 0], strength='sound-for-yes', required=())
            report = detail(repair(loose))['repair']
            self.assertEqual(report['inputs']['exceptions'], 0)
            self.assertEqual(report['target_changes']['listed'], [
                {'encoded': 0, 'first_input': 0, 'size': 2, 'failing': 1, 'exceptions': 0, 'current': [0], 'best': []}])
            applied = judge.check(sets_control(tmp, 'loose-applied', [[0], [1]], [[]], 2, ['const', 0],
                                               strength='sound-for-yes', required=()), budget_work=BUDGET, witness_mode='first')
            self.assertEqual(applied['status'], 'Unknown')
            self.assertEqual(applied['evidence_card']['result']['unresolved_obligations'], ['vacuous:C1'])

    def test_a_cut_change_list_promises_nothing_either_way(self):
        # The previous control stays refuted when one of its two changes is cut off. Here the other outcome: the
        # change that K = 1 cuts off is not needed once the exception has a target instance of its own.
        with tempfile.TemporaryDirectory() as tmp:
            sources = [[0], [0, 1], [2]]
            encoder = ['if', ['eq', ['var', 'x'], ['const', 0]], ['const', 0], ['const', 1]]
            report = detail(repair(sets_control(tmp, 'cut', sources, [[1], [0, 1]], 3, encoder), 1))['repair']
            self.assertEqual((report['target_changes']['count'], report['target_changes']['complete']), (2, False))
            self.assertEqual([c['encoded'] for c in report['target_changes']['listed']], [0])
            self.assertTrue(report['exceptions']['complete'])
            self.assertEqual([(e['input'], e['passes_with']) for e in report['exceptions']['listed']], [(2, [[2]])])
            sets = [report['target_changes']['listed'][0]['best'], [0, 1], [2]]
            routed = ['if', ['eq', ['var', 'x'], ['const', 2]], ['const', 2], encoder]
            applied = sets_control(tmp, 'cut-applied', sources, sets, 3, routed)
            self.assertEqual(judge.check(applied, budget_work=BUDGET, witness_mode='first')['status'], 'Found')

    def test_an_exception_can_pass_under_another_answer_at_the_price_of_other_inputs(self):
        # The exception count is a joint minimum, not a list of inputs beyond repair.
        with tempfile.TemporaryDirectory() as tmp:
            report = detail(repair(control(tmp)))['repair']
            sets = [[a] for a in CONTROL_TARGET]
            for change in report['target_changes']['listed']:
                sets[change['encoded']] = change['best']
            self.assertEqual(failing_inputs(control(tmp, target_sets=sets))[1], list(CONTROL_EXCEPTIONS))
            for entry in report['exceptions']['listed']:
                sets[entry['encoded']] = entry['passes_with'][0]
            other = failing_inputs(control(tmp, target_sets=sets))[1]
            self.assertTrue(set(other).isdisjoint(CONTROL_EXCEPTIONS))      # each exception now passes
            self.assertGreater(len(other), len(CONTROL_EXCEPTIONS))         # and more inputs fail than before

    def test_a_truncated_change_list_and_an_exception_with_no_passing_answer_are_not_repairs(self):
        with tempfile.TemporaryDirectory() as tmp:
            # Two one-input fibres, each needing its target answer changed; K = 1 lists one of the two.
            document = sets_control(tmp, 'two', [[1], [1]], [[0], [0]], 2, ['var', 'x'])
            report = detail(repair(document, 1))['repair']
            self.assertEqual(report['inputs']['exceptions'], 0)
            self.assertEqual((report['target_changes']['count'], report['target_changes']['complete']), (2, False))
            self.assertEqual(len(report['target_changes']['listed']), 1)
            partly = sets_control(tmp, 'two-partly', [[1], [1]], [[1], [0]], 2, ['var', 'x'])
            self.assertEqual(judge.check(partly, budget_work=BUDGET, witness_mode='first')['status'], 'Refuted')
            fully = sets_control(tmp, 'two-fully', [[1], [1]], [[1], [1]], 2, ['var', 'x'])
            self.assertEqual(judge.check(fully, budget_work=BUDGET, witness_mode='first')['status'], 'Found')
            # The source needs answer 1 and the decoder can only give 0: no target answer passes either input, and
            # sending them to other target instances cannot help. The report says so with an empty `passes_with`.
            stuck = sets_control(tmp, 'stuck', [[1], [1]], [[0]], 2, ['const', 0], decoder=['const', 0])
            report = detail(repair(stuck))['repair']
            self.assertEqual(report['inputs']['exceptions'], 2)
            self.assertEqual([e['passes_with'] for e in report['exceptions']['listed']], [[], []])


# The shared JSON string admission bound (zal_notation/core.py refuses longer strings by name).
from zal_notation.core import MAX_JSON_STRING_CHARACTERS as STRING_LIMIT


class NearBound:
    """One input and a wrong target answer, with inert source assumptions padded towards the exchange bound.

    Nothing is a tuning choice: the number of strings is the fewest that can reach the exchange bound at the string
    limit, and the padding is derived from the measured size of first mode's own result. Sizes are those of the file
    the CLI emits: the canonical body plus the framing, measured once from the CLI's own output (fix round 3, T2:
    the bounded reader bounds whole files, so the file is what has to fit).
    """
    def __init__(self, root, listed, inputs=1):
        self.root, self.listed, self.inputs = Path(root), listed, inputs
        self.run = judge.candidates if listed else judge.check_path
        self.schema = 'zal/shift-candidates/1' if listed else judge.PROFILE
        self.chunks = (MAX_BYTES + STRING_LIMIT - 1) // STRING_LIMIT
        self.target = card(self.root / 'target.json', table_problem([[1]], 2))
        path = self.materialize(0)
        _, emitted = capture_cli(path, self.schema, FIRST_CLI)
        self.framing = len(emitted['result.json']) - len(canonical(self.run(path, budget_work=BUDGET, witness_mode='first')).encode())
        self.lines = {}
        self.empty, self.per_character = self.line(())

    def file_bytes(self, value):
        """Bytes of the file the CLI emits for this value: its canonical body and the measured framing."""
        return shift_witness.serialized_bytes(value) + self.framing

    def line(self, options):
        """Measure size with no padding, per assumption character, and per extra character in the member's reason.

        A candidate list repeats the source assumptions twice. Its member's semantic bound reason is echoed once,
        so it reaches the other parity even when the receipt repeats the candidate ID.
        """
        if options not in self.lines:
            empty = self.first_bytes(0, **dict(options))
            self.lines[options] = (empty, self.first_bytes(1, **dict(options)) - empty,
                                   self.first_bytes((0, True), **dict(options)) - empty)
        return self.lines[options][:2]

    def materialize(self, padding):
        """`padding` is an assumption character count, optionally paired with an extra character in the reason."""
        characters, longer = padding if type(padding) is tuple else (padding, False)
        source = table_problem([[0]] * self.inputs, 2)
        source['assumptions'] = ['a' * min(STRING_LIMIT, max(0, characters - i * STRING_LIMIT)) for i in range(self.chunks)]
        document = {'schema': judge.PROFILE, 'source': card(self.root / 'source.json', source), 'target': self.target,
                    'encoder': expr(['const', 0]), 'decoder': {'interface': "g: Y' -> Y", 'program': expr(['var', 'z'])},
                    'strength': 'exact', 'required': ['nonvacuity'],
                    'semantic_bound': {'steps': 1, 'reason': 'the encoder constant and the decoder variable are one term each'}}
        if longer:
            document['semantic_bound']['reason'] += '.'
        shift = self.root / 'shift.json'
        shift.write_text(json.dumps(document))
        return manifest(self.root, 'scope.json', [('only', shift)], BUDGET) if self.listed else shift

    def first_bytes(self, padding, **options):
        return len(json.dumps(self.run(self.materialize(padding), budget_work=BUDGET, **{'witness_mode': 'first', **options}), ensure_ascii=False,
                              sort_keys=True, separators=(',', ':')).encode()) + self.framing

    def padding_for(self, room, options=()):
        """The padding at which the emitted file of this mode's own result (first mode's unless `options` name
        another) is `room` bytes below the exchange bound, or as near below as the steps allow."""
        self.line(tuple(options))
        empty, step, reason_step = self.lines[tuple(options)]
        gap = MAX_BYTES - room - empty
        if self.listed and gap % step and (gap - reason_step) % step == 0:
            return (gap - reason_step) // step, True
        return gap // step


MODES = ((('witness_mode', 'repair'), ('witnesses', 1)), (('witness_mode', 'first-k-last'), ('witnesses', 1)))


def cli_options(options):
    return ('--witness-mode', dict(options)['witness_mode'], '--witnesses', str(dict(options)['witnesses']))


class ExchangeFallbackTests(unittest.TestCase):
    """Feedback overflow retains native witnesses and the requested policy when the marked result fits.

    The rule under test: return the richest result that can be exchanged (the feedback; for repair, else its named
    notice), then first-mode witnesses with the actual rich-frame refusal.
    """

    def check_same_as_first(self, control, path, options):
        first = control.run(path, budget_work=BUDGET, witness_mode='first')
        self.assertTrue(shift_repair.fits(first))
        result = control.run(path, budget_work=BUDGET, **dict(options))
        self.assertGreater(detail(result).get('witness_fallback',{}).get('framed_bytes',0), MAX_BYTES)
        self.assertTrue(detail(result)['witness_fallback']['exchange_refusal'])
        self.assertEqual(result['status'], first['status'])
        evidence = detail(result)
        self.assertEqual(evidence.get('witness_policy',{}).get('mode'),dict(options)['witness_mode'])
        self.assertEqual(evidence.get('witness_fallback',{}).get('reason'),'report-exceeds-exchange-bound')
        for r,original in zip(result.get('candidates',[]), first.get('candidates',[])):
            self.assertEqual(r['result']['failures'],original['result']['failures'])
        if control.listed:
            self.assertEqual(evidence['coverage'], detail(first)['coverage'])
            for child, original in zip(result['candidates'], first['candidates'], strict=True):
                self.assertEqual(detail(child['result'])['coverage'], detail(original['result'])['coverage'])
        else:
            self.assertEqual(evidence['witnesses'],detail(first)['witnesses'])
        code, outputs = capture_cli(path,control.schema,cli_options(options))
        if shift_repair.fits(result):
            self.assertEqual(code,1)
            self.assertEqual(json.loads(outputs['evidence.json']),result['evidence_card'])
        else:
            self.assertEqual(code,2)
        return first

    def test_a_card_at_the_exchange_bound_gets_first_modes_own_result(self):
        with tempfile.TemporaryDirectory() as tmp:
            control = NearBound(tmp, listed=False)
            path = control.materialize(control.padding_for(0))
            self.assertGreater(control.file_bytes(control.run(path, budget_work=BUDGET, witness_mode='first')), MAX_BYTES - control.per_character)
            for options in MODES:
                with self.subTest(options=options):
                    first = self.check_same_as_first(control, path, options)
                    self.assertEqual(first['status'], 'Refuted')

    def test_what_comes_back_at_the_bound_replays_as_first_mode(self):
        with tempfile.TemporaryDirectory() as tmp:
            control = NearBound(tmp, listed=False)
            path = control.materialize(control.padding_for(0))
            document = read_json(path)
            evidence = judge.check_path(path, budget_work=BUDGET, witness_mode='repair', witnesses=1)['evidence_card']
            # The marked fallback replays only with its requested policy.
            self.assertEqual(evidence['evidence']['witness_policy']['mode'],'repair')
            self.assertEqual(judge.replay(document, evidence, base=path.parent, budget_work=BUDGET)['status'], 'Refuted')
            with self.assertRaisesRegex(ValueError, 'witness-mode mismatch'):
                judge.replay(document, evidence, base=path.parent, budget_work=BUDGET, witness_mode='first')

    def test_the_fallback_is_first_modes_result_when_the_mode_listed_more_witnesses(self):
        # Two failing inputs and K = 2: the mode's own witness list is longer than first mode's. What comes back at
        # the bound must still be first mode's result in every byte, not first mode's envelope around the longer list.
        with tempfile.TemporaryDirectory() as tmp:
            control = NearBound(tmp, listed=False, inputs=2)
            path = control.materialize(control.padding_for(0))
            options = (('witness_mode', 'first-k-last'), ('witnesses', 2))
            first = self.check_same_as_first(control, path, options)
            self.assertEqual(len(first['failures']), 1)
            ample = control.run(control.materialize(0), budget_work=BUDGET, **dict(options))
            self.assertEqual(len(ample['failures']), 2)

    def test_the_last_resort_is_first_modes_result_on_every_shipped_card_and_list(self):
        # The near-bound controls reach the last resort on one generated shape. Here it is forced on every shipped
        # card and candidate list, by telling the rule that nothing richer can be exchanged (the predicate is
        # replaced for the test; no limit is changed). A displaced fit predicate cannot establish genuine overflow.
        cases = 0
        for path, schema in shipped_shifts():
            run = judge.candidates if schema.endswith('candidates/1') else judge.check_path
            try:
                first = run(path, budget_work=BUDGET, witness_mode='first')
            except ValueError:
                continue                                           # admission refusals are the same in every mode
            for options in MODES:
                with self.subTest(path=path, options=options), patch.object(shift_repair, 'fits', return_value=False):
                    result = run(path, budget_work=BUDGET, **dict(options))
                    self.assertNotIn('witness_fallback',detail(result))
                    self.assertEqual(result['status'],first['status'])
            cases += 1
        self.assertGreater(cases, 0)

    def test_a_candidate_list_at_the_exchange_bound_gets_first_modes_own_result(self):
        with tempfile.TemporaryDirectory() as tmp:
            control = NearBound(tmp, listed=True)
            path = control.materialize(control.padding_for(0))
            self.assertGreater(control.file_bytes(control.run(path, budget_work=BUDGET, witness_mode='first')), MAX_BYTES - control.per_character)
            for options in MODES:
                with self.subTest(options=options):
                    first = self.check_same_as_first(control, path, options)
                    self.assertEqual(first['candidates'][0]['result']['status'], 'Refuted')

    def test_the_three_outcomes_come_in_order_as_room_shrinks(self):
        with tempfile.TemporaryDirectory() as tmp:
            control = NearBound(tmp, listed=False)
            path = control.materialize(0)
            first = control.run(path, budget_work=BUDGET, witness_mode='first')
            full = control.run(path, budget_work=BUDGET, witness_mode='repair', witnesses=1)
            self.assertTrue(detail(full)['repair']['completed'])
            notice = deepcopy(full)
            shift_repair.withhold(detail(notice), shift_repair.OVERSIZE)
            # How many bytes the report, and its notice, add to first mode's result on this control.
            needs_full = len(canonical(full)) - len(canonical(first))
            needs_notice = len(canonical(notice)) - len(canonical(first))
            self.assertGreater(needs_full, needs_notice)
            self.assertGreater(needs_notice, 0)                    # with one input the dropped rows are smaller than the added fields
            cases = ((needs_full, 'report'), ((needs_full + needs_notice) // 2, 'notice'), (0, 'first'))
            for room, expected in cases:
                with self.subTest(room=room):
                    path = control.materialize(control.padding_for(room))
                    first = control.run(path, budget_work=BUDGET, witness_mode='first')
                    result = control.run(path, budget_work=BUDGET, witness_mode='repair', witnesses=1)
                    self.assertTrue(shift_repair.fits(first))
                    if expected != 'first':
                        self.assertTrue(shift_repair.fits(result))
                    self.assertEqual(result['status'], first['status'])
                    self.assertEqual(result['failures'], first['failures'])
                    if expected == 'first':
                        self.assertEqual(detail(result).get('witness_fallback',{}).get('mode'),'first')
                    else:
                        self.assertEqual(detail(result)['coverage']['work'], detail(first)['coverage']['work'])
                        self.assertEqual(detail(result)['repair']['completed'], expected == 'report')
                        if expected == 'notice':
                            self.assertEqual(detail(result)['repair']['reason'], 'report-exceeds-exchange-bound')
                            self.assertGreater(detail(result)['coverage']['witness_work'], 0)


# Fix round 3 (Astra's third review: T1, T2, T3).

# Every witness mode with the options it requires: K = 1, the least positive K, and any integer seed for random mode
# (the property under test does not depend on which witness is drawn).
RANDOM_SEED = 0
ALL_MODES = (FIRST_CLI, ('--witness-mode', 'random', '--witness-seed', str(RANDOM_SEED)),
             ('--witness-mode', 'first-k', '--witnesses', '1'), ('--witness-mode', 'first-k-last', '--witnesses', '1'),
             ('--witness-mode', 'repair', '--witnesses', '1'))
FALLBACK_MODES = {cli_options(options) for options in MODES}
DOCUMENTATION = Path(__file__).resolve().parent / 'SHIFT_WITNESSES.md'


def own_detail(result, listed):
    """The evidence detail that carries a mode's feedback: the card's, or the one listed candidate's."""
    return detail(result['candidates'][0]['result'] if listed else result)


class ArtifactFramingTests(unittest.TestCase):
    """T2: what the CLI emits, the tool's own bounded reader accepts, at the exact limit and one byte over.

    One framing and size contract for output and input: the exchange allowance bounds the emitted file, its framing
    included, which is what `finite_evidence.read_bytes` and `read_json` (and so replay) bound.
    """

    def read_back(self, control, path, extra):
        """Run the CLI. Every file it emits must pass the bounded reader; a refusal is named and emits nothing."""
        code, out = capture_cli(path, control.schema, extra)
        if code == 2:
            self.assertNotIn('result.json', out)
            self.assertEqual(json.loads(out['stderr'])['status'], 'refused')
            return code, None
        documents = {}
        with tempfile.TemporaryDirectory() as tmp:
            for name in ('result.json', 'evidence.json'):
                emitted = Path(tmp) / name
                emitted.write_bytes(out[name])
                try:
                    self.assertEqual(read_bytes(emitted), out[name])
                    documents[name] = read_json(emitted)
                except ValueError as refusal:
                    self.fail(f'{name} of {len(out[name])} bytes is refused by the bounded reader: {refusal}')
            if extra == FIRST_CLI:
                # Replay reads the emitted evidence through the same bounded reader.
                replayed = judge.replay_path(path, Path(tmp) / 'evidence.json', budget_work=BUDGET,
                                             candidate_scope=control.listed)
                self.assertEqual(replayed['status'], documents['result.json']['status'])
        self.assertEqual(documents['evidence.json'], documents['result.json']['evidence_card'])
        return code, documents

    def test_every_emitted_file_reads_back_at_the_allowance_and_one_byte_over(self):
        for listed in (False, True):
            with tempfile.TemporaryDirectory() as tmp:
                control = NearBound(tmp, listed)
                for room in (0, -1):
                    path = control.materialize(control.padding_for(room))
                    first = control.run(path, budget_work=BUDGET, witness_mode='first')
                    # Exactly at the allowance, then the adjacent byte: the padding step is one byte.
                    self.assertEqual(control.file_bytes(first), MAX_BYTES - room)
                    for extra in ALL_MODES:
                        with self.subTest(listed=listed, room=room, mode=extra):
                            code, documents = self.read_back(control, path, extra)
                            if room == 0 and extra == FIRST_CLI:
                                self.assertEqual(code, 1)
                            if extra in FALLBACK_MODES:
                                options=next(options for options in MODES if cli_options(options)==extra)
                                rich=control.run(path,budget_work=BUDGET,**dict(options))
                                self.assertEqual(code,1 if control.file_bytes(rich)<=MAX_BYTES else 2)
                            if room == -1 and extra == FIRST_CLI:
                                self.assertEqual(code, 2)          # first mode refuses the file it cannot emit
                            if documents is not None:
                                self.assertEqual(documents['result.json']['status'], first['status'])

    def test_the_exchange_rule_decides_on_the_emitted_file_at_the_modes_own_allowance(self):
        # Padding puts each opt-in mode's own result, as a file, exactly at the allowance and then one byte over.
        # At the allowance the mode's own feedback comes back; one byte over the rule falls back (the notice, or
        # first mode's own result) and that file reads back too.
        for listed in (False, True):
            for options in MODES:
                with tempfile.TemporaryDirectory() as tmp:
                    control = NearBound(tmp, listed)
                    for room in (0, -1):
                        with self.subTest(listed=listed, options=options, room=room):
                            path = control.materialize(control.padding_for(room, options))
                            first = control.run(path, budget_work=BUDGET, witness_mode='first')
                            result = control.run(path, budget_work=BUDGET, **dict(options))
                            mine = own_detail(result, listed)
                            if dict(options)['witness_mode'] == 'repair':
                                self.assertEqual(mine['repair']['completed'], room == 0)
                            else:
                                self.assertEqual('last_witnesses' in mine, room == 0)
                            if room == 0:
                                self.assertEqual(control.file_bytes(result), MAX_BYTES)
                            code, documents = self.read_back(control, path, cli_options(options))
                            self.assertEqual(code, 1 if control.file_bytes(result)<=MAX_BYTES else 2)
                            if code==2:
                                self.assertIsNone(documents)
                                continue
                            self.assertEqual(documents['result.json']['status'], first['status'])
                            self.assertEqual(documents['result.json'], json.loads(canonical(result)))


class OneWayGuaranteeTests(unittest.TestCase):
    """T3: an exchangeable first result ensures a same-status result in repair and first-k-last; a first-mode
    refusal does not imply theirs."""

    def test_the_guarantee_is_one_way(self):
        with tempfile.TemporaryDirectory() as tmp:
            # The concise results drop first mode's per-input diagnostic rows and add a fixed set of fields, so they
            # are the smaller ones from some input count on: the least power of two within the profile's case
            # allowance at which both are smaller, measured.
            inputs = 1
            while True:
                inputs *= 2
                self.assertLessEqual(inputs, MAX_CASES)
                folder = Path(tmp) / str(inputs)
                folder.mkdir()
                control = NearBound(folder, listed=False, inputs=inputs)
                if all(control.line(tuple(options))[0] < control.empty for options in MODES):
                    break
            # Forward: first mode's file exactly at the allowance; every mode gives first mode's status.
            path = control.materialize(control.padding_for(0))
            code_first, _ = capture_cli(path, control.schema, FIRST_CLI)
            self.assertEqual(code_first, 1)
            for options in MODES:
                code, out = capture_cli(path, control.schema, cli_options(options))
                self.assertEqual(code, 1)
            # Not the converse: first mode's canonical body one byte over the allowance, so first mode refuses under
            # the framing contract before and after fix round 3; the concise results still come back.
            path = control.materialize(control.padding_for(-1 - control.framing))
            code_first, out_first = capture_cli(path, control.schema, FIRST_CLI)
            self.assertEqual(code_first, 2)
            self.assertEqual(json.loads(out_first['stderr'])['status'], 'refused')
            for options in MODES:
                with self.subTest(options=options):
                    code, out = capture_cli(path, control.schema, cli_options(options))
                    self.assertEqual(code, 1)
                    self.assertEqual(json.loads(out['result.json'])['status'], 'Refuted')
                    self.assertLessEqual(len(out['result.json']), MAX_BYTES)

    def test_the_documentation_states_the_one_way_form_and_not_its_converse(self):
        text = ' '.join(DOCUMENTATION.read_text().split())
        self.assertFalse('the invocation is refused in every mode' in text, 'the converse is still documented')
        self.assertTrue('A first-mode refusal does not imply a refusal in this mode' in text,
                        'the one-way form is not documented')


class RepairDiagnosticTests(unittest.TestCase):
    """T1: the ME1 diagnostics are defined once, each with its whole predicate, population and merging condition."""

    def test_a_partially_placed_report_separates_each_diagnostic_from_its_fully_placed_restriction(self):
        import repair_diagnostics as diagnostics     # imported here so that only this test fails while it is absent
        with tempfile.TemporaryDirectory() as tmp:
            # The partially placed control: input 11 is sent outside the target domain, the rest keep x mod 4.
            encoder = ['if', ['eq', ['var', 'x'], ['const', 11]], ['const', CONTROL_FIBRES],
                       ['mod', ['var', 'x'], ['const', CONTROL_FIBRES]]]
            result = repair(control(tmp, encoder=encoder))
            report, inputs = detail(result)['repair'], detail(result)['coverage']['source_inputs']
            self.assertTrue(report['completed'])
            self.assertEqual((report['inputs']['unencodable'], report['inputs']['exceptions'],
                              report['inputs']['single_fibre_exceptions'], report['fibres']['total'], inputs),
                             (1, 3, 6, CONTROL_FIBRES, len(CONTROL_TRUTH)))
            # Eleven placed inputs in four fibres: merging among placed inputs.
            self.assertTrue(diagnostics.merges(report, inputs))
            self.assertFalse(diagnostics.fully_placed(report))
            self.assertEqual({key: d.holds(report, inputs) for key, d in diagnostics.DIAGNOSTICS.items()},
                             {'A': False, 'B': True, 'C': True, 'B-fully-placed': False, 'C-fully-placed': False})
            # The restriction is in the words of exactly the restricted diagnostics, in label and predicate.
            for key, d in diagnostics.DIAGNOSTICS.items():
                restricted = key.endswith('-fully-placed')
                self.assertEqual(diagnostics.FULLY_PLACED_WORDS in d.label, restricted, key)
                self.assertEqual(diagnostics.FULLY_PLACED_PREDICATE in d.predicate, restricted, key)
            # The same control with every input placed is in both, so the restriction is the only difference.
            folder = Path(tmp) / 'placed'
            folder.mkdir()
            placed = detail(repair(control(folder)))
            self.assertTrue(diagnostics.fully_placed(placed['repair']))
            values = {key: d.holds(placed['repair'], inputs) for key, d in diagnostics.DIAGNOSTICS.items()}
            self.assertEqual(values['B'], values['B-fully-placed'])
            self.assertEqual(values['C'], values['C-fully-placed'])


if __name__ == '__main__':
    unittest.main()
