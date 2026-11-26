#!/usr/bin/env python3
"""Offline quality assurance: plant defects in our tool, require named failures,
then restore production bytes exactly and rerun the named checks. Run serially.
This runner tests tools; it never decides a proposed problem or shift.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
CONTROLS = [
    ('A2-13', 'raw-machine-limited-by-exchange-cap', 'integrations/zal/finite_machine.py',
     'decision_rows(model,work=work)', 'decision_rows(model,maximum=table_export.MAX_CASES,work=work)',
     'test_machine_profile_limits.MachineProfileTests.test_complete_raw_profile_is_not_limited_by_exchange_table_cases'),
    ('A2-03', 'source-schema-header-not-checked', 'integrations/zal/shift_check.py',
     "need(type(document) is dict and document.get('schema') == problem_card.PROFILE,",
     "need(type(document) is dict,",
     'test_extended_review.ExtendedReviewTests.test_rendering_card_tamper_or_changed_endpoint_blocks_acceptance'),
    ('A2-14', 'inactive-label-hides-version-mismatch', 'integrations/zal/negative_memory.py',
     "elif record['status']!='active' and reason=='hard-record-requires-replay':reason='record-not-active'",
     "elif record['status']!='active':reason='record-not-active'",
     'test_negative_pruning.PruningTests.test_N2_superseded_record_keeps_the_actual_scope_mismatch_reason'),
    ('A2-15', 'comments-change-template-aliases', 'integrations/zal/param_templates.py',
     "used=set(re.findall(r'\\b[A-Za-z_][A-Za-z_0-9]*\\b','\\n'.join(body)));aliases={}",
     "used=set(re.findall(r'\\b[A-Za-z_][A-Za-z_0-9]*\\b',text));aliases={}",
     'test_param_templates.TemplateTests.test_comments_cannot_change_hidden_parameter_aliases_or_parse_back'),
    ('A2-12', 'C2-only-projection-fault-ignored', 'integrations/zal/simulation.py',
     "if step.accepted:fail('C1' if 'C1' in required else 'projection',",
     "if step.accepted and 'C1' in required:fail('C1' if 'C1' in required else 'projection',",
     'test_simulation.SimulationTests.test_declared_projection_fault_is_checked_even_without_C1'),
    ('A2-05', 'model-table-work-not-charged', 'integrations/zal/shift_check.py',
     "syntax=reference.get('syntax', 'symbolic'), _work=work,", "syntax=reference.get('syntax', 'symbolic'),",
     'test_shift_work.EndpointWorkTests.test_model_and_export_rows_are_in_the_same_invocation_meter'),
    ('A2-05', 'export-row-work-not-charged', 'integrations/zal/table_export.py',
     "    for line in regenerated['tests/zal-authority-examples.txt'].splitlines():\n        if work is not None: work.charge()",
     "    for line in regenerated['tests/zal-authority-examples.txt'].splitlines():\n        if False: work.charge()",
     'test_shift_work.EndpointWorkTests.test_model_and_export_rows_are_in_the_same_invocation_meter'),
    ('A2-18', 'proposed-sum-accepted-without-a-meaning', 'integrations/zal/ladder.py',
     'def parse(text,rung,ctx):',
     "def parse(text,rung,ctx):\n    if text.startswith('sum '): return ('=',('int',0),('int',0))",
     'test_ladder_design_boundary.DesignBoundaryTests.test_proposed_collections_do_not_acquire_an_unchecked_meaning'),
    ('A2-17', 'finite-validity-promoted-to-optimum', 'integrations/zal/finite_evidence.py',
     "evidence=None, answer='Found', unresolved=(), optimality='not-claimed'):",
     "evidence=None, answer='Found', unresolved=(), optimality='Optimal'):",
     'test_shift_check.ShiftTests.test_T5_cost_ranking_refused_here'),
    ('A2-16', 'declared-symbols-not-reserved', 'integrations/zal/ladder.py',
     'w = fresh(names_in(body) | {v} | declared_names(ctx))', 'w = fresh(names_in(body) | {v})',
     'test_ladder_fresh.FreshTests.test_exists_exactly_one_expansion_avoids_every_declared_symbol'),
    ('A2-15', 'parameter-lower-bound-omitted', 'integrations/zal/param_templates.py',
     "type(bindings[name]) is int and low<=bindings[name]<=B.MAX_LITERAL", "type(bindings[name]) is int and bindings[name]<=B.MAX_LITERAL",
     'test_param_templates.TemplateTests.test_no_unbound_or_bad_binding_can_make_a_verdict'),
    ('A2-14', 'hard-replay-verdict-ignored', 'integrations/zal/negative_memory.py',
     'if replay_matches(record,code,report,sketch):', 'if True:',
     'test_negative_pruning.PruningTests.test_T1_missing_provenance_and_T3_refused_or_changed_replay_never_prune'),
    ('A2-14', 'soft-record-scope-label-wrong', 'integrations/zal/negative_memory.py',
     "reason = 'soft-never-prunes'", "reason = 'hard-record-requires-replay'",
     'test_negative_pruning.PruningTests.test_N1_soft_and_N3_budget_records_do_not_even_start_replay'),
    ('A2-14', 'export-grants-pruning-authority', 'integrations/zal/negative_memory.py',
     "'replay_required':True,'prune':False", "'replay_required':True,'prune':True",
     'test_negative_pruning.PruningTests.test_kb_export_has_shared_fields_pending_artifacts_and_no_certified_facts'),
    ('A2-13', 'tree-independent-count-omitted', 'integrations/zal/machine_lenses.py',
     "need(type(view['expected_paths']) is int and view['expected_paths']==expected and len(nodes)==expected,'execution-tree path count mismatch')",
     "need(True,'execution-tree path count mismatch')",
     'test_machine_lenses.MachineLensTests.test_independent_tree_audit_catches_constructor_omission'),
    ('A2-13', 'orbit-independent-count-omitted', 'integrations/zal/machine_lenses.py',
     "type(view['orbits']) is int and view['orbits']==len(representatives)", "True",
     'test_machine_lenses.MachineLensTests.test_independent_orbit_audit_catches_wrong_constructor_counts'),
    ('A2-12', 'simulation-C1-omitted', 'integrations/zal/simulation.py',
     "if not valid and 'C1' in required:\n                        fail('C1'", "if False:\n                        fail('C1'",
     'test_simulation.SimulationTests.test_T1_no_proposed_outcomes_and_bad_successor'),
    ('A2-12', 'simulation-C2-omitted', 'integrations/zal/simulation.py',
     "if letter not in realised:fail('C2'", "if False:fail('C2'",
     'test_simulation.SimulationTests.test_T2_missing_realisation_deadlock_and_vacuity'),
    ('A2-12', 'simulation-tau-cycle-ignored', 'integrations/zal/simulation.py',
     "fail('divergence',trace=product_trace(node)+[json.loads(c.letters[letter])],reason='divergence')",
     "pass",
     'test_simulation.SimulationTests.test_T3_tau_and_macro_bounds_and_silent_divergence'),
    ('A2-11', 'negative-decision-dropped', 'integrations/zal/problem_card.py',
     "if matches:", "if matches and result:",
     'test_shift_review.DecisionFormReview.test_negative_decisions_are_answers_and_total_transfer_is_exact'),
    ('A2-10', 'signed-root-C1-not-checked', 'integrations/zal/shift_check.py',
     "if 'C1' in required and canonical(decoded) not in p:", "if False:",
     'test_shift_review.GeminiExampleReview.test_signed_root_proposal_and_sign_forgetting_countercontrol'),
    ('A2-09', 'cache-never-reused', 'integrations/zal/shift_check.py',
     "if cache is not None and key in cache:", "if False:",
     'test_shift_review.FrictionReview.test_tables_cached_only_within_verified_invocation'),
    ('A2-08', 'sum-intermediate-bound-omitted', 'integrations/zal/finite_program.py',
     "total = integer(total + integer(value))", "total = total + integer(value)",
     'test_shift_review.PolishReview.test_sum_checks_intermediate_overflow_and_reverse_range_is_empty'),
    ('A2-07', 'subset-graphs-use-all-graphs-cap', 'integrations/zal/finite_program.py',
     "        if vertices < 0:",
     "        if vertices < 0 or vertices * (vertices - 1) // 2 > MAX_CASES.bit_length() - 1:",
     'test_shift_review.FixtureLimitReview.test_six_vertex_subset_is_not_an_all_graph_domain'),
    ('A2-06', 'json-output-node-cliff-restored', 'integrations/zal/zal_notation/core.py',
     "MAX_JSON_NODES = MAX_BYTES", "MAX_JSON_NODES = 50000",
     'test_shift_review.StructureReview.test_2500_and_full_profile_result_can_be_serialized'),
    ('A2-05', 'list-coverage-copied-from-first', 'integrations/zal/shift_check.py',
     "all(r['result']['evidence_card']['evidence']['coverage']['completed'] for r in replies)",
     "replies[0]['result']['evidence_card']['evidence']['coverage']['completed']",
     'test_shift_review.ListEvidenceReview.test_corrupted_evidence_regression'),
    ('A2-04', 'runtime-value-size-check-omitted', 'integrations/zal/finite_program.py',
     "count > MAX_VALUE_NODES or depth > MAX_VALUE_DEPTH", "False",
     'test_shift_review.CandidateFaultReview.test_value_blowup_refutes_and_preserves_incumbent'),
    ('A2-03', 'target-admission-skipped', 'integrations/zal/shift_check.py',
     "verified[endpoint] = verify_statement(document[endpoint], base)",
     "verified[endpoint] = verify_statement(document['source'], base)",
     'test_shift_review.AdmissionReview.test_endpoints_verified_before_zero_budget'),
    ('A2-02', 'acceptance-filter-ignored', 'integrations/zal/shift_check.py',
     "                if not result:\n                    continue",
     "                if False:\n                    continue",
     'test_shift_review.FunctionalReview.test_accepting_outcomes_and_vacuous_reverse_are_honest'),
    ('A2-01', 'declared-C2-decoder-skipped', 'integrations/zal/shift_check.py',
     "            if decoder is not None:\n                for z_text in q:",
     "            if decoder is not None and 'C1' in required:\n                for z_text in q:",
     'test_shift_review.DecoderReview.test_c2_repro_and_no_decoder_control'),
    ('SP3', 'route-notation-drift-ignored', 'integrations/zal/finite_routes.py',
     'lenses._implementation_identity() == lenses.IMPLEMENTATION', 'True',
     'test_evidence_identity.EvidenceIdentityTests.test_new_receipts_bind_common_notation_admission'),
    ('NM1', 'negative-numeric-identity-omitted', 'integrations/zal/negative_memory.py',
     "'json_numbers.py', 'zal_notation/core.py'", "'zal_notation/core.py'",
     'test_evidence_identity.EvidenceIdentityTests.test_negative_records_bind_numeric_admission'),
    ('SP14', 'value-work-discarded-on-refusal', 'integrations/zal/shift_value.py',
     "coverage['work'] = coverage['work'] if work_used is None else work_used", "coverage['work'] = coverage['shift_work']",
     'test_shift_value.ValueTests.test_stopped_and_refuted_value_checks_retain_consumed_work'),
    ('NM1', 'journal-number-policy-omitted', 'integrations/zal/negative_memory.py',
     "**json_numbers.hooks(json_numbers.raising(Refusal, 'negative-memory: '))", "**{}",
     'test_negative_memory.NegativeTests.test_journal_numbers_keep_exact_meaning_or_refuse'),
    ('SP8', 'observation-cost-obligation-omitted', 'integrations/zal/observation_symmetry.py',
     'need(all(costs[event] == costs[image(event)] for event in model.events),', 'need(True,',
     'test_observation_symmetry.ObservationSymmetryTests.test_T1_unequal_cost_refuses_equal_cost_matches_full_on_both_profiles'),
    ('SP8', 'observation-service-obligation-omitted', 'integrations/zal/observation_symmetry.py',
     'need({image(s) for s in profile.service_states} == set(profile.service_states),', 'need(True,',
     'test_observation_symmetry.ObservationSymmetryTests.test_T2_service_state_must_stay_service'),
    ('SP8', 'orbit-search-promotes-losing-classes', 'integrations/zal/observation_symmetry.py',
     "winning_classes = set(quotient['winning']);", "winning_classes = set(range(len(representatives)));",
     'test_observation_symmetry.ObservationSymmetryTests.test_T1_unequal_cost_refuses_equal_cost_matches_full_on_both_profiles'),

    ('SP18', 'stale-review-accepted', 'integrations/zal/extended_review.py',
     "need(p is not None and base == self.model.revision == p['base_revision'] and revision == p['revision'],", "need(p is not None,",
     'test_extended_review.ExtendedReviewTests.test_model_proposal_terminal_review_and_stale_refusal'),
    ('SP18', 'failed-current-card-accepted', 'integrations/zal/extended_review.py',
     "need(fresh == self.evidence and fresh['status'] == 'pass-with-scope',", "need(fresh == self.evidence,",
     'test_extended_review.ExtendedReviewTests.test_T1_T2_T3_failed_shift_cards_cannot_be_accepted'),
    ('SP18', 'mcp-auto-accepts-current', 'integrations/zal/extended_review.py',
     "        if name == 'zal_propose':\n            self.agent_act", "        if name == 'zal_propose':\n            self.accept_current_human(self.model.revision,self.display_digest())\n            self.agent_act",
     'test_extended_review.ExtendedReviewTests.test_mcp_cannot_supply_an_answer_or_accept_current'),

    ('SP16', 'model-enumerator-skips-zero-model', 'integrations/zal/ladder_same_under.py',
     '        yield domains, tables', '        if any(values): yield domains, tables',
     'test_same_under.SameUnderTests.test_T1_closed_count_and_reserve_product_agreement'),
    ('SP16', 'interpretation-bound-ignored', 'integrations/zal/ladder_same_under.py',
     "\n        if used > limit: raise Fault('semantic-evaluation-bound')", "\n        if False: raise Fault('semantic-evaluation-bound')",
     'test_same_under.SameUnderTests.test_T3_interpretation_bound_is_semantic_failure'),
    ('SP16', 'model-budget-stop-promoted', 'integrations/zal/ladder_same_under.py',
     '    except BudgetStop as error:\n        unresolved = [str(error)]', "    except BudgetStop as error:\n        answer = 'Found'\n        unresolved = [str(error)]",
     'test_same_under.SameUnderTests.test_T4_preflight_and_runtime_budget_stop_are_unknown'),

    ('SP12', 'reading-drops-case', 'integrations/zal/lift.py',
     "        lines.append(f'rule case_{index}: ready + tick [{effective}] -> {outcome};')",
     "        if index != 3: lines.append(f'rule case_{index}: ready + tick [{effective}] -> {outcome};')",
     'test_lift.LiftTests.test_T1_native_refines_and_dropped_case_is_counterexample'),
    ('SP12', 'reading-omits-invalid-state-check', 'integrations/zal/lift.py',
     'need(all(B.holds(f, probe) for _, f in model.invariants),', 'need(True,',
     'test_lift.LiftTests.test_law_invalid_unreachable_tuple_is_not_omitted'),

    ('SP9', 'conversion-drops-rule', 'integrations/zal/behavior2.py',
     'replacements.get(line, line) for line in lines', "replacements.get(line, line) for line in lines if not line.startswith('rule approve_order:')",
     'test_convert.ConvertTests.test_T1_missing_rule_has_a_concrete_witness'),

    ('SP7', 'value-map-ignored', 'integrations/zal/symmetry2.py',
     'return permutation.get((name, value), value)', 'return value',
     'test_symmetry_values.ValueSymmetryTests.test_T2_initial_value_must_be_fixed'),
    ('SP7', 'input-map-ignored', 'integrations/zal/symmetry2.py',
     'other_context = mapped_values(permutation, context)', 'other_context = dict(context)',
     'test_symmetry_values.ValueSymmetryTests.test_input_swap_uses_full_context_in_rule_signatures'),
    ('SP7', 'value-claim-check-omitted', 'integrations/zal/symmetry2.py',
     '        check_claims(model, name, permutation, work)\n', '',
     'test_symmetry_values.ValueSymmetryTests.test_constant_comparisons_in_claims_must_be_invariant'),
    ('SP14', 'hidden-target-solver-cost', 'integrations/zal/shift_value.py',
     "components['encode'] + components['target_solver'] + components['decode']", "components['encode'] + components['decode']",
     'test_shift_value.ValueTests.test_hidden_target_solver_work_is_charged'),
    ('SP14', 'construction-cost-omitted', 'integrations/zal/shift_value.py',
     'Fraction(construction, count) + aggregate', 'Fraction(0, count) + aggregate',
     'test_shift_value.ValueTests.test_exact_expected_rational_cost_and_amortisation'),
    ('SP14', 'measured-promoted-certified', 'integrations/zal/shift_value.py',
     "model = {'kind': metric['kind']", "model = {'kind': 'certified'",
     'test_shift_value.ValueTests.test_T5_measured_samples_remain_estimated_with_uncertainty'),
    ('SP15', 'problem-omits-answer', 'integrations/zal/problem_card.py',
     '                if matches:\n', '                if matches and y != problem.universe[-1]:\n',
     'test_problem_card.ProblemTests.test_T1_complete_answer_universe_and_forged_table_refusal'),
    ('SP15', 'empty-instance-reported-realizable', 'integrations/zal/problem_card.py',
     "'pointwise_realizable': not empty and not relation.faults", "'pointwise_realizable': not relation.faults",
     'test_problem_card.ProblemTests.test_T2_no_answer_is_flagged_and_never_encoded_as_an_answer'),
    ('NM3', 'reopen-trigger-disabled', 'integrations/zal/negative_memory.py',
     "if trigger['kind'] == event['kind'] and all", "if False and all",
     'test_negative_memory.ReopenTests.test_N4_accepted_owner_answer_reopens_and_retry_is_judged'),
    ('NM3', 'unknown-retry-resolved', 'integrations/zal/negative_memory.py',
     "else 'active' if verdict == 'Refuted' else 'reopened'", "else 'active' if verdict == 'Refuted' else 'resolved'",
     'test_negative_memory.ReopenTests.test_N3_inconclusive_retry_remains_reopened_then_refutation_returns_active'),
    ('NM3', 'foreign-event-reopens', 'integrations/zal/negative_memory.py',
     "if record['problem'] != event['problem'] and not (", "if False and not (",
     'test_negative_memory.ReopenTests.test_N2_other_subject_and_unmatched_detail_do_not_reopen'),
    ('NM1', 'soft-record-prunes', 'integrations/zal/negative_memory.py',
     "'reason': reason, 'prune': False", "'reason': reason, 'prune': True",
     'test_negative_memory.NegativeTests.test_N1_soft_never_prunes_candidate_is_fully_judged'),
    ('NM1', 'budget-record-hard', 'integrations/zal/negative_memory.py',
     "if budget_stop:\n            kind = 'failure'", "if budget_stop:\n            kind = 'counterexample'",
     'test_negative_memory.NegativeTests.test_N3_unknown_and_budget_stop_never_become_hard'),
    ('NM1', 'changed-problem-matches', 'integrations/zal/negative_memory.py',
     "elif canonical(record['problem']) != canonical(current['problem']):", "elif False:",
     'test_negative_memory.NegativeTests.test_N2_all_scope_components_must_match'),
    ('SP3', 'route-drops-exact', 'integrations/zal/finite_routes.py',
     "'exact': options.exact", "'exact': False",
     'test_finite_routes.RouteTests.test_exact_cli_and_mcp_preserve_requested_direction'),
    ('DF1', 'inventory-digest', 'integrations/zal/word_kernel.py',
     'need(actual[name] == expected[name],', 'need(True,',
     'test_zal_word_kernel.Pure.test_source_inventory_names_and_bytes'),
    ('DF2', 'category-cli-pin', 'tools/record_category_capsule.py',
     '    steps.constant(CLI, "HOST_SHA256", HOST)\n', '',
     'test_pin_producers.CategoryCapsule.test_host_change_rebinds_cli_pin'),
    ('DF4', 'arithmetic-stale-pin', 'tools/record_arithmetic_handoff_sources.py',
     'if adapter.source_digest(n) != d', 'if False',
     'test_record_arithmetic_handoff_sources.SourcePinProducerTests.test_write_and_check_name_changed_source'),
    ('DF5', 'uncaught-review-refusal', 'integrations/zal/terminal.py',
     'except (Refusal, ValueError, TypeError, KeyError, OSError) as error:', 'except OSError as error:',
     'test_shared.SharedTests.test_unsupported_profile_is_a_named_json_refusal'),
    ('SP2', 'provenance-bypass', 'integrations/zal/table_export.py',
     "need(canonical(fresh) == canonical(table), 'table provenance mismatch:", "need(True, 'table provenance mismatch:",
     'test_table_export.TableExportTests.test_T1_missing_or_altered_rows_and_stale_source_refuse'),
    ('SP1', 'omitted-target-answer', 'integrations/zal/shift_check.py',
     'for z_text in q:', 'for z_text in q[:1]:',
     'test_shift_check.ShiftTests.test_T1_tool_enumerates_omitted_valid_target_answer'),
    ('SP1', 'vacuous-total-transfer', 'integrations/zal/shift_check.py',
     "if 'nonvacuity' in required and not q:", 'if False:',
     'test_shift_check.ShiftTests.test_T2_nonvacuity_and_existence_preservation'),
    ('SP1', 'lost-existence-obligation', 'integrations/zal/shift_check.py',
     "if 'C2' in required and p and not q:", 'if False:',
     'test_shift_check.ShiftTests.test_T2_nonvacuity_and_existence_preservation'),
    ('SP1', 'decoder-bound-ignored', 'integrations/zal/finite_program.py',
     'if used > steps:', 'if False:',
     'test_shift_check.ShiftTests.test_T3_semantic_bound_refutes_instead_of_unknown'),
    ('SP1', 'budget-promoted-to-found', 'integrations/zal/shift_check.py',
     "status = 'Refuted' if failures else 'Unknown' if unresolved else 'Found'",
     "status = 'Refuted' if failures else 'Found'",
     'test_shift_check.ShiftTests.test_T4_unknown_never_erases_found'),
    ('SP1', 'predicate-drops-answer', 'integrations/zal/problem_card.py',
     '                if matches:\n', '                if matches and y != problem.universe[-1]:\n',
     'test_shift_check.ShiftTests.test_T1_tool_enumerates_omitted_valid_target_answer'),
]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--group', action='append', choices=sorted({c[0] for c in CONTROLS}))
    parser.add_argument('--logs', type=Path, required=True)
    parser.add_argument('--seconds', type=float, required=True, help='caller allowance for each QA invocation')
    args = parser.parse_args()
    if not 0 < args.seconds < float('inf'):
        parser.error('positive finite --seconds required')
    args.logs.mkdir(parents=True, exist_ok=True)
    env = {**os.environ, 'PYTHONPATH': os.pathsep.join(str(ROOT / p) for p in ('integrations/zal', 'tools'))}
    records = []
    selected = [c for c in CONTROLS if not args.group or c[0] in args.group]
    # Refuse stale mutation anchors before spending time on any control.
    for _, label, filename, anchor, *_ in selected:
        if (ROOT / filename).read_bytes().count(anchor.encode()) != 1:
            raise RuntimeError('mutation anchor drift: ' + label)
    for group, label, filename, anchor, defect, test in selected:
        if args.group and group not in args.group:
            continue
        path = ROOT / filename
        original = path.read_bytes()
        if original.count(anchor.encode()) != 1:
            raise RuntimeError('mutation anchor drift: ' + label)
        command = [sys.executable, '-B', '-m', 'unittest', test]
        try:
            path.write_bytes(original.replace(anchor.encode(), defect.encode()))
            result = subprocess.run(command, cwd=ROOT, env=env, text=True, capture_output=True, timeout=args.seconds)
            output = result.stdout + result.stderr
            (args.logs / (label + '.log')).write_text(output)
            if result.returncode != 1 or 'FAIL: ' + test.rsplit('.', 1)[-1] not in output:
                raise RuntimeError('defect survived or failed outside its named assertion: ' + label)
        finally:
            path.write_bytes(original)
        if path.read_bytes() != original:
            raise RuntimeError('byte restoration failed: ' + filename)
        restored = subprocess.run(command, cwd=ROOT, env=env, text=True, capture_output=True, timeout=args.seconds)
        (args.logs / (label + '-restored.log')).write_text(restored.stdout + restored.stderr)
        if restored.returncode:
            raise RuntimeError('restored check failed: ' + label)
        records.append({'group': group, 'defect': label, 'file': filename, 'command': command,
                        'source_sha256': hashlib.sha256(original).hexdigest(),
                        'defect_exit': result.returncode, 'restored_exit': restored.returncode})
        (args.logs / 'summary.json').write_text(json.dumps(records, indent=2) + '\n')
        print('CAUGHT', group, label, '; restored byte for byte', flush=True)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
