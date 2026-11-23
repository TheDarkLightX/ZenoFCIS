#!/usr/bin/env python3
"""Plant, catch and exactly restore production defects in the joint encoder-decoder search (shift_joint.py).

Offline quality assurance of our own open-source tool. DESIGN.md's table of planted defects, one row per defect
part, plus replay-work-prediction-ignored (the brief). Each defect names the obligation it breaks; a defect is caught
only when its named test fails by assertion (no errors); every production source is restored byte for byte.
The packed route's premises (each hole exclusive to its branch, a dispatch read from x alone) and its
reconstruction (each branch cell read from the probe of its own choice) have one defect each.

Run from the repository root, serially, under the caller's machine policy (tools/shift_witness_qa.py):
  ZAL_QA_CPU=17 prlimit --as=12884901888 taskset -c 17 nice -n 19 python3 -B tools/check_joint_search_defects.py --out DIR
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
T = 'test_shift_joint.'
BAND = 'test_shift_joint_band.CostBandTests.'
DEFECTS = (
    {'id': 'shared-decoder-multiplied-unfixed', 'file': 'shift_joint.py',
     'obligation': 'a shared decoder is fixed before the per-key product (multiplying fibres with an unfixed shared '
                   'decoder finds local solutions where the global count is zero)',
     'before': "            return [(g, None, sets[g]) for g in gid]",
     'after': "            return [(gid[0], None, [sorted({q for g in gid for q in sets[g][i]})\n"
              "                                    for i in range(len(keys_list[0]))])]",
     'test': T + 'FlatOracleTests.test_the_eight_card_contradiction_is_refuted_with_two_locally_feasible_keys'},
    {'id': 'private-encoder-choice-per-cell', 'file': 'shift_joint.py',
     'obligation': 'the same first-axis entry serves a whole row and the same second-axis entry a whole column',
     'before': "                choices = [r for r in image_b\n"
               "                           if all(passes[(g, (a, b), (u[i], r))] for i, a in enumerate(keys_a))]",
     'after': "                choices = [r for r in image_b\n"
              "                           if all(any(passes[(g, (a, b), (q, r))] for q in image_a)\n"
              "                                  for a in keys_a)]",
     'test': T + 'FlatOracleTests.test_the_two_axis_join_equals_the_native_flat_enumeration'},
    {'id': 'decoder-holes-tied', 'file': 'shift_joint.py',
     'obligation': 'every combination of menu entries over the shared holes is enumerated (tick and reset, or two '
                   'fields, may choose different entries)',
     'before': "    for pick in itertools.product(*(range(len(menus[i])) for i in ids)):",
     'after': "    for pick in ([k] * len(ids) for k in range(min(len(menus[i]) for i in ids))):",
     'test': T + 'FlatOracleTests.test_the_two_axis_join_equals_the_native_flat_enumeration'},
    {'id': 'uniform-probe-tree-folded', 'file': 'shift_joint.py',
     'obligation': 'probes and replays keep the same lookup tree, so mixed-card work is the predicted sum',
     'before': "        encoder['expression'][1]['variables'][1][axis['to']] = lookup_tree(axis['from'], axis['keys'], "
               "leaves)",
     'after': "        encoder['expression'][1]['variables'][1][axis['to']] = (\n"
              "            ['const', leaves[0]] if len(set(leaves)) == 1 else lookup_tree(axis['from'], axis['keys'], "
              "leaves))",
     'test': T + 'FlatOracleTests.test_a_positive_multi_map_grammar_has_ties_two_pareto_points_and_an_empty_fibre'},
    {'id': 'withheld-report-read-as-pass', 'file': 'shift_joint.py',
     'obligation': 'a withheld or partial case report never makes a cell pass; it blocks the folds',
     'before': "                    elif complete and cell is not None and cell['failing_inputs'] == 0:",
     'after': "                    elif cell is None or (complete and cell['failing_inputs'] == 0):",
     'test': T + 'BlockingTests.test_a_withheld_case_report_blocks_the_folds'},
    {'id': 'encoder-failure-kills-the-cell', 'file': 'shift_joint.py',
     'obligation': 'a decoder-independent failure eliminates only its own (decoder, image) choice, not the key',
     'before': "                    table[(g, cell, chosen)] = all(verdict[(theta, g, c, chosen)] == 'pass' for theta in "
               "thetas)",
     'after': "                    table[(g, cell, chosen)] = all(verdict[(theta, g, c, chosen)] == 'pass' for theta in "
              "thetas) and \\\n"
              "                        not any((theta, c) in independent for theta in thetas)",
     'test': T + 'BlockingTests.test_an_encoder_failure_eliminates_only_its_own_image_choice'},
    {'id': 'budget-from-largest-probe', 'file': 'shift_joint.py',
     'obligation': 'the product budget bound sums the largest work of each cell, not the largest probe',
     'before': "            bound[theta] = s + sum(max(work[(theta, g['id'], c, chosen)] for g in decoders for chosen in "
               "images)\n                                   for c in labels)",
     'after': "            bound[theta] = max(probe_work[theta])",
     'test': T + 'BlockingTests.test_a_budget_between_the_largest_probe_and_the_sum_bound_blocks_the_fold'},
    {'id': 'function-count-summed-across-decoders', 'file': 'shift_joint.py',
     'obligation': 'joint functions are the union of the surviving tables across decoder slices, not a sum',
     'before': "        joint_count = union_count(boxes)",
     'after': "        joint_count = sum(product_size(box) for box in boxes)",
     'test': T + 'FlatOracleTests.test_a_padded_table_key_counts_in_syntax_but_not_in_joint_functions'},
    {'id': 'function-count-includes-unobserved-keys', 'file': 'shift_joint.py',
     'obligation': 'joint functions project away the keys with no input anywhere in J',
     'before': "                boxes.append([columns[i] for i, k in enumerate(all_keys[0]) if k in observed[0]])",
     'after': "                boxes.append([columns[i] for i, k in enumerate(all_keys[0])])",
     'test': T + 'FlatOracleTests.test_a_padded_table_key_counts_in_syntax_but_not_in_joint_functions'},
    {'id': 'binding-key-drops-later-parameters', 'file': 'shift_joint.py',
     'obligation': 'evidence is keyed by the full parameter tuple: equal A with different B stays distinct',
     'before': "    return tuple(bindings[p] for p in parameters)",
     'after': "    return tuple(bindings[p] for p in parameters[:1])",
     'test': T + 'FlatOracleTests.test_the_two_axis_join_equals_the_native_flat_enumeration'},
    {'id': 'unreplayed-alias-credited',
     'file': 'shift_joint.py',
     'obligation': 'only an actually replayed card gets its expanded scope',
     'before': "        design['scope'] = 'survives the folds at ' + values_text + ' only; not replayed'",
     'after': "        design['scope'] = 'finite checked at ' + values_text",
     'test': 'test_shift_joint.BlockingTests.test_an_unreplayed_alias_gets_no_expanded_scope'},
    {'id': 'packing-shared-hole-admitted', 'file': 'shift_joint.py',
     'obligation': 'packing is refused unless each shared hole occurs exclusively in one branch (a hole shared by '
                   'tick and reset would be read with two different probe indices)',
     'before': "        refuse(sum(1 for b in branch_ids if i in b) == 1,",
     'after': "        refuse(sum(1 for b in branch_ids if i in b) >= 1,",
     'test': T + 'PackingTests.test_packing_is_refused_when_a_hole_is_shared_by_two_branches_or_a_guard_reads_z'},
    {'id': 'packing-dispatch-guard-not-x-only', 'file': 'shift_joint.py',
     'obligation': 'a packing dispatch guard reads only x, so the branch is fixed by the input before any decoding',
     'before': "                and S.free_variables(t[1]) <= source_names)",
     'after': "                and True)",
     'test': T + 'PackingTests.test_packing_is_refused_when_a_hole_is_shared_by_two_branches_or_a_guard_reads_z'},
    {'id': 'packed-branch-cell-read-from-probe-zero', 'file': 'shift_joint.py',
     'obligation': "a whole decoder's branch cell is read from the probe that judged that branch's own choice",
     'before': "                        parts = [record[(theta, packing['probe_of'][(branch, packing['choice_of'][g['id']]"
               "[branch])],",
     'after': "                        parts = [record[(theta, packing['probes'][0]['id'],",
     'test': T + 'PackingTests.test_packed_probes_recover_every_whole_decoder_cell_and_its_work'},
    {'id': 'vacuous-at-binding-guard-dropped', 'file': 'shift_joint.py',
     'obligation': 'a binding at which no probe was judged without a vacuous claim blocks the folds (D1)',
     'before': "    vacuous = sorted(text_of[t] for t in J if not clean[t])",
     'after': "    vacuous = []",
     'test': T + 'BlockingTests.test_a_binding_where_every_probe_is_vacuous_for_c2_blocks_the_folds'},
    {'id': 'replay-work-prediction-ignored',
     'file': 'shift_joint.py',
     'obligation': 'a replay agrees only when its measured work equals the predicted sum at every judged '
                   'binding',
     'before': 'for binding in S.prediction_disagreements(checked,expected):',
     'after': 'for binding in (): ',
     'test': 'test_shift_joint.BlockingTests.test_a_replay_whose_work_differs_from_the_prediction_blocks'},
    {'id': 'cost-band-order-reversed', 'file': 'shift_joint.py',
     'obligation': 'visit the verified band in declared grammar order, preserving ties',
     'before': "        for g, u, columns, costs in scored_slices:",
     'after': "        for g, u, columns, costs in reversed(scored_slices):",
     'test': BAND + 'test_padded_band_preserves_all_boundary_ties_in_grammar_order'},
    {'id': 'cost-band-failed-replay-accepted', 'file': 'shift_verdict.py',
     'obligation': 'a design refuted at any listed binding cannot establish Found',
     'before': "        success = next((r for r in self._rows if r['status'] == 'Found'), None)",
     'after': "        success = next((r for r in self._rows if r['status'] in ('Found', 'Refuted')), None)",
     'test': BAND + 'test_failed_replay_at_a_claimed_binding_never_establishes_found'},
    {'id': 'cost-band-unverified-ledger-rows-admitted', 'file': 'shift_joint.py',
     'obligation': 'alternative scores come only from verified native probe rows',
     'before': "    if band is not None and probe_disagreements:",
     'after': "    if band is None and probe_disagreements:",
     'test': BAND + 'test_band_never_uses_unverified_probe_rows'},
    {'id': 'cost-band-clipped-by-one', 'file': 'shift_joint.py',
     'obligation': 'retain designs whose work equals the minimum plus the declared width',
     'before': "                band_rows = band_designs(scored_slices, s_cost, band['minimum_work'] + band['delta'])",
     'after': "                band_rows = band_designs(scored_slices, s_cost, band['minimum_work'] + band['delta'] - 1)",
     'test': BAND + 'test_inclusive_band_recovers_dominated_card_with_exact_replays'},
    {'id': 'cost-band-cut-to-replay-allowance', 'file': 'shift_joint.py',
     'obligation': 'an all-survivors band larger than the replay allowance blocks before replay; it is never cut',
     'before': '                selected = list(itertools.islice(band_rows, listing + 1))',
     'after': '                selected = list(itertools.islice(band_rows, listing))',
     'test': BAND + 'test_all_survivors_band_over_the_replay_allowance_blocks_before_replay'},
    {'id': 'cost-band-centred-on-smallest-design', 'file': 'shift_joint.py',
     'obligation': "the band ceiling starts from the least J-survivor work, not the smallest design's work",
     'before': "                band['minimum_work'] = min(work for _, work in unique_points)",
     'after': "                band['minimum_work'] = min(unique_points)[1]",
     'test': BAND + 'test_band_is_centred_on_the_least_survivor_work_not_the_smallest_design'},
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
    parser.add_argument('--only', action='append', help='Run only the named defect id (repeatable)')
    args = parser.parse_args()
    check_machine()
    args.out.mkdir(parents=True, exist_ok=False)
    rows = [row for row in DEFECTS if not args.only or row['id'] in args.only]
    require(rows, 'no defect selected')
    originals = {row['file']: (ZAL / row['file']).read_bytes() for row in DEFECTS}
    sources = [ZAL / 'test_shift_joint.py', ZAL / 'test_shift_joint_band.py', Path(__file__)]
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
    for row in rows:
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
