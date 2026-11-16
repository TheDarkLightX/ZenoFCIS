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

import shift_check as judge
import shift_repair
import shift_witness
from finite_evidence import read_json, sha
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
# Fields that only feedback modes add or empty. Everything else must match first mode exactly.
FEEDBACK_ONLY = frozenset({'witness_policy', 'failure_counts', 'repair', 'repair_output', 'witness_work', 'total_work'})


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
            first = judge.check(document, budget_work=BUDGET)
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
            self.assertEqual(judge.check(repaired, budget_work=BUDGET)['status'], 'Found')
            # Dropping any one exception or any one target change leaves a refuted shift: nothing listed is spare.
            for rank in range(len(listed)):
                partial = ['mod', ['var', 'x'], ['const', CONTROL_FIBRES]]
                for other, entry in enumerate(listed):
                    if other != rank:
                        partial = ['if', ['eq', ['var', 'x'], ['const', entry['input']]], ['const', CONTROL_FIBRES + other], partial]
                self.assertEqual(judge.check(control(tmp, target_sets=sets, encoder=partial), budget_work=BUDGET)['status'], 'Refuted')
            for change in report['target_changes']['listed']:
                undone = [list(s) for s in sets]
                undone[change['encoded']] = change['current']
                self.assertEqual(judge.check(control(tmp, target_sets=undone, encoder=encoder), budget_work=BUDGET)['status'], 'Refuted')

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
            first = judge.check(document, budget_work=BUDGET)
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
            first = judge.check(document, budget_work=BUDGET)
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
            self.assertEqual(report['fibres'], {'total': CONTROL_FIBRES, 'failing': 0, 'conflicting': 0, 'changed': 0})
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
                first = run(path, budget_work=BUDGET)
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
            for options in ({}, {'witness_mode': 'first'}):
                evidence = detail(judge.check(control(tmp), budget_work=BUDGET, **options))
                self.assertTrue(FEEDBACK_ONLY.isdisjoint(evidence))
                self.assertTrue(FEEDBACK_ONLY.isdisjoint(evidence['coverage']))

    def test_reporting_work_formula_and_untouched_verification_meter(self):
        with tempfile.TemporaryDirectory() as tmp:
            # Two answers decoded once each; three answers decoded for each of six inputs.
            for build, answers, decodings in ((control, 2, 2), (dependent_control, 3, 18)):
                document = build(tmp)
                first = judge.check(document, budget_work=BUDGET)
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
            used = detail(judge.check(document, budget_work=BUDGET))['coverage']['work']
            for budget in range(used + 1):
                first = judge.check(document, budget_work=budget)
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
            first = judge.check(document, budget_work=BUDGET)
            used = detail(first)['coverage']['work']
            ample = repair(document)
            self.assertTrue(detail(ample)['repair']['completed'])
            self.assertGreater(detail(ample)['repair']['work']['decoder_work'], used)
            tight = repair(document, budget=used)
            self.assertEqual(tight['status'], first['status'])
            self.assertEqual(tight['failures'], judge.check(document, budget_work=used)['failures'])
            self.assertTrue(detail(tight)['coverage']['completed'])
            self.assertEqual(detail(tight)['coverage']['work'], used)
            self.assertEqual(detail(tight)['repair'], {'completed': False, 'reason': 'reporting-allowance-exhausted'})
            # One call: reporting work is at most the caller's allowance, and total work at most twice it.
            self.assertLessEqual(detail(tight)['coverage']['witness_work'], used)
            self.assertLessEqual(detail(tight)['coverage']['total_work'], 2 * used)

    def test_invalid_repair_arguments_are_refused_by_name(self):
        with tempfile.TemporaryDirectory() as tmp:
            document = control(tmp)
            for k in (None, 0, -1, True, 1.0):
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
        code, outputs = capture_cli(FIXTURES / 'T1.json', judge.PROFILE, ('--witness-mode', 'repair'))
        self.assertEqual(code, 2)
        self.assertIn('witnesses', json.loads(outputs['stderr'])['reason'])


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
            first = judge.check(document, budget_work=BUDGET)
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
            first = judge.check(document, budget_work=BUDGET)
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
            first = judge.candidates(one, budget_work=BUDGET)
            result = judge.candidates(one, budget_work=BUDGET, witness_mode='repair', witnesses=MAX_CASES)
            self.assertEqual(first['status'], 'Refuted')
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
            first = judge.candidates(two, budget_work=BUDGET)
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
            used = detail(judge.check(document, budget_work=BUDGET))['coverage']['work']
            alone = detail(repair(document))['coverage']['witness_work']
            self.assertGreater(alone, used)                         # one complete report costs more than verification
            # The list's allowance is three verifications; three complete reports would need more than that.
            budget = 3 * used
            self.assertGreater(3 * alone, budget)
            three = manifest(tmp, 'three.json', [(name, shift) for name in ('a', 'b', 'c')], budget)
            first = judge.candidates(three, budget_work=budget)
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
            self.assertEqual(judge.check(applied, budget_work=BUDGET)['status'], 'Found')
            # Without nonvacuity the best answer set can be the empty one. No input then fails, but the obligation has
            # no case left, and the judge says Unknown, not Found.
            loose = sets_control(tmp, 'loose', [[0], [1]], [[0]], 2, ['const', 0], strength='sound-for-yes', required=())
            report = detail(repair(loose))['repair']
            self.assertEqual(report['inputs']['exceptions'], 0)
            self.assertEqual(report['target_changes']['listed'], [
                {'encoded': 0, 'first_input': 0, 'size': 2, 'failing': 1, 'exceptions': 0, 'current': [0], 'best': []}])
            applied = judge.check(sets_control(tmp, 'loose-applied', [[0], [1]], [[]], 2, ['const', 0],
                                               strength='sound-for-yes', required=()), budget_work=BUDGET)
            self.assertEqual(applied['status'], 'Unknown')
            self.assertEqual(applied['evidence_card']['result']['unresolved_obligations'], ['vacuous:C1'])

    def test_a_truncated_change_list_and_an_exception_with_no_passing_answer_are_not_repairs(self):
        with tempfile.TemporaryDirectory() as tmp:
            # Two one-input fibres, each needing its target answer changed; K = 1 lists one of the two.
            document = sets_control(tmp, 'two', [[1], [1]], [[0], [0]], 2, ['var', 'x'])
            report = detail(repair(document, 1))['repair']
            self.assertEqual(report['inputs']['exceptions'], 0)
            self.assertEqual((report['target_changes']['count'], report['target_changes']['complete']), (2, False))
            self.assertEqual(len(report['target_changes']['listed']), 1)
            partly = sets_control(tmp, 'two-partly', [[1], [1]], [[1], [0]], 2, ['var', 'x'])
            self.assertEqual(judge.check(partly, budget_work=BUDGET)['status'], 'Refuted')
            fully = sets_control(tmp, 'two-fully', [[1], [1]], [[1], [1]], 2, ['var', 'x'])
            self.assertEqual(judge.check(fully, budget_work=BUDGET)['status'], 'Found')
            # The source needs answer 1 and the decoder can only give 0: no target answer passes either input, and
            # sending them to other target instances cannot help. The report says so with an empty `passes_with`.
            stuck = sets_control(tmp, 'stuck', [[1], [1]], [[0]], 2, ['const', 0], decoder=['const', 0])
            report = detail(repair(stuck))['repair']
            self.assertEqual(report['inputs']['exceptions'], 2)
            self.assertEqual([e['passes_with'] for e in report['exceptions']['listed']], [[], []])


if __name__ == '__main__':
    unittest.main()
