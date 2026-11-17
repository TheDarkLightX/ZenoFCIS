"""Offline quality assurance for the opt-in first-k-last feedback of our open-source shift judge.

`--witness-mode first-k-last --witnesses K` is first-k with one more witness per failed obligation: the last failing
input in source order. Nothing fails before the first listed witness or after the last one, so both ends of the
domain are known to pass. Every verdict comes from the production judge; expected values follow from the literal
decoder table of the generated control.
"""
from copy import deepcopy
import json
from pathlib import Path
import tempfile
import unittest

import shift_check as judge
import shift_witness
from finite_evidence import read_json, sha
from test_shift_check import BUDGET, FIXTURES, expr
from test_shift_repair import LARGE_K, detail, without_feedback
from test_shift_witness import PLANTED_FAILURES, PLANTED_INPUTS, capture_cli, planted, shipped_shifts
from zal_notation.core import MAX_BYTES, canonical


def last_mode(document, k, budget=BUDGET):
    return judge.check(document, budget_work=budget, witness_mode='first-k-last', witnesses=k)


def first_k(document, k, budget=BUDGET):
    return judge.check(document, budget_work=budget, witness_mode='first-k', witnesses=k)


class LastWitnessTests(unittest.TestCase):
    def test_last_witness_is_the_last_failing_input_and_the_rest_is_first_k(self):
        with tempfile.TemporaryDirectory() as tmp:
            document = planted(tmp)
            original = deepcopy(document)
            first = judge.check(document, budget_work=BUDGET, witness_mode='first')
            for k in (1, 2, len(PLANTED_FAILURES), PLANTED_INPUTS, LARGE_K):
                result = last_mode(document, k)
                same = first_k(document, k)
                self.assertEqual(result['status'], first['status'], k)
                self.assertEqual(result['checked_parts'], first['checked_parts'], k)
                self.assertEqual(result['failures'], same['failures'], k)
                self.assertEqual([w['input'] for w in result['failures']], list(PLANTED_FAILURES[:k]), k)
                evidence = detail(result)
                self.assertEqual(evidence['witnesses'], result['failures'])
                self.assertEqual(evidence['failure_counts'], detail(same)['failure_counts'])
                # One last witness per failed obligation: here C1 alone, at the last planted failure, at every K.
                self.assertEqual([(w['obligation'], w['input']) for w in evidence['last_witnesses']],
                                 [('C1', PLANTED_FAILURES[-1])], k)
                # The same entry shape as every other witness; at an input with two failing answers, the first is kept.
                self.assertEqual(evidence['last_witnesses'][0], {
                    'obligation': 'C1', 'input': PLANTED_FAILURES[-1], 'target_answer': 0, 'decoded': 1,
                    'reason': 'decoded-answer-not-in-source'})
                self.assertEqual(evidence['witness_policy']['mode'], 'first-k-last')
                self.assertEqual(evidence['witness_policy']['witnesses'], k)
                self.assertEqual(result['rows'], [])
                size = evidence['witness_output']
                self.assertEqual(size['entry_bound'], len(shift_witness.FAILURE_OBLIGATIONS) * (min(k, PLANTED_INPUTS) + 1))
                self.assertEqual(size['entries'], min(k, len(PLANTED_FAILURES)) + 1)
                self.assertEqual(size['canonical_bytes'], len(canonical(result['failures']).encode())
                                 + len(canonical(evidence['last_witnesses']).encode()))
                self.assertEqual(size['exchange_byte_bound'], MAX_BYTES)
                # Reporting work: the first-k charge, and one more final slot per possible obligation for the last witness.
                coverage = evidence['coverage']
                self.assertEqual(coverage['work'], detail(first)['coverage']['work'])
                self.assertEqual(coverage['witness_work'], len(shift_witness.FAILURE_OBLIGATIONS) * (PLANTED_INPUTS + 2))
                self.assertEqual(coverage['total_work'], coverage['work'] + coverage['witness_work'])
            self.assertEqual(document, original)

    def test_last_witness_at_every_production_failure_site(self):
        with tempfile.TemporaryDirectory() as tmp:
            for obligation in shift_witness.FAILURE_OBLIGATIONS:
                document = planted(tmp)
                condition = ['or', *[['eq', ['var', 'x'], ['const', x]] for x in PLANTED_FAILURES]]
                if obligation == 'encoder':
                    document['encoder'] = expr(['if', condition, ['const', PLANTED_INPUTS], ['var', 'x']])
                    document['decoder']['program'] = expr(['const', 0])
                elif obligation == 'decoder':
                    document['decoder']['program'] = expr(['if', condition, ['const', 2], ['const', 0]])
                elif obligation in {'C2', 'nonvacuity'}:
                    target = read_json(Path(tmp) / 'target.json')
                    target['predicate'] = expr(['not', condition])
                    Path(tmp, 'target.json').write_text(json.dumps(target))
                    document['target']['sha256'] = sha(Path(tmp, 'target.json').read_bytes())
                    document['decoder']['program'] = expr(['const', 0])
                first = judge.check(document, budget_work=BUDGET, witness_mode='first')
                result = last_mode(document, 1)
                self.assertEqual(result['status'], first['status'], obligation)
                self.assertEqual(result['failures'], first['failures'], obligation)   # K = 1 is first mode's witness
                expected = {obligation} if obligation not in {'C2', 'nonvacuity'} else {'C2', 'nonvacuity'}
                last = detail(result)['last_witnesses']
                self.assertEqual({w['obligation'] for w in last}, expected, obligation)
                self.assertEqual({w['input'] for w in last}, {PLANTED_FAILURES[-1]}, obligation)
                self.assertEqual([w['obligation'] for w in last], [w['obligation'] for w in result['failures']], obligation)

    def test_no_failure_and_one_failure(self):
        with tempfile.TemporaryDirectory() as tmp:
            found = last_mode(planted(tmp, failed=()), 3)
            self.assertEqual(found['status'], 'Found')
            self.assertEqual(found['failures'], [])
            self.assertEqual(detail(found)['last_witnesses'], [])
            # A single failing input is both the first and the last witness.
            one = last_mode(planted(tmp, failed=(4,)), 3)
            self.assertEqual(detail(one)['last_witnesses'], one['failures'])
            self.assertEqual(one['failures'][0]['input'], 4)

    def test_verdict_at_every_work_boundary_and_no_last_witness_from_a_partial_table(self):
        with tempfile.TemporaryDirectory() as tmp:
            document = planted(tmp, failed=(0, 1), inputs=2)
            used = detail(judge.check(document, budget_work=BUDGET, witness_mode='first'))['coverage']['work']
            for budget in range(used + 1):
                first = judge.check(document, budget_work=budget, witness_mode='first')
                result = last_mode(document, 1, budget)
                self.assertEqual(result['status'], first['status'], budget)
                self.assertEqual(result['checked_parts'], first['checked_parts'], budget)
                self.assertEqual(result['failures'], first['failures'], budget)
                for field, value in detail(first)['coverage'].items():
                    self.assertEqual(detail(result)['coverage'][field], value, (budget, field))
                if detail(result)['coverage']['completed']:
                    self.assertEqual(detail(result)['last_witnesses'][0]['input'], 1)
                else:
                    # The last failure of a prefix is not the last failure of the domain: nothing is named.
                    self.assertIsNone(detail(result)['last_witnesses'], budget)
                    self.assertIsNone(detail(result)['failure_counts'], budget)
            self.assertFalse(detail(last_mode(document, 1, used - 1))['coverage']['completed'])

    def test_every_shipped_card_has_the_first_mode_verdict_and_fields(self):
        cases = 0
        for path, schema in shipped_shifts():
            run = judge.candidates if schema.endswith('candidates/1') else judge.check_path
            try:
                first = run(path, budget_work=BUDGET, witness_mode='first')
            except ValueError as refusal:
                with self.subTest(path=path), self.assertRaises(ValueError) as again:
                    run(path, budget_work=BUDGET, witness_mode='first-k-last', witnesses=1)
                self.assertEqual(str(again.exception), str(refusal))
                cases += 1
                continue
            with self.subTest(path=path):
                # With K = 1 the listed witnesses are first mode's own, so everything but the added fields must agree.
                result = run(path, budget_work=BUDGET, witness_mode='first-k-last', witnesses=1)
                self.assertEqual(result['status'], first['status'])
                self.assertEqual(canonical(without_feedback(result)), canonical(without_feedback(first)))
                many = run(path, budget_work=BUDGET, witness_mode='first-k-last', witnesses=LARGE_K)
                same = run(path, budget_work=BUDGET, witness_mode='first-k', witnesses=LARGE_K)
                self.assertEqual(many['status'], first['status'])
                children = zip([r['result'] for r in many['candidates']], [r['result'] for r in same['candidates']]) \
                    if 'candidates' in many else [(many, same)]
                for mine, theirs in children:
                    self.assertEqual(mine.get('failures'), theirs.get('failures'))
                    evidence = mine['evidence_card']['evidence']
                    if evidence.get('last_witnesses'):
                        # With every failing input listed, the last witness of an obligation is its last listed one.
                        for last in evidence['last_witnesses']:
                            listed = [w for w in mine['failures'] if w['obligation'] == last['obligation']]
                            self.assertEqual(last, listed[-1])
            cases += 1
        self.assertEqual(cases, sum(1 for _ in shipped_shifts()))

    def test_invalid_arguments_are_refused_by_name(self):
        with tempfile.TemporaryDirectory() as tmp:
            document = planted(tmp)
            for k in (None, 0, -1, True, 1.0):
                with self.subTest(k=k), self.assertRaisesRegex(ValueError, 'positive.*witnesses'):
                    judge.check(document, budget_work=BUDGET, witness_mode='first-k-last', witnesses=k)
            with self.assertRaisesRegex(ValueError, 'witness-seed'):
                judge.check(document, budget_work=BUDGET, witness_mode='first-k-last', witnesses=1, witness_seed=0)


class LastWitnessReplayAndCliTests(unittest.TestCase):
    def test_replay_reproduces_and_refuses_mismatches_by_name(self):
        with tempfile.TemporaryDirectory() as tmp:
            document = planted(tmp)
            result = last_mode(document, 2)
            evidence = deepcopy(result['evidence_card'])
            self.assertEqual(judge.replay(document, evidence, budget_work=BUDGET, witness_mode='first-k-last', witnesses=2), result)
            for other in ({'witness_mode': 'first'}, {'witness_mode': 'first-k', 'witnesses': 2},
                          {'witness_mode': 'repair', 'witnesses': 2}, {'witness_mode': 'random', 'witness_seed': 0}):
                with self.subTest(other=other), self.assertRaisesRegex(ValueError, 'witness-mode mismatch'):
                    judge.replay(document, evidence, budget_work=BUDGET, **other)
            with self.assertRaisesRegex(ValueError, 'witnesses mismatch'):
                judge.replay(document, evidence, budget_work=BUDGET, witness_mode='first-k-last', witnesses=3)
            tampered = deepcopy(evidence)
            tampered['evidence']['last_witnesses'][0]['input'] = PLANTED_FAILURES[0]
            with self.assertRaisesRegex(ValueError, 'evidence replay mismatch'):
                judge.replay(document, tampered, budget_work=BUDGET, witness_mode='first-k-last', witnesses=2)
            stored = first_k(document, 2)['evidence_card']
            with self.assertRaisesRegex(ValueError, 'witness-mode mismatch'):
                judge.replay(document, stored, budget_work=BUDGET, witness_mode='first-k-last', witnesses=2)

    def test_cli_matches_the_keyword_interface_and_replays(self):
        for filename, schema, run in (('T1.json', judge.PROFILE, judge.check_path),
                                      ('T4.json', 'zal/shift-candidates/1', judge.candidates)):
            path = FIXTURES / filename
            options = ('--witness-mode', 'first-k-last', '--witnesses', '2')
            expected = run(path, budget_work=BUDGET, witness_mode='first-k-last', witnesses=2)
            code, outputs = capture_cli(path, schema, options)
            self.assertEqual(code, {'Found': 0, 'Refuted': 1, 'Unknown': 2}[expected['status']])
            self.assertEqual(json.loads(outputs['stdout']), expected)
            self.assertEqual(outputs['result.json'], (canonical(expected) + '\n').encode())
            with tempfile.TemporaryDirectory() as tmp:
                evidence_path = Path(tmp) / 'evidence.json'
                evidence_path.write_bytes(outputs['evidence.json'])
                replayed_code, replayed = capture_cli(path, schema, (*options, '--replay', str(evidence_path)))
                self.assertEqual((replayed_code, replayed), (code, outputs))
                bad_code, bad = capture_cli(path, schema, ('--witness-mode', 'first-k', '--witnesses', '2',
                                                           '--replay', str(evidence_path)))
                self.assertEqual(bad_code, 2)
                self.assertIn('witness-mode mismatch', json.loads(bad['stderr'])['reason'])
        code, outputs = capture_cli(FIXTURES / 'T1.json', judge.PROFILE, ('--witness-mode', 'first-k-last'))
        self.assertEqual(code, 2)
        self.assertIn('witnesses', json.loads(outputs['stderr'])['reason'])


if __name__ == '__main__':
    unittest.main()
