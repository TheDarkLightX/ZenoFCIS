#!/usr/bin/env python3
"""Compile, catch and byte-for-byte restore production defects of the shift repair report, offline.

Quality assurance on our own open-source tool. Each serial child runs one named unittest against the mutated
production file. This is a test driver, never an alternative source of shift verdicts.

Usage, from the repository root (the caller pins the run to its own single CPU; the other machine figures are the
shared policy):
  nice -n 19 taskset -c CPU prlimit --as=12884901888 python3 -B tools/check_shift_repair_defects.py --out NEWDIR
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import resource
import subprocess
import sys

from shift_witness_qa import ADDRESS_SPACE_BYTES, MIN_FREE_BYTES, NICE

ROOT = Path(__file__).resolve().parents[1]
ZAL = ROOT / 'integrations/zal'
REPORT = 'test_shift_repair.RepairReportTests.'
METERS = 'test_shift_repair.RepairVerdictAndMeterTests.'
FAILURES = 'test_shift_repair.RepairReportingFailureTests.'
ALLOWANCE = 'test_shift_repair.RepairAllowanceTests.'
PREMISES = 'test_shift_repair.RepairPremiseTests.'
EXCHANGE = 'test_shift_repair.ExchangeFallbackTests.'
LAST = 'test_shift_last.LastWitnessTests.'
FRAMING = 'test_shift_repair.ArtifactFramingTests.'
DIAGNOSTIC = 'test_shift_repair.RepairDiagnosticTests.'
DEFECTS = (
    {'id': 'repair-exception-count-plus-one', 'file': 'shift_repair.py',
     'before': "'exceptions': len(exceptions), 'unencodable'", 'after': "'exceptions': len(exceptions) + 1, 'unencodable'",
     'test': REPORT + 'test_planted_fibres_give_the_exact_report'},
    {'id': 'repair-best-answer-is-the-worst', 'file': 'shift_repair.py',
     'before': '            most = max(cover)', 'after': '            most = min(cover)',
     'test': REPORT + 'test_exception_count_is_the_minimum_over_every_target_by_the_judge'},
    {'id': 'repair-lists-the-largest-exceptions', 'file': 'shift_repair.py',
     'before': '        for position in exceptions[:limit]:', 'after': '        for position in exceptions[-limit:]:',
     'test': REPORT + 'test_lists_are_the_k_smallest_and_totals_stay_exact'},
    {'id': 'repair-last-exception-is-the-first', 'file': 'shift_repair.py',
     'before': "'last': rows[exceptions[-1]]['input']", 'after': "'last': rows[exceptions[0]]['input']",
     'test': REPORT + 'test_planted_fibres_give_the_exact_report'},
    {'id': 'repair-decodes-unplaced-inputs', 'file': 'shift_repair.py',
     'before': "vector = tabulate(row['input'], p) if placed else None",
     'after': "vector = tabulate(row['input'], p) if True else None",
     'test': REPORT + 'test_inputs_the_encoder_cannot_place_are_decoded_only_when_listed'},
    {'id': 'repair-classifies-a-partial-table', 'file': 'shift_repair.py',
     'before': '        if not completed:', 'after': '        if not completed and not rows:',
     'test': METERS + 'test_verdict_is_preserved_at_every_work_boundary_and_no_partial_table_is_classified'},
    {'id': 'repair-charges-the-verification-meter', 'file': 'shift_check.py',
     'before': 'interface=interface, steps=steps, required=required, completed=completed,\n                                        status=status,\n                                        meter=_report if _report is not None else program.Work(budget_work))', 'after': 'interface=interface, steps=steps, required=required, completed=completed,\n                                        status=status,\n                                        meter=work)',
     'test': METERS + 'test_reporting_work_formula_and_untouched_verification_meter'},
    # Fix round after the independent review: one defect for each fix.
    {'id': 'repair-oversized-report-is-raised', 'file': 'shift_repair.py',
     'before': "detail['repair'] = report if fits(report) else {'completed': False, 'reason': OVERSIZE}",
     'after': "detail['repair'] = report",
     'test': FAILURES + 'test_oversized_reports_in_a_candidate_list_keep_every_verdict_and_charge'},
    {'id': 'repair-result-size-is-not-checked', 'file': 'shift_repair.py',
     'before': "    if fits(result):\n        return result\n    if detail",
     'after': "    if True:\n        return result\n    if detail",
     'test': FAILURES + 'test_the_size_boundary_is_exact_and_every_result_on_either_side_fits'},
    {'id': 'repair-list-size-is-not-checked',
     'file': 'shift_verdict.py',
     'before': '    if twins is not None and not shift_repair.fits(result):',
     'after': '    if twins is not None and False:',
     'test': 'test_shift_repair.RepairReportingFailureTests.test_oversized_reports_in_a_candidate_list_keep_every_verdict_and_charge'},
    {'id': 'repair-bookkeeping-outside-the-allowance', 'file': 'shift_repair.py',
     'before': '            for _ in range(self.slots):', 'after': '            for _ in range(0):',
     'test': METERS + 'test_reporting_work_formula_and_untouched_verification_meter'},
    {'id': 'repair-list-renews-the-allowance',
     'file': 'shift_verdict.py',
     'before': '                    report=report_meter,',
     'after': '                    report=None,',
     'test': 'test_shift_repair.RepairAllowanceTests.test_a_candidate_list_shares_one_reporting_allowance'},
    {'id': 'repair-offers-the-empty-set-under-nonvacuity', 'file': 'shift_repair.py',
     'before': "vector.append('nonvacuity' not in required and not ('C2' in required and p))",
     'after': "vector.append(not ('C2' in required and p))",
     'test': PREMISES + 'test_applied_report_is_found_under_its_premises_and_not_promised_without_them'},
    # Fix round 2 after the second independent review: the exchange rule, the reviewer's surviving defect, and the
    # first-k-last mode.
    {'id': 'exchange-fallback-removed-for-a-card', 'file': 'shift_repair.py',
     'before': '    return first_result', 'after': '    return result',
     'test': EXCHANGE + 'test_a_card_at_the_exchange_bound_gets_first_modes_own_result'},
    {'id': 'exchange-fallback-removed-for-a-list',
     'file': 'shift_verdict.py',
     'before': "            result = assemble(twins, 'first')",
     'after': '            result = result',
     'test': 'test_shift_repair.ExchangeFallbackTests.test_a_candidate_list_at_the_exchange_bound_gets_first_modes_own_result'},
    {'id': 'fallback-keeps-the-modes-longer-witness-list', 'file': 'shift_check.py',
     'before': "        first_evidence['evidence']['witnesses'] = list(failures.values())",
     'after': "        first_evidence['evidence']['witnesses'] = first_evidence['evidence']['witnesses']",
     'test': EXCHANGE + 'test_the_fallback_is_first_modes_result_when_the_mode_listed_more_witnesses'},
    {'id': 'candidate-reporting-cap-removed',
     'file': 'shift_verdict.py',
     'before': "min(invocation_report.limit - invocation_report.used, entry['budget_work'])",
     'after': 'invocation_report.limit - invocation_report.used',
     'test': 'test_shift_repair.RepairAllowanceTests.test_a_candidate_draws_at_most_its_own_allowance_from_a_larger_list_allowance'},
    {'id': 'last-witness-is-the-first', 'file': 'shift_witness.py',
     'before': '        self.last[obligation] = witness ', 'after': '        self.last.setdefault(obligation, witness) ',
     'test': LAST + 'test_last_witness_is_the_last_failing_input_and_the_rest_is_first_k'},
    {'id': 'last-witness-from-a-partial-table', 'file': 'shift_witness.py',
     'before': '        return list(self.last.values()) if completed else None',
     'after': '        return list(self.last.values())',
     'test': LAST + 'test_verdict_at_every_work_boundary_and_no_last_witness_from_a_partial_table'},
    {'id': 'last-witness-slot-not-charged', 'file': 'shift_witness.py',
     'before': '            self.work += len(FAILURE_OBLIGATIONS)  # one more final slot',
     'after': '            self.work += 0  # one more final slot',
     'test': LAST + 'test_last_witness_is_the_last_failing_input_and_the_rest_is_first_k'},
    {'id': 'first-identity-includes-the-repair-source', 'file': 'shift_check.py',
     'before': "if key not in {'shift_witness.py', 'shift_repair.py', 'shift_fibres.py', 'shift_reasons.py',",
     'after': "if key not in {'shift_witness.py', 'shift_fibres.py', 'shift_reasons.py',",
     'test': 'test_shift_witness.FirstCompatibilityTests.test_first_bytes_match_admissible_revision'},
    # Fix round 3 after the third independent review: the framing contract (T2) and the diagnostic definitions (T1).
    {'id': 'exchange-text-ignores-the-framing',
     'file': 'shift_verdict.py',
     'before': "    if len(data.encode('utf-8')) > MAX_BYTES:\n",
     'after': "    if len(data.encode('utf-8')) > MAX_BYTES + len(FRAMING):\n",
     'test': 'test_shift_repair.ArtifactFramingTests.test_every_emitted_file_reads_back_at_the_allowance_and_one_byte_over'},
    {'id': 'cli-writes-without-the-framed-check',
     'file': 'shift_verdict.py',
     'before': "files = {'result.json': exchange_text(packet)}",
     'after': "files = {'result.json': canonical(packet) + '\\n'}",
     'test': 'test_shift_repair.ArtifactFramingTests.test_every_emitted_file_reads_back_at_the_allowance_and_one_byte_over'},
    {'id': 'exchange-rule-checks-the-body-only', 'file': 'shift_repair.py',
     'before': '        exchange_text(value)\n', 'after': '        canonical(value)\n',
     'test': FRAMING + 'test_the_exchange_rule_decides_on_the_emitted_file_at_the_modes_own_allowance'},
    {'id': 'diagnostic-b-silently-fully-placed', 'file': 'repair_diagnostics.py',
     'before': "    return 0 < report['inputs']['exceptions'] < report['inputs']['single_fibre_exceptions']\n",
     'after': "    return 0 < report['inputs']['exceptions'] < report['inputs']['single_fibre_exceptions'] and fully_placed(report)\n",
     'test': DIAGNOSTIC + 'test_a_partially_placed_report_separates_each_diagnostic_from_its_fully_placed_restriction'},
)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def require(ok, message):
    if not ok:
        raise RuntimeError(message)


def check_machine():
    # One CPU, whichever the caller or the machine's lane guard assigned; the set is recorded with each result.
    require(len(os.sched_getaffinity(0)) == 1, 'wrong CPU affinity: pin the run to a single CPU')
    require(os.nice(0) == NICE, 'wrong scheduling priority: run at nice 19')
    require(resource.getrlimit(resource.RLIMIT_AS)[0] == ADDRESS_SPACE_BYTES, 'wrong address-space limit')
    disk = os.statvfs('/')
    require(disk.f_bavail * disk.f_frsize >= MIN_FREE_BYTES, 'disk below owner stop line')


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
    qa_sources = (Path(__file__), ZAL / 'test_shift_repair.py', ZAL / 'test_shift_last.py', ZAL / 'test_shift_witness.py')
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
            # A syntax, import or runtime error is not a caught semantic defect: only a failed assertion counts.
            caught = (failed.returncode == 1 and b'AssertionError' in failed.stdout
                      and b'FAILED (failures=' in failed.stdout and b'errors=' not in failed.stdout)
        finally:
            path.write_bytes(original)
        restored = path.read_bytes() == original
        passing = run_test(row['test'])
        (args.out / (row['id'] + '.restored.log')).write_bytes(passing.stdout)
        record = {**row, 'compiled': True, 'mutated_source_sha256': sha(mutants[row['id']]),
                  'original_source_sha256': sha(original), 'restored_source_sha256': sha(path.read_bytes()),
                  'caught': caught, 'mutated_test_exit': failed.returncode, 'cpus': sorted(os.sched_getaffinity(0)),
                  'restored_byte_for_byte': restored, 'restored_test_exit': passing.returncode}
        results.append(record)
        (args.out / 'summary.json').write_text(json.dumps(results, indent=2) + '\n')
        print(json.dumps({k: record[k] for k in ('id', 'compiled', 'caught', 'restored_byte_for_byte', 'restored_test_exit')}), flush=True)
        require(caught and restored and passing.returncode == 0, 'defect control failed: ' + row['id'])
    require(all((ZAL / name).read_bytes() == raw for name, raw in originals.items()), 'production restoration mismatch')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
