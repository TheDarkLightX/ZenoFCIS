"""Unified catalogue index: closed entries, evidence re-established when listed, honest coverage, isolated source
failures, ZAL-derived filtering, single-entry rechecks and HTTP routes."""
import copy
import http.client
import json
import os
from pathlib import Path
import platform
import re
import shutil
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

import catalogue
import server
from server import WorkbenchServer

FIELDS = {'schema', 'id', 'kind', 'title', 'summary', 'contract', 'evidence', 'further_checks', 'ontology_classes',
          'syllabus', 'sources', 'links', 'dedup', 'authority'}


class IndexEntries(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows, cls.sources = catalogue.entries()

    def test_every_entry_is_closed_unique_and_carries_no_authority(self):
        ids = [row['id'] for row in self.rows]
        self.assertEqual(len(ids), len(set(ids)))
        known = {problem['id'] for problem in catalogue.syllabus()['problems']}
        for row in self.rows:
            with self.subTest(entry=row['id']):
                self.assertEqual(set(row), FIELDS)
                self.assertEqual(row['schema'], catalogue.SCHEMA)
                self.assertEqual(row['authority'], 'none')
                self.assertIn(row['kind'], catalogue.KINDS)
                self.assertTrue(row['id'].startswith(row['kind'] + ':'))
                self.assertTrue(row['evidence'])
                for item in row['evidence']:
                    self.assertIn(item['state'], catalogue.EVIDENCE_STATES)
                    self.assertIn(item['basis'], catalogue.BASES)
                    self.assertEqual(item['meaning'], catalogue.EVIDENCE_STATES[item['state']])
                self.assertTrue(set(row['syllabus']) <= known)
                self.assertIn('owner-local-91-entry-idiom-catalogue', row['dedup']['not_checked_against'])

    def test_every_source_loaded_without_refused_files(self):
        self.assertEqual(set(self.sources), {'goals', 'operators', 'recipes', 'families', 'kernels', 'idioms',
                                             'palettes'})
        for name, status in self.sources.items():
            with self.subTest(source=name):
                self.assertEqual(status, {'status': 'loaded', 'refused_files': []})

    def test_listed_evidence_is_rechecked_or_bound_never_merely_present(self):
        bases = {(row['kind'], item['basis']) for row in self.rows for item in row['evidence']}
        self.assertEqual({basis for kind, basis in bases if kind == 'kernel'}, {'rechecked-now'} | (
            {'recorded'} if any(i['state'] == 'measured' for r in self.rows if r['kind'] == 'kernel'
                                for i in r['evidence']) else set()))
        self.assertEqual({basis for kind, basis in bases if kind in ('family', 'idiom')}, {'bound-record'})
        self.assertEqual({basis for kind, basis in bases if kind == 'operator'}, {'declared'})
        self.assertEqual({basis for kind, basis in bases if kind == 'palette'}, {'recorded'})
        for row in self.rows:
            for item in row['evidence']:
                if item['basis'] == 'declared':
                    self.assertNotIn(item['state'], catalogue.STRONG, row['id'])

    def test_kernel_entries_mirror_the_library_files_and_were_rechecked(self):
        files = sorted(path.stem for directory in catalogue.KERNEL_DIRECTORIES
                       for path in (catalogue.MACHINE / directory).glob('*.json'))
        kernels = [row for row in self.rows if row['kind'] == 'kernel']
        self.assertEqual(sorted(row['id'].split(':', 1)[1] for row in kernels), files)
        for row in kernels:
            self.assertEqual(row['evidence'][0]['state'], 'decoded-machine-checked')
            self.assertEqual(row['evidence'][0]['basis'], 'rechecked-now')
            self.assertTrue(row['further_checks'])

    def test_kernel_signedness_follows_the_specification(self):
        classes = {row['id']: set(row['ontology_classes']) for row in self.rows if row['kind'] == 'kernel'}
        self.assertIn('SignedModular64', classes['kernel:smax-x86'])
        self.assertNotIn('UnsignedModular64', classes['kernel:smax-x86'])
        self.assertIn('UnsignedModular64', classes['kernel:umax-x86'])
        self.assertNotIn('SignedModular64', classes['kernel:umax-x86'])
        self.assertTrue({'SignedModular64', 'UnsignedModular64'} <= classes['kernel:add64-x86'])

    def test_goals_operators_recipes_families_and_idioms_have_their_counts(self):
        kinds = {}
        for row in self.rows:
            kinds[row['kind']] = kinds.get(row['kind'], 0) + 1
        self.assertEqual(kinds['goal'], 4)
        self.assertEqual(kinds['operator'], 28)
        self.assertEqual(kinds['recipe'], 24)
        self.assertEqual(kinds['family'], 40)
        self.assertEqual(kinds['idiom'], 133)
        self.assertNotIn('AlgorithmFamily', {c for r in self.rows if r['kind'] == 'recipe' for c in r['ontology_classes']})
        controls = [row for row in self.rows if 'NegativeControl' in row['ontology_classes']]
        self.assertTrue(any(row['id'] == 'operator:graph-vertex-identity-control' for row in controls))

    def test_summary_counts_agree_with_entries(self):
        value = catalogue.summary(self.rows, self.sources)
        self.assertEqual(value['entries'], len(self.rows))
        self.assertEqual(sum(value['by_kind'].values()), len(self.rows))
        self.assertEqual(sum(value['by_basis'].values()), sum(len(row['evidence']) for row in self.rows))
        self.assertEqual(value['denominator'], 75)
        self.assertEqual(sum(value['coverage_totals'].values()), 75)
        self.assertEqual(value['authority'], 'none')


def page_coverage_rule_gaps(app):
    """Where the workbench page's copy of the coverage rule differs from the index: its evidence sets must equal
    catalogue.STRONG and catalogue.ESTABLISHED, and its coverage note must state that an entry with a failed check
    counts for nothing."""
    gaps = []
    for name, expected in (('STRONG_EVIDENCE', catalogue.STRONG), ('ESTABLISHED_BASIS', catalogue.ESTABLISHED)):
        match = re.search(rf'const {name} = new Set\(\[([^\]]*)\]\);', app)
        if match is None or set(json.loads(f'[{match.group(1)}]')) != expected:
            gaps.append(name)
    note = re.search(r'\$\("unified-coverage-note"\)\.textContent=`([^`]*)`', app)
    if note is None or not all(phrase in note.group(1) for phrase in (
            'any refuted, not established or stale check from this load counts for nothing',
            "a negative control's expected refutation excepted")):
        gaps.append('coverage note')
    return gaps


class Coverage(unittest.TestCase):
    def row(self, identifier, kind, state, syllabus, basis='rechecked-now'):
        return {'id': identifier, 'kind': kind, 'syllabus': [syllabus], 'evidence': [{'state': state, 'basis': basis}]}

    def test_status_rule_counts_only_established_evidence(self):
        rows = [self.row('recipe:a', 'recipe', 'example-agreement', 'adm2-14.1'),
                self.row('family:b', 'family', 'finite-checked', 'adm2-14.2', 'bound-record'),
                self.row('operator:c', 'operator', 'component-only', 'adm2-14.3', 'declared'),
                self.row('family:d', 'family', 'finite-checked', 'adm2-14.4', 'declared'),
                self.row('family:e', 'family', 'stale', 'adm2-14.5', 'bound-record'),
                self.row('idiom:f', 'idiom', 'refuted', 'adm2-14.6'),
                self.row('kernel:g', 'kernel', 'measured', 'adm2-14.7', 'recorded')]
        value = catalogue.coverage(rows)
        status = {p['id']: p['status'] for p in value['problems']}
        self.assertEqual(status['adm2-14.1'], 'example-only')
        self.assertEqual(status['adm2-14.2'], 'checked')
        self.assertEqual(status['adm2-14.3'], 'missing')  # operators never cover a syllabus problem
        self.assertEqual(status['adm2-14.4'], 'missing')  # declared evidence is not evidence
        self.assertEqual(status['adm2-14.5'], 'missing')  # stale evidence is not evidence
        self.assertEqual(status['adm2-14.6'], 'missing')  # a refuted control is not an example
        self.assertEqual(status['adm2-14.7'], 'missing')  # a measurement is not correctness evidence
        self.assertEqual(value['denominator'], 75)
        self.assertIn('not that the whole problem is solved', value['scope'])

    def test_an_entry_with_a_failed_item_counts_for_nothing(self):
        def mixed(identifier, kind, states, syllabus, contract=None):
            row = {'id': identifier, 'kind': kind, 'syllabus': [syllabus],
                   'evidence': [{'state': state, 'basis': basis} for state, basis in states]}
            if contract is not None:
                row['contract'] = contract
            return row
        rows = [mixed('idiom:a', 'idiom', [('refuted', 'bound-record'), ('finite-checked', 'bound-record')],
                      'adm2-14.1', {'expected': 'holds'}),
                mixed('recipe:b', 'recipe', [('finite-checked', 'bound-record'), ('refuted', 'rechecked-now')],
                      'adm2-14.2'),
                mixed('idiom:c', 'idiom', [('not-established', 'rechecked-now'), ('finite-checked', 'rechecked-now')],
                      'adm2-14.3', {'expected': 'holds'}),
                mixed('recipe:d', 'recipe', [('stale', 'bound-record'), ('example-agreement', 'rechecked-now')],
                      'adm2-14.4'),
                # A failed entry never hides a passing one on the same problem.
                mixed('recipe:e', 'recipe', [('finite-checked', 'bound-record'), ('refuted', 'rechecked-now')],
                      'adm2-14.5'),
                mixed('family:f', 'family', [('finite-checked', 'bound-record')], 'adm2-14.5'),
                # A negative control's expected refutation does not disqualify it.
                mixed('idiom:g', 'idiom', [('refuted', 'bound-record'), ('finite-checked', 'bound-record')],
                      'adm2-14.6', {'expected': 'refuted'}),
                # Only established items can disqualify: a stale recorded measurement does not.
                mixed('kernel:h', 'kernel', [('decoded-machine-checked', 'rechecked-now'), ('stale', 'recorded')],
                      'adm2-14.7')]
        status = {p['id']: p['status'] for p in catalogue.coverage(rows)['problems']}
        self.assertEqual(status['adm2-14.1'], 'missing')  # 64-bit refuted, small width held
        self.assertEqual(status['adm2-14.2'], 'missing')  # recorded finite check held, fixture refuted
        self.assertEqual(status['adm2-14.3'], 'missing')  # 64-bit inconclusive
        self.assertEqual(status['adm2-14.4'], 'missing')  # stale record beside an agreeing example
        self.assertEqual(status['adm2-14.5'], 'checked')
        self.assertEqual(status['adm2-14.6'], 'checked')
        self.assertEqual(status['adm2-14.7'], 'checked')

    def test_an_identity_refuted_at_64_bits_does_not_cover_its_problem(self):
        value = {'kind': 'identity'}
        result = {'z3_64': 'refuted', 'witness': {'x': 256}, 'verdict_matches_expected': False,
                  'exhaustive': {'status': 'holds', 'width': 8, 'inputs_checked': 256}}
        evidence = catalogue._idiom_evidence(result, value, ['check'], 'bound-record')
        self.assertEqual([item['state'] for item in evidence], ['refuted', 'finite-checked'])
        row = {'id': 'idiom:x', 'kind': 'idiom', 'syllabus': ['adm2-18.3'], 'evidence': evidence,
               'contract': {'expected': 'holds'}}
        status = {p['id']: p['status'] for p in catalogue.coverage([row])['problems']}
        self.assertEqual(status['adm2-18.3'], 'missing')
        row['evidence'] = catalogue._idiom_evidence(dict(result, z3_64='holds', witness=None), value, ['check'],
                                                    'bound-record')
        status = {p['id']: p['status'] for p in catalogue.coverage([row])['problems']}
        self.assertEqual(status['adm2-18.3'], 'checked')

    def test_the_workbench_page_states_the_same_rule(self):
        app = (Path(catalogue.__file__).resolve().parents[1] / 'web' / 'app.js').read_text()
        self.assertEqual(page_coverage_rule_gaps(app), [])
        # Planted: the note without the failed-entry sentence, and a page set that drifted from the index.
        sentence = ' An entry with any refuted, not established or stale check from this load counts for nothing'
        self.assertIn(sentence, app)
        self.assertEqual(page_coverage_rule_gaps(app.replace(sentence, '')), ['coverage note'])
        drifted = app.replace('"rechecked-now","bound-record"]', '"rechecked-now","bound-record","recorded"]', 1)
        self.assertEqual(page_coverage_rule_gaps(drifted), ['ESTABLISHED_BASIS'])

    def test_unknown_syllabus_id_refuses(self):
        bad = dict(catalogue.entries(['goal'])[0][0], syllabus=['adm2-99.9'])
        with patch.object(catalogue, '_goal_entries', return_value=([bad], [])):
            with patch.object(catalogue, 'LOADERS', (('goal', 'goals', catalogue._goal_entries),)):
                with self.assertRaisesRegex(catalogue.CatalogueError, 'unknown syllabus'):
                    catalogue.entries()


class SourceChanges(unittest.TestCase):
    """The index must never present evidence for bytes it did not check (review finding 1)."""

    def test_a_changed_recipe_source_turns_its_evidence_stale_and_leaves_coverage(self):
        import known_recipe_examples as adapter
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp) / 'copy'
            shutil.copytree(adapter._ROOT, root, ignore=shutil.ignore_patterns('__pycache__'))
            target = root / 'sources' / 'dynamic.py'
            target.write_bytes(target.read_bytes() + b'\n# changed\n')
            with patch.object(adapter, '_ROOT', root):
                rows = catalogue.entries(['recipe'])[0]
        row = next(r for r in rows if r['id'] == 'recipe:algo.lcs-length.v1')
        self.assertEqual([item['state'] for item in row['evidence']], ['stale', 'stale'])
        self.assertIn('sources/dynamic.py', row['evidence'][0]['reason'])
        status = {p['id']: p['status'] for p in catalogue.coverage(rows)['problems']}
        self.assertEqual(status['adm2-18.8'], 'missing')

    def test_a_kernel_with_wrong_bytes_is_refuted_not_listed_as_checked(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp) / 'machine-code'
            (root / 'kernels').mkdir(parents=True)
            value = json.loads((catalogue.MACHINE / 'kernels' / 'add128-x86.json').read_text())
            value['code_hex'] = '4889f8c3'  # mov rax, rdi; ret: the wrong function for this contract
            (root / 'kernels' / 'add128-x86.json').write_text(json.dumps(value))
            with patch.object(catalogue, 'MACHINE', root), patch.object(catalogue, 'REPOSITORY', Path(temp)):
                rows, status = catalogue.entries(['kernel'])
        self.assertEqual(status['kernels'], {'status': 'loaded', 'refused_files': []})
        row = rows[0]
        self.assertNotEqual(row['evidence'][0]['state'], 'decoded-machine-checked')
        self.assertIn(row['evidence'][0]['state'], ('refuted', 'not-established'))

    def test_a_changed_family_file_makes_its_record_stale(self):
        import algorithm_families
        root = Path(algorithm_families.__file__).resolve().parent
        record = json.loads(catalogue.RECORD.read_text())
        family = record['families']['heapsort']
        forged = copy.deepcopy(record)
        label = sorted(family['inputs_sha256'])[0]
        forged['families']['heapsort']['inputs_sha256'][label] = '0' * 64
        with patch.object(catalogue, '_record', return_value=forged):
            rows = catalogue.entries(['family'])[0]
        row = next(r for r in rows if r['id'] == 'family:heapsort')
        self.assertEqual(row['evidence'][0]['state'], 'stale')
        self.assertIn(label, row['evidence'][0]['reason'])
        self.assertTrue((root / 'sources').is_dir())

    def test_a_changed_shared_checker_makes_every_idiom_record_stale(self):
        record = json.loads(catalogue.RECORD.read_text())
        forged = copy.deepcopy(record)
        forged['shared_inputs_sha256']['idioms']['z3'] = 'another-version'
        with patch.object(catalogue, '_record', return_value=forged):
            rows = catalogue.entries(['idiom'])[0]
        self.assertTrue(rows)
        self.assertEqual({item['state'] for row in rows for item in row['evidence']}, {'stale'})

    def test_a_missing_record_is_stale_not_presented_as_checked(self):
        with patch.object(catalogue, '_record', return_value=None):
            rows = catalogue.entries(['family'])[0]
        self.assertEqual({item['state'] for row in rows for item in row['evidence']}, {'stale'})

    def test_one_broken_source_never_hides_the_others(self):
        with patch.object(catalogue, '_palette_entries', side_effect=KeyError('broken')):
            with patch.object(catalogue, 'LOADERS', tuple(
                    (kind, name, catalogue._palette_entries if kind == 'palette' else loader)
                    for kind, name, loader in catalogue.LOADERS if kind in ('goal', 'palette'))):
                rows, status = catalogue.entries(['goal', 'palette'])
        self.assertEqual(status['palettes']['status'], 'refused')
        self.assertIn('broken', status['palettes']['reason'])
        self.assertEqual(len(rows), 4)

    def test_a_malformed_kernel_file_is_refused_alone(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp) / 'machine-code'
            (root / 'kernels').mkdir(parents=True)
            shutil.copyfile(catalogue.MACHINE / 'kernels' / 'abs-x86.json', root / 'kernels' / 'abs-x86.json')
            (root / 'kernels' / 'zz-bad.json').write_text('{"name": "zz-bad"}')
            os.symlink(catalogue.MACHINE / 'kernels' / 'add64-x86.json', root / 'kernels' / 'add64-x86.json')
            with patch.object(catalogue, 'MACHINE', root), patch.object(catalogue, 'REPOSITORY', Path(temp)):
                rows, status = catalogue.entries(['kernel'])
        self.assertEqual([row['id'] for row in rows], ['kernel:abs-x86'])
        refused = {item['file'] for item in status['kernels']['refused_files']}
        self.assertEqual(refused, {'machine-code/kernels/zz-bad.json', 'machine-code/kernels/add64-x86.json'})

    def test_source_outside_the_repository_refuses(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / 'kernels').mkdir()
            with patch.object(catalogue, 'MACHINE', root):
                with self.assertRaisesRegex(catalogue.CatalogueError, 'outside the repository'):
                    catalogue._kernel_entries(True)
                status = catalogue.entries(['kernel'])[1]
        self.assertEqual(status['kernels']['status'], 'refused')


class PluginGoals(unittest.TestCase):
    """The plugin goals' evidence follows what their bound workload report says, and `show` reruns them."""

    @classmethod
    def setUpClass(cls):
        cls.report = server.workload_report()

    def listed(self, report, goal):
        with patch.object(server, 'workload_report', return_value=report):
            rows = catalogue._goal_entries(True, goal)[0]
        self.assertEqual(len(rows), 1)
        return rows[0]

    def test_the_committed_report_is_a_finite_check_scoped_to_the_host_domain(self):
        domains = catalogue.engine.domains()
        for goal in ('batch-lower-bounds', 'graph-reachability'):
            with self.subTest(goal=goal):
                record = self.report['goals'][goal]
                item = self.listed(self.report, goal)['evidence'][0]
                self.assertEqual((item['state'], item['basis']), ('finite-checked', 'bound-record'))
                plans = sum(record['finite_outcome_counts'].values())
                self.assertIn(f'{len(record["qualified_candidate_ids"])} of {plans} candidate plans', item['scope'])
                self.assertIn(f'all {domains[goal]["case_count"]} cases of the host domain', item['scope'])
                self.assertIn(f'{record["case_count"]} larger workload cases', item['scope'])
        self.assertEqual(sum(self.report['goals']['batch-lower-bounds']['finite_outcome_counts'].values()), 19)
        self.assertEqual(domains['batch-lower-bounds']['case_count'], 800)

    def test_a_report_without_a_qualified_plan_is_not_established(self):
        forged = copy.deepcopy(self.report)
        forged['goals']['batch-lower-bounds']['qualified_candidate_ids'] = []
        forged['goals']['batch-lower-bounds']['finite_outcome_counts'] = {'refuted': 13, 'refused': 6}
        row = self.listed(forged, 'batch-lower-bounds')
        item = row['evidence'][0]
        self.assertEqual(item['state'], 'not-established')
        self.assertIn('no plan qualified', item['reason'])
        status = {p['id']: p['status'] for p in catalogue.coverage([row])['problems']}
        self.assertEqual(status['adm2-14.2'], 'missing')

    def test_qualified_plans_that_were_not_equivalent_are_not_established(self):
        forged = copy.deepcopy(self.report)
        forged['goals']['graph-reachability']['finite_outcome_counts'] = {'equivalent': 1, 'refuted': 4}
        item = self.listed(forged, 'graph-reachability')['evidence'][0]
        self.assertEqual(item['state'], 'not-established')
        self.assertIn('were equivalent', item['reason'])

    def test_a_report_for_another_host_domain_is_not_established(self):
        forged = copy.deepcopy(self.report)
        forged['goals']['batch-lower-bounds']['finite_domain'] = dict(
            forged['goals']['batch-lower-bounds']['finite_domain'], case_count=24)
        item = self.listed(forged, 'batch-lower-bounds')['evidence'][0]
        self.assertEqual(item['state'], 'not-established')
        self.assertIn('differs from the registered domain', item['reason'])

    def test_show_reruns_a_plugin_goal_instead_of_reading_its_report(self):
        with patch.object(server, 'workload_report', side_effect=AssertionError('the report must not be read')):
            row = catalogue.entry('goal:batch-lower-bounds')
        self.assertEqual([(i['state'], i['basis']) for i in row['evidence']], [('finite-checked', 'rechecked-now')])
        self.assertIn('all 800 cases', row['evidence'][0]['scope'])


class PaletteLibraryDrift(unittest.TestCase):
    """A palette's reached and below counts name every library cost that changed since it was measured."""

    def test_the_committed_palettes_match_the_current_library_costs(self):
        rows = catalogue.entries(['palette'])[0]
        self.assertEqual(len(rows), 10)
        for row in rows:
            with self.subTest(palette=row['id']):
                self.assertEqual(row['links']['library_drift'], [])
                self.assertIn('Library costs unchanged since.', row['evidence'][0]['scope'])

    def test_a_changed_or_removed_kernel_is_named_as_library_drift(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp) / 'machine-code'
            shutil.copytree(catalogue.MACHINE / 'palettes', root / 'palettes')
            shutil.copytree(catalogue.MACHINE / 'kernels', root / 'kernels')
            changed = root / 'kernels' / 'clear-lowest-set-bit-x86.json'
            value = json.loads(changed.read_text())
            value['cost'] = {'bytes': value['cost']['bytes'] + 1, 'instructions': value['cost']['instructions']}
            changed.write_text(json.dumps(value))
            (root / 'kernels' / 'isolate-lowest-set-bit-x86.json').unlink()
            with patch.object(catalogue, 'MACHINE', root), patch.object(catalogue, 'REPOSITORY', Path(temp)):
                rows, status = catalogue.entries(['palette'])
        self.assertEqual(status['palettes'], {'status': 'loaded', 'refused_files': []})
        drift = {row['id']: row['links']['library_drift'] for row in rows}
        self.assertEqual(drift['palette:x86-rightmost-bits'],
                         ['clear-lowest-set-bit-x86', 'isolate-lowest-set-bit-x86'])
        self.assertEqual(drift['palette:rv64i-rightmost-bits'], [])
        scope = next(r for r in rows if r['id'] == 'palette:x86-rightmost-bits')['evidence'][0]['scope']
        self.assertIn('Library costs changed since: clear-lowest-set-bit-x86, isolate-lowest-set-bit-x86.', scope)


def own_instruction_grammar(value):
    """True when the problem's grammar is the program's own instructions: the code is a sequence of grammar forms,
    then the return, that uses every form, so search over that grammar can only confirm the program's instructions."""
    targets = catalogue._machine_module('machine_code.targets')
    target, grammar = value['problem']['target'], value['problem'].get('grammar', [])
    forms = [targets.encode_instruction(target, form) for form in grammar]
    tail = targets.encode_program(target, [])
    code = bytes.fromhex(value['code_hex'])
    if not forms or not code.endswith(tail):
        return False

    def parses(rest, used):
        if not rest:
            yield used
            return
        for index, form in enumerate(forms):
            if form and rest.startswith(form):
                yield from parses(rest[len(form):], used | {index})
    return any(used == set(range(len(forms))) for used in parses(code[:-len(tail)], frozenset()))


def grammar_in_program_order(value):
    """True when encoding the grammar forms in their listed order reproduces the code exactly; otherwise the search
    over that grammar chose the order."""
    targets = catalogue._machine_module('machine_code.targets')
    problem = value['problem']
    return targets.encode_program(problem['target'], problem.get('grammar', [])).hex() == value['code_hex']


class KernelProvenance(unittest.TestCase):
    """A kernel recorded as found by search had a grammar wider than its own instructions."""

    def kernels(self):
        return {path.stem: json.loads(path.read_text())
                for path in sorted((catalogue.MACHINE / 'kernels').glob('*.json'))}

    def test_no_search_route_kernel_searched_only_its_own_instructions(self):
        kernels = self.kernels()
        flagged = sorted(name for name, value in kernels.items()
                         if value['route'] == 'search' and own_instruction_grammar(value))
        self.assertEqual(flagged, [])
        routes = [value['route'] for value in kernels.values()]
        self.assertEqual((routes.count('search'), routes.count('proposal')), (23, 43))  # as the guide states
        for name, value in kernels.items():
            if value['route'] == 'proposal':
                self.assertNotIn('palette search', value['summary'], name)

    def test_the_check_flags_a_planted_search_label_on_an_own_instruction_grammar(self):
        kernels = self.kernels()
        self.assertTrue(own_instruction_grammar(dict(kernels['clear-lowest-set-bit-x86'], route='search')))
        self.assertTrue(own_instruction_grammar(kernels['clear-lowest-set-bit-rv64i']))
        self.assertTrue(own_instruction_grammar(kernels['nlz-less-x86']))  # forms listed out of program order
        # A grammar of the program's own forms with one of them used twice is still its own instruction list.
        targets = catalogue._machine_module('machine_code.targets')
        target = 'x86_64-sysv-register/1'
        program = [['mov', 'rax', 'rdi'], ['add', 'rax', 'rax'], ['add', 'rax', 'rax']]
        repeated = {'code_hex': targets.encode_program(target, program).hex(),
                    'problem': {'target': target, 'grammar': program[:2]}}
        self.assertTrue(own_instruction_grammar(repeated))
        # Real searches: the grammar has forms the program does not use.
        for name in ('add64-x86', 'is-power-of-two-x86', 'umax-x86', 'abs-rv64i'):
            self.assertFalse(own_instruction_grammar(kernels[name]), name)

    def test_proposals_whose_search_chose_the_order_are_the_nine_the_guide_counts(self):
        kernels = self.kernels()
        reordered = sorted(name for name, value in kernels.items()
                           if value['route'] == 'proposal' and not grammar_in_program_order(value))
        self.assertEqual(reordered, ['average-ceiling-unsigned-rv64i', 'average-floor-unsigned-rv64i',
                                     'isolate-lowest-clear-bit-rv64i', 'nlz-equal-rv64i', 'nlz-greater-or-equal-x86',
                                     'nlz-less-x86', 'signed-saturating-sub-rv64i', 'trailing-zeros-mask-rv64i',
                                     'umax-rv64i'])
        for name in reordered:
            self.assertTrue(own_instruction_grammar(kernels[name]), name)

    def test_the_order_check_flags_a_planted_reordered_grammar(self):
        value = self.kernels()['clear-lowest-set-bit-x86']
        self.assertTrue(grammar_in_program_order(value))
        planted = copy.deepcopy(value)
        planted['problem']['grammar'].reverse()
        self.assertTrue(own_instruction_grammar(planted))
        self.assertFalse(grammar_in_program_order(planted))


class Query(unittest.TestCase):
    def test_target_and_kind_classification(self):
        value = catalogue.query(['MachineKernel', 'TargetRV64I'])
        self.assertTrue(value['matches'])
        for match in value['matches']:
            self.assertEqual(match['kind'], 'kernel')
            self.assertTrue(match['id'].endswith('-rv64i'))
        self.assertEqual(value['authority'], 'none')
        self.assertNotIn('evidence', value['matches'][0])

    def test_signed_kernels_are_queryable(self):
        value = catalogue.query(['MachineKernel', 'SignedModular64'])
        ids = {match['id'] for match in value['matches']}
        self.assertIn('kernel:smax-x86', ids)
        self.assertNotIn('kernel:umax-x86', ids)

    def test_derived_class_is_explained_as_derived(self):
        value = catalogue.query(['SequenceInput'], 'operator')
        derived = [m for m in value['matches'] if m['explanation']['SequenceInput'] == 'derived']
        self.assertTrue(derived)  # NondecreasingQueries -> SequenceInput, by axiom

    def test_unknown_class_matches_nothing_and_is_reported(self):
        value = catalogue.query(['NoSuchClass'])
        self.assertEqual(value['matches'], [])
        self.assertEqual(value['unknown_classes'], ['NoSuchClass'])
        self.assertIn('unknown', value['scope'])

    def test_bad_requests_refuse(self):
        for required, kind in ((None, None), ([], None), (['a'] * 9, None), ([1], None), (['MachineKernel'], 'x')):
            with self.assertRaises(catalogue.CatalogueError):
                catalogue.query(required, kind)

    def test_a_changed_zal_source_refuses_the_query(self):
        import zal_adapter
        with patch.object(zal_adapter, '_INITIAL_FILES', {}):
            with self.assertRaises(zal_adapter.AdapterError):
                catalogue.query(['MachineKernel'])


class Recheck(unittest.TestCase):
    def test_entry_reruns_one_kernel_live_with_its_obligations(self):
        row = catalogue.entry('kernel:clear-lowest-set-bit-rv64i')
        self.assertEqual([(i['state'], i['basis']) for i in row['evidence']],
                         [('decoded-machine-checked', 'rechecked-now'), ('abi-qualified', 'rechecked-now')])

    def test_recheck_reports_exactly_the_requested_x86_kernel_with_native_execution(self):
        value = catalogue.recheck('kernel:abs-x86')
        self.assertEqual(value['status'], 'established')
        self.assertEqual(value['exit'], 0)
        states = [item['state'] for item in value['evidence']]
        self.assertEqual(states[:2], ['decoded-machine-checked', 'abi-qualified'])
        native = platform.machine() in ('x86_64', 'AMD64') and sys.platform.startswith('linux')
        self.assertEqual(states[-1], 'native-tested' if native else 'not-established')
        self.assertEqual(value['authority'], 'none')

    def test_a_family_entry_is_checked_live(self):
        row = catalogue.entry('family:gray-code-subsets')
        self.assertEqual((row['evidence'][0]['state'], row['evidence'][0]['basis']), ('finite-checked', 'rechecked-now'))

    def test_a_negative_control_idiom_rechecks_as_established(self):
        record = json.loads(catalogue.RECORD.read_text())
        control = next(name for name, item in record['idioms'].items() if item['result']['z3_64'] == 'refuted')
        value = catalogue.recheck('idiom:' + control)
        self.assertEqual(value['status'], 'established', value)

    def test_components_and_unknown_ids_refuse(self):
        with self.assertRaisesRegex(catalogue.CatalogueError, 'no evidence to recheck'):
            catalogue.recheck('operator:binary-contains')
        for identifier in ('kernel:not-a-kernel', 'nonsense', 'kernel:', 'machine:abs-x86'):
            with self.assertRaisesRegex(catalogue.CatalogueError, 'unknown'):
                catalogue.recheck(identifier)


class Record(unittest.TestCase):
    def test_the_committed_record_matches_fresh_runs_of_a_sample(self):
        import algorithm_families
        import idioms
        import recipe_checks
        record = json.loads(catalogue.RECORD.read_text())
        self.assertEqual(record['schema'], catalogue.RECORD_SCHEMA)
        fresh = algorithm_families.check('modular-inverse')
        self.assertEqual(record['families']['modular-inverse']['result'],
                         {key: fresh[key] for key in ('status', 'cases_checked', 'case_count', 'mutants')})
        fresh = recipe_checks.check('algo.integer-power.v1')
        self.assertEqual(record['recipes']['algo.integer-power.v1']['result']['cases_checked'], fresh['cases_checked'])
        fresh = idioms.check(idioms.load(catalogue.MACHINE / 'idioms' / 'absolute-value.json'))
        self.assertEqual(record['idioms']['absolute-value']['result']['z3_64'], fresh['z3_64'])
        self.assertEqual(record['shared_inputs_sha256'],
                         {source: catalogue._shared_inputs(source, record['idiom_machine_code_modules'])
                          for source in catalogue.RECORDED_SOURCES})


class RecordVerification(unittest.TestCase):
    """`record-checks --verify` fails when a fresh run contradicts the record. The fresh run is patched with a copy of
    the committed record, changed in one place, so these tests do not rerun every slow check."""

    @classmethod
    def setUpClass(cls):
        cls.committed = json.loads(catalogue.RECORD.read_text())

    def fresh(self, change=None):
        value = copy.deepcopy(self.committed)
        if change:
            change(value)
        return patch.object(catalogue, 'record_checks', return_value=value)

    def verify_cli(self):
        import cli
        with patch('sys.stdout'):
            return cli.main(['record-checks', '--verify'])

    def test_an_unchanged_fresh_run_matches(self):
        with self.fresh():
            self.assertEqual(catalogue.verify_record()['status'], 'matches')
            self.assertEqual(self.verify_cli(), 0)

    def test_a_changed_result_differs_and_names_the_entry(self):
        def change(value):  # a fresh run in which one mutant was no longer refuted
            mutants = value['families']['heapsort']['result']['mutants']
            mutants[sorted(mutants)[0]] = 'survived'
        with self.fresh(change):
            result = catalogue.verify_record()
            self.assertEqual(self.verify_cli(), 1)
        self.assertEqual(result['status'], 'differs')
        self.assertEqual(result['differences'], [{'source': 'families', 'id': 'heapsort', 'fields': ['result']}])

    def test_a_changed_input_digest_differs_and_names_the_field(self):
        def change(value):
            item = value['idioms']['absolute-value']['inputs_sha256']
            item[sorted(item)[0]] = '0' * 64
        with self.fresh(change):
            result = catalogue.verify_record()
            self.assertEqual(self.verify_cli(), 1)
        self.assertEqual(result['differences'], [{'source': 'idioms', 'id': 'absolute-value',
                                                  'fields': ['inputs_sha256']}])

    def test_a_missing_or_extra_entry_and_changed_shared_inputs_differ(self):
        def change(value):
            del value['recipes']['algo.integer-power.v1']
            value['shared_inputs_sha256']['idioms']['z3'] = 'another-version'
            value['idiom_machine_code_modules'] = value['idiom_machine_code_modules'] + ['extra.py']
        with self.fresh(change):
            result = catalogue.verify_record()
        self.assertEqual(result['status'], 'differs')
        self.assertIn({'source': 'recipes', 'id': 'algo.integer-power.v1', 'fields': ['inputs_sha256', 'result']},
                      result['differences'])
        self.assertIn({'source': 'idioms', 'id': '*', 'fields': ['shared_inputs_sha256']}, result['differences'])
        self.assertIn({'source': 'idioms', 'id': '*', 'fields': ['idiom_machine_code_modules']},
                      result['differences'])

    def test_an_absent_record_exits_2(self):
        with self.fresh(), patch.object(catalogue, '_record', return_value=None):
            self.assertEqual(catalogue.verify_record()['status'], 'absent')
            self.assertEqual(self.verify_cli(), 2)

    def test_out_writes_a_new_record_and_never_replaces_a_file(self):
        import cli
        with tempfile.TemporaryDirectory() as temp:
            target = Path(temp) / 'record.json'
            with self.fresh(), patch('sys.stdout'):
                self.assertEqual(cli.main(['record-checks', '--out', str(target)]), 0)
                self.assertEqual(json.loads(target.read_text()), self.committed)
                target.write_text('kept\n')
                self.assertEqual(cli.main(['record-checks', '--out', str(target)]), 3)
            self.assertEqual(target.read_text(), 'kept\n')


class CatalogueHTTP(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = WorkbenchServer(('127.0.0.1', 0))
        cls.port = cls.server.server_address[1]
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def call(self, path, body=None, token=True):
        conn = http.client.HTTPConnection('127.0.0.1', self.port, timeout=120)
        headers = {'Content-Type': 'application/json'}
        if token:
            headers['X-Workbench-Token'] = self.server.token
        conn.request('GET' if body is None else 'POST', path, None if body is None else json.dumps(body), headers)
        response = conn.getresponse()
        value = (response.status, json.loads(response.read()))
        conn.close()
        return value

    def test_view_is_read_only_and_complete(self):
        status, view = self.call('/api/catalogue')
        self.assertEqual(status, 200, view)
        self.assertEqual(view['schema'], 'zeno-fcis/catalogue-view/1')
        self.assertEqual(view['authority'], 'none')
        self.assertEqual(view['coverage']['denominator'], len(view['coverage']['problems']))
        self.assertEqual(len(view['entries']), view['summary']['entries'])
        self.assertEqual(set(view['evidence_bases']), set(catalogue.BASES))

    def test_query_needs_the_session_token_and_an_exact_body(self):
        body = {'classes': ['MachineKernel'], 'kind': 'kernel'}
        self.assertEqual(self.call('/api/catalogue-query', body, token=False)[0], 400)
        self.assertEqual(self.call('/api/catalogue-query', dict(body, extra=1))[0], 400)
        self.assertEqual(self.call('/api/catalogue-query', {'classes': 'MachineKernel', 'kind': None})[0], 400)
        status, value = self.call('/api/catalogue-query', body)
        self.assertEqual(status, 200, value)
        self.assertTrue(value['matches'])
        self.assertEqual(self.call('/api/catalogue?kind=kernel')[0], 404)

    def test_failures_are_not_reported_as_unknown_jobs(self):
        with patch.object(server, 'catalogue_view', side_effect=catalogue.CatalogueError('duplicate catalogue id x')):
            status, value = self.call('/api/catalogue')
        self.assertEqual((status, value['error']['code']), (500, 'catalogue_unavailable'))
        with patch.object(server, 'catalogue_view', side_effect=KeyError('internal')):
            status, value = self.call('/api/catalogue')
        self.assertEqual((status, value['error']['code']), (500, 'internal'))
        status, value = self.call('/api/jobs/' + '0' * 32)
        self.assertEqual((status, value['error']['code']), (404, 'not_found'))

    def test_a_stale_workload_report_is_refused(self):
        report = json.loads((server.ROOT / 'evaluation' / 'workload_summary.json').read_text())
        if 'results_sha256' not in report:
            self.skipTest('no workload report')
        forged = dict(report, results_sha256='0' * 64)
        with patch.object(server, 'loads', return_value=forged), \
                patch.object(server.engine, 'source_identity', return_value=report['source_identity']):
            with self.assertRaisesRegex(server.Refusal, 'stale'):
                server.workload_report()


if __name__ == '__main__':
    unittest.main()
