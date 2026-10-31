import copy
import hashlib
import unittest
from unittest.mock import patch
from . import AdapterError, examples, identity, parse_contract
from zal_notation.ontology import replay_ontology
from zal_notation.ontology_cnl import parse_ontology_cnl, render_ontology_cnl

class ActualZalIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.example = examples()[0]
        self.source = self.example['zal_source']
    def test_real_frontend_and_replay_all_four_examples(self):
        for e in examples():
            r = parse_contract(e['zal_source'], e['id'])
            self.assertEqual(r['classification']['status'], 'classified')
            self.assertTrue(r['ontology_receipt']['replay']['matches_replay'])
            self.assertEqual(r['behavioral_authority'], 'none')
            self.assertEqual(r['source_sha256'], hashlib.sha256(e['zal_source'].encode()).hexdigest())
            self.assertEqual(parse_ontology_cnl(render_ontology_cnl(r['ontology'])), r['ontology'])
    def test_missing_fact_is_unknown_not_false(self):
        s = self.source.replace('Fact "request-goal": "request" is "MembershipGoal".\n', '')
        with self.assertRaisesRegex(AdapterError, 'unknown'):
            parse_contract(s, 'membership')
    def test_no_free_text_or_supported_prefix_acceptance(self):
        with self.assertRaises(AdapterError):
            parse_contract(self.source + '\nplease prove everything', 'membership')
    def test_wrong_goal_or_identity_rejected(self):
        with self.assertRaises(AdapterError):
            parse_contract(self.source, 'first-original-index')
    def test_inconsistent_rejected(self):
        s = self.source + 'Axiom "conflict": no individual is both "ExactIntegers" and "FiniteSequenceQuery".\n'
        with self.assertRaisesRegex(AdapterError, 'inconsistent'):
            parse_contract(s, 'membership')
    def test_budget_rejected(self):
        # Valid statements padded with blank lines: only the byte budget can refuse this source.
        self.assertEqual(parse_contract(self.source + '\n' * 1000, 'membership')['classification']['status'],
                         'classified')
        with self.assertRaisesRegex(AdapterError, 'byte budget'):
            parse_contract(self.source + '\n' * 512001, 'membership')

    def test_in_tree_number_policy_refuses_what_the_vendored_copy_accepted(self):
        # Deliberate change from the vendored frontend: ZAL's own JSON number policy now applies to Origin values.
        for value, reason in (('-0', 'negative-zero'), ('0.10000000000000000555', 'inexact-decimal')):
            with self.subTest(value=value), self.assertRaisesRegex(AdapterError, reason):
                parse_contract(self.source + 'Origin {"a":' + value + '}.\n', 'membership')
    def test_tampered_receipt_does_not_replay(self):
        r = parse_contract(self.source, 'membership')
        tampered = copy.deepcopy(r['classification'])
        tampered['types']['request'].append('Invented')
        self.assertFalse(replay_ontology(r['ontology'], tampered)['matches_replay'])
    def test_opaque_origin_is_not_behavioral_authority(self):
        r = parse_contract(self.source + 'Origin {"proved":true,"execute":"anything"}.\n', 'membership')
        self.assertEqual(r['behavioral_authority'], 'none')
    def test_file_identity_checked(self):
        import zal_adapter
        with patch.object(zal_adapter, '_INITIAL_FILES', {}):
            with self.assertRaisesRegex(AdapterError, 'changed'):
                identity()
    def test_huge_origin_integer_is_typed_refusal(self):
        source = self.source + '\nOrigin {"a":' + '9' * 5000 + '}.\n'
        with self.assertRaises(AdapterError):
            parse_contract(source, 'membership')

    def test_four_registered_goals(self):
        self.assertEqual({e['id'] for e in examples()},
                         {'membership', 'first-original-index', 'batch-lower-bounds', 'graph-reachability'})

    def test_new_goals_require_derived_mapping_obligations(self):
        for e in examples()[2:]:
            source = e['zal_source']
            axiom = 'batch-order-routing' if e['id'] == 'batch-lower-bounds' else 'graph-mapping-routing'
            source = '\n'.join(line for line in source.splitlines()
                               if not line.startswith('Axiom "' + axiom + '"'))
            with self.assertRaisesRegex(AdapterError, 'unknown'):
                parse_contract(source, e['id'])

    def test_cross_goal_conflicts_rejected_for_every_pair(self):
        from . import GOALS
        for e in examples():
            for other_id, goal in GOALS.items():
                if other_id != e['id']:
                    source = e['zal_source'] + f'Fact "other-goal": "request" is "{goal}".\n'
                    with self.assertRaisesRegex(AdapterError, 'Ambiguous'):
                        parse_contract(source, e['id'])

    def test_in_tree_frontend_identity(self):
        value = identity()
        self.assertEqual(value['schema'], 'zenofcis.zal-adapter-identity/2')
        self.assertEqual(set(value['frontend_git_blobs']), {'core.py', 'ontology.py', 'ontology_cnl.py', 'LICENSE'})
        for name in ('zal_notation', 'zal_notation.core', 'zal_notation.ontology', 'zal_notation.ontology_cnl'):
            self.assertIn(name, value['loaded_module_sha256'])

    def test_every_loaded_zal_module_is_bound_and_inside_the_package(self):
        import sys
        import zal_adapter
        names = {name for name in sys.modules if name == 'zal_notation' or name.startswith('zal_notation.')}
        self.assertTrue(set(zal_adapter.LOADED_MODULES) <= names)
        for name in zal_adapter.LOADED_MODULES:
            self.assertTrue(zal_adapter._module_path(name).is_relative_to(zal_adapter.PACKAGE_ROOT))

    def test_changed_zal_module_bytes_refuse(self):
        import zal_adapter
        changed = copy.deepcopy(zal_adapter._INITIAL_FILES)
        changed['zal_modules']['zal_notation.ontology'] = '0' * 64
        with patch.object(zal_adapter, '_INITIAL_FILES', changed):
            with self.assertRaisesRegex(AdapterError, 'changed'):
                parse_contract(self.source, 'membership')

if __name__ == '__main__':
    unittest.main()


class OnDiskIdentity(unittest.TestCase):
    """Real byte changes on disk and foreign packages, in a separate process over a copied tree."""

    def _tree(self, temp):
        import shutil
        from pathlib import Path
        import zal_adapter
        root = Path(temp)
        shutil.copytree(zal_adapter.ROOT, root / 'tools' / 'catalogue_workbench' / 'zal_adapter',
                        ignore=shutil.ignore_patterns('__pycache__'))
        shutil.copytree(zal_adapter.IN_TREE_PACKAGE, root / 'integrations' / 'zal' / 'zal_notation',
                        ignore=shutil.ignore_patterns('__pycache__'))
        return root

    def _run(self, root, code):
        import subprocess
        import sys
        return subprocess.run([sys.executable, '-B', '-c', code], cwd=root / 'tools' / 'catalogue_workbench',
                              capture_output=True, text=True, timeout=120, env={'PATH': '/usr/bin:/bin'})

    def test_in_tree_package_is_the_one_loaded(self):
        import zal_adapter
        self.assertTrue(zal_adapter.IN_TREE)
        self.assertEqual(zal_adapter.PACKAGE_ROOT, zal_adapter.IN_TREE_PACKAGE)
        self.assertEqual(identity()['package'], 'integrations/zal/zal_notation')

    def test_a_module_edited_on_disk_after_import_refuses(self):
        import tempfile
        with tempfile.TemporaryDirectory() as temp:
            root = self._tree(temp)
            code = ('import zal_adapter, pathlib\n'
                    'zal_adapter.identity()\n'
                    'path = zal_adapter.PACKAGE_ROOT / "ontology.py"\n'
                    'path.write_bytes(path.read_bytes() + b"\\n# edited\\n")\n'
                    'try:\n    zal_adapter.identity()\nexcept zal_adapter.AdapterError as error:\n'
                    '    print("refused", error)\n')
            result = self._run(root, code)
            self.assertIn('refused Adapter or ZAL files changed', result.stdout, result.stderr)

    def test_a_foreign_package_imported_first_refuses(self):
        import shutil
        import tempfile
        with tempfile.TemporaryDirectory() as temp:
            root = self._tree(temp)
            shutil.copytree(root / 'integrations' / 'zal' / 'zal_notation', root / 'elsewhere' / 'zal_notation')
            code = ('import sys\nsys.path.insert(0, %r)\nimport zal_notation\n'
                    'try:\n    import zal_adapter\nexcept Exception as error:\n    print("refused", error)\n'
                    % str(root / 'elsewhere'))
            result = self._run(root, code)
            self.assertIn('refused', result.stdout, result.stderr)
            self.assertIn('outside this repository', result.stdout)

