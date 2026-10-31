"""One inspectable index over every library the workbench can see.

Each source stays authoritative for its own entries; the index copies no verdicts. An entry says what it is, its
contract, which kinds of evidence exist for it, the exact command that rechecks that evidence now, and its place
in the declared syllabus. `recheck` runs those commands on request. Appearing here confers no authority: the
index never admits, publishes or ranks anything, and a missing fact stays unknown.

Sources:
- registered goals and composition operators: core.engine (closed finite grammar, whole-plan finite checks)
- recipe examples: known_recipe_examples (pinned sources, one fixed fixture each)
- algorithm families: algorithm_families (exhaustive comparison with an independent reference on a finite domain)
- machine kernels: test-data/machine-code/{kernels,memory-kernels,u256-kernels} (rechecked by the machine-code tool)
- idioms: test-data/machine-code/idioms (64-bit solver check and small-width exhaustive check)
- palettes: test-data/machine-code/palettes (search effectiveness measured at a recorded budget)
- syllabus: catalogue/syllabus_adm2.json (the declared denominator for coverage)
"""
from __future__ import annotations

import importlib
import json
from pathlib import Path
import re
import subprocess
import sys

from core import engine
import zal_adapter

HERE = Path(__file__).resolve().parent
WORKBENCH = HERE.parent
REPOSITORY = WORKBENCH.parents[1]
MACHINE = REPOSITORY / 'test-data' / 'machine-code'
SCHEMA = 'zeno-fcis/catalogue-entry/1'
KINDS = ('goal', 'operator', 'recipe', 'family', 'kernel', 'idiom', 'palette')
EVIDENCE_STATES = {
    'finite-checked': 'Exhaustive comparison with an independent reference over the stated finite domain only.',
    'example-agreement': 'One fixed fixture agreed with an independent hand-calculated expectation; not exhaustive.',
    'solver-proved': 'An SMT solver found no counterexample at the stated width; solver-attested, not a proof certificate.',
    'decoded-machine-checked': 'Exact bytes decoded and checked equivalent under the registered ISA model for all inputs.',
    'abi-qualified': 'Calling-convention obligations A-01 to A-07 hold for the exact bytes.',
    'native-tested': 'Executed on the checking host for the stated vectors; host-scoped, not a proof.',
    'measured': 'Search effectiveness measured at a recorded budget on one checker revision.',
    'refuted': 'A concrete counterexample exists; kept as a negative control.',
    'component-only': 'Executable component; only whole-plan checks decide correctness.',
}
NOT_CHECKED_AGAINST = ['owner-local-91-entry-idiom-catalogue']
KERNEL_DIRECTORIES = ('kernels', 'memory-kernels', 'u256-kernels')
# Syllabus placements of the existing goals and recipe examples. Only clear placements are listed.
GOAL_SYLLABUS = {'membership': ['adm2-14.2'], 'first-original-index': ['adm2-14.2'],
                 'batch-lower-bounds': ['adm2-14.2'], 'graph-reachability': ['adm2-15.5']}
RECIPE_SYLLABUS = {
    'algo.lower-bound.v1': ['adm2-14.2'], 'algo.stable-merge-sort.v1': ['adm2-14.1'], 'algo.bfs.v1': ['adm2-15.4'],
    'algo.topological-sort.v1': ['adm2-15.2'], 'algo.dijkstra.v1': ['adm2-15.4'],
    'algo.kruskal-forest.v1': ['adm2-15.3'], 'algo.lcs-length.v1': ['adm2-18.8'],
    'algo.edit-distance.v1': ['adm2-18.4'], 'algo.zero-one-knapsack.v1': ['adm2-13.10'],
    'algo.interval-scheduling.v1': ['adm2-14.9'], 'algo.integer-power.v1': ['adm2-13.9'],
    'upper_bound_sorted_integer_tuple': ['adm2-14.2'], 'equal_range_count_membership_composition': ['adm2-14.2'],
    'monotone-batch-lower-bound': ['adm2-14.2'], 'thresholded-unit-levenshtein': ['adm2-18.4'],
    'zero-one-bfs': ['adm2-15.4'], 'strong-components-condensation': ['adm2-15.1'],
    'bellman-ford-negative-weights': ['adm2-15.4']}
KERNEL_SYLLABUS = {'add128-x86': ['adm2-13.9'], 'add128-rv64i': ['adm2-13.9'], 'sub128-x86': ['adm2-13.9'],
                   'u256-add-x86': ['adm2-13.9'], 'u256-sub-x86': ['adm2-13.9'],
                   'u256-ult-x86': ['adm2-13.9'], 'u256-slt-x86': ['adm2-13.9']}
OPERATOR_CLASSES = {'values': ['SequenceInput'], 'pairs': ['SequenceInput', 'PreservesOriginalIndex'],
                    'optional_pair': ['SequenceInput', 'PreservesOriginalIndex'], 'batch': ['SequenceInput'],
                    'indexed_queries': ['SequenceInput', 'PreservesOriginalIndex'],
                    'ordered_queries': ['NondecreasingQueries'], 'ranked_queries': ['SequenceInput'],
                    'graph_queries': ['GraphInput'], 'adjacency_queries': ['GraphInput'], 'dag_queries': ['GraphInput'],
                    'reachability_index': ['GraphInput'], 'labelled_answers': ['GraphInput']}
# Positive-RL axioms used for explainable filtering. They relate vocabulary only; they establish no behavior.
AXIOMS = (('SortedSequence', 'SequenceInput'), ('NondecreasingQueries', 'SequenceInput'),
          ('WeightedGraphInput', 'GraphInput'), ('TargetX86_64', 'MachineTarget'), ('TargetRV64I', 'MachineTarget'),
          ('UnsignedModular64', 'ModularArithmetic'), ('SignedModular64', 'ModularArithmetic'),
          ('MachineKernel', 'CheckedArtifact'), ('MachineIdiom', 'CheckedArtifact'),
          ('AlgorithmFamily', 'AlgorithmicKnowledge'), ('RecipeExample', 'AlgorithmicKnowledge'),
          ('RegisteredGoal', 'AlgorithmicKnowledge'))
NAME = re.compile(r'[a-z0-9][a-z0-9._-]{0,127}')


class CatalogueError(ValueError):
    """A source entry is malformed or a request is outside the index."""


def _entry(kind, name, title, summary, contract, evidence, classes, syllabus=(), sources=(), links=None,
           dedup=None):
    if kind not in KINDS or type(name) is not str or not NAME.fullmatch(name):
        raise CatalogueError(f'invalid catalogue name for {kind}: {name!r}')
    for item in evidence:
        if item['state'] not in EVIDENCE_STATES:
            raise CatalogueError('unknown evidence state ' + repr(item['state']))
    return {'schema': SCHEMA, 'id': f'{kind}:{name}', 'kind': kind, 'title': title, 'summary': summary,
            'contract': contract, 'evidence': list(evidence), 'ontology_classes': sorted(set(classes)),
            'syllabus': sorted(set(syllabus)), 'sources': list(sources), 'links': links or {},
            'dedup': dedup or {'checked_against': [], 'not_checked_against': list(NOT_CHECKED_AGAINST)},
            'authority': 'none'}


def _evidence(state, scope, recheck=None):
    return {'state': state, 'meaning': EVIDENCE_STATES[state], 'scope': scope, 'recheck': recheck}


def _read_json(path):
    if path.is_symlink():
        raise CatalogueError('symlinked catalogue source refused: ' + path.name)
    return json.loads(path.read_text())


def _relative(path):
    resolved = path.resolve()
    if not resolved.is_relative_to(REPOSITORY.resolve()):
        raise CatalogueError('catalogue source outside the repository refused: ' + path.name)
    return str(resolved.relative_to(REPOSITORY.resolve()))


def syllabus():
    value = _read_json(HERE / 'syllabus_adm2.json')
    if value.get('schema') != 'zeno-fcis/catalogue-syllabus/1' or len(value.get('problems', ())) != 75:
        raise CatalogueError('syllabus identity invalid')
    return value


def _goal_entries():
    examples = {item['id']: item for item in zal_adapter.examples()}
    domains = engine.domains()
    rows = []
    for goal in engine.GOALS:
        rows.append(_entry(
            'goal', goal, examples[goal]['title'],
            'Registered host contract with an independent reference observation and an exhaustive finite domain; '
            'ZAL routes a request to it, and whole plans are checked case by case.',
            {'domain': domains[goal], 'routing': 'in-tree ZAL ontology classification (no behavioral authority)'},
            [_evidence('finite-checked', f'{domains[goal]["case_count"]} cases of the registered finite domain',
                       ['python3', '-B', 'tools/catalogue_workbench/cli.py', 'search', '--goal', goal])],
            ['RegisteredGoal', 'ExactIntegerArithmetic', 'PureFunction', 'Deterministic']
            + (['GraphInput'] if goal == 'graph-reachability' else ['SequenceInput']),
            GOAL_SYLLABUS.get(goal, ()),
            links={'plans': ['>'.join(plan) for plan in engine.plans(goal)]}))
    return rows


def _operator_entries():
    rows = []
    for operator in engine.executable_library():
        classes = ['CompositionOperator', 'PureFunction', 'Deterministic', 'ExactIntegerArithmetic']
        classes += OPERATOR_CLASSES.get(operator['input_type'], [])
        if any('ascending' in item for item in operator['requires']):
            classes.append('SortedSequence')
        if operator['negative_control']:
            classes.append('NegativeControl')
        rows.append(_entry(
            'operator', operator['id'].replace('_', '-'), operator['title'],
            'Typed composition primitive of the closed grammar' + (
                ' (a deliberate negative control)' if operator['negative_control'] else '') + '.',
            {'input_type': operator['input_type'], 'output_type': operator['output_type'],
             'requires': operator['requires'], 'ensures': operator['ensures']},
            [_evidence('component-only', 'used inside goals: ' + ', '.join(operator['example_ids']))],
            classes, links={'goals': operator['example_ids'], 'operator_id': operator['id']}))
    return rows


def _recipe_entries():
    import known_recipe_examples
    from known_recipe_examples._registry import RECIPES
    rationale = {record[0]: record[6] for record in RECIPES}
    rows = []
    import recipe_checks
    for row in known_recipe_examples.inventory():
        identifier = row['id']
        name = identifier.lower().replace('_', '-')
        evidence = [_evidence('example-agreement', 'one fixed fixture, status ' + row['status'],
                              ['python3', '-B', 'tools/catalogue_workbench/cli.py', 'recipe', '--id', identifier])]
        if identifier in recipe_checks.CHECKS:
            evidence.insert(0, _evidence(
                'finite-checked', "every case of the pinned module's own enumerator against the reference shipped "
                'in the same module, plus its invalid inputs and a mutant that must disagree',
                ['python3', '-B', 'tools/catalogue_workbench/recipe_checks.py', '--id', identifier]))
        rows.append(_entry(
            'recipe', name, identifier, rationale.get(identifier, ''),
            {'fixture': 'fixed-1', 'scope': row['scope']},
            evidence,
            ['RecipeExample', 'AlgorithmFamily', 'PureFunction', 'Deterministic'],
            RECIPE_SYLLABUS.get(identifier, ()), links={'recipe_id': identifier}))
    return rows


def _family_entries():
    try:
        families = importlib.import_module('algorithm_families')
    except ModuleNotFoundError:
        return [], 'absent'
    rows = []
    for family in families.families():
        rows.append(_entry(
            'family', family['id'], family['title'], family['summary'], family['contract'],
            [_evidence('finite-checked', family['domain']['description'],
                       ['python3', '-B', 'tools/catalogue_workbench/algorithm_families/check.py',
                        '--family', family['id']])],
            family['ontology_classes'], family['syllabus'], family['sources'],
            links={'implementation': family['implementation'], 'reference': family['reference'],
                   'mutants': [m['id'] for m in family['mutants']], 'case_count': family['domain']['case_count']},
            dedup={'checked_against': ['frozen recipe examples (by family scope)'],
                   'not_checked_against': list(NOT_CHECKED_AGAINST)}))
    return rows, 'loaded'


def _target_class(target):
    return 'TargetX86_64' if target.startswith('x86_64') else 'TargetRV64I'


def _kernel_entries():
    rows = []
    for directory in KERNEL_DIRECTORIES:
        folder = MACHINE / directory
        check = ['python3', '-B', '-m', 'tools.machine_code.run', 'library', 'check', '--dir', _relative(folder)]
        for path in sorted(folder.glob('*.json')):
            value = _read_json(path)
            problem = value['problem']
            target = problem['target']
            memory = 'memory' in target
            evidence = [_evidence('decoded-machine-checked', 'every input and admitted entry state, at the recorded cost',
                                  check),
                        _evidence('abi-qualified', 'obligations A-01 to A-07',
                                  ['python3', '-B', 'tools/test_machine_qualification_abi.py'] if directory != 'u256-kernels'
                                  else ['python3', '-B', 'tools/test_machine_code_u256.py'])]
            if target.startswith('x86_64'):
                evidence.append(_evidence('native-tested', 'edge and pseudo-random vectors on an x86-64 host',
                                          check + ['--native']))
            classes = ['MachineKernel', _target_class(target), 'UnsignedModular64', 'Deterministic',
                       'MemoryEffects' if memory else 'PureFunction']
            rows.append(_entry(
                'kernel', value['name'], value['name'], value['summary'],
                {'target': target, 'inputs': problem.get('inputs'), 'outputs': problem.get('outputs') or (
                    [problem['expression']] if 'expression' in problem else None),
                 'objective': problem.get('objective'), 'cost': value['cost'], 'palette_size': len(problem.get('grammar', ()))},
                evidence, classes, KERNEL_SYLLABUS.get(value['name'], ()),
                links={'file': _relative(path), 'code_hex': value['code_hex'], 'route': value['route']},
                dedup={'checked_against': ['register-kernel library (exact contract, Z3) at admission'],
                       'not_checked_against': list(NOT_CHECKED_AGAINST)}))
    return rows


def _idiom_entries():
    folder = MACHINE / 'idioms'
    if not folder.is_dir():
        return [], 'absent'
    rows = []
    for path in sorted(folder.glob('*.json')):
        value = _read_json(path)
        negative = value['kind'] == 'negative-control'
        check = ['python3', '-B', 'tools/catalogue_workbench/idioms.py', 'check', '--dir', _relative(folder)]
        evidence = ([_evidence('refuted', 'a 64-bit counterexample is expected and replayed', check)] if negative else
                    [_evidence('solver-proved', '64-bit words, under the stated precondition', check),
                     _evidence('finite-checked', 'every input at a small width (see the idiom check report)', check)])
        rows.append(_entry(
            'idiom', value['name'], value['name'], value['summary'],
            {'inputs': value['inputs'], 'lhs': value['lhs'], 'rhs': value['rhs'],
             'precondition': value.get('precondition'), 'parameters': value.get('parameters'),
             'expected': value['expected'], 'family': value['family']},
            evidence, value.get('ontology_classes', ['MachineIdiom']), value.get('syllabus', ()),
            value.get('sources', ()), links={'file': _relative(path)},
            dedup={'checked_against': ['idiom catalogue (semantic, Z3)'], 'not_checked_against': list(NOT_CHECKED_AGAINST)}))
    return rows, 'loaded'


def _palette_entries():
    folder = MACHINE / 'palettes'
    if not folder.is_dir():
        return [], 'absent'
    rows = []
    for path in sorted(folder.glob('*.json')):
        value = _read_json(path)
        outcomes = value.get('outcomes', [])
        reached = sum(1 for o in outcomes if o['status'] in ('reached-library-cost', 'below-library-cost'))
        rows.append(_entry(
            'palette', value['name'], value['name'], value['summary'],
            {'target': value['target'], 'family': value['family'], 'forms': len(value['forms']),
             'inputs': value.get('inputs'), 'outputs': value.get('outputs')},
            [_evidence('measured', f'reached the library cost on {reached} of {len(outcomes)} problems at the recorded budget',
                       ['python3', '-B', 'tools/catalogue_workbench/palettes.py', 'measure', '--palette', _relative(path),
                        '--out', 'NEW_FILE'])],
            ['Palette', _target_class(value['target'])],
            links={'file': _relative(path), 'reached': reached, 'measured_problems': len(outcomes)}))
    return rows, 'loaded'


def entries():
    """Every index entry, freshly derived from its sources."""
    families, family_status = _family_entries()
    idioms, idiom_status = _idiom_entries()
    palettes, palette_status = _palette_entries()
    rows = (_goal_entries() + _operator_entries() + _recipe_entries() + families + _kernel_entries() + idioms
            + palettes)
    seen = set()
    for row in rows:
        if row['id'] in seen:
            raise CatalogueError('duplicate catalogue id ' + row['id'])
        seen.add(row['id'])
    known = {problem['id'] for problem in syllabus()['problems']}
    for row in rows:
        unknown = set(row['syllabus']) - known
        if unknown:
            raise CatalogueError(f'{row["id"]} names unknown syllabus ids {sorted(unknown)}')
    return rows, {'families': family_status, 'idioms': idiom_status, 'palettes': palette_status}


STRONG = {'finite-checked', 'solver-proved', 'decoded-machine-checked'}


def coverage(rows=None):
    """Syllabus coverage: checked (some entry has finite, solver or machine evidence), example-only, or missing."""
    rows = entries()[0] if rows is None else rows
    value = syllabus()
    result = []
    for problem in value['problems']:
        tagged = [row for row in rows if problem['id'] in row['syllabus'] and row['kind'] != 'operator']
        states = {item['state'] for row in tagged for item in row['evidence']}
        status = 'checked' if states & STRONG else ('example-only' if tagged else 'missing')
        result.append(dict(problem, status=status, entries=sorted(row['id'] for row in tagged)))
    totals = {}
    for row in result:
        totals[row['status']] = totals.get(row['status'], 0) + 1
    by_category = {}
    for row in result:
        bucket = by_category.setdefault(row['category'], {'checked': 0, 'example-only': 0, 'missing': 0})
        bucket[row['status']] += 1
    return {'schema': 'zeno-fcis/catalogue-coverage/1', 'syllabus': value['syllabus'], 'citation': value['citation'],
            'denominator': len(result), 'totals': totals, 'by_category': by_category, 'problems': result,
            'scope': 'A syllabus status describes this index only. "checked" means at least one tagged entry has '
                     'finite, solver or machine evidence for its own stated scope, not that the whole problem is solved.'}


def summary(rows=None, sources=None):
    if rows is None:
        rows, sources = entries()
    by_kind, by_state, by_target = {}, {}, {}
    for row in rows:
        by_kind[row['kind']] = by_kind.get(row['kind'], 0) + 1
        for item in row['evidence']:
            by_state[item['state']] = by_state.get(item['state'], 0) + 1
        for name in ('TargetX86_64', 'TargetRV64I'):
            if name in row['ontology_classes']:
                key = f"{row['kind']}:{name}"
                by_target[key] = by_target.get(key, 0) + 1
    cover = coverage(rows)
    return {'schema': 'zeno-fcis/catalogue-summary/1', 'authority': 'none', 'sources': sources,
            'entries': len(rows), 'by_kind': by_kind, 'by_evidence_state': by_state, 'by_target': by_target,
            'coverage_totals': cover['totals'], 'denominator': cover['denominator'],
            'not_checked_against': list(NOT_CHECKED_AGAINST)}


def _ontology_source(batch, classes):
    lines = ['Ontology "zenofcis.catalogue.index" version 1.',
             'Description "Vocabulary relations for explainable catalogue filtering; no behavioral authority.".']
    lines += [f'Class "{name}".' for name in sorted(classes)]
    lines += [f'Individual "{row["id"]}".' for row in batch]
    lines += [f'Axiom "a{index}": every "{left}" is "{right}".' for index, (left, right) in enumerate(AXIOMS)]
    count = 0
    for row in batch:
        for name in row['ontology_classes']:
            lines.append(f'Fact "f{count}": "{row["id"]}" is "{name}".')
            count += 1
    return '\n'.join(lines) + '\n'


def query(required, kind=None):
    """Entries whose ZAL-derived classes include every required class, with an explanation per class."""
    if type(required) is not list or not 1 <= len(required) <= 8 or any(type(x) is not str for x in required):
        raise CatalogueError('required must be a list of 1 to 8 class names')
    if kind is not None and kind not in KINDS:
        raise CatalogueError('unknown kind')
    rows = [row for row in entries()[0] if kind is None or row['kind'] == kind]
    vocabulary = {name for row in rows for name in row['ontology_classes']} | {x for pair in AXIOMS for x in pair}
    unknown = sorted(set(required) - vocabulary)
    matches, unknown_rows = [], 0
    for start in range(0, len(rows), 100):
        batch = rows[start:start + 100]
        classes = {name for row in batch for name in row['ontology_classes']} | {x for pair in AXIOMS for x in pair}
        if len(classes) > 64:
            raise CatalogueError('ontology class limit exceeded for one batch')
        document = zal_adapter.parse_ontology_cnl(_ontology_source(batch, classes))
        classification = zal_adapter.classify_ontology(document)
        if classification['status'] != 'classified':
            raise CatalogueError('catalogue ontology did not classify: ' + classification['status'])
        for row in batch:
            derived = set(classification['types'].get(row['id'], ()))
            if set(required) <= derived:
                matches.append({'id': row['id'], 'kind': row['kind'], 'title': row['title'],
                                'explanation': {name: ('asserted' if name in row['ontology_classes'] else 'derived')
                                                for name in required}})
            else:
                unknown_rows += 1
    return {'schema': 'zeno-fcis/catalogue-query/1', 'required': required, 'kind': kind, 'matches': matches,
            'not_matched': unknown_rows, 'unknown_classes': unknown, 'authority': 'none',
            'scope': 'Classification by the in-tree ZAL positive-RL classifier over asserted vocabulary facts. An '
                     'entry that is not matched lacks a derivable fact (unknown), which is not evidence of the '
                     'opposite. Matching confers no behavioral authority.'}


def entry(identifier):
    for row in entries()[0]:
        if row['id'] == identifier:
            return row
    raise CatalogueError('unknown catalogue id')


def recheck(identifier, timeout=900):
    """Run the entry's first recheck command now and return its exit status and parsed output."""
    row = entry(identifier)
    commands = [item['recheck'] for item in row['evidence'] if item['recheck']]
    if not commands:
        raise CatalogueError(f'{identifier} has no standalone recheck; ' + row['evidence'][0]['meaning'])
    command = commands[0]
    if 'NEW_FILE' in command:
        raise CatalogueError('palette measurement needs an explicit fresh output file; run palettes.py measure')
    done = subprocess.run([sys.executable if part == 'python3' else part for part in command], cwd=REPOSITORY,
                          capture_output=True, text=True, timeout=timeout)
    try:
        output = json.loads(done.stdout)
    except json.JSONDecodeError:
        output = None
    if row['kind'] == 'kernel' and isinstance(output, dict):
        output = dict(output, kernels=[k for k in output.get('kernels', []) if k.get('name') == row['links']['file'].rsplit('/', 1)[-1][:-5]])
    return {'schema': 'zeno-fcis/catalogue-recheck/1', 'id': identifier, 'command': command, 'exit': done.returncode,
            'output': output, 'stderr_tail': done.stderr[-400:], 'authority': 'none',
            'scope': 'A fresh run of the listed command on this checkout and host; the index stores no verdict.'}
