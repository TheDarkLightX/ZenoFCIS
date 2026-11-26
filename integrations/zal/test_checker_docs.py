"""Guard the documented checker namespace and the supported workspace entry point."""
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


if __name__ == "__main__":
    unittest.main()
