#!/usr/bin/env python3
"""Offline quality assurance on our open-source shift judge.

Drive the production and frozen baseline judges; compare bytes and verdicts.
This driver never supplies a verdict. Run serially under the caller's CPU,
priority and address-space limits, with a pristine shift_check.py from 3f856596.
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

from shift_witness_qa import check_machine as machine_check
from shift_baseline_qa import map_first_core_identity, uses_admissible_models

ROOT = Path(__file__).resolve().parents[1]
ZAL = ROOT / 'integrations/zal'
sys.path.insert(0, str(ZAL))
import shift_check as judge
import shift_value  # bind existing consumers before the isolated baseline CLI import
from finite_evidence import sha
import test_shift_witness as fixtures

BASELINE_SHA256 = judge.FIRST_CHECKER_SOURCE_SHA256
# Include every repository test module which invokes this judge. Problem,
# model/export and value consumers add endpoint and refusal coverage.
SUITES = ('test_shift_check', 'test_shift_review', 'test_shift_work', 'test_shift_value',
          'test_extended_review', 'test_problem_card', 'test_shift_witness')
MODES = ({'witness_mode': 'random', 'witness_seed': 0},
         {'witness_mode': 'random', 'witness_seed': -7},
         {'witness_mode': 'first-k', 'witnesses': 1},
         {'witness_mode': 'first-k', 'witnesses': fixtures.PLANTED_INPUTS})


def need(ok, message):
    if not ok:
        raise AssertionError(message)


def baseline(path):
    need(path.name == 'shift_check.py', 'baseline file must retain its original basename for source identity')
    need(sha(path.read_bytes()) == BASELINE_SHA256, 'baseline source is not 3f856596')
    spec = importlib.util.spec_from_file_location('shift_check_frozen_3f856596', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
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
    # The existing cache test observes the real invocation's interpreter call
    # count. Repetitions must execute the same interpreter without incrementing
    # that test-only observer. Production behavior and real call counts remain.
    observed = judge.problem_card.interpret
    if isinstance(observed, Mock) and observed._mock_wraps is not None:
        with patch.object(judge.problem_card, 'interpret', observed._mock_wraps):
            return outcome(function, *args, **kwargs)
    return outcome(function, *args, **kwargs)


def invariant_projection(result):
    """Strip only feedback fields; all judgment and verification fields remain."""
    result = deepcopy(result)
    if 'rows' in result:
        result['rows'] = []
    if 'failures' in result:
        result['failures'] = []
    detail = result['evidence_card']['evidence']
    detail['witnesses'] = []
    for key in ('witness_policy', 'failure_counts', 'witness_output'):
        detail.pop(key, None)
    for key in ('witness_work', 'total_work'):
        detail['coverage'].pop(key, None)
    for exclusion in detail['exclusions']:
        exclusion['witnesses'] = []
    for entry in result.get('candidates', []):
        entry['result'] = invariant_projection(entry['result'])
    return result


def encode(value):
    # Match main() stdout, including insertion order. File transport also uses
    # the shared canonical serializer, checked separately by CLI comparisons.
    return (json.dumps(value) + '\n').encode()


class Differential:
    def __init__(self, old):
        self.old = old
        self.depth = 0
        self.records = []
        self.test = None
        self.functions = {name: getattr(judge, name) for name in ('check', 'check_path', 'candidates')}

    def wrapper(self, name):
        current = self.functions[name]
        original = getattr(self.old, name)

        @functools.wraps(current)
        def wrapped(*args, **kwargs):
            # Nested calls belong to the enclosing comparison. At the outer
            # boundary, clone scratch handles before any real work is spent.
            if self.depth:
                return current(*args, **kwargs)
            # Since 2.8 a call that names no mode runs repair mode; only a call that names first is first mode.
            if (kwargs.get('witness_mode') != 'first' or kwargs.get('witness_seed') is not None
                    or kwargs.get('witnesses') is not None or kwargs.get('machine_row_allowance') is not None):
                return current(*args, **kwargs)
            self.depth += 1
            try:
                machine_check()
                legacy_kwargs = deepcopy({k: v for k, v in kwargs.items()
                                          if k not in {'witness_mode', 'witness_seed', 'witnesses', 'machine_row_allowance'}})
                versioned_model = uses_admissible_models(name, args)
                reference = current if versioned_model else original
                reference_options = {'witness_mode': 'first'} if versioned_model else {}
                old = extra_outcome(reference, *args, **deepcopy(legacy_kwargs), **reference_options)
                fresh = outcome(current, *args, **kwargs)
                need(encode(old) == encode(fresh), 'default bytes differ: ' + str(self.test) + ':' + name)
                explicit = extra_outcome(current, *args, **{**deepcopy(legacy_kwargs), 'witness_mode': 'first'})
                need(encode(old) == encode(explicit), 'explicit first bytes differ: ' + str(self.test))
                record = {'test': self.test, 'function': name, 'reference': 'current-admissible-first' if versioned_model else 'frozen-first', 'baseline_bytes_sha256': sha(encode(old)),
                          'default_bytes_equal': True, 'first_bytes_equal': True, 'modes': []}
                modes = MODES
                if self.test.endswith('test_full_domain_witness_output_bound'):
                    modes += ({'witness_mode': 'first-k', 'witnesses': fixtures.FULL_DOMAIN_K},)
                for options in modes:
                    selected = extra_outcome(current, *args, **deepcopy(legacy_kwargs), **options)
                    if 'value' in old:
                        need('value' in selected, 'mode refused an admitted case: ' + str(self.test))
                        need(invariant_projection(old['value']) == invariant_projection(selected['value']),
                             'judgment fields differ: ' + str(self.test) + ':' + str(options))
                        answer = selected['value']['status']
                    else:
                        need(selected == old, 'refusal differs by mode: ' + str(self.test))
                        answer = 'refused'
                    mode_record = {'options': options, 'answer': answer, 'same': True}
                    if 'value' in selected:
                        detail = selected['value']['evidence_card']['evidence']
                        mode_record.update(coverage=detail['coverage'],
                                           result_bytes=len(fixtures.canonical(selected['value']).encode()),
                                           witness_bytes=len(fixtures.canonical(detail['witnesses']).encode()))
                        if 'witness_output' in detail:
                            mode_record['witness_output'] = detail['witness_output']
                    record['modes'].append(mode_record)
                self.records.append(record)
            finally:
                self.depth -= 1
            if 'value' in fresh:
                return fresh['value']
            # Re-raise the real production exception for the original test.
            return current(*args, **kwargs)
        return wrapped


class TestResult(unittest.TextTestResult):
    differential = None

    def startTest(self, test):
        self.differential.test = test.id()
        super().startTest(test)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--baseline-source', type=Path, required=True)
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args()
    machine_check()
    old = baseline(args.baseline_source)
    started = time.monotonic()
    records = []
    for path, schema in fixtures.shipped_shifts():
        machine_check()
        versioned_model = uses_admissible_models('check_path', (path,))
        reference = judge if versioned_model else old
        with patch.dict(sys.modules, {'shift_check': reference}):
            old_code, old_bytes = fixtures.capture_cli(path, schema, ('--witness-mode', 'first') if versioned_model else ())
        for extra in (('--witness-mode', 'first'),):  # since 2.8 a command with no mode runs repair mode
            code, raw = fixtures.capture_cli(path, schema, extra)
            need((code, raw) == (old_code, old_bytes), 'CLI byte mismatch: ' + str(path))
        first = json.loads(old_bytes['result.json']) if 'result.json' in old_bytes else None
        row = {'reference': 'current-admissible-first' if versioned_model else 'frozen-first', 'path': str(path.relative_to(ROOT)), 'exit': old_code, 'default_and_first_bytes_equal': True,
               'baseline_output_sha256': {k: sha(v) for k, v in old_bytes.items()}, 'modes': []}
        for options in MODES:
            flags = ['--witness-mode', options['witness_mode']]
            if 'witness_seed' in options:
                flags += ['--witness-seed', str(options['witness_seed'])]
            else:
                flags += ['--witnesses', str(options['witnesses'])]
            code, raw = fixtures.capture_cli(path, schema, flags)
            need(code == old_code, 'mode exit differs: ' + str(path))
            if first is None:
                need(raw == old_bytes, 'mode refusal bytes differ: ' + str(path))
                row['modes'].append({'options': options, 'refused': True})
                continue
            selected = json.loads(raw['result.json'])
            need(invariant_projection(first) == invariant_projection(selected), 'mode judgment differs: ' + str(path))
            coverage = selected['evidence_card']['evidence']['coverage']
            row['modes'].append({'options': options, 'status': selected['status'], 'coverage': coverage,
                                 'result_bytes': len(raw['result.json']), 'evidence_bytes': len(raw['evidence.json']),
                                 'witness_bytes': len(fixtures.canonical(selected['evidence_card']['evidence']['witnesses']).encode())})
        if first is not None:
            row.update(status=first['status'], coverage=first['evidence_card']['evidence']['coverage'],
                       result_bytes=len(old_bytes['result.json']), evidence_bytes=len(old_bytes['evidence.json']))
        records.append(row)
    differential = Differential(old)
    TestResult.differential = differential
    with ExitStack() as stack:
        for name in differential.functions:
            stack.enter_context(patch.object(judge, name, differential.wrapper(name)))
        result = unittest.TextTestRunner(verbosity=1, resultclass=TestResult).run(
            unittest.defaultTestLoader.loadTestsFromNames(SUITES))
    output = {'baseline_source_sha256': BASELINE_SHA256, 'platform': platform.platform(),
              'cpu': sorted(os.sched_getaffinity(0)), 'nice': os.nice(0),
              'elapsed_seconds': time.monotonic() - started, 'tests_run': result.testsRun,
              'tests_pass': result.wasSuccessful(), 'examples': records, 'test_fixtures': differential.records,
              'source_sha256': {p.name: sha(p.read_bytes()) for p in judge._FILES},
              'qa_source_sha256': {p.name: sha(p.read_bytes()) for p in (
                  Path(__file__), Path(__file__).with_name('shift_witness_qa.py'), Path(__file__).with_name('shift_baseline_qa.py'),
                  Path(fixtures.__file__))}}
    args.out.write_text(json.dumps(output, indent=2) + '\n')
    print(json.dumps({'examples': len(records), 'test_fixture_calls': len(differential.records),
                      'tests': result.testsRun, 'passed': result.wasSuccessful()}))
    return 0 if result.wasSuccessful() else 1


if __name__ == '__main__':
    raise SystemExit(main())
