"""Finite checks of the recipe examples that carry their own check definition in their pinned module."""
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

import known_recipe_examples as adapter
import recipe_checks


class RecipeFiniteChecks(unittest.TestCase):
    def test_every_defined_recipe_is_finite_checked_with_the_declared_case_count(self):
        results = recipe_checks.check_all()
        self.assertEqual(len(results), 13)
        for result in results:
            with self.subTest(recipe=result['id']):
                self.assertEqual(result['status'], 'finite-checked', result)
                self.assertEqual(result['cases_checked'], result['expected_count'])
                self.assertEqual(result['mutant'], 'refuted')
                self.assertEqual(result['authority'], 'none')
        self.assertEqual(sum(r['cases_checked'] for r in results), 76497)

    def test_unknown_recipe_refuses(self):
        with self.assertRaises(ValueError):
            recipe_checks.check('upper_bound_sorted_integer_tuple')  # no in-module reference: example only

    def test_a_planted_wrong_candidate_is_reported_with_a_counterexample(self):
        original = recipe_checks._definition

        def wrong(module, key):
            definition = original(module, key)
            return dict(definition, candidate=definition['mutant'])
        with patch.object(recipe_checks, '_definition', wrong):
            result = recipe_checks.check('algo.lower-bound.v1')
        self.assertEqual(result['status'], 'mismatch')
        self.assertIsNotNone(result['counterexample'])

    def test_a_surviving_mutant_makes_the_domain_weak(self):
        original = recipe_checks._definition

        def toothless(module, key):
            definition = original(module, key)
            return dict(definition, mutant=definition['oracle'], negative_cases=())
        with patch.object(recipe_checks, '_definition', toothless):
            result = recipe_checks.check('algo.integer-power.v1')
        self.assertEqual(result['status'], 'weak-domain')

    def test_a_changed_source_refuses_before_execution(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp) / 'copy'
            shutil.copytree(adapter._ROOT, root, ignore=shutil.ignore_patterns('__pycache__'))
            target = root / 'sources' / 'sequences.py'
            target.write_bytes(target.read_bytes() + b'\n# changed\n')
            with patch.object(adapter, '_ROOT', root), patch.object(adapter, '_load') as loader:
                result = recipe_checks.check('algo.lower-bound.v1')
            loader.assert_not_called()
        self.assertEqual(result['status'], 'source-changed')
        self.assertEqual(result['cases_checked'], 0)


if __name__ == '__main__':
    unittest.main()
