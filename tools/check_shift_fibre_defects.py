#!/usr/bin/env python3
"""Compile, catch and exactly restore production defects in our offline tool."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys

from shift_witness_qa import check_machine

ROOT = Path(__file__).resolve().parents[1]
ZAL = ROOT / 'integrations/zal'
DEFECTS = (
    {'id': 'empty-intersection-called-fixable', 'file': 'shift_fibres.py',
     'before': '        if common:', 'after': '        if common or members:',
     'test': 'test_shift_fibres.FibreDefinitionTests.test_empty_intersection_is_conflicting_and_fixable_answers_are_exact'},
    {'id': 'conflict-certificate-not-minimal', 'file': 'shift_fibres.py',
     'before': '                    subset = trial', 'after': '                    pass  # omit necessary deletion',
     'test': 'test_shift_fibres.FibreDefinitionTests.test_conflicting_subsets_are_minimal_by_deletion_including_size_three'},
    {'id': 'classify-partial-fibre-table', 'file': 'shift_fibres.py',
     'before': '        if not membership_complete or any(i >= completed_rows for i in members):',
     'after': '        if False:  # omit completion gate',
     'test': 'test_shift_fibres.FibreBoundaryTests.test_no_fibre_is_classified_from_partial_membership_or_partial_rows'},
    {'id': 'first-mode-one-output-byte', 'file': 'shift_check.py',
     'before': "not answer surjectivity'", 'after': "not answer surjectivity.'",
     'test': 'test_shift_witness.FirstCompatibilityTests.test_first_bytes_match_admissible_revision'},
    {'id': 'fibres-replay-mode-mismatch-accepted', 'file': 'shift_check.py',
     'before': "    need(recorded['mode'] == requested['mode'],", 'after': '    need(True,',
     'test': 'test_shift_fibres.FibreBoundaryTests.test_cli_replay_and_candidate_scope_reproduce_reports_and_refuse_mode_mismatch'},
)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def require(value, message):
    if not value:
        raise RuntimeError(message)


def run_test(test):
    # Serial children inherit the caller's prlimit, CPU affinity and priority.
    return subprocess.run([sys.executable, '-B', '-m', 'unittest', test], cwd=ZAL,
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args()
    check_machine()
    args.out.mkdir(parents=True, exist_ok=False)
    originals = {row['file']: (ZAL / row['file']).read_bytes() for row in DEFECTS}
    sources = [*ZAL.glob('test_shift*.py'), ZAL / 'shift_witness.py',
               Path(__file__), Path(__file__).with_name('shift_witness_qa.py')]
    (args.out / 'manifest.json').write_text(json.dumps({
        'command': sys.argv, 'qa_source_sha256': {p.name: sha(p.read_bytes()) for p in sources},
        'production_source_sha256': {name: sha(raw) for name, raw in originals.items()}}, indent=2) + '\n')
    mutants = {}
    for row in DEFECTS:
        raw = originals[row['file']]
        require(raw.count(row['before'].encode()) == 1, 'ambiguous mutation anchor: ' + row['id'])
        changed = raw.replace(row['before'].encode(), row['after'].encode())
        compile(changed, str(ZAL / row['file']), 'exec')
        mutants[row['id']] = changed
    records = []
    for row in DEFECTS:
        check_machine()
        path, original = ZAL / row['file'], originals[row['file']]
        require(path.read_bytes() == original, 'production changed since preflight')
        try:
            path.write_bytes(mutants[row['id']])
            failed = run_test(row['test'])
            (args.out / (row['id'] + '.mutated.log')).write_bytes(failed.stdout)
            caught = (failed.returncode == 1 and b'AssertionError' in failed.stdout
                      and b'FAILED (failures=' in failed.stdout and b'errors=' not in failed.stdout)
        finally:
            path.write_bytes(original)
        restored = path.read_bytes() == original
        passing = run_test(row['test'])
        (args.out / (row['id'] + '.restored.log')).write_bytes(passing.stdout)
        record = {**row, 'compiled': True, 'caught': caught,
                  'mutated_source_sha256': sha(mutants[row['id']]), 'original_source_sha256': sha(original),
                  'restored_source_sha256': sha(path.read_bytes()), 'restored_byte_for_byte': restored,
                  'mutated_test_exit': failed.returncode, 'restored_test_exit': passing.returncode,
                  'test_command': [sys.executable, '-B', '-m', 'unittest', row['test']]}
        records.append(record)
        (args.out / 'summary.json').write_text(json.dumps(records, indent=2) + '\n')
        print(json.dumps({key: record[key] for key in (
            'id', 'compiled', 'caught', 'restored_byte_for_byte', 'restored_test_exit')}), flush=True)
        require(caught and restored and passing.returncode == 0, 'defect control failed: ' + row['id'])
    require(all((ZAL / name).read_bytes() == raw for name, raw in originals.items()), 'production restoration mismatch')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
