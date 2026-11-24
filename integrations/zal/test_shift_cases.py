"""Witness mode `cases` (2.8): per-case provenance inside the shift judge.

For each declared case of a caller's case expression over x and each obligation, the judge reports the exact
failing-input count, the first witness and the case's verification work. The verdict, obligations, verification
work and first witnesses equal those of the existing modes. These tests were committed, and recorded failing,
before the implementation.
"""
from contextlib import redirect_stderr, redirect_stdout
from copy import deepcopy
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import shift_check as judge
import shift_family
import shift_family_card as cards
from finite_evidence import read_json, sha
from test_shift_check import BUDGET, FIXTURES
from test_shift_witness import GOLDEN, PREVIOUS_GOLDEN, capture_cli, planted, shipped_shifts
from zal_notation.core import MAX_BYTES, canonical, loads

HERE = Path(__file__).resolve().parent
WITHDRAWAL = HERE / 'examples/shift-search/withdrawal-pause'
PILOT_PIECES = HERE / 'test-data/shift-search-pilot-pieces.json'
# The judge's own failure sites (shift_witness.FAILURE_OBLIGATIONS), stated again so a change is caught.
FAILURE_SITES = ('encoder', 'decoder', 'C1', 'C2', 'nonvacuity')
# One case holding every input: the split every card admits.
ONE = {'schema': 'zal/shift-case-split/1', 'cases': ['all'],
       'program': {'schema': 'zal/finite-expression/1', 'expression': ['const', 'all']},
       'semantic_bound': {'steps': 1, 'reason': 'One constant term.'}}
# The pilot's split: the class of the source pause, p == 0, p == 1 or p > 1.
PAUSE = ['get', ['get', ['var', 'x'], ['const', 'variables']], ['const', 'pause']]
PAUSE_CLASS = {'schema': 'zal/shift-case-split/1', 'cases': ['0', '1', '2'],
               'program': {'schema': 'zal/finite-expression/1', 'expression':
                           ['let', 'p', PAUSE, ['if', ['eq', ['var', 'p'], ['const', 0]], ['const', '0'],
                                                ['if', ['eq', ['var', 'p'], ['const', 1]], ['const', '1'],
                                                 ['const', '2']]]]},
               'semantic_bound': {'steps': 16, 'reason': 'Loop-free: 16 terms, each visited at most once.'}}
# Machine rows at the parser maximum: first-k with this K lists every failing input (SHIFT_WITNESSES.md).
from test_domain_caps import OLD_TUPLES

COMPLETE_K = OLD_TUPLES
# The pilot's control cards (pilot-REPORT.md: D1 control t008 and t000; H2 Found decoder t020, t006, t089;
# H3 plants t004 in class 0 and t032 in class 2).
CONTROL_CARDS = (('t000', 't000', 't000'), ('t008', 't008', 't008'), ('t020', 't006', 't089'),
                 ('t004', 't004', 't083'), ('t007', 't004', 't032'))
CONTROL_VALUES = (1, 2, 3, 4)
# Values of the withdrawal family: the parser maximum C = 21 (720(C+1) <= 16384, SHIFT_FAMILIES.md), where the
# complete first-k listing of the all-zero card exceeds the exchange bound (measured 2026-11-17: refused).
EXCHANGE_C = 21
WITHDRAWAL_BUDGET = 1907282
ROUND_TWO_FIRST_GOLDEN_SHA256 = '5ebba70100140149dbb6ec4a486023ca9b039678e47099d052793a0280256da6'
ROW_ALLOWANCE = 15840


def pause_class(x):
    """Independent attribution rule, the pilot's class_of."""
    pause = x['variables']['pause']
    return '0' if pause == 0 else '1' if pause == 1 else '2'


def report_of(result):
    return result['evidence_card']['evidence']['case_report']


def withdrawal_card(root, ids):
    """The pilot's decoder over the pilot's frozen piece table, on the shipped search base card."""
    table = {p['id']: p for p in json.loads(PILOT_PIECES.read_text())}
    request = read_json(WITHDRAWAL / 'request.json')
    base = read_json(WITHDRAWAL / 'base.json')
    for side in ('source', 'target'):
        base[side]['path'] = str((WITHDRAWAL / base[side]['path']).resolve())

    def fill(term):
        if term[0] == 'hole':
            return deepcopy(table[ids[int(term[1])]]['expression'])
        if term[0] in {'const', 'var', 'param'}:
            return term
        if term[0] == 'record':
            return ['record', {k: fill(v) for k, v in term[1].items()}]
        if term[0] == 'let':
            return ['let', term[1], fill(term[2]), fill(term[3])]
        return [term[0], *[fill(v) for v in term[1:]]]

    base['id'] = 'control-' + '-'.join(ids)
    base['decoder'] = {'interface': "g: D x Y' -> Y",
                       'program': {'schema': 'zal/finite-expression/1',
                                   'expression': fill(request['decoder']['skeleton'])}}
    path = Path(root) / (base['id'] + '.json')
    path.write_text(json.dumps(base))
    return path


def instance(card, c, root):
    out = Path(root) / ('C' + str(c))
    cards.instantiate(read_json(card), {'C': c}, base=card.parent, out=out)
    return out / 'card.json'


class AgreementTests(unittest.TestCase):
    def assert_same(self, first, cases):
        self.assertEqual(first['status'], cases['status'])
        self.assertEqual(first['evidence_card']['shift_obligations'], cases['evidence_card']['shift_obligations'])
        self.assertEqual(first['evidence_card']['result'], cases['evidence_card']['result'])
        for field in ('work', 'completed', 'source_inputs', 'visited_inputs'):
            self.assertEqual(first['evidence_card']['evidence']['coverage'].get(field),
                             cases['evidence_card']['evidence']['coverage'].get(field), field)

    def assert_report_adds_up(self, result, counts):
        report = report_of(result)
        coverage = result['evidence_card']['evidence']['coverage']
        if not coverage['completed']:
            self.assertFalse(report['completed'])
            return
        self.assertTrue(report['completed'], report)
        self.assertEqual(report['shared_work'] + sum(e['work'] for e in report['cases']), coverage['work'])
        self.assertEqual(sum(e['inputs'] for e in report['cases']), coverage['source_inputs'])
        for obligation, count in counts.items():
            self.assertEqual(sum(e['failures'][obligation]['count'] for e in report['cases']), count, obligation)

    def test_shipped_cards_keep_verdict_obligations_work_and_first_witnesses(self):
        cases = 0
        for path, schema in shipped_shifts():
            with self.subTest(path=path):
                function = judge.check_path if schema == judge.PROFILE else judge.candidates
                try:
                    first = function(path, budget_work=BUDGET, witness_mode='first')
                except ValueError as error:
                    with self.assertRaises(ValueError) as caught:
                        function(path, budget_work=BUDGET, witness_mode='cases', case_split=ONE)
                    self.assertEqual(str(caught.exception), str(error))
                    continue
                listing = function(path, budget_work=BUDGET, witness_mode='first-k', witnesses=COMPLETE_K)
                result = function(path, budget_work=BUDGET, witness_mode='cases', case_split=ONE)
                if schema == judge.PROFILE:
                    self.assert_same(first, result)
                    self.assertEqual(first['evidence_card']['evidence']['witnesses'],
                                     result['evidence_card']['evidence']['witnesses'])
                    counts = listing['evidence_card']['evidence']['failure_counts']
                    self.assertEqual(result['evidence_card']['evidence']['failure_counts'], counts)
                    self.assert_report_adds_up(result, counts or {})
                    self.assertEqual(result['rows'], [])
                else:
                    self.assertEqual(first['status'], result['status'])
                    for a, b, c in zip(first['candidates'], result['candidates'], listing['candidates']):
                        self.assertEqual(a['result']['status'], b['result']['status'])
                        self.assertEqual(a['result']['evidence_card']['evidence']['coverage'].get('work'),
                                         b['result']['evidence_card']['evidence']['coverage'].get('work'))
                        self.assertIn('case_report', b['result']['evidence_card']['evidence'])
                        counts = c['result']['evidence_card']['evidence'].get('failure_counts')
                        if counts is not None and b['result']['status'] in {'Found', 'Refuted'}:
                            self.assert_report_adds_up(b['result'], counts)
                cases += 1
        self.assertGreater(cases, 0)

    def test_pilot_control_cards_agree_with_first_k_and_its_independent_attribution(self):
        with tempfile.TemporaryDirectory() as tmp:
            for ids in CONTROL_CARDS:
                card = withdrawal_card(tmp, ids)
                for c in CONTROL_VALUES:
                    with self.subTest(card=ids, C=c):
                        path = instance(card, c, Path(tmp) / card.stem)
                        options = {'budget_work': WITHDRAWAL_BUDGET, 'machine_row_allowance': ROW_ALLOWANCE}
                        listing = judge.check_path(path, witness_mode='first-k', witnesses=COMPLETE_K, **options)
                        result = judge.check_path(path, witness_mode='cases', case_split=PAUSE_CLASS, **options)
                        self.assert_same(listing, result)
                        counts = listing['evidence_card']['evidence']['failure_counts']
                        self.assertEqual(result['evidence_card']['evidence']['failure_counts'], counts)
                        self.assert_report_adds_up(result, counts)
                        # Independent attribution of the complete listing by the class of each failing input.
                        expected = {k: {o: [] for o in counts} for k in PAUSE_CLASS['cases']}
                        for witness in listing['evidence_card']['evidence']['witnesses']:
                            expected[pause_class(witness['input'])][witness['obligation']].append(witness)
                        report = {e['case']: e for e in report_of(result)['cases']}
                        for k, by_obligation in expected.items():
                            for obligation, witnesses in by_obligation.items():
                                entry = report[k]['failures'][obligation]
                                self.assertEqual(entry['count'], len(witnesses), (k, obligation))
                                self.assertEqual(entry['first'], witnesses[0] if witnesses else None, (k, obligation))
                            self.assertEqual(report[k]['failing_inputs'],
                                             len({canonical(w['input']) for ws in by_obligation.values() for w in ws}))

    def test_output_is_bounded_by_cases_times_obligations_and_returns_where_first_k_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            card = withdrawal_card(tmp, ('t000', 't000', 't000'))
            split = tmp / 'split.json'
            split.write_text(json.dumps(PAUSE_CLASS))
            for role, value in (('development', 1), ('held-out', EXCHANGE_C)):
                (tmp / (role + '.json')).write_text(json.dumps(
                    {'schema': 'zal/shift-family-values/1', 'id': role, 'reason': 'QA', 'values': [{'C': value}]}))
            common = ['check', str(card), '--development', str(tmp / 'development.json'), '--held-out',
                      str(tmp / 'held-out.json'), '--budget-work', str(WITHDRAWAL_BUDGET),
                      '--machine-row-allowance', str(ROW_ALLOWANCE)]
            err = io.StringIO()
            with redirect_stdout(io.StringIO()), redirect_stderr(err):
                code = shift_family.main([*common, '--witness-mode', 'first-k', '--witnesses', str(COMPLETE_K),
                                          '--out', str(tmp / 'listing')])
            self.assertEqual(code, 2)
            self.assertIn('budget exceeded', json.loads(err.getvalue())['reason'])
            out = io.StringIO()
            with redirect_stdout(out), redirect_stderr(io.StringIO()):
                code = shift_family.main([*common, '--witness-mode', 'cases', '--cases', str(split),
                                          '--out', str(tmp / 'cases')])
            self.assertEqual(code, 1)
            for path in (tmp / 'cases').rglob('*.json'):
                self.assertLessEqual(len(path.read_bytes()), MAX_BYTES, path)
            evidence = read_json(tmp / 'cases/held-out/0/evidence.json')['evidence']
            self.assertEqual(evidence['case_output']['entry_bound'],
                             len(PAUSE_CLASS['cases']) * len(evidence['failure_counts']))
            self.assertLessEqual(evidence['case_output']['witnesses'], evidence['case_output']['entry_bound'])
            self.assertLessEqual(evidence['case_output']['canonical_bytes'], MAX_BYTES)
            self.assertEqual(sum(e['failures'][o]['count'] for e in evidence['case_report']['cases']
                                 for o in evidence['failure_counts']), sum(evidence['failure_counts'].values()))


class VersionedChangeTests(unittest.TestCase):
    def test_previous_first_mode_golden_bytes_are_preserved(self):
        self.assertEqual(sha((PREVIOUS_GOLDEN.parent / 'shift-adoption-first-bytes.json').read_bytes()),
                         ROUND_TWO_FIRST_GOLDEN_SHA256)
        self.assertEqual(sha((PREVIOUS_GOLDEN.parent/'shift-adoption-r3-first-bytes.json').read_bytes()),
                         '084f32dc2dbd0f1f6610336ac63be34dbf42ddff845e38539bd0ec83a43b53f4')
        self.assertEqual(sha((PREVIOUS_GOLDEN.parent/'shift-adoption-r5-first-bytes.json').read_bytes()), '54c943b0fcd6c9bbbb1d15e8cf004260d7d56fa2494e581d3ae8f7d0ae364f93')
        self.assertEqual(sha((PREVIOUS_GOLDEN.parent/'shift-adoption-r6-first-bytes.json').read_bytes()),
                         '2d3c1ab463b7f5c7db666c56adc67dc94f99d2848459276b27ba0bf460881a01')
        self.assertEqual(sha((PREVIOUS_GOLDEN.parent/'shift-adoption-r7-first-bytes.json').read_bytes()),
                         'efe58d44164af5d3dee951fe3fac93d382fbe981d8bfbdd8e6baac77f40fc485')
        self.assertEqual(sha(PREVIOUS_GOLDEN.read_bytes()),
                         'e91df355a550c63ea9459bfed68902fe0ab24f395a6ac01a6475d42433d12c1d')

    def test_this_revision_has_its_own_golden_and_keeps_the_previous_one(self):
        golden = read_json(GOLDEN)
        self.assertEqual(golden['revision'], '2.8-shift-adoption-round-9')
        self.assertEqual(golden['previous_golden_sha256'], sha(PREVIOUS_GOLDEN.read_bytes()))
        self.assertEqual(set(golden['cases']), set(read_json(PREVIOUS_GOLDEN)['cases']))


class InterfaceTests(unittest.TestCase):
    def test_mode_needs_a_split_and_a_split_needs_the_mode(self):
        document = read_json(FIXTURES / 'T1.json')
        with self.assertRaisesRegex(ValueError, 'cases witness-mode requires a case split'):
            judge.check(document, base=FIXTURES, budget_work=BUDGET, witness_mode='cases')
        with self.assertRaisesRegex(ValueError, 'case split requires witness-mode cases'):
            judge.check(document, base=FIXTURES, budget_work=BUDGET, witness_mode='first', case_split=ONE)
        with self.assertRaisesRegex(ValueError, 'witnesses requires'):
            judge.check(document, base=FIXTURES, budget_work=BUDGET, witness_mode='cases', case_split=ONE,
                        witnesses=1)
        for broken, reason in ((dict(ONE, cases=[]), 'nonempty list of cases'),
                               (dict(ONE, cases=['a', 'a']), 'duplicate case value'),
                               (dict(ONE, schema='other'), 'unsupported case split schema')):
            with self.subTest(reason=reason), self.assertRaisesRegex(ValueError, reason):
                judge.check(document, base=FIXTURES, budget_work=BUDGET, witness_mode='cases', case_split=broken)

    def test_case_fault_or_undeclared_case_withholds_the_report_and_keeps_the_verdict(self):
        with tempfile.TemporaryDirectory() as tmp:
            document = planted(tmp)
            first = judge.check(document, budget_work=BUDGET, witness_mode='first')
            for split, reason in ((dict(ONE, program={'schema': 'zal/finite-expression/1',
                                                      'expression': ['get', ['var', 'x'], ['const', 'missing']]}),
                                   'case-expression-fault'),
                                  (dict(ONE, program={'schema': 'zal/finite-expression/1',
                                                      'expression': ['var', 'x']}), 'case-outside-declared-set')):
                with self.subTest(reason=reason):
                    result = judge.check(document, budget_work=BUDGET, witness_mode='cases', case_split=split)
                    self.assertEqual(result['status'], first['status'])
                    self.assertEqual(report_of(result)['reason'], reason)
                    self.assertFalse(report_of(result)['completed'])

    def test_planted_failures_are_counted_once_per_input_and_attributed_to_their_case(self):
        with tempfile.TemporaryDirectory() as tmp:
            document = planted(tmp)                    # C1 fails exactly at 1, 4, 8 and 11, twice per input
            split = dict(ONE, cases=['low', 'high'], program={
                'schema': 'zal/finite-expression/1',
                'expression': ['if', ['lt', ['var', 'x'], ['const', 6]], ['const', 'low'], ['const', 'high']]},
                semantic_bound={'steps': 6, 'reason': 'Loop-free: 6 terms.'})
            result = judge.check(document, budget_work=BUDGET, witness_mode='cases', case_split=split)
            report = {e['case']: e for e in report_of(result)['cases']}
            self.assertEqual(report['low']['failures']['C1']['count'], 2)
            self.assertEqual(report['high']['failures']['C1']['count'], 2)
            self.assertEqual(report['low']['failures']['C1']['first']['input'], 1)
            self.assertEqual(report['high']['failures']['C1']['first']['input'], 8)
            self.assertEqual(report['low']['inputs'] + report['high']['inputs'], 12)
            self.assertEqual(result['evidence_card']['evidence']['failure_counts']['C1'], 4)

    def test_cli_and_replay_reproduce_the_report_and_refuse_a_different_split(self):
        with tempfile.TemporaryDirectory() as tmp:
            split = Path(tmp) / 'split.json'
            split.write_text(json.dumps(ONE))
            code, outputs = capture_cli(FIXTURES / 'T1.json', judge.PROFILE,
                                        ('--witness-mode', 'cases', '--cases', str(split)))
            self.assertEqual(code, 1, outputs['stderr'])
            evidence = json.loads(outputs['evidence.json'])
            self.assertEqual(evidence['evidence']['witness_policy']['case_split'], ONE)
            self.assertTrue(evidence['evidence']['case_report']['completed'])
            document = read_json(FIXTURES / 'T1.json')
            replayed = judge.replay(document, evidence, base=FIXTURES, budget_work=BUDGET)
            self.assertEqual(canonical(replayed['evidence_card']), canonical(evidence))
            other = dict(ONE, cases=['every'], program={'schema': 'zal/finite-expression/1',
                                                        'expression': ['const', 'every']})
            with self.assertRaisesRegex(ValueError, 'case split mismatch'):
                judge.replay(document, evidence, base=FIXTURES, budget_work=BUDGET, witness_mode='cases',
                             case_split=other)

    def test_cases_mode_is_versioned_in_the_identity(self):
        self.assertIn('shift_cases.py', judge._LOADED)
        self.assertNotEqual(judge.identity(witness_mode='cases'), judge.identity())


if __name__ == '__main__':
    unittest.main()
