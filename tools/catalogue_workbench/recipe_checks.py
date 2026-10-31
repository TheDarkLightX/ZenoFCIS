"""Exhaustive finite checks for the recipe examples whose pinned module carries its own check definition.

Thirteen of the 24 recipe examples, in 5 of the 15 pinned modules, ship beside the implementation the reference
("oracle") function, a case enumerator with its expected case count, invalid inputs with their expected refusals,
additional edge cases and a deliberately wrong mutant, as written and reviewed with each family. The fixed-example
adapter never calls them. This module runs them through that adapter's own verified loader, so only pinned,
hash-checked bytes execute and a changed source refuses before anything runs. The reference lives in the same
pinned module as the implementation, so the evidence is exhaustive agreement on the stated finite domain with that
reference, not an independent reference and not an arbitrary-size proof.

From the repository root:
    python3 -B tools/catalogue_workbench/recipe_checks.py [--id RECIPE_ID]
Prints canonical JSON and exits 0 only when every selected recipe is finite-checked.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import known_recipe_examples as adapter  # noqa: E402

# recipe id -> (pinned module, family key in the module's FAMILIES table, or None for an explicit definition)
CHECKS = {
    'algo.lower-bound.v1': ('sequences', 'lower-bound'),
    'algo.stable-merge-sort.v1': ('sequences', 'stable-merge-sort'),
    'algo.prefix-range-sum.v1': ('sequences', 'prefix-range-sum'),
    'algo.maximum-subarray.v1': ('sequences', 'maximum-subarray'),
    'algo.bfs.v1': ('graphs', 'bfs'),
    'algo.topological-sort.v1': ('graphs', 'topological-sort'),
    'algo.dijkstra.v1': ('graphs', 'dijkstra'),
    'algo.kruskal-forest.v1': ('graphs', 'kruskal-forest'),
    'algo.lcs-length.v1': ('dynamic', 'lcs-length'),
    'algo.edit-distance.v1': ('dynamic', 'edit-distance'),
    'algo.zero-one-knapsack.v1': ('dynamic', 'zero-one-knapsack'),
    'algo.interval-scheduling.v1': ('greedy', 'interval-scheduling'),
    'algo.integer-power.v1': ('power', None),
}
SCOPE = ('Every case of the pinned module\'s own enumerator, compared with the reference function shipped in the same '
         'module, plus its invalid inputs, extra edge cases and a mutant that must disagree. Finite evidence only.')


def _module(name):
    """Load the verified bytes of one recipe module and its shared helper, exactly as the adapter does."""
    if not adapter._adapter_unchanged():
        raise ValueError('source_changed')
    verified = tuple((dependency, adapter._verified_bytes(dependency)) for dependency in adapter._dependencies(name))
    return adapter._load(verified)[name]


def _definition(module, key):
    if key is not None:
        family = getattr(module, 'FAMILIES')[key]
        return {'candidate': family['candidate'], 'oracle': family['oracle'], 'cases': family['cases'],
                'expected_count': family.get('expected_count'), 'mutant': family.get('mutant'),
                'negative_cases': tuple(family.get('negative_cases', ())),
                'invalid_cases': tuple(family.get('invalid_cases', ())),
                'additional_cases': tuple(family.get('additional_cases', ()))}
    # The power module defines its check as plain functions; its enumerator spans bases -8..8, exponents 0..12.
    return {'candidate': module.power, 'oracle': module.oracle, 'cases': module.cases, 'expected_count': 17 * 13,
            'mutant': module.mutant, 'negative_cases': (), 'invalid_cases': (), 'additional_cases': ()}


def _args(case):
    return case if type(case) is tuple else (case,)


def check(recipe_id):
    if recipe_id not in CHECKS:
        raise ValueError('no finite check is defined for this recipe')
    name, key = CHECKS[recipe_id]
    result = {'schema': 'zeno-fcis/recipe-finite-check/1', 'id': recipe_id, 'module': name, 'family': key,
              'status': 'source-changed', 'cases_checked': 0, 'expected_count': None, 'counterexample': None,
              'invalid_checked': 0, 'additional_checked': 0, 'mutant': 'not-run', 'scope': SCOPE, 'authority': 'none'}
    try:
        module = _module(name)
    except ValueError:
        return result
    definition = _definition(module, key)
    result['expected_count'] = definition['expected_count']
    candidate, oracle = definition['candidate'], definition['oracle']
    cases = 0
    for case in definition['cases']():
        cases += 1
        expected, actual = oracle(*_args(case)), candidate(*_args(case))
        if not adapter._same(actual, expected):
            result.update(status='mismatch', cases_checked=cases,
                          counterexample={'input': repr(case), 'expected': repr(expected), 'actual': repr(actual)})
            return result
    result['cases_checked'] = cases
    if definition['expected_count'] is not None and cases != definition['expected_count']:
        result['status'] = 'enumerator-count-differs'
        return result
    for case in definition['additional_cases']:
        expected, actual = oracle(*_args(case)), candidate(*_args(case))
        if not adapter._same(actual, expected):
            result.update(status='mismatch', counterexample={'input': repr(case), 'expected': repr(expected),
                                                             'actual': repr(actual)})
            return result
        result['additional_checked'] += 1
    for arguments, refusal in definition['invalid_cases']:
        actual = candidate(*_args(arguments))
        if not adapter._same(actual, refusal):
            result.update(status='mismatch', counterexample={'input': repr(arguments), 'expected': repr(refusal),
                                                             'actual': repr(actual)})
            return result
        result['invalid_checked'] += 1
    mutant = definition['mutant']
    if mutant is None:
        result['status'] = 'weak-domain'
        return result
    witnesses = list(definition['negative_cases']) or list(definition['cases']())
    refuted = any(not adapter._same(mutant(*_args(case)), oracle(*_args(case))) for case in witnesses)
    result['mutant'] = 'refuted' if refuted else 'survived'
    result['status'] = 'finite-checked' if refuted else 'weak-domain'
    if not adapter._adapter_unchanged():
        result['status'] = 'source-changed'
    return result


def check_all():
    return [check(recipe_id) for recipe_id in CHECKS]


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--id', choices=sorted(CHECKS))
    args = parser.parse_args(argv)
    results = [check(args.id)] if args.id else check_all()
    sys.stdout.write(json.dumps(results, sort_keys=True, indent=1) + '\n')
    return 0 if all(item['status'] == 'finite-checked' for item in results) else 1


if __name__ == '__main__':
    raise SystemExit(main())
