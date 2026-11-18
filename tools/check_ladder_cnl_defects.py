#!/usr/bin/env python3
"""Compile, catch and byte-for-byte restore production defects of the controlled-English ladder repairs offline.

Quality assurance on our own open-source tool, in the shape of check_shift_default_defects.py. Each defect undoes
one repair of S5 Problem 2 (ANY-CONSTRUCT section 5), one free-choice rule (H5 E1 to E4) or one lexicon admission
rule (LX1, LX3, LX4) in integrations/zal/ladder.py; each serial child runs the one
named unittest against the mutated production file, then again after the file is restored. A defect counts as
caught only when that test fails by assertion (no error). This is a test driver, never a source of ladder verdicts.
Run on one pinned CPU at nice 19: taskset -c CPU nice -n 19 python3 -B tools/check_ladder_cnl_defects.py --out DIR
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
ZAL = ROOT / 'integrations/zal'
LADDER = 'integrations/zal/ladder.py'
T = 'test_ladder_cnl_repairs.'
C = 'test_ladder_choice_lexicon.'
# Owner's disk stop line for builder lanes: stop below 6 GiB free.
MIN_FREE_BYTES = 6 * 2 ** 30
# The scheduling priority the lane brief requires for every heavy run.
NICE = 19
DEFECTS = (
    {'id': 'restricted-idiom-drops-the-binder-domain', 'fix': 1,
     'obligation': 'a noun idiom is used only when the binder ranges over the noun predicate\'s own domain',
     'before': "            if not p or not p.get('noun') or p['args'] != (dom,):\n                continue",
     'after': "            if not p or not p.get('noun'):\n                continue",
     'test': T + 'DomainTests.test_noun_idioms_keep_the_binder_domain'},
    {'id': 'restricted-existential-drops-the-binder-domain', 'fix': 1,
     'obligation': 'the restricted existential idiom keeps the binder domain',
     'before': "            if p and p.get('noun') and p['args'] == (n[2],):\n                slots = {'noun':p['noun']",
     'after': "            if p and p.get('noun'):\n                slots = {'noun':p['noun']",
     'test': T + 'DomainTests.test_noun_idioms_keep_the_binder_domain'},
    {'id': 'owners-existential-names-the-wrong-domain', 'fix': 1,
     'obligation': 'the owner\'s existential idiom is used only over the clause predicate\'s own domain',
     'before': "            if p and p['args'] == (n[2],) and subject_phrase(p['clause']) is not None:",
     'after': "            if p and subject_phrase(p['clause']) is not None:",
     'test': T + 'DomainTests.test_owner_existential_names_the_binder_domain'},
    {'id': 'question-task-noun-drops-the-binder-domain', 'fix': 1,
     'obligation': 'the counterexample task names the bound domain, not the noun predicate\'s domain',
     'before': "        if p and p.get('noun') and p['args'] == (dom,):\n            key = 'find_restricted'",
     'after': "        if p and p.get('noun'):\n            key = 'find_restricted'",
     'test': T + 'DomainTests.test_noun_idioms_keep_the_binder_domain'},
    {'id': 'zero-argument-state-loses-before-and-after', 'fix': 2,
     'obligation': 'a zero-argument state function reads "before the step" and "after the step"',
     'before': "            key = 'zero_prime_state' if primed else 'zero_state' if state else 'zero_function'",
     'after': "            key = 'zero_function'",
     'test': T + 'PrimeTests.test_zero_argument_state_keeps_before_and_after'},
    {'id': 'formal-zero-argument-prime-only-in-temporal', 'fix': 2,
     'obligation': 'the formal rung reads a primed zero-argument function as "prime of no arguments" in every theory',
     'before': "            if not args and primed and s['kind']=='function':\n                return name+' prime of no arguments'",
     'after': "            if not args and primed and s['kind']=='function' and ctx.data['theory']==TEMPORAL_THEORY:\n"
              "                return name+' prime of no arguments'",
     'test': T + 'PrimeTests.test_zero_argument_state_keeps_before_and_after'},
    {'id': 'binder-spelled-like-a-noun-admitted', 'fix': 3,
     'obligation': 'a bound variable spelled like a one-word noun of a zero-argument function is refused by name',
     'before': '        if n[1] in binder_nouns(ctx):',
     'after': '        if False and n[1] in binder_nouns(ctx):',
     'test': T + 'LexiconTests.test_binder_named_like_a_noun_is_refused_by_name'},
    {'id': 'clause-spelled-like-a-builtin-admitted', 'fix': 3,
     'obligation': 'a clause with the token skeleton of a built-in operator template is refused at context load',
     'before': '        if skeleton in builtins:',
     'after': '        if False:',
     'test': T + 'LexiconTests.test_clause_equal_to_a_builtin_is_refused_by_name'},
    {'id': 'sentence-case-capitalises-mixed-case-words', 'fix': 3,
     'obligation': 'a word with a capital after its first letter keeps its lexical case at the start of a sentence',
     'before': '    return word[:1].upper() + word[1:] if word == word.lower() else word',
     'after': '    return word[:1].upper() + word[1:]',
     'test': T + 'LexiconTests.test_sentence_case_preserves_lexical_case'},
    {'id': 'subject-eliding-idiom-without-a-subject-slot', 'fix': 3,
     'obligation': 'a subject-eliding idiom is used only for a clause that starts with its subject slot and a space',
     'before': "    if not clause.startswith('{0} '):\n        return None\n    rest = clause[len('{0} '):]\n"
               "    return rest if all(field is None for _, field, _, _ in Formatter().parse(rest)) else None",
     'after': "    return clause.removeprefix('{0} ')",
     'test': T + 'LexiconTests.test_subject_eliding_idiom_needs_the_subject_slot'},
    {'id': 'every-idiom-formats-a-slotted-clause', 'fix': 4,
     'obligation': 'the "every" and "no" idioms never format a clause that still holds its subject slot',
     'before': "                if c and (number == 4 or body[0] == 'not') and c['args'] == (dom,) and subject_phrase(c['clause']) is not None:\n"
               "                    slots = {'noun':noun, 'phrase':subject_phrase(c['clause'])}",
     'after': "                if c and (number == 4 or body[0] == 'not') and c['args'] == (dom,):\n"
              "                    slots = {'noun':noun, 'phrase':c['clause'].removeprefix('{0} ').format()}",
     'test': T + 'CrashTests.test_possessive_clause_under_every_renders_or_refuses_by_name'},
    {'id': 'template-slot-failure-escapes-as-a-crash', 'fix': 4,
     'obligation': 'a template that cannot be filled is a named refusal',
     'before': '    except (IndexError, KeyError, ValueError) as exc:\n        raise Refusal(f\'template-slot:',
     'after': '    except ValueError as exc:\n        raise Refusal(f\'template-slot:',
     'test': T + 'CrashTests.test_template_slot_failure_is_a_named_refusal'},
    {'id': 'question-frame-ignores-the-folded-clause', 'fix': 5,
     'obligation': 'the existential question frame is used only when the folded text begins "there exists"',
     'before': "        main=q['exists'].format(tail=plain.removeprefix('there exists ')) if plain.startswith('there exists ') else q['target'].format(plain=plain)",
     'after': "        main=q['exists'].format(tail=plain.removeprefix('there exists ')) if ctx.data['theory']!=TEMPORAL_THEORY or plain.startswith('there exists ') else q['target'].format(plain=plain)",
     'test': T + 'QuestionTests.test_question_frame_follows_the_folded_clause'},
    {'id': 'folded-question-not-unfolded-on-parse', 'fix': 5,
     'obligation': 'a question folded at its root parses back through the definition\'s unfolded forms',
     'before': '            for candidate in (t,*root_unfoldings(t,ctx)):',
     'after': '            for candidate in (t,):',
     'test': T + 'QuestionTests.test_question_frame_follows_the_folded_clause'},
    {'id': 'exactly-one-expanded-in-the-question', 'fix': 5,
     'obligation': 'the question rung keeps exists1 as one node in its counterexample task',
     'before': '    return negate(expand(n,ctx,derived=False))',
     'after': '    return negate(expand(n,ctx))',
     'test': T + 'QuestionTests.test_exactly_one_stays_unexpanded_in_the_question'},
    {'id': 'tree-budget-stop-does-not-name-its-limit', 'fix': 6,
     'obligation': 'a tree-budget stop is UNKNOWN and names MAX_NODES with its value',
     'before': "            raise Refusal(f'UNKNOWN:tree-budget MAX_NODES={max_nodes} nodes per tree exceeded')",
     'after': "            raise Refusal('UNKNOWN:tree-budget')",
     'test': T + 'LimitTests.test_budget_stop_is_unknown_and_names_the_limit'},
    {'id': 'admit-chooses-a-reading-beside-a-budget-stop', 'fix': 6,
     'obligation': 'a budget stop on any reading leaves the whole parse UNKNOWN',
     'before': "            if str(exc).startswith('UNKNOWN:'):\n                raise\n            reason=str(exc);continue",
     'after': "            reason=str(exc);continue",
     'test': T + 'LimitTests.test_budget_stop_is_unknown_and_names_the_limit'},
    {'id': 'nested-question-budget-stop-masked', 'fix': 6,
     'obligation': 'a budget stop inside the question parse is not reported as a question-task refusal',
     'before': "        except Refusal as exc:\n            if str(exc).startswith('UNKNOWN:'):\n                raise\n    if not valid:",
     'after': "        except Refusal:\n            pass\n    if not valid:",
     'test': T + 'LimitTests.test_budget_stop_is_unknown_and_names_the_limit'},
    {'id': 'exactly-one-expansion-unbounded', 'fix': 6,
     'obligation': 'the exists1 expansion is bounded by MAX_NODES and MAX_DEPTH like every expanded tree',
     'before': "        return bounded(('exists', v, dom, ('and', body, ('forall', w, dom, ('=>', other, ('=', ('var', w), ('var', v)))))))",
     'after': "        return ('exists', v, dom, ('and', body, ('forall', w, dom, ('=>', other, ('=', ('var', w), ('var', v))))))",
     'test': T + 'LimitTests.test_budget_stop_is_unknown_and_names_the_limit'},
    {'id': 'render-walks-an-unbounded-tree', 'fix': 6,
     'obligation': 'render bounds its input before any recursive walk',
     'before': '    bounded(n)  # every recursive walk below stays inside MAX_DEPTH and MAX_NODES\n',
     'after': '',
     'test': T + 'LimitTests.test_budget_stop_is_unknown_and_names_the_limit'},
    {'id': 'limit-table-default-disagrees', 'fix': 6,
     'obligation': 'the limits table records each limit\'s actual default',
     'before': "    'MAX_NODES': dict(default=MAX_NODES,",
     'after': "    'MAX_NODES': dict(default=MAX_NODES + 1,",
     'test': T + 'LimitTests.test_every_limit_has_operation_unit_and_reason'},
    {'id': 'caller-limit-ignored', 'fix': 6,
     'obligation': 'a limit set by the caller through limits(...) is the one applied',
     'before': '    return _LIMIT_OVERRIDES.get().get(name, globals()[name])',
     'after': '    return globals()[name]',
     'test': T + 'LimitTests.test_limits_are_caller_adjustable_and_fail_closed'},
    {'id': 'caller-limit-type-not-checked', 'fix': 6,
     'obligation': 'a caller limit must be a positive int',
     'before': '        if type(value) is not int or value < 1:',
     'after': '        if value is None:',
     'test': T + 'LimitTests.test_limits_are_caller_adjustable_and_fail_closed'},
    {'id': 'caller-limit-ceiling-not-checked', 'fix': 6,
     'obligation': 'a caller limit above its derived ceiling is refused',
     'before': '        if ceiling is not None and value > ceiling:',
     'after': '        if False:',
     'test': T + 'LimitTests.test_limits_are_caller_adjustable_and_fail_closed'},
    {'id': 'negated-choice-clause-admitted', 'fix': 'H5-E1',
     'obligation': 'a declared-choice clause under "not" is refused by name (keyword:not-any)',
     'before': "    if tag == 'not':\n        return 'not-any'\n",
     'after': "    if tag == 'not':\n        return None\n",
     'test': C + 'ChoiceKeywordTests.test_negated_choice_clause_is_refused_by_name'},
    {'id': 'choice-clause-in-the-if-part-admitted', 'fix': 'H5-E1',
     'obligation': 'a declared-choice clause in the "if" part of a conditional is refused by name (keyword:if-any)',
     'before': "    if tag == '=>':\n        return 'if-any'",
     'after': "    if tag == '=>':\n        return None",
     'test': C + 'ChoiceKeywordTests.test_choice_clause_in_the_if_part_is_refused_by_name'},
    {'id': 'choice-positions-not-checked', 'fix': 'H5-E1',
     'obligation': 'validate checks the positions of declared-choice clauses in every closed formula',
     'before': "    if env is None:\n        check_choice_positions(n, ctx)\n",
     'after': '',
     'test': C + 'ChoiceKeywordTests.test_negated_choice_clause_is_refused_by_name'},
    {'id': 'fold-into-a-refused-choice-position', 'fix': 'H5-E2',
     'obligation': 'the plain rung never folds a body back into a choice clause where the clause is refused',
     'before': "        if keyword and d.get('choice') is not None:\n            continue\n",
     'after': '',
     'test': C + 'FoldGuardTests.test_expanded_body_at_a_refused_position_is_printed_in_full'},
    {'id': 'unbounded-sign-in-a-text-admitted', 'fix': 'H5-E3',
     'obligation': 'the sign and keyword of unbounded choice in any text are refused by name (unbounded-choice)',
     'before': '        if token in (UNBOUNDED_GLYPH, UNBOUNDED_KEYWORD):',
     'after': '        if False:',
     'test': C + 'UnboundedChoiceTests.test_unbounded_choice_in_a_text_is_refused_by_name'},
    {'id': 'unbounded-choice-declaration-admitted', 'fix': 'H5-E3',
     'obligation': 'a context whose choice declares the unbounded sign or is not finite is refused by name',
     'before': "        if isinstance(choice, Mapping) and (choice.get('symbol') == UNBOUNDED_GLYPH or choice.get('finite') is not True):",
     'after': '        if False:',
     'test': C + 'UnboundedChoiceTests.test_context_declaring_unbounded_choice_is_refused_by_name'},
    {'id': 'unbounded-spelling-drifts-from-choice-py', 'fix': 'H5-E3',
     'obligation': 'the ladder spells finite and unbounded choice with choice.py\'s constants',
     'before': "CHOICE_GLYPH, UNBOUNDED_GLYPH, UNBOUNDED_KEYWORD, CHOICE_WORD = '⋔', '⊛', 'any_unbounded', 'any'",
     'after': "CHOICE_GLYPH, UNBOUNDED_GLYPH, UNBOUNDED_KEYWORD, CHOICE_WORD = '⋔', '⊛', 'unbounded_any', 'any'",
     'test': C + 'UnboundedChoiceTests.test_the_spellings_are_choice_py_constants'},
    {'id': 'any-outside-a-choice-clause-admitted', 'fix': 'H5-E4',
     'obligation': 'the word "any" outside the clause of a definition that declares choice is refused at load',
     'before': '        if CHOICE_WORD in lexicon_words(text) and not choice_clause:',
     'after': '        if False:',
     'test': C + 'AnyWordTests.test_any_outside_a_choice_clause_is_refused_at_load'},
    {'id': 'choice-clause-shape-not-checked', 'fix': 'H5-E4',
     'obligation': 'a choice clause starts with its subject slot and holds "any" but neither "not" nor "no"',
     'before': "        if (not isinstance(clause, str) or not clause.startswith('{0} ') or CHOICE_WORD not in words\n"
               "                or words & {'not', 'no'}):",
     'after': '        if not isinstance(clause, str):',
     'test': C + 'AnyWordTests.test_choice_clause_shape_is_refused_at_load'},
    {'id': 'choice-on-a-symbol-admitted', 'fix': 'H5-E4',
     'obligation': 'choice is declared on a definition only',
     'before': "        if 'choice' in s:\n            raise Refusal(f'context:choice-needs-definition:",
     'after': "        if False:\n            raise Refusal(f'context:choice-needs-definition:",
     'test': C + 'AnyWordTests.test_choice_clause_shape_is_refused_at_load'},
    {'id': 'choice-lifetime-not-checked', 'fix': 'H5-E4',
     'obligation': 'a choice declaration names a lifetime of the choice profile',
     'before': '                or choice.get(\'lifetime\') not in CHOICE_LIFETIMES):',
     'after': '                or False):',
     'test': C + 'AnyWordTests.test_choice_clause_shape_is_refused_at_load'},
    {'id': 'idiom-noun-equal-to-a-member-word-admitted', 'fix': 'LX1',
     'obligation': 'a unary predicate noun equal to a domain member word is refused at load',
     'before': "        if s.get('noun') and (domain := members.get(phrase_tokens(s['noun']))):",
     'after': "        if s.get('noun') and (domain := members.get(phrase_tokens(s['noun']))) and False:",
     'test': C + 'LexiconAdmissionTests.test_lx1_idiom_noun_equal_to_a_domain_member_is_refused'},
    {'id': 'sentence-case-collision-admitted', 'fix': 'LX3',
     'obligation': 'no capitalised first word of a sentence is another word that can begin a sentence',
     'before': '        if upper != word and upper in first:',
     'after': '        if False:',
     'test': C + 'LexiconAdmissionTests.test_lx3_sentence_case_that_does_not_round_trip_is_refused'},
    {'id': 'slot-glued-to-a-word-admitted', 'fix': 'LX4',
     'obligation': 'a clause slot never touches a word character or another slot',
     'before': '        if glued := glued_slot(clause):',
     'after': '        if glued := None:',
     'test': C + 'LexiconAdmissionTests.test_lx4_slot_glued_to_a_word_is_refused'},
    {'id': 'exactly-one-normal-form-unbounded', 'fix': 'budget',
     'obligation': 'the exists1 normal form stops at MAX_NODES as UNKNOWN (the defect of row exactly-one-expansion-unbounded, '
                   'caught by the normal-form test)',
     'before': "        return bounded(('exists', v, dom, ('and', body, ('forall', w, dom, ('=>', other, ('=', ('var', w), ('var', v)))))))",
     'after': "        return ('exists', v, dom, ('and', body, ('forall', w, dom, ('=>', other, ('=', ('var', w), ('var', v))))))",
     'test': C + 'NormalFormBudgetTests.test_nested_exactly_one_stops_at_the_node_budget'},
    {'id': 'downward-choice-position-admitted', 'fix': 'H5-E1 polarity',
     'obligation': 'a declared-choice clause below a downward argument ("at most k") is refused (keyword:any-downward)',
     'before': "    return 'any-downward' if sign == DOWNWARD else 'any-nonmonotone'",
     'after': "    return None if sign == DOWNWARD else 'any-nonmonotone'",
     'test': C + 'PolarityTests.test_downward_and_nonmonotone_positions_are_refused_by_name'},
    {'id': 'nonmonotone-choice-position-admitted', 'fix': 'H5-E1 polarity',
     'obligation': 'a declared-choice clause below a non-monotone argument ("exactly one", "if and only if") is refused',
     'before': "    return 'any-downward' if sign == DOWNWARD else 'any-nonmonotone'",
     'after': "    return 'any-downward' if sign == DOWNWARD else None",
     'test': C + 'PolarityTests.test_downward_and_nonmonotone_positions_are_refused_by_name'},
    {'id': 'comparison-sign-ignored', 'fix': 'H5-E1 polarity',
     'obligation': 'a comparison is downward in the side that must stay small (the monotonicity calculus)',
     'before': "    if tag in ('=>', '<', '<='):\n        return (DOWNWARD, UPWARD)[index]",
     'after': "    if tag in ('=>',):\n        return (DOWNWARD, UPWARD)[index]",
     'test': C + 'PolarityTests.test_downward_and_nonmonotone_positions_are_refused_by_name'},
    {'id': 'polarity-composed-wrongly', 'fix': 'H5-E1 polarity',
     'obligation': 'two downward signs compose to an upward polarity',
     'before': '    return DOWNWARD if signs.count(DOWNWARD) % 2 else UPWARD',
     'after': '    return DOWNWARD if DOWNWARD in signs else UPWARD',
     'test': C + 'PolarityTests.test_the_computed_polarity_and_the_licensing_rule'},
    {'id': 'reading-says-any-for-a-universal', 'fix': 'H5-E4 readings',
     'obligation': 'a registered reading says "any" only where its body uses a declared choice clause',
     'before': "            if (isinstance(text, str) and CHOICE_WORD in lexicon_words(text)\n",
     'after': "            if (False and isinstance(text, str) and CHOICE_WORD in lexicon_words(text)\n",
     'test': C + 'RegisteredReadingTests.test_a_reading_that_says_any_outside_a_declared_choice_is_refused_at_load'},
    {'id': 'choice-legend-missing', 'fix': 'choice legend',
     'obligation': 'the legend of a context that declares a choice says what "any" means',
     'before': "    choice=[CHOICE_LEGEND] if any(d.get('choice') is not None for _,d,_ in ctx.definitions) else []",
     'after': "    choice=[]",
     'test': C + 'LegendTests.test_choice_legend_line'},
)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def require(ok, message):
    if not ok:
        raise RuntimeError(message)


def check_machine():
    require(len(os.sched_getaffinity(0)) == 1, 'pin to one CPU with taskset -c CPU')
    require(os.nice(0) == NICE, 'run at nice 19')
    disk = os.statvfs('/')
    require(disk.f_bavail * disk.f_frsize >= MIN_FREE_BYTES, 'disk below the 6 GiB stop line')


def run_test(test):
    return subprocess.run([sys.executable, '-B', '-m', 'unittest', test], cwd=ZAL,
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args()
    check_machine()
    args.out.mkdir(parents=True, exist_ok=False)
    path = ROOT / LADDER
    original = path.read_bytes()
    qa_sources = (Path(__file__), ZAL / 'test_ladder_cnl_repairs.py', ZAL / 'test_ladder_choice_lexicon.py')
    (args.out / 'manifest.json').write_text(json.dumps({
        'qa_source_sha256': {p.name: sha(p.read_bytes()) for p in qa_sources},
        'production_source_sha256': {LADDER: sha(original)}, 'command': sys.argv}, indent=2) + '\n')
    # Resolve every anchor and compile every mutation before modifying the file.
    mutants = {}
    for row in DEFECTS:
        require(original.count(row['before'].encode()) == 1, 'ambiguous or missing mutation anchor: ' + row['id'])
        changed = original.replace(row['before'].encode(), row['after'].encode())
        compile(changed, str(path), 'exec')
        mutants[row['id']] = changed
    results = []
    for row in DEFECTS:
        check_machine()
        require(path.read_bytes() == original, 'production changed since preflight')
        try:
            path.write_bytes(mutants[row['id']])
            failed = run_test(row['test'])
            (args.out / (row['id'] + '.mutated.log')).write_bytes(failed.stdout)
            # A syntax, import or runtime error is not a caught semantic defect.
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
        print(json.dumps({k: record[k] for k in ('id', 'fix', 'caught', 'restored_byte_for_byte', 'restored_test_exit')}),
              flush=True)
        require(caught and restored and passing.returncode == 0, 'defect control failed: ' + row['id'])
    require(path.read_bytes() == original, 'production restoration mismatch')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
