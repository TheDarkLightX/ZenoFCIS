"""Quality grades: how far each catalogue entry's evidence goes, read off the evidence the entry shows.

A grade is a pure function of one entry's evidence items, so anyone can audit it against the entry. Only
established evidence counts (rechecked during the call, or a record whose binding to the current bytes was
verified during the call). Each level adds criteria to the level below:

0 not established  nothing current supports the entry's claim, or a check found a counterexample
1 example          a fixed example agrees; nothing exhaustive or proved
2 checked          the claim is checked exhaustively over its stated finite domain, or proved by a solver
3 tested           the same check was shown able to fail in the same run (it caught planted or known-wrong cases),
                   and the reference was not written with the implementation
4 assured          a second method that executes the claim independently agrees, and the entry's integration
                   obligations hold

The levels borrow from quality engineering. A check counts as a gauge only once it has been shown to detect a
defect (planted mutants, planted wrong kernels, negative controls, wrong plans), and a second method that executes
the claim with separately written code guards against an error common to the implementation and its check. Each
criterion's detail says what the second method shares with the first.

Composition operators, palettes and negative controls are not graded on this ladder; their record says why. Speed
is a separate attribute of kernels, read only from a timing host whose null and planted controls both passed. A
grade says how well an entry's stated claim is supported, within that claim's stated scope. It is not a ranking,
it grants no authority, and it says nothing about usefulness.
"""
from __future__ import annotations

LEVELS = ('not established', 'example', 'checked', 'tested', 'assured')
ESTABLISHED = {'rechecked-now', 'bound-record'}
MEANINGS = {
    0: 'Nothing current supports the claim, or a check found a counterexample.',
    1: 'A fixed example agrees; nothing exhaustive or proved.',
    2: 'Checked exhaustively over the stated finite domain, or proved by a solver, for its stated scope.',
    3: 'Checked by a check shown able to fail in the same run, against a reference not written with the '
       'implementation.',
    4: 'A second method that executes the claim independently agrees, and integration obligations hold.',
}
CRITERIA = {
    'example': 'A fixed example agrees with the expected output stored with it.',
    'checked': 'The claim is checked exhaustively over its finite domain, or proved by a solver.',
    'can-fail': 'The same check caught planted or known-wrong cases in the same run.',
    'independent-reference': 'The reference was not written with the implementation.',
    'second-method': 'A second method that executes the claim with separately written code agrees.',
    'larger-tests': 'The frozen larger experiment agrees: every applicable intended run matched the reference.',
    'calling-convention': 'The calling-convention obligations hold for the exact bytes.',
}


def _criterion(identifier, level, met, detail, action=None):
    value = {'id': identifier, 'level': level, 'met': met, 'detail': detail}
    if met is False and action:
        value['action'] = action
    return value


def _established(row, check, state):
    """The first established evidence item of `check` in `state`, else None."""
    for item in row['evidence']:
        if item['check'] == check and item['state'] == state and item['basis'] in ESTABLISHED:
            return item
    return None


def _why_not(row, check):
    """Why `check` establishes nothing: the state and reason of its item, or that it did not run."""
    for item in row['evidence']:
        if item['check'] == check:
            if item['basis'] not in ESTABLISHED:
                return f'{item["state"]}, basis {item["basis"]}: not evidence'
            return item['state'] + (': ' + item['reason'] if item.get('reason') else '')
    return 'did not run'


def _caught(item, nothing):
    """(met, detail) of the can-fail criterion from the controls an evidence item carries."""
    controls = (item or {}).get('controls')
    if item is None:
        return False, 'needs the check itself first'
    if not controls:
        return False, nothing
    caught, of = controls['caught'], controls['of']
    detail = f'{caught}' + ('' if of is None else f' of {of}') + ' ' + controls['what']
    return caught > 0 and (of is None or caught == of), detail


def _checked(row, check, state):
    item = _established(row, check, state)
    return item, _criterion('checked', 2, item is not None, item['scope'] if item else _why_not(row, check),
                            'recheck the entry and resolve the reason shown' if item is None else None)


def _goal(row):
    # A listing checks a plugin goal through its evaluation report; `show` reruns its search instead, and the larger
    # experiment, which only the report holds, still decides level 3.
    first = 'evaluation' if any(i['check'] == 'evaluation' for i in row['evidence']) else 'search'
    plugin = bool(row['links'].get('plugin')) or first == 'evaluation'
    item, checked = _checked(row, first, 'finite-checked')
    met, detail = _caught(item, 'no candidate plan was refuted on an observation; precondition refusals do not show '
                                'that a wrong answer would be caught')
    scan = _established(row, 'independent-scan', 'finite-checked')
    criteria = [checked,
                _criterion('can-fail', 3, met, detail,
                           'plant a wrong plan (a negative-control operator) that the whole-plan check must refute'),
                _criterion('independent-reference', 3, scan is not None,
                           'the registered host reference states each answer directly and uses none of the '
                           'composition operators; ' + ('a scan against separately written specifications qualifies '
                                                        'the same plans' if scan else
                                                        'the scan against separately written specifications: '
                                                        + _why_not(row, 'independent-scan')),
                           'rerun the unpruned independent scan and resolve the difference it reports')]
    if plugin:
        larger = _established(row, 'larger-tests', 'finite-checked')
        if larger:
            detail = larger['scope']
        elif first == 'search' and not any(i['check'] == 'larger-tests' for i in row['evidence']):
            detail = ('not read: the larger experiment is in the evaluation report, which a listing reads and `show` '
                      'does not')
        else:
            detail = _why_not(row, 'larger-tests')
        criteria.append(_criterion('larger-tests', 3, larger is not None, detail,
                                   'regenerate the evaluation report and resolve the runs it reports'))
    criteria.append(_criterion('second-method', 4, False,
                               'one evaluator executes every plan on one generated domain: the scan rechecks the '
                               'answers against separately written specifications, but runs the same plans on the '
                               'same cases with the same code',
                               'execute the plans with a separately written evaluator on an independently generated '
                               'domain'))
    return criteria


def _recipe(row):
    example = _established(row, 'fixture', 'example-agreement')
    finite = [i for i in row['evidence'] if i['check'] == 'finite']
    criteria = [_criterion('example', 1, example is not None,
                           example['scope'] if example else _why_not(row, 'fixture'), 'rerun the fixture')]
    if not finite:
        return criteria + [_criterion('checked', 2, False, 'no finite check is registered for this recipe',
                                      'register a finite check in recipe_checks.py: an enumerator, a reference and '
                                      'a mutant that must disagree')]
    item, checked = _checked(row, 'finite', 'finite-checked')
    met, detail = _caught(item, 'no mutant was checked')
    return criteria + [
        checked, _criterion('can-fail', 3, met, detail, 'add a mutant that the finite check must refute'),
        _criterion('independent-reference', 3, False,
                   'the reference ships in the same pinned module as the implementation and was written with it',
                   'write a reference outside the pinned module, for example a brute-force or definitional one')]


def _family(row):
    item, checked = _checked(row, 'finite', 'finite-checked')
    met, detail = _caught(item, 'no mutant was checked')
    reference = row['links'].get('reference') or {}
    return [checked,
            _criterion('can-fail', 3, met, detail, 'add mutants that the finite check must refute'),
            _criterion('independent-reference', 3, bool(reference.get('independence')),
                       (reference.get('independence') or 'no independence statement') + ' The reference loads with '
                       'an import whitelist of collections, fractions and itertools, so it cannot import the '
                       'implementation.', 'write the reference apart from the implementation and state how'),
            _criterion('second-method', 4, False, 'one method so far: exhaustive comparison with the reference',
                       'add a second method that executes the claim with separately written code: a solver proof, '
                       'or a property check on a larger domain')]


def _kernel(row):
    item, checked = _checked(row, 'decoded', 'decoded-machine-checked')
    met, detail = _caught(item, 'no planted wrong kernel was checked')
    target = row['contract'].get('target', '')
    x86 = target.startswith('x86_64')
    native = _established(row, 'native', 'native-tested')
    abi = _established(row, 'calling-convention', 'abi-qualified')
    if native:
        second = native['scope'] + '; the hardware runs the bytes and an integer evaluator computes the expected words, '
        second += ('so neither the ISA model nor the solver is involved. The expected words come from the machine-code '
                   "tool's own specification evaluator, the tool whose checker the first method uses, so the two "
                   'share its reading of the specification')
    elif x86:
        second = 'native execution: ' + _why_not(row, 'native')
    else:
        second = 'no RV64I execution on this host; the ISA model and the solver are the only method'
    return [checked,
            _criterion('can-fail', 3, met, detail,
                       'add a planted wrong kernel for this checker profile to catalogue/planted_kernels.json'),
            _criterion('independent-reference', 3, None,
                       "not applicable: the claim is the entry's own specification expression, which the decoded "
                       'check compares the bytes with directly, so there is no separate reference whose independence '
                       'could be shown. The ISA model is shared with the search that found the bytes; the second '
                       'method guards against that.'),
            _criterion('second-method', 4, native is not None, second,
                       'run it natively with the entry recheck (cli.py recheck --id ID)' if x86 else
                       'execute it on RV64I hardware or an emulator against the integer reference'),
            _criterion('calling-convention', 4, abi is not None,
                       abi['scope'] if abi else _why_not(row, 'calling-convention'),
                       'fix the obligations that failed, then recheck')]


def _idiom(row):
    item, checked = _checked(row, 'solver-64', 'solver-proved')
    met, detail = _caught(item, 'no negative control was checked')
    vectors = _established(row, 'concrete-64', 'vector-tested')
    return [checked,
            _criterion('can-fail', 3, met, detail, 'every negative-control idiom must be refuted; recheck them'),
            _criterion('independent-reference', 3, None,
                       'not applicable: the claim is the equation itself, which the solver checks directly'),
            _criterion('second-method', 4, vectors is not None,
                       vectors['scope'] if vectors else 'the 64-bit vector test: ' + _why_not(row, 'concrete-64'),
                       'evaluate both sides at 64 bits on vectors the precondition admits')]


GRADERS = {'goal': _goal, 'recipe': _recipe, 'family': _family, 'kernel': _kernel, 'idiom': _idiom}


def _level(criteria):
    """The highest level whose criteria, and those of every level below, are met or not applicable.

    Level 1 needs an example criterion; an entry without one reaches level 1 only through level 2."""
    level = 0
    for candidate in (1, 2, 3, 4):
        at = [item for item in criteria if item['level'] == candidate]
        if any(item['met'] is False for item in at):
            break
        if at:
            level = candidate
        elif candidate != 1:
            break
    return level


def _ungraded(name, detail, criteria=()):
    return {'level': None, 'name': name, 'detail': detail, 'criteria': list(criteria), 'next': None}


def speed(row):
    """A kernel's speed attribute: classified only when its timing host passed both calibration controls."""
    record = row['links'].get('speed')
    if record is None:
        return {'status': 'not-measured', 'detail': 'no calibrated paired timing of these exact bytes'}
    modes = dict(record['modes'])
    read = {mode: label for mode, label in modes.items() if label not in ('withheld', 'invalid')}
    if not read:  # each mode is read only when its own null and planted controls passed
        return {'status': 'withheld', 'modes': modes, 'campaign': record['campaign'],
                'detail': f'the timing host was {record["status"]}: a mode is read only when its null control reads '
                          'practically equivalent and its planted slowdown reads regressed'}
    return {'status': 'classified', 'modes': modes, 'campaign': record['campaign'],
            'detail': 'kernel time over GCC -O2 time on the recorded host, load, compiler and call ABI only, in the '
                      'modes whose controls passed: ' + ', '.join(sorted(read))}


def grade(row):
    """The quality record of one verified entry: level, name, criteria and the next unmet criterion."""
    kind = row['kind']
    if kind == 'operator':
        return _ungraded('component', 'A composition component: only whole plans are checked, so the goals that '
                                      'use it carry the grade.')
    if kind == 'palette':
        return _ungraded('measured', 'A search grammar: its quality is search effectiveness, recorded as a '
                                     'measurement rather than graded as correctness.')
    if kind == 'idiom' and row['contract'].get('expected') == 'refuted':
        item = _established(row, 'expected-counterexample', 'refuted')
        return _ungraded('negative control', 'A negative control must be refuted; it gauges the idiom checker.',
                         [_criterion('refuted', None, item is not None,
                                     item['scope'] if item else _why_not(row, 'expected-counterexample'))])
    criteria = GRADERS[kind](row)
    refuted = [item for item in row['evidence'] if item['state'] == 'refuted' and item['basis'] in ESTABLISHED]
    level = 0 if refuted else _level(criteria)
    unmet = next((item for item in sorted(criteria, key=lambda c: c['level']) if item['met'] is False), None)
    value = {'level': level, 'name': LEVELS[level], 'meaning': MEANINGS[level], 'criteria': criteria,
             'next': None if unmet is None else {'criterion': unmet['id'], 'level': unmet['level'],
                                                 'action': unmet.get('action')}}
    if refuted:
        value['blocked_by'] = f'{refuted[0]["check"]}: {refuted[0].get("reason") or refuted[0]["scope"]}'[:300]
        value['next'] = {'criterion': refuted[0]['check'], 'level': None,
                         'action': 'resolve the counterexample before anything else'}
    if kind == 'kernel':
        value['speed'] = speed(row)
    return value


def summarize(rows):
    """Grades by kind and the unmet criteria that hold entries back, most frequent first (a Pareto of gaps)."""
    by_grade, gaps = {}, {}
    for row in rows:
        quality = row.get('quality')
        if quality is None:
            continue
        bucket = by_grade.setdefault(row['kind'], {})
        bucket[quality['name']] = bucket.get(quality['name'], 0) + 1
        step = quality.get('next')
        if step:
            key = (row['kind'], step['criterion'], step['action'])
            gap = gaps.setdefault(key, {'kind': row['kind'], 'criterion': step['criterion'], 'level': step['level'],
                                        'action': step['action'], 'count': 0})
            gap['count'] += 1
    ordered = sorted(gaps.values(), key=lambda gap: (-gap['count'], gap['kind'], gap['criterion']))
    return {'by_grade': by_grade, 'gaps': ordered}
