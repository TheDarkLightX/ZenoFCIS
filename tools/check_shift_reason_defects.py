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
DEFECTS = ({'id': 'public-refusal-keeps-validator-memory',
  'file': 'shift_reason_store.py',
  'before': '        return self._check.transaction(lambda: deepcopy(self._append(rows)))',
  'after': '        return deepcopy(self._append(rows))',
  'test': 'test_shift_reason_boundaries.Boundaries.test_public_refusal_restores_validator_memory'},
 {'after': "        need(True, 'K2-nonempty-intersection')",
  'before': "        need(not common, 'K2-nonempty-intersection')",
  'file': 'shift_reason_check.py',
  'id': 'validator-accepts-nonempty-intersection',
  'test': 'test_shift_reasons.CertificateTests.test_k2_minimal_core_and_nonempty_intersection_forgery'},
 {'after': '                if True:',
  'before': '                if contained(trial):',
  'file': 'shift_reasons.py',
  'id': 'region-includes-passing-input',
  'test': 'test_shift_reason_boundaries.Boundaries.test_honest_coordinate_producer_has_no_withheld_regions'},
 {'after': '                if False:',
  'before': "                if spec.mismatch(current, row['scope']) is not None:",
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


DEFECTS += ({'id': 'private-remember-without-admission',
  'file': 'shift_reason_store.py',
  'before': "        row = soft(row) if row.get('kind') == 'soft' else self._check(row)",
  'after': '        row = deepcopy(row)',
  'test': 'test_shift_reason_boundaries.Boundaries.test_private_remember_cannot_prune_found'},
 {'id': 'shared-admission-skips-name',
  'file': 'shift_check.py',
  'before': "        name(document['id'], 'shift identity')",
  'after': '        pass',
  'test': 'test_shift_reason_boundaries.Boundaries.test_shared_admission_refuses_review_headers'},
 {'id': 'shared-admission-allows-problem-predicate',
  'file': 'shift_check.py',
  'before': "        need('accepting_output' not in reference, 'problem-card defines its own answer "
            "predicate')",
  'after': '        pass',
  'test': 'test_shift_reason_boundaries.Boundaries.test_shared_admission_refuses_review_headers'},
 {'id': 'shared-admission-skips-nonvacuity',
  'file': 'shift_check.py',
  'before': "    if required & {'C2', 'nonvacuity'}:",
  'after': "    if 'C2' in required:",
  'test': 'test_shift_reason_boundaries.Boundaries.test_nonvacuity_model_admission_parity'},
 {'id': 'public-admission-allows-events',
  'file': 'shift_reason_store.py',
  'before': "        need(type(rows) is list and all(type(r) is dict and r.get('schema') == spec.PROFILE\n"
            "                                       for r in rows), 'reason-record-required')",
  'after': '        pass',
  'test': 'test_shift_reason_boundaries.Boundaries.test_public_admit_hit_event_is_atomic'},
 {'id': 'fault-is-an-unexpected-exception',
  'file': 'shift_reason_check.py',
  'before': '        except program.Fault as error:\n'
            "            raise ValueError('reason-validation-fault: ' + str(error)) from error",
  'after': '        except program.Fault:\n            raise',
  'test': 'test_shift_reason_boundaries.Boundaries.test_cli_fault_and_list_hit_id_are_named_refusals'},
 {'id': 'hit-id-untyped',
  'file': 'shift_reason_store.py',
  'before': "        need(type(row['reason_id']) is str, 'reason-hit-id')",
  'after': '        pass',
  'test': 'test_shift_reason_boundaries.Boundaries.test_cli_fault_and_list_hit_id_are_named_refusals'},
 {'id': 'crash-uses-refuted-status',
  'file': 'shift_reason_store.py',
  'before': "        print('internal-error: ' + type(error).__name__ + ': ' + str(error), file=sys.stderr)\n"
            '        return 3',
  'after': "        print('internal-error: ' + type(error).__name__ + ': ' + str(error), file=sys.stderr)\n"
           '        return 1',
  'test': 'test_shift_reason_boundaries.Boundaries.test_unexpected_exception_has_distinct_exit'},
 {'id': 'unchecked-export-envelope',
  'file': 'shift_reason_check.py',
  'before': '                need(canonical(row[field]) == canonical(normalized[field]),',
  'after': '                need(True,',
  'test': 'test_shift_reason_boundaries.Boundaries.test_export_every_field_is_bound_and_success_is_normalized'},
 {'id': 'export-allows-extra-fields',
  'file': 'shift_reason_check.py',
  'before': "            need(set(row) == set(normalized), 'negative-memory-fields-mismatch')",
  'after': '            pass',
  'test': 'test_shift_reason_boundaries.Boundaries.test_export_every_field_is_bound_and_success_is_normalized'},
 {'id': 'negative-memory-gate-allows-unbound-kind',
  'file': 'shift_reason_check.py',
  'before': "        need(not args.negative_memory or 'zal_record' in row, "
            "'negative-memory-zal-record-required')",
  'after': '        pass',
  'test': 'test_shift_reason_boundaries.Boundaries.test_negative_memory_gate_refuses_made_up_impossibility'},
 {'id': 'feedback-skips-independent-admission',
  'file': 'shift_check.py',
  'before': '        reason_report = shift_reason_check.admit_feedback(reason_report, reporting_meter)',
  'after': '        reason_report = reason_report',
  'test': 'test_shift_reason_boundaries.Boundaries.test_feedback_admits_before_emission_and_names_producer_fault'},
 {'id': 'producer-empty-dependencies',
  'file': 'shift_reasons.py',
  'before': '    return frozenset(names)',
  'after': '    return frozenset()',
  'test': 'test_shift_reason_boundaries.Boundaries.test_honest_producer_has_no_withheld_reasons'},
 {'id': 'prefilter-ignores-card_id',
  'file': 'shift_reason_store.py',
  'before': "                if spec.mismatch(current, row['scope']) is not None:",
  'after': "                if spec.mismatch({k: v for k, v in current.items() if k != 'card_id'}, {k: v for "
           "k, v in row['scope'].items() if k != 'card_id'}) is not None:",
  'test': 'test_shift_reason_boundaries.ScopeBoundaries.test_prefilter_card_id'},
 {'id': 'retrieve-ignores-card_id',
  'file': 'shift_reason_store.py',
  'before': "            field = spec.mismatch(current, row['scope'])",
  'after': "            field = spec.mismatch({k: v for k, v in current.items() if k != 'card_id'}, {k: v "
           "for k, v in row['scope'].items() if k != 'card_id'})",
  'test': 'test_shift_reason_boundaries.ScopeBoundaries.test_retrieve_card_id'},
 {'id': 'prefilter-ignores-card_sha256',
  'file': 'shift_reason_store.py',
  'before': "                if spec.mismatch(current, row['scope']) is not None:",
  'after': "                if spec.mismatch({k: v for k, v in current.items() if k != 'card_sha256'}, {k: v "
           "for k, v in row['scope'].items() if k != 'card_sha256'}) is not None:",
  'test': 'test_shift_reason_boundaries.ScopeBoundaries.test_prefilter_card_sha256'},
 {'id': 'retrieve-ignores-card_sha256',
  'file': 'shift_reason_store.py',
  'before': "            field = spec.mismatch(current, row['scope'])",
  'after': "            field = spec.mismatch({k: v for k, v in current.items() if k != 'card_sha256'}, {k: "
           "v for k, v in row['scope'].items() if k != 'card_sha256'})",
  'test': 'test_shift_reason_boundaries.ScopeBoundaries.test_retrieve_card_sha256'},
 {'id': 'prefilter-ignores-source_semantics',
  'file': 'shift_reason_store.py',
  'before': "                if spec.mismatch(current, row['scope']) is not None:",
  'after': "                if spec.mismatch({k: v for k, v in current.items() if k != 'source_semantics'}, "
           "{k: v for k, v in row['scope'].items() if k != 'source_semantics'}) is not None:",
  'test': 'test_shift_reason_boundaries.ScopeBoundaries.test_prefilter_source_semantics'},
 {'id': 'retrieve-ignores-source_semantics',
  'file': 'shift_reason_store.py',
  'before': "            field = spec.mismatch(current, row['scope'])",
  'after': "            field = spec.mismatch({k: v for k, v in current.items() if k != 'source_semantics'}, "
           "{k: v for k, v in row['scope'].items() if k != 'source_semantics'})",
  'test': 'test_shift_reason_boundaries.ScopeBoundaries.test_retrieve_source_semantics'},
 {'id': 'prefilter-ignores-decoder_id',
  'file': 'shift_reason_store.py',
  'before': "                if spec.mismatch(current, row['scope']) is not None:",
  'after': "                if spec.mismatch({k: v for k, v in current.items() if k != 'decoder_id'}, {k: v "
           "for k, v in row['scope'].items() if k != 'decoder_id'}) is not None:",
  'test': 'test_shift_reason_boundaries.ScopeBoundaries.test_prefilter_decoder_id'},
 {'id': 'retrieve-ignores-decoder_id',
  'file': 'shift_reason_store.py',
  'before': "            field = spec.mismatch(current, row['scope'])",
  'after': "            field = spec.mismatch({k: v for k, v in current.items() if k != 'decoder_id'}, {k: v "
           "for k, v in row['scope'].items() if k != 'decoder_id'})",
  'test': 'test_shift_reason_boundaries.ScopeBoundaries.test_retrieve_decoder_id'},
 {'id': 'prefilter-ignores-target_answer_universe',
  'file': 'shift_reason_store.py',
  'before': "                if spec.mismatch(current, row['scope']) is not None:",
  'after': '                if spec.mismatch({k: v for k, v in current.items() if k != '
           "'target_answer_universe'}, {k: v for k, v in row['scope'].items() if k != "
           "'target_answer_universe'}) is not None:",
  'test': 'test_shift_reason_boundaries.ScopeBoundaries.test_prefilter_target_answer_universe'},
 {'id': 'retrieve-ignores-target_answer_universe',
  'file': 'shift_reason_store.py',
  'before': "            field = spec.mismatch(current, row['scope'])",
  'after': '            field = spec.mismatch({k: v for k, v in current.items() if k != '
           "'target_answer_universe'}, {k: v for k, v in row['scope'].items() if k != "
           "'target_answer_universe'})",
  'test': 'test_shift_reason_boundaries.ScopeBoundaries.test_retrieve_target_answer_universe'},
 {'id': 'prefilter-ignores-required_obligations',
  'file': 'shift_reason_store.py',
  'before': "                if spec.mismatch(current, row['scope']) is not None:",
  'after': '                if spec.mismatch({k: v for k, v in current.items() if k != '
           "'required_obligations'}, {k: v for k, v in row['scope'].items() if k != 'required_obligations'}) "
           'is not None:',
  'test': 'test_shift_reason_boundaries.ScopeBoundaries.test_prefilter_required_obligations'},
 {'id': 'retrieve-ignores-required_obligations',
  'file': 'shift_reason_store.py',
  'before': "            field = spec.mismatch(current, row['scope'])",
  'after': '            field = spec.mismatch({k: v for k, v in current.items() if k != '
           "'required_obligations'}, {k: v for k, v in row['scope'].items() if k != 'required_obligations'})",
  'test': 'test_shift_reason_boundaries.ScopeBoundaries.test_retrieve_required_obligations'},
 {'id': 'prefilter-ignores-semantic_bound',
  'file': 'shift_reason_store.py',
  'before': "                if spec.mismatch(current, row['scope']) is not None:",
  'after': "                if spec.mismatch({k: v for k, v in current.items() if k != 'semantic_bound'}, "
           "{k: v for k, v in row['scope'].items() if k != 'semantic_bound'}) is not None:",
  'test': 'test_shift_reason_boundaries.ScopeBoundaries.test_prefilter_semantic_bound'},
 {'id': 'retrieve-ignores-semantic_bound',
  'file': 'shift_reason_store.py',
  'before': "            field = spec.mismatch(current, row['scope'])",
  'after': "            field = spec.mismatch({k: v for k, v in current.items() if k != 'semantic_bound'}, "
           "{k: v for k, v in row['scope'].items() if k != 'semantic_bound'})",
  'test': 'test_shift_reason_boundaries.ScopeBoundaries.test_retrieve_semantic_bound'},
 {'id': 'prefilter-ignores-judge_build',
  'file': 'shift_reason_store.py',
  'before': "                if spec.mismatch(current, row['scope']) is not None:",
  'after': "                if spec.mismatch({k: v for k, v in current.items() if k != 'judge_build'}, {k: v "
           "for k, v in row['scope'].items() if k != 'judge_build'}) is not None:",
  'test': 'test_shift_reason_boundaries.ScopeBoundaries.test_prefilter_judge_build',
  'inert': True,
  'layer': 'Historical builds are excluded on store open, before either consumer comparison'},
 {'id': 'retrieve-ignores-judge_build',
  'file': 'shift_reason_store.py',
  'before': "            field = spec.mismatch(current, row['scope'])",
  'after': "            field = spec.mismatch({k: v for k, v in current.items() if k != 'judge_build'}, {k: "
           "v for k, v in row['scope'].items() if k != 'judge_build'})",
  'test': 'test_shift_reason_boundaries.ScopeBoundaries.test_retrieve_judge_build',
  'inert': True,
  'layer': 'Historical builds are excluded on store open, before either consumer comparison'},
 {'id': 'K2-recorded-answer-set-unchecked',
  'file': 'shift_reason_check.py',
  'before': "            need(canonical(member) == canonical(expected), 'K2-acceptable-answer-set')",
  'after': "            need(True, 'K2-acceptable-answer-set')",
  'test': 'test_shift_reason_boundaries.Boundaries.test_forged_member_set_is_rejected'},
 {'id': 'K4-boolean-size',
  'file': 'shift_reason_check.py',
  'before': "        need(type(cert['size']) is int and cert['size'] == len(inside), 'K4-box-size')",
  'after': "        need(cert['size'] == len(inside), 'K4-box-size')",
  'test': 'test_shift_reason_boundaries.Boundaries.test_k4_boolean_size_coordinate_and_direction_refused'},
 {'id': 'K4-boolean-face-coordinate',
  'file': 'shift_reason_check.py',
  'before': "and type(f.get('coordinate')) is int and type(f.get('direction')) is int for f in "
            "cert['faces']),",
  'after': "and isinstance(f.get('coordinate'), int) and type(f.get('direction')) is int for f in "
           "cert['faces']),",
  'test': 'test_shift_reason_boundaries.Boundaries.test_k4_boolean_size_coordinate_and_direction_refused'},
 {'id': 'ordering-weight-relabelled-as-refutations',
  'file': 'shift_reason_store.py',
  'before': "'ordering_weight': earlier",
  'after': "'earlier_refutations': earlier",
  'test': 'test_shift_reason_boundaries.Boundaries.test_forged_hits_are_only_unverified_ordering_weights'},
 {'id': 'append-is-not-synced',
  'file': 'shift_reason_store.py',
  'before': '            os.fsync(stream.fileno())',
  'after': '            pass  # planted unsynced append',
  'test': 'test_shift_reason_boundaries.Boundaries.test_appends_are_synced'},
 {'id': 'recovery-drops-a-checked-line',
  'file': 'shift_reason_store.py',
  'before': "    data = b''.join(prefix)",
  'after': "    data = b''.join(prefix[:-1])",
  'test': 'test_shift_reason_boundaries.Boundaries.test_torn_last_line_recovery_copies_only_checked_prefix'},
 {'id': 'redundant-obstructions-emitted',
  'file': 'shift_reasons.py',
  'before': '            break  # One obstruction excludes every encoder in this exact scope.',
  'after': '            pass',
  'test': 'test_shift_reason_boundaries.Boundaries.test_active_dominance_keeps_history_and_one_obstruction_per_scope'},
 {'id': 'one-member-cores-emitted',
  'file': 'shift_reasons.py',
  'before': '        if any(not vectors[i] for i in members):',
  'after': '        if False:',
  'test': 'test_shift_reason_boundaries.Boundaries.test_active_dominance_keeps_history_and_one_obstruction_per_scope'},
 {'id': 'K2-not-dominated-by-K3',
  'file': 'shift_reason_store.py',
  'before': "            if scope in obstructions and (kind == 'K2' or row['id'] != obstructions[scope]):",
  'after': '            if False:',
  'test': 'test_shift_reason_boundaries.Boundaries.test_k3_suppresses_checked_k2_in_active_view'},
 {'id': 'record-admitted-twice-on-open',
  'file': 'shift_reason_store.py',
  'before': "        row = soft(row) if row.get('kind') == 'soft' else self._check(row)",
  'after': "        row = soft(row) if row.get('kind') == 'soft' else self._check(self._check(row))",
  'test': 'test_shift_reason_boundaries.Boundaries.test_long_lived_session_admits_each_record_once'},
 {'id': 'readmission-does-not-append',
  'file': 'shift_reason_store.py',
  'before': '        self.admit_many(proposed)\n        return receipt',
  'after': '        pass\n        return receipt',
  'test': 'test_shift_reason_boundaries.Boundaries.test_old_build_is_readmitted_as_a_new_checked_record'})

DEFECTS += (
    {'id': 'corpus-driver-resume-forgets-input-hashes', 'file': '../../tools/measure_shift_reasons.py',
     'before': 'verification=verified, trace_pins=trace_pins, script_sha256=',
     'after': 'verification=verified, script_sha256=',
     'test': 'test_shift_reason_drivers.CorpusCommands.test_resume_refuses_changed_trace_or_source_bytes'},
    {'id': 'corpus-driver-wrong-import-root', 'file': '../../tools/measure_shift_reasons.py',
     'before': 'ROOT = Path(__file__).resolve().parents[1]',
     'after': 'ROOT = Path(__file__).resolve().parents[0]',
     'test': 'test_shift_reason_drivers.CorpusCommands.test_repository_entrypoint_help'},
    {'id': 'corpus-driver-reuses-output', 'file': '../../tools/measure_shift_reasons.py',
     'before': '        out.mkdir(parents=True, exist_ok=False)',
     'after': '        out.mkdir(parents=True, exist_ok=True)',
     'test': 'test_shift_reason_drivers.CorpusCommands.test_existing_output_refuses_without_changes'},
    {'id': 'corpus-driver-loses-exception', 'file': '../../tools/measure_shift_reasons.py',
     'before': "                path.write_text('command: '+repr(sys.argv)+'\\ncwd: '+os.getcwd()+'\\n'+traceback.format_exc())",
     'after': '                pass  # planted lost candidate transcript',
     'test': 'test_shift_reason_drivers.CorpusCommands.test_candidate_exception_has_a_complete_transcript'},
    {'id': 'corpus-driver-replays-completed-prefix', 'file': '../../tools/measure_shift_reasons.py',
     'before': '        for trace in traces[len(committed):]:',
     'after': '        for trace in traces:',
     'test': 'test_shift_reason_drivers.CorpusCommands.test_documented_population_command_resumes_h9_at_candidate_boundaries'},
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
    qa_sources = (Path(__file__), Path(__file__).with_name('shift_witness_qa.py'), ZAL / 'test_shift_reasons.py',
                  ZAL / 'test_shift_reason_boundaries.py', ZAL / 'test_shift_reason_drivers.py')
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
        expected = failed.returncode == 0 if row.get('inert') else caught
        require(expected and restored and passing.returncode == 0, 'defect control failed: ' + row['id'])
    require(all((ZAL / name).read_bytes() == raw for name, raw in originals.items()), 'production restoration mismatch')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
