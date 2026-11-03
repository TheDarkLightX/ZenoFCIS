"""Profile 4 through every command that takes it, and the commands that refuse it by name.

The checked-kernel library test-data/machine-code/profile4-kernels holds 13 profile-4 entries on both targets
(table lookups including the co-packed layered table, 128-bit high products, a precondition division and a total
one, rotates by a register, 32-bit sums); `library check` must recheck every one, and with `--native` run the x86 ones
on this processor and, when ZENO_FCIS_RV64_ORACLE names the pinned QEMU, the RV64 ones as whole kernels under it.
Sessions go through open, candidate, packet, resume, emit, replay and library add, including a problem larger than
64 KiB; search, split search, realize, specialize, slice and bench refuse profile 4 by name; files of profiles 1-3
larger than 64 KiB keep their old refusal. `second-solver` hands cvc5 the exact text Z3 solved (skipped without
ZENO_FCIS_CVC5, as the other second-solver tests are).
"""
from pathlib import Path
import json
import os
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
from machine_code import library, model, profile4, second_solver, verify4

ROOT = Path(__file__).resolve().parents[1]
KERNELS = ROOT / "test-data" / "machine-code" / "profile4-kernels"
CONTRACTS = ROOT / "test-data" / "machine-code" / "profile4" / "contracts"
CVC5 = os.environ.get("ZENO_FCIS_CVC5")
ORACLE = os.environ.get("ZENO_FCIS_RV64_ORACLE")
TIMEOUT = 120_000
SBOX_X86 = "4889f84825ff000000480fb60406c3"  # mov rax,rdi; and rax,255; movzx rax,byte ptr [rsi+rax*1]
WIDE_X86 = "480fb7c7480fb70446c3"  # movzx rax,di; movzx rax,word ptr [rsi+rax*2]


def run(*args):
    result = subprocess.run([sys.executable, "-B", "-m", "tools.machine_code.run", *map(str, args)], cwd=ROOT,
                            capture_output=True, text=True, timeout=1800)
    return result.returncode, json.loads(result.stdout)


def sbox_problem():
    return {"schema": profile4.SCHEMA, "target": profile4.X86, "features": [], "inputs": ["x"],
            "regions": [{"name": "tabs", "base": "rsi", "access": "constant", "layout": [["sbox", 0]]}],
            "tables": [{"name": "sbox", "width": 8, "entries": [str((k * 7 + 3) % 256) for k in range(256)]}],
            "let": [], "requires": [], "outputs": [["zext", 64, ["lookup", "sbox", ["extract", 7, 0, "x"]]]],
            "memory": {}, "secret": [], "grammar": "admitted", "max_instructions": 16, "objective": "bytes"}


def wide_problem(entries=20_000):
    """A 16-bit table large enough that the problem file passes 64 KiB, behind a total precondition."""
    index = ["zext", 64, ["extract", 15, 0, "x"]]
    return {"schema": profile4.SCHEMA, "target": profile4.X86, "features": [], "inputs": ["x"],
            "regions": [{"name": "tabs", "base": "rsi", "access": "constant", "layout": [["wide", 0]]}],
            "tables": [{"name": "wide", "width": 16, "entries": [str((k * 40503) % 65536) for k in range(entries)]}],
            "let": [], "requires": [["ult", index, ["const", 64, str(entries)]]],
            "outputs": [["zext", 64, ["lookup", "wide", ["extract", 15, 0, "x"]]]], "memory": {}, "secret": [],
            "grammar": "admitted", "max_instructions": 16, "objective": "bytes"}


class Work(unittest.TestCase):
    def setUp(self):
        self.work = tempfile.TemporaryDirectory(prefix="zeno-profile4-loop-")
        self.dir = Path(self.work.name)

    def tearDown(self):
        self.work.cleanup()

    def write(self, name, value):
        path = self.dir / name
        path.write_bytes(value if isinstance(value, bytes) else model.canonical(value))
        return path

    def proposal(self, name, code):
        return self.write(name, {"schema": "zeno-fcis/machine-proposal/1", "code_hex": code,
                                 "provenance": {"kind": "human", "name": "profile-4 loop test", "note": "fixture"}})


class Library(Work):
    def test_the_profile4_library_rechecks_and_runs(self):
        entries = sorted(KERNELS.glob("*.json"))
        self.assertEqual(len(entries), 13)
        report = library.check(KERNELS, TIMEOUT, native=True)
        self.assertEqual(report["status"], "checked", [(k["name"], k["status"], k.get("reason")) for k in report["kernels"]])
        for row in report["kernels"]:
            native = row["native"]
            if row["target"] == profile4.X86:
                self.assertEqual(native["status"], "agreed", row["name"])
                self.assertGreater(native["vectors"], 4000)
            elif ORACLE:
                self.assertEqual(native["status"], "agreed", row["name"])
            else:
                self.assertEqual(native["status"], "not-run")
        division = next(row for row in report["kernels"] if row["name"] == "udiv-requires-x86")["native"]
        self.assertGreater(division["filtered_by_requires"], 0)
        self.assertGreater(division["solver_vectors"], 0)

    def test_contract_fixtures_validate(self):
        for path in sorted(CONTRACTS.glob("*.json")):
            with self.subTest(path=path.name):
                problem = profile4.validate_problem(model.read_json(path))
                self.assertGreater(len(profile4.compile_problem(problem).nodes), 0)


class Commands(Work):
    def test_check_open_candidate_packet_emit_replay_and_add(self):
        problem = self.write("problem.json", sbox_problem())
        code = self.write("kernel.bin", bytes.fromhex(SBOX_X86))
        status, result = run("check", "--problem", problem, "--code", code, "--solver-ms", TIMEOUT)
        self.assertEqual((status, result["status"]), (0, "equivalent"))
        self.assertEqual(result["scope"]["profile"], profile4.SCHEMA)
        self.assertEqual(len(result["query_sha256"]), 64)
        self.assertEqual(run("open", "--problem", problem, "--session", self.dir / "s")[1]["status"], "opened")
        wrong = SBOX_X86.replace("ff000000", "ff010000")  # masks the index with 511: reads past the table
        status, result = run("candidate", "--session", self.dir / "s", "--proposal", self.proposal("w.json", wrong),
                             "--solver-ms", TIMEOUT)
        self.assertEqual((status, result["status"]), (1, "counterexample"))
        status, packet = run("packet", "--session", self.dir / "s")
        self.assertEqual(packet["feedback"][0]["diagnosis"], {"available": False, "reason": "NotAvailableForProfile4"})
        status, result = run("candidate", "--session", self.dir / "s", "--proposal", self.proposal("p.json", SBOX_X86),
                             "--solver-ms", TIMEOUT)
        self.assertEqual(result["status"], "equivalent")
        self.assertEqual(run("resume", "--session", self.dir / "s", "--solver-ms", TIMEOUT)[1]["status"], "replayed")
        self.assertEqual(run("emit", "--session", self.dir / "s", "--out", self.dir / "art", "--solver-ms",
                             TIMEOUT)[1]["status"], "emitted")
        self.assertEqual(run("replay", "--artifact", self.dir / "art", "--solver-ms", TIMEOUT)[1]["status"], "replayed")
        (self.dir / "lib").mkdir()
        self.assertEqual(run("library", "add", "--artifact", self.dir / "art", "--dir", self.dir / "lib", "--name",
                             "sbox", "--summary", "Byte S-box.", "--route", "proposal")[1]["status"], "added")

    def test_other_commands_refuse_profile4_by_name(self):
        problem = self.write("problem.json", sbox_problem())
        run("open", "--problem", problem, "--session", self.dir / "s")
        for command in (("search", "--session", self.dir / "s"), ("split-search", "--session", self.dir / "s"),
                        ("realize", "--problem", problem), ("realize", "--session", self.dir / "s"),
                        ("specialize", "--problem", problem, "--fix", "x=1", "--out", self.dir / "o"),
                        ("slice", "--problem", problem, "--code", self.write("k.bin", bytes.fromhex(SBOX_X86)),
                         "--out", self.dir / "o2")):
            with self.subTest(command=command[0]):
                status, result = run(*command)
                self.assertEqual(result["status"], "refused")
                self.assertEqual(result["reason"], "NotAvailableForProfile4")

    def test_a_problem_over_64_kib_goes_through_every_step(self):
        value = wide_problem()
        problem = self.write("problem.json", value)
        self.assertGreater(problem.stat().st_size, model.MAX_JSON_BYTES)
        self.assertEqual(run("open", "--problem", problem, "--session", self.dir / "s")[1]["status"], "opened")
        self.assertEqual(run("candidate", "--session", self.dir / "s", "--proposal", self.proposal("p.json", WIDE_X86),
                             "--solver-ms", TIMEOUT)[1]["status"], "equivalent")
        self.assertEqual(run("emit", "--session", self.dir / "s", "--out", self.dir / "art", "--solver-ms",
                             TIMEOUT)[1]["status"], "emitted")
        self.assertEqual(run("replay", "--artifact", self.dir / "art", "--solver-ms", TIMEOUT)[1]["status"], "replayed")
        (self.dir / "lib").mkdir()
        self.assertEqual(run("library", "add", "--artifact", self.dir / "art", "--dir", self.dir / "lib", "--name",
                             "wide", "--summary", "16-bit table.", "--route", "proposal")[1]["status"], "added")
        status, report = run("library", "check", "--dir", self.dir / "lib", "--solver-ms", TIMEOUT)
        self.assertEqual((status, report["status"]), (0, "checked"))

    def test_old_profiles_keep_their_oversized_and_malformed_refusals(self):
        refusal = "JSON input must be a bounded regular non-symlink file"
        old = {"schema": "zeno-fcis/machine-problem/2", "target": "x86_64-sysv-register/2", "inputs": ["x"],
               "outputs": [["input", "x"]], "grammar": [], "max_instructions": 4, "objective": "bytes"}
        padded = self.write("old.json", model.canonical(old)[:-1] + b" " * (model.MAX_JSON_BYTES + 1) + b"}")
        self.assertEqual(run("open", "--problem", padded, "--session", self.dir / "s")[1]["reason"], refusal)
        broken = self.write("broken.json", b"{" + b"x" * (model.MAX_JSON_BYTES + 1))
        self.assertEqual(run("open", "--problem", broken, "--session", self.dir / "s2")[1]["reason"], refusal)
        large_v4_entry = dict(json.loads(model.canonical(wide_problem())), schema="zeno-fcis/machine-problem/3")
        self.assertEqual(run("open", "--problem", self.write("v3.json", large_v4_entry), "--session",
                             self.dir / "s3")[1]["reason"], refusal)


@unittest.skipUnless(CVC5, "ZENO_FCIS_CVC5 not set")
class SecondSolver(unittest.TestCase):
    def test_cvc5_confirms_the_exported_text_and_a_changed_text_is_inconclusive(self):
        problem, code = sbox_problem(), bytes.fromhex(SBOX_X86)
        result = second_solver.confirm(problem, code, Path(CVC5), TIMEOUT)
        self.assertEqual(result["status"], "equivalent")
        self.assertEqual(result["second_solver"]["answer"], "unsat")
        self.assertEqual(result["second_solver"]["options"], list(second_solver.V4_OPTIONS))
        original = verify4.check

        def tampered(*args, **kwargs):
            verdict, text = original(*args, **kwargs)
            return verdict, text.replace("(check-sat)", "(assert true)\n(check-sat)")
        with mock.patch.object(verify4, "check", tampered):
            self.assertEqual(second_solver.confirm(problem, code, Path(CVC5), TIMEOUT)["reason"],
                             "SecondSolverQueryDigestMismatch")


if __name__ == "__main__":
    unittest.main()
