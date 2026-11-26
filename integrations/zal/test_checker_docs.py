"""Guard the documented checker namespace, the supported workspace entry point and coverage model refusal."""
import re
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
DOCS = HERE.parents[1] / "docs/zal"


def words(path):
    """The document's text with line breaks and runs of spaces read as one space."""
    return " ".join(path.read_text(encoding="utf-8").split())


class CheckerDocsTests(unittest.TestCase):
    def test_specification_names_the_namespace_workflow_hashes(self):
        prefixes = re.findall(r'hashlib\.sha256\(b"(zal/checker/[0-9]+)\\0"\)',
                              (HERE / "workflow.py").read_text(encoding="utf-8"))
        self.assertEqual(len(prefixes), 1, prefixes)
        namespace = prefixes[0]
        text = words(DOCS / "SPECIFICATION.md")
        self.assertEqual(set(re.findall(r"zal/checker/[0-9]+", text)), {namespace})
        self.assertIn(f"The checker identity version `{namespace}` hashes", text)
        self.assertIn(f"The checker identity namespace is `{namespace}`.", text)

    def test_readme_names_run_py_ui_as_the_supported_entry_point(self):
        self.assertIn("For 2.8, the standalone `server.py --source` launcher is unsupported and "
                      "`run.py ui` is the entry point.", words(DOCS / "README.md"))

    def test_coverage_docs_state_when_a_zal_model_is_refused(self):
        sentence = ("A `--zal` model that exceeds the source allowance, fails to parse, or lacks the contract's "
                    "profile-2 lowering fields and variants is refused with exit 2 before any output is written.")
        for name in ("COVERAGE_CARD.md", "LOOPS.md"):
            with self.subTest(document=name):
                self.assertIn(sentence, words(DOCS / name))


if __name__ == "__main__":
    unittest.main()
