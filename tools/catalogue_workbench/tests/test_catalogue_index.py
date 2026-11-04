"""Unified catalogue index: closed entries, evidence re-established when listed, honest coverage, isolated source
failures, ZAL-derived filtering, single-entry rechecks and HTTP routes."""
import copy
from fractions import Fraction
import hashlib
import http.client
import importlib.util
import json
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

import catalogue
import palettes
import server
from server import WorkbenchServer

FIELDS = {'schema', 'id', 'kind', 'title', 'summary', 'contract', 'evidence', 'further_checks', 'ontology_classes',
          'syllabus', 'sources', 'links', 'dedup', 'quality', 'authority'}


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
                    self.assertIn(item['check'], catalogue.CHECKS)
                    self.assertIn(item['state'], catalogue.EVIDENCE_STATES)
                    self.assertIn(item['basis'], catalogue.BASES)
                    self.assertEqual(item['meaning'], catalogue.EVIDENCE_STATES[item['state']])
                    if 'controls' in item:
                        self.assertEqual(set(item['controls']), {'caught', 'of', 'what'})
                self.assertTrue(set(row['syllabus']) <= known)
                self.assertIn('owner-local-91-entry-idiom-catalogue', row['dedup']['not_checked_against'])

    def test_every_source_loaded_without_refused_files(self):
        self.assertEqual(set(self.sources), {'goals', 'operators', 'recipes', 'families', 'kernels', 'idioms',
                                             'palettes'})
        for name, status in self.sources.items():
            with self.subTest(source=name):
                self.assertEqual({key: status[key] for key in ('status', 'refused_files')},
                                 {'status': 'loaded', 'refused_files': []})
        self.assertEqual(set(self.sources['kernels']['controls']['planted_wrong_kernels'].values()),
                         {'counterexample'})
        controls = self.sources['idioms']['controls']['negative_controls']
        self.assertEqual(controls['caught'], controls['of'])
        self.assertEqual(controls['of'], 18)

    def test_listed_evidence_is_rechecked_or_bound_never_merely_present(self):
        bases = {(row['kind'], item['check'], item['basis']) for row in self.rows for item in row['evidence']}
        kernel = {(check, basis) for kind, check, basis in bases if kind == 'kernel'}
        self.assertEqual({basis for check, basis in kernel if check == 'decoded'}, {'rechecked-now'})
        self.assertEqual({basis for check, basis in kernel if check in ('calling-convention', 'native')},
                         {'bound-record'})
        self.assertEqual({basis for check, basis in kernel if check == 'timing'}, {'recorded'})
        self.assertEqual({basis for kind, check, basis in bases if kind == 'goal' and check == 'independent-scan'},
                         {'rechecked-now'})
        # An identity's 64-bit vector test runs during the listing; its solver and small-width checks are recorded.
        self.assertEqual({basis for kind, check, basis in bases if kind == 'idiom' and check == 'concrete-64'},
                         {'rechecked-now'})
        self.assertEqual({basis for kind, check, basis in bases if kind == 'idiom' and check != 'concrete-64'},
                         {'bound-record'})
        bases = {(kind, basis) for kind, check, basis in bases}
        self.assertEqual({basis for kind, basis in bases if kind == 'family'}, {'bound-record'})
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
        self.assertEqual(kinds['family'], 50)
        self.assertEqual(kinds['idiom'], 133)
        self.assertNotIn('AlgorithmFamily', {c for r in self.rows if r['kind'] == 'recipe' for c in r['ontology_classes']})
        controls = [row for row in self.rows if 'NegativeControl' in row['ontology_classes']]
        self.assertTrue(any(row['id'] == 'operator:graph-vertex-identity-control' for row in controls))

    def test_plugin_goal_evidence_names_the_domain_it_was_checked_on(self):
        # The host domain and the larger experiment differ in size; each scope must name its own.
        for goal, record in server.workload_report()['goals'].items():
            entry = next(row for row in self.rows if row['id'] == 'goal:' + goal)
            scopes = {item['check']: item['scope'] for item in entry['evidence']}
            with self.subTest(goal=goal):
                self.assertNotEqual(record['finite_domain']['case_count'], record['case_count'])
                self.assertIn(f'on all {record["finite_domain"]["case_count"]} cases of the host domain',
                              scopes['evaluation'])
                self.assertIn(f'{record["case_count"]} workloads', scopes['larger-tests'])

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
    catalogue.STRONG and catalogue.ESTABLISHED, and its coverage note must state that an entry whose own check failed,
    or that any check refuted, counts for nothing."""
    gaps = []
    for name, expected in (('STRONG_EVIDENCE', catalogue.STRONG), ('ESTABLISHED_BASIS', catalogue.ESTABLISHED)):
        match = re.search(rf'const {name} = new Set\(\[([^\]]*)\]\);', app)
        if match is None or set(json.loads(f'[{match.group(1)}]')) != expected:
            gaps.append(name)
    note = re.search(r'\$\("unified-coverage-note"\)\.textContent=`([^`]*)`', app)
    if note is None or not all(phrase in note.group(1) for phrase in (
            'An entry counts for nothing when its own check from this load is refuted, not established or stale, or '
            'when any check from this load refuted it',
            "a negative control's expected refutation excepted")):
        gaps.append('coverage note')
    return gaps


class Coverage(unittest.TestCase):
    def row(self, identifier, kind, check, state, syllabus, basis='rechecked-now'):
        return {'id': identifier, 'kind': kind, 'syllabus': [syllabus],
                'evidence': [{'check': check, 'state': state, 'basis': basis}]}

    def test_status_rule_counts_only_established_evidence(self):
        rows = [self.row('recipe:a', 'recipe', 'fixture', 'example-agreement', 'adm2-14.1'),
                self.row('family:b', 'family', 'finite', 'finite-checked', 'adm2-14.2', 'bound-record'),
                self.row('operator:c', 'operator', 'component', 'component-only', 'adm2-14.3', 'declared'),
                self.row('family:d', 'family', 'finite', 'finite-checked', 'adm2-14.4', 'declared'),
                self.row('family:e', 'family', 'finite', 'stale', 'adm2-14.5', 'bound-record'),
                self.row('idiom:f', 'idiom', 'expected-counterexample', 'refuted', 'adm2-14.6'),
                self.row('kernel:g', 'kernel', 'timing', 'measured', 'adm2-14.7', 'recorded')]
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

    @staticmethod
    def mixed(identifier, kind, items, syllabus, contract=None):
        row = {'id': identifier, 'kind': kind, 'syllabus': [syllabus],
               'evidence': [{'check': check, 'state': state, 'basis': basis} for check, state, basis in items]}
        if contract is not None:
            row['contract'] = contract
        return row

    def test_an_entry_with_a_failed_item_counts_for_nothing(self):
        mixed = self.mixed
        rows = [mixed('idiom:a', 'idiom', [('solver-64', 'refuted', 'bound-record'),
                                           ('small-width', 'finite-checked', 'bound-record')],
                      'adm2-14.1', {'expected': 'holds'}),
                mixed('recipe:b', 'recipe', [('finite', 'finite-checked', 'bound-record'),
                                             ('fixture', 'refuted', 'rechecked-now')], 'adm2-14.2'),
                mixed('idiom:c', 'idiom', [('solver-64', 'not-established', 'rechecked-now'),
                                           ('small-width', 'finite-checked', 'rechecked-now')],
                      'adm2-14.3', {'expected': 'holds'}),
                mixed('recipe:d', 'recipe', [('finite', 'stale', 'bound-record'),
                                             ('fixture', 'example-agreement', 'rechecked-now')], 'adm2-14.4'),
                # A failed entry never hides a passing one on the same problem.
                mixed('recipe:e', 'recipe', [('finite', 'finite-checked', 'bound-record'),
                                             ('fixture', 'refuted', 'rechecked-now')], 'adm2-14.5'),
                mixed('family:f', 'family', [('finite', 'finite-checked', 'bound-record')], 'adm2-14.5'),
                # A negative control's expected refutation does not disqualify it.
                mixed('idiom:g', 'idiom', [('expected-counterexample', 'refuted', 'bound-record'),
                                           ('small-width', 'finite-checked', 'bound-record')],
                      'adm2-14.6', {'expected': 'refuted'}),
                # Only established items can disqualify: a stale recorded measurement does not.
                mixed('kernel:h', 'kernel', [('decoded', 'decoded-machine-checked', 'rechecked-now'),
                                             ('timing', 'stale', 'recorded')], 'adm2-14.7')]
        status = {p['id']: p['status'] for p in catalogue.coverage(rows)['problems']}
        self.assertEqual(status['adm2-14.1'], 'missing')  # 64-bit refuted, small width held
        self.assertEqual(status['adm2-14.2'], 'missing')  # recorded finite check held, fixture refuted
        self.assertEqual(status['adm2-14.3'], 'missing')  # 64-bit inconclusive
        self.assertEqual(status['adm2-14.4'], 'missing')  # stale record beside an agreeing example
        self.assertEqual(status['adm2-14.5'], 'checked')
        self.assertEqual(status['adm2-14.6'], 'checked')
        self.assertEqual(status['adm2-14.7'], 'checked')

    def test_a_secondary_check_that_is_only_open_leaves_coverage(self):
        """Review finding M3: only the entry's own check, or a refutation by any check, removes it from coverage."""
        mixed, decoded = self.mixed, ('decoded', 'decoded-machine-checked', 'rechecked-now')
        rows = [mixed('kernel:a', 'kernel', [decoded, ('calling-convention', 'stale', 'bound-record'),
                                             ('native', 'stale', 'bound-record')], 'adm2-14.1'),
                mixed('kernel:b', 'kernel', [decoded, ('native', 'not-established', 'bound-record')], 'adm2-14.2'),
                mixed('goal:c', 'goal', [('search', 'finite-checked', 'rechecked-now'),
                                         ('independent-scan', 'not-established', 'rechecked-now')], 'adm2-14.3'),
                mixed('goal:d', 'goal', [('evaluation', 'finite-checked', 'bound-record'),
                                         ('larger-tests', 'not-established', 'bound-record')], 'adm2-14.4'),
                mixed('idiom:e', 'idiom', [('solver-64', 'solver-proved', 'bound-record'),
                                           ('small-width', 'not-established', 'bound-record'),
                                           ('concrete-64', 'not-established', 'rechecked-now')],
                      'adm2-14.5', {'expected': 'holds'}),
                # Controls: a refutation by a secondary check, and a failed own check beside a passing secondary one.
                mixed('kernel:f', 'kernel', [decoded, ('native', 'refuted', 'bound-record')], 'adm2-14.6'),
                mixed('goal:g', 'goal', [('search', 'finite-checked', 'rechecked-now'),
                                         ('independent-scan', 'refuted', 'rechecked-now')], 'adm2-14.7'),
                mixed('goal:h', 'goal', [('evaluation', 'finite-checked', 'bound-record'),
                                         ('larger-tests', 'refuted', 'bound-record')], 'adm2-14.8'),
                mixed('kernel:i', 'kernel', [('decoded', 'not-established', 'rechecked-now'),
                                             ('calling-convention', 'abi-qualified', 'bound-record')], 'adm2-14.9'),
                mixed('idiom:j', 'idiom', [('solver-64', 'solver-proved', 'bound-record'),
                                           ('concrete-64', 'refuted', 'rechecked-now')],
                      'adm2-14.10', {'expected': 'holds'})]
        status = {p['id']: p['status'] for p in catalogue.coverage(rows)['problems']}
        self.assertEqual([status[f'adm2-14.{n}'] for n in range(1, 6)], ['checked'] * 5)
        self.assertEqual([status[f'adm2-14.{n}'] for n in range(6, 11)], ['missing'] * 5)

    def test_a_stale_native_record_leaves_a_kernels_coverage(self):
        """With no check record, a kernel's calling-convention and native items are stale, but its own decoded-machine
        check ran during the listing, so it still covers its problem; a refuted native run removes it."""
        with patch.object(catalogue, '_record', return_value=None):
            rows = catalogue.entries(['kernel'], only='add128-x86')[0]
        self.assertEqual([row['id'] for row in rows], ['kernel:add128-x86'])
        self.assertEqual({item['check']: item['state'] for item in rows[0]['evidence']
                          if item['check'] in ('decoded', 'calling-convention', 'native')},
                         {'decoded': 'decoded-machine-checked', 'calling-convention': 'stale', 'native': 'stale'})
        status = {p['id']: p['status'] for p in catalogue.coverage(rows)['problems']}
        self.assertEqual(status['adm2-13.9'], 'checked')
        refuted = copy.deepcopy(rows)
        for item in refuted[0]['evidence']:
            if item['check'] == 'native':
                item['state'] = 'refuted'
        status = {p['id']: p['status'] for p in catalogue.coverage(refuted)['problems']}
        self.assertEqual(status['adm2-13.9'], 'missing')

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
        sentence = (' An entry counts for nothing when its own check from this load is refuted, not established or '
                    'stale, or when any check from this load refuted it')
        self.assertIn(sentence, app)
        self.assertEqual(page_coverage_rule_gaps(app.replace(sentence, '')), ['coverage note'])
        drifted = app.replace('"rechecked-now","bound-record"]', '"rechecked-now","bound-record","recorded"]', 1)
        self.assertEqual(page_coverage_rule_gaps(drifted), ['ESTABLISHED_BASIS'])

    def test_unknown_syllabus_id_refuses(self):
        bad = dict(catalogue.entries(['goal'])[0][0], syllabus=['adm2-99.9'])
        with patch.object(catalogue, '_goal_entries', return_value=([bad], [], {})):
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
        self.assertEqual((status['kernels']['status'], status['kernels']['refused_files']), ('loaded', []))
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
        self.assertEqual({item['state'] for row in rows for item in row['evidence'] if item['basis'] == 'bound-record'},
                         {'stale'})
        # The vector test still runs now, but a test of the claim never makes an identity checked by itself.
        identities = [row for row in rows if row['contract']['expected'] != 'refuted']
        self.assertEqual({item['state'] for row in identities for item in row['evidence']
                          if item['basis'] == 'rechecked-now'}, {'vector-tested'})
        self.assertTrue(all(row['quality']['level'] < 2 for row in identities))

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
        self.assertEqual([(i['check'], i['state'], i['basis']) for i in row['evidence']],
                         [('search', 'finite-checked', 'rechecked-now'),
                          ('independent-scan', 'finite-checked', 'rechecked-now')])
        self.assertIn('all 800 cases', row['evidence'][0]['scope'])
        # Without the report's larger experiment a plugin goal stays below level 3 in `show`.
        self.assertEqual((row['quality']['level'], row['quality']['next']['criterion']), (2, 'larger-tests'))


def listed_palette(change, write=None, remove=()):
    """(rows, source status) of a palette listing whose only palette is x86-rightmost-bits after `change`, written
    by `write` (canonical JSON by default), over the kernel library without the entries named in `remove`."""
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp) / 'machine-code'
        shutil.copytree(catalogue.MACHINE / 'kernels', root / 'kernels')
        for name in remove:
            (root / 'kernels' / f'{name}.json').unlink()
        (root / 'palettes').mkdir()
        source = catalogue.MACHINE / 'palettes' / 'x86-rightmost-bits.json'
        value = json.loads(source.read_text())
        change(value)
        (root / 'palettes' / source.name).write_bytes(write(value) if write else palettes.canonical(value) + b'\n')
        with patch.object(catalogue, 'MACHINE', root), patch.object(catalogue, 'REPOSITORY', Path(temp)):
            return catalogue.entries(['palette'])


class PaletteLibraryDrift(unittest.TestCase):
    """A palette's reached and below counts name every library cost that changed since it was measured."""

    def test_a_drifted_outcome_is_still_checked_against_the_cost_it_records(self):
        """An outcome whose library cost changed since, or whose entry is gone, still passes the palette tool's
        outcome check against the library cost it records, or its file is refused (not merely stale)."""
        def drifted(edit, remove=()):
            def change(value):
                outcome = value['measured']['outcomes'][0]  # abs-x86, none-within-budget at 11 bytes, 3 instructions
                self.assertEqual(outcome['problem'], 'abs-x86')
                if not remove:  # drift by a recorded cost that the library entry no longer has
                    outcome['library_cost'] = dict(outcome['library_cost'], bytes=outcome['library_cost']['bytes'] + 1)
                edit(value['measured']['outcomes'], outcome)
            return listed_palette(change, remove=remove)

        def found(status, bytes_delta, instructions_delta):
            def edit(outcomes, outcome):
                cost = outcome['library_cost']
                outcome.update(status=status, found_cost={'bytes': cost['bytes'] + bytes_delta,
                                                          'instructions': cost['instructions'] + instructions_delta})
            return edit

        def junk(outcomes, outcome):
            outcome.update(status='no-such-status', proposed=-7, junk=1)

        for label, edit, remove, reason in (
                ('fields outside the closed schema', junk, (), 'outcome fields differ from the closed schema'),
                ('an unknown status', lambda outcomes, outcome: outcome.update(status='no-such-status'), (),
                 'unknown status'),
                ('a status its recorded costs contradict', found('below-library-cost', 0, 0), (),
                 'status disagrees with the found and library costs'),
                ('a repeated outcome', lambda outcomes, outcome: outcomes.append(copy.deepcopy(outcome)), (),
                 'repeated'),
                ('a gone entry and a status no cost order allows', found('below-library-cost', 1, 1), ('abs-x86',),
                 'status disagrees with the found and library costs')):
            with self.subTest(label):
                rows, status = drifted(edit, remove)
                self.assertEqual(rows, [])
                [refused] = status['palettes']['refused_files']
                self.assertIn(reason, refused['reason'])
        # Controls: a drifted outcome that its own record does not contradict stays a stale item without counts.
        # When the entry is gone its objective is unknown, so a status that one of the two cost orders gives passes.
        for label, edit, remove in (('a changed cost', lambda outcomes, outcome: None, ()),
                                    ('a gone entry', found('below-library-cost', -1, 1), ('abs-x86',))):
            with self.subTest(label):
                rows, status = drifted(edit, remove)
                self.assertEqual(status['palettes'], {'status': 'loaded', 'refused_files': []})
                [row] = rows
                self.assertEqual((row['evidence'][0]['state'], row['links']['library_drift'], row['links']['reached']),
                                 ('stale', ['abs-x86'], None))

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
        drifted = next(r for r in rows if r['id'] == 'palette:x86-rightmost-bits')
        scope = drifted['evidence'][0]['scope']
        self.assertIn('Library costs changed since: clear-lowest-set-bit-x86, isolate-lowest-set-bit-x86.', scope)
        # Its counts compare with costs the library no longer has: stale, and no count is shown as a result.
        self.assertEqual(drifted['evidence'][0]['state'], 'stale')
        self.assertEqual([drifted['links'][key] for key in ('reached', 'below', 'exhausted', 'measured_problems')],
                         [None] * 4)
        kept = next(r for r in rows if r['id'] == 'palette:rv64i-rightmost-bits')
        self.assertEqual(kept['evidence'][0]['state'], 'measured')
        self.assertEqual(kept['links']['reached'], 10)


class PaletteValidation(unittest.TestCase):
    """A palette observation its own validator refuses is refused, never counted (review finding F4)."""

    def listed(self, change, write=None):
        return listed_palette(change, write)

    def test_a_kernel_file_the_palette_tool_cannot_read_refuses_every_palette_and_is_named(self):
        """The palette tool validates each palette against the whole kernel library, so one kernel file it cannot
        read refuses every palette; the reason names that file instead of reading as a malformed palette."""
        def broken_json(folder):
            (folder / 'zz-broken.json').write_text('{"name": "zz-broken"\n')
        def symlinked(folder):
            os.symlink(folder / 'abs-x86.json', folder / 'zz-broken.json')
        def without_problem(folder):
            (folder / 'zz-broken.json').write_text('{"name": "zz-broken"}')
        for label, plant, error in (('invalid JSON', broken_json, 'JSONDecodeError'),
                                    ('a symlinked file', symlinked, 'PaletteRefused'),
                                    ('no problem field', without_problem, 'KeyError')):
            with self.subTest(label), tempfile.TemporaryDirectory() as temp:
                root = Path(temp) / 'machine-code'
                shutil.copytree(catalogue.MACHINE / 'kernels', root / 'kernels')
                shutil.copytree(catalogue.MACHINE / 'palettes', root / 'palettes')
                plant(root / 'kernels')
                with patch.object(catalogue, 'MACHINE', root), patch.object(catalogue, 'REPOSITORY', Path(temp)):
                    rows, status = catalogue.entries(['palette'])
                self.assertEqual(rows, [])
                self.assertEqual(status['palettes']['status'], 'loaded')
                refused = status['palettes']['refused_files']
                self.assertEqual(len(refused), 10)
                for item in refused:
                    self.assertIn('palette validation reads the whole kernel library; '
                                  f'machine-code/kernels/zz-broken.json: {error}', item['reason'])

    def test_the_committed_palettes_pass_their_own_validator(self):
        rows, status = catalogue.entries(['palette'])
        self.assertEqual(status['palettes'], {'status': 'loaded', 'refused_files': []})
        self.assertEqual({row['evidence'][0]['state'] for row in rows}, {'measured'})

    def test_an_outcome_whose_status_disagrees_with_its_costs_is_refused(self):
        def change(value):  # claims below the library cost while the found cost equals it
            outcome = value['measured']['outcomes'][0]
            outcome['status'], outcome['found_cost'] = 'below-library-cost', dict(outcome['library_cost'])
        rows, status = self.listed(change)
        self.assertEqual(rows, [])
        [refused] = status['palettes']['refused_files']
        self.assertEqual(refused['file'], 'machine-code/palettes/x86-rightmost-bits.json')
        self.assertIn('status disagrees with the found and library costs', refused['reason'])

    def test_a_malformed_or_non_canonical_palette_is_refused(self):
        for change, write, reason in (
                (lambda value: value['forms'].append(['nonsense']), None, 'form 16'),
                (lambda value: None, lambda value: json.dumps(value, indent=1).encode() + b'\n', 'canonical'),
                (lambda value: value.update(name='another-name'), None, 'file name')):
            with self.subTest(reason=reason):
                rows, status = self.listed(change, write)
                self.assertEqual(rows, [])
                self.assertIn(reason, status['palettes']['refused_files'][0]['reason'])


class TimingReadouts(unittest.TestCase):
    """A timing readout is classified only when its mode's controls passed, a summary whose stored decisions contradict
    its own controls or intervals is refused, and the date and recorder-source drift are stated (review finding F3)."""

    @classmethod
    def setUpClass(cls):
        cls.summary = json.loads((catalogue.MACHINE / 'performance' / '2026-10-31-shared-cloud-vm' /
                                  'summary.json').read_text())
        cls.performance = catalogue._machine_module('machine_qualification.performance')
        cls.recorder = catalogue._machine_module('machine_qualification.record')

    def timing(self, summary, kernels=False):
        """(timing, refused files) with `summary` as the only campaign (a function plants its summary.json path
        itself), or with `kernels` the kernel listing (rows, source status) over the abs-x86 kernel file alone."""
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp) / 'machine-code'
            folder = root / 'performance' / 'campaign'
            folder.mkdir(parents=True)
            if callable(summary):
                summary(folder / 'summary.json')
            else:
                (folder / 'summary.json').write_text(json.dumps(summary))
            if kernels:
                (root / 'kernels').mkdir()
                shutil.copyfile(catalogue.MACHINE / 'kernels' / 'abs-x86.json', root / 'kernels' / 'abs-x86.json')
            with patch.object(catalogue, 'MACHINE', root), patch.object(catalogue, 'REPOSITORY', Path(temp)):
                return catalogue.entries(['kernel']) if kernels else catalogue._timing()

    def listed(self, summary, kernel='abs-x86'):
        """(timing evidence of `kernel`, refused files) with `summary` as the only campaign."""
        timing, refused = self.timing(summary)
        code = bytes.fromhex(json.loads((catalogue.MACHINE / 'kernels' / f'{kernel}.json').read_text())['code_hex'])
        return catalogue._timing_evidence(kernel, code, timing, 'kernels'), refused

    def test_a_malformed_summary_is_refused_alone_and_never_hides_the_kernels(self):
        with_string = self.one()
        with_string['kernels'].append('a string where a kernel line belongs')
        infinite = self.calibrated()
        infinite['kernels'][0]['latency']['point'] = float('inf')  # written as the JSON constant Infinity
        no_environment = self.one()
        del no_environment['environment']
        no_name = self.one()
        del no_name['kernels'][0]['kernel']
        too_deep = '[' * 100_000 + ']' * 100_000
        for label, summary in (('a string among the kernel lines', with_string),
                               ('an infinite calibrated point', infinite), ('a top-level array', [self.one()]),
                               ('no environment', no_environment), ('a kernel line without its name', no_name),
                               ('a directory in its place', lambda path: path.mkdir()),
                               ('nesting too deep to parse', lambda path: path.write_text(too_deep))):
            with self.subTest(label):
                rows, status = self.timing(summary, kernels=True)
                self.assertEqual(status['kernels']['status'], 'loaded')
                self.assertEqual([item['file'] for item in status['kernels']['refused_files']],
                                 ['machine-code/performance/campaign/summary.json'])
                self.assertEqual([row['id'] for row in rows], ['kernel:abs-x86'])
                # The kernel keeps its decoded check and its recorded calling-convention and native items.
                self.assertEqual([item['check'] for item in rows[0]['evidence']],
                                 ['decoded', 'calling-convention', 'native'])
                self.assertEqual(rows[0]['evidence'][0]['state'], 'decoded-machine-checked')

    def test_a_summary_refused_on_a_later_line_uses_none_of_its_lines(self):
        value = copy.deepcopy(self.summary)
        self.assertGreater(len(value['kernels']), 1)
        del value['kernels'][-1]['code_sha256']
        timing, refused = self.timing(value)
        self.assertEqual(timing, {})
        self.assertEqual([item['file'] for item in refused], ['machine-code/performance/campaign/summary.json'])

    def one(self, kernel='abs-x86'):
        value = copy.deepcopy(self.summary)
        value['kernels'] = [line for line in value['kernels'] if line['kernel'] == kernel]
        return value

    def calibrated(self, kernel='abs-x86'):
        """The committed campaign as if both controls had passed: every readout classified from its own interval."""
        value = self.one(kernel)
        for item in value['calibration'].values():
            item['calibrated'] = True
            item['controls']['control-null-copy'].update(classification='practically_equivalent', point='1.000000',
                                                          interval=['0.990000', '1.010000'])
        for line in value['kernels']:
            for mode in value['calibration']:
                readout = line[mode]
                observed = readout.pop('uncalibrated_observation')
                del readout['reason']
                readout.update(observed, classification=self.performance.classify(
                    Fraction(observed['interval'][0]), Fraction(observed['interval'][1])))
        value['status'] = 'calibrated'
        return value

    def test_the_committed_campaign_is_withheld_and_says_what_it_lacks(self):
        evidence, refused = self.listed(self.summary)
        self.assertEqual(refused, [])
        [item] = evidence
        self.assertEqual((item['state'], item['basis']), ('measured', 'recorded'))
        for phrase in ('latency withheld', 'throughput withheld', 'campaign status uncalibrated',
                       'date not recorded', 'recorder source digests not recorded'):
            self.assertIn(phrase, item['scope'])
        self.assertNotIn('1.003563', item['scope'])  # an uncalibrated ratio is never shown

    def test_a_classification_in_a_mode_whose_controls_failed_is_refused(self):
        value = self.one()
        readout = value['kernels'][0]['latency']
        readout.update(readout.pop('uncalibrated_observation'), classification='improved')
        evidence, refused = self.listed(value)
        self.assertEqual(evidence, [])
        [item] = refused
        self.assertIn('abs-x86 latency', item['reason'])
        self.assertIn("controls did not pass", item['reason'])

    def test_a_ratio_outside_the_uncalibrated_label_is_refused(self):
        value = self.one()
        value['kernels'][0]['throughput']['point'] = '0.500000'
        evidence, refused = self.listed(value)
        self.assertEqual(evidence, [])
        self.assertIn('abs-x86 throughput', refused[0]['reason'])

    def test_a_calibration_flag_its_controls_contradict_is_refused(self):
        value = self.one()
        value['calibration']['latency']['calibrated'] = True
        evidence, refused = self.listed(value)
        self.assertEqual(evidence, [])
        self.assertIn('latency', refused[0]['reason'])
        self.assertIn('did not pass', refused[0]['reason'])

    def test_a_status_its_modes_contradict_is_refused(self):
        value = self.one()
        value['status'] = 'calibrated'
        evidence, refused = self.listed(value)
        self.assertEqual(evidence, [])
        self.assertIn("'uncalibrated'", refused[0]['reason'])

    def test_a_calibrated_mode_shows_its_classification_with_its_interval(self):
        evidence, refused = self.listed(self.calibrated())
        self.assertEqual(refused, [])
        self.assertIn('latency practically_equivalent 1.003563 [0.981322, 1.013679]', evidence[0]['scope'])
        self.assertIn('campaign status calibrated', evidence[0]['scope'])

    def test_a_classification_its_own_interval_contradicts_is_refused(self):
        for classification in ('improved', 'regressed', 'inconclusive'):
            with self.subTest(classification=classification):
                value = self.calibrated()
                value['kernels'][0]['latency']['classification'] = classification
                evidence, refused = self.listed(value)
                self.assertEqual(evidence, [])
                self.assertIn('contradicts its interval', refused[0]['reason'])
        value = self.calibrated()
        value['calibration']['throughput']['controls']['control-null-copy']['classification'] = 'improved'
        evidence, refused = self.listed(value)
        self.assertEqual(evidence, [])
        self.assertIn('control-null-copy', refused[0]['reason'])

    def test_the_date_and_recorder_source_drift_are_stated(self):
        value = self.one()
        value.update(date='2020-01-01', sources_sha256={'record.py': '0' * 64})
        evidence, refused = self.listed(value)
        self.assertEqual(refused, [])
        self.assertIn('recorded 2020-01-01', evidence[0]['scope'])
        self.assertIn('recorder sources changed since: bench.py, performance.py, record.py, targets.py',
                      evidence[0]['scope'])
        value['sources_sha256'] = self.recorder._sources_sha256()
        self.assertIn('recorder sources unchanged since', self.listed(value)[0][0]['scope'])
        value['date'] = 'yesterday'
        self.assertIn('date', self.listed(value)[1][0]['reason'])


class SourceAdmission(unittest.TestCase):
    """A bound record is used only for a layout the live check would admit (review finding F5)."""

    def test_a_symlinked_family_source_directory_is_stale_as_the_live_check_refuses_it(self):
        import algorithm_families
        real = Path(algorithm_families.__file__).resolve().parent
        with tempfile.TemporaryDirectory() as temp:
            package = Path(temp) / 'algorithm_families'
            shutil.copytree(real, package, ignore=shutil.ignore_patterns('sources', '__pycache__'))
            (package / 'sources').symlink_to(real / 'sources', target_is_directory=True)
            spec = importlib.util.spec_from_file_location('algorithm_families', package / '__init__.py',
                                                          submodule_search_locations=[str(package)])
            with patch.dict(sys.modules):
                for name in [n for n in sys.modules if n.split('.')[0] == 'algorithm_families']:
                    del sys.modules[name]
                module = importlib.util.module_from_spec(spec)
                sys.modules['algorithm_families'] = module
                spec.loader.exec_module(module)
                live = module.check('gray-code-subsets')['status']
                rows = catalogue.entries(['family'], only='gray-code-subsets')[0]
        self.assertEqual(live, 'source-changed')
        self.assertEqual([(i['state'], i['basis']) for i in rows[0]['evidence']], [('stale', 'bound-record')])
        self.assertEqual({p['status'] for p in catalogue.coverage(rows)['problems']}, {'missing'})

    def test_a_symlinked_recipe_source_directory_is_stale_as_the_live_check_refuses_it(self):
        import known_recipe_examples as adapter
        import recipe_checks
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp) / 'copy'
            shutil.copytree(adapter._ROOT, root, ignore=shutil.ignore_patterns('sources', '__pycache__'))
            (root / 'sources').symlink_to(adapter._ROOT / 'sources', target_is_directory=True)
            with patch.object(adapter, '_ROOT', root):
                live = recipe_checks.check('algo.lcs-length.v1')['status']
                rows = catalogue.entries(['recipe'], only='algo.lcs-length.v1')[0]
        self.assertEqual(live, 'source-changed')
        self.assertEqual((rows[0]['evidence'][0]['state'], rows[0]['evidence'][0]['basis']), ('stale', 'bound-record'))


# A scratch idiom checker that edits its own file: while one check runs, or as soon as it has been imported.
_EDIT = r'''
def _edit_own_source():
    source = Path(__file__)
    needle = "def _decide(case: dict, names: list, timeout_ms: int) -> tuple:\n"
    source.write_text(source.read_text().replace(needle, needle + "    return 'inconclusive', None, 'edited'\n", 1))
'''
EDIT_WHILE_CHECKING = _EDIT + r'''
_checked = check


def check(entry, timeout_ms=DEFAULT_TIMEOUT_MS):
    _edit_own_source()
    return _checked(entry, timeout_ms)
'''
EDIT_AFTER_IMPORT = _EDIT + '\n_edit_own_source()\n'


class RecordBinding(unittest.TestCase):
    """A record binds each result to the checker bytes that produced it (review finding F1). Each test records in a
    scratch tree with no recipe or family checks and one idiom, so it takes seconds, not minutes."""

    def scratch(self, temp, idioms_suffix='', abi_suffix='', kernel=None):
        root = Path(temp)
        workbench = root / 'tools' / 'catalogue_workbench'
        (workbench / 'catalogue').mkdir(parents=True)
        for name in ('__init__.py', 'quality.py', 'syllabus_adm2.json'):
            shutil.copyfile(catalogue.HERE / name, workbench / 'catalogue' / name)
        for name in ('core', 'zal_adapter', 'known_recipe_examples'):  # imported, but read by no recorded check
            (workbench / name).symlink_to(catalogue.WORKBENCH / name, target_is_directory=True)
        (workbench / 'recipe_checks.py').write_text((catalogue.WORKBENCH / 'recipe_checks.py').read_text()
                                                   + '\nCHECKS = {}\n')
        (workbench / 'algorithm_families').mkdir()
        for name in ('__init__.py', 'pins.py'):
            shutil.copyfile(catalogue.WORKBENCH / 'algorithm_families' / name, workbench / 'algorithm_families' / name)
        (workbench / 'algorithm_families' / 'registry.py').write_text('FAMILIES = ()\n')
        (workbench / 'idioms.py').write_text((catalogue.WORKBENCH / 'idioms.py').read_text() + idioms_suffix)
        (root / 'tools' / 'machine_code').mkdir()
        for path in (catalogue.REPOSITORY / 'tools' / 'machine_code').glob('*.py'):
            shutil.copyfile(path, root / 'tools' / 'machine_code' / path.name)
        (root / 'tools' / 'machine_qualification').mkdir()
        for name in ('__init__.py', 'abi.py'):
            shutil.copyfile(catalogue.TOOLS / 'machine_qualification' / name,
                            root / 'tools' / 'machine_qualification' / name)
        (root / 'tools' / 'machine_qualification' / 'abi.py').write_text(
            (catalogue.TOOLS / 'machine_qualification' / 'abi.py').read_text() + abi_suffix)
        (root / 'test-data' / 'machine-code' / 'idioms').mkdir(parents=True)
        shutil.copyfile(catalogue.MACHINE / 'idioms' / 'isolate-lowest-set-bit.json',
                        root / 'test-data' / 'machine-code' / 'idioms' / 'isolate-lowest-set-bit.json')
        if kernel:  # an RV64I kernel: its calling-convention obligations run, and no native run is attempted
            (root / 'test-data' / 'machine-code' / 'kernels').mkdir()
            shutil.copyfile(catalogue.MACHINE / 'kernels' / f'{kernel}.json',
                            root / 'test-data' / 'machine-code' / 'kernels' / f'{kernel}.json')
        return workbench

    def record(self, workbench):
        """{'record': ...} or {'refused': reason} from the scratch tree's own catalogue."""
        code = ('import json, sys\nsys.path.insert(0, sys.argv[1])\nimport catalogue\ntry:\n'
                '    value = {"record": catalogue.record_checks()}\nexcept catalogue.CatalogueError as error:\n'
                '    value = {"refused": str(error)}\nprint(json.dumps(value))\n')
        flags = ['-O'] * sys.flags.optimize
        done = subprocess.run([sys.executable, *flags, '-B', '-c', code, str(workbench)], capture_output=True,
                              text=True, timeout=600, cwd=workbench)
        self.assertEqual(done.returncode, 0, done.stderr[-3000:])
        return json.loads(done.stdout.splitlines()[-1])

    def test_an_unchanged_checker_is_recorded_with_the_digest_of_its_bytes(self):
        with tempfile.TemporaryDirectory() as temp:
            workbench = self.scratch(temp)
            value = self.record(workbench)
            self.assertIn('record', value, value)
            record = value['record']
            self.assertEqual(record['idioms']['isolate-lowest-set-bit']['result']['z3_64'], 'holds')
            self.assertEqual(record['shared_inputs_sha256']['idioms']['idioms.py'],
                             hashlib.sha256((workbench / 'idioms.py').read_bytes()).hexdigest())
            self.assertEqual((record['recipes'], record['families'], record['kernels']), ({}, {}, {}))

    def test_a_kernel_is_recorded_against_the_gate_bytes_that_ran(self):
        with tempfile.TemporaryDirectory() as temp:
            workbench = self.scratch(temp, kernel='clear-lowest-set-bit-rv64i')
            value = self.record(workbench)
            self.assertIn('record', value, value)
            record = value['record']
            self.assertEqual(record['kernels']['kernels/clear-lowest-set-bit-rv64i']['result'],
                             {'abi': 'qualified', 'abi_failed': [], 'native': 'not-run',
                              'native_reason': 'needs RV64I execution', 'vectors': 0})
            gate = workbench.parents[1] / 'tools' / 'machine_qualification' / 'abi.py'
            self.assertEqual(record['shared_inputs_sha256']['kernels']['machine_qualification/abi.py'],
                             hashlib.sha256(gate.read_bytes()).hexdigest())
            package = gate.parent / '__init__.py'  # importing the gate runs its package file too
            self.assertEqual(record['shared_inputs_sha256']['kernels']['machine_qualification/__init__.py'],
                             hashlib.sha256(package.read_bytes()).hexdigest())

    def test_a_calling_convention_gate_edited_while_recording_refuses_the_record(self):
        # The gate is first imported by the kernel check, after its bytes were hashed; it edits itself on import.
        edit = ('\nPath(__file__).write_text(Path(__file__).read_text() + "\\n# edited while recording\\n")\n')
        with tempfile.TemporaryDirectory() as temp:
            value = self.record(self.scratch(temp, abi_suffix=edit, kernel='clear-lowest-set-bit-rv64i'))
        self.assertIn('refused', value, value)
        self.assertIn('machine_qualification/abi.py', value['refused'])

    def test_a_checker_edited_while_recording_refuses_the_record(self):
        with tempfile.TemporaryDirectory() as temp:
            value = self.record(self.scratch(temp, EDIT_WHILE_CHECKING))
        self.assertIn('refused', value, value)
        self.assertIn('changed while its check was recorded (idioms.py)', value['refused'])

    def test_a_checker_edited_after_it_was_loaded_refuses_the_record(self):
        # Hashing before and after the checks cannot see this edit; only the bytes noted at loading can.
        with tempfile.TemporaryDirectory() as temp:
            value = self.record(self.scratch(temp, EDIT_AFTER_IMPORT))
        self.assertIn('refused', value, value)
        self.assertIn('idioms.py on disk is not the file this process loaded and ran', value['refused'])


def own_instruction_grammar(value):
    """True when the problem's grammar is the program's own instructions: the code is a sequence of grammar forms,
    then the return, that uses every form, so search over that grammar can only confirm the program's instructions."""
    targets = catalogue._machine_module('machine_code.targets')
    target, grammar = value['problem']['target'], value['problem'].get('grammar', [])
    forms = [targets.encode_instruction(target, form) for form in grammar]
    tail = targets.encode_program(target, [], limits=catalogue._machine_module("machine_code.model").limits(value['problem']))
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
    return targets.encode_program(problem['target'], problem.get('grammar', []), limits=catalogue._machine_module("machine_code.model").limits(problem)).hex() == value['code_hex']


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
        self.assertEqual((routes.count('search'), routes.count('proposal')), (25, 96))  # as the guide states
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
        repeated = {'code_hex': targets.encode_program(target, program, limits=catalogue._machine_module("machine_code.model").limits("zeno-fcis/machine-problem/1")).hex(),
                    'problem': {'target': target, 'grammar': program[:2]}}
        self.assertTrue(own_instruction_grammar(repeated))
        # Real searches: the grammar has forms the program does not use.
        for name in ('add64-x86', 'is-power-of-two-x86', 'umax-x86', 'abs-rv64i'):
            self.assertFalse(own_instruction_grammar(kernels[name]), name)

    def test_proposals_out_of_grammar_order_are_the_ones_the_guide_names(self):
        kernels = self.kernels()
        reordered = sorted(name for name, value in kernels.items()
                           if value['route'] == 'proposal' and not grammar_in_program_order(value))
        # The search over the grammar chose the order: the nine the guide counts among the first 2.8 additions, and
        # one Bit Twiddling Hacks entry.
        search_chose_order = ['average-ceiling-unsigned-rv64i', 'average-floor-unsigned-rv64i',
                              'contains-byte-above-126-x86', 'isolate-lowest-clear-bit-rv64i', 'nlz-equal-rv64i',
                              'nlz-greater-or-equal-x86', 'nlz-less-x86', 'signed-saturating-sub-rv64i',
                              'trailing-zeros-mask-rv64i', 'umax-rv64i']
        # The code uses one form more than once, so no listing of the grammar encodes to it.
        repeated_form = ['contains-byte-above-126-rv64i', 'reverse-byte-bits-rv64i', 'reverse-byte-bits-x86']
        self.assertEqual(reordered, sorted(search_chose_order + repeated_form))
        for name in reordered:
            self.assertTrue(own_instruction_grammar(kernels[name]), name)
        for name in search_chose_order:
            self.assertEqual(len(kernels[name]['problem']['grammar']), kernels[name]['cost']['instructions'], name)
        for name in repeated_form:
            self.assertLess(len(kernels[name]['problem']['grammar']), kernels[name]['cost']['instructions'], name)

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
        self.assertEqual([(i['check'], i['state'], i['basis']) for i in row['evidence']],
                         [('decoded', 'decoded-machine-checked', 'rechecked-now'),
                          ('calling-convention', 'abi-qualified', 'rechecked-now')])
        self.assertEqual(row['quality']['level'], 3)  # no RV64I execution here: no second method
        row = catalogue.entry('kernel:abs-x86')  # the native run comes from the record, bound to these bytes
        self.assertEqual([(i['check'], i['basis']) for i in row['evidence'] if i['check'] != 'timing'],
                         [('decoded', 'rechecked-now'), ('calling-convention', 'rechecked-now'),
                          ('native', 'bound-record')])

    def test_recheck_reports_exactly_the_requested_x86_kernel_with_native_execution(self):
        value = catalogue.recheck('kernel:abs-x86')
        self.assertEqual(value['status'], 'established')
        self.assertEqual(value['exit'], 0)
        states = [item['state'] for item in value['evidence']]
        self.assertEqual(states[:2], ['decoded-machine-checked', 'abi-qualified'])
        here = platform.machine() in ('x86_64', 'AMD64') and sys.platform.startswith('linux')
        native = [(item['state'], item['basis']) for item in value['evidence'] if item['check'] == 'native']
        if here:  # the run now replaces the recorded run
            self.assertEqual(native, [('native-tested', 'rechecked-now')])
        else:  # it cannot run here: the recorded run stays and the reason is shown beside it
            self.assertEqual(native[-1], ('not-established', 'rechecked-now'))
        self.assertIn(value['quality']['level'], (3, 4))
        self.assertEqual(value['authority'], 'none')

    def test_a_stale_observation_never_decides_a_recheck(self):
        stale = [catalogue._evidence('timing', 'stale', 'paired timing against GCC -O2', None, basis='recorded',
                                     reason='the recorded campaign timed other bytes for this kernel')]
        with patch.object(catalogue, '_timing_evidence', return_value=stale):
            value = catalogue.recheck('kernel:clear-lowest-set-bit-rv64i')
        self.assertIn('stale', [item['state'] for item in value['evidence']])
        self.assertEqual((value['status'], value['exit']), ('established', 0))

    def test_a_palette_measured_against_changed_library_costs_rechecks_as_stale(self):
        """Only paired timing is ignored: a palette whose one item is stale is stale (exit 65), never established."""
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp) / 'machine-code'
            shutil.copytree(catalogue.MACHINE / 'kernels', root / 'kernels')
            (root / 'palettes').mkdir()
            source = catalogue.MACHINE / 'palettes' / 'x86-rightmost-bits.json'
            value = json.loads(source.read_text())
            outcome = value['measured']['outcomes'][0]
            outcome['library_cost'] = dict(outcome['library_cost'], bytes=outcome['library_cost']['bytes'] + 1)
            (root / 'palettes' / source.name).write_bytes(palettes.canonical(value) + b'\n')
            with patch.object(catalogue, 'MACHINE', root), patch.object(catalogue, 'REPOSITORY', Path(temp)):
                result = catalogue.recheck('palette:x86-rightmost-bits')
        self.assertEqual([(i['state'], i['basis']) for i in result['evidence']], [('stale', 'recorded')])
        self.assertEqual((result['status'], result['exit']), ('stale', 65))

    def test_a_native_run_that_fails_here_replaces_the_recorded_run(self):
        """The recorded native run stays only when this host cannot run the kernel; a run that was attempted and
        failed replaces it, so the grade no longer rests on the recorded run."""
        native = catalogue._machine_module('machine_code.native')
        crashed = {'status': 'error', 'reason': 'runner wrote a short result file', 'vectors': 512}
        with patch.object(native, 'unsupported_host', return_value=None), \
                patch.object(native, 'execute', return_value=crashed):
            value = catalogue.recheck('kernel:abs-x86')
        native_items = [(i['state'], i['basis']) for i in value['evidence'] if i['check'] == 'native']
        self.assertEqual(native_items, [('not-established', 'rechecked-now')])
        self.assertEqual((value['status'], value['exit']), ('not-established', 2))
        self.assertEqual(value['quality']['level'], 3)
        self.assertEqual(value['quality']['next']['criterion'], 'second-method')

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
