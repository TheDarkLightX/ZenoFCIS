#!/usr/bin/env python3
"""Compile, catch and byte-for-byte restore production defects of ZAL's decision obligations (plan row RW2).

Quality assurance on our own open-source tool, in the shape of check_shift_default_defects.py. Each defect
breaks one obligation named in advance in DEFECTS, in the production file itself (never a test helper); each
serial child runs one named unittest against the mutated file, then again after the file is restored. A defect
counts as caught only when that test fails by assertion: a syntax or import error is not a caught semantic
defect. This is a test driver, never an alternative source of determinacy or existence verdicts.

Run from the repository root, on the caller-assigned CPU (ZAL_QA_CPU), at nice 19, under the caller's
address-space limit (shift_witness_qa.check_machine states the policy):
    ZAL_QA_CPU=15 taskset -c 15 nice -n 19 prlimit --as=12884901888 \\
        python3 -B tools/check_decision_obligation_defects.py --out OUT_DIR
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
P1 = 'integrations/zal/behavior.py'
P2 = 'integrations/zal/behavior2.py'
FACTORY = 'integrations/zal/factory.py'
RUN = 'integrations/zal/run.py'
TESTS = 'test_decision_obligations.'
DEFECTS = (
    # (a) the determinacy check skipped
    {'id': 'determinacy-scan-skipped-profile-1', 'file': P1,
     'obligation': 'profile 1 determinacy is decided on every declared input; an overlap refutes it',
     'before': '            if overlap is None:\n                overlap = (witness(state, event, context), enabled)\n',
     'after': '            if False:\n                overlap = (witness(state, event, context), enabled)\n',
     'test': TESTS + 'DeterminacyTests.test_profile1_overlap_is_refuted_with_competing_decisions'},
    {'id': 'determinacy-scan-skipped-profile-2', 'file': P2,
     'obligation': 'profile 2 determinacy is decided on every declared configuration; an overlap refutes it',
     'before': '            if overlap is None:\n                overlap = (ci, event, context, result[1])\n',
     'after': '            if False:\n                overlap = (ci, event, context, result[1])\n',
     'test': TESTS + 'DeterminacyTests.test_profile2_overlap_is_refuted_with_competing_decisions'},
    {'id': 'profile-1-lowering-skips-the-obligation-gate', 'file': FACTORY,
     'obligation': 'profile 1 lowering refuses by name a statement whose decision obligations do not hold',
     'before': '    report = check(model, checker_identity())\n    require_decision_obligations(report)\n',
     'after': '    report = check(model, checker_identity())\n',
     'test': TESTS + 'LoweringRefusalTests.test_every_lowering_route_names_the_obligation'},
    {'id': 'profile-2-lowering-skips-the-obligation-gate', 'file': FACTORY,
     'obligation': 'profile 2 lowering refuses by name a statement whose decision obligations do not hold',
     'before': '    report = behavior2.check(model, checker_identity())\n    require_decision_obligations(report)\n',
     'after': '    report = behavior2.check(model, checker_identity())\n',
     'test': TESTS + 'LoweringRefusalTests.test_refusal_witness_is_the_check_witness'},
    # (b) existence counted on the wrong domain
    {'id': 'existence-witness-from-every-declared-configuration', 'file': P2,
     'obligation': 'existence is refuted only on an admissible configuration (every invariant holds)',
     'before': '            if empty is None and admitted[ci]:\n',
     'after': '            if empty is None:\n',
     'test': TESTS + 'ExistenceTests.test_trap_outside_the_admissible_domain_keeps_existence'},
    {'id': 'existence-ignores-an-overlap-where-every-rule-traps', 'file': P2,
     'obligation': 'an admissible input whose enabled rules all leave their ranges has no decision',
     'before': '            if (empty is None and admitted[ci] and all(\n',
     'after': '            if (False and empty is None and admitted[ci] and all(\n',
     'test': TESTS + 'ExistenceTests.test_overlap_where_every_enabled_rule_traps_refutes_existence'},
    {'id': 'existence-inputs-counted-on-every-declared-configuration', 'file': P2,
     'obligation': 'existence reports the number of admissible inputs it covered',
     'before': '        admitted_inputs += admitted[ci]\n',
     'after': '        admitted_inputs += 1\n',
     'test': TESTS + 'ExistenceTests.test_trap_outside_the_admissible_domain_keeps_existence'},
    # (c) a refusal that does not name the obligation
    {'id': 'lowering-refusal-is-the-generic-one', 'file': FACTORY,
     'obligation': 'a lowering refusal for a failed decision obligation is an ObligationRefusal that names it',
     'before': '            raise ObligationRefusal(name, obligations)\n',
     'after': '            raise Refusal("Lowering needs passing finite-profile checks and no unresolved obligations")\n',
     'test': TESTS + 'LoweringRefusalTests.test_every_lowering_route_names_the_obligation'},
    {'id': 'determinacy-refusal-text-omits-the-name', 'file': FACTORY,
     'obligation': 'the refusal text names the refuted obligation',
     'before': '            message = (f"Lowering refused: determinacy refuted at {_input_text(record[\'witness\'])}: "\n',
     'after': '            message = (f"Lowering refused at {_input_text(record[\'witness\'])}: "\n',
     'test': TESTS + 'LoweringRefusalTests.test_export_and_lower_refuse_by_obligation_name'},
    {'id': 'command-line-refusal-drops-the-obligation', 'file': RUN,
     'obligation': 'the command-line refusal JSON names the obligation and carries its record',
     'before': '            refusal.update(obligation=error.obligation, obligations=error.obligations)\n',
     'after': '            pass\n',
     'test': TESTS + 'LoweringRefusalTests.test_export_and_lower_refuse_by_obligation_name'},
    # (d) a witness input that does not reproduce
    {'id': 'profile-1-witness-context-negated', 'file': P1,
     'obligation': 'the profile 1 determinacy witness is an input at which the competing rules are enabled',
     'before': '                overlap = (witness(state, event, context), enabled)\n',
     'after': '                overlap = (witness(state, event, {k: not v for k, v in context.items()}), enabled)\n',
     'test': TESTS + 'DeterminacyTests.test_witness_reproduces_through_the_model'},
    {'id': 'profile-2-witness-from-the-first-configuration', 'file': P2,
     'obligation': 'the profile 2 witness is the configuration at which the obligation fails',
     'before': '        witness = {"state": state, "variables": dict(values), "event": event, "context": dict(context)}\n',
     'after': '        witness = {"state": state, "variables": dict(graph.value_dicts[0]), "event": event, '
              '"context": dict(context)}\n',
     'test': TESTS + 'ExistenceTests.test_existence_witness_reproduces_through_the_model'},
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
    qa_sources = (Path(__file__), Path(__file__).with_name('shift_witness_qa.py'), ZAL / 'test_decision_obligations.py')
    (args.out / 'manifest.json').write_text(json.dumps({
        'defects': [{k: row[k] for k in ('id', 'file', 'obligation', 'test')} for row in DEFECTS],
        'qa_source_sha256': {p.name: sha(p.read_bytes()) for p in qa_sources},
        'production_source_sha256': {name: sha(raw) for name, raw in originals.items()},
        'command': sys.argv}, indent=2) + '\n')
    # Resolve every anchor and compile every mutation before modifying a file.
    mutants = {}
    for row in DEFECTS:
        raw = originals[row['file']]
        require(raw.count(row['before'].encode()) == 1, 'ambiguous or missing mutation anchor: ' + row['id'])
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
        print(json.dumps({k: record[k] for k in ('id', 'compiled', 'caught', 'restored_byte_for_byte',
                                                  'restored_test_exit')}), flush=True)
        require(caught and restored and passing.returncode == 0, 'defect control failed: ' + row['id'])
    require(all((ROOT / name).read_bytes() == raw for name, raw in originals.items()), 'production restoration mismatch')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
