#!/usr/bin/env python3
"""Plant, catch and exactly restore production defects in witness mode cases and shift_family.py search.

Offline quality assurance of our own open-source tool. Each defect names the obligation it breaks; a defect is
caught only when its named test fails by assertion (no errors). Every production source is restored byte for byte.
Round 1 (2.8) planted the first seven; round 2 adds nine for slot holes, case constants, plan mode, dead cases and
per-function replays, each named here before it is planted, and the review and verification add eleven.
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
     'after': "        if report is None or not report.get('cases'):\n            return 'wrong', None",
     'test': 'test_shift_search.AlgebraTests.test_an_unresolved_instance_never_makes_a_piece_wrong'},
    {'id': 'pareto-keeps-a-dominated-point', 'file': 'shift_search.py',
     'obligation': 'the Pareto set keeps no dominated point',
     'before': '    return a[0] <= b[0] and a[1] <= b[1] and (a[0] < b[0] or a[1] < b[1])',
     'after': '    return a[0] <= b[0] and a[1] <= b[1] and (a[0] < b[0] and a[1] < b[1])',
     'test': 'test_shift_search.AlgebraTests.test_pareto_keeps_ties_and_drops_dominated_points'},
    {'id': 'found-before-the-whole-card-replay', 'file': 'shift_search.py',
     'obligation': 'no Found is reported before every chosen whole card is replayed Found',
     'before': '    if not blocked and chosen_set:', 'after': '    if False:',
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
    # Round 2.
    {'id': 'slot-attribution-with-a-multi-answer-source', 'file': 'shift_cases.py',
     'obligation': 'slot attribution is refused unless the judge reports one source answer per input',
     'before': "            entries[k]['source_answers_not_one'] += 1",
     'after': "            entries[k]['source_answers_not_one'] += 0",
     'test': 'test_shift_search_round2.SlotRefusalTests.'
             'test_a_source_with_other_than_one_answer_per_input_is_refused_by_name'},
    {'id': 'field-difference-attributed-to-another-field', 'file': 'shift_cases.py',
     'obligation': 'a difference is counted at the declared field that contains it',
     'before': '    return next((i for i, field in enumerate(fields) if tuple(field) == tuple(path[:len(field)])), None)',
     'after': '    return next((len(fields) - 1 - i for i, field in enumerate(fields)\n'
              '                 if tuple(field) == tuple(path[:len(field)])), None)',
     'test': 'test_shift_search_round2.FieldReportTests.'
             'test_field_counts_equal_an_independent_attribution_of_the_complete_listing'},
    {'id': 'slot-wrong-on-another-slot-field', 'file': 'shift_search.py',
     'obligation': "a slot piece is wrong only where the decoded answer differs at that slot's own field",
     'before': "                hit = fields['differs'][canonical(field)]",
     'after': "                hit = next((v for v in fields['differs'].values() if v['first'] is not None),\n"
              "                           fields['differs'][canonical(field)])",
     'test': 'test_shift_search_round2.SlotSearchTests.test_found_with_one_card_per_piece_of_the_largest_slot_grammar'},
    {'id': 'slot-correct-while-an-outside-field-differs', 'file': 'shift_search.py',
     'obligation': 'no slot is correct on a case where a field outside every slot differs',
     'before': "        if 'C1' in required and single and fields['outside']['first'] is not None and independent is None:",
     'after': "        if False:",
     'test': 'test_shift_search_round2.OutsideFieldTests.'
             'test_a_slot_is_never_correct_where_a_field_outside_the_slots_differs'},
    {'id': 'dead-case-on-a-decoder-dependent-obligation', 'file': 'shift_search.py',
     'obligation': 'only the encoder, C2, nonvacuity and fields outside every slot kill a case',
     'before': "DECODER_INDEPENDENT = ('encoder', 'C2', 'nonvacuity')",
     'after': "DECODER_INDEPENDENT = ('encoder', 'C2', 'nonvacuity', 'C1')",
     'test': 'test_shift_search_round2.DeadCaseTests.test_a_case_with_only_decoder_dependent_failures_is_never_dead'},
    {'id': 'unreplayed-variant-reported-as-a-found-replay', 'file': 'shift_search.py',
     'obligation': 'a decoder that only computes the same function at the judged values is never reported Found',
     'before': "            for other in group[1:]:\n"
               "                not_replayed.append({'decoder': other, 'pieces': texts(order, other, by_id),\n"
               "                                     'status': NOT_REPLAYED, 'same_function_as': decoder})",
     'after': "            for other in group[1:]:\n"
              "                replays.append({**replays[-1], 'decoder': other, 'pieces': texts(order, other, by_id)})",
     'test': 'test_shift_search_round2.ReplayTests.test_one_replay_per_distinct_function_and_the_others_are_never_found'},
    {'id': 'case-constant-of-another-case', 'file': 'shift_search.py',
     'obligation': "each hole's per-case constants are its own case's",
     'before': "        return substitute(pieces[(case, slot)], (constants or {}).get(case, {}))",
     'after': "        return substitute(pieces[(case, slot)], (constants or {}).get(\n"
              "            next((k for k in (constants or {}) if k != case), case), {}))",
     'test': 'test_shift_search_round2.CaseConstantTests.test_a_case_constant_is_substituted_with_its_own_case_value'},
    {'id': 'replays-under-the-search-budget', 'file': 'shift_search.py',
     'obligation': 'replays run under replay_budget_work, never silently under budget_work',
     'before': '                published=published, snapshots=(dev_snapshot, replay_snapshot), budget_work=replay_budget,',
     'after': '                published=published, snapshots=(dev_snapshot, replay_snapshot), budget_work=budget,',
     'test': 'test_shift_search_round2.ReplayTests.test_replays_run_under_the_replay_budget'},
    {'id': 'plan-counts-the-product-of-slot-grammars', 'file': 'shift_search.py',
     'obligation': 'the plan reports max over slots of the grammar count, the cards the search judges',
     'before': "        'cards': max(len(pieces[s]) for s in slots),",
     'after': "        'cards': len(pieces[slots[0]]) * len(pieces[slots[-1]]),",
     'test': 'test_shift_search_round2.PlanTests.test_plan_reports_counts_and_allowances_and_judges_nothing'},
    # The independent review of 5dadac51 (astra62-28-search-review-1): findings 1 to 6 and its surviving defect.
    {'id': 'vacuous-obligation-ignored-in-the-fold', 'file': 'shift_search.py',
     'obligation': "a piece is never correct at a binding where the judge leaves a claim vacuous (finding 1)",
     'before': "        if instance['verdict'] == 'Unknown' or not report['completed'] or instance.get('unresolved_obligations'):",
     'after': "        if instance['verdict'] == 'Unknown' or not report['completed']:",
     'test': 'test_shift_search_soundness.VacuityTests.test_no_positive_fold_where_the_judge_finds_no_decoder'},
    {'id': 'replay-coverage-not-required', 'file': 'shift_search.py',
     'obligation': 'the replay values cover every judged value (finding 1)',
     'before': '    missing = [b for b in held if b not in replay_held]',
     'after': '    missing = []',
     'test': 'test_shift_search_soundness.VacuityTests.test_replay_values_must_cover_every_judged_value'},
    {'id': 'blocked-packet-publishes-folds', 'file': 'shift_search.py',
     'obligation': 'a blocked packet publishes no exists, count or smallest fold (finding 1)',
     'before': "        # No fold is a claim unless every check passed: a blocked packet publishes none.\n        evaluation = None\n",
     'after': "",
     'test': 'test_shift_search_soundness.VacuityTests.test_a_blocked_packet_publishes_no_fold'},
    {'id': 'value-files-not-snapshotted', 'file': 'shift_search.py',
     'obligation': 'every card is judged on one snapshot of the value files (finding 2)',
     'before': ("_judge, target, card_sha, development=files['development'], held_out=files['held_out'],\n"
                "            published=published, snapshots=(dev_snapshot, held_snapshot), budget_work=budget,"),
     'after': ("_judge, target, card_sha, development=admitted['files']['development'], "
               "held_out=admitted['files']['held_out'],\n"
               "            published=published, snapshots=(dev_snapshot, shift_family.value_set(admitted['files']['held_out'], "
               "admitted['source'])), budget_work=budget,"),
     'test': 'test_shift_search_soundness.ValueSnapshotTests.test_an_edit_between_cards_does_not_change_what_is_judged'},
    {'id': 'packet-value-set-not-checked', 'file': 'shift_family.py',
     'obligation': "each packet's value-set digest and bindings equal the snapshot's",
     'before': '        for role, snapshot in zip(VALUE_ROLES, snapshots):',
     'after': '        for role, snapshot in zip((), snapshots):',
     'test': 'test_shift_search_soundness.ValueSnapshotTests.test_a_packet_judged_on_other_values_is_refused'},
    {'id': 'budget-certified-without-every-measurement', 'file': 'shift_search.py',
     'obligation': 'the product budget is certified only with a work measurement for every binding, case and card '
                   '(finding 3)',
     'before': "    if unmeasured and not dead:",
     'after': "    if False:",
     'test': 'test_shift_search_soundness.BudgetMeasurementTests.test_a_budget_that_stopped_a_card_blocks'},
    {'id': 'digest-input-capped-before-the-report', 'file': 'shift_cases.py',
     'obligation': 'the exchange bound applies to the exchanged result, not to the private digest input (finding 4)',
     'before': "'decoded_sha256': streamed_digest(decoded[k]) if decoder_declared else None,",
     'after': "'decoded_sha256': digest(decoded[k]) if decoder_declared else None,",
     'test': 'test_shift_search_soundness.DigestInputTests.'
             'test_one_case_split_returns_where_its_digest_input_exceeds_the_exchange_bound'},
    {'id': 'empty-grammar-admitted', 'file': 'shift_search.py',
     'obligation': 'a grammar with no piece is refused by name before judging (finding 5)',
     'before': "    refuse(bool(terms), 'the grammar admits no piece within its size bound (' + str(bound) + ' nodes); nothing to '\n"
               "                        'judge')\n",
     'after': "",
     'test': 'test_shift_search_soundness.EmptyGrammarTests.test_an_empty_grammar_is_refused_by_name_before_judging'},
    {'id': 'expression-count-counts-labels', 'file': 'shift_search.py',
     'obligation': 'decoder_expression_count counts distinct expanded expressions, not labels (finding 6)',
     'before': "                expressions *= len({digest(substitute(by_id[s][p]['expression'], admitted['constants'][k]))\n"
               "                                    for p in correct[(k, s)]})",
     'after': "                expressions *= len(correct[(k, s)])",
     'test': 'test_shift_search_soundness.CountUnitTests.test_the_count_names_its_unit_and_expressions_are_counted_once'},
    {'id': 'decoded-values-dropped-from-the-digest', 'file': 'shift_cases.py',
     'obligation': "the case digest covers the decoded values (the review's surviving planted defect)",
     'before': "{'fault': decoding['fault']} if 'fault' in decoding else decoding['decoded']])",
     'after': "{'fault': decoding['fault']} if 'fault' in decoding else None])",
     'test': 'test_shift_search_soundness.CensusTests.test_search_agrees_with_every_whole_card'},
    # The lead's verification of ab633fb3: a planted defect that survived the 26 above.
    {'id': 'replay-work-prediction-ignored', 'file': 'shift_search.py',
     'obligation': 'a replay whose work differs from the factorised prediction at a judged binding blocks',
     'before': "v['verdict'] == 'Found' and (attributed or not v['judged_in_search'] or v['predicted'] == v['work'])",
     'after': "v['verdict'] == 'Found' and True",
     'test': 'test_shift_search_soundness.ReplayWorkTests.test_a_replay_with_other_work_at_a_judged_binding_blocks'},
    {'id': 'joint-cli-does-not-run', 'file': 'shift_joint.py',
     'obligation': 'the supported joint command runs the plan or native search',
     'before': "if __name__ == '__main__':\n    sys.exit(main())",
     'after': "if __name__ == '__main__':\n    sys.exit(0)",
     'test': 'test_shift_joint.SchemaTests.test_joint_cli_plans_and_searches_the_same_request'},
    {'id': 'dead-joint-slice-retained', 'file': 'shift_joint.py',
     'obligation': 'a two-axis slice with an impossible column is discarded',
     'before': '                if not choices:\n                    break\n                columns.append(choices)',
     'after': '                columns.append(choices)',
     'test': 'test_shift_joint.FoldTests.test_two_axis_conditioned_join_equals_brute_force'},
    {'id': 'joint-replay-allowance-not-enforced', 'file': 'shift_joint.py',
     'obligation': 'count the selected designs before constructing any when the replay allowance is too low',
     'before': '            if total > listing:',
     'after': '            if False:',
     'test': 'test_shift_joint.BlockingTests.test_replay_allowance_blocks_before_constructing_any_design'},
    {'id': 'joint-replay-unknown-mislabelled', 'file': 'shift_joint.py',
     'obligation': 'preserve an Unknown at a replay-only binding in the diagnostic',
     'before': '''notices.append(f"replay-only binding {binding}: {row['verdict']} "''',
     'after': '''notices.append(f"replay-only binding {binding}: Refuted "''',
     'test': 'test_shift_joint.BlockingTests.test_replay_only_unknown_is_reported_as_unknown'},
    {'id': 'selected-reason-digest-ignores-inline-pin', 'file': '../../tools/measure_shift_reasons.py',
     'obligation': 'an inline selected trace digest does not require a separate fallback pin',
     'before': 'summary.get(field, pins[card].get(field))',
     'after': 'summary.get(field, pins[card][field])',
     'test': 'test_shift_reason_drivers.CorpusCommands.test_documented_selected_command_runs_h9_and_refuses_existing_output'},
    {'id': 'vacuous-fixture-bypasses-json-reader', 'file': 'examples/shift-joint/build_fixtures.py',
     'obligation': 'the vacuity fixture reads exact JSON numbers through the shared policy',
     'before': "card = read_json(sub / 'base.json')",
     'after': "card = json.loads((sub / 'base.json').read_text())",
     'test': 'test_json_numbers.Readers.test_every_json_reader_uses_the_policy_or_is_listed'},
    {'id': 'reduced-fixture-bypasses-json-reader', 'file': 'examples/shift-joint/build_fixtures.py',
     'obligation': 'the reduced dual fixture reads exact JSON numbers through the shared policy',
     'before': "full = read_json(folder / 'request.json')",
     'after': "full = json.loads((folder / 'request.json').read_text())",
     'test': 'test_json_numbers.Readers.test_every_json_reader_uses_the_policy_or_is_listed'},
    {'id': 'withdrawal-fixture-bypasses-json-reader', 'file': 'examples/shift-joint/build_fixtures.py',
     'obligation': 'the withdrawal fixture reads exact JSON numbers through the shared policy',
     'before': "original = read_json(admissible / 'pause-class.json')",
     'after': "original = json.loads((admissible / 'pause-class.json').read_text())",
     'test': 'test_json_numbers.Readers.test_every_json_reader_uses_the_policy_or_is_listed'},
    {'id': 'c2-outside-field-treated-as-c1',
     'file': 'shift_search.py',
     'obligation': 'Outside-field evidence requires C1 before it can kill a case.',
     'before': ("        if 'C1' in required and single and fields['outside']['first'] is not None and independent "
                'is None:'),
     'after': "        if single and fields['outside']['first'] is not None and independent is None:",
     'test': 'test_shift_adoption.AdoptionTests.test_c2_only_counter_agrees_with_whole_replay'},
    {'id': 'skip-negative-receipt-replay',
     'file': 'shift_search.py',
     'obligation': 'A changed native receipt blocks the grammar refutation.',
     'before': ('        if not decisive or not confirm_refutation(\n'
                '                decisive, confirmation=confirmation, split=split, attributed=attributed, '
                'field_of=field_of):'),
     'after': '        if not decisive:',
     'test': 'test_shift_adoption.AdoptionTests.test_missing_refutation_confirmation_is_unknown'},
    {'id': 'negative-replay-witness-omitted',
     'file': 'shift_verdict.py',
     'obligation': 'The kernel publishes the exact native counterexample for each excluded design.',
     'before': "                    witness=witness, evidence=str(path), evidence_sha256=sha(data),",
     'after': "                    witness=None, evidence=str(path), evidence_sha256=sha(data),",
     'test': 'test_shift_adoption.AdoptionTests.test_exact_counter_refutation_names_a_replayed_witness'},
    {'id': 'ignore-probe-budget-stop',
     'file': 'shift_search.py',
     'obligation': 'A verification budget stop blocks the fixed-encoder result even with a local witness.',
     'before': "    if budget_stops:\n        blocked.append('budget-stopped')",
     'after': "    if budget_stops and not dead:\n        blocked.append('budget-stopped')",
     'test': 'test_shift_adoption.AdoptionTests.test_partial_counter_stops_with_frontier_and_no_refuted_exit'},
    {'id': 'read-unmeasured-work-on-stop',
     'file': 'shift_search.py',
     'obligation': 'The fold reads shared work only when that work was measured.',
     'before': '    if not blocked:\n        if dead:\n            evaluation =',
     'after': ('    unused_shared_cost = next(iter(shared[cost_binding]))\n'
                '    if not blocked:\n'
                '        if dead:\n'
                '            evaluation ='),
     'test': 'test_shift_adoption.AdoptionTests.test_partial_counter_stops_with_frontier_and_no_refuted_exit'},
    {'id': 'fixed-plan-drops-concrete-target',
     'file': 'shift_search.py',
     'obligation': 'Fixed-encoder planning counts a pinned concrete machine target.',
     'before': ('            declared_rows(cards.bound_bindings(target_template, bindings)) if target_template else '
                'concrete_rows)'),
     'after': '            declared_rows(cards.bound_bindings(target_template, bindings)) if target_template else 0)',
     'test': 'test_shift_adoption.AdoptionTests.test_fixed_plan_counts_the_concrete_target_used_by_search'},
    {'id': 'concrete-plan-ignores-target-syntax',
     'file': 'shift_search.py',
     'obligation': 'Concrete target planning uses the target syntax from its card.',
     'before': '        concrete_rows = declared_rows(judge.parse_machine(target, snapshots[0][1]))',
     'after': ("        concrete_rows = declared_rows(judge.parse_machine({**target, 'syntax': 'symbolic'}, "
                'snapshots[0][1]))'),
     'test': 'test_shift_adoption.AdoptionTests.test_joint_plan_uses_concrete_targets_declared_syntax'},
    {'id': 'joint-cost-treats-boolean-as-integer',
     'file': 'shift_joint.py',
     'obligation': 'A Boolean cannot identify the integer binding of the measured Pareto cost.',
     'before': ('    cards.bound_bindings(source, cost)\n'
                '    refuse(canonical(cost) in judged_bindings,'),
     'after': '    refuse(cost in judged,',
     'test': 'test_shift_adoption.AdoptionTests.test_joint_cost_binding_must_be_integer_in_plan_and_search'},
    {'id': 'standalone-joint-unknown-exits-zero',
     'file': 'shift_joint.py',
     'obligation': 'The standalone joint executable returns exit 2 for Unknown.',
     'before': '        return code\n    except (ValueError, OSError, KeyError, TypeError) as error:',
     'after': ("        return 0 if result.get('status') == 'Unknown' else code\n"
                '    except (ValueError, OSError, KeyError, TypeError) as error:'),
     'test': 'test_shift_adoption.AdoptionTests.test_joint_unknown_packet_exits_two'},
    {'id': 'candidate-aggregate-loses-member-pin',
     'file': 'shift_check.py',
     'obligation': 'List evidence binds the admitted bytes of the selected member.',
     'before': ("        evidence['candidate_scope']['members'] = [\n"
                "            {'id': entry['id'], 'sha256': sha(raw)} for entry, _, raw, _, _ in admitted]"),
     'after': '        pass',
     'test': 'test_shift_adoption.AdoptionTests.test_candidate_replay_binds_selected_decoder_and_exact_bytes'},
    {'id': 'candidate-aggregate-ignores-unjudged-bytes',
     'file': 'shift_check.py',
     'obligation': 'List evidence also binds the admitted bytes of unjudged members.',
     'before': "            {'id': entry['id'], 'sha256': sha(raw)} for entry, _, raw, _, _ in admitted]",
     'after': ("            {'id': entry['id'], 'sha256': sha(raw)} for entry, _, raw, _, _ in admitted\n"
                "            if entry['id'] not in unknown]"),
     'test': 'test_shift_adoption.AdoptionTests.test_candidate_replay_also_binds_an_unevaluated_member'},
    {'id': 'unknown-card-claims-finite-coverage',
     'file': 'shift_check.py',
     'obligation': 'A stopped concrete receipt states the intended domain and coverage.',
     'before': "surjectivity' if status == 'Found' else",
     'after': "surjectivity' if status in {'Found', 'Unknown'} else",
     'test': 'test_shift_adoption.AdoptionTests.test_zero_row_unknown_receipts_claim_only_a_declared_domain'},
    {'id': 'unknown-list-claims-finite-coverage',
     'file': 'shift_check.py',
     'obligation': 'An Unknown list receipt states the declared scope without affirmative coverage.',
     'before': ("                                               if found else 'declared domain; listed candidates "
                "only')},"),
     'after': ("                                               if found or unknown else 'declared domain; listed "
                "candidates only')},"),
     'test': 'test_shift_adoption.AdoptionTests.test_zero_row_unknown_receipts_claim_only_a_declared_domain'},
    {'id': 'receipt-binds-expanded-local-path',
     'file': 'shift_check.py',
     'obligation': 'Relative endpoint references keep evidence stable when the packet moves.',
     'before': "    statement_ref = {**deepcopy(reference), 'sha256': actual}",
     'after': "    statement_ref = {**deepcopy(reference), 'path': str(path.absolute()), 'sha256': actual}",
     'test': 'test_shift_adoption.AdoptionTests.test_packet_replay_can_move_and_changed_endpoints_still_refuse'},
    {'id': 'family-list-hides-winning-binding-scope',
     'file': 'shift_family.py',
     'obligation': 'A positive family list names the bindings checked by its selected member.',
     'before': ("              'scope': kernel.finite_scope(source.parameters, snapshots) if found else 'listed candidates and bindings only; "
                "no positive claim'}"),
     'after': "              'scope': 'listed candidates and bindings only; see the candidate results'}",
     'test': 'test_shift_adoption.AdoptionTests.test_family_candidates_surface_the_winning_scope'},
    {'id': 'joint-diagnostics-truncated', 'file': 'shift_joint.py',
     'obligation': 'The named diagnostic artifact retains every distinct native report failure.',
     'before': '            for reason in reasons:',
     'after': '            for reason in reasons[:5]:',
     'test': 'test_shift_adoption.AdoptionTests.test_joint_report_keeps_every_distinct_native_diagnostic'},
    {'id': 'packing-confuses-local-x-with-source-input', 'file': 'shift_joint.py',
     'obligation': 'Branch labels are evaluated in the decoder guard’s lexical environment.',
     'before': "                and S.free_variables(t[1]) <= source_names)",
     'after': "                and S.free_variables(t[1]) <= {'x'})",
     'test': 'test_shift_adoption.AdoptionTests.test_target_bound_x_is_refused_for_branch_packing'},
    {'id': 'slot-skeleton-loop-admitted', 'file': 'shift_search.py',
     'obligation': 'The expanded slot decoder’s node count bounds its visits only for loop-free terms.',
     'before': "        refuse(operations(decoder['skeleton']) <= LOOP_FREE | {HOLE}, 'the slot skeleton must be loop-free')",
     'after': "        pass  # the piece grammar alone is loop-free",
     'test': 'test_shift_adoption.AdoptionTests.test_slot_skeleton_with_repeated_visits_is_refused'},
    {'id': 'missing-variable-indexed-before-admission', 'file': 'shift_search.py',
     'obligation': 'An incomplete variable expression causes a structured refusal at both entry points.',
     'before': "        refuse(len(term) == 2 and type(term[1]) is str, 'var needs one variable name')\n",
     'after': '',
     'test': 'test_shift_adoption.AdoptionTests.test_missing_variable_operand_refuses_both_cli_modes'},
    {'id': 'export-overwrites-card-locators', 'file': 'shift_check.py',
     'obligation': 'Export interpretation retains the card’s declared locators in a relocatable receipt.',
     'before': "    interpreted.update(id=problem['id'], statement=deepcopy(problem['statement']))\n",
     'after': '',
     'test': 'test_shift_adoption.AdoptionTests.test_relocated_relative_zal_export_replays'},
    {'id': 'standalone-joint-replay-stop-exits-one', 'file': 'shift_joint.py',
     'obligation': 'A stop at a replay-only binding exits 2, including when J has a completed fold.',
     'before': '        return code\n',
     'after': "        return 1 if result.get('status') == 'Unknown' and result.get('replays') else code\n",
     'test': 'test_shift_adoption.AdoptionTests.test_joint_replay_only_stop_exits_two'},
    {'id': 'joint-refutation-witness-omitted', 'file': 'shift_verdict.py',
     'obligation': 'The joint headline carries the kernel-replayed witness.',
     'before': "        packet['refutation'] = (self.enumeration['witnesses'][0] if packet['status'] == 'Refuted' else None)",
     'after': "        packet['refutation'] = (dict(self.enumeration['witnesses'][0], witness=None) if packet['status'] == 'Refuted' else None)",
     'test': 'test_shift_literal_verdict.LiteralVerdictTests.test_07_enum_witness_owned_until_publication'},
    {'id': 'refutation-reads-receipt-without-replaying', 'file': 'shift_family.py',
     'obligation': 'Only a fresh whole-card replay validates the claimed negative.',
     'before': ('                replay = judge.replay_path(concrete_path, evidence_path, witness_mode=None, '
                '**options,\n                                           **judge.cases_option(split))'),
     'after': "                replay = {'status': 'Refuted', 'candidate_sha256': card_digest, 'evidence_card': deepcopy(expected)}",
     'test': 'test_shift_adoption.AdoptionTests.test_joint_and_candidate_list_require_independent_replay'},
    {'id': 'refutation-accepts-receipt-at-another-binding', 'file': 'shift_family.py',
     'obligation': 'The receipt’s concrete card must be the pinned family instantiated at the named binding.',
     'before': "        concrete = files['card.json'].encode('utf-8')",
     'after': "        concrete = read_bytes(concrete_path)",
     'test': 'test_shift_adoption.AdoptionTests.test_negative_receipt_matches_the_listed_binding_and_instantiated_card'},
    {'id': 'refutation-accepts-an-unlisted-binding', 'file': 'shift_family.py',
     'obligation': 'The named binding belongs to the frozen value sets for the search.',
     'before': "        need(canonical(bindings) in self.listed, 'confirmation names an unlisted binding')\n",
     'after': '',
     'test': 'test_shift_adoption.AdoptionTests.test_negative_receipt_matches_the_listed_binding_and_instantiated_card'},
    {'id': 'probe-allowance-refusal-loses-counts', 'file': 'shift_joint.py',
     'obligation': 'Probe allowance refusal names the required and declared counts and the request field.',
     'before': ("    refuse(needed <= declared, f'probe cards exceed the card allowance: {needed} needed, {declared} declared; '\n"
                "                                'adjust card_allowance.value')"),
     'after': "    refuse(needed <= declared, 'probe cards exceed the card allowance')",
     'test': 'test_shift_adoption.AdoptionTests.test_joint_probe_allowance_refusal_names_needed_and_declared'},
    # Round 4. Each plant is applied to the production path and must fail a test assertion.
    {'id': 'list-rereads-values-between-members', 'file': 'shift_family.py',
     'obligation': 'The candidate list passes the same immutable value snapshot to each member.',
     'before': 'held_out=held_out, snapshots=snapshots, budget_work=budget_work, out=out / str(index),',
     'after': 'held_out=held_out, snapshots=tuple(value_set(file, source) for file in (development, held_out)), '
              'budget_work=budget_work, out=out / str(index),',
     'test': 'test_shift_adoption.AdoptionTests.test_family_list_uses_one_binding_set_even_during_member_delivery'},
    {'id': 'parent-misses-edited-value-source', 'file': 'shift_family.py',
     'obligation': 'A changed source value file prevents parent publication.',
     'before': "            need(read_bytes(source) == snapshots[role].raw, 'frozen value set changed during checking: ' + str(path))",
     'after': '            pass',
     'test': 'test_shift_adoption.AdoptionTests.test_family_list_uses_one_binding_set_even_during_member_delivery'},
    {'id': 'aliased-value-roles-read-twice', 'file': 'shift_family.py',
     'obligation': 'Identical held-out and replay-held-out locators share the admitted read.',
     'before': '        if resolved not in by_path:',
     'after': '        if True:',
     'test': 'test_shift_adoption.AdoptionTests.test_search_plans_read_an_aliased_value_file_once'},
    {'id': 'child-identity-omits-family-sha', 'file': 'shift_family.py',
     'obligation': 'Every child result matches the exact family selected by its parent.',
     'before': "        need(result['family']['sha256'] == family_sha, 'a judge packet checked another family: ' + str(path))",
     'after': '',
     'test': 'test_shift_adoption.AdoptionTests.test_positive_child_must_check_the_selected_family_on_all_routes'},
    {'id': 'only-first-excluded-member-confirmed', 'file': 'shift_family.py',
     'obligation': 'A list negative must confirm every excluded member, including the last.',
     'before': 'for reply, (_, candidate_path, candidate_raw, _) in zip(replies, prepared):',
     'after': 'for reply, (_, candidate_path, candidate_raw, _) in zip(replies[:1], prepared):',
     'test': 'test_shift_adoption.AdoptionTests.test_late_list_confirmation_is_required'},
    {'id': 'confirmation-ignores-caller-cap', 'file': 'shift_family.py',
     'obligation': 'A negative replay must never use more than the declared replay work allowance.',
     'before': '        cap = min(self.budget_work, recorded)',
     'after': '        cap = recorded',
     'test': 'test_shift_adoption.AdoptionTests.test_negative_confirmations_obey_replay_allowance'},
    {'id': 'tighter-replay-cap-not-reported', 'file': 'shift_family.py',
     'obligation': 'A valid replay under a lower cap agrees on everything but the allowance field.',
     'before': "        coverage['budget_work'] = cap",
     'after': '        pass',
     'test': 'test_shift_adoption.AdoptionTests.test_negative_receipt_matches_the_listed_binding_and_instantiated_card'},
    {'id': 'fixed-base-skips-expression-admission', 'file': 'shift_search.py',
     'obligation': 'Fixed planning and execution must compile a base encoder before sizing or output.',
     'before': "    admit_base_programs(document, parameters, base_path.parent)\n",
     'after': '',
     'test': 'test_shift_adoption.AdoptionTests.test_malformed_base_skeleton_and_menu_refuse_before_plan_or_search'},
    {'id': 'joint-base-skips-expression-admission', 'file': 'shift_joint.py',
     'obligation': 'Joint planning and execution must compile a base encoder before sizing or output.',
     'before': "    S.admit_base_programs(document, parameter_bounds, base_path.parent)\n",
     'after': '',
     'test': 'test_shift_adoption.AdoptionTests.test_malformed_base_skeleton_and_menu_refuse_before_plan_or_search'},
    {'id': 'fixed-skeleton-skips-expression-admission', 'file': 'shift_search.py',
     'obligation': 'An ordinary expression outside the fixed dispatch must compile before output.',
     'before': "    compile_term(plain, parameters, {'x', 'z'})\n",
     'after': '',
     'test': 'test_shift_adoption.AdoptionTests.test_malformed_base_skeleton_and_menu_refuse_before_plan_or_search'},
    {'id': 'joint-skeleton-skips-expression-admission', 'file': 'shift_joint.py',
     'obligation': 'The joint decoder skeleton must compile before computing a plan.',
     'before': '    S.compile_term(plain, parameters, allowed)\n',
     'after': '',
     'test': 'test_shift_adoption.AdoptionTests.test_malformed_base_skeleton_and_menu_refuse_before_plan_or_search'},
    {'id': 'fixed-menu-skips-expression-admission', 'file': 'shift_search.py',
     'obligation': 'Every fixed grammar entry must compile before its node count is used.',
     'before': '            compile_term(substitute(term, constants), parameters, allowed)\n',
     'after': '',
     'test': 'test_shift_adoption.AdoptionTests.test_malformed_base_skeleton_and_menu_refuse_before_plan_or_search'},
    {'id': 'joint-menu-skips-expression-admission', 'file': 'shift_joint.py',
     'obligation': 'Every joint menu entry must compile before its node count is used.',
     'before': "            for scope in scopes:\n                S.compile_term(entry['expression'], parameters, allowed | scope)\n",
     'after': '',
     'test': 'test_shift_adoption.AdoptionTests.test_malformed_base_skeleton_and_menu_refuse_before_plan_or_search'},
    {'id': 'packed-dispatch-admitted-without-binding-parameters', 'file': 'shift_joint.py',
     'obligation': 'A source dispatch may read declared family parameters.',
     'before': '    shift_cases.admit(shift_family.bind_case_split(split, bindings))',
     'after': '    shift_cases.admit(split)',
     'test': 'test_shift_adoption.AdoptionTests.test_parameter_bound_source_dispatch_retains_probe_savings'},
    {
        'id': 'concrete-child-digest-ignored',
        'file': 'shift_verdict.py',
        'obligation': 'The native verdict identifies the instantiated card.',
        'before': "result['candidate_sha256'] == expected and evidence",
        'after': 'evidence',
        'test': 'test_shift_adoption.AdoptionTests.test_direct_family_refuses_displaced_concrete_delivery',
    },
    {
        'id': 'concrete-receipt-digest-ignored',
        'file': 'shift_verdict.py',
        'obligation': 'The evidence identifies the same concrete card as the verdict.',
        'before': "and evidence['evidence']['membership']['candidate_sha256'] == expected,",
        'after': 'and True,',
        'test': 'test_shift_adoption.AdoptionTests.test_direct_family_refuses_displaced_concrete_delivery',
    },
    {
        'id': 'family-public-snapshot-override',
        'file': 'shift_family.py',
        'obligation': 'The direct family API admits its own value files.',
        'before': 'witness_mode=None, witness_seed=None, witnesses=None, case_split=None):\n    return _check_path(path, development=development',
        'after': 'witness_mode=None, witness_seed=None, witnesses=None, case_split=None, _values=None):\n    return _check_path(path, _values=_values, development=development',
        'test': 'test_shift_adoption.AdoptionTests.test_direct_family_cannot_override_value_sources',
    },
    {
        'id': 'borrow-checked-child',
        'file': 'shift_family.py',
        'obligation': 'Later deliveries cannot change the status of an admitted member.',
        'before': '    result = deepcopy(result)\n',
        'after': '',
        'test': 'test_shift_adoption.AdoptionTests.test_list_owns_a_delivered_member_before_checking_the_next',
    },
    {
        'id': 'fixed-publish-edited-values',
        'file': 'shift_search.py',
        'obligation': 'Staged values named by a completed search match the frozen bytes.',
        'before': '    shift_family.check_value_sources(files, snapshots)\n',
        'after': '',
        'test': 'test_shift_adoption.AdoptionTests.test_staged_values_are_bound_at_search_publication',
    },
    {
        'id': 'joint-publish-edited-values',
        'file': 'shift_joint.py',
        'obligation': 'Staged values named by a completed search match the frozen bytes.',
        'before': '    shift_family.check_value_sources(files, snapshots)\n',
        'after': '',
        'test': 'test_shift_adoption.AdoptionTests.test_staged_values_are_bound_at_search_publication',
    },
    {
        'id': 'base-predicate-not-compiled',
        'file': 'shift_search.py',
        'obligation': 'Both template endpoint predicates compile before planning or output.',
        'before': "            cards.accepting(endpoint, parameters if endpoint['kind'] == cards.TEMPLATE_KIND else {})",
        'after': '            pass',
        'test': 'test_shift_adoption.AdoptionTests.test_malformed_base_endpoint_predicates_refuse_in_both_modes',
    },
    {
        'id': 'confirmation-wrong-family-before-stop',
        'file': 'shift_family.py',
        'obligation': 'Even a stopped confirmation is bound to the expected family.',
        'before': "        need(sha(raw) == family_sha, 'confirmation names another family')\n",
        'after': '',
        'test': 'test_shift_adoption.AdoptionTests.test_confirmation_identity_precedes_the_work_stop',
    },
    {
        'id': 'confirmation-wrong-receipt-before-stop',
        'file': 'shift_family.py',
        'obligation': 'A budget stop cannot conceal a different receipt.',
        'before': "        need(expected['evidence']['membership']['candidate_sha256'] == card_digest,\n             'confirmation receipt names another concrete card')\n",
        'after': '',
        'test': 'test_shift_adoption.AdoptionTests.test_confirmation_identity_precedes_the_work_stop',
    },
    {
        'id': 'late-replay-mismatch-yields-verdict',
        'file': 'shift_family.py',
        'obligation': 'A displaced receipt refuses the invocation.',
        'before': '        except OSError:\n            self.unmeasured',
        'after': '        except (ValueError, OSError):\n            self.unmeasured',
        'test': 'test_shift_adoption.AdoptionTests.test_late_list_confirmation_is_required',
    },
    {'id': 'confirmation-ignores-native-card', 'file': 'shift_family.py',
     'obligation': 'The confirmation verifies the native result and receipt against the same instance.',
     'before': '        evidence = kernel.concrete_evidence(replay, card_digest)',
     'after': "        evidence = replay['evidence_card']",
     'test': 'test_shift_adoption.AdoptionTests.test_confirmation_identity_precedes_the_work_stop'},
    {'id': 'fixed-publishes-displaced-card', 'file': 'shift_search.py',
     'obligation': 'The emitted family bytes match the pinned probe and selected replay families.',
     'before': '    shift_family.check_family_sources(published)', 'after': '',
     'test': 'test_shift_adoption.AdoptionTests.test_search_revalidates_delivered_family_artifacts'},
    {'id': 'joint-publishes-displaced-card', 'file': 'shift_joint.py',
     'obligation': 'Both joint routes check delivered probe and replay files before publication.',
     'before': '    shift_family.check_family_sources(published)', 'after': '',
     'test': 'test_shift_adoption.AdoptionTests.test_search_revalidates_delivered_family_artifacts'},
    {'id': 'capped-confirmation-hides-witness-mode', 'file': 'shift_family.py',
     'obligation': 'Every native confirmation explicitly names its resolved witness mode.',
     'before': ("                mode = policy.pop('witness_mode')\n"
                "                replay = judge.check_path(concrete_path, witness_mode=mode, **options, **policy)"),
     'after': '                replay = judge.check_path(concrete_path, **options, **policy)',
     'test': 'test_shift_default.InternalCallerTests.test_every_production_caller_names_its_mode'},
    {'id': 'overlap-hides-missing-replay-values', 'file': 'shift_search.py',
     'obligation': 'An incomplete replay set reports the missing judged bindings at admission.',
     'before': '    missing = [b for b in held if b not in replay_held]',
     'after': ("    refuse(not set(development).intersection(replay_held), 'parameter bindings overlap')\n"
               "    missing = [b for b in held if b not in replay_held]"),
     'test': 'test_shift_joint.SchemaTests.test_requests_that_cannot_be_searched_exactly_are_refused_before_any_judge_call'},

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
    sources = [ZAL / 'test_shift_cases.py', ZAL / 'test_shift_search.py', ZAL / 'test_shift_search_round2.py',
               ZAL / 'test_shift_search_soundness.py', ZAL / 'test_shift_joint.py',
               ZAL / 'test_shift_reason_drivers.py', ZAL / 'test_json_numbers.py', ZAL / 'test_shift_adoption.py', ZAL / 'test_shift_verdict.py',
               Path(__file__), Path(sys.argv[0]).resolve()]
    sources += sorted({ZAL / (row['test'].split('.')[0] + '.py') for row in DEFECTS} - set(sources))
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
        require(restored and path.read_bytes() == original, 'production restoration mismatch: ' + row['id'])
    require(all((ZAL / name).read_bytes() == raw for name, raw in originals.items()), 'production restoration mismatch')
    missed = [r['id'] for r in records if not (r['normal_test_exit'] == r['restored_test_exit'] == 0 and r['caught'])]
    require(not missed, 'defect controls failed: ' + ', '.join(missed))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
