"""Library minimality driver: known answers, planted forged records, outcome classification and argument validation.

Run from the repository root:
    python3 -B -m unittest discover -s tools/catalogue_workbench/tests -t tools/catalogue_workbench \
        -p test_minimality.py

The live cases use a two-kernel fixture library. `umin-x86` is the library's 11-byte unsigned minimum; below 11 bytes
no program exists in its own grammar (at most 3 instructions) or in a five-form compare-and-select palette (any
length, since a fourth instruction from it already costs 13 bytes). `umin-padded-x86` computes the same function with
a trailing `nop`, one byte above the least cost: below 12 bytes realize must find a cheaper program in both palettes,
and the candidate must pass the library route. With `ZENO_FCIS_CVC5` set to the pinned cvc5, the second solver must
confirm each candidate. The planted cases forge records, problems, outcomes and summaries of that run, and `verify`
must fail each one.
"""
import contextlib
import copy
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import minimality
import palettes

UMIN = "umin-x86"
PADDED = "umin-padded-x86"
SELECT = "test-select"
SELECT_FORMS = [["mov", "rax", "rdi"], ["mov", "rax", "rsi"], ["cmp", "rdi", "rsi"], ["cmovb", "rax", "rdi"],
                ["cmova", "rax", "rsi"]]
QUERY_MS = 20_000  # generous, so that a loaded host turns no answer into a timeout


def _json(path: Path, value):
    path.write_bytes(palettes.canonical(value) + b"\n")


def _rewrite(path: Path, change):
    """Replace a never-overwritten record in a copied run by `change(value)` (or by the value `change` edits)."""
    value = json.loads(path.read_text())
    value = change(value) or value
    path.unlink()
    _json(path, value)


def fixture(root: Path) -> tuple:
    """(kernels directory, palettes directory) of the two-kernel fixture."""
    kernels, family = root / "kernels", root / "palettes"
    kernels.mkdir()
    family.mkdir()
    umin = palettes.read_json(minimality.KERNELS / f"{UMIN}.json")
    _json(kernels / f"{UMIN}.json", umin)
    padded = {"schema": "zeno-fcis/machine-kernel/1", "name": PADDED,
              "summary": "Test fixture: the unsigned minimum with a trailing nop, one byte above the least cost.",
              "problem": dict(umin["problem"], max_instructions=4), "code_hex": umin["code_hex"][:-2] + "90c3",
              "cost": {"bytes": 12, "instructions": 4}, "route": "proposal"}
    _json(kernels / f"{PADDED}.json", padded)
    _json(family / f"{SELECT}.json", {
        "schema": palettes.SCHEMA, "name": SELECT, "target": "x86_64-sysv-register/2", "family": "compare-select",
        "summary": "Test fixture: five compare-and-select forms.", "forms": SELECT_FORMS, "inputs": 2, "outputs": 1,
        "rules": ["test fixture only"]})
    return kernels, family


def call(*argv) -> tuple:
    """(exit status, parsed stdout) of the driver's CLI, run in this process."""
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        status = minimality.main([str(item) for item in argv])
    return status, json.loads(out.getvalue())


class KnownAnswers(unittest.TestCase):
    """One live run over the fixture: two unrealizable bounds and two realizable ones."""

    @classmethod
    def setUpClass(cls):
        cls.scratch = tempfile.TemporaryDirectory(prefix="minimality-test-")
        root = Path(cls.scratch.name)
        cls.kernels, cls.family = fixture(root)
        # The fixture itself is truthful: both entries recheck equivalent at their recorded cost.
        status, checked, _, _ = minimality._process([*minimality._TOOL, "library", "check", "--dir", cls.kernels],
                                                    600, 3)
        cls.fixture_check = (status, checked)
        cls.out = root / "run"
        cls.status, cls.printed = call("run", "--out", cls.out, "--kernels-dir", cls.kernels, "--palettes-dir",
                                       cls.family, "--jobs", 2, "--deadline-ms", 300_000, "--solver-ms", QUERY_MS,
                                       "--budget-s", 1800)
        cls.summary = json.loads((cls.out / "summary.json").read_text())
        cls.rows = {(row["kernel"], row["palette"]): row for row in cls.summary["queries"]}

    @classmethod
    def tearDownClass(cls):
        cls.scratch.cleanup()

    def test_the_fixture_rechecks(self):
        status, checked = self.fixture_check
        self.assertEqual((status, checked["status"]), (0, "checked"))
        self.assertEqual({row["name"]: row["cost"] for row in checked["kernels"]},
                         {UMIN: {"bytes": 11, "instructions": 3}, PADDED: {"bytes": 12, "instructions": 4}})

    def test_every_planned_query_has_one_result(self):
        self.assertEqual(set(self.rows), {(k, p) for k in (UMIN, PADDED) for p in (minimality.KERNEL_GRAMMAR, SELECT)})
        self.assertEqual(self.summary["counts"]["no-program-below"], 2)
        self.assertEqual(self.summary["counts"]["cheaper-kernel"], 2)
        self.assertEqual((self.summary["claims"], self.summary["defects"]), (4, 0))
        self.assertEqual((self.status, self.printed["status"]), (0, "ran"))

    def test_unrealizable_bounds_are_stated_at_their_strength(self):
        own, select = self.rows[(UMIN, minimality.KERNEL_GRAMMAR)], self.rows[(UMIN, SELECT)]
        for row in (own, select):
            self.assertEqual((row["realize"]["status"], row["replay"]["verdict"], row["result"], row["rules"]),
                             ("unrealizable", "replayed", "no-program-below", False))
            self.assertEqual(row["realize"]["lengths"]["unsat"], [0, 1, 2, 3])
        # The own grammar holds a one-byte nop, so a fourth instruction could still cost less: the bound is stated.
        self.assertTrue(own["length_bound_limits_claim"])
        self.assertEqual(own["statement"], "no program of at most 3 instructions below 11 bytes in palette "
                                           "kernel-grammar under the registered model")
        self.assertFalse(select["length_bound_limits_claim"])
        self.assertEqual(select["statement"], "no program below 11 bytes in palette test-select under the registered "
                                              "model")

    def test_realizable_bounds_yield_rechecked_candidates(self):
        for palette in (minimality.KERNEL_GRAMMAR, SELECT):
            row = self.rows[(PADDED, palette)]
            with self.subTest(palette=palette):
                self.assertEqual((row["realize"]["status"], row["replay"]["verdict"], row["result"]),
                                 ("realizable", "replayed", "cheaper-kernel"))
                check = row["recheck"]
                self.assertEqual(check["status"], "checked")
                self.assertEqual(check["cost"], {"bytes": 11, "instructions": 3})
                self.assertEqual([s["step"] for s in check["steps"]][:5], ["open", "candidate", "emit", "add", "check"])
                self.assertEqual(check["calling_convention"], "qualified")
                expected = "confirmed" if os.environ.get("ZENO_FCIS_CVC5") else "not-run"
                self.assertEqual(check["second_solver"], expected)
                # Search over a palette broader than the candidate's own instructions found it.
                self.assertEqual(check["route"], "search")
                self.assertIn("a program of 11 bytes and 3 instructions in palette", row["statement"])
                self.assertIn("a candidate, not adopted", row["statement"])
                entry = self.out / "queries" / PADDED / palette / "recheck" / "library" / f"{PADDED}.json"
                self.assertEqual(json.loads(entry.read_text())["cost"], check["cost"])

    def test_records_are_never_overwritten(self):
        status, printed = call("run", "--out", self.out, "--kernels-dir", self.kernels, "--palettes-dir", self.family)
        self.assertEqual((status, printed["status"]), (65, "refused"))
        self.assertIn("already exists", printed["reason"])
        with self.assertRaises(FileExistsError):
            minimality._write(self.out / "queries" / UMIN / SELECT / "realize.json", {})
        status, printed = call("summarize", "--run", self.out)
        self.assertEqual(status, 65)

    def test_markdown_table_lists_every_query(self):
        text = (self.out / "summary.md").read_text()
        self.assertIn("| Kernel | Palette | Bound | Lengths asked | realize | Replay | Result |", text)
        for row in self.summary["queries"]:
            self.assertIn(row["statement"], text)
        self.assertIn("not global optimality", text)

    def verify(self, run: Path, out: Path, *extra) -> tuple:
        """(exit status, report) of `verify` on `run` against the fixture library."""
        status, printed = call("verify", "--run", run, "--out", out, "--kernels-dir", self.kernels,
                               "--palettes-dir", self.family, *extra)
        report = json.loads(out.read_text())
        self.assertEqual(printed["status"], report["status"])
        return status, report

    def planted(self, edit, keep_summary=False) -> tuple:
        """(exit status, report) of `verify` on a copy of the run after `edit(copy)`. Without `keep_summary` the
        copy's summary is removed first, so that only the row checks can catch the edit."""
        with tempfile.TemporaryDirectory() as folder:
            copied = Path(folder) / "run"
            shutil.copytree(self.out, copied)
            if not keep_summary:
                (copied / "summary.json").unlink()
            edit(copied)
            return self.verify(copied, Path(folder) / "verify.json")

    def failing(self, report) -> dict:
        """{(kernel, palette): the checks that did not hold, and the replay verdict unless it replayed}."""
        failing = {}
        for row in report["rows"]:
            missed = {check for check in minimality.VERIFY_CHECKS if not row[check]}
            if row["replay"] != "replayed":
                missed.add(f"replay {row['replay']}")
            if missed:
                failing[(row["kernel"], row["palette"])] = missed
        return failing

    def test_verify_replays_an_untouched_run(self):
        with tempfile.TemporaryDirectory() as folder:
            status, report = self.verify(self.out, Path(folder) / "verify.json")
        self.assertEqual((status, report["status"], len(report["rows"])), (0, "replayed", 4))
        self.assertEqual(self.failing(report), {})
        self.assertIs(report["summary_matches_outcomes"], True)
        # Without options, the replay uses the run's own replay solver limit and address-space limit.
        self.assertEqual((report["solver_ms"], report["memory_gib"], report["lengths"]), (QUERY_MS, 3, "library"))

    def test_a_weaker_problem_with_its_own_record_fails_verify(self):
        """Planted: problem.json replaced by the same problem at an instruction bound of 0, with a record that realize
        made for it. The record replays against that problem, but the outcome and summary still state the query at
        3 instructions."""
        def weaker(copied):
            folder = copied / "queries" / UMIN / SELECT
            _rewrite(folder / "problem.json", lambda problem: dict(problem, max_instructions=0))
            (folder / "realize.json").unlink()
            status, printed, _, _ = minimality._process([*minimality._TOOL, "realize", "--problem",
                                                         folder / "problem.json", "--below", 11, "--out",
                                                         folder / "realize.json"], 600, 3)
            self.assertEqual((status, printed["status"]), (0, "unrealizable"))

        status, report = self.planted(weaker, keep_summary=True)
        self.assertEqual((status, report["status"]), (1, "failed"))
        self.assertEqual(self.failing(report), {(UMIN, SELECT): {"problem_matches_query"}})

    def test_forged_outcomes_fail_verify(self):
        """Planted: one outcome changed so that it states more, or something else, than its evidence."""
        own = minimality.KERNEL_GRAMMAR
        unbounded = "no program below 11 bytes in palette kernel-grammar under the registered model"
        cases = [("a claim without a decided answer", (UMIN, SELECT),
                  lambda o: o.update(realize={"status": "inconclusive"}),
                  {"record_matches_outcome", "result_follows", "replay not-run"}),
                 ("a stronger statement", (UMIN, own), lambda o: o.update(statement=unbounded), {"result_follows"}),
                 ("the instruction bound dropped", (UMIN, own),
                  lambda o: o.update(statement=unbounded, length_bound_limits_claim=False), {"outcome_matches_query"}),
                 ("rule-constrained queries claimed", (UMIN, SELECT),
                  lambda o: o.update(rules=True, statement=o["statement"] + minimality.RULES_CLAUSE),
                  {"outcome_matches_query", "record_matches_outcome"}),
                 ("another candidate rechecked", (PADDED, SELECT),
                  lambda o: o["recheck"].update(code_hex="90" + o["recheck"]["code_hex"]), {"record_matches_outcome"})]
        for name, (kernel, palette), change, missed in cases:
            with self.subTest(name):
                status, report = self.planted(
                    lambda copied: _rewrite(copied / "queries" / kernel / palette / "outcome.json", change))
                self.assertEqual((status, report["status"], report["summary_matches_outcomes"]), (1, "failed", None))
                self.assertEqual(self.failing(report), {(kernel, palette): missed})

    def test_a_stronger_summary_fails_verify(self):
        """Planted: the summary's statement for one row loses its instruction bound; every outcome is untouched."""
        def stronger(summary):
            for row in summary["queries"]:
                if (row["kernel"], row["palette"]) == (UMIN, minimality.KERNEL_GRAMMAR):
                    row["statement"] = row["statement"].replace(" of at most 3 instructions", "")

        status, report = self.planted(lambda copied: _rewrite(copied / "summary.json", stronger), keep_summary=True)
        self.assertEqual((status, report["status"], report["summary_matches_outcomes"]), (1, "failed", False))
        self.assertEqual(self.failing(report), {})

    def test_a_forged_stronger_claim_fails_replay(self):
        """Planted: the 11-byte record relabelled to claim that nothing exists below 12 bytes (an 11-byte one does)."""
        source = self.out / "queries" / UMIN / SELECT
        record = json.loads((source / "realize.json").read_text())
        forged = copy.deepcopy(record)
        forged["bound"] = 12
        for entry in forged["lengths"]:
            entry["statement"] = entry["statement"].replace("below 11", "below 12")
        with tempfile.TemporaryDirectory() as folder:
            shutil.copy(source / "problem.json", Path(folder) / "problem.json")
            _json(Path(folder) / "forged.json", forged)
            answer = minimality.replay(Path(folder) / "problem.json", Path(folder) / "forged.json", QUERY_MS)
        self.assertEqual(answer["verdict"], "failed")
        self.assertIn("sat", answer["answers"])  # the length-3 query, rebuilt below 12, has a solution
        outcome = dict(self.rows[(UMIN, SELECT)], replay=answer)
        self.assertEqual(minimality.result_of(outcome), "replay-failed")
        self.assertNotIn(minimality.result_of(outcome), minimality.CLAIMS)

    def test_a_tampered_run_fails_verify(self):
        """Planted: one recorded query hash changed after the run."""
        with tempfile.TemporaryDirectory() as folder:
            copied = Path(folder) / "run"
            shutil.copytree(self.out, copied)
            path = copied / "queries" / UMIN / minimality.KERNEL_GRAMMAR / "realize.json"
            record = json.loads(path.read_text())
            record["lengths"][2]["query_sha256"] = "0" * 64
            path.unlink()
            _json(path, record)
            status, report = self.verify(copied, Path(folder) / "verify.json", "--solver-ms", QUERY_MS)
        self.assertEqual((status, report["status"]), (1, "failed"))
        failed = [row for row in report["rows"] if row["replay"] != "replayed"]
        self.assertEqual([(row["kernel"], row["palette"], row["replay"]) for row in failed],
                         [(UMIN, minimality.KERNEL_GRAMMAR, "failed")])

    def test_a_record_too_large_to_replay_is_unreplayed_not_forged(self):
        source = self.out / "queries" / UMIN / SELECT
        with tempfile.TemporaryDirectory() as folder:
            padded = Path(folder) / "large.json"
            padded.write_bytes((source / "realize.json").read_bytes()
                               + b" " * palettes._machine("realize").MAX_RECORD_BYTES)
            answer = minimality.replay(source / "problem.json", padded, QUERY_MS)
        self.assertEqual(answer["verdict"], "too-large")
        self.assertEqual(minimality.result_of(dict(self.rows[(UMIN, SELECT)], replay=answer)), "unreplayed")

    def test_a_record_over_64_kib_that_realize_reads_is_replayed(self):
        """A partitioned record can outgrow 64 KiB; the driver replays any record `realize --replay` reads."""
        source = self.out / "queries" / UMIN / SELECT
        with tempfile.TemporaryDirectory() as folder:
            padded = Path(folder) / "partitioned-size.json"
            padded.write_bytes((source / "realize.json").read_bytes() + b" " * (100 << 10))
            size = padded.stat().st_size
            answer = minimality.replay(source / "problem.json", padded, QUERY_MS)
        self.assertGreater(size, 65_536)
        self.assertEqual(answer["verdict"], "replayed", answer)

    def test_a_candidate_not_below_the_bound_fails_the_library_route(self):
        """Planted: a forged realize candidate that is the library kernel itself, 11 bytes against a bound of 11."""
        query = minimality.plan(self.kernels, self.family, [UMIN], [SELECT])[0]
        umin = palettes.read_json(self.kernels / f"{UMIN}.json")
        candidate = {"length": 3, "code_hex": umin["code_hex"], "forms": [2, 1, 3], "cost": umin["cost"]}
        values = {"replay_solver_ms": QUERY_MS, "memory_gib": 3, "cvc5": None, "native": False}
        with tempfile.TemporaryDirectory() as folder:
            _json(Path(folder) / "problem.json", query.problem)
            check = minimality.recheck(query, candidate, Path(folder) / "recheck", values)
        self.assertEqual([step["status"] for step in check["steps"]][:5],
                         ["opened", "equivalent", "emitted", "added", "checked"])
        self.assertEqual((check["cost"], check["status"]), (umin["cost"], "failed"))
        outcome = dict(self.rows[(PADDED, SELECT)], recheck=check)
        self.assertEqual(minimality.result_of(outcome), "recheck-failed")


class Classification(unittest.TestCase):
    """realize's answers map to outcomes exactly as reported; only a replayed decided answer is a claim."""

    def setUp(self):
        self.scratch = tempfile.TemporaryDirectory()
        self.record = Path(self.scratch.name) / "realize.json"

    def tearDown(self):
        self.scratch.cleanup()

    def outcome(self, realize, replay=None, recheck=None):
        row = {"kernel": UMIN, "palette": SELECT, "objective": "bytes", "bound": 11, "max_instructions": 3,
               "length_bound_limits_claim": False, "realize": realize, "replay": replay, "recheck": recheck}
        row["result"] = minimality.result_of(row)
        row["statement"] = minimality.statement(row)
        return row

    def test_timeouts_errors_and_inconclusive_answers_are_unknown(self):
        inconclusive = {"schema": "zeno-fcis/machine-realize/1", "status": "inconclusive", "bound": 11,
                        "lengths": [{"length": 0, "status": "unrealizable"},
                                    {"length": 1, "status": "inconclusive", "reason": "budget-exhausted"}],
                        "excluded_by_cost": [], "excluded_by_empty_palette": [], "authority": "none"}
        _json(self.record, inconclusive)
        cases = [((None, None), "process-timeout"),
                 ((1, None), "tool-error"),
                 ((0, dict(inconclusive)), "tool-error"),  # exit status disagrees with the reported status
                 ((2, dict(inconclusive, bound=12)), "tool-error"),  # printed answer differs from the record
                 ((2, dict(inconclusive)), "inconclusive")]
        for (status, parsed), reported in cases:
            with self.subTest(reported=reported, status=status):
                answer = minimality.realize_answer(status, parsed, self.record)
                self.assertEqual(answer["status"], reported)
                row = self.outcome(answer)
                self.assertEqual(row["result"], "unknown")
                self.assertTrue(row["statement"].endswith("no claim"))
        answer = minimality.realize_answer(2, dict(inconclusive), self.record)
        self.assertEqual((answer["lengths"]["unsat"], answer["lengths"]["inconclusive"], answer["reasons"]),
                         ([0], [1], ["budget-exhausted"]))
        self.assertIn("lengths unsat: 0, inconclusive: 1", self.outcome(answer)["statement"])

    def test_refusal_is_refused(self):
        answer = minimality.realize_answer(65, {"status": "refused", "reason": "bad palette"}, self.record)
        self.assertEqual((answer["status"], self.outcome(answer)["result"]), ("refused", "refused"))

    def test_replay_verdicts(self):
        row = {"coverage": True, "query_hash_matches": True, "answer": "unsat"}
        cases = [((0, {"status": "replayed"}), "replayed"),
                 ((1, {"status": "failed", "failures": [], "replayed": [row, dict(row, answer="unknown")]}),
                  "undecided"),
                 ((1, {"status": "failed", "failures": [], "replayed": [row, dict(row, answer="sat")]}), "failed"),
                 ((1, {"status": "failed", "failures": [], "replayed": [dict(row, query_hash_matches=False,
                                                                              answer="unknown")]}), "failed"),
                 ((1, {"status": "failed", "failures": ["statement does not match"], "replayed": [row]}), "failed"),
                 ((65, {"status": "refused"}), "failed"),
                 ((None, None), "process-timeout"),
                 ((0, {"status": "failed"}), "tool-error"),
                 ((0, None), "tool-error")]
        for (status, parsed), verdict in cases:
            with self.subTest(verdict=verdict, parsed=parsed):
                self.assertEqual(minimality.replay_verdict(status, parsed), verdict)

    def test_results_need_a_replayed_answer(self):
        unsat = {"status": "unrealizable", "lengths": {"unsat": [0, 1], "inconclusive": [], "realizable": []}}
        found = {"status": "realizable", "lengths": {"unsat": [0], "inconclusive": [], "realizable": [1]}}
        cases = [(unsat, {"verdict": "replayed"}, None, "no-program-below"),
                 (unsat, {"verdict": "undecided"}, None, "unreplayed"),
                 (unsat, {"verdict": "process-timeout"}, None, "unreplayed"),
                 (unsat, {"verdict": "failed"}, None, "replay-failed"),
                 (found, {"verdict": "replayed"},
                  {"status": "failed", "steps": [{"step": "check", "status": "failed"}]}, "recheck-failed"),
                 (found, {"verdict": "failed"}, {"status": "checked"}, "replay-failed"),
                 ({"status": "not-run", "reason": "budget"}, None, None, "not-run")]
        for realize, replay, recheck, result in cases:
            with self.subTest(result=result, verdict=(replay or {}).get("verdict")):
                row = self.outcome(realize, replay, recheck)
                self.assertEqual(row["result"], result)
                if result not in minimality.CLAIMS:
                    self.assertIn("no claim", row["statement"])

    def test_a_length_bound_that_limits_the_claim_is_stated(self):
        row = self.outcome({"status": "unrealizable"}, {"verdict": "replayed"})
        self.assertEqual(row["statement"],
                         "no program below 11 bytes in palette test-select under the registered model")
        row = dict(row, length_bound_limits_claim=True)
        self.assertEqual(minimality.statement(row), "no program of at most 3 instructions below 11 bytes in palette "
                                                    "test-select under the registered model")
        # With rule-constrained queries the unsat rests on the footprint rules, and the row says so on its own.
        self.assertEqual(minimality.statement(dict(row, rules=True)),
                         "no program of at most 3 instructions below 11 bytes in palette test-select under the "
                         "registered model, with rule-constrained queries (rests on the exactness of the "
                         "exact-footprint/2 duplicate, order and dead rules)")
        self.assertEqual(minimality.statement(dict(row, rules=False)), minimality.statement(row))


class Arguments(unittest.TestCase):
    def setUp(self):
        self.scratch = tempfile.TemporaryDirectory()
        self.root = Path(self.scratch.name)
        self.kernels, self.family = fixture(self.root)
        self.out = self.root / "run"

    def tearDown(self):
        self.scratch.cleanup()

    def run_args(self, *extra):
        return call("run", "--out", self.out, "--kernels-dir", self.kernels, "--palettes-dir", self.family, *extra)

    def test_out_of_range_settings_are_refused_before_anything_is_written(self):
        available = len(os.sched_getaffinity(0)) if hasattr(os, "sched_getaffinity") else os.cpu_count()
        cases = [("--jobs", 0), ("--jobs", 65), ("--workers", 5), ("--workers", 0), ("--deadline-ms", 0),
                 ("--deadline-ms", 3_600_001), ("--solver-ms", 0), ("--solver-ms", 60_001), ("--groups", 0),
                 ("--groups", 33), ("--split-ms", 0), ("--budget-s", 0), ("--max-rounds", 0),
                 ("--replay-solver-ms", 0), ("--memory-gib", 0), ("--cvc5", self.root / "missing-cvc5")]
        cases.append(("--jobs", min(64, available + 1), "--workers", 4, "--groups", 2))
        for case in cases:
            with self.subTest(case=case):
                status, printed = self.run_args(*case)
                self.assertEqual((status, printed["status"]), (65, "refused"))
                self.assertFalse(self.out.exists())

    def test_unknown_names_and_empty_selections_are_refused(self):
        for case in (("--kernel", "no-such-kernel"), ("--palette", "no-such-palette"),
                     ("--kernel", UMIN, "--palette", "no-such-palette")):
            with self.subTest(case=case):
                status, printed = self.run_args(*case)
                self.assertEqual((status, printed["status"]), (65, "refused"))
                self.assertFalse(self.out.exists())
        # add64-x86 is a profile-1 kernel: no family palette has its target, so this selects nothing.
        status, printed = call("plan", "--kernel", "add64-x86", "--palette", "x86-compare-select")
        self.assertEqual((status, printed["reason"]), (65, "the filters select no query"))

    def test_an_existing_output_is_refused(self):
        self.out.mkdir()
        status, printed = self.run_args()
        self.assertEqual((status, printed["status"]), (65, "refused"))
        self.assertEqual(list(self.out.iterdir()), [])

    def test_a_spent_budget_runs_nothing_and_claims_nothing(self):
        # One second of budget is less than the minimum a query needs to start.
        status, printed = self.run_args("--budget-s", 1)
        self.assertEqual((status, printed["counts"]["not-run"], printed["claims"]), (2, 4, 0))
        for path in (self.out / "queries").glob("*/*"):
            outcome = json.loads((path / "outcome.json").read_text())
            self.assertEqual((outcome["result"], outcome["realize"]["status"]), ("not-run", "not-run"))
            self.assertFalse((path / "realize.json").exists())

    def test_a_driver_error_in_one_query_is_reported_and_the_others_finish(self):
        original = minimality.run_query

        def failing(query, *rest):
            if (query.kernel, query.palette) == (PADDED, SELECT):
                raise OSError("planted")
            return original(query, *rest)

        with mock.patch.object(minimality, "run_query", failing):
            status, printed = self.run_args("--budget-s", 1)
        summary = json.loads((self.out / "summary.json").read_text())
        self.assertEqual((status, printed["defects"]), (1, 1))
        self.assertEqual(summary["driver_errors"], [{"kernel": PADDED, "palette": SELECT, "error": "OSError: planted"}])
        missing = [row for row in summary["queries"] if (row["kernel"], row["palette"]) == (PADDED, SELECT)]
        self.assertEqual(missing[0]["result"], "not-run")
        self.assertIn("no outcome record", missing[0]["statement"])
        self.assertIn("Driver errors", (self.out / "summary.md").read_text())

    def test_verify_limits_are_checked_and_default_to_the_run(self):
        status, printed = self.run_args("--budget-s", 1, "--memory-gib", 5, "--replay-solver-ms", 7000)
        self.assertEqual((status, printed["claims"]), (2, 0))
        report = self.root / "verify.json"
        for case in (("--memory-gib", 0), ("--memory-gib", 257), ("--solver-ms", 0), ("--solver-ms", 60_001)):
            with self.subTest(case=case):
                status, printed = call("verify", "--run", self.out, "--out", report, "--kernels-dir", self.kernels,
                                       "--palettes-dir", self.family, *case)
                self.assertEqual((status, printed["status"]), (65, "refused"))
                self.assertFalse(report.exists())
        # No row was answered, so nothing is replayed and verify does not pass; the limits come from the run.
        status, printed = call("verify", "--run", self.out, "--out", report, "--kernels-dir", self.kernels,
                               "--palettes-dir", self.family)
        verified = json.loads(report.read_text())
        self.assertEqual((status, verified["rows"], verified["solver_ms"], verified["memory_gib"]), (1, [], 7000, 5))
        # A run record without the settings the queries are rebuilt with is refused, and nothing is written.
        _rewrite(self.out / "run.json", lambda run: run["settings"].pop("rules") and None)
        status, printed = call("verify", "--run", self.out, "--out", self.root / "again.json", "--kernels-dir",
                               self.kernels, "--palettes-dir", self.family)
        self.assertEqual((status, printed["status"]), (65, "refused"))
        self.assertIn("lacks the settings", printed["reason"])
        self.assertFalse((self.root / "again.json").exists())

    def test_relative_paths_are_taken_from_the_callers_directory(self):
        """The script run from another directory, with relative --out, --run and fixture directories."""
        script = [sys.executable, "-B", str(Path(minimality.__file__).resolve())]
        common = {"cwd": self.root, "capture_output": True, "text": True, "timeout": 900}
        ran = subprocess.run(script + ["run", "--out", "relative-run", "--kernels-dir", "kernels", "--palettes-dir",
                                       "palettes", "--kernel", UMIN, "--palette", SELECT, "--solver-ms",
                                       str(QUERY_MS)], **common)
        self.assertEqual(ran.returncode, 0, ran.stdout + ran.stderr[-2000:])
        run = self.root.resolve() / "relative-run"
        self.assertEqual(json.loads(ran.stdout)["summary"], str(run / "summary.md"))
        outcome = json.loads((run / "queries" / UMIN / SELECT / "outcome.json").read_text())
        self.assertEqual((outcome["result"], outcome["replay"]["verdict"]), ("no-program-below", "replayed"))
        checked = subprocess.run(script + ["verify", "--run", "relative-run", "--out", "verify.json", "--kernels-dir",
                                           "kernels", "--palettes-dir", "palettes"], **common)
        self.assertEqual(checked.returncode, 0, checked.stdout + checked.stderr[-2000:])
        self.assertEqual(json.loads((self.root / "verify.json").read_text())["status"], "replayed")

    def test_filters_select_the_named_queries(self):
        status, printed = call("plan", "--kernels-dir", self.kernels, "--palettes-dir", self.family,
                               "--kernel", PADDED, "--palette", SELECT)
        self.assertEqual((status, printed["count"]), (0, 1))
        self.assertEqual((printed["queries"][0]["kernel"], printed["queries"][0]["palette"]), (PADDED, SELECT))

    def test_cost_closed_lengths_raise_the_instruction_bound_until_the_cost_ends_them(self):
        status, printed = call("plan", "--kernels-dir", self.kernels, "--palettes-dir", self.family,
                               "--kernel", UMIN, "--lengths", "cost-closed")
        rows = {row["palette"]: row for row in printed["queries"]}
        # With a one-byte nop, ten instructions after the one-byte return already cost 11 bytes.
        self.assertEqual((rows[minimality.KERNEL_GRAMMAR]["max_instructions"],
                          rows[minimality.KERNEL_GRAMMAR]["length_bound_limits_claim"]), (9, False))
        self.assertEqual((rows[SELECT]["max_instructions"], rows[SELECT]["length_bound_limits_claim"]), (3, False))


class LengthBound(unittest.TestCase):
    def test_cost_closed_lengths_stop_at_the_problem_validator_bound(self):
        """With one-byte forms and a bound the cost never reaches, the lengths stop at the body limit, open."""
        umin = palettes.read_json(minimality.KERNELS / f"{UMIN}.json")
        problem = dict(umin["problem"], grammar=[["nop"]], max_instructions=1)
        bounded, closed = minimality._length_bound(problem, 255, "cost-closed")
        self.assertEqual((bounded["max_instructions"], closed),
                         (palettes._machine("model").MAX_SEARCH_INSTRUCTIONS, False))
        self.assertEqual(palettes._machine("model").MAX_SEARCH_INSTRUCTIONS,
                         palettes._machine("model").MAX_BODY_INSTRUCTIONS)


class LibraryPlan(unittest.TestCase):
    def test_every_register_kernel_meets_its_own_grammar_and_every_palette_of_its_shape(self):
        queries = minimality.plan()
        library = palettes.library()
        family = palettes.load(minimality.PALETTES)
        expected = {(name, minimality.KERNEL_GRAMMAR) for name in library}
        for palette, entry in family.items():
            expected |= {(name, palette) for name in palettes.shaped_problems(entry)}
        self.assertEqual({(q.kernel, q.palette) for q in queries}, expected)
        for query in queries:
            kernel = library[query.kernel]
            with self.subTest(kernel=query.kernel, palette=query.palette):
                self.assertEqual(query.bound, kernel["cost"][kernel["objective"]])
                self.assertEqual({k: v for k, v in query.problem.items() if k != "grammar"},
                                 {k: v for k, v in kernel["problem"].items() if k != "grammar"})
                forms = kernel["problem"]["grammar"] if query.kind == minimality.KERNEL_GRAMMAR \
                    else family[query.palette]["forms"]
                self.assertEqual(query.problem["grammar"], forms)
                self.assertEqual(query.length_bound_limits_claim,
                                 not minimality.cost_closed(query.problem, query.bound))


if __name__ == "__main__":
    unittest.main()
