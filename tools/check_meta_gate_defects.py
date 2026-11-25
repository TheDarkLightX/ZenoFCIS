#!/usr/bin/env python3
"""Plant, catch and byte-for-byte restore defects in the production meta-move gate, offline.

Quality assurance on our own tool, in the style of tools/check_shift_reason_defects.py. Each
defect is a targeted edit to the gate, its scored provider or its registry under
integrations/zal. The mutated file must still compile
(otherwise the row is DID NOT BUILD, which is not a catch), and the named test of
integrations/zal/test_meta_gate.py must fail on it. The file is restored and compared byte for byte
after every defect, and the whole test file must pass on the restored source.
"""
import argparse
import hashlib
import json
from pathlib import Path
import py_compile
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
ZAL = ROOT / 'integrations/zal'
GATE = ZAL / 'meta_gate.py'
DIFFERENTIAL = 'test_meta_gate.Differential.test_every_move_gets_the_lean_verdict'
A1 = 'test_meta_gate.CarelessDeclarations.test_a1_a_free_form_declaration_is_refused'
A2 = 'test_meta_gate.CarelessDeclarations.test_a2_a_sliced_count_is_unchecked_evidence'
A3 = 'test_meta_gate.CarelessDeclarations.test_a3_the_scope_relation_is_computed_from_two_scope_objects'
NM_SCOPE = ('test_meta_gate.CarelessDeclarations.'
            'test_a_caller_cannot_reuse_a_hard_record_by_supplying_its_scope_twice')
OWNER = 'test_meta_gate.OwnerDecisions.'
PLAIN_TRANSPORT = ("    if transport == ONE_TO_ONE_KEEPS_SCORES:\n"
                   "        return question in ('one-optimum', 'all-ties', 'count', 'bound')\n")
SCORED = 'test_meta_gate.RegisteredScoredTransport.'
REGISTRY_CHECK = 'test_meta_gate.Registry.test_scored_declarations_require_the_registered_encoding'
PIN_TEST = SCORED + 'test_returned_consistency_pin_can_be_used_again'
PROVENANCE_TEST = SCORED + 'test_exact_endpoint_admissions_are_checked_on_both_sides'
ENCODING_TEST = SCORED + 'test_altered_target_definition_bytes_are_refused'
MISMATCH_TEST = SCORED + 'test_d1_checks_nonminima_and_reports_score_mismatch'
ANSWER_TEST = SCORED + 'test_registered_decoder_supplies_the_licensed_answer'
ROUND7 = 'test_meta_gate.ScoredCoverage.'
ROUND9 = 'test_meta_gate.Round9.'
ROUND13 = 'test_meta_gate.Round13.'
ROUND14 = 'test_meta_gate.Round14.'
VERDICT_BINDING_TEST = ROUND9 + 'test_unscored_verdict_must_bind_the_request'
SCOPE_JSON_TEST = ROUND9 + 'test_unscored_scope_requires_string_keys_and_finite_numbers'
SCOPE_INTEGER_TEST = ROUND9 + 'test_unscored_scope_numbers_are_interoperable_integers'
SCOPE_SCALARS = "    if type(value) in (bool, type(None)):\n"
# The first-condition shortcut deliberately discards every other selected model.
FIRST_CONDITION_ONLY = 1
# Reproduce the review's fold that first changes frames of this size.
REVIEW_DROP_ROW_MINIMUM = 4
COVERAGE = ("    if (type(source.accepted_count) is not int or len(decoded) != source.accepted_count or\n"
            "            len({w for w, _ in decoded}) != len(decoded)):\n"
            "        raise ScoreRefused('score-coverage-mismatch')\n")
SCORE_LOOP = '    for witness, score in target_scores(budgets, rows, family):\n'
PIN_FIELDS = {
    'family': 'family', 'encoding': 'encoding',
    'licensing_statement_sha256': 'ENCODINGS[encoding].licensing_statement_sha256',
    'licensing_declaration_sha256': 'ENCODINGS[encoding].licensing_declaration_sha256',
    'source_sha256': 'definition_sha256(case.source.definition)',
    'target_sha256': 'definition_sha256(case.target.definition)',
    'source_producer': 'case.source.producer', 'target_producer': 'case.target.producer',
}
DEFECTS = (
    {'id': 'weak-certificate-admitted-for-every-question',
     'before': "    if certificate == 'weak':\n        return False\n",
     'after': "    if certificate == 'weak':\n        return True\n", 'test': DIFFERENTIAL},
    {'id': 'set-level-strict-admitted-for-count-order-and-identity',
     'before': "    return shape == 'literal-filter'\n", 'after': "    return True\n", 'test': DIFFERENTIAL},
    {'id': 'full-enumeration-treated-as-exact-replay',
     'before': "    if question == 'all-ties' or certificate == 'exact-replay':\n",
     'after': "    if question == 'all-ties' or certificate in ('exact-replay', 'full-enumeration'):\n",
     'test': DIFFERENTIAL},
    {'id': 'bound-upgraded-to-exact',
     'before': "    return evidence == claim and (evidence == 'exact' or bridge)\n",
     'after': "    return claim == 'exact' or (evidence == claim and bridge)\n", 'test': DIFFERENTIAL},
    {'id': 'zero-gap-label-rule-also-upgrades-bounded-to-exact',
     'before': "    if evidence == 'exact' and claim == 'bounded':\n",
     'after': "    if (evidence, claim) in (('exact', 'bounded'), ('bounded', 'exact')):\n",
     'test': OWNER + 'test_exact_can_claim_a_bound_and_labels_cannot_upgrade'},
    {'id': 'non-exact-label-carried-without-a-bridge',
     'before': "    return evidence == claim and (evidence == 'exact' or bridge)\n",
     'after': "    return evidence == claim\n", 'test': DIFFERENTIAL},
    {'id': 'changed-scope-admitted', 'before': "    return scope != 'changed'\n", 'after': "    return True\n",
     'test': DIFFERENTIAL},
    {'id': 'absence-carried-through-a-one-way-transport',
     'before': "        return not (polarity == 'negative' and transport == 'one-way')\n",
     'after': "        return True\n", 'test': DIFFERENTIAL},
    # Each defect re-opens a route that has no score check.
    {'id': 'count-carried-through-a-one-to-one-transport',
     'before': PLAIN_TRANSPORT + "    return False\n",
     'after': PLAIN_TRANSPORT + "    return question == 'count' and transport == 'one-to-one'\n",
     'test': 'test_meta_gate.KindTable.test_no_transport_carries_a_count_of_minimizing_occurrences'},
    {'id': 'count-carried-through-any-transport',
     'before': PLAIN_TRANSPORT + "    return False\n",
     'after': PLAIN_TRANSPORT + "    return question == 'count'\n", 'test': DIFFERENTIAL},
    {'id': 'every-question-carried-through-a-one-to-one-transport',
     'before': PLAIN_TRANSPORT + "    return False\n",
     'after': PLAIN_TRANSPORT + "    return transport == 'one-to-one'\n",
     'test': 'test_meta_gate.KindTable.test_a_transport_serves_existence_only'},
    {'id': 'registry-declares-keeps-scores-without-encoding', 'file': 'meta_gate_registry.py',
     'before': "    if scored != (encoding is not None):\n",
     'after': "    if scored and encoding is None:\n        encoding = REFLECTED_INTEGER\n"
              "    if scored != (encoding is not None):\n",
     'test': REGISTRY_CHECK},
    {'id': 'registry-accepts-an-unregistered-encoding', 'file': 'meta_gate_registry.py',
     'before': "    registered = ENCODINGS.get(encoding) if type(encoding) is str else None\n",
     'after': "    registered = next(iter(ENCODINGS.values())) if encoding is not None else None\n",
     'test': REGISTRY_CHECK},
    {'id': 'runtime-trusts-a-missing-encoding',
     'before': "    encoding_name = entry.get('encoding')\n",
     'after': "    encoding_name = entry.get('encoding')\n"
              "    if encoding_name not in ENCODINGS:\n        encoding_name = next(iter(ENCODINGS))\n",
     'test': SCORED + 'test_unregistered_runtime_encoding_is_refused'},
    {'id': 'runtime-decode-check-ignores-score-mismatches',
     'before': "type(source_score) is not int or source_score != score",
     'after': "type(source_score) is not int",
     'test': MISMATCH_TEST},
    {'id': 'runtime-admits-a-score-check-after-pruning-to-target-minima',
     'before': SCORE_LOOP,
     'after': "    accepted = target_scores(budgets, rows, family)\n"
              "    for witness, score in accepted:\n"
              "        if score != min(value for _, value in accepted):\n"
              "            continue\n",
     'test': MISMATCH_TEST},
    {'id': 'runtime-omits-the-bijection-cardinality-check',
     'before': COVERAGE, 'after': '',
     'test': ROUND7 + 'test_full_target_is_checked_before_a_pruned_target_can_be_used'},
    {'id': 'runtime-skips-reverse-coverage-when-source-count-is-missing',
     'before': COVERAGE,
     'after': COVERAGE.replace('    if (', '    if source.accepted_count is not None and ('),
     'test': ROUND7 + 'test_source_count_must_be_an_integer_for_reverse_coverage'},
    {'id': 'runtime-two-way-check-allows-shorter-targets',
     'before': 'len(decoded) != source.accepted_count', 'after': 'len(decoded) > source.accepted_count',
     'test': ROUND7 + 'test_two_way_bound_requires_reverse_score_coverage'},
    {'id': 'runtime-omits-distinctness-of-decoded-target-witnesses',
     'before': COVERAGE,
     'after': COVERAGE.replace(' or\n            len({w for w, _ in decoded}) != len(decoded)', ''),
     'test': ROUND7 + 'test_equal_cardinality_does_not_license_repeated_decoded_witnesses'},
    {'id': 'runtime-drops-the-last-row-of-a-review-sized-target',
     'before': '        rows = tuple(rows)\n',
     'after': ('        rows = tuple(rows)\n'
               f'        if len(rows) >= {REVIEW_DROP_ROW_MINIMUM}:\n'
               '            rows = rows[:-1]\n'),
     'test': ROUND7 + 'test_target_family_filter_commutes_with_reflection'},
    {'id': 'runtime-uses-identity-instead-of-the-registered-decoder',
     'before': "        original = encoding.decode(witness)\n",
     'after': "        original = witness\n",
     'test': ANSWER_TEST},
    {'id': 'runtime-maps-may-leave-the-accepted-family',
     'before': "            source_score = source.read(original)\n",
     'after': "            source_score = source.read(original)\n"
              "            if source_score is None:\n                source_score = score\n",
     'test': SCORED + 'test_decoding_to_a_rejected_candidate_has_its_own_rule'},
    {'id': 'runtime-accepts-an-independent-target-definition',
     'before': "    if case.target.definition != encoding.target_definition(case.source.definition):\n",
     'after': "    if False:\n",
     'test': ENCODING_TEST},
    {'id': 'runtime-omits-distinctness-of-accepted-target-witnesses', 'file': 'meta_gate_scores.py',
     'before': "    if len({witness for witness, _ in accepted}) != len(accepted):\n",
     'after': "    if False:\n",
     'test': SCORED + 'test_duplicate_accepted_witnesses_refuse_both_scored_declarations'},
    {'id': 'runtime-admits-bare-score-context',
     'before': "    if type(case) is not ScoredCase or not all(_valid_endpoint(endpoint) for endpoint in case):\n",
     'after': "    if type(case) is tuple:\n        return MappingProxyType({}), None\n"
              "    if type(case) is not ScoredCase or not all(_valid_endpoint(endpoint) for endpoint in case):\n",
     'test': SCORED + 'test_legacy_tuple_contexts_are_refused_for_all_scored_questions'},
    {'id': 'runtime-looks-up-producers-in-the-callers-registry',
     'before': "    producer = lookup(endpoint.producer)\n",
     'after': "    from meta_gate_registry import SCORE_PRODUCERS as producers\n"
              "    producer = producers.get(endpoint.producer)\n",
     'test': SCORED + 'test_production_cannot_use_an_unregistered_producer'},
    {'id': 'runtime-accepts-non-exact-producer-evidence',
     'before': "type(admission) is not ScoreAdmission or admission.evidence != 'exact' or",
     'after': "type(admission) is not ScoreAdmission or",
     'test': PROVENANCE_TEST},
    {'id': 'runtime-accepts-non-enumerating-producer-certificate',
     'before': "            admission.certificate not in ('full-enumeration', 'exact-replay') or\n",
     'after': "", 'test': PROVENANCE_TEST},
    {'id': 'runtime-accepts-a-producer-admission-for-another-family',
     'before': "admission.family != family or admission.recorded_scope",
     'after': "admission.recorded_scope", 'test': PROVENANCE_TEST},
    {'id': 'runtime-accepts-a-producer-admission-for-another-definition',
     'before': "or admission.recorded_scope != definition_sha256(endpoint.definition)",
     'after': "", 'test': PROVENANCE_TEST},
    {'id': 'runtime-admits-a-scored-case-without-checking-its-pin',
     'before': "    if scope_relation(recorded_scope, binding) != 'same':\n",
     'after': "    if False:\n", 'test': PIN_TEST},
    {'id': 'runtime-requires-a-mutable-pin',
     'before': "    if not isinstance(scope, Mapping):\n",
     'after': "    if type(scope) is not dict:\n",
     'test': PIN_TEST},
    {'id': 'runtime-answers-with-target-witnesses',
     'before': "        decoded.append((original, score))\n",
     'after': "        decoded.append((witness, score))\n",
     'test': ANSWER_TEST},
    {'id': 'runtime-returns-an-empty-zero-gap-bound',
     'before': "        if zero_gap_bound:\n            raise ScoreRefused('score-answer-missing')\n",
     'after': "", 'test': ANSWER_TEST},
    {'id': 'unchecked-evidence-passes',
     'before': "    if move['evidence'] == 'unchecked':\n", 'after': "    if False:\n", 'test': DIFFERENTIAL},
    {'id': 'bound-accepted-as-an-answer',
     'before': "    if not (move['claim'] == 'exact' or move['question'] == 'bound') or (\n"
               "            move['claim'] == 'estimated' and move['transport'] in SCORED_TRANSPORTS):\n",
     'after': "    if False:\n", 'test': DIFFERENTIAL},
    {'id': 'rules-reordered-scope-before-label',
     'before': "    if not label_carries(move['evidence'], move['claim'], move['bridge']):\n"
               "        return 'label-refused'\n"
               "    if not scope_carries(move['scope']):\n        return 'scope-changed'\n",
     'after': "    if not scope_carries(move['scope']):\n        return 'scope-changed'\n"
              "    if not label_carries(move['evidence'], move['claim'], move['bridge']):\n"
              "        return 'label-refused'\n",
     'test': DIFFERENTIAL},
    {'id': 'vocabulary-check-dropped',
     'before': "        if not any(type(move[field]) is type(word) and move[field] == word for word in words):\n",
     'after': "        if False:\n",
     'test': 'test_meta_gate.Malformed.test_a_word_outside_the_vocabulary_is_refused'},
    {'id': 'integer-passes-as-the-bridge-flag',
     'before': "        if not any(type(move[field]) is type(word) and move[field] == word for word in words):\n",
     'after': "        if not any(move[field] == word for word in words):\n",
     'test': 'test_meta_gate.Malformed.test_an_integer_does_not_pass_as_the_bridge_flag'},
    {'id': 'extra-field-ignored',
     'before': "    if type(move) is not dict or set(move) != set(FIELDS):\n",
     'after': "    if type(move) is not dict or not set(FIELDS) <= set(move):\n",
     'test': 'test_meta_gate.Malformed.test_a_missing_an_extra_or_an_unknown_field_is_refused'},
    {'id': 'require-returns-a-refused-move',
     'before': "    if verdict != ADMITTED:\n        raise MetaMoveRefused(verdict, checker, question)\n",
     'after': "    if False:\n        raise MetaMoveRefused(verdict, checker, question)\n",
     'test': 'test_meta_gate.Require.test_one_re_checked_witness_serves_existence_and_not_a_count'},
    {'id': 'free-form-declaration-decided-by-the-table',
     'before': "    return MALFORMED if kind_verdict(move) == MALFORMED else 'unregistered-declaration'\n",
     'after': "    return kind_verdict(move)\n", 'test': A1},
    {'id': 'scope-relation-always-same',
     'before': "    return 'same' if current is not None and recorded == current else 'changed'\n",
     'after': "    return 'same'\n", 'test': A3},
    {'id': 'scope-objects-not-required',
     'before': "        if recorded_scope is None or current_scope is None:\n",
     'after': "        if False:\n", 'test': A3},
    {'id': 'scope-words-compared-as-scope-objects',
     'before': "    if not isinstance(scope, Mapping):\n",
     'after': "    if False:\n", 'test': A3},
    {'id': 'family-chosen-by-the-caller',
     'before': "    if type(family) is not str or family not in families:\n",
     'after': "    if type(family) is not str:\n",
     'test': 'test_meta_gate.Require.test_the_family_is_fixed_by_the_checker'},
    {'id': 'registry-says-a-sliced-table-is-exact', 'file': 'meta_gate_registry.py',
     'before': "        'is trusted code. Counts, tallies, digests and absences read from the table are Unchecked.',\n"
               "        EVERYONE, 'weak', 'set-level', evidence='unchecked', transport='one-way'),\n",
     'after': "        'is trusted code. Counts, tallies, digests and absences read from the table are Unchecked.',\n"
              "        EVERYONE, 'weak', 'set-level', transport='one-way'),\n", 'test': A2},
    {'id': 'registry-says-a-sliced-digest-is-exact', 'file': 'meta_gate_registry.py',
     'before': "        'their canonical order and encoding.',\n"
               "        EVERYONE, 'weak', 'set-level', evidence='unchecked', transport='one-way'),\n",
     'after': "        'their canonical order and encoding.',\n"
              "        EVERYONE, 'weak', 'set-level', transport='one-way'),\n",
     'test': OWNER + 'test_slice_registry_only_trusts_the_full_frame_replayed_witness'},
    {'id': 'registry-says-a-hard-record-is-an-exact-replay', 'file': 'meta_gate_registry.py',
     'before': "        EVERYONE, 'weak', 'set-level', scope='compare', scope_function=hard_record_scope,\n",
     'after': "        EVERYONE, 'exact-replay', 'set-level', scope='compare', scope_function=hard_record_scope,\n",
     'test': 'test_meta_gate.Registry.test_exact_replay_is_registered_only_for_lists_that_are_reproduced'},
    {'id': 'registry-says-a-rule-restriction-is-an-exact-replay', 'file': 'meta_gate_registry.py',
     'before': "        '(MetaCommon.restrict_unfold_optimal).',\n        MODELS, 'strict', 'literal-filter',",
     'after': "        '(MetaCommon.restrict_unfold_optimal).',\n        MODELS, 'exact-replay', 'literal-filter',",
     'test': 'test_meta_gate.Registry.test_a_rule_restriction_is_strict_with_a_literal_filter_over_its_family'},
    {'id': 'registry-says-a-hard-record-needs-no-scope-comparison', 'file': 'meta_gate_registry.py',
     'before': "        EVERYONE, 'weak', 'set-level', scope='compare', scope_function=hard_record_scope,\n",
     'after': "        EVERYONE, 'weak', 'set-level',\n", 'test': NM_SCOPE},
    {'id': 'caller-scope-used-in-place-of-the-registered-function',
     'before': "        if scope_function is not None:\n",
     'after': "        if scope_function is not None and current_scope is None:\n",
     'test': NM_SCOPE},
    # Fix round 1, successor: the entries lane A proposed or asked to change.
    {'id': 'registry-says-kept-masks-need-no-chart-comparison', 'file': 'meta_gate_registry.py',
     'before': "        'compares the chart recorded with the masks with the chart asked about.',\n"
               "        MODELS, 'strict', 'literal-filter', scope='compare',",
     'after': "        'compares the chart recorded with the masks with the chart asked about.',\n"
              "        MODELS, 'strict', 'literal-filter',",
     'test': 'test_meta_gate.Registry.test_a_count_from_kept_masks_or_optima_needs_the_chart_they_were_kept_for'},
    {'id': 'registry-says-a-feature-set-replay-is-a-literal-filter', 'file': 'meta_gate_registry.py',
     'before': "        'stated size, compared as sets: their order is not checked.',\n"
               "        EVERYONE, 'strict', 'set-level',",
     'after': "        'stated size, compared as sets: their order is not checked.',\n"
              "        EVERYONE, 'strict', 'literal-filter',",
     'test': 'test_meta_gate.Registry.test_a_feature_set_replay_does_not_check_the_order_of_the_sets'},
    {'id': 'registry-registers-verify-without-the-selection-check', 'file': 'meta_gate_registry.py',
     'before': "    'zeno-adp:Common::verify_for': entry(\n",
     'after': "    'zeno-adp:Common::verify': entry(\n",
     'test': 'test_meta_gate.Registry.test_a_certificate_answers_a_selection_or_budget_only_through_verify_for'},
    {'id': 'runtime-checks-only-the-first-condition', 'file': 'meta_gate_scores.py',
     'before': 'zip(costs, minima, budgets)',
     'after': f'zip(costs[:{FIRST_CONDITION_ONLY}], minima, budgets)',
     'test': ROUND9 + 'test_optimal_in_every_model_checks_both_selected_models'},
    {'id': 'runtime-admits-an-unscored-declaration-without-a-verdict',
     'before': "    else:\n"
               "        candidate_sha256 = current_scope['candidate_sha256'] if checker == HARD_RECORD else None\n"
               "        admission.update(_require_unscored(unscored_lookup, admission, canonical_scope, answer,\n"
               "                                           checker_receipt, zero_gap_bound, candidate_sha256))\n",
     'after': '',
     'test': ROUND9 + 'test_unscored_declaration_without_a_verdict_is_refused'},
    {'id': 'runtime-ignores-the-unscored-verdict-status',
     'before': "if type(verdict) is not CheckerVerdict or type(verdict.status) is not str or verdict.status != 'accepted':",
     'after': "if type(verdict) is not CheckerVerdict:",
     'test': VERDICT_BINDING_TEST},
    {'id': 'runtime-ignores-the-unscored-verdict-scope',
     'before': '        got = getattr(verdict, field)\n',
     'after': "        got = want if field == 'scope' else getattr(verdict, field)\n",
     'test': VERDICT_BINDING_TEST},
    {'id': 'runtime-merges-the-scope-and-answer-verdict-rules',
     'before': "            raise MetaMoveRefused(f'checker-verdict-mismatch:{field}', checker, question)\n",
     'after': "            rule_field = 'answer' if field == 'scope' else field\n"
              "            raise MetaMoveRefused(f'checker-verdict-mismatch:{rule_field}', checker, question)\n",
     'test': VERDICT_BINDING_TEST},
    {'id': 'runtime-skips-the-unscored-verifier-import-guard',
     'before': 'if not _is_frozen_empty_lookup(_FROZEN_UNSCORED_VERIFIERS, _unscored_verifier):\n',
     'after': 'if False:\n',
     'test': ROUND9 + 'test_unscored_lookup_import_guard_runs_under_optimization'},
    {'id': 'scope-json-coerces-non-string-keys',
     'before': "            if type(key) is not str:\n                raise TypeError('scope keys must be strings')\n",
     'after': '',
     # Leave scalar validation on string keys while passing numeric keys to JSON.
     'additional_edit': ("            result[_scope_string(key)] = _scope_json_value(field)\n",
                         "            result[_scope_string(key) if type(key) is str else key] = _scope_json_value(field)\n"),
     'test': SCOPE_JSON_TEST},
    {'id': 'scope-json-accepts-nonfinite-numbers',
     # Both checks now need to regress to admit nonfinite JSON tokens.
     'before': 'ensure_ascii=True, allow_nan=False)',
     'after': 'ensure_ascii=True, allow_nan=True)',
     'additional_edit': (SCOPE_SCALARS, "    if type(value) in (float, bool, type(None)):\n"),
     'test': SCOPE_JSON_TEST},
    {'id': 'scope-json-accepts-finite-floats',
     'before': SCOPE_SCALARS, 'after': "    if type(value) in (float, bool, type(None)):\n",
     'test': SCOPE_INTEGER_TEST},
    {'id': 'scope-json-accepts-integers-outside-the-interoperable-range',
     'before': "        if -MAX_SCOPE_INTEGER <= value <= MAX_SCOPE_INTEGER:\n            return value\n"
               "        raise ValueError('scope integer is outside the interoperable range')\n",
     'after': "        return value\n", 'test': SCOPE_INTEGER_TEST},
    {'id': 'scope-json-refuses-the-interoperable-upper-endpoint',
     'before': 'if -MAX_SCOPE_INTEGER <= value <= MAX_SCOPE_INTEGER:',
     'after': 'if -MAX_SCOPE_INTEGER <= value < MAX_SCOPE_INTEGER:',
     'test': SCOPE_INTEGER_TEST},
    {'id': 'scope-json-accepts-surrogate-code-points',
     'before': "    value.encode('utf-8')\n",
     'after': '',
     'test': ROUND9 + 'test_unscored_scope_requires_unicode_scalar_values'},
    {'id': 'runtime-admits-an-unscored-zero-gap-without-an-attained-optimum',
     'before': '        if type(verdict.optimum_score) is not int:\n'
               "            raise MetaMoveRefused('checker-optimum-required', checker, question)\n",
     'after': '',
     'test': ROUND9 + 'test_zero_gap_bound_requires_an_attained_exact_optimum'},
    {'id': 'hard-record-scope-omits-the-encoder', 'file': 'meta_gate_registry.py',
     'before': "            'encoder_id': digest(document['encoder']),\n",
     'after': '',
     'test': ROUND13 + 'test_hard_record_scope_covers_encoder_and_target_relation'},
    {'id': 'hard-record-scope-omits-the-target-relation', 'file': 'meta_gate_registry.py',
     'before': "            'target_relation_sha256': definition_sha256(target_relation),\n",
     'after': '',
     'test': ROUND13 + 'test_hard_record_scope_covers_encoder_and_target_relation'},
    {'id': 'runtime-ignores-the-checked-hard-record-candidate',
     'before': "    if checker == HARD_RECORD:\n        expected['candidate_sha256'] = candidate_sha256\n",
     'after': '',
     'test': ROUND13 + 'test_hard_record_receipt_binds_current_candidate'},
    {'id': 'consumer-compares-only-the-source-hash', 'file': 'meta_gate_scores.py',
     'before': "            score_scope.get('source_producer') == producer and\n",
     'after': '',
     'test': ROUND13 + 'test_consumer_binds_versioned_producer_and_definition'},
    {'id': 'adapter-errors-omit-attribute-error',
     'before': '_ADAPTER_ERRORS = (AttributeError, KeyError, OSError, TypeError, ValueError)',
     'after': '_ADAPTER_ERRORS = (KeyError, OSError, TypeError, ValueError)',
     'test': ROUND13 + 'test_expected_adapter_errors_are_typed_refusals'},
    {'id': 'consumer-ignores-requested-family', 'file': 'meta_gate_scores.py',
     'before': "            score_scope.get('family') == family and\n",
     'after': '',
     'test': ROUND14 + 'test_consumer_binds_family_for_shared_definition_bytes'},
    {'id': 'robust-prefix-score-uses-credit', 'file': 'meta_gate_registry.py',
     'before': '    return -credit\n', 'after': '    return credit\n',
     'test': ROUND14 + 'test_robust_prefix_minimum_is_negative_credit'},
    {'id': 'zero-regret-serves-nonzero-budgets',
     'before': "    if entry['zero_budget_only']:\n", 'after': '    if False:\n',
     'test': ROUND14 + 'test_zero_regret_presence_uses_the_checked_prefix'},
    {'id': 'runtime-uses-certificate-in-place-of-receipt-questions',
     'before': "    if receipt_question not in entry['questions']:\n",
     'after': "    if checker == HARD_RECORD and question != 'existence':\n",
     'test': ROUND14 + 'test_witness_receipts_serve_existence_only'},
    {'id': 'hard-record-scope-embeds-decoded-target-universe', 'file': 'meta_gate_registry.py',
     'before': "            'target_answer_universe': list(target.universe),\n", 'after': '',
     'test': ROUND14 + 'test_hard_record_accepts_wide_canonical_adt_value'},
) + tuple(
    {'id': 'pin-omits-' + key, 'file': 'meta_gate_scores.py',
     'before': f"'{key}': {value}", 'after': f"'{key}': ''", 'test': PIN_TEST}
    for key, value in PIN_FIELDS.items()
)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def run_test(test):
    return subprocess.run([sys.executable, '-B', '-m', 'unittest', test], cwd=ZAL,
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT)


def defect_edits(row):
    yield row['before'], row['after']
    if 'additional_edit' in row:
        yield row['additional_edit']


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', type=Path, required=True, help='directory for logs and the JSON summary')
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    originals = {name: (ZAL / name).read_bytes() for name in {row.get('file', GATE.name) for row in DEFECTS}}
    for row in DEFECTS:
        source = originals[row.get('file', GATE.name)].decode()
        for before, _ in defect_edits(row):
            if source.count(before) != 1:
                raise SystemExit('defect anchor is not unique: ' + row['id'])
    if run_test('test_meta_gate').returncode != 0:
        raise SystemExit('the unmutated gate does not pass its tests')
    records = []
    for row in DEFECTS:
        target = ZAL / row.get('file', GATE.name)
        original = originals[target.name]
        mutant = original.decode()
        for before, after in defect_edits(row):
            mutant = mutant.replace(before, after)
        mutant = mutant.encode()
        try:
            target.write_bytes(mutant)
            try:
                py_compile.compile(str(target), cfile=str(args.out / (row['id'] + '.pyc')), doraise=True)
                built = True
            except py_compile.PyCompileError:
                built = False
            failing = run_test(row['test']) if built else None
        finally:
            target.write_bytes(original)
        (args.out / (row['id'] + '.pyc')).unlink(missing_ok=True)
        restored = target.read_bytes() == original
        passing = run_test(row['test'])
        if failing is not None:
            (args.out / (row['id'] + '.mutated.log')).write_bytes(failing.stdout)
        caught = built and failing.returncode == 1 and b'\nFAIL:' in failing.stdout and b'\nERROR:' not in failing.stdout
        record = {'id': row['id'], 'test': row['test'], 'built': built, 'caught': caught,
                  'mutated_exit': None if failing is None else failing.returncode,
                  'original_sha256': sha(original), 'mutated_sha256': sha(mutant),
                  'file': target.name, 'restored_sha256': sha(target.read_bytes()),
                  'restored_byte_for_byte': restored,
                  'restored_test_exit': passing.returncode}
        records.append(record)
        print(json.dumps({k: record[k] for k in ('id', 'built', 'caught', 'restored_byte_for_byte',
                                                 'restored_test_exit')}), flush=True)
    whole = run_test('test_meta_gate')
    summary = {'schema': 'zeno-fcis/meta-gate-defects/2',
               'source_sha256': {name: sha(raw) for name, raw in sorted(originals.items())},
               'defects': records, 'restored_suite_exit': whole.returncode,
               'all_caught': all(r['built'] and r['caught'] and r['restored_byte_for_byte']
                                 and r['restored_test_exit'] == 0 for r in records)}
    (args.out / 'summary.json').write_text(json.dumps(summary, indent=2, sort_keys=True) + '\n')
    if not summary['all_caught'] or whole.returncode != 0:
        raise SystemExit('defect control failed: ' + ', '.join(
            r['id'] for r in records if not (r['built'] and r['caught'])))
    print(f"PASS: {len(records)} planted defects each built, caught by the named test and restored")


if __name__ == '__main__':
    main()
