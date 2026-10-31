"""Unified catalogue index: closed entries, evidence re-established when listed, honest coverage, isolated source
failures, ZAL-derived filtering, single-entry rechecks and HTTP routes."""
import copy
import http.client
import json
import os
from pathlib import Path
import shutil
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


def own_instruction_grammar(value):
    """True when the problem's grammar is the program's own instructions: the code is a sequence of grammar forms,
    then the return, that uses every form, so search over that grammar can only confirm the program."""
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
        self.assertIn(states[-1], ('native-tested', 'not-established'))  # not-established off x86-64 Linux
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
