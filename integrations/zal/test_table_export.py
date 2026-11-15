"""Offline quality assurance of tool-made finite tables and provenance."""
from copy import deepcopy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import behavior2
from factory import lower, write_new
import table_export as tables
from zal_notation.reasoning import check_relation

SOURCE = '''zal 1;
machine isolated;
states a, b;
events tick;
context none;
initial a;
step atomic; frame control_only;
default reject closed unchanged;
rule stays: a + tick [true] -> accept a;
'''
TRAP = '''zal 2;
machine bounded;
states a, b;
events tick;
context none;
var x in 0..=1 initially 0;
initial a;
step atomic; frame control_and_variables;
default reject closed unchanged;
rule overflow: a + tick [true] -> accept a, x += 1;
'''


class TableExportTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.source = self.root / 'model.zal'
        self.source.write_text(SOURCE)

    def test_declared_domain_includes_unreachable_states(self):
        table = tables.generate(self.source)
        self.assertEqual([row['state'] for row in table['inputs']], ['a', 'b'])
        self.assertEqual(table['origin']['row_count'], 2)
        self.assertEqual(table['outputs'][table['rows'][1][0]]['class'], 'Reject')
        self.assertEqual(check_relation(table, table, require_provenance=True)['status'], 'checked')

    def test_T1_missing_or_altered_rows_and_stale_source_refuse(self):
        table = tables.generate(self.source)
        for field in ('inputs', 'rows'):
            bad = deepcopy(table)
            bad[field].pop()
            with self.assertRaises(ValueError):
                tables.require_provenance(bad)
        bad = deepcopy(table)
        bad['rows'][1] = bad['rows'][0]
        with self.assertRaisesRegex(ValueError, 'provenance mismatch'):
            check_relation(bad, table, require_provenance=True)
        self.source.write_text(SOURCE + '# new problem version\n')
        with self.assertRaisesRegex(ValueError, 'provenance mismatch'):
            tables.require_provenance(table)

    def test_T2_empty_rows_are_not_a_total_transfer(self):
        table = tables.generate(self.source)
        table['rows'][0] = []
        with self.assertRaisesRegex(ValueError, 'outcomes'):
            check_relation(table, table, require_provenance=True)
        self.assertEqual(tables.evidence(tables.generate(self.source))['shift_obligations']['total_transfer'], 'not-claimed')

    def test_T3_faults_are_explicit_not_dropped(self):
        self.source.write_text(TRAP)
        table = tables.generate(self.source)
        self.assertEqual(len(table['inputs']), 4)
        self.assertEqual(table['outputs'][table['rows'][1][0]]['fault'], 'range-trap')
        tables.require_provenance(table)

    def test_T4_T5_no_ranking_or_optimality(self):
        for case in ('T4-budget-stopped-cheaper-candidate', 'T5-sample-ranking'):
            with self.subTest(case=case):
                evidence = tables.evidence(tables.generate(self.source))
                self.assertEqual(evidence['cost']['kind'], 'none')
                self.assertEqual(evidence['result']['optimality'], 'not-claimed')
                self.assertEqual(evidence['result']['authority'], 'none')

    def test_export_examples_are_regenerated_from_the_model(self):
        directory = self.root / 'export'
        write_new(lower(behavior2.parse_any(SOURCE)), directory)
        table = tables.generate(directory, model_source=self.source)
        self.assertEqual(len(table['rows']), 2)
        tables.require_provenance(table)
        with self.assertRaisesRegex(ValueError, 'model-source'):
            tables.generate(directory)
        reference = directory / 'tests/zal-authority-examples.txt'
        reference.write_text(reference.read_text().splitlines()[0] + '\n')
        with self.assertRaisesRegex(ValueError, 'export differs'):
            tables.generate(directory, model_source=self.source)

    def test_cli_and_owned_results(self):
        output = self.root / 'table.json'
        run = subprocess.run([sys.executable, '-B', str(Path(__file__).with_name('run.py')), 'table',
                              str(self.source), '--out', str(output)], capture_output=True, text=True)
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual(json.loads(output.read_text()), tables.generate(self.source))
        evidence = tables.evidence(tables.generate(self.source))
        evidence['problem']['statement']['path'] = 'changed'
        self.assertEqual(tables.generate(self.source)['origin']['source']['path'], str(self.source))

    def test_untrusted_origin_and_boolean_flag_refuse(self):
        table = tables.generate(self.source)
        del table['origin']
        with self.assertRaisesRegex(ValueError, 'provenance required'):
            check_relation(table, table, require_provenance=True)
        with self.assertRaisesRegex(ValueError, 'Boolean'):
            check_relation(table, table, require_provenance=1)


if __name__ == '__main__':
    unittest.main()
