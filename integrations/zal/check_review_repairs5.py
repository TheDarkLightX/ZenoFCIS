"""Lead-authorized fixture correction controls; caller holds the heavy lane."""
import json
from unittest.mock import patch

import results as r
import refund_recovery as recovery
from check_review_corpus import EMISSION
from check_review_repairs4 import row, validation


def run(snapshots, change, out, packet):
    # The old B23 substitution remains a negative, with its original bytes and
    # matching byte identities. No auxiliary data is used as a semantic oracle.
    data = snapshots['candidate-D'].wire()['adapter']
    data['provenance']['tests/zal-authority-examples.txt'] = 'not a semantic oracle\n'
    mapping = json.loads(data['provenance']['zal-source-map.json'])
    mapping['reference_sha256'] = r.digest(data['provenance']['tests/zal-authority-examples.txt'].encode())
    mapping['states'] = {}; mapping['events'] = {}
    data['provenance']['zal-source-map.json'] = json.dumps(mapping, indent=2)+'\n'
    candidate = r.Record.of(data)
    (out/'B51-untrusted-auxiliary-reference-adapter.json').write_bytes(candidate.raw)
    def observe():
        with patch.object(recovery.app_effects, 'lower', side_effect=AssertionError('validator called lower')):
            return validation(candidate)
    rows = [row('B51-untrusted-auxiliary-reference', EMISSION, observe)]
    (out/'repair5-results.json').write_bytes(r.encode(rows))
    return rows
