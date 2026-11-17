#!/usr/bin/env python3
"""Plant, catch and exactly restore production defects in witness mode cases and shift_family.py search.

Offline quality assurance of our own open-source tool. Each defect names the obligation it breaks; a defect is
caught only when its named test fails by assertion (no errors). Every production source is restored byte for byte.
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
    {'id': 'case-count-drops-a-failing-input', 'file': 'shift_cases.py',
     'obligation': 'each case count is the exact number of distinct failing inputs of that case and obligation',
     'before': '            for position, obligation, witness in self.failures:\n                k = case_of(position)',
     'after': '            for position, obligation, witness in self.failures[:-1]:\n                k = case_of(position)',
     'test': 'test_shift_cases.InterfaceTests.test_planted_failures_are_counted_once_per_input_and_attributed_to_their_case'},
    {'id': 'failing-input-attributed-to-the-wrong-case', 'file': 'shift_cases.py',
     'obligation': 'each failing input is attributed to the case of its own input',
     'before': '                k = case_of(position)\n                entry = entries[k][obligation]',
     'after': '                k = (case_of(position) + (position == self.failures[-1][0])) % len(labels)\n'
              '                entry = entries[k][obligation]',
     'test': 'test_shift_cases.InterfaceTests.test_planted_failures_are_counted_once_per_input_and_attributed_to_their_case'},
    {'id': 'unknown-piece-folded-as-wrong', 'file': 'shift_search.py',
     'obligation': 'an Unknown or unresolved piece blocks the folds and is never counted as wrong',
     'before': "        if report is None or not report.get('cases'):\n            resolved = False\n            continue",
     'after': "        if report is None or not report.get('cases'):\n            return 'wrong'",
     'test': 'test_shift_search.AlgebraTests.test_an_unresolved_instance_never_makes_a_piece_wrong'},
    {'id': 'pareto-keeps-a-dominated-point', 'file': 'shift_search.py',
     'obligation': 'the Pareto set keeps no dominated point',
     'before': '    return a[0] <= b[0] and a[1] <= b[1] and (a[0] < b[0] or a[1] < b[1])',
     'after': '    return a[0] <= b[0] and a[1] <= b[1] and (a[0] < b[0] and a[1] < b[1])',
     'test': 'test_shift_search.AlgebraTests.test_pareto_keeps_ties_and_drops_dominated_points'},
    {'id': 'found-before-the-whole-card-replay', 'file': 'shift_search.py',
     'obligation': 'no Found is reported before every chosen whole card is replayed Found',
     'before': '    if not blocked and chosen:', 'after': '    if False:',
     'test': 'test_shift_search.BlockingTests.test_a_replay_that_disagrees_withholds_found'},
    {'id': 'relational-obligation-accepted', 'file': 'shift_search.py',
     'obligation': 'every required obligation is decided per input; one that relates two inputs is refused',
     'before': '        refuse(obligation in PER_INPUT_OBLIGATIONS,',
     'after': '        refuse(obligation in judge.OBLIGATIONS,',
     'test': 'test_shift_search.FactorisationCheckTests.test_an_obligation_that_relates_two_inputs_is_refused'},
    {'id': 'budget-that-could-bind-accepted', 'file': 'shift_search.py',
     'obligation': 'a budget below the largest work of any product card is refused',
     'before': '        if any(n > budget for n in need_by_binding.values()):',
     'after': '        if False:',
     'test': 'test_shift_search.BlockingTests.test_a_budget_that_could_bind_on_a_product_card_is_refused'},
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
    sources = [ZAL / 'test_shift_cases.py', ZAL / 'test_shift_search.py', Path(__file__)]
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
        normal = run_test(row['test'])
        (args.out / (row['id'] + '.normal.log')).write_bytes(normal.stdout)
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
        record = {**row, 'compiled': True, 'caught': caught, 'normal_test_exit': normal.returncode,
                  'mutated_source_sha256': sha(mutants[row['id']]), 'original_source_sha256': sha(original),
                  'restored_source_sha256': sha(path.read_bytes()), 'restored_byte_for_byte': restored,
                  'mutated_test_exit': failed.returncode, 'restored_test_exit': passing.returncode,
                  'test_command': [sys.executable, '-B', '-m', 'unittest', row['test']]}
        records.append(record)
        (args.out / 'summary.json').write_text(json.dumps(records, indent=2) + '\n')
        print(json.dumps({key: record[key] for key in (
            'id', 'normal_test_exit', 'caught', 'restored_byte_for_byte', 'restored_test_exit')}), flush=True)
        require(normal.returncode == 0 and caught and restored and passing.returncode == 0,
                'defect control failed: ' + row['id'])
    require(all((ZAL / name).read_bytes() == raw for name, raw in originals.items()), 'production restoration mismatch')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
