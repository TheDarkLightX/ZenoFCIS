"""Command-line exit codes follow the shared contract: 0 positive verdict or completed query, 1 negative verdict,
2 unknown, 3 tool or filesystem failure, 64 usage error, 65 refused input. A tool failure is never a verdict."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

WORKBENCH = Path(__file__).resolve().parents[1]
REPOSITORY = WORKBENCH.parents[1]
CLI = WORKBENCH / 'cli.py'


def run(*arguments, timeout=900):
    result = subprocess.run([sys.executable, '-B', str(CLI), *arguments], cwd=REPOSITORY, capture_output=True,
                            text=True, timeout=timeout)
    try:
        value = json.loads(result.stdout)
    except json.JSONDecodeError:
        value = None
    return result.returncode, value, result.stderr


class ExitCodes(unittest.TestCase):
    def test_usage_errors_exit_64(self):
        self.assertEqual(run('nonsense')[0], 64)
        self.assertEqual(run('compare')[0], 64)
        self.assertEqual(run('search', '--goal', 'membership', '--max-candidates', 'many')[0], 64)

    def test_unknown_or_invalid_inputs_are_refused_with_65(self):
        for arguments in (('compare', '--goal', 'nonsense'), ('compare', '--goal', 'membership', '--max-depth', '0'),
                          ('recipe', '--id', 'nonsense'), ('show', '--id', 'kernel:no-such-kernel'),
                          ('show', '--id', 'nonsense'), ('search', '--goal', 'nonsense'),
                          ('recheck', '--id', 'operator:binary-contains')):
            with self.subTest(arguments=arguments):
                code, value, stderr = run(*arguments)
                self.assertEqual(code, 65, (value, stderr[-400:]))
                self.assertEqual(value['status'], 'refused')
                self.assertNotIn('Traceback', stderr)

    def test_a_malformed_receipt_file_is_refused_and_a_missing_one_is_a_file_failure(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / 'receipt.json'
            path.write_text('{not json')
            self.assertEqual(run('replay', '--receipt', str(path))[0], 65)
            self.assertEqual(run('replay', '--receipt', str(Path(temp) / 'missing.json'))[0], 3)

    def test_search_receipt_replays_and_a_tampered_copy_is_a_negative_verdict(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / 'membership.json'
            code, value, _ = run('search', '--goal', 'membership', '--receipt-out', str(path))
            self.assertEqual((code, value['outcome']), (0, 'equivalent'))
            self.assertEqual(run('search', '--goal', 'membership', '--receipt-out', str(path))[0], 3)  # never replaced
            code, value, _ = run('replay', '--receipt', str(path))
            self.assertEqual((code, value['outcome']), (0, 'replayed'))
            receipt = json.loads(path.read_text())
            receipt['result']['counts']['checked'] += 1
            tampered = Path(temp) / 'tampered.json'
            tampered.write_text(json.dumps(receipt))
            self.assertEqual(run('replay', '--receipt', str(tampered))[0], 1)

    def test_comparison_receipt_replays(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / 'comparison.json'
            code, value, _ = run('compare', '--goal', 'membership', '--receipt-out', str(path))
            self.assertEqual((code, value['outcome']), (0, 'compared'))
            code, value, _ = run('replay', '--receipt', str(path))
            self.assertEqual(code, 0, value)

    def test_recipe_recheck_and_listing(self):
        code, value, _ = run('recipe', '--id', 'algo.lower-bound.v1')
        self.assertEqual((code, value['status']), (0, 'example-agreement'))
        code, value, _ = run('recheck', '--id', 'kernel:add64-x86')
        self.assertEqual((code, value['status']), (0, 'established'))
        code, value, _ = run('catalogue', '--kind', 'palette')
        self.assertEqual(code, 0)
        self.assertEqual({row['kind'] for row in value}, {'palette'})


if __name__ == '__main__':
    unittest.main()
