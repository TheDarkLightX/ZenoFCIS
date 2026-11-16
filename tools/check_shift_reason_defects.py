#!/usr/bin/env python3
"""Compile, catch and byte-for-byte restore production checker-reason defects offline.

Quality assurance on our own open-source tool. Each serial child runs one
named unittest against the mutated production file. This is a test driver,
never an alternative source of shift verdicts.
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
DEFECTS = ({'after': "        need(True, 'K2-nonempty-intersection')",
  'before': "        need(not common, 'K2-nonempty-intersection')",
  'file': 'shift_reason_check.py',
  'id': 'validator-accepts-nonempty-intersection',
  'test': 'test_shift_reasons.CertificateTests.test_k2_minimal_core_and_nonempty_intersection_forgery'},
 {'after': '                if True:',
  'before': '                if contained(trial):',
  'file': 'shift_reasons.py',
  'id': 'region-includes-passing-input',
  'test': 'test_shift_reasons.CertificateTests.test_k4_box_contains_only_failures_and_faces_have_passing_blockers'},
 {'after': '                if False:',
  'before': '                if scope_key != current_key:',
  'file': 'shift_reason_store.py',
  'id': 'prefilter-applies-out-of-scope-record',
  'test': 'test_shift_reasons.StoreTests.test_prefilter_is_opt_in_scope_exact_and_full_judge_refutes'},
 {'after': '        rechecked_hard = deepcopy(proposed_hard)',
  'before': '        rechecked_hard = self._check.many(proposed_hard)',
  'file': 'shift_reason_store.py',
  'id': 'store-writes-without-rechecking',
  'test': 'test_shift_reasons.StoreTests.test_store_rechecks_before_any_append'},
 {'after': "    certificate = row.get('text', '')",
  'before': "    certificate = row['certificate']",
  'file': 'shift_reason_spec.py',
  'id': 'renderer-takes-record-text',
  'test': 'test_shift_reasons.StoreTests.test_renderer_uses_certificate_never_record_text'},
 {'after': "            need(True, 'reason-build-changed-during-validation')",
  'before': "            need(shift_check.identity(witness_mode='reasons') == pinned, "
            "'reason-build-changed-during-validation')",
  'file': 'shift_reason_check.py',
  'id': 'batch-releases-without-final-source-pin',
  'test': 'test_shift_reasons.BatchValidatorTests.test_batch_refuses_source_drift_before_releasing_checked_records'},
 {'after': '            rows = rows  # deliberately borrow the caller certificate',
  'before': '            rows = deepcopy(rows)  # exclusive input snapshot before any semantic callback',
  'file': 'shift_reason_check.py',
  'id': 'admission-borrows-caller-certificate',
  'test': 'test_shift_reasons.InputSnapshotTests.test_caller_mutation_during_validation_cannot_replace_the_admitted_certificate'})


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
    originals = {row['file']: (ZAL / row['file']).read_bytes() for row in DEFECTS}
    qa_sources = (Path(__file__), Path(__file__).with_name('shift_witness_qa.py'), ZAL / 'test_shift_reasons.py')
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
        compile(changed, str(ZAL / row['file']), 'exec')
        mutants[row['id']] = changed
    results = []
    for row in DEFECTS:
        check_machine()
        path = ZAL / row['file']
        original = originals[row['file']]
        require(path.read_bytes() == original, 'production changed since preflight')
        try:
            path.write_bytes(mutants[row['id']])
            failed = run_test(row['test'])
            (args.out / (row['id'] + '.mutated.log')).write_bytes(failed.stdout)
            # A syntax/import error is not a caught semantic defect.
            caught = (failed.returncode == 1 and b'AssertionError' in failed.stdout
                      and b'FAILED (failures=' in failed.stdout and b'errors=' not in failed.stdout)
            if row['id'] == 'replay-accepts-mode-mismatch':
                caught = caught and b'ValueError not raised' in failed.stdout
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
    require(all((ZAL / name).read_bytes() == raw for name, raw in originals.items()), 'production restoration mismatch')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
