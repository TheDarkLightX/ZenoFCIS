"""Source-bound finite evidence refuses changed admission code before a receipt."""
from pathlib import Path
from unittest.mock import patch
import unittest

import extended_review
import finite_routes
import negative_memory
import problem_card
import table_export
import ladder_same_under
import lift


class EvidenceIdentityTests(unittest.TestCase):
    def test_new_receipts_bind_common_notation_admission(self):
        original = Path.read_bytes
        core = Path(__file__).parent / 'zal_notation/core.py'
        def changed(path):
            data = original(path)
            return data + b'\n# offline source drift fixture\n' if path == core else data
        for module in (table_export, problem_card, extended_review, ladder_same_under, lift):
            with self.subTest(module=module.__name__), patch.object(Path, 'read_bytes', changed):
                # read_bytes uses buffered IO; replace that module's input seam
                # with the same exact source snapshots except the named dependency.
                with patch.object(module, 'read_bytes', lambda path, *args: changed(Path(path))):
                    with self.assertRaisesRegex(ValueError, 'changed'): module.identity()
        with patch.object(Path, 'read_bytes', changed):
            with self.assertRaisesRegex(ValueError, 'changed'):
                finite_routes.envelope({'status':'checked'}, {}, 'offline QA')

    def test_negative_records_bind_numeric_admission(self):
        original = Path.read_bytes
        numbers = Path(__file__).parent / 'json_numbers.py'
        def changed(path):
            raw = original(path)
            return raw + b'\n# offline source drift fixture\n' if path == numbers else raw
        with patch.object(Path, 'read_bytes', changed):
            with self.assertRaisesRegex(ValueError, 'checker source changed'):
                negative_memory.context({'subject': {'tag':'qa','revision':'qa'}, 'profile':'qa'})

    def test_route_card_names_the_loaded_implementation(self):
        card = finite_routes.envelope({'status':'checked'}, {}, 'offline QA')['evidence_card']
        version = card['problem']['semantics_version']
        self.assertIs(type(version), dict)
        self.assertEqual(version['profile'], 'zal/finite-routes/1')
        self.assertEqual(len(version['checker_identity']), 64)

if __name__ == '__main__': unittest.main()
