#!/usr/bin/env python3
"""Plant, catch and byte-for-byte restore defects in the production meta-move gate, offline.

Quality assurance on our own tool, in the style of tools/check_shift_reason_defects.py. Each
defect is one textual change to the gate, its scored provider or its registry under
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
SCORE_COMPARISON = "return all(original.get(mapping.get(witness)) == score for witness, score in checked)"
REGISTRY_CHECK = 'test_meta_gate.Registry.test_f4_scored_entries_require_the_expected_score_check_at_construction'
PIN_TEST = OWNER + 'test_scored_admission_pins_each_input_and_the_family'
COMPLETE_TEST = OWNER + 'test_the_registered_provider_requires_full_score_tables'
SCORE_VERDICT = "    score_verdict = score_check(source, target, decode, encode)\n"
PIN_FIELDS = {
    'family': 'family', 'scope': 'case.scope', 'source_sha256': 'digest(case.source)',
    'target_sha256': 'digest(case.target)', 'decoder_sha256': 'digest(case.decode)',
    'encoder_sha256': 'digest(case.encode)',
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
    {'id': 'registry-declares-keeps-scores-without-its-check', 'file': 'meta_gate_registry.py',
     'before': "    assert score_check is SCORE_CHECKS.get(transport)\n",
     'after': "    assert transport in SCORE_CHECKS or score_check is None\n",
     'test': REGISTRY_CHECK},
    {'id': 'runtime-trusts-a-missing-score-check',
     'before': "    if score_check is not SCORE_CHECKS[entry['transport']]:\n",
     'after': "    if False:\n",
     'test': OWNER + 'test_scored_admission_requires_the_registered_score_check'},
    {'id': 'runtime-keeps-scores-check-is-skipped',
     'before': SCORE_VERDICT,
     'after': "    score_verdict = ADMITTED\n",
     'test': OWNER + 'test_scored_admission_refuses_a_mismatch_at_any_accepted_target'},
    {'id': 'runtime-decode-check-ignores-score-mismatches',
     'before': SCORE_COMPARISON,
     'after': "return all(original.get(mapping.get(witness)) is not None for witness, score in checked)",
     'test': OWNER + 'test_scored_admission_refuses_a_mismatch_at_any_accepted_target'},
    {'id': 'runtime-two-way-check-ignores-reverse-scores',
     'before': "    if _map_keeps_scores(dict(source), target, decode) and _map_keeps_scores(dict(target), source, encode):\n",
     'after': "    if _map_keeps_scores(dict(source), target, decode):\n",
     'test': OWNER + 'test_two_way_bound_requires_reverse_score_coverage'},
    {'id': 'runtime-admits-bare-score-context',
     'before': "    if type(case) is not ScoredCase or type(case.scope) is not str or not case.scope:\n",
     'after': "    if type(case) is tuple:\n        return MappingProxyType({})\n"
              "    if type(case) is not ScoredCase or type(case.scope) is not str or not case.scope:\n",
     'test': OWNER + 'test_f1_c_truncated_or_empty_context_cannot_answer_any_served_question'},
    {'id': 'runtime-does-not-require-the-enumeration-provider',
     'before': "    if provider is None:\n", 'after': "    if False:\n",
     'test': OWNER + 'test_scored_admission_requires_the_registered_provider'},
    {'id': 'provider-uses-a-non-exact-score-report', 'file': 'meta_gate_scores.py',
     'before': "    if type(problem) is not FiniteScoreProblem:\n", 'after': "    if False:\n",
     'test': OWNER + 'test_weaker_artifacts_cannot_supply_the_endpoint_definition'},
    {'id': 'provider-uses-the-listed-objective-rows-as-the-full-domain', 'file': 'meta_gate_scores.py',
     'before': "        raise ValueError('objective must cover the full domain')\n",
     'after': "        domain = tuple(scores)\n", 'test': COMPLETE_TEST},
    {'id': 'provider-accepts-duplicate-table-rows', 'file': 'meta_gate_scores.py',
     'before': "    if len(table) != len(rows):\n", 'after': "    if False:\n",
     'test': COMPLETE_TEST},
    {'id': 'provider-ignores-an-incomplete-family-condition', 'file': 'meta_gate_scores.py',
     'before': "            raise ValueError('condition must cover the full domain')\n",
     'after': "            continue\n",
     'test': OWNER + 'test_the_provider_judges_models_and_world_budgets_on_each_full_domain'},
    {'id': 'runtime-replaces-the-pinned-decoder-with-an-identity',
     'before': "        decode = checked_table(case.decode, (int,))\n",
     'after': "        decode = {witness: witness for witness, _ in target}\n",
     'test': OWNER + 'test_the_gate_evaluates_the_pinned_decoder'},
    {'id': 'runtime-maps-may-leave-the-accepted-family',
     'before': SCORE_COMPARISON,
     'after': "return all(original.get(mapping.get(witness), score) == score for witness, score in checked)",
     'test': OWNER + 'test_the_pinned_maps_must_land_in_the_accepted_families'},
    {'id': 'runtime-encoder-does-not-have-to-match-the-transport',
     'before': "        if (entry['transport'] == TWO_WAY_KEEPS_SCORES) != (case.encode is not None):\n",
     'after': "        if False:\n", 'test': OWNER + 'test_encoder_presence_matches_the_transport'},
    {'id': 'runtime-omits-distinctness-of-accepted-source-witnesses',
     'before': "    if len(source_scores) != len(source) or len(dict(target)) != len(target):\n",
     'after': "    if len(dict(target)) != len(target):\n",
     'test': OWNER + 'test_each_side_of_a_bijection_has_distinct_witnesses'},
    {'id': 'runtime-omits-distinctness-of-accepted-target-witnesses',
     'before': "    if len(source_scores) != len(source) or len(dict(target)) != len(target):\n",
     'after': "    if len(source_scores) != len(source):\n",
     'test': OWNER + 'test_each_side_of_a_bijection_has_distinct_witnesses'},
    {'id': 'runtime-omits-the-bijection-cardinality-check',
     'before': "            len(source) == len(target) == len({decode[witness] for witness, _ in target})):\n",
     'after': "            True):\n",
     'test': OWNER + 'test_scored_admission_refuses_a_mismatch_at_any_accepted_target'},
    {'id': 'runtime-admits-a-scored-case-without-checking-its-pin',
     'before': "    if scope != 'same':\n", 'after': "    if False:\n", 'test': PIN_TEST},
    {'id': 'runtime-admits-a-score-check-after-pruning-to-target-minima',
     'before': SCORE_VERDICT,
     'after': "    target = tuple(row for row in target if row[1] == min(score for _, score in target))\n"
              "    source = tuple(row for row in source if row[0] in {decode[w] for w, _ in target})\n"
              + SCORE_VERDICT,
     'test': OWNER + 'test_full_target_is_checked_before_a_pruned_target_can_be_used'},
    {'id': 'unchecked-evidence-passes',
     'before': "    if move['evidence'] == 'unchecked':\n", 'after': "    if False:\n", 'test': DIFFERENTIAL},
    {'id': 'bound-accepted-as-an-answer',
     'before': "    if not (move['claim'] == 'exact' or move['question'] == 'bound') or (\n"
               "            move['claim'] == 'estimated' and move['transport'] in SCORE_CHECKS):\n",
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
     'before': "    return 'same' if canonical(recorded) == canonical(current) else 'changed'\n",
     'after': "    return 'same'\n", 'test': A3},
    {'id': 'scope-objects-not-required',
     'before': "        if recorded_scope is None or current_scope is None:\n",
     'after': "        if False:\n", 'test': A3},
    {'id': 'scope-words-compared-as-scope-objects',
     'before': "    if type(recorded) is not dict or type(current) is not dict:\n",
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
     'before': "        EVERYONE, 'weak', 'set-level', scope='compare', scope_function=reason_scope),\n",
     'after': "        EVERYONE, 'exact-replay', 'set-level', scope='compare', scope_function=reason_scope),\n",
     'test': 'test_meta_gate.Registry.test_exact_replay_is_registered_only_for_lists_that_are_reproduced'},
    {'id': 'registry-says-a-rule-restriction-is-an-exact-replay', 'file': 'meta_gate_registry.py',
     'before': "        '(MetaCommon.restrict_unfold_optimal).',\n        MODELS, 'strict', 'literal-filter'),\n",
     'after': "        '(MetaCommon.restrict_unfold_optimal).',\n        MODELS, 'exact-replay', 'literal-filter'),\n",
     'test': 'test_meta_gate.Registry.test_a_rule_restriction_is_strict_with_a_literal_filter_over_its_family'},
    {'id': 'registry-says-a-hard-record-needs-no-scope-comparison', 'file': 'meta_gate_registry.py',
     'before': "        EVERYONE, 'weak', 'set-level', scope='compare', scope_function=reason_scope),\n",
     'after': "        EVERYONE, 'weak', 'set-level'),\n", 'test': NM_SCOPE},
    {'id': 'caller-scope-used-in-place-of-the-registered-function',
     'before': "        if scope_function is not None:\n",
     'after': "        if scope_function is not None and current_scope is None:\n",
     'test': NM_SCOPE},
    # Fix round 1, successor: the entries lane A proposed or asked to change.
    {'id': 'registry-says-kept-masks-need-no-chart-comparison', 'file': 'meta_gate_registry.py',
     'before': "        'compares the chart recorded with the masks with the chart asked about.',\n"
               "        MODELS, 'strict', 'literal-filter', scope='compare'),\n",
     'after': "        'compares the chart recorded with the masks with the chart asked about.',\n"
              "        MODELS, 'strict', 'literal-filter'),\n",
     'test': 'test_meta_gate.Registry.test_a_count_from_kept_masks_or_optima_needs_the_chart_they_were_kept_for'},
    {'id': 'registry-says-a-feature-set-replay-is-a-literal-filter', 'file': 'meta_gate_registry.py',
     'before': "        'stated size, compared as sets: their order is not checked.',\n        EVERYONE, 'strict', 'set-level'),\n",
     'after': "        'stated size, compared as sets: their order is not checked.',\n        EVERYONE, 'strict', 'literal-filter'),\n",
     'test': 'test_meta_gate.Registry.test_a_feature_set_replay_does_not_check_the_order_of_the_sets'},
    {'id': 'registry-registers-verify-without-the-selection-check', 'file': 'meta_gate_registry.py',
     'before': "    'zeno-adp:Common::verify_for': entry(\n",
     'after': "    'zeno-adp:Common::verify': entry(\n",
     'test': 'test_meta_gate.Registry.test_a_certificate_answers_a_selection_or_budget_only_through_verify_for'},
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


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', type=Path, required=True, help='directory for logs and the JSON summary')
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    originals = {name: (ZAL / name).read_bytes() for name in {row.get('file', GATE.name) for row in DEFECTS}}
    for row in DEFECTS:
        if originals[row.get('file', GATE.name)].decode().count(row['before']) != 1:
            raise SystemExit('defect anchor is not unique: ' + row['id'])
    if run_test('test_meta_gate').returncode != 0:
        raise SystemExit('the unmutated gate does not pass its tests')
    records = []
    for row in DEFECTS:
        target = ZAL / row.get('file', GATE.name)
        original = originals[target.name]
        mutant = original.decode().replace(row['before'], row['after']).encode()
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
        caught = built and failing.returncode == 1 and b'FAILED' in failing.stdout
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
