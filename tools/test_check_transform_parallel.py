"""Keep serial answer selection bound to the evaluator and exact receipt bytes."""
import json
import unittest
from unittest.mock import patch

import check_transform_parallel as parity


class SerialKnownAnswers(unittest.TestCase):
    def test_rebound_answers_are_checked_with_their_exact_receipt(self):
        directory, = [path for path in parity.VECTORS.iterdir() if path.is_dir()]
        subject = next(row for row in parity.vectors() if "receipt" in row["vector"])
        vector = subject["vector"]
        expected = json.loads((directory / vector["expected"]).read_text())
        bare = {"exit": vector["exit"], "report": expected}
        serial = {**bare, "receipt": parity.sha(directory / vector["receipt"])}
        with patch.object(parity, "invoke", side_effect=[serial, bare]):
            self.assertEqual(parity.serial_runs(None, None, subject), serial)
        with patch.object(parity, "invoke", side_effect=[{**serial, "receipt": "wrong"}, bare]):
            with self.assertRaisesRegex(ValueError, "receipt differs from its known-answer bytes"):
                parity.serial_runs(None, None, subject)


if __name__ == "__main__":
    unittest.main()
