import importlib.util
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from language_verdict.wire import Refusal, canonical, digest


if importlib.util.find_spec("language_selection"):
    import language_selection as selection
else:
    selection = None


class SelectionTests(unittest.TestCase):
    def entry(self, name):
        method = getattr(selection, name, None)
        self.assertTrue(callable(method), f"selection entry point missing: {name}")
        return method

    def choose(self, families, **caps):
        try:
            return self.entry("choose")(families, **caps)
        except Refusal as error:
            self.fail(f"public-template selection was refused: {error}")

    def test_derived_bounds_and_three_formal_words(self):
        rows = self.entry("derive")(["copy_sync", "selector"])["families"]
        for family, baseline, total, first_gain in (
            ("copy_sync", 14, 20, 8), ("selector", 78, 140, 4)
        ):
            with self.subTest(family=family):
                row = rows[family]
                self.assertEqual((row["base"], row["keys"]), (baseline, total))
                self.assertEqual(row["first_gain"], {"body_nodes": first_gain, "formals": 2})
                self.assertEqual(row["first_full"], {"body_nodes": 8, "formals": 2})
                full = [word for word in row["three_formal_words"] if word["coverage"] == total]
                self.assertEqual(len(full), 18)
                self.assertEqual(len({canonical(word["body"]) for word in full}), len(full))

    def test_derived_body_bound_preserves_copy_gain(self):
        selected = self.choose(["copy_sync"])
        self.assertEqual(selected["coverage"]["copy_sync"], {"base": 14, "extended": 20, "keys": 20})
        self.assertEqual(selected["word_bounds"]["body_nodes"], 8)
        tightened = self.choose(["copy_sync"], body_cap=7)
        self.assertEqual(tightened["coverage"]["copy_sync"]["extended"], 14)

    def test_formal_cap_preserves_two_formal_word(self):
        selected = self.choose(["copy_sync"])
        self.assertEqual(selected["coverage"]["copy_sync"]["extended"], 20)
        words = selected["language"]["definitions"]
        self.assertEqual([d["args"] for d in words], [["Bool", "Bool"]])
        self.assertEqual(self.choose(["copy_sync"], formal_cap=2)["language"], selected["language"])
        tightened = self.choose(["copy_sync"], formal_cap=1)
        self.assertEqual(tightened["language"]["definitions"], [])

    def test_caller_caps_refuse_widening_and_invalid_values(self):
        choose = self.entry("choose")
        for caps in ({"body_cap": 9}, {"formal_cap": 3}, {"body_cap": 0},
                     {"formal_cap": True}, {"body_cap": 4.0}):
            with self.subTest(caps=caps), self.assertRaisesRegex(Refusal, "cap"):
                choose(["copy_sync"], **caps)

    def test_selection_digests_inputs_and_refuses_held_out_reads(self):
        choose = self.entry("choose")
        with TemporaryDirectory() as scratch:
            draw = Path(scratch) / "held-out-draw.json"
            draw.write_text(json.dumps({"tasks": [{"vector": 1234}]}))
            with patch.dict("os.environ", {"PLG_HELDOUT_DRAW": str(draw)}):
                result = self.choose(["copy_sync"], body_cap=3)
            inputs = result["inputs"]
            self.assertEqual(result["input_sha256"], digest(canonical(inputs)))
            self.assertEqual(len(inputs["templates"]), 1)
            pin = inputs["templates"][0]
            self.assertEqual(pin["family"], "copy_sync")
            self.assertEqual(pin["sha256"], digest(
                (Path(selection.__file__).parent / pin["path"]).read_bytes()))
            self.assertNotEqual(
                result["input_sha256"], self.choose(["copy_sync"], body_cap=2)["input_sha256"])

            score = selection._score_library

            for unissued in (draw, selection.TEMPLATE_ROOT / "selector.json"):
                def read_unauthorized(*args):
                    try:
                        unissued.read_bytes()
                    except Refusal:
                        pass
                    return score(*args)

                with patch.object(selection, "_score_library", side_effect=read_unauthorized):
                    with self.assertRaisesRegex(Refusal, "unauthorized selection input"):
                        choose(["copy_sync"], body_cap=3)

    def test_equal_gain_and_size_use_canonical_order(self):
        chosen = self.choose(["selector"], body_cap=4)
        candidates = selection._word_candidates
        with patch.object(selection, "_word_candidates",
                          side_effect=lambda *args: tuple(reversed(candidates(*args)))):
            reversed_order = self.choose(["selector"], body_cap=4)
        self.assertEqual(chosen["language"], reversed_order["language"])
        self.assertEqual(len(chosen["language"]["definitions"]), 1)

    def test_scores_extended_coverage_on_the_declared_keys(self):
        chosen = self.choose(["selector"], body_cap=4)
        self.assertEqual(chosen["coverage"]["selector"], {"base": 78, "extended": 94, "keys": 140})
        self.assertEqual(chosen["gain"], 16)

    def test_development_compression_score_still_available(self):
        score = self.entry("development_compression_score")
        word = {"id": "f0", "args": ["Bool", "Bool"], "result": "Bool",
                "body": ["or", ["arg", 0], ["not", ["arg", 1]]]}
        root = ["or", ["port", 0], ["not", ["port", 1]]]
        self.assertEqual(score([word], [[root]], 3), (-1, 3, 4, canonical([word])))
        self.assertEqual(score([], [[root]], 3), (0, 0, 0, canonical([])))


if __name__ == "__main__":
    unittest.main()
