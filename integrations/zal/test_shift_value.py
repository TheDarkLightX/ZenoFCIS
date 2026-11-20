"""Offline QA: complete composition charging, checked solvers, empirical limits."""
from copy import deepcopy
from fractions import Fraction
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import shift_value_cost as costs

import shift_value as V
from finite_evidence import sha
from test_shift_check import FIXTURES, expr

# Caller QA allowance: two inputs, at most a few dozen terms per invocation,
# two measured repeats and no warmup. Not a semantic execution bound.
BUDGET = 10000


def specification(term, name='program'):
    return {'name': name, 'program': expr(term), 'semantic_bound': {'steps': 100, 'reason': 'QA expression has fewer than 100 visited terms'}}


def value_card(shift='identity', kind='certified'):
    path = FIXTURES / (shift + '.json')
    return {'schema': V.PROFILE, 'id': 'value', 'shift': {'path': str(path), 'sha256': sha(path.read_bytes())},
            'preprocess': specification(['const', 0], 'construction'),
            'target_solver': {**specification(['var', 'p'], 'target_zero'), 'scope': 'declared-target-domain'},
            'incumbent': specification(['const', 0], 'incumbent_zero'),
            'amortisation': {'queries': 2, 'reason': 'QA workload uses the constructed value twice'},
            'workload': {'weights': [{'input': i, 'weight': {'numerator': 1, 'denominator': 2}} for i in range(2)]},
            'metric': {'kind': 'certified', 'aggregate': 'expected'} if kind == 'certified' else
                      {'kind': 'estimated', 'aggregate': 'mean', 'repeats': 2, 'warmup': 0, 'time_limit_seconds': 20, 'selection_used': True}}


class ValueTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def save(self, name, document):
        path = self.root / name; path.write_text(json.dumps(document)); return path

    def test_exact_expected_rational_cost_and_amortisation(self):
        self.assertEqual(V.weighted([2, 4], [Fraction(1, 2), Fraction(1, 2)]), 3)
        result = V.check(value_card(), budget_work=BUDGET)
        self.assertEqual(result['status'], 'Found')
        cost = result['evidence_card']['cost']
        self.assertEqual(cost['kind'], 'certified')
        self.assertEqual(cost['composition'], V.rational(Fraction(7, 2)))
        self.assertEqual(cost['incumbent_cost'], V.rational(1))
        self.assertEqual(cost['saving'], V.rational(Fraction(-5, 2)))
        self.assertEqual(cost['solver_or_oracle'], 'target_zero')
        rows = result['evidence_card']['evidence']['measurement']['certified_counts']['rows']
        self.assertEqual([r['total'] for r in rows], [3, 3])

    def test_hidden_target_solver_work_is_charged(self):
        document = value_card()
        document['target_solver']['program'] = expr(['sum', 'v', ['list', ['const', 0], ['const', 0], ['const', 0]], ['var', 'v']])
        result = V.check(document, budget_work=BUDGET)
        self.assertEqual(result['status'], 'Found')
        counts = result['evidence_card']['evidence']['measurement']['certified_counts']
        self.assertEqual(counts['rows'][0]['target_solver'], 8)
        self.assertEqual(counts['rows'][0]['total'], 10)
        self.assertEqual(result['score'], V.rational(Fraction(21, 2)))

    def test_T1_T2_require_replayed_passing_shift(self):
        for fixture in ('T1', 'T2'):
            with patch.object(costs, 'measurement', side_effect=AssertionError('timed invalid shift')):
                result = V.check(value_card(fixture, 'estimated'), budget_work=BUDGET)
                self.assertEqual(result['status'], 'Refuted')
                self.assertIsNone(result['score'])
        document = value_card(); document['claimed_status'] = 'Found'
        with self.assertRaisesRegex(ValueError, 'unknown keys'): V.check(document, budget_work=BUDGET)

    def test_T3_decoder_and_solver_semantic_failures_are_not_timed(self):
        with patch.object(costs, 'measurement', side_effect=AssertionError('timed invalid program')):
            result = V.check(value_card('T3', 'estimated'), budget_work=BUDGET)
            self.assertEqual(result['status'], 'Refuted')
            self.assertTrue(any(f['reason'] == 'semantic-bound-exceeded' for f in result['failures']))
            document = value_card(kind='estimated')
            document['target_solver']['program'] = expr(['add', ['const', 0], ['const', 0]])
            document['target_solver']['semantic_bound']['steps'] = 2
            result = V.check(document, budget_work=BUDGET)
            self.assertEqual(result['status'], 'Refuted')
            self.assertEqual(result['failures'][0]['stage'], 'target-solver')

    def test_target_solver_and_incumbent_are_both_checked(self):
        for field, stage in [('target_solver', 'target-solver'), ('incumbent', 'incumbent')]:
            document = value_card(); document[field]['program'] = expr(['const', 1])
            result = V.check(document, budget_work=BUDGET)
            self.assertEqual(result['status'], 'Refuted')
            self.assertTrue(any(f['stage'] == stage for f in result['failures']))

    def test_workload_and_cost_model_are_not_proposer_numbers(self):
        for mutate in (lambda d: d['workload']['weights'].pop(),
                       lambda d: d['workload']['weights'][0]['weight'].update(numerator=0),
                       lambda d: d['amortisation'].update(queries=0),
                       lambda d: d['metric'].update(cost=1),
                       lambda d: d.update(measurements=[1])):
            document = value_card(); mutate(document)
            with self.assertRaises(ValueError): V.check(document, budget_work=BUDGET)

    def test_T5_measured_samples_remain_estimated_with_uncertainty(self):
        document = value_card(kind='estimated')
        result = V.check(document, budget_work=BUDGET)
        self.assertEqual(result['status'], 'Found')
        evidence = result['evidence_card']
        self.assertEqual(evidence['cost']['kind'], 'estimated')
        self.assertEqual(evidence['result']['optimality'], 'not-claimed')
        self.assertIn('sample_variance', evidence['cost']['uncertainty'])
        self.assertTrue(evidence['cost']['selection_used'])
        measured = evidence['evidence']['measurement']['measured']
        self.assertEqual(len(measured['samples']), 2)
        self.assertIn('fresh serial child', measured['environment']['process'])
        self.assertEqual(evidence['evidence']['measurement']['certified_counts']['units'], 'finite-expression term/search-state visits')
        costs = [Fraction(sample['construction_ns'], 2) + sum(Fraction(row['composition_ns'], 2) for row in sample['rows']) for sample in measured['samples']]
        self.assertEqual(result['score'], V.rational(sum(costs) / 2))

    def test_T4_measurement_budget_stop_preserves_other_found_candidate(self):
        certified = V.check(value_card(), budget_work=BUDGET)
        used = certified['evidence_card']['evidence']['measurement']['certified_counts']['verification_work_used']
        document = value_card(kind='estimated')
        stopped = V.check(document, budget_work=used + 1)
        self.assertEqual(stopped['status'], 'Unknown')
        self.assertEqual(stopped['shift_status'], 'Found')
        self.assertIsNone(stopped['score'])
        self.save('cheap.json', document); self.save('known.json', document)
        manifest = self.save('candidates.json', {'schema': 'zal/value-candidates/1', 'candidates': [
            {'id': 'cheap-unresolved', 'path': 'cheap.json', 'budget_work': used + 1},
            {'id': 'known', 'path': 'known.json', 'budget_work': BUDGET}]})
        result = V.candidates(manifest, budget_work=BUDGET)
        self.assertEqual(result['status'], 'Found')
        self.assertEqual(result['selected_candidate'], 'known')
        self.assertEqual(result['evidence_card']['result']['optimality'], 'unresolved')
        self.assertEqual(result['evidence_card']['result']['unresolved_obligations'], ['candidate:cheap-unresolved'])
        self.assertIn('lowest estimated', result['evidence_card']['cost']['comparison'])

    def test_stopped_and_refuted_value_checks_retain_consumed_work(self):
        complete = V.check(value_card(), budget_work=BUDGET)
        total = complete['evidence_card']['evidence']['measurement']['certified_counts']['verification_work_used']
        stopped = V.check(value_card(), budget_work=total - 1)
        self.assertEqual(stopped['status'], 'Unknown')
        coverage = stopped['evidence_card']['evidence']['coverage']
        self.assertEqual(coverage['work'], total - 1)
        self.assertTrue(coverage['work_exact'])
        self.assertLess(coverage['shift_work'], coverage['work'])
        bad = value_card(); bad['target_solver']['program'] = expr(['const', 1])
        refuted = V.check(bad, budget_work=BUDGET)
        self.assertEqual(refuted['status'], 'Refuted')
        coverage = refuted['evidence_card']['evidence']['coverage']
        self.assertGreater(coverage['work'], coverage['shift_work'])
        self.assertTrue(coverage['work_exact'])
        measured = V.check(value_card(kind='estimated'), budget_work=total + 1)
        self.assertEqual(measured['status'], 'Unknown')
        self.assertEqual(measured['evidence_card']['evidence']['coverage']['work'], total + 1)

    def test_child_timeout_is_unknown_not_a_zero_cost(self):
        with patch.object(costs.subprocess, 'run', side_effect=subprocess.TimeoutExpired('measure', 1)):
            result = V.check(value_card(kind='estimated'), budget_work=BUDGET)
        self.assertEqual(result['status'], 'Unknown')
        self.assertIsNone(result['score'])
        self.assertEqual(result['evidence_card']['evidence']['measurement']['measured']['reason'], 'measurement-time-allowance-exhausted')
        self.assertFalse(result['evidence_card']['evidence']['coverage']['work_exact'])

    def test_cli_and_input_ownership(self):
        document = value_card(); before = deepcopy(document)
        path = self.save('value.json', document)
        result = V.check(document, budget_work=BUDGET)
        call = subprocess.run([sys.executable, '-B', str(Path(V.__file__).with_name('run.py')), 'shift-value', str(path),
                               '--budget-work', str(BUDGET), '--out', str(self.root / 'out')], capture_output=True, text=True)
        self.assertEqual(call.returncode, 0, call.stderr)
        packet=json.loads(call.stdout)
        self.assertEqual(packet.pop('value_sha256'), hashlib.sha256(path.read_bytes()).hexdigest())
        self.assertEqual(packet, result)
        result['evidence_card']['cost']['amortisation']['queries'] = 99
        self.assertEqual(document, before)

if __name__ == '__main__': unittest.main()
