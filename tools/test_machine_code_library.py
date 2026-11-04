"""The checked kernel library rechecks every entry, the check can fail, and it reports dominated entries."""

from contextlib import redirect_stdout
import copy
import io
import json
from pathlib import Path
import shutil
import tempfile
import unittest

from machine_code import model as profile_model
from machine_code import library, model, session, targets
from machine_code.run import main as cli

ROOT = Path(__file__).resolve().parents[1]
KERNELS = ROOT / "test-data/machine-code/kernels"


def main(argv):
    with redirect_stdout(io.StringIO()):
        return cli(argv)


def entry(name):
    return json.loads((KERNELS / (name + ".json")).read_text())


class KernelLibrary(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="zeno-kernel-library-")
        self.root = Path(self.temporary.name)

    def tearDown(self):
        self.temporary.cleanup()

    def copy(self, *names):
        directory = self.root / "library"
        directory.mkdir()
        for name in names:
            shutil.copyfile(KERNELS / (name + ".json"), directory / (name + ".json"))
        return directory

    def write(self, directory, value, name=None):
        (directory / ((name or value["name"]) + ".json")).write_bytes(model.canonical(value) + b"\n")

    def test_every_repository_kernel_rechecks_at_its_recorded_cost(self):
        report = library.check(KERNELS)
        self.assertEqual(report["status"], "checked", [r for r in report["kernels"] if r["status"] != "equivalent"])
        names = {row["name"] for row in report["kernels"]}
        self.assertGreaterEqual(len(names), 12)
        targets_seen = {row["target"] for row in report["kernels"]}
        self.assertEqual(targets_seen, {"x86_64-sysv-register/1", "x86_64-sysv-register/2",
                                        "rv64i-register/1", "rv64i-register/2"})
        self.assertEqual(report["authority"], "none")

    def test_a_wrong_kernel_fails_the_library(self):
        directory = self.copy("abs-x86", "add128-x86")
        wrong = entry("abs-x86")
        # Drop the CMOVS: NEG alone is wrong for every non-negative x except 0.
        code = targets.encode_program(wrong["problem"]["target"], [["mov", "rax", "rdi"], ["neg", "rax"]], limits=profile_model.limits(wrong['problem']))
        wrong["code_hex"], wrong["cost"] = code.hex(), {"bytes": len(code), "instructions": 2}
        self.write(directory, wrong)
        report = library.check(directory)
        self.assertEqual(report["status"], "failed")
        rows = {row["name"]: row["status"] for row in report["kernels"]}
        self.assertEqual(rows, {"abs-x86": "counterexample", "add128-x86": "equivalent"})
        self.assertEqual(main(["library", "check", "--dir", str(directory)]), 1)

    def test_a_recorded_cost_that_differs_fails(self):
        directory = self.copy("smax-x86")
        value = entry("smax-x86")
        value["cost"] = {"bytes": value["cost"]["bytes"] - 1, "instructions": value["cost"]["instructions"]}
        self.write(directory, value)
        self.assertEqual(library.check(directory)["kernels"][0]["status"], "cost-differs")

    def test_misnamed_entries_stray_files_and_open_schemas_are_refused(self):
        directory = self.copy("umin-x86")
        self.write(directory, entry("umin-x86"), name="umin-renamed")
        (directory / "notes.txt").write_text("not an entry\n")
        extra = entry("smax-x86")
        extra["verdict"] = "equivalent"
        self.write(directory, extra)
        report = library.check(directory)
        self.assertEqual(report["status"], "failed")
        rows = {row["file"]: row for row in report["kernels"]}
        self.assertEqual(rows["umin-x86.json"]["status"], "equivalent")
        self.assertIn("differs from its file name", rows["umin-renamed.json"]["reason"])
        self.assertIn("non-entry file", rows["notes.txt"]["reason"])
        self.assertIn("closed version-1 schema", rows["smax-x86.json"]["reason"])

    def test_an_empty_library_does_not_pass(self):
        directory = self.root / "empty"
        directory.mkdir()
        self.assertEqual(library.check(directory)["status"], "failed")

    def emitted(self, name):
        value = entry(name)
        out = self.root / name
        out.mkdir()
        (out / "problem.json").write_bytes(model.canonical(value["problem"]))
        (out / "proposal.json").write_bytes(model.canonical({
            "schema": "zeno-fcis/machine-proposal/1", "code_hex": value["code_hex"],
            "provenance": {"kind": "human", "name": "library-test", "note": "repository entry"}}))
        session.open_session(out / "problem.json", out / "session")
        self.assertEqual(session.submit(out / "session", out / "proposal.json")["status"], "equivalent")
        self.assertEqual(session.emit(out / "session", out / "artifact")["status"], "emitted")
        return out / "artifact", value

    def test_add_reproduces_an_entry_and_never_overwrites(self):
        artifact, value = self.emitted("add128-x86")
        directory = self.root / "library"
        directory.mkdir()
        added = library.add(artifact, directory, value["name"], value["summary"], value["route"])
        self.assertEqual(added["status"], "added")
        self.assertEqual((directory / "add128-x86.json").read_bytes(), (KERNELS / "add128-x86.json").read_bytes())
        self.assertEqual(main(["library", "add", "--artifact", str(artifact), "--dir", str(directory),
                               "--name", value["name"], "--summary", value["summary"],
                               "--route", value["route"]]), 65)
        self.assertEqual((directory / "add128-x86.json").read_bytes(), (KERNELS / "add128-x86.json").read_bytes())

    def test_add_and_replay_accept_the_solver_limit_library_check_accepts(self):
        artifact, value = self.emitted("umin-x86")
        directory = self.root / "library"
        directory.mkdir()
        args = ["--artifact", str(artifact), "--dir", str(directory), "--name", value["name"], "--summary",
                value["summary"], "--route", value["route"]]
        limit = 3_600_000  # one hour: above every removed solver ceiling; zero is the refused value
        self.assertEqual(main(["replay", "--artifact", str(artifact), "--solver-ms", "0"]), 65)
        self.assertEqual(main(["library", "add", *args, "--solver-ms", "0"]), 65)
        self.assertEqual(list(directory.iterdir()), [])
        self.assertEqual(main(["replay", "--artifact", str(artifact), "--solver-ms", str(limit)]), 0)
        self.assertEqual(main(["library", "add", *args, "--solver-ms", "20000"]), 0)
        self.assertEqual(main(["library", "check", "--dir", str(directory), "--solver-ms", "20000"]), 0)
        self.assertEqual((directory / "umin-x86.json").read_bytes(), (KERNELS / "umin-x86.json").read_bytes())

    def test_add_refuses_an_artifact_that_does_not_replay(self):
        artifact, value = self.emitted("sub128-x86")
        code = bytearray((artifact / "kernel.bin").read_bytes())
        code[0] ^= 1
        (artifact / "kernel.bin").chmod(0o600)
        (artifact / "kernel.bin").write_bytes(bytes(code))
        directory = self.root / "library"
        directory.mkdir()
        with self.assertRaisesRegex(ValueError, "artifact bytes changed"):
            library.add(artifact, directory, value["name"], value["summary"], value["route"])
        self.assertEqual(list(directory.iterdir()), [])


def swap_addition(expr):
    """The expression with every x + y written as y + x: the same function, written differently."""
    if expr == ["add", ["input", "x"], ["input", "y"]]:
        return ["add", ["input", "y"], ["input", "x"]]
    return [swap_addition(part) if isinstance(part, list) else part for part in expr]


def cost(size, count):
    return {"bytes": size, "instructions": count}


class DominatedEntries(unittest.TestCase):
    """`library check` lists each dominated same-contract entry with the entries that dominate it, and only reports."""

    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="zeno-kernel-dominance-")
        self.root = Path(self.temporary.name)

    def tearDown(self):
        self.temporary.cleanup()

    def copy(self, *names):
        directory = self.root / "library"
        directory.mkdir()
        for name in names:
            shutil.copyfile(KERNELS / (name + ".json"), directory / (name + ".json"))
        return directory

    def cli(self, argv):
        printed = io.StringIO()
        with redirect_stdout(printed):
            status = cli(argv)
        return status, json.loads(printed.getvalue())

    def test_the_three_repository_cases_are_reported_and_the_check_still_passes(self):
        names = ("saturating-add-x86", "saturating-add-sbb-x86", "signed-saturating-add-x86",
                 "signed-saturating-add-adc-x86", "signed-saturating-add-sbb-x86")
        directory = self.copy(*names)
        report = library.check(directory)
        self.assertEqual(report["status"], "checked", report["kernels"])
        # saturating-add-sbb-x86 (10, 3) would also dominate the signed entries if outputs were ignored.
        self.assertEqual(report["dominated"], [
            {"name": "saturating-add-x86", "cost": cost(13, 4),
             "dominated_by": [{"name": "saturating-add-sbb-x86", "cost": cost(10, 3)}]},
            {"name": "signed-saturating-add-x86", "cost": cost(31, 7),
             "dominated_by": [{"name": "signed-saturating-add-adc-x86", "cost": cost(22, 6)},
                              {"name": "signed-saturating-add-sbb-x86", "cost": cost(25, 5)}]}])
        self.assertIn("Reporting only", report["dominance_scope"])
        self.assertIn("syntactically equal", report["dominance_scope"])
        self.assertIn("written differently are not detected", report["dominance_scope"])
        status, printed = self.cli(["library", "check", "--dir", str(directory)])
        self.assertEqual((status, printed["status"]), (0, "checked"))
        self.assertEqual(printed["dominated"], report["dominated"])
        self.assertEqual(sorted(path.stem for path in directory.iterdir()), sorted(names))

    def test_a_size_against_instruction_count_trade_off_is_not_dominated(self):
        directory = self.copy("signed-saturating-add-adc-x86", "signed-saturating-add-sbb-x86")
        report = library.check(directory)
        self.assertEqual(report["status"], "checked", report["kernels"])
        self.assertEqual({row["name"]: row["cost"] for row in report["kernels"]},
                         {"signed-saturating-add-adc-x86": cost(22, 6), "signed-saturating-add-sbb-x86": cost(25, 5)})
        self.assertEqual(report["dominated"], [])

    def test_an_entry_for_another_target_is_not_compared(self):
        x86, rv64i = entry("saturating-add-x86"), entry("saturating-add-rv64i")
        self.assertEqual((x86["problem"]["inputs"], x86["problem"]["outputs"]),
                         (rv64i["problem"]["inputs"], rv64i["problem"]["outputs"]))
        self.assertNotEqual(x86["problem"]["target"], rv64i["problem"]["target"])
        # Control: compared on cost alone, the x86 entry (13, 4) would dominate the RV64I entry (20, 4).
        self.assertTrue(library._dominates(x86["cost"], rv64i["cost"]))
        report = library.check(self.copy("saturating-add-x86", "saturating-add-rv64i"))
        self.assertEqual(report["status"], "checked", report["kernels"])
        self.assertEqual(report["dominated"], [])

    def test_an_entry_that_does_not_recheck_dominates_nothing(self):
        directory = self.copy("saturating-add-x86")
        wrong = entry("saturating-add-x86")
        # Without the SBB/OR pair the sum wraps instead of saturating; it is cheaper in both measures.
        code = targets.encode_program(wrong["problem"]["target"], [["mov", "rax", "rdi"], ["add", "rax", "rsi"]], limits=profile_model.limits(wrong['problem']))
        wrong.update(name="saturating-add-wrapping-x86", code_hex=code.hex(), cost=cost(len(code), 2))
        self.assertTrue(library._dominates(wrong["cost"], entry("saturating-add-x86")["cost"]))
        (directory / "saturating-add-wrapping-x86.json").write_bytes(model.canonical(wrong) + b"\n")
        report = library.check(directory)
        self.assertEqual(report["status"], "failed")
        self.assertEqual({row["name"]: row["status"] for row in report["kernels"]},
                         {"saturating-add-x86": "equivalent", "saturating-add-wrapping-x86": "counterexample"})
        self.assertEqual(report["dominated"], [])

    def test_the_contract_ignores_search_settings_and_compares_the_specification_text(self):
        base, searched = entry("saturating-add-x86")["problem"], entry("saturating-add-sbb-x86")["problem"]
        self.assertNotEqual(base["grammar"], searched["grammar"])
        self.assertEqual(library.contract(base), library.contract(searched))
        settings = dict(base, objective="instructions", max_instructions=2, grammar=[["mov", "rax", "rdi"]])
        self.assertEqual(library.contract(session._validated(settings)), library.contract(base))
        swapped = session._validated(dict(base, outputs=swap_addition(base["outputs"])))
        self.assertNotEqual(swapped["outputs"], base["outputs"])
        retargeted = session._validated(dict(copy.deepcopy(base), target="rv64i-register/2",
                                             grammar=[["add", "a0", "a0", "a1"]]))
        # The input order fixes the argument registers: with inputs [y, x], x - y is rsi - rdi, not rdi - rsi.
        difference = session._validated(dict(base, outputs=[["sub", ["input", "x"], ["input", "y"]]]))
        permuted = session._validated(dict(difference, inputs=["y", "x"]))
        self.assertEqual(permuted["outputs"], difference["outputs"])
        self.assertNotEqual(library.contract(permuted), library.contract(difference))
        found = library.dominated([("written", base, cost(13, 4)), ("searched", searched, cost(10, 3)),
                                   ("same-cost", searched, cost(10, 3)), ("swapped", swapped, cost(1, 1)),
                                   ("retargeted", retargeted, cost(1, 1)), ("settings", settings, cost(13, 3)),
                                   ("difference", difference, cost(13, 4)), ("permuted", permuted, cost(1, 1))])
        # Equal costs do not dominate each other. The swapped, retargeted and permuted problems are other
        # contracts, so the cheaper permuted problem neither dominates the difference nor is dominated.
        self.assertEqual(found, [
            {"name": "settings", "cost": cost(13, 3),
             "dominated_by": [{"name": "same-cost", "cost": cost(10, 3)}, {"name": "searched", "cost": cost(10, 3)}]},
            {"name": "written", "cost": cost(13, 4),
             "dominated_by": [{"name": "same-cost", "cost": cost(10, 3)}, {"name": "searched", "cost": cost(10, 3)},
                              {"name": "settings", "cost": cost(13, 3)}]}])


if __name__ == "__main__":
    unittest.main()
