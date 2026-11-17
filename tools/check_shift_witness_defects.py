#!/usr/bin/env python3
"""Compile, catch and byte-for-byte restore production witness defects offline.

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
DEFECTS = (
    {'id': 'random-always-first', 'file': 'shift_witness.py',
     'before': '            return block % size', 'after': '            return 0',
     'test': 'test_shift_witness.RandomWitnessTests.test_random_is_deterministic_and_does_not_always_take_first'},
    {'id': 'first-k-count-plus-one', 'file': 'shift_check.py',
     'before': '{o: feedback.counts.get(o, 0) for o in sorted(applicable)}',
     'after': '{o: feedback.counts.get(o, 0) + 1 for o in sorted(applicable)}',
     'test': 'test_shift_witness.FirstKWitnessTests.test_first_k_counts_distinct_inputs_and_has_no_hidden_k_cap'},
    {'id': 'first-one-extra-byte', 'file': 'shift_check.py',
     'before': "not answer surjectivity'", 'after': "not answer surjectivity.'",
     'test': 'test_shift_witness.FirstCompatibilityTests.test_first_bytes_match_admissible_revision'},
    {'id': 'replay-accepts-mode-mismatch', 'file': 'shift_check.py',
     'before': "    need(recorded['mode'] == requested['mode'],", 'after': '    need(True,',
     'test': 'test_shift_witness.ReplayWitnessTests.test_replay_refuses_mode_mismatch_by_name'},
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
    originals = {row['file']: (ZAL / row['file']).read_bytes() for row in DEFECTS}
    qa_sources = (Path(__file__), Path(__file__).with_name('shift_witness_qa.py'), ZAL / 'test_shift_witness.py')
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
