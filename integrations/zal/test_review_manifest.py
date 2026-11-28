"""Manifest admission controls; no solver or fixture generation in these tests."""
import copy
import json
import os
from pathlib import Path
import unittest

from check_review_workspace import check_registration


class ManifestTests(unittest.TestCase):
    def setUp(self):
        packet = Path(os.environ.get('ZENO_FCIS_ZAL_REVIEW_PACKET',
                                     Path(__file__).resolve().parents[3] / 'packet'))
        self.manifest = json.loads((packet / 'CONTROL-MANIFEST.json').read_text())
        self.registration = (packet / 'REGISTRATION.md').read_text()

    def test_registered_inventory_and_mutations_are_exact(self):
        check_registration(self.manifest, self.registration)
        for field in ('fixture_and_mutation', 'query_and_premise', 'expected_text', 'obligation_text'):
            changed = copy.deepcopy(self.manifest)
            changed['controls'][0][field] += ' changed'
            with self.assertRaisesRegex(AssertionError, 'A0: registered row differs'):
                check_registration(changed, self.registration)
        for changed in (self.manifest['controls'][:-1], self.manifest['controls'][::-1],
                        self.manifest['controls'] + [self.manifest['controls'][0]]):
            with self.assertRaisesRegex(AssertionError, 'control coverage and order'):
                check_registration({**self.manifest, 'controls': changed}, self.registration)
        with self.assertRaisesRegex(AssertionError, 'registration drift'):
            check_registration(self.manifest, self.registration + '\n')


if __name__ == '__main__':
    unittest.main()
