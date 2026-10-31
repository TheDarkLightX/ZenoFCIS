"""Idiom catalogue: closed schema, rechecks, planted defects, dedup and the command line.

Run from the repository root:
    python3 -B -m unittest discover -s tools/catalogue_workbench/tests -t tools/catalogue_workbench -p test_idioms.py
"""
import copy
import json
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import idioms

ROOT = Path(idioms.__file__).resolve().parents[2]
CATALOGUE = ROOT / "test-data" / "machine-code" / "idioms"
KERNELS = ROOT / "test-data" / "machine-code" / "kernels"
SCRIPT = Path(idioms.__file__).resolve()
X, Y = ["input", "x"], ["input", "y"]


def entry(name="planted-entry", lhs=None, rhs=None, **fields):
    value = {"schema": idioms.SCHEMA, "name": name, "summary": "Planted test entry.", "family": "planted",
             "kind": "identity", "inputs": ["x", "y"], "lhs": lhs or ["add", X, Y],
             "rhs": rhs or ["add", ["xor", X, Y], ["shl", ["and", X, Y], 1]], "precondition": None,
             "expected": "holds", "parameters": None, "syllabus": [],
             "ontology_classes": ["MachineIdiom", "PureFunction", "UnsignedModular64"],
             "sources": [{"citation": "planted for a test"}]}
    value.update(fields)
    return value


def write(directory: Path, value: dict) -> None:
    (directory / (value["name"] + ".json")).write_bytes(idioms.canonical(value) + b"\n")


def replay(value: dict, witness: dict) -> tuple:
    """(admitted, lhs, rhs) of the witness on the machine-code checker's concrete semantics."""
    concrete = idioms.verify2._ast_concrete
    case = idioms.instances(value)
    if value["parameters"] is not None:
        case = [c for c in case if c["value"] == int(witness[value["parameters"]["name"]])]
    case = case[0]
    inputs = {n: int(witness[n]) for n in value["inputs"]}
    admitted = case["precondition"] is None or concrete(case["precondition"], inputs) != 0
    return admitted, concrete(case["lhs"], inputs), concrete(case["rhs"], inputs)


class ClosedSchema(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.entries, cls.invalid = idioms.load_directory(CATALOGUE)

    def test_every_catalogue_file_validates(self):
        self.assertEqual(self.invalid, [])
        self.assertTrue((CATALOGUE / "README.md").is_file())
        identities = [e for e in self.entries if e["kind"] == "identity"]
        controls = [e for e in self.entries if e["kind"] == "negative-control"]
        self.assertGreaterEqual(len(identities), 80)
        self.assertGreaterEqual(len(controls), 10)
        self.assertGreaterEqual(len({e["family"] for e in identities}), 12)
        for value in self.entries:
            path = CATALOGUE / (value["name"] + ".json")
            self.assertEqual(path.read_bytes(), idioms.canonical(value) + b"\n")

    def test_unknown_fields_refuse(self):
        value = copy.deepcopy(self.entries[0])
        value["note"] = "extra"
        with self.assertRaisesRegex(ValueError, "closed version-1 schema"):
            idioms.validate(value)
        sources = copy.deepcopy(self.entries[0])
        sources["sources"] = [{"citation": "a", "url": "b"}]
        with self.assertRaisesRegex(ValueError, "sources"):
            idioms.validate(sources)
        parameters = entry(lhs=["shl", X, "k"], rhs=["mul", X, ["shl", ["const", "1"], "k"]],
                           parameters={"name": "k", "values": [1], "step": 1})
        with self.assertRaisesRegex(ValueError, "parameters"):
            idioms.validate(parameters)
        with tempfile.TemporaryDirectory() as work:
            write(Path(work), value)
            report = idioms.check_directory(Path(work))
        self.assertEqual(report["status"], "failed")
        self.assertIn("closed version-1 schema", report["invalid"][0]["reason"])

    def test_malformed_entries_refuse(self):
        deep = X
        for _ in range(17):
            deep = ["not", deep]
        leaves = [X] * 33  # a balanced sum of 33 leaves has 65 nodes and depth 6
        while len(leaves) > 1:
            leaves = [["add", *leaves[i:i + 2]] if i + 1 < len(leaves) else leaves[i]
                      for i in range(0, len(leaves), 2)]
        one = dict(inputs=["x"], rhs=X)
        cases = {
            "schema": (dict(schema="zeno-fcis/machine-idiom/2"), "unsupported entry schema"),
            "name": (dict(name="Bad_Name"), "name must be"),
            "summary": (dict(summary="café"), "summary must be"),
            "kind": (dict(expected="refuted"), "an identity expects holds"),
            "inputs": (dict(inputs=["x", "y", "z", "w"]), "inputs must be 1..3"),
            "undeclared input": (dict(lhs=["add", X, ["input", "z"]]), "declared input"),
            "unused input": (dict(inputs=["x", "y", "z"]), "every declared input must occur"),
            "count": (dict(one, lhs=["shl", X, 64]), "integer 0..63"),
            "boolean count": (dict(lhs=["shl", X, True]), "integer 0..63"),
            "placeholder": (dict(one, lhs=["shl", X, "k"]), "or a declared placeholder"),
            "decimal": (dict(lhs=["add", X, ["const", "007"]]), "canonical unsigned decimal"),
            "constructor": (dict(lhs=["udiv", X, Y]), "unsupported expression constructor"),
            "depth": (dict(one, lhs=deep), "depth at most 16"),
            "nodes": (dict(one, lhs=leaves[0]), "depth/node/shape profile"),
            "class": (dict(ontology_classes=["MachineIdiom", "PureFunction", "Unsorted64"]), "known classes"),
            "kind class": (dict(ontology_classes=["NegativeControl", "PureFunction"]), "class of the entry's kind"),
            "syllabus": (dict(syllabus=["adm2-99.1"]), "syllabus must be"),
            "parameter name": (dict(lhs=["shl", X, "x"], parameters={"name": "x", "values": [1]}),
                               "distinct from the inputs"),
            "unused parameter": (dict(parameters={"name": "k", "values": [1]}), "must use its placeholder"),
            "values": (dict(one, lhs=["or", ["shl", X, "k"], ["lshr", X, "64-k"]],
                            parameters={"name": "k", "values": [0, 1]}), "shift counts in 0..63"),
        }
        for label, (change, message) in cases.items():
            with self.subTest(label=label), self.assertRaisesRegex(ValueError, message):
                idioms.validate(entry(**change))

    def test_file_form_refuses(self):
        value = entry()
        with tempfile.TemporaryDirectory() as work:
            work = Path(work)
            (work / "planted-entry.json").write_text(json.dumps(value, indent=1, sort_keys=True))
            (work / "other-name.json").write_bytes(idioms.canonical(value) + b"\n")
            (work / "notes.txt").write_text("stray")
            entries, invalid = idioms.load_directory(work)
        self.assertEqual(entries, [])
        reasons = {row["file"]: row["reason"] for row in invalid}
        self.assertIn("not canonical", reasons["planted-entry.json"])
        self.assertIn("file name", reasons["other-name.json"])
        self.assertIn("non-entry", reasons["notes.txt"])

    def test_labels_and_publication_hygiene(self):
        forbidden = re.compile(r"/(?:tmp|home)/|scratchpad|\.zip\b|\b[0-9a-f]{40}\b")  # no paths, archives or digests
        for path in sorted(CATALOGUE.iterdir()):
            self.assertIsNone(forbidden.search(path.read_text(encoding="ascii")), path.name)
        vectors = idioms._vectors(1)
        for value in self.entries:
            if "BooleanResult" not in value["ontology_classes"]:
                continue
            for case in idioms.instances(value):
                names = value["inputs"]
                for vector in idioms._vectors(len(names)) if len(names) > 1 else vectors:
                    pre = case["precondition"]
                    if pre is not None and idioms.compile_expression(pre, names, 64)(vector) == 0:
                        continue
                    for side in ("lhs", "rhs"):
                        self.assertIn(idioms.compile_expression(case[side], names, 64)(vector), (0, 1),
                                      value["name"])


class WidthSemantics(unittest.TestCase):
    def test_width_64_evaluator_is_the_checker_semantics(self):
        entries, _ = idioms.load_directory(CATALOGUE)
        concrete = idioms.verify2._ast_concrete
        for value in entries:
            names = value["inputs"]
            for case in idioms.instances(value)[:3]:
                for side in ("precondition", "lhs", "rhs"):
                    if case[side] is None:
                        continue
                    compiled = idioms.compile_expression(case[side], names, 64)
                    for vector in idioms._vectors(len(names))[::3]:
                        with self.subTest(entry=value["name"], side=side, vector=vector):
                            self.assertEqual(compiled(vector), concrete(case[side], dict(zip(names, vector))))

    def test_literal_reading(self):
        self.assertEqual([idioms.read_count(k, 64) for k in range(64)], list(range(64)))
        self.assertEqual([idioms.read_count(k, 8) for k in (1, 7, 8, 56, 62, 63)], [1, 7, 0, 0, 6, 7])
        self.assertEqual([idioms.read_count(k, 6) for k in (1, 5, 62, 63)], [1, 5, 4, 5])
        self.assertEqual(idioms.read_constant(str(idioms.MASK), 8), 255)
        self.assertEqual(idioms.read_constant(str(idioms.MASK - 7), 8), 248)
        self.assertEqual(idioms.read_constant("72340172838076673", 8), 1)


class Catalogue(unittest.TestCase):
    """The full recheck: every entry's 64-bit verdict matches its expectation and no duplicate remains."""

    @classmethod
    def setUpClass(cls):
        cls.entries, _ = idioms.load_directory(CATALOGUE)
        cls.report = idioms.check_directory(CATALOGUE)

    def test_every_entry_checks_as_expected(self):
        mismatches = [r for r in self.report["entries"] if not r["verdict_matches_expected"]]
        self.assertEqual(mismatches, [])
        self.assertEqual((self.report["invalid"], self.report["duplicates"], self.report["dedup_undecided"]),
                         ([], [], []))
        self.assertEqual(self.report["status"], "checked")
        self.assertEqual(self.report["counts"]["z3_64"]["inconclusive"], 0)

    def test_negative_control_witnesses_replay(self):
        by_name = {value["name"]: value for value in self.entries}
        for result in self.report["entries"]:
            if result["z3_64"] != "refuted":
                continue
            admitted, lhs, rhs = replay(by_name[result["name"]], result["witness"])
            self.assertTrue(admitted, result["name"])
            self.assertNotEqual(lhs, rhs, result["name"])


class PlantedDefects(unittest.TestCase):
    def test_false_identity_is_refuted_with_a_replayed_witness(self):
        value = entry(inputs=["x"], lhs=["and", X, ["sub", X, ["const", "1"]]], rhs=["sub", X, ["const", "1"]])
        result = idioms.check(value)
        self.assertEqual((result["z3_64"], result["verdict_matches_expected"]), ("refuted", False))
        admitted, lhs, rhs = replay(value, result["witness"])
        self.assertTrue(admitted)
        self.assertNotEqual(lhs, rhs)
        self.assertEqual(result["exhaustive"]["status"], "refuted")

    def test_family_witness_names_the_parameter(self):
        rotate = ["or", ["shl", X, "k"], ["lshr", X, "64-k"]]
        value = entry(inputs=["x"], lhs=rotate, rhs=["add", ["shl", X, "k"], ["lshr", X, "64-k"]],
                      parameters={"name": "k", "values": [1, 2, 3]}, kind="negative-control",
                      expected="refuted", ontology_classes=["NegativeControl", "PureFunction"])
        self.assertEqual(idioms.check(value)["z3_64"], "holds")
        broken = dict(value, rhs=["xor", ["shl", X, "k"], ["ashr", X, "64-k"]])
        result = idioms.check(broken)
        self.assertEqual(result["z3_64"], "refuted")
        self.assertIn(result["witness"]["k"], ("1", "2", "3"))
        admitted, lhs, rhs = replay(broken, result["witness"])
        self.assertTrue(admitted)
        self.assertNotEqual(lhs, rhs)

    def test_vacuous_precondition_is_inconclusive(self):
        value = entry(precondition=["ult", X, ["const", "0"]], rhs=["const", "5"])
        result = idioms.check(value)
        self.assertEqual((result["z3_64"], result["reason"]), ("inconclusive", "PreconditionUnsatisfiable"))
        self.assertFalse(result["verdict_matches_expected"])

    def test_solver_unknown_is_inconclusive(self):
        import z3
        with mock.patch.object(z3.Solver, "check", return_value=z3.unknown):
            result = idioms.check(entry())
        self.assertEqual(result["z3_64"], "inconclusive")
        self.assertTrue(result["reason"].startswith("SolverUnknown"))
        self.assertFalse(result["verdict_matches_expected"])

    @staticmethod
    def renamed_and_swapped(value: dict, name: str) -> dict:
        """The same claim with inputs x, y renamed to b, a and the sides exchanged."""
        renamed = {"x": "b", "y": "a"}

        def rename(node):
            if node[0] == "input":
                return ["input", renamed[node[1]]]
            return [node[0]] + [rename(c) if type(c) is list else c for c in node[1:]]

        return dict(copy.deepcopy(value), name=name, inputs=["a", "b"], lhs=rename(value["rhs"]),
                    rhs=rename(value["lhs"]))

    def test_duplicate_is_detected(self):
        original = idioms.load(CATALOGUE / "de-morgan-nand.json")
        planted = self.renamed_and_swapped(original, "planted-duplicate")
        found, undecided = idioms.duplicates([original, planted])
        self.assertEqual(undecided, [])
        self.assertEqual(len(found), 1)
        self.assertEqual(sorted(found[0]["entries"]), ["de-morgan-nand", "planted-duplicate"])
        different = dict(planted, name="planted-different", lhs=["not", ["or", ["input", "a"], ["input", "b"]]],
                         rhs=["and", ["not", ["input", "a"]], ["not", ["input", "b"]]])
        self.assertEqual(idioms.duplicates([original, different]), ([], []))
        # A control's sides differ, so only the swapped reading can match it.
        control = idioms.load(CATALOGUE / "add-is-not-or.json")
        found, undecided = idioms.duplicates([control, self.renamed_and_swapped(control, "planted-control")])
        self.assertEqual((len(found), undecided), (1, []))
        self.assertEqual(found[0]["sides"], "swapped")
        with tempfile.TemporaryDirectory() as work:
            write(Path(work), original)
            write(Path(work), planted)
            report = idioms.check_directory(Path(work))
            self.assertEqual(report["status"], "failed")
            self.assertEqual(len(report["duplicates"]), 1)
            dedup = idioms.dedup_report(CATALOGUE, Path(work) / "planted-duplicate.json")
        self.assertEqual(dedup["status"], "failed")
        self.assertEqual(dedup["duplicates"][0]["entries"], ["de-morgan-nand", "planted-duplicate"])


class CommandLine(unittest.TestCase):
    def run_cli(self, *args):
        done = subprocess.run([sys.executable, "-B", str(SCRIPT), *args], cwd=ROOT, capture_output=True,
                              text=True, timeout=900)
        report = json.loads(done.stdout)
        self.assertEqual(done.stdout, idioms.canonical(report).decode("ascii") + "\n")
        return done.returncode, report

    def test_dedup_against_kernels(self):
        code, report = self.run_cli("dedup", "--dir", str(CATALOGUE), "--against", str(KERNELS))
        self.assertEqual((code, report["status"]), (0, "clean"))
        self.assertEqual((report["unreadable"], report["duplicates"], report["kernel_undecided"]), ([], [], []))
        covered = {(row["idiom"], row["kernel"]) for row in report["covered_by_kernel"]}
        for pair in (("clear-lowest-set-bit", "clear-lowest-set-bit-x86"), ("absolute-value", "abs-x86"),
                     ("zero-byte-mask", "zero-byte-mask-x86"), ("unsigned-add-carry-out", "add-carry-out-x86"),
                     ("multiply-by-power-of-two-plus-one", "triple64-x86")):
            self.assertIn(pair, covered)
        self.assertGreater(report["compared"]["kernel_outputs"], 50)

    def test_check_exit_codes(self):
        with tempfile.TemporaryDirectory() as work:
            work = Path(work)
            write(work, entry())
            code, report = self.run_cli("check", "--dir", str(work))
            self.assertEqual((code, report["status"]), (0, "checked"))
            write(work, entry(name="planted-false", lhs=["or", X, Y]))
            code, report = self.run_cli("check", "--dir", str(work))
            self.assertEqual((code, report["status"]), (1, "failed"))
            code, report = self.run_cli("check", "--dir", str(work / "missing"))
            self.assertEqual((code, report["status"]), (65, "refused"))


if __name__ == "__main__":
    unittest.main()
