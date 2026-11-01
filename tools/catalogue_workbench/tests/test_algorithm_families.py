"""Finitely checked algorithm families: descriptors, checks, pinning and refusals."""
import ast
import builtins
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import algorithm_families as families
from algorithm_families.pins import PINS
from algorithm_families.registry import FAMILIES

WORKBENCH = Path(__file__).resolve().parents[1]
PACKAGE = WORKBENCH / 'algorithm_families'
VOCABULARY = frozenset((
    'AlgorithmFamily', 'SequenceInput', 'SortedSequence', 'GraphInput', 'WeightedGraphInput', 'StringInput',
    'SetInput', 'GeometryInput', 'NumericInput', 'ExactIntegerArithmetic', 'ExactRationalArithmetic',
    'BooleanResult', 'PureFunction', 'Deterministic', 'PolynomialTime', 'ExponentialExactSolver',
    'StableOrder', 'PreservesOriginalIndex', 'CombinatorialGeneration'))
DESCRIPTOR_KEYS = {'schema', 'id', 'title', 'summary', 'syllabus', 'ontology_classes', 'contract', 'domain',
                   'implementation', 'reference', 'mutants', 'sources', 'authority'}
CONTRACT_KEYS = {'inputs', 'outputs', 'preconditions', 'postconditions', 'failure', 'ties', 'arithmetic',
                 'effects', 'termination', 'resources'}
CHECK_KEYS = {'schema', 'id', 'status', 'cases_checked', 'case_count', 'counterexample', 'mutants',
              'mutant_witnesses', 'mutants_refuted_by_exception', 'sources_sha256', 'scope', 'authority'}
IDENTIFIER = re.compile(r'^[a-z0-9]+(-[a-z0-9]+)*$')
FAST_FAMILY = 'gray-code-subsets'
# Mutants kept to show that an exception never counts as agreement: each raises on its first
# disagreeing case instead of returning a wrong value. Every other mutant returns a wrong value.
EXCEPTION_CONTROLS = {('quickselect', 'accepts-rank-equal-to-length'),
                      ('binary-heap-priority-queue', 'pop-on-empty-fails')}
RETURNED_VALUE_CONTROLS = 141  # 110 in the first 40 families and all 31 mutants of the ten added after them
UNSAFE_NAMES = {'__import__', 'exec', 'eval', 'compile', 'open', 'globals', 'locals', 'vars', 'input',
                'breakpoint', 'getattr', 'setattr', 'delattr', '__builtins__'}


def _syllabus():
    data = json.loads((WORKBENCH / 'catalogue' / 'syllabus_adm2.json').read_text())
    return {problem['id']: problem['category'] for problem in data['problems']}, \
        {category['title'] for category in data['categories']}


def _canonical(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=True, allow_nan=False)


def _pinned_modules(record):
    implementation_path, reference_path = record['implementation'][0], record['reference'][0]
    load = families._load
    return (load(implementation_path, (PACKAGE / implementation_path).read_bytes()),
            load(reference_path, (PACKAGE / reference_path).read_bytes()))


class DescriptorTests(unittest.TestCase):
    def test_every_descriptor_has_the_exact_schema(self):
        syllabus, _ = _syllabus()
        descriptors = families.families()
        self.assertEqual(len({d['id'] for d in descriptors}), len(descriptors))
        for d in descriptors:
            with self.subTest(family=d['id']):
                self.assertEqual(set(d), DESCRIPTOR_KEYS)
                self.assertEqual(d['schema'], 'zeno-fcis/algorithm-family/1')
                self.assertRegex(d['id'], IDENTIFIER)
                self.assertTrue(type(d['title']) is str and d['title'])
                self.assertTrue(type(d['summary']) is str and 0 < len(d['summary']) <= 300)
                self.assertTrue(d['syllabus'] and len(set(d['syllabus'])) == len(d['syllabus']))
                self.assertLessEqual(set(d['syllabus']), set(syllabus))
                self.assertIn('AlgorithmFamily', d['ontology_classes'])
                self.assertLessEqual(set(d['ontology_classes']), VOCABULARY)
                self.assertEqual(len(set(d['ontology_classes'])), len(d['ontology_classes']))
                self.assertEqual(set(d['contract']), CONTRACT_KEYS)
                for key, value in d['contract'].items():
                    if key in ('preconditions', 'postconditions'):
                        self.assertTrue(type(value) is list and value)
                        self.assertTrue(all(type(item) is str and item for item in value))
                    else:
                        self.assertTrue(type(value) is str and value, key)
                self.assertEqual(set(d['domain']), {'description', 'case_count'})
                self.assertTrue(type(d['domain']['description']) is str and d['domain']['description'])
                self.assertTrue(type(d['domain']['case_count']) is int and 0 < d['domain']['case_count'] <= 200000)
                self.assertEqual(set(d['implementation']), {'path', 'function', 'sha256'})
                self.assertEqual(set(d['reference']), {'path', 'function', 'sha256', 'independence'})
                self.assertTrue(d['reference']['independence'])
                for side, folder in (('implementation', 'sources/'), ('reference', 'references/')):
                    path = d[side]['path']
                    self.assertTrue(path.startswith(folder) and path.endswith('.py'))
                    self.assertTrue(d[side]['function'].isidentifier())
                    self.assertEqual(d[side]['sha256'], PINS[path])
                    self.assertEqual(hashlib.sha256((PACKAGE / path).read_bytes()).hexdigest(), PINS[path])
                self.assertGreaterEqual(len(d['mutants']), 2)
                self.assertTrue(all(set(m) == {'id', 'description'} and IDENTIFIER.match(m['id'])
                                    and m['description'] for m in d['mutants']))
                self.assertEqual(len({m['id'] for m in d['mutants']}), len(d['mutants']))
                self.assertTrue(d['sources'] and all(set(s) == {'citation'} and s['citation'] for s in d['sources']))
                self.assertEqual(d['authority'], 'none')
                self.assertEqual(json.loads(_canonical(d)), d)

    def test_families_cover_all_seven_categories_without_frozen_ids(self):
        syllabus, categories = _syllabus()
        descriptors = families.families()
        self.assertGreaterEqual(len(descriptors), 24)
        covered = {syllabus[identifier] for d in descriptors for identifier in d['syllabus']}
        self.assertEqual(covered, categories)
        snapshot = json.loads((WORKBENCH / 'core' / 'catalogue_snapshot.json').read_text())
        self.assertFalse({d['id'] for d in descriptors} & {entry['id'] for entry in snapshot['entries']})

    def test_descriptor_text_makes_no_unqualified_strength_claims(self):
        for d in families.families():
            text = _canonical({key: value for key, value in d.items() if key != 'sources'})
            with self.subTest(family=d['id']):
                self.assertIsNone(re.search(r'\b(optimal|optimality|proved|proven|novel)\b', text, re.I))

    def test_empty_pop_variant_description_matches_its_shortfall_on_the_domain(self):
        record = next(r for r in FAMILIES if r['id'] == 'binary-heap-priority-queue')
        implementation, reference = _pinned_modules(record)
        oracle = getattr(reference, record['reference'][1])
        shortfalls = set()
        for case in reference.cases():
            expected = oracle(*case)
            actual = implementation.mutant_pop_on_empty_unobserved(*case)
            if expected[0] != 'ok':
                self.assertEqual(actual, expected, case)
                continue
            # It drops exactly the ('empty',) observations: one per pop on an empty queue.
            self.assertEqual(actual, ('ok', tuple(o for o in expected[1] if o != ('empty',))), case)
            shortfalls.add(len(expected[1]) - len(actual[1]))
        self.assertEqual(shortfalls, set(range(8)))  # up to seven pops on an empty queue go unobserved
        descriptor = next(d for d in families.families() if d['id'] == record['id'])
        description = next(m['description'] for m in descriptor['mutants'] if m['id'] == 'pop-on-empty-unobserved')
        self.assertIn('every pop on an empty queue', description)
        self.assertTrue(description.endswith('one observation too few for each such pop.'), description)

    def test_descriptors_are_fresh_objects(self):
        first = families.families()
        first[0]['contract']['preconditions'].append('changed')
        first[0]['mutants'].clear()
        first[0]['domain']['case_count'] = -1
        self.assertEqual(families.families()[0]['domain']['case_count'], FAMILIES[0]['domain']['case_count'])
        self.assertTrue(families.families()[0]['mutants'])
        self.assertNotIn('changed', families.families()[0]['contract']['preconditions'])

    def test_pins_cover_exactly_the_shipped_files(self):
        shipped = {folder + '/' + path.name for folder in ('sources', 'references')
                   for path in (PACKAGE / folder).glob('*.py')}
        self.assertEqual(set(PINS), shipped)
        used = [record['implementation'][0] for record in FAMILIES] + [record['reference'][0] for record in FAMILIES]
        self.assertEqual(sorted(used), sorted(shipped))  # every file belongs to exactly one family

    def test_pinned_files_import_only_whitelisted_standard_modules(self):
        for relative in sorted(PINS):
            tree = ast.parse((PACKAGE / relative).read_text(), relative)
            with self.subTest(file=relative):
                for node in ast.walk(tree):
                    if isinstance(node, ast.Import):
                        self.assertLessEqual({alias.name for alias in node.names}, families.ALLOWED_IMPORTS)
                    elif isinstance(node, ast.ImportFrom):
                        self.assertEqual(node.level, 0)
                        self.assertIn(node.module, families.ALLOWED_IMPORTS)
                    elif isinstance(node, ast.Name):
                        self.assertNotIn(node.id, UNSAFE_NAMES)
                    elif isinstance(node, ast.Attribute):
                        self.assertFalse(node.attr.startswith('__'), node.attr)

    def test_references_never_import_or_name_implementations(self):
        implementation_modules = {Path(record['implementation'][0]).stem for record in FAMILIES}
        for record in FAMILIES:
            relative = record['reference'][0]
            tree = ast.parse((PACKAGE / relative).read_text(), relative)
            imported = {alias.name.split('.')[0] for node in ast.walk(tree) if isinstance(node, ast.Import)
                        for alias in node.names}
            imported |= {node.module.split('.')[0] for node in ast.walk(tree)
                         if isinstance(node, ast.ImportFrom) and node.module}
            with self.subTest(reference=relative):
                self.assertFalse(imported & (implementation_modules | {'sources', 'algorithm_families'}))
                self.assertNotIn(record['implementation'][1], {node.id for node in ast.walk(tree)
                                                               if isinstance(node, ast.Name)})

    def test_restricted_loader_refuses_imports_outside_the_whitelist(self):
        for code in (b'import os\n', b'import sources.heapsort\n', b'from . import heapsort\n',
                     b'from algorithm_families import check\n', b'__import__("sys")\n'):
            with self.subTest(code=code):
                with self.assertRaises(ImportError):
                    families._load('references/probe.py', code)


class BoundaryTests(unittest.TestCase):
    def assertNothingCompared(self, result, status):
        self.assertEqual(result['status'], status)
        self.assertEqual(result['cases_checked'], 0)
        self.assertIsNone(result['counterexample'])
        self.assertEqual(result['mutants'], {})
        self.assertEqual(result['mutant_witnesses'], {})
        self.assertEqual(result['mutants_refuted_by_exception'], [])
        self.assertEqual(result['authority'], 'none')
        self.assertEqual(set(result), CHECK_KEYS)

    def test_unknown_ids_refuse_without_reading_or_executing(self):
        class StringSubclass(str):
            pass
        for identifier in (None, 1, True, [], {}, '', 'nope', 'heapsort ', 'HEAPSORT',
                           StringSubclass('heapsort'), '../sources/heapsort.py', 'x' * 1000):
            with self.subTest(identifier=repr(identifier)[:40]):
                with patch.object(families, '_read') as reader, patch.object(families, '_load') as loader:
                    result = families.check(identifier)
                reader.assert_not_called()
                loader.assert_not_called()
                self.assertNothingCompared(result, 'refused')
                self.assertEqual(result['sources_sha256'], {})
                self.assertEqual(result['id'], identifier if type(identifier) is str and len(identifier) <= 128 else '')

    def test_tampered_byte_refuses_before_execution(self):
        record = next(r for r in FAMILIES if r['id'] == FAST_FAMILY)
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / 'copy'
            shutil.copytree(PACKAGE, root, ignore=shutil.ignore_patterns('__pycache__'))
            for relative in (record['implementation'][0], record['reference'][0]):
                target = root / relative
                original = target.read_bytes()
                changed = bytearray(original)
                changed[original.index(b'return')] ^= 0x20  # one byte: 'return' becomes 'Return'
                for content in (bytes(changed), original + b'\nraise RuntimeError("must not run")\n'):
                    with self.subTest(file=relative, size=len(content)):
                        target.write_bytes(content)
                        with patch.object(families, '_ROOT', root), patch.object(families, '_load') as loader:
                            result = families.check(FAST_FAMILY)
                        loader.assert_not_called()
                        self.assertNothingCompared(result, 'source-changed')
                        self.assertIn(relative, result['scope'])
                        self.assertEqual(result['sources_sha256'][relative],
                                         hashlib.sha256(content).hexdigest())
                target.write_bytes(original)
            with patch.object(families, '_ROOT', root):
                self.assertEqual(families.check(FAST_FAMILY)['status'], 'finite-checked')

    def test_missing_or_symlinked_file_refuses(self):
        record = next(r for r in FAMILIES if r['id'] == FAST_FAMILY)
        relative = record['reference'][0]
        for mode in ('missing', 'symlink'):
            with self.subTest(mode=mode), tempfile.TemporaryDirectory() as directory:
                root = Path(directory) / 'copy'
                shutil.copytree(PACKAGE, root, ignore=shutil.ignore_patterns('__pycache__'))
                target = root / relative
                target.unlink()
                if mode == 'symlink':
                    target.symlink_to(PACKAGE / relative)  # same bytes, but redirected
                with patch.object(families, '_ROOT', root), patch.object(families, '_load') as loader:
                    result = families.check(FAST_FAMILY)
                loader.assert_not_called()
                self.assertNothingCompared(result, 'source-changed')
                self.assertNotIn(relative, result['sources_sha256'])

    def test_declared_case_count_must_match_the_enumerated_domain(self):
        record = next(r for r in FAMILIES if r['id'] == FAST_FAMILY)
        for declared in (record['domain']['case_count'] - 1, record['domain']['case_count'] + 1):
            with self.subTest(declared=declared), patch.dict(record['domain'], {'case_count': declared}):
                result = families.check(FAST_FAMILY)
                self.assertNothingCompared(result, 'refused')
                self.assertEqual(result['case_count'], declared)

    def test_defective_pinned_files_refuse_instead_of_raising(self):
        record = next(r for r in FAMILIES if r['id'] == FAST_FAMILY)
        with patch.dict(record, {'mutants': record['mutants'] + (('not-defined', 'absent from the file'),)}):
            result = families.check(FAST_FAMILY)
        self.assertNothingCompared(result, 'refused')
        self.assertIn('AttributeError', result['scope'])

    def test_wrong_implementation_gives_mismatch_and_equal_mutant_gives_weak_domain(self):
        real_load = families._load

        def wrong_implementation(relative, data):
            module = real_load(relative, data)
            if relative.startswith('sources/'):
                module.gray_subsets = lambda n: ('ok', ((),))
            return module

        with patch.object(families, '_load', wrong_implementation):
            result = families.check(FAST_FAMILY)
        self.assertEqual(result['status'], 'mismatch')
        self.assertEqual(result['cases_checked'], result['case_count'])
        self.assertEqual(set(result['counterexample']), {'input', 'expected', 'actual'})
        self.assertNotEqual(result['counterexample']['expected'], result['counterexample']['actual'])

        def harmless_mutant(relative, data):
            module = real_load(relative, data)
            if relative.startswith('sources/'):
                module.mutant_binary_counting_order = module.gray_subsets
            return module

        with patch.object(families, '_load', harmless_mutant):
            result = families.check(FAST_FAMILY)
        self.assertEqual(result['status'], 'weak-domain')
        self.assertEqual(result['mutants']['binary-counting-order'], 'survived')
        self.assertEqual(result['mutants']['toggles-highest-bit'], 'refuted')
        self.assertIsNone(result['counterexample'])

    def test_a_raising_mutant_is_refuted_and_reported_separately(self):
        real_load = families._load

        def raising_mutant(relative, data):
            module = real_load(relative, data)
            if relative.startswith('sources/'):
                def mutant(n):
                    raise ValueError('planted')
                module.mutant_binary_counting_order = mutant
            return module

        plain = families.check(FAST_FAMILY)
        self.assertEqual(plain['mutants_refuted_by_exception'], [])
        self.assertNotIn('raising an exception', plain['scope'])
        with patch.object(families, '_load', raising_mutant):
            result = families.check(FAST_FAMILY)
        self.assertEqual(result['status'], 'finite-checked')  # the crash guard: raising is never agreement
        self.assertEqual(result['mutants']['binary-counting-order'], 'refuted')
        self.assertEqual(result['mutant_witnesses']['binary-counting-order']['actual'], {'raised': 'ValueError'})
        self.assertEqual(result['mutants_refuted_by_exception'], ['binary-counting-order'])
        self.assertIn('raising an exception', result['scope'])
        self.assertIn('binary-counting-order', result['scope'])
        self.assertEqual(set(result), CHECK_KEYS)

    def test_exceptions_never_count_as_agreement(self):
        self.assertFalse(families._agree((False, 'ValueError'), (False, 'ValueError')))
        self.assertFalse(families._agree((True, ('ok', 1)), (True, ('ok', True))))
        self.assertFalse(families._agree((True, ('ok', (1,))), (True, ('ok', [1]))))
        self.assertTrue(families._agree((True, ('ok', (1, None))), (True, ('ok', (1, None)))))

    def test_check_leaves_no_module_registration_or_path_change(self):
        before_path, before_modules = list(sys.path), set(sys.modules)
        families.check(FAST_FAMILY)
        self.assertEqual(sys.path, before_path)
        self.assertFalse({name for name in set(sys.modules) - before_modules if 'pinned' in name})
        self.assertIs(builtins.__import__, __import__)

    def test_relocated_copy_runs_in_a_fresh_interpreter(self):
        with tempfile.TemporaryDirectory() as directory:
            shutil.copytree(PACKAGE, Path(directory) / 'algorithm_families',
                            ignore=shutil.ignore_patterns('__pycache__'))
            command = ('import sys, algorithm_families as x; r = x.check("%s"); '
                       'sys.exit(0 if r["status"] == "finite-checked" else r)' % FAST_FAMILY)
            result = subprocess.run([sys.executable, '-B', '-c', command], cwd=directory,
                                    capture_output=True, text=True, timeout=60)
            self.assertEqual(result.returncode, 0, result.stderr)

    def test_command_line_exit_status_and_canonical_json(self):
        script = PACKAGE / 'check.py'
        good = subprocess.run([sys.executable, '-B', str(script), '--family', FAST_FAMILY],
                              capture_output=True, text=True, timeout=120)
        self.assertEqual(good.returncode, 0, good.stderr)
        results = json.loads(good.stdout)
        self.assertEqual([r['status'] for r in results], ['finite-checked'])
        self.assertEqual(good.stdout.strip(), _canonical(results))
        bad = subprocess.run([sys.executable, '-B', str(script), '--family', FAST_FAMILY, '--family', 'nope'],
                             capture_output=True, text=True, timeout=120)
        self.assertEqual(bad.returncode, 1)
        self.assertEqual([r['status'] for r in json.loads(bad.stdout)], ['finite-checked', 'refused'])


class FullCheckTests(unittest.TestCase):
    """Runs every family once (about a minute); the other tests reuse the results."""

    @classmethod
    def setUpClass(cls):
        cls.descriptors = {d['id']: d for d in families.families()}
        cls.results = families.check_all()

    def test_every_family_is_finite_checked(self):
        self.assertEqual([r['id'] for r in self.results], [record['id'] for record in FAMILIES])
        for result in self.results:
            descriptor = self.descriptors[result['id']]
            with self.subTest(family=result['id']):
                self.assertEqual(set(result), CHECK_KEYS)
                self.assertEqual(result['schema'], 'zeno-fcis/algorithm-family-check/1')
                self.assertEqual(result['status'], 'finite-checked', result['scope'])
                self.assertEqual(result['cases_checked'], descriptor['domain']['case_count'])
                self.assertEqual(result['case_count'], descriptor['domain']['case_count'])
                self.assertIsNone(result['counterexample'])
                self.assertEqual(list(result['mutants']), [m['id'] for m in descriptor['mutants']])
                self.assertEqual(set(result['mutants'].values()), {'refuted'})
                self.assertEqual(set(result['mutant_witnesses']), set(result['mutants']))
                self.assertEqual(result['sources_sha256'],
                                 {descriptor['implementation']['path']: descriptor['implementation']['sha256'],
                                  descriptor['reference']['path']: descriptor['reference']['sha256']})
                self.assertEqual(result['authority'], 'none')
                self.assertIn('Not a proof', result['scope'])
                self.assertLess(len(_canonical(result)), 65536)

    def test_returned_wrong_values_and_exceptions_are_counted_separately(self):
        raised, returned = set(), set()
        for result in self.results:
            for mutant_id, witness in result['mutant_witnesses'].items():
                actual = witness['actual']
                (raised if type(actual) is dict and set(actual) == {'raised'} else returned).add(
                    (result['id'], mutant_id))
        self.assertEqual(raised, EXCEPTION_CONTROLS)
        self.assertEqual(len(returned), RETURNED_VALUE_CONTROLS)
        for result in self.results:
            with self.subTest(family=result['id']):
                self.assertEqual(result['mutants_refuted_by_exception'],
                                 sorted(m for family, m in raised if family == result['id']))
                if result['mutants_refuted_by_exception']:
                    self.assertIn(', '.join(result['mutants_refuted_by_exception']), result['scope'])

    def test_rank_and_empty_pop_defects_also_have_returned_value_controls(self):
        witnesses = {r['id']: r['mutant_witnesses'] for r in self.results}
        self.assertEqual(witnesses['quickselect'].get('clamps-rank-equal-to-length'),
                         {'case_index': 4, 'input': [[0], 1], 'expected': ['reject', 'rank-out-of-range'],
                          'actual': ['ok', 0]})
        self.assertEqual(witnesses['binary-heap-priority-queue'].get('pop-on-empty-unobserved'),
                         {'case_index': 4, 'input': [[['pop']]], 'expected': ['ok', [['empty']]],
                          'actual': ['ok', []]})
        # The exception controls stay: the check must still refute a variant that raises.
        self.assertEqual(witnesses['quickselect']['accepts-rank-equal-to-length']['actual'],
                         {'raised': 'IndexError'})
        self.assertEqual(witnesses['binary-heap-priority-queue']['pop-on-empty-fails']['actual'],
                         {'raised': 'IndexError'})

    def test_the_guide_states_the_counts_of_this_check(self):
        cases = sum(result['cases_checked'] for result in self.results)
        mutants = sum(len(result['mutants']) for result in self.results)
        guide = ' '.join((WORKBENCH.parents[1] / 'docs' / 'CATALOGUE_WORKBENCH_28.md').read_text().split())
        for text in (f'holds {len(self.results)} families', f'{cases:,} cases in all',
                     f'Every one of the {mutants} deliberately wrong mutants',
                     f'{mutants - len(EXCEPTION_CONTROLS)} of them are refuted by returning a wrong value'):
            with self.subTest(text=text):
                self.assertIn(text, guide)

    def test_at_least_one_mutant_per_family_is_refuted(self):
        for result in self.results:
            with self.subTest(family=result['id']):
                self.assertIn('refuted', result['mutants'].values())

    def test_every_mutant_witness_is_the_first_genuine_disagreement(self):
        for record in FAMILIES:
            result = next(r for r in self.results if r['id'] == record['id'])
            self.assertTrue(result['mutant_witnesses'], record['id'])
            implementation, reference = _pinned_modules(record)
            last = max(witness['case_index'] for witness in result['mutant_witnesses'].values())
            cases = tuple(reference.cases())[:last + 1]
            oracle = getattr(reference, record['reference'][1])
            expected = [families._outcome(oracle, case) for case in cases]
            for mutant_id, witness in result['mutant_witnesses'].items():
                with self.subTest(family=record['id'], mutant=mutant_id):
                    index = witness['case_index']
                    self.assertEqual(families._json(cases[index]), witness['input'])
                    self.assertEqual(families._outcome_json(expected[index]), witness['expected'])
                    mutant = getattr(implementation, families.mutant_function(mutant_id))
                    outcomes = [families._outcome(mutant, case) for case in cases[:index + 1]]
                    self.assertEqual(families._outcome_json(outcomes[index]), witness['actual'])
                    self.assertFalse(families._agree(expected[index], outcomes[index]))
                    self.assertTrue(all(families._agree(want, got)
                                        for want, got in zip(expected[:index], outcomes[:index])))


if __name__ == '__main__':
    unittest.main()
