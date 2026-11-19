#!/usr/bin/env python3
"""Compile, catch and byte-for-byte restore production defects of the shift judge's 2.8 default offline.

Quality assurance on our own open-source tool, in the shape of check_shift_witness_defects.py. Each defect breaks
one obligation named in advance; each serial child runs one named unittest against the mutated production file,
then again after the file is restored. This is a test driver, never an alternative source of shift verdicts.
"""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys

from shift_witness_qa import check_machine

ROOT = Path(__file__).resolve().parents[1]
ZAL = ROOT / 'integrations/zal'
WITNESS = 'integrations/zal/shift_witness.py'
JUDGE = 'integrations/zal/shift_check.py'
DEFAULT_TESTS = 'test_shift_default.'
DEFECTS = (
    {'id': 'default-reverted-to-first',
     'file': 'integrations/zal/shift_witness.py',
     'obligation': 'a judge call with no mode runs repair mode (owner, 2026-11-17)',
     'before': "DEFAULT_MODE = 'repair'",
     'after': "DEFAULT_MODE = 'first'",
     'test': 'test_shift_default.DefaultModeTests.test_card_command_without_mode_records_repair_with_the_registered_k'},
    {'id': 'repair-k-default-changed',
     'file': 'integrations/zal/shift_witness.py',
     'obligation': 'repair mode with no K takes K = 4, the K registered and measured in H1d and H1e',
     'before': 'DEFAULT_REPAIR_WITNESSES = 4',
     'after': 'DEFAULT_REPAIR_WITNESSES = 3',
     'test': 'test_shift_default.DefaultModeTests.test_repair_without_k_takes_the_registered_k_and_an_explicit_k_wins'},
    {'id': 'k-default-applied-to-first-k-last',
     'file': 'integrations/zal/shift_witness.py',
     'obligation': 'first-k-last without K is still refused',
     'before': "    if mode == 'repair' and witnesses is None:",
     'after': "    if mode in {'repair', 'first-k-last'} and witnesses is None:",
     'test': 'test_shift_default.DefaultModeTests.test_listing_modes_still_require_k'},
    {'id': 'replay-ignores-the-recorded-mode-when-none-is-given',
     'file': 'integrations/zal/shift_check.py',
     'obligation': 'a replay with no mode replays the policy recorded in the evidence',
     'before': '    if witness_mode is not None:\n        witness_mode, witnesses = shift_witness.resolve(',
     'after': '    if True:\n        witness_mode, witnesses = shift_witness.resolve(',
     'test': 'test_shift_default.DefaultReplayTests.test_first_mode_evidence_replays_with_no_mode'},
    {'id': 'command-line-default-is-first',
     'file': 'integrations/zal/shift_check.py',
     'obligation': 'the shift-check command with no --witness-mode runs repair mode',
     'before': "parser.add_argument('--witness-mode', choices=shift_witness.MODES, default=None,",
     'after': "parser.add_argument('--witness-mode', choices=shift_witness.MODES, default='first',",
     'test': 'test_shift_default.DefaultModeTests.test_card_command_without_mode_records_repair_with_the_registered_k'},
    {'id': 'python-check-default-is-first',
     'file': 'integrations/zal/shift_check.py',
     'obligation': 'shift_check.check with no mode runs repair mode',
     'before': "def check(document, *, base='.', budget_work, witness_mode=None,",
     'after': "def check(document, *, base='.', budget_work, witness_mode='first',",
     'test': 'test_shift_default.DefaultModeTests.test_python_entry_points_without_mode_record_repair_with_the_registered_k'},
    {'id': 'review-of-a-shift-card-left-on-the-default',
     'file': 'integrations/zal/extended_review.py',
     'obligation': 'review checks a shift card in first mode, as before 2.8',
     'before': '            detail = shift_check.verdict.whole(document.source.encode(), document.base,\n'
               '                                               '
               "dict(budget_work=document.budget_work,witness_mode='first'))   # named, as above",
     'after': '            detail = shift_check.verdict.whole(document.source.encode(), document.base,\n'
              '                                               dict(budget_work=document.budget_work))   # named, as '
              'above',
     'test': 'test_shift_default.InternalCallerTests.test_extended_review_checks_a_shift_card_in_first_mode'},
    {'id': 'review-of-replayed-evidence-left-on-the-default',
     'file': 'integrations/zal/extended_review.py',
     'obligation': 'review replays offered first-mode evidence in first mode, as before 2.8',
     'before': "            detail = shift_check.verdict.whole(canonical(request['request']).encode(), document.base,\n"
               '                                               '
               "dict(budget_work=document.budget_work,witness_mode='first'))",
     'after': "            detail = shift_check.verdict.whole(canonical(request['request']).encode(), document.base,\n"
              '                                               dict(budget_work=document.budget_work))',
     'test': 'test_shift_default.InternalCallerTests.test_extended_review_replays_first_mode_evidence_in_first_mode'},
    {'id': 'value-checking-left-on-the-default',
     'file': 'integrations/zal/shift_value.py',
     'obligation': 'value checking checks its shift in first mode, as before 2.8',
     'before': '    checked = S.verdict.whole(shift_raw, shift_path.parent, '
               "dict(budget_work=budget_work,witness_mode='first'))",
     'after': '    checked = S.verdict.whole(shift_raw, shift_path.parent, dict(budget_work=budget_work))',
     'test': 'test_shift_default.InternalCallerTests.test_shift_value_checks_its_shift_in_first_mode'},
    {'id': 'reason-differential-left-on-the-default',
     'file': 'tools/check_shift_reason_differential.py',
     'obligation': 'the reason differential driver checks in first mode, as before 2.8',
     'before': "full = judge.check(document, base=root, budget_work=BUDGET, _cache=cache, witness_mode='first')",
     'after': 'full = judge.check(document, base=root, budget_work=BUDGET, _cache=cache)',
     'test': 'test_shift_default.InternalCallerTests.test_every_production_caller_names_its_mode'},
)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def require(ok, message):
    if not ok:
        raise RuntimeError(message)


def run_test(test):
    return subprocess.run([sys.executable, '-B', '-m', 'unittest', test], cwd=ZAL,
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args()
    check_machine()
    args.out.mkdir(parents=True, exist_ok=False)
    originals = {row['file']: (ROOT / row['file']).read_bytes() for row in DEFECTS}
    qa_sources = (Path(__file__), Path(__file__).with_name('shift_witness_qa.py'), ZAL / 'test_shift_default.py')
    (args.out / 'manifest.json').write_text(json.dumps({
        'qa_source_sha256': {p.name: sha(p.read_bytes()) for p in qa_sources},
        'production_source_sha256': {name: sha(raw) for name, raw in originals.items()},
        'command': sys.argv}, indent=2) + '\n')
    # Resolve every anchor and compile every mutation before modifying a file.
    mutants = {}
    for row in DEFECTS:
        raw = originals[row['file']]
        require(raw.count(row['before'].encode()) == 1, 'ambiguous mutation anchor: ' + row['id'])
        changed = raw.replace(row['before'].encode(), row['after'].encode())
        compile(changed, str(ROOT / row['file']), 'exec')
        mutants[row['id']] = changed
    results = []
    for row in DEFECTS:
        check_machine()
        path = ROOT / row['file']
        original = originals[row['file']]
        require(path.read_bytes() == original, 'production changed since preflight')
        try:
            path.write_bytes(mutants[row['id']])
            failed = run_test(row['test'])
            (args.out / (row['id'] + '.mutated.log')).write_bytes(failed.stdout)
            # A syntax/import error is not a caught semantic defect.
            caught = (failed.returncode == 1 and b'AssertionError' in failed.stdout
                      and b'FAILED (failures=' in failed.stdout and b'errors=' not in failed.stdout)
        finally:
            path.write_bytes(original)
        restored = path.read_bytes() == original
        passing = run_test(row['test'])
        (args.out / (row['id'] + '.restored.log')).write_bytes(passing.stdout)
        record = {**row, 'compiled': True, 'mutated_source_sha256': sha(mutants[row['id']]),
                  'original_source_sha256': sha(original), 'restored_source_sha256': sha(path.read_bytes()),
                  'caught': caught, 'mutated_test_exit': failed.returncode,
                  'restored_byte_for_byte': restored, 'restored_test_exit': passing.returncode}
        results.append(record)
        (args.out / 'summary.json').write_text(json.dumps(results, indent=2) + '\n')
        print(json.dumps({k: record[k] for k in ('id', 'compiled', 'caught', 'restored_byte_for_byte', 'restored_test_exit')}), flush=True)
        require(caught and restored and passing.returncode == 0, 'defect control failed: ' + row['id'])
    require(all((ROOT / name).read_bytes() == raw for name, raw in originals.items()), 'production restoration mismatch')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
