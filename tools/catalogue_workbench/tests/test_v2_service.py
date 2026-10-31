import json
from pathlib import Path
import hashlib
import tempfile
import unittest
from unittest.mock import patch
import server
from core import engine
from core.strict import Refusal, canonical


class V2ServiceTests(unittest.TestCase):
    def test_fixed_example_service_all_registered_ids(self):
        inventory = server.recipe_inventory()
        self.assertEqual(len(inventory), 24)
        for row in inventory:
            result = server.run_recipe_example({'id': row['id']})
            self.assertEqual(result['status'], 'example-agreement')
            self.assertTrue(result['equal'])
            self.assertLessEqual(len(canonical(result)), 32768)

    def test_recipe_route_has_no_input_or_path_escape(self):
        for request in ({'id': '../core/engine.py'}, {'id': True}, {'id': 'x' * 129}, {'id': 'x', 'input': []}):
            with self.assertRaises(ValueError): server.run_recipe_example(request)

    def test_workload_report_stale_missing_and_exact_source(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / 'evaluation').mkdir()
            path = root / 'evaluation' / 'workload_summary.json'
            with patch.object(server, 'ROOT', root):
                with self.assertRaisesRegex(Refusal, 'not available'): server.workload_report()
                digest = lambda name: hashlib.sha256((root / 'evaluation' / name).read_bytes()).hexdigest()
                for name in ('PLAN.json', 'RESULTS.json', 'run_evaluation.py'):
                    (root / 'evaluation' / name).write_bytes(b'fixture ' + name.encode() + b'\n')
                report = dict(schema='zenofcis-workbench/workload-report/1', source_identity=engine.source_identity(),
                              goals={goal: {} for goal in engine.PLUGIN_MODULES}, scope=['fixture, not performance evidence'],
                              evaluation_source_sha256={'evaluation/PLAN.json': digest('PLAN.json'),
                                                        'evaluation/run_evaluation.py': digest('run_evaluation.py')},
                              results_sha256=digest('RESULTS.json'), plan_sha256=digest('PLAN.json'))
                path.write_bytes(canonical(report))
                self.assertEqual(server.workload_report(), report)
                # The report's own plan, results and script digests are verified, not only the source identity.
                for name in ('RESULTS.json', 'run_evaluation.py'):
                    original = (root / 'evaluation' / name).read_bytes()
                    (root / 'evaluation' / name).write_bytes(original + b'changed\n')
                    with self.assertRaisesRegex(Refusal, 'stale'): server.workload_report()
                    (root / 'evaluation' / name).write_bytes(original)
                self.assertEqual(server.workload_report(), report)
                report['source_identity']['core_files_sha256']['engine.py'] = '0' * 64
                path.write_bytes(canonical(report))
                with self.assertRaisesRegex(Refusal, 'stale'): server.workload_report()
                path.write_text('x' * 131073)
                with self.assertRaisesRegex(Refusal, 'transport'): server.workload_report()


if __name__ == '__main__': unittest.main()
