#!/usr/bin/env python3
"""Compile, catch and byte-for-byte restore production defects of ZAL's finite any construct (checks M1 to M9).

Quality assurance on our own open-source tool, in the shape of check_decision_obligation_defects.py. Each defect
breaks one check named in advance in DEFECTS, in the production file itself (choice.py or choice_surfaces.py, never a
test helper); each serial child runs one named unittest against the mutated file, then again after the file is
restored. A defect counts as caught only when that test fails by assertion: a syntax or import error is not a caught
semantic defect. This is a test driver, never an alternative source of choice verdicts.

Run from the repository root, on the caller-assigned CPU (ZAL_QA_CPU), at nice 19, under the caller's address-space
limit (shift_witness_qa.check_machine states the policy):
    ZAL_QA_CPU=22 taskset -c 22 nice -n 19 prlimit --as=12884901888 \\
        python3 -B tools/check_choice_defects.py --out OUT_DIR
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
CHOICE = 'integrations/zal/choice.py'
SURFACES = 'integrations/zal/choice_surfaces.py'
T = 'test_choice.'
DEFECTS = (
    # M1 determinacy outside declared choices
    {'id': 'm1-overlap-needs-three-enabled', 'file': CHOICE, 'check': 'M1',
     'obligation': 'an ordinary rule and a choice site enabled on one input refute determinacy',
     'before': '    if len(rules) + len(sites) > 1:\n        return ("overlap", rules, sites)\n',
     'after': '    if len(rules) + len(sites) > 2:\n        return ("overlap", rules, sites)\n',
     'test': T + 'LegacyBytesTests.test_a_choice_site_overlapping_an_ordinary_rule_is_refused'},
    {'id': 'm1-equal-output-overlap-forgiven', 'file': CHOICE, 'check': 'M1',
     'obligation': 'two ordinary rules with equal decisions still refute determinacy',
     'before': '            if overlap is None:\n                overlap = (state, values, event, context, result)\n',
     'after': '            if overlap is None and len(result[2]) > 0:\n'
              '                overlap = (state, values, event, context, result)\n',
     'test': T + 'LegacyBytesTests.test_equal_output_overlap_is_still_refused_with_both_rule_ids'},
    # M2 existence where a choice is active
    {'id': 'm2-empty-active-choice-ignored', 'file': CHOICE, 'check': 'M2',
     'obligation': 'an enabled choice site with an empty allowed set refutes existence',
     'before': '        elif empty is None and not allowed:\n',
     'after': '        elif False and not allowed:\n',
     'test': T + 'AuctionFanTests.test_singleton_empty_inactive_and_mixed_rows'},
    # M3 class
    {'id': 'm3-mixed-class-waived-without-declaration', 'file': CHOICE, 'check': 'M3',
     'obligation': 'an accept and a reject allowed on one input refute class unless the site declares mixed',
     'before': '        if mixed is None and len(classes) > 1 and not site.mixed:\n',
     'after': '        if mixed is None and len(classes) > 1 and site.mixed:\n',
     'test': T + 'AuctionFanTests.test_singleton_empty_inactive_and_mixed_rows'},
    # M4 robustness
    {'id': 'm4-fresh-site-explores-one-decision', 'file': CHOICE, 'check': 'M4',
     'obligation': 'laws hold on every run that takes any allowed decision at each activation',
     'before': '                    chosen = result[2]\n',
     'after': '                    chosen = result[2][:1]\n',
     'test': T + 'RobustnessTests.test_hub_deadline_fresh_fails_on_the_run_h_l_h_r'},
    {'id': 'm4-initially-any-checked-as-fresh', 'file': CHOICE, 'check': 'M4',
     'obligation': 'an initially-any choice quantifies over choice functions, one value per run',
     'before': '    if not model.initial_choices:\n        return [None]\n',
     'after': '    if True:\n        return [None]\n',
     'test': T + 'RobustnessTests.test_hub_deadline_each_fixed_choice_passes'},
    {'id': 'm4-system-choice-given-to-the-forcing-player', 'file': CHOICE, 'check': 'M4',
     'obligation': 'in a game a choice belongs to the forcing player only when that player is its chooser',
     'before': '    return 0 if site.chooser == player else 1\n',
     'after': '    return 0\n',
     'test': T + 'RobustnessTests.test_a_system_choice_belongs_to_the_opponent_in_a_game'},
    # M5 composition
    {'id': 'm5-continuation-laws-skipped', 'file': CHOICE, 'check': 'M5',
     'obligation': "the second statement's laws hold on the continuation of every intermediate answer",
     'before': '            for name, formula in second.requirements:\n',
     'after': '            for name, formula in ():\n',
     'test': T + 'CompositionTests.test_broken_decoder_is_refuted_at_the_answer_it_breaks'},
    # M6 diff
    {'id': 'm6-narrowing-hidden', 'file': CHOICE, 'check': 'M6',
     'obligation': 'a removed allowed decision is reported even when the selected rows are unchanged',
     'before': '                                    for key, label in before[1] if key not in new_set]\n',
     'after': '                                    for key, label in before[1] if key not in new_set and False]\n',
     'test': T + 'DiffTests.test_narrowing_with_no_selected_row_changed'},
    {'id': 'm6-chooser-change-hidden', 'file': CHOICE, 'check': 'M6',
     'obligation': 'a chooser change is an interface change even when the rows are equal',
     'before': '        for name in ("site", "chooser", "lifetime"):\n',
     'after': '        for name in ("site", "lifetime"):\n',
     'test': T + 'LegacyBytesTests.test_same_rows_under_system_caller_and_plain_input_give_three_keys'},
    # M7 lowering
    {'id': 'm7-membership-against-the-catalog', 'file': CHOICE, 'check': 'M7',
     'obligation': 'every selected decision is in the allowed set A(x), not merely in the catalog',
     'before': '        if label not in allowed:\n            return {"status": "refuted", "meaning": LOWERING_MEANING, '
               '"kind": "outside-answer-set",\n',
     'after': '        if label not in decisions:\n            return {"status": "refuted", "meaning": LOWERING_MEANING, '
              '"kind": "outside-answer-set",\n',
     'test': T + 'LoweringReplayTests.test_selector_row_swapped_to_an_ineligible_quote_fails_membership'},
    {'id': 'm7-lowering-ignores-a-refuted-selector', 'file': CHOICE, 'check': 'M7',
     'obligation': 'lowering refuses by name a selector that leaves the allowed set',
     'before': '        if record["status"] != "holds":\n            raise ChoiceRefusal("lowering-refuted", '
               'f"M7 refuted',
     'after': '        if False:\n            raise ChoiceRefusal("lowering-refuted", f"M7 refuted',
     'test': T + 'LoweringReplayTests.test_selector_row_swapped_to_an_ineligible_quote_fails_membership'},
    {'id': 'm7-core-does-not-refuse-outside-values', 'file': CHOICE, 'check': 'M7',
     'obligation': 'the lowered core refuses a command value outside A(x) with the named reason',
     'before': 'combine("and", [site.guard, Expr("not", (allowed,))]),\n',
     'after': 'combine("and", [site.guard, Expr("false")]),\n',
     'test': T + 'LoweringReplayTests.test_the_core_refuses_a_value_outside_the_answer_set'},
    # M8 receipt and replay
    {'id': 'm8-replay-copies-the-stored-value', 'file': CHOICE, 'check': 'M8',
     'obligation': 'replay regenerates the choice with the pinned selector; copying the stored value is not replay',
     'before': '    regenerated = _table_index(table).get(canonical(where))\n',
     'after': '    regenerated = stored\n',
     'test': T + 'LoweringReplayTests.test_receipt_with_a_different_eligible_quote_disagrees_on_replay'},
    {'id': 'm8-historical-membership-skipped', 'file': CHOICE, 'check': 'M8',
     'obligation': 'replay checks the stored choice against the historical allowed set first',
     'before': '    if stored not in allowed:\n        return {"status": "membership-failure"',
     'after': '    if False:\n        return {"status": "membership-failure"',
     'test': T + 'LoweringReplayTests.test_receipt_with_a_different_eligible_quote_disagrees_on_replay'},
    {'id': 'm8-replay-accepts-a-new-selector', 'file': CHOICE, 'check': 'M8',
     'obligation': 'replay uses the selector the receipt pins; a new selector is a separate drift report',
     'before': '            or table["policy_revision"] != record["policy"]["revision"] or table["site"] != record["site"]):\n',
     'after': '            and False):\n',
     'test': T + 'LoweringReplayTests.test_faithful_historical_build_replays_after_a_policy_upgrade'},
    # M9 two-run laws on the lowering
    {'id': 'm9-not-rechecked-on-the-lowering', 'file': CHOICE, 'check': 'M9',
     'obligation': 'a two-run law is checked again on the selector, which can reveal what the relation hides',
     'before': '    two = [two_run(model, t) for t in tables.values()] or [two_run(model)]\n',
     'after': '    two = [two_run(model)]\n',
     'test': T + 'LoweringReplayTests.test_two_run_law_holds_on_the_statement_and_fails_for_the_echo_policy'},
    {'id': 'm9-selector-ignored-in-observations', 'file': CHOICE, 'check': 'M9',
     'obligation': 'the observations of a lowering are the selected decisions only',
     'before': '                    steps = [s for s in steps if s.choice == label]\n',
     'after': '                    steps = steps\n',
     'test': T + 'LoweringReplayTests.test_two_run_law_holds_on_the_statement_and_fails_for_the_echo_policy'},
    # Surfaces (build item 5): a parse-back that drops the tag or a row check
    {'id': 'surface-chooser-taken-from-the-statement', 'file': SURFACES, 'check': 'surfaces',
     'obligation': 'the parsed surface carries its own chooser, so a changed owner is a different relation',
     'before': '    return {"site": site.id, "chooser": chooser, "lifetime": site.lifetime,\n',
     'after': '    return {"site": site.id, "chooser": site.chooser, "lifetime": site.lifetime,\n',
     'test': T + 'AuctionFanTests.test_a_changed_surface_gives_a_distinguishing_relation'},
    {'id': 'surface-diagram-coverage-unchecked', 'file': SURFACES, 'check': 'surfaces',
     'obligation': 'every visible fan edge has its machine-readable row and every row its edge',
     'before': '    if sorted(edge["label"] for edge in rows["edges"]) != visible:\n',
     'after': '    if False:\n',
     'test': T + 'AuctionFanTests.test_a_changed_surface_gives_a_distinguishing_relation'},
    # The verb follows the chooser (lead default accepted by the owner, 2026-11-18)
    {'id': 'caller-takes-the-system-verb', 'file': CHOICE, 'check': 'verb',
     'obligation': 'the caller "may choose any one"; the system and players "chooses any one"',
     'before': '    return CALLER_PHRASE if chooser == CALLER else CHOICE_PHRASE\n',
     'after': '    return CHOICE_PHRASE\n',
     'test': T + 'ChooserVerbTests.test_the_verb_follows_the_chooser_and_parses_back'},
    {'id': 'source-verb-not-checked', 'file': CHOICE, 'check': 'verb',
     'obligation': 'a source sentence whose verb does not follow its chooser is refused as choice-verb',
     'before': '                    _check_verb(chooser, phrase, f"statement {number}")\n',
     'after': '',
     'test': T + 'ChooserVerbTests.test_the_other_verb_is_refused_by_name'},
    {'id': 'surface-verb-not-checked', 'file': SURFACES, 'check': 'verb',
     'obligation': 'an English surface whose verb does not follow its chooser is refused as choice-verb',
     'before': '                choice._check_verb(chooser, phrase, f"the {kind} surface of {site.id}")\n',
     'after': '                pass\n',
     'test': T + 'ChooserVerbTests.test_surfaces_follow_the_chooser'},
    # Lowering gate (paper round-5 review): the source checks run before lowering
    {'id': 'lowering-skips-the-source-check', 'file': CHOICE, 'check': 'lowering-gate',
     'obligation': 'a source whose check fails is refused for lowering (choice-lowering-unchecked)',
     'before': '    _require_checked(model)\n    chosen = _site_policies(model, policy)\n',
     'after': '    chosen = _site_policies(model, policy)\n',
     'test': T + 'LoweringGateTests.test_a_source_whose_check_fails_is_not_lowered'},
    # Per-site policy selection (paper round-7 controls)
    {'id': 'per-site-policy-choice-ignored', 'file': CHOICE, 'check': 'policy-per-site',
     'obligation': 'a {site: name} choice selects that policy at that site; other sites keep their one policy',
     'before': '        name = chosen.get(site.id)\n',
     'after': '        name = None\n',
     'test': T + 'PerSitePolicyTests.test_each_site_keeps_its_one_declared_policy_or_takes_the_named_one'},
    # Unreadable sources (lead, 2026-11-18): refused by name, never a traceback
    {'id': 'missing-source-raises-a-traceback', 'file': CHOICE, 'check': 'source-unreadable',
     'obligation': 'a missing or unreadable source is refused by name (choice-source-unreadable) with its path',
     'before': '    except (OSError, UnicodeDecodeError) as error:\n',
     'after': '    except UnicodeDecodeError as error:\n',
     'test': T + 'SourceUnreadableTests.test_every_subcommand_refuses_a_missing_or_unreadable_file_by_name'},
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
    qa_sources = (Path(__file__), Path(__file__).with_name('shift_witness_qa.py'), ZAL / 'test_choice.py')
    (args.out / 'manifest.json').write_text(json.dumps({
        'defects': [{k: row[k] for k in ('id', 'file', 'check', 'obligation', 'test')} for row in DEFECTS],
        'qa_source_sha256': {p.name: sha(p.read_bytes()) for p in qa_sources},
        'production_source_sha256': {name: sha(raw) for name, raw in originals.items()},
        'command': sys.argv}, indent=2) + '\n')
    require({row['check'] for row in DEFECTS} >= {f'M{i}' for i in range(1, 10)}, 'a check M1 to M9 has no defect')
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
        print(json.dumps({k: record[k] for k in ('id', 'check', 'caught', 'restored_byte_for_byte',
                                                  'restored_test_exit')}), flush=True)
        require(caught and restored and passing.returncode == 0, 'defect control failed: ' + row['id'])
    require(all((ROOT / name).read_bytes() == raw for name, raw in originals.items()), 'production restoration mismatch')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
