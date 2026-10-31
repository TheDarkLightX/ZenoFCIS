"""Fixed recipe execution boundary, pinning, portability, and evidence scope."""
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import known_recipe_examples as examples
from known_recipe_examples._pins import PINS
from known_recipe_examples._registry import RECIPES


class KnownRecipeExamplesTests(unittest.TestCase):
    def test_every_catalogue_id_is_executable_once(self):
        snapshot = json.loads((Path(__file__).resolve().parents[1] / 'core/catalogue_snapshot.json').read_text())
        ids = [row['id'] for row in examples.inventory()]
        self.assertEqual(len(ids), 24)
        self.assertEqual(len(set(ids)), 24)
        self.assertEqual(set(ids), {row['id'] for row in snapshot['entries']})
        for identifier in ids:
            with self.subTest(identifier=identifier):
                result = examples.run_example(identifier)
                self.assertTrue(result['executed'])
                self.assertTrue(result['equal'])
                self.assertEqual(result['status'], 'example-agreement')
                self.assertEqual(result['output'], result['reference'])
                self.assertEqual(result['authority'], 'none')
                self.assertIn('not proof or synthesis admission', result['scope'])
                self.assertLess(len(json.dumps(result, allow_nan=False)), 32768)

    def test_unknown_wrong_type_and_path_ids_refuse(self):
        class Trap:
            def __eq__(self, other):
                raise AssertionError('must not compare caller-defined objects')
        class StringSubclass(str):
            pass
        for identifier in (None, True, 0, [], {}, Trap(), StringSubclass('algo.bfs.v1'),
                           '../sources/sequences.py', '__import__("os")', '', 'algo.bfs.v1 '):
            with self.subTest(identifier=type(identifier).__name__):
                with self.assertRaises(ValueError):
                    examples.run_example(identifier)

    def test_only_id_is_accepted(self):
        with self.assertRaises(TypeError):
            examples.run_example('algo.bfs.v1', args=(1, (), 0))
        with self.assertRaises(TypeError):
            examples.run_example('algo.bfs.v1', source='/tmp/anything.py')

    def test_no_result_alias_or_module_cache(self):
        before_path, before_modules = tuple(sys.path), set(sys.modules)
        original = examples.run_example('algo.lower-bound.v1')
        original['reference'][1] = 999
        original['source']['files'][0]['sha256'] = 'wrong'
        original['fixture']['arguments'][0][0] = 999
        again = examples.run_example('algo.lower-bound.v1')
        self.assertEqual(again['output'], ['ok', 1])
        self.assertEqual(again['reference'], ['ok', 1])
        self.assertEqual(again['fixture']['arguments'][0][0], -2)
        self.assertNotEqual(again['source']['files'][0]['sha256'], 'wrong')
        self.assertEqual(before_path, tuple(sys.path))
        self.assertFalse(any(name.startswith('known_recipe_examples.reviewed.')
                             for name in set(sys.modules) - before_modules))

    def test_fixture_inputs_and_expected_are_immutable(self):
        def check(value):
            if type(value) is tuple:
                for element in value:
                    check(element)
            else:
                self.assertTrue(value is None or type(value) in (int, str, bool))
        for record in RECIPES:
            check(record)

    def test_copy_is_portable_and_unchanged_sources_match_metadata(self):
        provenance = json.loads((examples._ROOT / 'provenance.json').read_text())
        self.assertEqual(provenance['sources'], PINS)
        for name, source in PINS.items():
            self.assertEqual(hashlib.sha256((examples._ROOT / source['path']).read_bytes()).hexdigest(), source['sha256'])
            self.assertFalse(Path(source['origin']).is_absolute())
        with tempfile.TemporaryDirectory() as directory:
            package = Path(directory) / 'known_recipe_examples'
            shutil.copytree(examples._ROOT, package, ignore=shutil.ignore_patterns('__pycache__'))
            command = 'import known_recipe_examples as x; assert all(x.run_example(r["id"])["equal"] for r in x.inventory())'
            result = subprocess.run([sys.executable, '-B', '-c', command], cwd=directory,
                                    capture_output=True, text=True, timeout=10)
            self.assertEqual(result.returncode, 0, result.stderr)

    def test_changed_or_missing_source_refuses_before_execution(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            shutil.copytree(examples._ROOT, root / 'copy', ignore=shutil.ignore_patterns('__pycache__'))
            root = root / 'copy'
            for dependency in ('sequences', 'common'):
                target = root / PINS[dependency]['path']
                original = target.read_bytes()
                target.write_bytes(original + b'\nraise RuntimeError("must not execute")\n')
                with patch.object(examples, '_ROOT', root), patch.object(examples, '_load') as loader:
                    result = examples.run_example('algo.lower-bound.v1')
                    self.assertEqual(result['status'], 'source_changed')
                    self.assertFalse(result['executed'])
                    self.assertFalse(result['equal'])
                    loader.assert_not_called()
                    self.assertFalse(next(row for row in examples.inventory() if row['id']=='algo.lower-bound.v1')['executable'])
                target.write_bytes(original)
                with patch.object(examples, '_ROOT', root):
                    self.assertTrue(examples.run_example('algo.lower-bound.v1')['equal'])
            target.unlink()
            with patch.object(examples, '_ROOT', root), patch.object(examples, '_load') as loader:
                self.assertEqual(examples.run_example('algo.lower-bound.v1')['status'], 'source_changed')
                loader.assert_not_called()

    def test_symlink_source_is_refused(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / 'copy'
            shutil.copytree(examples._ROOT, root, ignore=shutil.ignore_patterns('__pycache__'))
            target = root / PINS['sequences']['path']
            target.unlink()
            target.symlink_to(examples._ROOT / PINS['sequences']['path'])
            with patch.object(examples, '_ROOT', root):
                self.assertEqual(examples.run_example('algo.lower-bound.v1')['status'], 'source_changed')

    def test_expected_value_is_not_candidate_echo(self):
        real_load = examples._load
        def wrong_load(verified):
            modules = real_load(verified)
            modules['sequences'].lower_bound = lambda *args: ('ok', 3)
            return modules
        with patch.object(examples, '_load', wrong_load):
            result = examples.run_example('algo.lower-bound.v1')
        self.assertTrue(result['executed'])
        self.assertFalse(result['equal'])
        self.assertEqual(result['status'], 'example-mismatch')
        self.assertEqual(result['reference'], ['ok', 1])
        self.assertEqual(result['output'], ['ok', 3])

    def test_equality_does_not_conflate_bool_and_integer(self):
        self.assertFalse(examples._same(('ok', True), ('ok', 1)))
        self.assertFalse(examples._same(['ok', 1], ('ok', 1)))
        self.assertTrue(examples._same(('ok', 1), ('ok', 1)))

    def test_all_adapter_files_edit_missing_symlink_refuse(self):
        original_identity = examples._adapter_identity()
        for filename in examples._ADAPTER_FILES:
            for mode in ('edit', 'missing', 'symlink'):
                with self.subTest(filename=filename, mode=mode), tempfile.TemporaryDirectory() as directory:
                    root = Path(directory) / 'copy'
                    shutil.copytree(examples._ROOT, root, ignore=shutil.ignore_patterns('__pycache__'))
                    target = root / filename
                    if mode == 'edit':
                        target.write_bytes(target.read_bytes() + b'\n# changed after import\n')
                    else:
                        target.unlink()
                        if mode == 'symlink':
                            target.symlink_to(examples._ROOT / filename)
                    with patch.object(examples, '_ROOT', root), patch.object(examples, '_load') as loader:
                        result = examples.run_example('algo.lower-bound.v1')
                        self.assertEqual(result['status'], 'source_changed')
                        self.assertFalse(result['executed'])
                        self.assertEqual(result['source']['adapter_files'], original_identity)
                        self.assertTrue(all(not row['executable'] for row in examples.inventory()))
                        loader.assert_not_called()

    def test_pre_and_post_candidate_adapter_changes_do_not_claim_agreement(self):
        real_load = examples._load
        for stage in ('before-candidate', 'after-candidate'):
            with self.subTest(stage=stage), tempfile.TemporaryDirectory() as directory:
                root = Path(directory) / 'copy'
                shutil.copytree(examples._ROOT, root, ignore=shutil.ignore_patterns('__pycache__'))
                target = root / '_registry.py'
                def change():
                    target.write_bytes(target.read_bytes() + b'\n# midcall change\n')
                def changed_load(verified):
                    modules = real_load(verified)
                    if stage == 'before-candidate':
                        change()
                    else:
                        original = modules['sequences'].lower_bound
                        def changed_candidate(*args):
                            value = original(*args)
                            change()
                            return value
                        modules['sequences'].lower_bound = changed_candidate
                    return modules
                with patch.object(examples, '_ROOT', root), patch.object(examples, '_load', changed_load):
                    result = examples.run_example('algo.lower-bound.v1')
                    self.assertEqual(result['status'], 'source_changed')
                    self.assertEqual(result['executed'], stage == 'after-candidate')
                    self.assertFalse(result['equal'])
                    self.assertIsNone(result['output'])

    def test_nontrivial_fixed_semantics(self):
        self.assertEqual(examples.run_example('strong-components-condensation')['output'],
                         ['ok', [[0,1],[2,3],[4]], [0,0,1,1,2], [[0,1],[1,2]]])
        self.assertEqual(examples.run_example('persistent-range-sum-point-assignment')['output'],
                         ['ok',8,14,3,9,8])
        self.assertEqual(examples.run_example('algo.sliding-window-extrema-earliest.v1')['output'],
                         ['ok',[[1,1,3,0],[1,1,4,3]]])


if __name__ == '__main__':
    unittest.main()
