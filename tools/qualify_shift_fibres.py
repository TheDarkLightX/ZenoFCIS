#!/usr/bin/env python3
"""Offline quality assurance on our open-source judge against frozen stage 1.

Only the production judge supplies verdicts. This serial driver compares first
bytes, judgment fields, stage-1 counts, CLI replay and measured feedback costs.
"""
import argparse
from contextlib import ExitStack
from copy import deepcopy
import functools
import importlib.util
import json
import os
from pathlib import Path
import platform
import sys
import time
import unittest
from unittest.mock import Mock, patch

from shift_witness_qa import check_machine
from shift_baseline_qa import map_first_core_identity, uses_admissible_models

ROOT = Path(__file__).resolve().parents[1]
ZAL = ROOT / 'integrations/zal'
sys.path.insert(0, str(ZAL))
import shift_check as judge
import shift_value  # bind production consumers before isolated baseline imports
from finite_evidence import sha
from zal_notation.core import canonical
import test_shift_fibres as controls
import test_shift_witness as fixtures

BASELINE_REVISION = '0e5c285e'
# Pin the exact bytes, rather than trusting a supplied basename or revision label.
BASELINE_SHA256 = '42e5230a6497857cd77311eb3241346286c3f0df4983b2d507ffe2f5f07d0bbd'
BASELINE_WITNESS_SHA256 = '0e5067d640d50fdac2c170a1d4b7f85457f61f9d8244cdafbbb51f7a6a1e2fff'
SUITES = ('test_shift_check', 'test_shift_review', 'test_shift_work', 'test_shift_value',
          'test_extended_review', 'test_problem_card', 'test_shift_witness', 'test_shift_fibres')


def require(value, message):
    if not value:
        raise AssertionError(message)


def import_file(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def baseline(directory):
    source = directory / 'shift_check.py'
    witness = directory / 'shift_witness.py'
    require(sha(source.read_bytes()) == BASELINE_SHA256, 'baseline is not stage-1 shift_check.py')
    require(sha(witness.read_bytes()) == BASELINE_WITNESS_SHA256, 'baseline is not stage-1 shift_witness.py')
    selection = import_file('stage1_shift_witness', witness)
    with patch.dict(sys.modules, {'shift_witness': selection}):
        module = import_file('stage1_shift_check', source)
    # e091bfd9 replaced zal_notation/core.py by its named-bound refactor; that broke this byte comparison, because
    # the frozen baseline hashed the new core.py into its semantics_version. Apply production's declared
    # first-mode compatibility mapping (shift_baseline_qa), with production's own constants.
    return map_first_core_identity(module)


def outcome(function, *args, **kwargs):
    try:
        return {'value': function(*args, **kwargs)}
    except (ValueError, OSError, KeyError, TypeError) as error:
        return {'refusal': type(error).__name__, 'reason': str(error)}


def extra_outcome(function, *args, **kwargs):
    # Supplemental comparisons must not increment a test's cache-call observer.
    observed = judge.problem_card.interpret
    if isinstance(observed, Mock) and observed._mock_wraps is not None:
        with patch.object(judge.problem_card, 'interpret', observed._mock_wraps):
            return outcome(function, *args, **kwargs)
    return outcome(function, *args, **kwargs)


def invariant_projection(value):
    value = deepcopy(value)
    for field in ('rows', 'failures'):
        if field in value:
            value[field] = []
    detail = value['evidence_card']['evidence']
    detail['witnesses'] = []
    for field in ('witness_policy', 'failure_counts', 'witness_output', 'fibre_report', 'fibre_output', 'fibre_reports'):
        detail.pop(field, None)
    for field in ('witness_work', 'total_work'):
        detail['coverage'].pop(field, None)
    for exclusion in detail['exclusions']:
        exclusion['witnesses'] = []
    for child in value.get('candidates', []):
        child['result'] = invariant_projection(child['result'])
    return value


def counts(value):
    return {'failure_counts': value['evidence_card']['evidence'].get('failure_counts'),
            'candidates': {r['id']: counts(r['result']) for r in value.get('candidates', [])}}


def encode(value):
    return (json.dumps(value) + '\n').encode('utf-8')


def statistics(value):
    detail = value['evidence_card']['evidence']
    report = detail.get('fibre_report')
    return {'status': value['status'], 'coverage': detail['coverage'],
            'result_bytes': len(canonical(value).encode('utf-8')),
            'evidence_bytes': len(canonical(value['evidence_card']).encode('utf-8')),
            **({'fibre_output': detail['fibre_output'], 'fibre_work': report['work'],
                'fibre_totals': report['totals']} if 'fibre_output' in detail else {}),
            'candidates': {r['id']: statistics(r['result']) for r in value.get('candidates', [])}}


class Differential:
    def __init__(self, old):
        self.old = old
        self.depth = 0
        self.test = None
        self.records = []
        self.functions = {name: getattr(judge, name) for name in ('check', 'check_path', 'candidates')}

    def wrapper(self, name):
        current, original = self.functions[name], getattr(self.old, name)

        @functools.wraps(current)
        def wrapped(*args, **kwargs):
            # Since 2.8 a call that names no mode runs repair mode; only a call that names first is first mode.
            if self.depth or kwargs.get('witness_mode') != 'first' or any(
                    kwargs.get(k) is not None for k in ('witness_seed', 'witnesses', 'machine_row_allowance')):
                return current(*args, **kwargs)
            self.depth += 1
            try:
                check_machine()
                old_kwargs = deepcopy({k: v for k, v in kwargs.items()
                                       if k not in {'witness_mode', 'witness_seed', 'witnesses', 'machine_row_allowance'}})
                versioned_model = uses_admissible_models(name, args)
                reference = current if versioned_model else original
                reference_options = {'witness_mode': 'first'} if versioned_model else {}
                old = extra_outcome(reference, *args, **deepcopy(old_kwargs), **reference_options)
                fresh = outcome(current, *args, **kwargs)
                require(encode(old) == encode(fresh), 'default bytes differ: ' + str(self.test))
                explicit = extra_outcome(current, *args, **deepcopy(old_kwargs), witness_mode='first')
                require(encode(old) == encode(explicit), 'explicit first bytes differ: ' + str(self.test))
                selected = extra_outcome(current, *args, **deepcopy(old_kwargs), witness_mode='fibres')
                record = {'test': self.test, 'function': name, 'first_bytes_equal': True,
                          'reference': 'current-admissible-first' if versioned_model else 'frozen-first', 'baseline_bytes_sha256': sha(encode(old))}
                if selected.get('refusal') == 'ReportRefusal':
                    require('decoder' in selected['reason'] or 'form:' in selected['reason'],
                            'unexpected fibre report refusal: ' + str(selected))
                    record['report_unsupported'] = selected['reason']
                elif 'value' in old:
                    require('value' in selected, 'fibres refused an admitted case: ' + str(self.test))
                    require(invariant_projection(old['value']) == invariant_projection(selected['value']),
                            'judgment fields differ: ' + str(self.test))
                    counted = extra_outcome(reference, *args, **deepcopy(old_kwargs), witness_mode='first-k', witnesses=1)
                    require('value' in counted and counts(selected['value']) == counts(counted['value']),
                            'stage-1 counts differ: ' + str(self.test))
                    record.update(same_judgment=True, same_counts=True, measured=statistics(selected['value']))
                else:
                    require(selected == old, 'admission refusal differs: ' + str(self.test))
                    record['same_refusal'] = True
                self.records.append(record)
            finally:
                self.depth -= 1
            if 'value' in fresh:
                return fresh['value']
            return current(*args, **kwargs)  # reproduce the real production exception
        return wrapped


class TestResult(unittest.TextTestResult):
    differential = None

    def startTest(self, test):
        self.differential.test = test.id()
        super().startTest(test)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--baseline', type=Path, required=True)
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args()
    check_machine()
    old = baseline(args.baseline)
    started = time.monotonic()
    examples = []
    for path, schema in fixtures.shipped_shifts():
        check_machine()
        versioned_model = uses_admissible_models('check_path', (path,))
        reference = judge if versioned_model else old
        with patch.dict(sys.modules, {'shift_check': reference}):
            old_code, old_bytes = fixtures.capture_cli(path, schema, ('--witness-mode', 'first') if versioned_model else ())
            counted_code, counted_bytes = fixtures.capture_cli(path, schema, ('--witness-mode', 'first-k', '--witnesses', '1'))
        for options in (('--witness-mode', 'first'),):  # since 2.8 a command with no mode runs repair mode
            require(fixtures.capture_cli(path, schema, options) == (old_code, old_bytes),
                    'CLI first byte mismatch: ' + str(path))
        code, raw = fixtures.capture_cli(path, schema, ('--witness-mode', 'fibres'))
        require(code == old_code == counted_code, 'CLI exit differs: ' + str(path))
        row = {'reference': 'current-admissible-first' if versioned_model else 'frozen-first', 'path': str(path.relative_to(ROOT)), 'exit': code, 'first_bytes_equal': True,
               'baseline_output_sha256': {k: sha(v) for k, v in old_bytes.items()}}
        if 'result.json' in old_bytes:
            first, counted, selected = [json.loads(p['result.json']) for p in (old_bytes, counted_bytes, raw)]
            require(invariant_projection(first) == invariant_projection(selected), 'CLI judgment differs: ' + str(path))
            require(counts(counted) == counts(selected), 'CLI stage-1 counts differ: ' + str(path))
            row.update(same_judgment=True, same_counts=True, measured=statistics(selected),
                       result_file_bytes=len(raw['result.json']), evidence_file_bytes=len(raw['evidence.json']))
        else:
            require(raw == old_bytes, 'CLI admission refusal differs: ' + str(path))
            row['same_refusal'] = True
        examples.append(row)
    differential = Differential(old)
    TestResult.differential = differential
    with ExitStack() as stack:
        for name in differential.functions:
            stack.enter_context(patch.object(judge, name, differential.wrapper(name)))
        result = unittest.TextTestRunner(verbosity=1, resultclass=TestResult).run(
            unittest.defaultTestLoader.loadTestsFromNames(SUITES))
    # The generated card must resolve its endpoints from its own directory too.
    example_dir = (args.out.parent / 'worked-example').resolve()
    document = controls.generated(example_dir)
    (example_dir / 'card.json').write_text(json.dumps(document, indent=2) + '\n')
    worked = judge.check(document, budget_work=controls.BUDGET, witness_mode='fibres')
    (example_dir / 'result.json').write_text(canonical(worked) + '\n')
    (example_dir / 'evidence.json').write_text(canonical(worked['evidence_card']) + '\n')
    payload = {'baseline_revision': BASELINE_REVISION, 'baseline_source_sha256': BASELINE_SHA256,
               'baseline_witness_sha256': BASELINE_WITNESS_SHA256, 'platform': platform.platform(),
               'cpu': sorted(os.sched_getaffinity(0)), 'nice': os.nice(0),
               'elapsed_seconds': time.monotonic() - started, 'tests_run': result.testsRun,
               'tests_pass': result.wasSuccessful(), 'examples': examples, 'test_fixtures': differential.records,
               'worked_example': statistics(worked), 'command': sys.argv,
               'source_sha256': {p.name: sha(p.read_bytes()) for p in judge._FILES},
               'qa_source_sha256': {p.name: sha(p.read_bytes()) for p in (
                   Path(__file__), Path(__file__).with_name('shift_witness_qa.py'), Path(__file__).with_name('shift_baseline_qa.py'),
                   Path(controls.__file__), Path(fixtures.__file__))}}
    args.out.write_text(json.dumps(payload, indent=2) + '\n')
    print(json.dumps({'examples': len(examples), 'test_fixture_calls': len(differential.records),
                      'tests': result.testsRun, 'passed': result.wasSuccessful()}))
    return 0 if result.wasSuccessful() else 1


if __name__ == '__main__':
    raise SystemExit(main())
