"""The defect log validates, every guard it names exists, and a fix without a guard is refused."""
import copy
import json
from pathlib import Path
import tempfile
import unittest

from catalogue import defects


class CommittedLog(unittest.TestCase):
    def test_the_committed_log_is_valid(self):
        value = defects.report()
        self.assertEqual((value['status'], value['problems']), ('valid', []))
        self.assertEqual(value['authority'], 'none')
        self.assertEqual(value['metrics']['records'], len(value['records']))

    def test_every_fixed_record_is_guarded_and_every_open_one_is_listed(self):
        value = defects.load()
        metrics = defects.metrics(value)
        for record in value['records']:
            if record['status'] == 'fixed':
                self.assertTrue(record['guarded_by'], record['id'])
        self.assertEqual(metrics['open'], sorted(r['id'] for r in value['records'] if r['status'] == 'open'))
        self.assertTrue(set(metrics['unguarded']) >= set(metrics['open']))


class Validation(unittest.TestCase):
    def setUp(self):
        self.value = defects.load()
        self.fixed = next(record for record in self.value['records'] if record['status'] == 'fixed')

    def problems(self, mutate):
        value = copy.deepcopy(self.value)
        mutate(value['records'])
        return [item['problem'] for item in defects.check(value)]

    def test_a_fix_without_a_guard_is_refused(self):
        def strip(records):
            records[0]['guarded_by'] = []
        self.assertIn('a fixed defect needs at least one guarding test', self.problems(strip))

    def test_a_guard_that_names_a_missing_test_is_refused(self):
        def rename(records):
            records[0]['guarded_by'] = [records[0]['guarded_by'][0] + '_renamed']
        self.assertTrue(any('no such test in the file' in p for p in self.problems(rename)))

    def test_closed_fields_order_and_shape(self):
        cases = [
            lambda records: records[0].update(status='closed'),
            lambda records: records[0].update(severity='critical'),
            lambda records: records[1].update(id=records[0]['id']),
            lambda records: records[0].update(found='31 October'),
            lambda records: records[0].update(extra='field'),
            lambda records: records[0].pop('escape_cause'),
            lambda records: records[0].update(affects=[]),
            lambda records: records[0].update(commit='not-a-commit'),
            lambda records: next(r for r in records if r['status'] == 'open').update(fixed_in='2.8.0-dev'),
        ]
        for mutate in cases:
            self.assertTrue(self.problems(mutate))

    def test_guard_references_resolve_only_to_tests_that_run(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / 'tests').mkdir()
            (root / 'tests' / 'test_x.py').write_text(
                'import unittest\nclass Case(unittest.TestCase):\n    def test_a(self):\n        pass\n'
                '    def helper(self):\n        pass\n'
                '    @unittest.skip("later")\n    def test_skipped(self):\n        pass\n'
                '    @unittest.skipUnless(True, "host")\n    def test_conditional(self):\n        pass\n'
                'class Plain:\n    def test_b(self):\n        pass\n'
                'def test_top():\n    pass\ndef item():\n    pass\n')
            (root / 'tests' / 'tool.py').write_text('def test_like():\n    pass\n')
            (root / 'tests' / 'state.test.js').write_text(
                'test("named case", () => {});\n// test("commented case", () => {});\n'
                'latest("inner case", 1);\nconst s = \'test("quoted case", x)\';\n')
            for reference in ('tests/test_x.py::Case::test_a', 'tests/test_x.py::test_top',
                              'tests/test_x.py::Case::test_conditional', 'tests/state.test.js::named case'):
                self.assertIsNone(defects.resolve(reference, root), reference)
            for reference in ('tests/test_x.py::Case::test_b', 'tests/test_x.py::Other::test_a',
                              'tests/test_x.py', 'tests/missing.py::Case::test_a', '../outside.py::x::y',
                              'tests/state.test.js::other case', 'tests/test_x.py::::test_a',
                              'tests/test_x.py::Case::helper', 'tests/test_x.py::item', 'tests/test_x.py::Case',
                              'tests/test_x.py::Plain::test_b', 'tests/test_x.py::Case::test_skipped',
                              'tests/tool.py::test_like', 'tests/state.test.js::commented case',
                              'tests/state.test.js::inner case', 'tests/state.test.js::quoted case', 7):
                self.assertIsNotNone(defects.resolve(reference, root), reference)

    def test_malformed_records_are_reported_never_raised(self):
        for change in ({'id': 5}, {'found': '2026-19-39'}, {'fixed_in': True}, {'status': ['fixed']},
                       {'guarded_by': 'x'}, {'affects': [3]}):
            value = copy.deepcopy(self.value)
            value['records'][0].update(change)
            with self.subTest(change=change):
                self.assertTrue(defects.check(value))

    def test_a_symlinked_or_foreign_log_is_refused(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / 'log.json'
            path.write_text(json.dumps({'schema': 'something-else', 'records': []}))
            with self.assertRaises(defects.DefectLogError):
                defects.load(path)
            link = Path(temp) / 'link.json'
            link.symlink_to(defects.LOG)
            with self.assertRaises(defects.DefectLogError):
                defects.load(link)


if __name__ == '__main__':
    unittest.main()
