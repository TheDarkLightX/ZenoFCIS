"""Unified catalogue index: closed entries, honest coverage, ZAL-derived filtering, fresh rechecks, HTTP routes."""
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
from server import WorkbenchServer

FIELDS = {'schema', 'id', 'kind', 'title', 'summary', 'contract', 'evidence', 'ontology_classes', 'syllabus',
          'sources', 'links', 'dedup', 'authority'}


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
                    self.assertEqual(item['meaning'], catalogue.EVIDENCE_STATES[item['state']])
                self.assertTrue(set(row['syllabus']) <= known)
                self.assertIn('owner-local-91-entry-idiom-catalogue', row['dedup']['not_checked_against'])

    def test_kernel_entries_mirror_the_library_files_exactly(self):
        files = sorted(path.stem for directory in catalogue.KERNEL_DIRECTORIES
                       for path in (catalogue.MACHINE / directory).glob('*.json'))
        kernels = sorted(row['id'].split(':', 1)[1] for row in self.rows if row['kind'] == 'kernel')
        self.assertEqual(kernels, files)
        for row in self.rows:
            if row['kind'] == 'kernel':
                states = [item['state'] for item in row['evidence']]
                self.assertEqual(states[:2], ['decoded-machine-checked', 'abi-qualified'])
                self.assertEqual('native-tested' in states, row['contract']['target'].startswith('x86_64'))

    def test_goals_operators_and_recipes_come_from_the_engine_and_pinned_examples(self):
        kinds = {}
        for row in self.rows:
            kinds[row['kind']] = kinds.get(row['kind'], 0) + 1
        self.assertEqual(kinds['goal'], 4)
        self.assertEqual(kinds['operator'], 28)
        self.assertEqual(kinds['recipe'], 24)
        controls = [row for row in self.rows if 'NegativeControl' in row['ontology_classes']]
        self.assertTrue(any(row['id'] == 'operator:graph-vertex-identity-control' for row in controls))
        for row in self.rows:
            if row['kind'] == 'operator':
                self.assertEqual([item['state'] for item in row['evidence']], ['component-only'])

    def test_summary_counts_agree_with_entries(self):
        value = catalogue.summary(self.rows, self.sources)
        self.assertEqual(value['entries'], len(self.rows))
        self.assertEqual(sum(value['by_kind'].values()), len(self.rows))
        self.assertEqual(value['denominator'], 75)
        self.assertEqual(sum(value['coverage_totals'].values()), 75)
        self.assertEqual(value['authority'], 'none')


class Coverage(unittest.TestCase):
    def row(self, identifier, kind, state, syllabus):
        return {'id': identifier, 'kind': kind, 'syllabus': [syllabus],
                'evidence': [{'state': state}]}

    def test_status_rule_distinguishes_checked_example_only_and_missing(self):
        rows = [self.row('recipe:a', 'recipe', 'example-agreement', 'adm2-14.1'),
                self.row('family:b', 'family', 'finite-checked', 'adm2-14.2'),
                self.row('operator:c', 'operator', 'component-only', 'adm2-14.3')]
        value = catalogue.coverage(rows)
        status = {p['id']: p['status'] for p in value['problems']}
        self.assertEqual(status['adm2-14.1'], 'example-only')
        self.assertEqual(status['adm2-14.2'], 'checked')
        self.assertEqual(status['adm2-14.3'], 'missing')  # operators never cover a syllabus problem
        self.assertEqual(value['denominator'], 75)
        self.assertIn('not that the whole problem is solved', value['scope'])

    def test_unknown_syllabus_id_refuses(self):
        bad = dict(catalogue.entries()[0][0], syllabus=['adm2-99.9'])
        with patch.object(catalogue, '_goal_entries', return_value=[bad]):
            with self.assertRaisesRegex(catalogue.CatalogueError, 'unknown syllabus'):
                catalogue.entries()


class Query(unittest.TestCase):
    def test_target_and_kind_classification(self):
        value = catalogue.query(['MachineKernel', 'TargetRV64I'])
        self.assertTrue(value['matches'])
        for match in value['matches']:
            self.assertEqual(match['kind'], 'kernel')
            self.assertTrue(catalogue.entry(match['id'])['contract']['target'].startswith('rv64i'))
        self.assertEqual(value['authority'], 'none')

    def test_derived_class_is_explained_as_derived(self):
        value = catalogue.query(['SequenceInput'], 'operator')
        derived = [m for m in value['matches'] if m['explanation']['SequenceInput'] == 'derived']
        self.assertTrue(derived)  # NondecreasingQueries -> SequenceInput, by axiom
        for match in derived:
            self.assertNotIn('SequenceInput', catalogue.entry(match['id'])['ontology_classes'])

    def test_unknown_class_matches_nothing_and_is_reported(self):
        value = catalogue.query(['NoSuchClass'])
        self.assertEqual(value['matches'], [])
        self.assertEqual(value['unknown_classes'], ['NoSuchClass'])
        self.assertIn('unknown', value['scope'])

    def test_bad_requests_refuse(self):
        for required, kind in ((None, None), ([], None), (['a'] * 9, None), ([1], None), (['MachineKernel'], 'x')):
            with self.assertRaises(catalogue.CatalogueError):
                catalogue.query(required, kind)


class Recheck(unittest.TestCase):
    def test_a_kernel_rechecks_freshly(self):
        value = catalogue.recheck('kernel:clear-lowest-set-bit-rv64i')
        self.assertEqual(value['exit'], 0, value['stderr_tail'])
        self.assertEqual([k['status'] for k in value['output']['kernels']], ['equivalent'])
        self.assertEqual(value['authority'], 'none')

    def test_components_and_unknown_ids_refuse(self):
        with self.assertRaisesRegex(catalogue.CatalogueError, 'no standalone recheck'):
            catalogue.recheck('operator:binary-contains')
        with self.assertRaisesRegex(catalogue.CatalogueError, 'unknown'):
            catalogue.recheck('kernel:not-a-kernel')

    def test_symlinked_source_refuses(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp) / 'machine-code'
            for directory in catalogue.KERNEL_DIRECTORIES:
                (root / directory).mkdir(parents=True)
            source = catalogue.MACHINE / 'kernels' / 'abs-x86.json'
            os.symlink(source, root / 'kernels' / 'abs-x86.json')
            with patch.object(catalogue, 'MACHINE', root), patch.object(catalogue, 'REPOSITORY', Path(temp)):
                with self.assertRaisesRegex(catalogue.CatalogueError, 'symlinked'):
                    catalogue._kernel_entries()

    def test_source_outside_the_repository_refuses(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            for directory in catalogue.KERNEL_DIRECTORIES:
                (root / directory).mkdir()
            with patch.object(catalogue, 'MACHINE', root):
                with self.assertRaisesRegex(catalogue.CatalogueError, 'outside the repository'):
                    catalogue._kernel_entries()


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
        conn = http.client.HTTPConnection('127.0.0.1', self.port, timeout=60)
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

    def test_query_needs_the_session_token_and_an_exact_body(self):
        body = {'classes': ['MachineKernel'], 'kind': 'kernel'}
        self.assertEqual(self.call('/api/catalogue-query', body, token=False)[0], 400)
        self.assertEqual(self.call('/api/catalogue-query', dict(body, extra=1))[0], 400)
        self.assertEqual(self.call('/api/catalogue-query', {'classes': 'MachineKernel', 'kind': None})[0], 400)
        status, value = self.call('/api/catalogue-query', body)
        self.assertEqual(status, 200, value)
        self.assertTrue(value['matches'])
        self.assertEqual(self.call('/api/catalogue?kind=kernel')[0], 404)


if __name__ == '__main__':
    unittest.main()
