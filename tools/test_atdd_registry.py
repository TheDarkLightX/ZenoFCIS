"""Guard the repaired gate bindings and refusal of successful empty test runs."""

import argparse
import ast
import collections
import contextlib
import hashlib
import json
import os
import re
import shlex
import io
import subprocess
import tempfile
import sys
import textwrap
import unittest
from pathlib import Path
from unittest import mock

import atdd

# The real registry. InventoryRunnerTests patches atdd.SCENARIOS with planted scenarios, so a check of
# the registered scenarios must read this copy, taken before any patch.
REGISTERED_SCENARIOS = dict(atdd.SCENARIOS)
import miri_exclusions
from miri_shards import logical_rows


REPAIRED = (
    "bounded-completion", "inductive-claims", "reserved-domains",
    "determinism", "composed-program", "production-authority",
)


def check_explicit_targets(command):
    """These selected Cargo commands use conventional integration/example paths."""
    if command[:2] != ("cargo", "+1.97.1") or "-p" not in command:
        return
    package = command[command.index("-p") + 1]
    for index, arg in enumerate(command):
        if arg in ("--test", "--example"):
            directory = "tests" if arg == "--test" else "examples"
            path = atdd.ROOT / "crates" / package / directory / (command[index + 1] + ".rs")
            if not path.is_file():
                raise atdd.AcceptanceError(f"missing explicit Cargo target: {path}")


def miri_rows(source):
    return json.loads(source.split("        include: ", 1)[1].split("    env:", 1)[0])


def run_miri_coverage_check(source, selected, inventories, honour_skip=True, ignored=None, test_args=""):
    """Run miri.yml's own coverage script against a fake Cargo and libtest.

    `inventories` maps a Cargo target such as `--lib` to its test names and
    `ignored` to its ignored names. The fake libtest applies `--exact`,
    filters, `--skip` and `--ignored` as libtest does. `test_args` is the
    MIRI_TEST_ARGS an earlier step wrote. Returns the MIRI_TEST_ARGS the script
    writes, or "" when it writes none.
    """
    script = textwrap.dedent(source.split("python3 - <<'PY'\n", 1)[1].split("\n          PY\n", 1)[0])
    synthesis = atdd.ROOT / "crates/zeno-fcis-synthesis"
    targets = [{"kind": ["lib"], "name": "zeno_fcis_synthesis", "test": True, "doctest": True}]
    targets += [{"kind": ["test"], "name": path.stem, "test": True} for path in sorted((synthesis / "tests").glob("*.rs"))]
    targets += [{"kind": ["example"], "name": path.stem, "test": False} for path in sorted((synthesis / "examples").glob("*.rs"))]
    metadata = json.dumps({"packages": [{"name": "zeno-fcis-synthesis", "targets": targets}]})

    def cargo(arguments, **_):
        if arguments[2] == "metadata":
            return subprocess.CompletedProcess(arguments, 0, metadata)
        separator = arguments.index("--")
        target = " ".join(arguments[arguments.index("zeno-fcis-synthesis") + 1:separator])
        flags, filters, skips = arguments[separator + 1:], [], []
        index = 0
        while index < len(flags):
            if flags[index] == "--skip":
                skips.append(flags[index + 1])
                index += 1
            elif flags[index] == "--format":
                index += 1
            elif not flags[index].startswith("--"):
                filters.append(flags[index])
            index += 1
        matches = (lambda f, n: f == n) if "--exact" in flags else (lambda f, n: f in n)
        names = [n for n in inventories[target]
                 if (not filters or any(matches(f, n) for f in filters))
                 and not (honour_skip and any(matches(s, n) for s in skips))
                 and ("--ignored" not in flags or n in (ignored or {}).get(target, ()))]
        return subprocess.CompletedProcess(arguments, 0, "".join(f"{n}: test\n" for n in names))

    with tempfile.TemporaryDirectory(prefix="zeno-fcis-miri-coverage-") as raw:
        root = Path(raw)
        (root / ".github/workflows").mkdir(parents=True)
        (root / ".github/workflows/miri.yml").write_text(source)
        (root / "crates/zeno-fcis-synthesis/tests").mkdir(parents=True)
        (root / "crates/zeno-fcis-synthesis/tests/completion.rs").write_text(
            (synthesis / "tests/completion.rs").read_text())
        environment = root / "github-env"
        environment.write_text("")
        with mock.patch.object(subprocess, "run", cargo), \
                mock.patch.dict(os.environ, {"SELECTED_GROUP": json.dumps(selected), "GITHUB_ENV": str(environment),
                                             "MIRI_TEST_ARGS": test_args}), \
                contextlib.chdir(root), contextlib.redirect_stdout(io.StringIO()):
            exec(compile(script, "miri.yml coverage check", "exec"), {"__name__": "__main__"})
        written = environment.read_text().splitlines()
    return written[0].removeprefix("MIRI_TEST_ARGS=") if written else ""


TEMPLATE_TESTS = "crates/zeno-fcis-synthesis/tests/v2_template_contracts.rs"
TEMPLATE_NATIVE_ONLY = {
    "all_original_small_domains_and_unlawful_order_states": ("assert_eq!(counts, [64, 864, 1728]);", 3),
    "account_complete_clock_boundaries_without_domain_narrowing": ("assert_eq!(count, 13122);", 1),
    "withdrawal_complete_raw_domain_and_certified_controller": ("assert_eq!(cases, 1_296_000);", 1),
    "treasury_guard_arithmetic_callbacks_and_unlawful_prestates": ("assert_eq!(counts, [103_680, 677_376, 82_944]);", 3),
}
# Corpus, native cases, bounded-profile test suffix and application module.
TEMPLATE_CORPORA = [("COUNTER_CORPUS", 64, "durable_counter", "counter"),
                    ("STOCK_CORPUS", 864, "inventory_reservation", "stock"),
                    ("ORDER_CORPUS", 1728, "order_fulfillment", "order"),
                    ("ACCOUNT_CORPUS", 13_122, "account_lockout", "account"),
                    ("WITHDRAWAL_CORPUS", 1_296_000, "withdrawal_queue", "vault"),
                    ("TREASURY_PROPOSALS", 103_680, "treasury_proposals", "treasury"),
                    ("TREASURY_CALLBACKS", 677_376, "treasury_callbacks", "treasury"),
                    ("TREASURY_GUARDS", 82_944, "treasury_guards", "treasury")]
TEMPLATE_PROFILE_TESTS = ["miri_bounded_profile_" + suffix for _, _, suffix, _ in TEMPLATE_CORPORA]
TEMPLATE_RETAINED = [('durable_counter', 'counter', 0, 12), ('inventory_reservation', 'stock', 1, 20), ('order_fulfillment', 'order', 2, 23), ('account_lockout', 'account', 3, 20), ('withdrawal_queue', 'vault', 4, 26), ('agent_treasury_guard', 'treasury', 5, 30)]
TEMPLATE_RETAINED_CALLS = {}
for suffix, module, index, count in TEMPLATE_RETAINED:
    if suffix in {"order_fulfillment", "withdrawal_queue", "agent_treasury_guard"}:
        for start in range(0, count, 5):
            end = min(start + 5, count)
            name = f"retained_examples_and_replay_{suffix}_{start:02}_{end - 1:02}"
            TEMPLATE_RETAINED_CALLS[name] = f"retained_examples_batch!({module}, {index}, {count}, {start}, {end});"
        TEMPLATE_RETAINED_CALLS["retained_genesis_and_replay_" + suffix] = f"retained_genesis!({module}, {index});"
    else:
        TEMPLATE_RETAINED_CALLS["retained_complete_examples_genesis_and_replay_" + suffix] = f"retained_examples_and_genesis!({module}, {index}, {count});"
TEMPLATE_RETAINED_TESTS = list(TEMPLATE_RETAINED_CALLS)
# Explicit focused-Miri exclusions; every original replay remains native.
TEMPLATE_NATIVE_REPLAYS = [
    *(f"retained_examples_and_replay_agent_treasury_guard_{start:02}_{start + 4:02}"
      for start in range(0, 30, 5)),
    *(f"retained_examples_and_replay_withdrawal_queue_{start:02}_{start + 4:02}"
      for start in range(0, 25, 5)),
    "retained_genesis_and_replay_withdrawal_queue",
]
TEMPLATE_FOCUSED_REPLAY = "miri_bounded_retained_treasury_examples"


def template_profile_problems(source):
    """Static mirror of the bounded Miri profile's pins in v2_template_contracts.rs.

    The Rust tests enforce these at run time; this guard refuses source that
    drops a native count, an observation check, a pinned signature, dimension,
    boundary or bounded case, or adds a Miri or environment branch.
    """
    problems = []

    def body(name):
        found = re.findall(r"((?:^[ \t]*#\[[^\n]*\n)+)fn " + name + r"\(\) \{\n(.*?)^\}", source, re.M | re.S)
        if len(found) != 1 or "#[test]" not in found[0][0] or re.search(r"#\[\s*(?:ignore|cfg)", found[0][0]):
            problems.append(f"{name} must be one plain #[test]")
            return ""
        return found[0][1]

    for name, (count, corpora) in TEMPLATE_NATIVE_ONLY.items():
        text = body(name)
        if count not in text or not re.search(r"check_observations\(&[^;]*, false\);", text):
            problems.append(f"{name} must keep its native count and check every observation")
        if text.count("Observation::new(&") != corpora:
            problems.append(f"{name} must observe its {corpora} corpora")
    helper = re.findall(r"^fn check_bounded\(observed: Observation<'_>, cases: usize\) \{\n(.*?)^\}", source, re.M | re.S)
    if len(helper) != 1 or "check_observations(std::slice::from_ref(&observed), true);" not in helper[0] \
            or "assert_eq!(observed.cases, cases);" not in helper[0]:
        problems.append("the bounded profile must check its observations and pinned count")
    for name, expected in TEMPLATE_RETAINED_CALLS.items():
        if body(name).strip() != expected:
            problems.append(f"{name} must retain its application and exact example interval or genesis")
    helper = re.search(r"^fn examples_range\([\s\S]*?^\}", source, re.M)
    required = ["assert!(start < end && end <= example_count(index));", ".enumerate()", ".skip(start)", ".take(end - start)"]
    if helper is None or any(part not in helper.group(0) for part in required):
        problems.append("example ranges must execute their exact nonempty, in-bounds intervals")
    if "assert_eq!(example_count($index), $total);" not in source or "assert_eq!(count, $end - $start);" not in source:
        problems.append("example batches must pin their full corpus and exact executed count")
    cases = []
    for const, size, suffix, module in TEMPLATE_CORPORA:
        block = re.search(r"^const " + const + r": Corpus = Corpus \{\n(.*?)^\};", source, re.M | re.S)
        pinned = re.fullmatch(r"\s*check_bounded\(\s*with_app!\(" + module + r", \|a, f\| bounded\(&" + const
                              + r", a, f\)\),\s*(\d+),?\s*\);\s*", body("miri_bounded_profile_" + suffix))
        if block is None or pinned is None:
            problems.append(f"{const} must be defined and bounded")
            cases.append(-1)
            continue
        block = block.group(1)
        dimensions = [[int(v.replace("_", "")) for v in values.split(",") if v.strip()]
                      for _, values in re.findall(r'\(\s*"(\w+)",\s*&\[([^\]]*)\],?\s*\)', block)]
        product = 1
        for values in dimensions:
            product *= len(values)
        declared = re.search(r"\bsize: ([\d_]+),", block)
        if not dimensions or product != size or declared is None or int(declared.group(1).replace("_", "")) != size \
                or any(values != sorted(set(values)) for values in dimensions):
            problems.append(f"{const} dimensions must pin its {size} native cases")
        sections = {key: block.split(key + ": &[", 1)[1] if key + ": &[" in block else ""
                    for key in ("outcomes", "boundaries", "profile")}
        if not re.match(r'\s*"', sections["outcomes"]):
            problems.append(f"{const} must pin its outcome signatures")
        if not re.match(r'\s*\(\s*"', sections["boundaries"]):
            problems.append(f"{const} must name boundary witnesses")
        profile = [[int(v) for v in case.split(",") if v.strip()]
                   for case in re.findall(r"&\[([-\d, \n]*)\]", sections["profile"])]
        if not profile or profile != sorted(profile) or len({tuple(c) for c in profile}) != len(profile) \
                or any(len(c) != len(dimensions) or any(v not in d for v, d in zip(c, dimensions)) for c in profile):
            problems.append(f"{const} bounded cases must be ascending, distinct native cases")
        if int(pinned.group(1)) != len(profile):
            problems.append(f"{const} bounded count must be pinned as {len(profile)}")
        cases.append(len(profile))
    if sum(cases) != 97:
        problems.append(f"the bounded profile must keep 97 cases, not {cases}")
    if re.search(r"cfg!?\(\s*(?:not\(\s*)?miri|cfg_attr\(\s*(?:not\(\s*)?miri|env::var", source):
        problems.append("template tests must not branch on Miri or the environment")
    return problems


def run_arguments(**given):
    """The `run` arguments parse_args returns, with every option it adds defaulted."""
    options = {"command": "run", "all": False, "scenario": None, "resume": None,
               "keep_going": False, "shard": None, "run_dir": None}
    return argparse.Namespace(**{**options, **given})


class RepairedRegistryTests(unittest.TestCase):
    @unittest.skipUnless(hasattr(os, "sched_getaffinity"), "Linux serial driver policy")
    def test_zal_discovery_runs_with_the_serial_driver_machine_policy(self):
        import shift_witness_qa as qa

        command, = (cmd for cmd in REGISTERED_SCENARIOS["zal-dialogue"].commands if "discover" in cmd)
        self.assertEqual(command[0], "tools/shift_witness_qa.py")
        self.assertEqual(command[1:], ("python3", "-B", "-m", "unittest", "discover",
                                       "-s", "integrations/zal", "-p", "test_*.py", "-v"))

        for setting, cpu in ((None, 4), ("9", 9), ("0", None)):
            with self.subTest(setting=setting), tempfile.TemporaryDirectory() as parent:
                env = {} if setting is None else {"TMPDIR": parent, "ZAL_QA_CPU": setting}
                scratch = []

                def child(argv, *, env):
                    self.assertEqual(argv, command[1:])
                    scratch.append(Path(env["TMPDIR"]))
                    self.assertTrue(scratch[0].is_dir())
                    if setting is not None:
                        self.assertEqual(scratch[0].parent, Path(parent))
                    return subprocess.CompletedProcess(argv, 1)

                with (mock.patch.dict(os.environ, env, clear=True),
                      mock.patch.object(os, "sched_getaffinity", return_value={4, 9}),
                      mock.patch.object(os, "sched_setaffinity") as pin,
                      mock.patch.object(os, "setpriority") as priority,
                      mock.patch.object(qa.resource, "getrlimit", return_value=(-1, -1)),
                      mock.patch.object(qa.resource, "setrlimit") as limit,
                      mock.patch.object(qa.subprocess, "run", side_effect=child) as run):
                    if cpu is None:
                        with self.assertRaisesRegex(ValueError, "assigned affinity"):
                            qa.run_serial(command[1:])
                        run.assert_not_called()
                    else:
                        self.assertEqual(qa.run_serial(command[1:]), 1)
                        pin.assert_called_once_with(0, {cpu})
                        priority.assert_called_once_with(os.PRIO_PROCESS, 0, qa.NICE)
                        limit.assert_called_once_with(qa.resource.RLIMIT_AS, (qa.ADDRESS_SPACE_BYTES, -1))
                        self.assertFalse(scratch[0].exists())

    def test_crash_refinement_suites_enable_crash_injection(self):
        # Default store builds hide the interruption APIs. Both acceptance
        # routes must opt in so their atomicity controls cannot silently skip.
        for scenario, target in (("checked-upgrade", "upgrade"), ("sqlite-authority", None)):
            commands = [
                command for command in atdd.SCENARIOS[scenario].commands
                if command[:3] == ("cargo", "+1.97.1", "test")
                and "-p" in command
                and command[command.index("-p") + 1] == "zeno-fcis-shell-sqlite"
                and (target is None or "--test" in command
                     and command[command.index("--test") + 1] == target)
            ]
            with self.subTest(scenario=scenario):
                self.assertEqual(len(commands), 1)
                command = commands[0]
                self.assertIn("--features", command)
                features = command[command.index("--features") + 1].split(",")
                self.assertIn("crash-injection", features)
                if target is None:
                    self.assertNotIn("--lib", command)
                    self.assertNotIn("--test", command)

    def test_registry_failure_stops_run_before_expensive_checks(self):
        command = ("python3", "tools/test_atdd_registry.py")
        with mock.patch.object(atdd, "parse_args", return_value=run_arguments(all=True)), \
                mock.patch.object(atdd, "run_command", side_effect=subprocess.CalledProcessError(1, command)) as run, \
                mock.patch.object(atdd, "run_scenario") as scenarios, \
                contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(atdd.main(), 1)
        run.assert_called_once_with(command)
        scenarios.assert_not_called()

    def test_repaired_commands_reference_existing_targets(self):
        for scenario in REPAIRED:
            for command in atdd.SCENARIOS[scenario].commands:
                with self.subTest(scenario=scenario, command=command):
                    check_explicit_targets(command)
        for package, flag, target in (
            ("zeno-fcis-synthesis", "--test", "preparation"),
            ("zeno-fcis", "--example", "bounded_completion"),
            ("zeno-fcis-authority", "--test", "probe_divergence"),
        ):
            with self.subTest(stale=target), self.assertRaises(atdd.AcceptanceError):
                check_explicit_targets(("cargo", "+1.97.1", "test", "-p", package, flag, target))

    def test_historical_suites_are_private_and_exact_tests_are_not_substrings(self):
        expected = {
            "bounded-completion": {
                "oracle::tests::preparation::",
                "oracle::tests::checked_continuation::",
                "oracle::tests::bounded_completion::original_bounded_completion_example_runs",
            },
            "inductive-claims": {
                "oracle::authority::tests::admission_checks_the_command_and_context_against_its_own_schema",
                "oracle::authority::tests::genesis_is_checked_against_its_own_schema",
                "oracle::laws::tests::step_assumptions_must_be_enforced_on_the_decisions_they_are_assumed_on",
                "oracle::laws::tests::a_manifest_must_enforce_the_scopes_its_project_declares",
            },
            "reserved-domains": {
                "oracle::authority::tests::project_state_domains_cannot_enter_the_reserved_namespace",
                "oracle::adapter_zenodex::zusd::tests::precondition_hash_matches_the_explicit_value_domain",
            },
            "determinism": {
                "oracle::authority::tests::probe_run_counts_must_compare_at_least_two_executions",
                "oracle::authority::tests::probed_execution_returns_the_decision_that_every_run_agreed_on",
                "oracle::authority::tests::probed_rejections_are_compared_too",
                "oracle::tests::probe_divergence::",
            },
            "composed-program": {
                "oracle::composed_program::tests::",
                "oracle::tests::composed_construction::",
            },
        }
        for scenario, filters in expected.items():
            commands = [c for c in atdd.SCENARIOS[scenario].commands if "verification/Cargo.toml" in c]
            actual = set()
            for command in commands:
                self.assertEqual(command[command.index("-p") + 1], "zeno-fcis-kernel-laws")
                test_filter = command[command.index("--lib") + 1]
                self.assertEqual("--exact" in command, not test_filter.endswith("::"))
                self.assertIn("--all-features", command)
                self.assertIn("--locked", command)
                actual.add(test_filter)
            self.assertEqual(actual, filters, scenario)

    def test_wrapped_cargo_still_refuses_empty_tests(self):
        command = ("nice", "-n", "19", "ionice", "-c3", "cargo", "+1.97.1", "test", "--locked", "--offline")
        for count in [0, 1]:
            output = f"test result: ok. {count} passed; 0 failed; 0 ignored\n"
            with mock.patch.object(atdd.subprocess, "run", return_value=subprocess.CompletedProcess(command, 0, output)) as run, contextlib.redirect_stdout(io.StringIO()):
                if count == 0:
                    with self.assertRaises(atdd.AcceptanceError):
                        atdd.run_command(command)
                else:
                    atdd.run_command(command)
                self.assertEqual(run.call_args.args[0], command)

    def test_empty_filter_or_package_cannot_pass(self):
        empty = "test result: ok. 0 passed; 0 failed; 1 ignored; 0 measured; 8 filtered out\n"
        for tail in (("--lib", "missing_filter"), ()):
            command = ("cargo", "+1.97.1", "test", "-p", "zeno-fcis-authority", *tail)
            with mock.patch.object(atdd.subprocess, "run", return_value=subprocess.CompletedProcess(command, 0, empty)):
                with contextlib.redirect_stdout(io.StringIO()), self.assertRaisesRegex(atdd.AcceptanceError, "ran no tests"):
                    atdd.run_command(command)

    def test_failed_command_is_not_hidden_by_an_earlier_passing_binary(self):
        command = ("cargo", "+1.97.1", "test", "-p", "zeno-fcis-synthesis")
        output = "test result: ok. 4 passed; 0 failed; 0 ignored\n"
        with mock.patch.object(atdd.subprocess, "run", return_value=subprocess.CompletedProcess(command, 101, output)):
            with contextlib.redirect_stdout(io.StringIO()), self.assertRaises(subprocess.CalledProcessError):
                atdd.run_command(command)

    def test_miri_covers_all_current_synthesis_targets_without_template_filters(self):
        source = (atdd.ROOT / ".github/workflows/miri.yml").read_text()
        rows = logical_rows(miri_rows(source))
        rows = [row for row in rows if row["packages"] == "-p zeno-fcis-synthesis"]
        actual = [(row.get("command", "test"), *shlex.split(row["target"]))
                  for row in rows if "test" not in row]
        synthesis = atdd.ROOT / "crates/zeno-fcis-synthesis"
        # Examples have no test harness, so Miri interprets each one with `miri run`.
        expected = [("test", "--lib"), ("test", "--doc")] + [
            ("test", "--test", path.stem) for path in (synthesis / "tests").glob("*.rs")
        ] + [("run", "--example", path.stem) for path in (synthesis / "examples").glob("*.rs")]
        self.assertEqual(collections.Counter(actual), collections.Counter(expected))
        template = [row for row in rows if row["target"] == "--test v2_template_contracts"]
        self.assertEqual(len(template), 21)
        self.assertEqual(sum("test" not in row for row in template), 1)
        self.assertTrue(all("--skip" not in row["target"] for row in template))

    def test_miri_values_and_specification_keep_documentation_out_of_libtest_partitions(self):
        rows = logical_rows(miri_rows((atdd.ROOT / ".github/workflows/miri.yml").read_text()))
        for name in ["values", "specification"]:
            remainder = [r for r in rows if r["group"] == name]
            docs = [r for r in rows if r["group"] == name + "-docs"]
            self.assertEqual(len(remainder), 1)
            self.assertEqual(len(docs), 1)
            self.assertEqual(shlex.split(remainder[0]["target"]), ["--lib", "--tests"])
            self.assertEqual(docs[0]["packages"], remainder[0]["packages"])
            self.assertEqual(docs[0]["target"], "--doc")
            self.assertNotIn("miri_skip", docs[0])
            self.assertNotIn("test", docs[0])

    def test_miri_split_targets_run_each_listed_test_exactly_once(self):
        source = (atdd.ROOT / ".github/workflows/miri.yml").read_text()
        raw_rows = miri_rows(source)
        rows = logical_rows(raw_rows)
        library = [row for row in rows if row.get("target") == "--lib"]
        remainder = [row for row in library if "test" not in row]
        isolated = [row["test"] for row in library if "test" in row]
        self.assertEqual([row["group"] for row in remainder], ["synthesis-library"])
        selected_remainder = next(row for row in raw_rows if row["group"] == "synthesis-library")
        self.assertEqual(len(isolated), 27)
        # Each isolated name is one real library unit test, so CI cannot be
        # first to discover a misspelt selector.
        listed = subprocess.run(
            ["cargo", "+1.97.1", "test", "-p", "zeno-fcis-synthesis", "--lib", "--locked", "--offline",
             "--", "--list", "--color", "never"],
            cwd=atdd.ROOT, check=True, text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        ).stdout
        inventory = collections.Counter(line.removesuffix(": test")
                                        for line in listed.splitlines() if line.endswith(": test"))
        for name in isolated:
            self.assertEqual(inventory[name], 1, name)
            self.assertEqual(inventory[name.replace("finite::", "missing::", 1)], 0, name)
        graphs = [row["test"] for row in rows if row.get("target") == "--test completion" and "test" in row]
        completion = next(row for row in rows if row["group"] == "synthesis-completion")
        completion_skip = completion.get("miri_skip", [])
        excluded_library = remainder[0]["miri_skip"]
        exclusion_args = miri_exclusions.miri_test_arguments(remainder[0])
        inventories = {"--lib": sorted(isolated + excluded_library +
                                      ["finite::common::first", "finite::common::second"]),
                       "--test completion": sorted(graphs + completion_skip + ["common_completion"])}
        expected = exclusion_args + " " + shlex.join([a for name in isolated for a in ("--skip", name)])
        self.assertEqual(run_miri_coverage_check(source, selected_remainder, inventories,
                                                 test_args=exclusion_args), expected)
        for row in library[1:]:
            self.assertEqual(run_miri_coverage_check(source, row, inventories),
                             "-- " + shlex.join(["--exact", row["test"]]))

        # Since 2.8.0 revision 6 the remainder also skips the 65,537-state test
        # (.github/miri-exclusions.json); the exclusion step writes that skip first.
        self.assertEqual(completion_skip, ["caller_transition_limit_crosses_the_default_without_truncating_states"])
        self.assertEqual(run_miri_coverage_check(source, completion, inventories,
                                                 test_args=miri_exclusions.miri_test_arguments(completion)),
                         "-- " + shlex.join(["--exact"] + [a for name in completion_skip + graphs for a in ("--skip", name)]))
        self.assertEqual(run_miri_coverage_check(source, next(row for row in raw_rows if row["group"] == "synthesis-finite"),
                                                 inventories), "")

        # Planted controls: each must be refused by the workflow's own check.
        with self.assertRaisesRegex(AssertionError, "split selector coverage differs"):
            run_miri_coverage_check(source, selected_remainder, inventories, honour_skip=False,
                                    test_args=exclusion_args)
        renamed = dict(inventories, **{"--lib": [n for n in inventories["--lib"] if n != isolated[0]]})
        for row in (selected_remainder, library[1]):
            with self.assertRaisesRegex(AssertionError, "empty test inventory"):
                run_miri_coverage_check(source, row, renamed,
                                        test_args=miri_exclusions.miri_test_arguments(row))

        def planted(row):
            anchor = json.dumps(library[1]) + ",\n"
            changed = source.replace(anchor, anchor + "          " + json.dumps(row) + ",\n", 1)
            self.assertNotEqual(changed, source)
            return changed
        with self.assertRaisesRegex(AssertionError, "duplicate exact test row"):
            run_miri_coverage_check(planted(dict(library[1], group="synthesis-library-again")), selected_remainder, inventories, test_args=exclusion_args)
        with self.assertRaisesRegex(AssertionError, "split target needs one remainder row"):
            run_miri_coverage_check(planted(dict(library[1], group="stray", target="--test completon")),
                                    selected_remainder, inventories, test_args=exclusion_args)
        with self.assertRaisesRegex(AssertionError, "exact tests need miri test"):
            run_miri_coverage_check(planted(dict(library[1], group="run", test="other", command="run")),
                                    selected_remainder, inventories, test_args=exclusion_args)

        # A remainder with pinned exclusions composes them with its exact-test
        # skips: the exclusion step's arguments stay first and unchanged, and each
        # exclusion must name a listed test that no group runs.
        excluded = dict(completion, miri_skip=["native_only_completion"])
        skipping = source.replace(json.dumps(completion), json.dumps(excluded), 1)
        self.assertNotEqual(skipping, source)
        exclusion = miri_exclusions.miri_test_arguments(excluded)
        inventories = dict(inventories, **{"--test completion": sorted(graphs + ["common_completion",
                                                                                  "native_only_completion"])})
        self.assertEqual(run_miri_coverage_check(skipping, excluded, inventories, test_args=exclusion),
                         exclusion + " " + shlex.join([a for name in graphs for a in ("--skip", name)]))
        discarding = skipping.replace("row.get('miri_skip', []) + isolated", "isolated", 1)
        self.assertNotEqual(discarding, skipping)
        for workflow, args in ((discarding, exclusion), (skipping, ""), (skipping, exclusion + " --skip extra")):
            with self.assertRaisesRegex(AssertionError, "composed Miri arguments must retain every exclusion"):
                run_miri_coverage_check(workflow, excluded, inventories, test_args=args)
        invented = dict(completion, miri_skip=["invented_completion"])
        with self.assertRaisesRegex(AssertionError, "split target tests must run exactly once"):
            run_miri_coverage_check(source.replace(json.dumps(completion), json.dumps(invented), 1), invented,
                                    inventories, test_args=miri_exclusions.miri_test_arguments(invented))

    def test_miri_preflight_refuses_missing_and_changed_parts(self):
        source = (atdd.ROOT / ".github/workflows/miri.yml").read_text()
        encoded = source.split("        include: ", 1)[1].split("    env:", 1)[0]
        rows = miri_rows(source)
        selected = next(row for row in rows if row["group"] == "synthesis-library")
        changed = [dict(row) for row in rows]
        next(row for row in changed if row["group"] == "synthesis-library" and row["part"] == 2)["miri_skip"] = []
        missing = [row for row in rows if not (row["group"] == "synthesis-library" and row["part"] == 2)]
        for mutant in (missing, changed):
            with self.subTest(mutant=mutant), self.assertRaises(ValueError):
                run_miri_coverage_check(source.replace(encoded, json.dumps(mutant) + '\n'), selected, {})

    def test_miri_original_compound_runs_each_test_in_its_own_group(self):
        # Interpreted alone, two of the three tests each take about an hour,
        # so each runs in its own group under the hosted per-group limit.
        source = (atdd.ROOT / ".github/workflows/miri.yml").read_text()
        target = "--test v2_original_compound"
        rows = [row for row in miri_rows(source) if row.get("target") == target]
        remainder = [row for row in rows if "test" not in row]
        exact = [row for row in rows if "test" in row]
        self.assertEqual(len(remainder), 1)
        self.assertTrue(all("miri_skip" not in row for row in rows))
        rust = (atdd.ROOT / "crates/zeno-fcis-synthesis/tests/v2_original_compound.rs").read_text()
        inventory = sorted(re.findall(r"#\[test\]\s*fn (\w+)\(", rust))
        self.assertEqual(len(inventory), 3)
        isolated = [row["test"] for row in exact]
        self.assertEqual(sorted(isolated), [
            "original_compounds_patch_carry_forward_and_replay_without_reencoding_loss",
            "original_parser_denied_reads_and_steps_remain_refusals",
        ])
        inventories = {target: inventory}
        self.assertEqual(run_miri_coverage_check(source, remainder[0], inventories),
                         "-- " + shlex.join(["--exact"] + [a for name in isolated for a in ("--skip", name)]))
        for row in exact:
            self.assertEqual(run_miri_coverage_check(source, row, inventories),
                             "-- " + shlex.join(["--exact", row["test"]]))
        # Planted control: a remainder that ignored its skips would run the
        # isolated tests twice, which the workflow's own check refuses.
        with self.assertRaisesRegex(AssertionError, "split selector coverage differs"):
            run_miri_coverage_check(source, remainder[0], inventories, honour_skip=False)

    def test_miri_template_partitions_run_bounded_profile_and_skip_only_native_corpora(self):
        source = (atdd.ROOT / ".github/workflows/miri.yml").read_text()
        rows = miri_rows(source)
        target = "--test v2_template_contracts"
        template = [row for row in rows if row.get("target") == target]
        remainder = next(row for row in template if "test" not in row)
        exact = [row for row in template if "test" in row]
        native_only = list(TEMPLATE_NATIVE_ONLY) + TEMPLATE_NATIVE_REPLAYS
        self.assertEqual(remainder["miri_skip"], native_only)
        self.assertTrue(all("miri_skip" not in row for row in exact))
        isolated = [row["test"] for row in exact]
        self.assertCountEqual(isolated,
                              [name for name in TEMPLATE_RETAINED_TESTS if name not in TEMPLATE_NATIVE_REPLAYS]
                              + TEMPLATE_PROFILE_TESTS + [TEMPLATE_FOCUSED_REPLAY])
        entries = miri_exclusions.load_exclusions()
        self.assertEqual([e["test"] for e in entries if e["group"] == remainder["group"]], native_only)
        # 40 since 2.8.0 revision 5: the schemas group skips the catalog test
        # that builds 65,537 definitions; 41 since revision 6: the
        # synthesis-completion group skips the test that builds 65,537 states
        # (.github/miri-exclusions.json).
        self.assertEqual(len(entries), 41)
        rust = (atdd.ROOT / TEMPLATE_TESTS).read_text()
        self.assertEqual(template_profile_problems(rust), [])
        sum_native = sum(size for _, size, _, _ in TEMPLATE_CORPORA)
        self.assertEqual(sum_native, 2_175_778)

        inventory = sorted(re.findall(r"#\[test\]\s*(?:#\[ignore[^\n]*\n\s*)?fn (\w+)\(", rust))
        self.assertEqual(len(inventory), 39)
        inventories = {target: inventory}
        ignored = {target: []}
        arguments = miri_exclusions.miri_test_arguments(remainder)

        def coverage(row=remainder, workflow=source, args=None, names=inventories, skip=True, ignore=ignored):
            if args is None:
                args = miri_exclusions.miri_test_arguments(row)
            return run_miri_coverage_check(workflow, row, names, honour_skip=skip, ignored=ignore, test_args=args)
        # The remainder keeps all sixteen native-only skips first, then skips
        # the twenty exact-test groups; each exact group runs its one test.
        self.assertEqual(coverage(), arguments + " " + shlex.join([a for name in isolated for a in ("--skip", name)]))
        for row in exact:
            self.assertEqual(coverage(row), "-- " + shlex.join(["--exact", row["test"]]))

        # Planted controls: each must be refused by the workflow's own check.
        def with_rows(changed_rows):
            head, rest = source.split("        include: ", 1)
            return head + "        include: " + json.dumps(changed_rows) + "\n    env:" + rest.split("    env:", 1)[1]

        def replaced(old, new):
            return [new if row == old else row for row in rows]
        wrong = dict(remainder, miri_skip=native_only[:3] + ["policy_schema_law_and_meter_mutations_refuse"])
        undeclared = dict(remainder, miri_skip=native_only + ["policy_schema_law_and_meter_mutations_refuse"])
        absent = {k: v for k, v in remainder.items() if k != "miri_skip"}
        repeated = dict(remainder, miri_skip=native_only + native_only[:1])
        for row in (wrong, undeclared, absent, repeated):
            with self.assertRaisesRegex(AssertionError, "template native-only workloads differ"):
                coverage(row, with_rows(replaced(remainder, row)))
        for row in (wrong, undeclared, absent):
            with self.assertRaises(miri_exclusions.ExclusionError):
                miri_exclusions.check_static(atdd.ROOT, entries, replaced(remainder, row))
        moved = dict(exact[1], miri_skip=native_only[:1])
        with self.assertRaisesRegex(AssertionError, "only a remainder row can carry Miri exclusions"):
            coverage(moved, with_rows(replaced(exact[1], moved)))
        native_group = dict(exact[1], group="synthesis-v2-template-native", test=native_only[0])
        with self.assertRaisesRegex(AssertionError, "an exact test row selects a Miri exclusion"):
            coverage(workflow=with_rows(rows + [native_group]))
        with self.assertRaisesRegex(AssertionError, "duplicate exact test row"):
            coverage(workflow=with_rows(rows + [dict(exact[1], group="synthesis-v2-template-again")]))
        for changed in ([row for row in rows if row != exact[1]], [row for row in rows if row != exact[0]],
                        rows + [dict(exact[1], group="synthesis-v2-template-invented", test="invented_profile")]):
            with self.assertRaisesRegex(AssertionError, "template exact-test groups differ"):
                coverage(workflow=with_rows(changed))
        for args in ("", arguments + " --skip miri_bounded_profile_durable_counter",
                     arguments.replace("--exact ", "")):
            with self.assertRaisesRegex(AssertionError, "skip exactly the native-only corpora"):
                coverage(args=args)
        with self.assertRaisesRegex(AssertionError, "skip exactly the native-only corpora"):
            coverage(exact[1], args=arguments)
        with self.assertRaisesRegex(AssertionError, "template Miri remainder must run"):
            coverage(skip=False)
        discarding = source.replace("row.get('miri_skip', []) + isolated", "isolated", 1)
        self.assertNotEqual(discarding, source)
        with self.assertRaisesRegex(AssertionError, "template Miri remainder must run"):
            coverage(workflow=discarding)
        for names in ([n for n in inventory if n != TEMPLATE_PROFILE_TESTS[0]],
                      [n for n in inventory if n != "compiled_contracts_reproduce_their_committed_policy_bytes"],
                      inventory + ["invented_test"]):
            for row in (remainder, exact[1]):
                with self.assertRaisesRegex(AssertionError, "template semantic inventory differs"):
                    coverage(row, names={target: names})
        for row in (remainder, exact[1]):
            for ignored_name in (TEMPLATE_PROFILE_TESTS[0], "compiled_contracts_reproduce_their_committed_policy_bytes"):
                with self.assertRaisesRegex(AssertionError, "must not be ignored"):
                    coverage(row, ignore={target: [ignored_name]})

        # Planted source controls for the pinned counts, signatures, values,
        # boundaries and bounded cases.
        def problems(old, new, count=1):
            self.assertEqual(rust.count(old), count, old)
            return template_profile_problems(rust.replace(old, new, 1))
        self.assertTrue(problems("assert_eq!(cases, 1_296_000);", "assert_eq!(cases, 1_295_999);"))
        self.assertTrue(problems("check_observations(&[observed], false);", "", 2))
        self.assertTrue(problems("    size: 13_122,", "    size: 13_121,"))
        self.assertTrue(problems('("caller", &[190, 191, 192, 193]),', '("caller", &[190, 191, 192]),'))
        self.assertTrue(problems('outcomes: &["accept", "failure 202", "reject 200", "reject 201"],', "outcomes: &[],"))
        self.assertTrue(problems('    boundaries: &[\n        ("allowed increment reaches 3"',
                                 '    boundaries: &[],\n    unnamed: &[\n        ("allowed increment reaches 3"'))
        self.assertTrue(problems("        &[0, 1, 120, 1],\n", ""))
        self.assertTrue(problems("        &[0, 1, 120, 1],\n", "        &[0, 1, 122, 1],\n"))
        self.assertTrue(problems("bounded(&WITHDRAWAL_CORPUS, a, f)),\n        14,", "bounded(&WITHDRAWAL_CORPUS, a, f)),\n        13,"))
        self.assertTrue(problems("bounded(&ORDER_CORPUS, a, f)), 11);", "bounded(&ORDER_CORPUS, a, f)), 12);"))
        self.assertTrue(problems("with_app!(vault, |a, f| bounded(&WITHDRAWAL_CORPUS",
                                 "with_app!(account, |a, f| bounded(&WITHDRAWAL_CORPUS"))
        self.assertTrue(problems("        &[0, 180, 0, 181, 1, 0, 0, 170, 162, 170, 1, 193, 0],\n", ""))
        self.assertTrue(problems("    check_observations(std::slice::from_ref(&observed), true);\n", ""))
        self.assertTrue(problems("    assert_eq!(observed.cases, cases);\n", ""))
        self.assertTrue(problems("#[test]\nfn miri_bounded_profile_withdrawal_queue",
                                 "#[test]\n#[ignore]\nfn miri_bounded_profile_withdrawal_queue"))
        self.assertTrue(problems("fn miri_bounded_profile_withdrawal_queue() {\n",
                                 "fn miri_bounded_profile_withdrawal_queue() {\n    if cfg!(miri) {}\n"))
        self.assertTrue(problems("fn miri_bounded_profile_treasury_guards()", "fn miri_bounded_profile_treasury_guard()"))
        self.assertTrue(problems("retained_examples_batch!(treasury, 5, 30, 25, 30);",
                                 "retained_examples_batch!(treasury, 5, 29, 25, 30);"))
        self.assertTrue(problems("retained_examples_batch!(order, 2, 23, 5, 10);",
                                 "retained_examples_batch!(order, 2, 23, 4, 10);"))
        self.assertTrue(problems("retained_examples_batch!(vault, 4, 26, 25, 26);",
                                 "retained_examples_batch!(vault, 4, 26, 24, 26);"))
        self.assertTrue(problems("retained_genesis!(vault, 4);", "retained_genesis!(stock, 4);"))
        self.assertTrue(problems("retained_genesis!(treasury, 5);", "retained_genesis!(order, 5);"))
        self.assertTrue(problems("        .skip(start)\n", "        .skip(start + 1)\n"))
        self.assertTrue(problems("        .take(end - start)\n", "        .take(end - start - 1)\n"))
        self.assertTrue(problems("    assert!(start < end && end <= example_count(index));\n", ""))
        self.assertTrue(problems("        assert_eq!(example_count($index), $total);\n", ""))
        self.assertTrue(problems("        assert_eq!(count, $end - $start);\n", ""))
        self.assertTrue(problems("retained_examples_and_genesis!(account, 3, 20);",
                                 "retained_examples_and_genesis!(stock, 3, 20);"))
        self.assertTrue(problems("#[test]\nfn retained_complete_examples_genesis_and_replay_durable_counter",
                                 "#[test]\n#[ignore]\nfn retained_complete_examples_genesis_and_replay_durable_counter"))

    def test_current_authority_is_bound_to_real_admission_and_public_api_tests(self):
        commands = atdd.SCENARIOS["production-authority"].commands
        targets = [c[i + 1] for c in commands for i, a in enumerate(c) if a == "--test"]
        self.assertCountEqual(targets, ["v2_schema_binding", "v2_authority", "v2_catalog", "program_api"])
        self.assertTrue(any("finite::execution_v2::catalog::tests::" in c for c in commands))
        self.assertTrue(any("finite::execution_v2::continuation::tests::" in c
                            for c in atdd.SCENARIOS["bounded-completion"].commands))


    def test_the_app_journey_runs_its_own_tests_before_the_journey(self):
        commands = atdd.SCENARIOS["app-journey"].commands
        self.assertEqual(commands, (
            ("python3", "tools/test_check_app_journey.py"),
            ("python3", "tools/test_relay.py"),
            ("cargo", "+1.97.1", "test", "-p", "zeno-fcis-shell-sqlite", "--test", "relay",
             "--locked"),
            ("python3", "tools/check_app_journey.py")))
        for command in commands:
            if command[0] == "python3":
                self.assertTrue((atdd.ROOT / command[1]).is_file(), command)
        self.assertTrue((atdd.ROOT / "crates/zeno-fcis-shell-sqlite/tests/relay.rs").is_file())


# Every test_*.py in the repository that git does not ignore must be named by a
# whole-file command in an ATDD scenario or a workflow `run:` step; triggers and
# step conditions are not checked. A file run only inside another command is
# listed with that host: `runs` means some command invokes the host with the
# listed leading arguments and the host runs the file; `imports` that the host
# test file imports every TestCase the file defines, so the host's
# unittest.main() runs them.
RUN_INSIDE = {
    "tools/test_service_app.py": ("tools/check_service_app.py", "runs", (),
        "Builds a fresh service and runs the complete stdio refusal, recovery, reopen and replay journey"),
    "tools/test_two_run.py": ("tools/atdd.py", "runs", ("run",),
        "two-run-reference supplies its binary; the argparse entry point runs every TestCase without a selector"),
    "tools/test_third_party_notices.py": ("tools/rc_package.py", "runs", ("self-test",),
                                         "`rc_package.py self-test` runs it"),
    "tools/test_composed_domain_runtime_controls.py": ("tools/atdd.py", "runs", ("run",),
        "composed-domain-reference runs its complete CLI control set with the required --out; it is not a unittest selector"),
    "tools/test_checked_macros_cli.py": ("tools/atdd.py", "runs", ("run",),
        "checked-transform supplies the built CLI and runs the complete discovery and replay corpus"),
    "tools/test_atdd_registry.py": ("tools/atdd.py", "runs", ("run",),
                                    "`atdd.py run` and `atdd.py self-test` run it first"),
    "tools/test_scaffold_versions.py": ("tools/atdd.py", "runs", ("run",),
                                        "`atdd.py run` runs it before any scenario"),
    "tools/test_release_privacy.py": ("tools/rc_package.py", "runs", ("self-test",),
                                      "`rc_package.py self-test` runs it"),
    "tools/test_check_installed_cli.py": ("tools/rc_package.py", "runs", ("self-test",),
                                         "`rc_package.py self-test` runs it"),
    "tools/test_check_release_custody.py": ("tools/rc_package.py", "runs", ("self-test",),
                                           "`rc_package.py self-test` runs it"),
    "tools/test_release_hosts.py": ("tools/rc_package.py", "runs", ("self-test",),
                                   "`rc_package.py self-test` runs it"),
    "tools/test_core_components.py": ("tools/check_core_components.py", "runs", ("--finite-proof",),
                                      "`--finite-proof` runs it on the staged qualification source"),
    "tools/test_core_family_proofs.py": ("tools/check_core_components.py", "runs", ("--finite-proof",),
                                         "`--finite-proof` runs it on the staged qualification source"),
    "tools/test_negative_retention.py": ("tools/test_check_finite_execution.py", "imports", (),
                                         "NegativeRetentionTests"),
    "tools/test_verus_contract_controls.py": ("tools/test_check_envelope_frame_v2.py", "imports", (),
                                              "ContractClassifier"),
    "site/tests/test_wasm.py": ("site/build.py", "runs", (), "its `check` stage runs it; pages.yml runs every stage"),
    "site/tests/test_browser.py": ("site/build.py", "runs", (),
                                   "its `browser` stage runs it; pages.yml runs every stage"),
}
# Test files that no scenario or workflow runs, each with its reviewed reason.
NOT_RUN = {
    "integrations/zal/relational_profile/test_live_provider.py":
        "manual native gate: requires explicit ZAL_RELATIONAL_RUNTIME and ZAL_RELATIONAL_SCRATCH, "
        "the source-bound Haskell provider build and reviewed tool/runtime closure described in "
        "integrations/zal/relational_profile/README.md; missing runtime is not qualification",
    "integrations/zal/relational_profile/vendor/test_backend.py":
        "manual provider gate: custom main requires the built, source-bound Haskell runtime and "
        "compiler/dependency pins in integrations/zal/relational_profile/vendor/README.md; no CI native pass claimed",
    "integrations/zal/relational_profile/vendor/test_ladder_adapter.py":
        "manual provider gate: custom main compares lowering with the actual pinned Haskell runtime; "
        "integrations/zal/relational_profile/vendor/README.md supplies build prerequisites; native qualification remains open",
    "integrations/zal/relational_profile/vendor/test_operations.py":
        "manual provider gate: custom main exercises actual provider operations using the source-bound "
        "Haskell runtime from integrations/zal/relational_profile/vendor/README.md; source controls do not replace it",
    "integrations/zal/relational_profile/vendor/test_shell.py":
        "manual provider gate: custom main checks the native process shell and needs the pinned Haskell "
        "runtime/tool closure in integrations/zal/relational_profile/vendor/README.md; native qualification remains open",
    "integrations/mcp/test_server.py":
        "manual: needs the pinned MCP SDK and ZENO_FCIS_CLI, as docs/LLM_SYNTHESIS.md shows",
    "integrations/elite_archive/tests/test_archive.py":
        "manual, as integrations/elite_archive/README.md shows; wiring it into CI is separate pending work",
}
# A workflow must run every scenario, or scenario commands are not CI runs.
ATDD_RUN_ALL = ["python3", "tools/atdd.py", "run", "--all"]


def python_runs(tokens):
    """(script, arguments) for each `python3 [options] FILE ...` in one token
    list, and ("discover", arguments) for each `python3 -m unittest discover`."""
    runs, segment = [], []
    for token in [*tokens, ";"]:
        if token not in ("&&", "||", ";", "|"):
            segment.append(token)
            continue
        starts = [index for index, part in enumerate(segment) if os.path.basename(part) in ("python", "python3")]
        rest = segment[starts[0] + 1:] if starts else []
        while rest and rest[0].startswith("-") and rest[0] not in ("-m", "-c", "-"):
            rest = rest[2:] if rest[0] in ("-W", "-X") else rest[1:]
        if rest[:3] == ["-m", "unittest", "discover"]:
            runs.append(("discover", rest[3:]))
        elif rest and rest[0].endswith(".py"):
            runs.append((rest[0].removeprefix("$GITHUB_WORKSPACE/").removeprefix("./"), rest[1:]))
        segment = []
    return runs


def discovered(root, arguments):
    """The files `python3 -m unittest discover ARGUMENTS` loads from its start directory."""
    named, positional, index = {}, [], 0
    while index < len(arguments):
        if arguments[index] in ("-s", "--start-directory", "-p", "--pattern", "-t", "--top-level-directory"):
            named[arguments[index].lstrip("-")[0]] = arguments[index + 1]
            index += 2
            continue
        if not arguments[index].startswith("-"):
            positional.append(arguments[index])
        index += 1
    start = named.get("s", positional[0] if positional else ".")
    pattern = named.get("p", positional[1] if len(positional) > 1 else "test*.py")
    return {str(path.relative_to(root)) for path in (root / start).glob(pattern) if path.is_file()}


def uncommented(line):
    """A YAML line without its comment: `#` at the start or after a space, outside quotes."""
    quote = None
    for index, character in enumerate(line):
        if quote:
            quote = None if character == quote else quote
        elif character in "'\"":
            quote = character
        elif character == "#" and (index == 0 or line[index - 1] in " \t"):
            return line[:index].rstrip()
    return line.rstrip()


SCALAR_PAIR = re.compile(r"\s*([A-Za-z_][\w-]*):\s+(?:([^\s'\"{}\[\]&*!|>%@`][^'\"{}\[\]]*?)"
                         r"|\"([^\"\\]*)\"|'([^']*)')\s*")


def flow_mapping(body):
    """The `key: value, ...` of a one-line flow mapping of plain or quoted scalars."""
    mapping = {}
    for item in body.split(","):
        pair = SCALAR_PAIR.fullmatch(item)
        if not pair or pair[1] in mapping:
            raise ValueError(f"unsupported matrix row: {{{body}}}")
        mapping[pair[1]] = next(value for value in pair.groups()[1:] if value is not None)
    return mapping


def matrix_rows(text):
    """The rows of a workflow's one `matrix:` block, read without a YAML parser:
    one-line `- {key: value, ...}` rows under `include:`, minus every row an
    `exclude:` row matches. Comments are ignored and any other shape is refused,
    not guessed. GitHub applies `exclude` before `include`, so subtracting can
    only report a file that still runs, never count one that does not."""
    lines = [uncommented(line) for line in text.splitlines()]
    starts = [index for index, line in enumerate(lines) if re.match(r"\s*matrix:", line)]
    if len(starts) != 1 or lines[starts[0]].strip() != "matrix:":
        raise ValueError("expected exactly one `matrix:` block whose rows follow on their own lines")
    indent = len(lines[starts[0]]) - len(lines[starts[0]].lstrip())
    rows, section, depth_of_section = {"include": [], "exclude": []}, None, 0
    for line in lines[starts[0] + 1:]:
        if not line.strip():
            continue
        depth = len(line) - len(line.lstrip())
        if depth <= indent:
            break
        key, row = re.fullmatch(r"\s*(include|exclude):", line), re.fullmatch(r"\s*-\s+\{(.*)\}", line)
        if key:
            section, depth_of_section = key[1], depth
        elif row and section and depth >= depth_of_section:
            rows[section].append(flow_mapping(row[1]))
        else:
            raise ValueError(f"unsupported matrix line: {line.strip()}")
    return [row for row in rows["include"] if not any(excluded.items() <= row.items() for excluded in rows["exclude"])]


def workflow_commands(text):
    """Token lists of every shell line in a workflow's `run:` steps. `${NAME}`
    expands over the matrix rows when an uncommented `NAME: ${{ matrix.KEY }}`
    line binds it."""
    bound = dict(re.findall(r"^[ \t]*(\w+):[ \t]*\$\{\{\s*matrix\.(\w+)\s*\}\}[ \t]*(?:#.*)?$", text, re.M))
    rows = None
    lines, commands, index = text.splitlines(), [], 0
    while index < len(lines):
        line, index = lines[index], index + 1
        match = re.match(r"\s*(?:-\s+)?run:\s*(.*)$", line)
        if not match:
            continue
        column, body = line.index("run:"), [match[1].strip()]
        if body[0][:1] in ("|", ">"):
            folded, body = body[0][:1] == ">", []
            while index < len(lines) and (not lines[index].strip()
                                          or len(lines[index]) - len(lines[index].lstrip()) > column):
                body.append(lines[index].strip())
                index += 1
            body = [" ".join(body)] if folded else body
        for shell in re.sub(r"\\\n", " ", "\n".join(body)).splitlines():
            try:
                tokens = shlex.split(shell, comments=True)
            except ValueError:
                continue  # here-document data, not a command
            expanded = [tokens]
            for name, key in bound.items():
                if any(f"${{{name}}}" in token for token in tokens):
                    rows = matrix_rows(text) if rows is None else rows
                    values = [row[key] for row in rows if key in row]
                    expanded = [[token.replace(f"${{{name}}}", value) for token in each]
                                for each in expanded for value in values]
            commands += expanded
    return commands


def workflow_lines(root):
    commands = []
    for path in sorted([*(root / ".github/workflows").glob("*.yml"), *(root / ".github/actions").glob("*/action.yml")]):
        commands += workflow_commands(path.read_text(encoding="utf-8"))
    return commands


def every_command(root):
    commands = [list(command) for scenario in atdd.SCENARIOS.values() for command in scenario.commands]
    return commands + workflow_lines(root)


def k_filter(argument):
    """unittest's `-k` filter: separate (`-k NAME`), attached (`-kNAME`) or
    grouped with other short options (`-vk NAME`)."""
    return argument.startswith("-") and not argument.startswith("--") and "k" in argument[1:]


def selects_all(arguments):
    """No later positional argument or `-k` filter selects only some of a file's tests."""
    return all(argument.startswith("-") and not k_filter(argument) for argument in arguments)


# unittest.main() options that neither select tests nor let failures pass.
MAIN_OPTIONS = {"verbosity", "failfast", "buffer", "catchbreak", "warnings", "tb_locals", "durations"}


def runs_all_tests(path):
    """Whether `python3 PATH` runs every test case: its `if __name__ == "__main__":`
    block calls unittest.main() with no positional argument and no option that
    selects tests or hides failures (defaultTest, argv, module, testLoader,
    testRunner, exit)."""
    try:
        tree = ast.parse(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, SyntaxError):
        return False
    return any(isinstance(statement, ast.Expr) and isinstance(statement.value, ast.Call)
               and ast.unparse(statement.value.func) == "unittest.main" and not statement.value.args
               and all(keyword.arg in MAIN_OPTIONS for keyword in statement.value.keywords)
               for node in tree.body
               if isinstance(node, ast.If) and ast.unparse(node.test) == "__name__ == '__main__'"
               for statement in node.body)


def runs_of(root, commands):
    """Test files some command runs whole, and every (script, arguments) any command runs."""
    whole, invoked = set(), set()
    for tokens in commands:
        for script, arguments in python_runs(tokens):
            if script == "discover":
                if not any(map(k_filter, arguments)):
                    whole |= discovered(root, arguments)
                continue
            invoked.add((script, tuple(arguments)))
            # A later positional argument or a `-k` filter selects only some of a test
            # file's tests, and only an unrestricted unittest.main() runs them all.
            if selects_all(arguments) and runs_all_tests(root / script):
                whole.add(script)
    return whole, invoked


def case_classes(path):
    tree = ast.parse(path.read_text(encoding="utf-8"))
    return {node.name for node in tree.body if isinstance(node, ast.ClassDef) and any(
        (base.attr if isinstance(base, ast.Attribute) else getattr(base, "id", None)) == "TestCase"
        for base in node.bases)}


def imported(path, module):
    tree = ast.parse(path.read_text(encoding="utf-8"))
    return {alias.name for node in tree.body if isinstance(node, ast.ImportFrom) and node.module == module
            for alias in node.names}


def repository_environment(root):
    """Keep temporary repositories separate from configured source metadata."""
    environment = dict(os.environ)
    if root.resolve() != atdd.ROOT.resolve():
        environment.pop("GIT_DIR", None)
        environment.pop("GIT_WORK_TREE", None)
    return environment


def repository_tests(root):
    """Every test_*.py git tracks or would track: the index plus untracked files it does not ignore."""
    listed = subprocess.run(["git", "--no-optional-locks", "ls-files", "--cached", "--others", "--exclude-standard",
                             "-z"], cwd=root, env=repository_environment(root), check=True, capture_output=True).stdout.decode().split("\0")
    return sorted({name for name in listed
                   if Path(name).name.startswith("test_") and name.endswith(".py") and (root / name).is_file()})


def registry_problems(root, commands, inside=RUN_INSIDE, not_run=NOT_RUN, workflows=None):
    """Why a test file may silently not run; an empty list means none can.
    `workflows`, when given, are the workflow command lines."""
    tests = repository_tests(root)
    whole, invoked = runs_of(root, commands)
    problems = [f"{name}: listed, but there is no such test file"
                for name in sorted((set(inside) | set(not_run)) - set(tests))]
    problems += [f"{name}: listed both as run inside a host and as not run" for name in sorted(set(inside) & set(not_run))]
    if workflows is not None and ATDD_RUN_ALL not in workflows:
        problems.append(f"no workflow runs `{shlex.join(ATDD_RUN_ALL)}`, so no scenario command is a CI run")
    for name in tests:
        if name in whole:
            if name in inside or name in not_run:
                problems.append(f"{name}: runs whole in a scenario or workflow; remove its registry entry")
        elif name in inside:
            host, kind, prefix, _ = inside[name]
            if kind == "runs":
                listed = (any(script == host and arguments[:len(prefix)] == prefix for script, arguments in invoked)
                          and Path(name).name in (root / host).read_text(encoding="utf-8"))
            else:
                cases = case_classes(root / name)
                listed = host in whole and bool(cases) and cases <= imported(root / host, Path(name).stem)
            if not listed:
                problems.append(f"{name}: {host} does not {kind.removesuffix('s')} it as listed")
        elif name not in not_run:
            if any(script == name and selects_all(arguments) for script, arguments in invoked):
                problems.append(f"{name}: a command runs it directly, but its `__main__` block does not call an "
                                "unrestricted unittest.main()")
            else:
                problems.append(f"{name}: no ATDD scenario or workflow runs it; wire it, or list it in NOT_RUN "
                                "with a reviewed reason")
    return problems


PLANTED_TEST = ("import unittest\n\n\nclass Cases(unittest.TestCase):\n    def test_case(self):\n        pass\n\n\n"
                "if __name__ == '__main__':\n    unittest.main()\n")
RUNS_EVERY_SCENARIO = "jobs:\n  acceptance:\n    steps:\n      - run: python3 tools/atdd.py run --all\n"


def plant(root, files):
    for name, text in files.items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text(text)


# Planted gaps, one per reviewed hole, each in a fresh git work tree: the files a
# case writes, its commands and workflows, the problems the registry must report,
# and the files no problem may name.
def planted_disabled_matrix_rows(root):
    """A commented-out matrix row and an excluded one are not runs."""
    plant(root, {f"tools/test_{name}.py": PLANTED_TEST for name in ("alpha", "beta", "gamma")})
    workflow = textwrap.dedent("""\
        jobs:
          check:
            strategy:
              matrix:
                include:
                  - {gate: one, script: alpha.py}  # the only row that runs
                  # - {gate: two, script: beta.py}
                  - {gate: three, script: gamma.py}
                exclude:
                  - {gate: three}
            env:
              SCRIPT: ${{ matrix.script }}
            steps:
              - run: python3 "tools/test_${SCRIPT}"
        """)
    return {"commands": [], "workflows": [workflow, RUNS_EVERY_SCENARIO], "inside": {}, "not_run": {},
            "refused": ["tools/test_beta.py: no ATDD scenario", "tools/test_gamma.py: no ATDD scenario"],
            "kept": ["tools/test_alpha.py"]}


def planted_host_without_its_arguments(root):
    """A host run without the entry's leading arguments does not run the file."""
    plant(root, {"tools/test_beta.py": PLANTED_TEST, "tools/test_delta.py": PLANTED_TEST,
                 "tools/host.py": "SUITES = {'self-test': 'test_beta.py', 'check': 'test_delta.py'}\n"})
    return {"commands": [["python3", "tools/host.py", "check", "--all"]], "workflows": [RUNS_EVERY_SCENARIO],
            "inside": {"tools/test_beta.py": ("tools/host.py", "runs", ("self-test",), ""),
                       "tools/test_delta.py": ("tools/host.py", "runs", ("check",), "")},
            "not_run": {}, "refused": ["tools/test_beta.py: tools/host.py does not run it as listed"],
            "kept": ["tools/test_delta.py"]}


def planted_k_filters(root):
    """A `-k` filter, attached, grouped or given to discover, runs only part of a file."""
    plant(root, {**{f"tools/test_{name}.py": PLANTED_TEST for name in ("alpha", "beta", "gamma")},
                 "tools/test_data/apps/test_delta.py": PLANTED_TEST})
    return {"commands": [["python3", "tools/test_alpha.py", "-kfast"],
                         ["python3", "tools/test_beta.py", "-v", "-bkfast"],
                         ["python3", "-m", "unittest", "discover", "-s", "tools/test_data/apps", "-p", "test_*.py",
                          "-k", "fast"],
                         ["python3", "tools/test_gamma.py", "-v"]],
            "workflows": [RUNS_EVERY_SCENARIO], "inside": {}, "not_run": {},
            "refused": ["tools/test_alpha.py: no ATDD scenario", "tools/test_beta.py: no ATDD scenario",
                        "tools/test_data/apps/test_delta.py: no ATDD scenario"],
            "kept": ["tools/test_gamma.py"]}


def planted_restricted_mains(root):
    """A file run directly runs all its tests only through an unrestricted unittest.main()."""
    cases = PLANTED_TEST.split("\n\n\nif __name__", 1)[0] + "\n"
    mains = {"alpha": "", "beta": "unittest.main(defaultTest='Cases')", "gamma": "unittest.main(argv=['x', 'Cases'])",
             "epsilon": "unittest.main(exit=False)"}
    plant(root, {f"tools/test_{name}.py": cases + (f"\n\nif __name__ == '__main__':\n    {main}\n" if main else "")
                 for name, main in mains.items()})
    plant(root, {"tools/test_delta.py": PLANTED_TEST})
    return {"commands": [["python3", f"tools/test_{name}.py"] for name in [*mains, "delta"]],
            "workflows": [RUNS_EVERY_SCENARIO], "inside": {}, "not_run": {},
            "refused": [f"tools/test_{name}.py: a command runs it directly, but its `__main__` block"
                        for name in mains],
            "kept": ["tools/test_delta.py"]}


def planted_no_full_scenario_run(root):
    """Scenario commands are CI runs only while a workflow runs every scenario."""
    plant(root, {"tools/test_alpha.py": PLANTED_TEST})
    workflow = textwrap.dedent("""\
        jobs:
          acceptance:
            steps:
              - run: python3 tools/atdd.py self-test
              - run: python3 tools/atdd.py run --scenario smoke
        """)
    return {"commands": [["python3", "tools/test_alpha.py"]], "workflows": [workflow], "inside": {}, "not_run": {},
            "refused": ["no workflow runs `python3 tools/atdd.py run --all`"], "kept": ["tools/test_alpha.py"]}


def planted_tests_outside_tools(root):
    """Every test file git would track is in scope, not only those under tools/; ignored ones are not."""
    plant(root, {"tools/test_alpha.py": PLANTED_TEST, "integrations/demo/test_orphan.py": PLANTED_TEST,
                 "site/tests/test_page.py": PLANTED_TEST, ".gitignore": "generated/\n",
                 "generated/test_output.py": PLANTED_TEST})
    return {"commands": [["python3", "tools/test_alpha.py"]], "workflows": [RUNS_EVERY_SCENARIO], "inside": {},
            "not_run": {}, "refused": ["integrations/demo/test_orphan.py: no ATDD scenario",
                                       "site/tests/test_page.py: no ATDD scenario"],
            "kept": ["tools/test_alpha.py", "generated/test_output.py"]}


PLANTED = (planted_disabled_matrix_rows, planted_host_without_its_arguments, planted_k_filters,
           planted_restricted_mains, planted_no_full_scenario_run, planted_tests_outside_tools)


def planted_problems(root, case):
    """The registry's report for one planted case."""
    lines = [line for text in case["workflows"] for line in workflow_commands(text)]
    return "\n".join(registry_problems(root, [*case["commands"], *lines], case["inside"], case["not_run"],
                                       workflows=lines))


class TestFileRegistryTests(unittest.TestCase):
    def test_every_tool_test_runs_in_a_scenario_or_workflow(self):
        commands, workflows = every_command(atdd.ROOT), workflow_lines(atdd.ROOT)
        self.assertEqual(registry_problems(atdd.ROOT, commands, workflows=workflows), [])
        whole, _ = runs_of(atdd.ROOT, commands)
        # One run of each kind: an ATDD argv, a workflow discover, and a matrix-expanded verus.yml step.
        self.assertTrue({"tools/test_check_core_app.py", "tools/test_evaluator_identity.py",
                         "tools/test_check_account_graph_v2.py"} <= whole)

    def test_the_test_registry_refuses_planted_gaps(self):
        workflow = textwrap.dedent("""\
            on:
              pull_request:
                paths: ["tools/test_beta.py"]
            jobs:
              check:
                strategy:
                  matrix:
                    include:
                      - {gate: one, script: alpha.py}
                env:
                  SCRIPT: ${{ matrix.script }}
                steps:
                  - run: |
                      python3 -B "$GITHUB_WORKSPACE/tools/host.py" --mode x \\
                        --flag
                    env:
                      UNRELATED: python3 tools/test_beta.py
                  - run: python3 "tools/test_${SCRIPT}"
            """)
        main = "\nif __name__ == '__main__':\n    unittest.main()\n"
        with tempfile.TemporaryDirectory(prefix="zeno-fcis-test-registry-") as raw:
            root = Path(raw)
            subprocess.run(["git", "init", "-q"], cwd=root, env=repository_environment(root), check=True)
            for name in ("tools/test_alpha.py", "tools/test_beta.py", "tools/test_gamma.py",
                         "tools/test_data/apps/test_delta.py"):
                (root / name).parent.mkdir(parents=True, exist_ok=True)
                (root / name).write_text("import unittest\nclass Cases(unittest.TestCase):\n    pass\n" + main)
            (root / "tools/host.py").write_text("SUITE = 'test_beta.py'\n")
            (root / "tools/test_gamma.py").write_text("import unittest\nfrom test_alpha import Cases\n" + main)
            inside = {"tools/test_beta.py": ("tools/host.py", "runs", ("--mode", "x"), "")}
            host_run, alpha_run = workflow_commands(workflow)
            discover = ["python3", "-m", "unittest", "discover", "-s", "tools/test_data/apps", "-p", "test_*.py"]
            gamma_run = ["python3", "tools/test_gamma.py"]
            commands = [host_run, alpha_run, discover, gamma_run]
            self.assertEqual(registry_problems(root, commands, inside, {}), [])

            def problems(commands=commands, inside=inside, not_run=None):
                return "\n".join(registry_problems(root, commands, inside, not_run or {}))

            # A path filter or an environment value is not a run, so without the
            # matrix step the file it expands to is reported.
            self.assertIn("tools/test_alpha.py: no ATDD scenario or workflow runs it",
                          problems([host_run, discover, gamma_run]))
            self.assertIn("tools/test_beta.py: tools/host.py does not run it", problems([alpha_run, discover, gamma_run]))
            # A filter after the file runs only part of it.
            self.assertIn("tools/test_gamma.py: no ATDD",
                          problems([host_run, alpha_run, discover, [*gamma_run, "Cases"]]))
            self.assertIn("tools/test_data/apps/test_delta.py: no ATDD", problems([host_run, alpha_run, gamma_run]))
            # Entries stay exact: stale and unknown entries are reported.
            self.assertIn("tools/test_gamma.py: runs whole", problems(not_run={"tools/test_gamma.py": "stale"}))
            self.assertIn("tools/test_missing.py: listed, but there is no such test file",
                          problems(not_run={"tools/test_missing.py": "gone"}))
            # Run inside a host only while the host still runs or imports it.
            imports = {**inside, "tools/test_alpha.py": ("tools/test_gamma.py", "imports", (), "Cases")}
            self.assertEqual(problems([host_run, discover, gamma_run], imports), "")
            (root / "tools/host.py").write_text("SUITE = 'other.py'\n")
            self.assertIn("tools/test_beta.py: tools/host.py does not run it", problems())
            (root / "tools/test_gamma.py").write_text("import unittest\nfrom test_alpha import helper\n" + main)
            self.assertIn("tools/test_alpha.py: tools/test_gamma.py does not import it",
                          problems([host_run, discover, gamma_run], imports))

    def test_the_test_registry_refuses_each_reviewed_gap(self):
        for planted in PLANTED:
            with self.subTest(planted.__name__), \
                    tempfile.TemporaryDirectory(prefix="zeno-fcis-test-registry-") as raw:
                root = Path(raw)
                subprocess.run(["git", "init", "-q"], cwd=root, env=repository_environment(root), check=True)
                case = planted(root)
                problems = planted_problems(root, case)
                for refused in case["refused"]:
                    self.assertIn(refused, problems)
                for kept in case["kept"]:
                    self.assertNotIn(kept, problems)
                # Wiring the reported gap the honest way leaves nothing to report.
                if planted is planted_no_full_scenario_run:
                    case["workflows"].append(RUNS_EVERY_SCENARIO)
                    self.assertEqual(planted_problems(root, case), "")

    def test_the_matrix_reader_refuses_shapes_it_does_not_read(self):
        def workflow(matrix):
            return ("jobs:\n  check:\n    strategy:\n      matrix:\n" + textwrap.indent(matrix, " " * 8)
                    + "    env:\n      SCRIPT: ${{ matrix.script }}\n    steps:\n"
                    "      - run: python3 \"tools/test_${SCRIPT}\"\n")

        self.assertEqual(workflow_commands(workflow("include:\n  - {gate: one, script: 'a.py'}  # quoted\n")),
                         [["python3", "tools/test_a.py"]])
        for unread in ("include:\n  - gate: one\n    script: a.py\n",       # a block mapping row
                       "script: [a.py, b.py]\n",                            # a matrix variable
                       'include: [{"gate": "one", "script": "a.py"}]\n',   # a flow sequence
                       "include:\n  - {gate: one, script: {nested: a.py}}\n",
                       "include:\n  - {gate: one, script: a.py, script: b.py}\n"):
            with self.subTest(unread):
                with self.assertRaises(ValueError):
                    workflow_commands(workflow(unread))
        two = workflow("include:\n  - {script: a.py}\n").replace("jobs:\n", "jobs:\n  other:\n    strategy:\n"
                                                                 "      matrix:\n        include: []\n", 1)
        with self.assertRaises(ValueError):
            workflow_commands(two)
        # The matrix is read only when a bound name is used, so other shapes elsewhere stay unread.
        self.assertEqual(workflow_commands("jobs:\n  check:\n    strategy:\n      matrix:\n        include: [\n"
                                           "          {\"group\": \"one\"}]\n    steps:\n      - run: python3 x.py\n"),
                         [["python3", "x.py"]])


STATE = {"commit": "c" * 40, "tree": "t" * 40, "dirty": False, "changes_sha256": hashlib.sha256(b"").hexdigest()}
PLANTED_TOOL = "ZENO_ATDD_TEST_PLANTED_TOOL"
FIXED = "ZENO_ATDD_TEST_FAILURE_FIXED"


def planted_scenarios(marker):
    """A passing, a failing and a blocked scenario whose commands append their names to `marker`."""
    def mark(name):
        return (sys.executable, "-c", f"import pathlib; pathlib.Path({str(marker)!r}).open('a').write('{name}\\n'); "
                                      f"print('output of {name}')")
    fail = (sys.executable, "-c", f"import os, sys; sys.exit(0 if os.environ.get('{FIXED}') else 3)")
    return {
        "a-pass": atdd.AcceptanceScenario("Planted pass", (mark("a-pass"),)),
        "b-fail": atdd.AcceptanceScenario("Planted failure", (mark("b-fail"), fail, mark("b-after-failure"))),
        "c-blocked": atdd.AcceptanceScenario("Planted block", (mark("c-blocked"),), requires=(
            atdd.HostTool("planted tool", environment=(PLANTED_TOOL,)),)),
    }


@contextlib.contextmanager
def inherited_stdout():
    """Capture what child processes write to file descriptor 1 while the context is open."""
    captured = io.StringIO()
    with tempfile.TemporaryFile() as sink:
        saved = os.dup(1)
        os.dup2(sink.fileno(), 1)
        try:
            yield captured
        finally:
            os.dup2(saved, 1)
            os.close(saved)
            sink.seek(0)
            captured.write(sink.read().decode())


GCC = next(tool.name for tool in atdd.GNU_X86_TOOLS if tool.executable == "/usr/bin/gcc")
# Read from the scenario argv: the scripts below stop, error or skip without these tools.
HOST_TOOL_NEEDS = {
    "tools/test_machine_code_native.py": {tool.name for tool in atdd.GNU_X86_TOOLS},
    "tools/test_machine_code_conformance.py": {tool.name for tool in atdd.GNU_X86_TOOLS},
    "tools/test_machine_code_profile4_conformance.py": {tool.name for tool in atdd.GNU_X86_TOOLS},
    "tools/test_machine_code_verifier.py": {atdd.PYTHON_Z3.name},
    "tools/test_machine_code_profile2_verifier.py": {atdd.PYTHON_Z3.name},
    # These skip, and still exit 0, without the tool, so only the declaration keeps an inventory from passing them.
    "tools/test_machine_code_second_solver.py": {atdd.PINNED_CVC5.name},
    "tools/test_machine_code_u256.py": {atdd.PINNED_CVC5.name, GCC},
    "tools/test_machine_qualification_abi.py": {GCC},
    "tools/check_probity.py": {atdd.NODE_EXACT.name},
    "tools/test_check_lean_proofs.py": {atdd.ELAN.name, *(tool.name for tool in atdd.LEAN_TOOLCHAINS)},
    # The catalogue index and CLI tests and the MCP catalogue tests recheck an x86 kernel natively. Without the pinned
    # cvc5 the minimality test leaves its second-solver confirmation not run, and the suite still exits 0.
    "tools/catalogue_workbench/tests": {atdd.X86_64_LINUX.name, *(tool.name for tool in atdd.GNU_X86_TOOLS),
                                        atdd.PINNED_CVC5.name},
    "test_catalogue_tools.py": {atdd.X86_64_LINUX.name, *(tool.name for tool in atdd.GNU_X86_TOOLS)},
    # `record-checks --verify` compares with a record bound to one Z3 version.
    "tools/catalogue_workbench/cli.py": {atdd.PYTHON_Z3_PINNED.name},
}


def undeclared_host_tools(scenarios, needs=HOST_TOOL_NEEDS):
    """Each (scenario, script, tool) where a scenario runs a listed script without declaring a tool it needs,
    and the listed scripts that some scenario runs."""
    undeclared, run = set(), set()
    for name, scenario in scenarios.items():
        declared = {tool.name for tool in scenario.requires}
        for command in scenario.commands:
            for script in command:
                if script in needs:
                    run.add(script)
                    undeclared.update((name, script, tool) for tool in needs[script] - declared)
    return undeclared, run


# Scripts whose cvc5 tests skip, and still exit 0, without ZENO_FCIS_CVC5. Each shell line of a workflow or action
# that names one, by path or module name, or loads one through `unittest discover`, must be `python3 [options] SCRIPT`
# alone. The step that runs it sets the variable to the installed binary in its own `env:`, and its commands only
# read the variable. That step or an earlier one in the job contains the commands that install cvc5 as
# formal-tools.yml does (its URL, the digest in release/formal-tools-linux-x86_64.sha256 and the version line) and
# sets `working-directory: ${{ runner.temp }}`. Both scripts run that way under -B and -O -B. The text is read without a YAML parser; `if:`, `continue-on-error:` and values written to
# GITHUB_ENV are not interpreted.
CVC5_NEEDING = {script for script, tools in HOST_TOOL_NEEDS.items()
                if atdd.PINNED_CVC5.name in tools and script.endswith(".py")}
# Test directories whose cvc5 checks skip the same way. The check above reads only `python3 [options] SCRIPT` lines,
# so no workflow may run them: a shell line that names one, or loads a test from one through `unittest discover`, is
# refused. A line that reaches one through a changed working directory is not read.
CVC5_NEEDING_DIRECTORIES = {directory for directory, tools in HOST_TOOL_NEEDS.items()
                            if atdd.PINNED_CVC5.name in tools and not directory.endswith(".py")}
CVC5_BINARY = "${{ runner.temp }}/cvc5/cvc5-Linux-x86_64-static/bin/cvc5"
CVC5_INSTALL = (
    "working-directory: ${{ runner.temp }}",
    'curl --fail --location --silent --show-error "$CVC5_URL" --output cvc5-Linux-x86_64-static.zip',
    'sha256sum --check --ignore-missing "$GITHUB_WORKSPACE/release/formal-tools-linux-x86_64.sha256"',
    "unzip -q cvc5-Linux-x86_64-static.zip -d cvc5",
    'cvc5/cvc5-Linux-x86_64-static/bin/cvc5 --version | grep -F "1.3.3"',
)
CVC5_READS = {"$ZENO_FCIS_CVC5", "${ZENO_FCIS_CVC5}"}
CVC5_UNREAD = "not `python3 [options] SCRIPT` alone on its line, the only form this check reads"
CVC5_UNSET = ("the step's env does not set ZENO_FCIS_CVC5 to the pinned cvc5, or its commands change that variable, "
              "so its cvc5 tests can skip")
CVC5_UNINSTALLED = "no step of the job up to this one contains the pinned cvc5 installation in ${{ runner.temp }}"
CVC5_OUTSIDE = "a shell line that names a cvc5 test is outside the job steps this check reads"


def job_steps(text):
    """{job: [step text, ...]} of a two-space-indented workflow, split by indentation without a YAML parser."""
    jobs, section, job, in_steps, item = {}, None, None, False, None
    for line in map(uncommented, text.splitlines()):
        depth = len(line) - len(line.lstrip())
        if not line.strip():
            continue
        if depth == 0:
            section, job, in_steps, item = line, None, False, None
        elif section == "jobs:" and depth == 2:
            job, in_steps, item = line.strip().removesuffix(":"), False, None
            jobs[job] = []
        elif job and depth == 4 and not line.lstrip().startswith("- "):
            in_steps, item = line.strip() == "steps:", None
        elif in_steps and line.lstrip().startswith("- ") and (item is None or depth <= item):
            item = depth
            jobs[job].append(line)
        elif in_steps and item is not None and depth > item:
            jobs[job][-1] += "\n" + line
    return jobs


def step_env(step):
    """A step's own `env:` mapping."""
    lines, mapping = step.splitlines(), {}
    for index in [index for index, line in enumerate(lines) if re.fullmatch(r"\s+env:", line)][:1]:
        depth = len(lines[index]) - len(lines[index].lstrip())
        for line in lines[index + 1:]:
            if len(line) - len(line.lstrip()) <= depth:
                break
            key, _, value = line.strip().partition(":")
            mapping[key] = value.strip().strip("'\"")
    return mapping


def cvc5_scripts(tokens):
    """The scripts in CVC5_NEEDING that one shell line names, by path or module name, or loads through
    `python3 -m unittest discover`."""
    named = {script for script in CVC5_NEEDING
             if any(re.search(rf"\b{Path(script).stem}\b", token) for token in tokens)}
    return named | {script for name, arguments in python_runs(tokens) if name == "discover"
                    for script in discovered(atdd.ROOT, arguments) & CVC5_NEEDING}


def changes_cvc5(step):
    """Whether a step's commands name ZENO_FCIS_CVC5 other than to read it: an assignment, `unset`, `env -u` ..."""
    return any("ZENO_FCIS_CVC5" in token and token not in CVC5_READS
               for command in workflow_commands(step) for token in command)


def cvc5_workflow_problems(text, pinned_url, digests):
    """Why a step of a workflow would skip a script in CVC5_NEEDING or run it on another cvc5 than the pinned one."""
    archive = pinned_url.rsplit("/", 1)[1]
    problems = [] if re.search(rf"^[0-9a-f]{{64}}  {re.escape(archive)}$", digests, re.M) else [
        f"no recorded digest for {archive}"]
    if re.findall(r"^\s*CVC5_URL:\s*(\S+)\s*$", text, re.M) != [pinned_url]:
        problems.append(f"CVC5_URL is not the one formal-tools.yml pins ({pinned_url})")
    covered, read = set(), []
    for job, steps in job_steps(text).items():
        installed = False
        for step in steps:
            installed = installed or all(line in step for line in CVC5_INSTALL)
            for tokens in workflow_commands(step):
                scripts = cvc5_scripts(tokens)
                if not scripts:
                    continue
                read.append(tokens)
                line = f"{job}: {shlex.join(tokens)}"
                if (len(scripts) > 1 or tokens[:1] != ["python3"] or tokens[-1] not in scripts
                        or python_runs(tokens) != [(tokens[-1], [])]):
                    problems.append(f"{line}: {CVC5_UNREAD}")
                elif step_env(step).get("ZENO_FCIS_CVC5") != CVC5_BINARY or changes_cvc5(step):
                    problems.append(f"{line}: {CVC5_UNSET}")
                elif not installed:
                    problems.append(f"{line}: {CVC5_UNINSTALLED}")
                else:
                    covered.add((" ".join(tokens[1:-1]), tokens[-1]))
    if read != [tokens for tokens in workflow_commands(text) if cvc5_scripts(tokens)]:
        problems.append(CVC5_OUTSIDE)
    problems += [f"no step runs `python3 {options} {script}` with the pinned cvc5"
                 for script in sorted(CVC5_NEEDING) for options in ("-B", "-O -B") if (options, script) not in covered]
    return problems


def cvc5_directory_runs(text):
    """The shell lines of a workflow that name a directory in CVC5_NEEDING_DIRECTORIES or load a test from one."""
    return [shlex.join(tokens) for tokens in workflow_commands(text)
            if any(directory in token for directory in CVC5_NEEDING_DIRECTORIES for token in tokens)
            or any(str(Path(script).parent) in CVC5_NEEDING_DIRECTORIES for name, arguments in python_runs(tokens)
                   if name == "discover" for script in discovered(atdd.ROOT, arguments))]


class PinnedCvc5WorkflowTests(unittest.TestCase):
    """The machine-code workflow runs the second-solver and 256-bit tests on the pinned cvc5 instead of skipping."""

    def setUp(self):
        workflows = atdd.ROOT / ".github/workflows"
        self.text = (workflows / "machine-code.yml").read_text(encoding="utf-8")
        [self.url] = re.findall(r"^\s*CVC5_URL:\s*(\S+)\s*$",
                                (workflows / "formal-tools.yml").read_text(encoding="utf-8"), re.M)
        self.digests = (atdd.ROOT / "release/formal-tools-linux-x86_64.sha256").read_text(encoding="utf-8")

    def test_every_workflow_runs_the_cvc5_tests_on_the_pin(self):
        self.assertEqual(CVC5_NEEDING, {"tools/test_machine_code_second_solver.py", "tools/test_machine_code_u256.py"})
        running, github = set(), atdd.ROOT / ".github"
        for path in sorted([*(github / "workflows").glob("*.yml"), *(github / "actions").glob("*/action.yml")]):
            text = path.read_text(encoding="utf-8")
            if any(cvc5_scripts(tokens) for tokens in workflow_commands(text)):
                running.add(path.name)
                with self.subTest(workflow=path.name):
                    self.assertEqual(cvc5_workflow_problems(text, self.url, self.digests), [])
        self.assertIn("machine-code.yml", running)

    def test_no_workflow_runs_a_cvc5_test_directory(self):
        self.assertEqual(CVC5_NEEDING_DIRECTORIES, {"tools/catalogue_workbench/tests"})
        github = atdd.ROOT / ".github"
        for path in sorted([*(github / "workflows").glob("*.yml"), *(github / "actions").glob("*/action.yml")]):
            with self.subTest(workflow=path.name):
                self.assertEqual(cvc5_directory_runs(path.read_text(encoding="utf-8")), [])
        planted = ("jobs:\n  catalogue:\n    steps:\n"
                   "      - run: python3 -B -m unittest discover -s tools/catalogue_workbench/tests -t tools/catalogue_workbench\n"
                   "      - run: cd tools/catalogue_workbench && python3 -B -m unittest discover -s tests\n"
                   "      - run: python3 -B tools/catalogue_workbench/tests/test_minimality.py\n")
        self.assertEqual(len(cvc5_directory_runs(planted)), 2, "the line with a changed directory is not read")

    def test_acceptance_runs_the_cvc5_tests_under_both_modes(self):
        commands = set(REGISTERED_SCENARIOS["machine-code-synthesis"].commands)
        for script in sorted(CVC5_NEEDING):
            self.assertLessEqual({("python3", "-B", script), ("python3", "-O", "-B", script)}, commands, script)

    def test_planted_workflows_are_refused(self):
        """Without the variable (the 2.7.0 workflow), with the variable cleared, run another way, without the digest
        check, installed elsewhere, on another release or in one mode."""
        second, u256 = sorted(CVC5_NEEDING)

        def runs(reason, scripts=(second, u256)):
            return {f"registered-isa-kernels: python3 {options} {script}: {reason}"
                    for script in scripts for options in ("-B", "-O -B")}

        def uncovered(scripts=(second, u256), modes=("-B", "-O -B")):
            return {f"no step runs `python3 {options} {script}` with the pinned cvc5"
                    for script in scripts for options in modes}

        def without(text, fragment):
            return "\n".join(line for line in text.splitlines() if fragment not in line) + "\n"

        def around(first, last):
            """The workflow with shell lines placed before and after `python3 -B SECOND` in its step."""
            run = f"          python3 -B {second}\n"
            self.assertEqual(self.text.count(run), 1)
            return self.text.replace(run, "".join(f"          {line}\n" for line in (*first, run.strip(), *last)))

        def job(*lines):
            """The workflow with another job whose one step runs `lines`."""
            return self.text + "\n  other:\n    runs-on: ubuntu-24.04\n    steps:\n      - run: |\n" + "".join(
                f"          {line}\n" for line in lines)

        def unread(owner, *tokens):
            return {f"{owner}: {shlex.join(tokens)}: {CVC5_UNREAD}"}
        archive = self.url.rsplit("/", 1)[1]
        venv = "$RUNNER_TEMP/machine-code-venv/bin/python3"
        cases = (
            ("variable unset", without(self.text, "ZENO_FCIS_CVC5:"), self.digests, runs(CVC5_UNSET) | uncovered()),
            ("variable unset in the script", around(["unset ZENO_FCIS_CVC5"], []), self.digests,
             runs(CVC5_UNSET, (second,)) | uncovered((second,))),
            ("variable emptied for one run", around([], [f"ZENO_FCIS_CVC5= python3 -B {second}"]), self.digests,
             unread("registered-isa-kernels", "ZENO_FCIS_CVC5=", "python3", "-B", second)
             | runs(CVC5_UNSET, (second,)) | uncovered((second,))),
            ("variable removed by env", around([], [f"env -u ZENO_FCIS_CVC5 python3 -B {second}"]), self.digests,
             unread("registered-isa-kernels", "env", "-u", "ZENO_FCIS_CVC5", "python3", "-B", second)
             | runs(CVC5_UNSET, (second,)) | uncovered((second,))),
            ("another interpreter name", around([], [f"python -B {second}"]), self.digests,
             unread("registered-isa-kernels", "python", "-B", second)),
            ("interpreter path in a job without cvc5", job(f'"{venv}" -B {u256}'), self.digests,
             unread("other", venv, "-B", u256)),
            ("module run", job("python3 -B -m unittest tools.test_machine_code_second_solver"), self.digests,
             unread("other", "python3", "-B", "-m", "unittest", "tools.test_machine_code_second_solver")),
            ("discovered", job("python3 -B -m unittest discover -s tools -p 'test_machine_code_*.py'"), self.digests,
             unread("other", "python3", "-B", "-m", "unittest", "discover", "-s", "tools", "-p",
                    "test_machine_code_*.py")),
            ("run outside the job steps",
             self.text + f"\nnot-jobs:\n  other:\n    steps:\n      - run: python3 -B {u256}\n", self.digests,
             {CVC5_OUTSIDE}),
            ("digest unchecked", without(self.text, "sha256sum --check"), self.digests,
             runs(CVC5_UNINSTALLED) | uncovered()),
            ("installed outside the runner's temporary directory",
             without(self.text, "working-directory: ${{ runner.temp }}"), self.digests,
             runs(CVC5_UNINSTALLED) | uncovered()),
            ("other release", self.text.replace("cvc5-1.3.3/", "cvc5-1.3.2/"), self.digests,
             {f"CVC5_URL is not the one formal-tools.yml pins ({self.url})"}),
            ("-B only", without(self.text, f"python3 -O -B {second}"), self.digests, uncovered((second,), ("-O -B",))),
            ("no recorded digest", self.text, without(self.digests, archive), {f"no recorded digest for {archive}"}),
        )
        for name, text, digests, expected in cases:
            with self.subTest(name):
                self.assertNotEqual((text, digests), (self.text, self.digests), "the plant changed nothing")
                self.assertEqual(set(cvc5_workflow_problems(text, self.url, digests)), expected)


class InventoryRunnerTests(unittest.TestCase):
    """`run --keep-going`, `--shard` and `--resume` over planted scenarios; no real scenario runs."""

    def setUp(self):
        directory = tempfile.TemporaryDirectory(prefix="zeno-atdd-inventory-")
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.marker = self.root / "executed.txt"
        self.state = dict(STATE)
        environment = {key: value for key, value in os.environ.items() if key not in (PLANTED_TOOL, FIXED)}
        for patch in (mock.patch.object(atdd, "SCENARIOS", planted_scenarios(self.marker)),
                      mock.patch.object(atdd, "run_preflight"),
                      mock.patch.object(atdd, "source_state", side_effect=lambda: dict(self.state)),
                      mock.patch.dict(os.environ, environment, clear=True)):
            patch.start()
            self.addCleanup(patch.stop)

    def executed(self):
        return self.marker.read_text().split() if self.marker.exists() else []

    def inventory(self, **given):
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            code = atdd.run_inventory(run_arguments(**{"keep_going": True, **given}))
        return code, output.getvalue()

    def receipt(self, run_dir, scenario):
        return json.loads((run_dir / "receipts" / f"{scenario}.json").read_text())

    def test_keep_going_records_a_complete_pass_fail_blocked_inventory(self):
        run_dir = self.root / "run"
        code, output = self.inventory(all=True, run_dir=run_dir)
        self.assertEqual(code, 1, output)
        self.assertNotIn("complete PASS", output)
        self.assertIn("atdd: inventory 1 pass, 1 fail, 1 blocked, 0 missing of 3 scenarios", output)
        # The failure ends its own scenario only; the blocked scenario runs nothing.
        self.assertEqual(self.executed(), ["a-pass", "b-fail"])
        summary = json.loads((run_dir / "summary.json").read_text())
        self.assertEqual([(row["scenario"], row["status"]) for row in summary["scenarios"]],
                         [("a-pass", "pass"), ("b-fail", "fail"), ("c-blocked", "blocked")])
        self.assertEqual(summary["counts"], {"pass": 1, "fail": 1, "blocked": 1, "missing": 0})
        self.assertEqual({key: summary[key] for key in STATE}, STATE)
        for row in summary["scenarios"]:
            receipt_bytes = (run_dir / row["receipt"]).read_bytes()
            self.assertEqual(row["receipt_sha256"], hashlib.sha256(receipt_bytes).hexdigest())
            receipt = json.loads(receipt_bytes)
            self.assertEqual({key: receipt[key] for key in STATE}, STATE)
            self.assertEqual(receipt["log_sha256"], hashlib.sha256((run_dir / receipt["log"]).read_bytes()).hexdigest())
        passed, failed, blocked = (self.receipt(run_dir, name) for name in ("a-pass", "b-fail", "c-blocked"))
        self.assertEqual([command["exit"] for command in passed["commands"]], [0])
        self.assertEqual(passed["commands"][0]["argv"], list(atdd.SCENARIOS["a-pass"].commands[0]))
        self.assertIn("output of a-pass", (run_dir / passed["log"]).read_text())
        self.assertNotIn("output of a-pass", output.splitlines(), "command output goes to the scenario log")
        self.assertEqual([command["exit"] for command in failed["commands"]], [0, 3])
        self.assertRegex(failed["failure"], "exited 3$")
        self.assertEqual((blocked["commands"], blocked["missing"]), ([], [f"planted tool: {PLANTED_TOOL} unset"]))
        self.assertIn(f"atdd: INVENTORY blocked c-blocked: planted tool: {PLANTED_TOOL} unset", output)

    def test_blocked_is_never_a_pass_and_only_a_clean_inventory_is_complete(self):
        with mock.patch.dict(os.environ, {FIXED: "1"}):
            code, output = self.inventory(all=True, run_dir=self.root / "blocked")
        self.assertEqual(code, 2, output)
        self.assertIn("atdd: inventory 2 pass, 0 fail, 1 blocked", output)
        self.assertNotIn("complete PASS", output)
        with mock.patch.dict(os.environ, {FIXED: "1", PLANTED_TOOL: "1"}):
            code, output = self.inventory(all=True, run_dir=self.root / "clean")
        self.assertEqual(code, 0, output)
        self.assertTrue(output.endswith("atdd: complete PASS (3 scenarios)\n"), output)

    def test_zal_dialogue_blocks_before_running_any_command_without_both_packet_files(self):
        scenario_id = "zal-dialogue"
        checkout = self.root / "repo"
        (checkout / "node_modules/@modelcontextprotocol/sdk").mkdir(parents=True)
        setting = "ZENO_FCIS_ZAL_REVIEW_PACKET"
        filenames = ("CONTROL-MANIFEST.json", "REGISTRATION.md")
        os.environ.pop(setting, None)
        atdd.SCENARIOS[scenario_id] = REGISTERED_SCENARIOS[scenario_id]
        with (mock.patch.object(atdd, "ROOT", checkout),
              mock.patch.object(atdd.shutil, "which", return_value="/usr/bin/node"),
              mock.patch.object(atdd, "run_command") as run):
            run_dir = self.root / "missing-default"
            code, output = self.inventory(scenario=scenario_id, run_dir=run_dir)
            self.assertEqual(code, 2, output)
            self.assertIn(f"atdd: BLOCKED {scenario_id}", output)
            self.assertIn(setting, output)
            for name in filenames:
                self.assertIn(str(self.root / "packet" / name), output)
            receipt = self.receipt(run_dir, scenario_id)
            self.assertEqual((receipt["status"], receipt["commands"]), ("blocked", []))

            packet = self.root / "custom"
            packet.mkdir()
            os.environ[setting] = "../custom"
            for present, missing in (filenames, filenames[::-1]):
                with self.subTest(missing=missing):
                    (packet / present).write_text("fixture for prerequisite check")
                    (packet / missing).mkdir()
                    with (mock.patch.object(atdd, "parse_args", return_value=run_arguments(scenario=scenario_id)),
                          mock.patch.object(atdd, "validate_registry"),
                          contextlib.redirect_stdout(io.StringIO()) as stdout):
                        self.assertEqual(atdd.main(), 2, stdout.getvalue())
                    self.assertIn(f"atdd: BLOCKED {scenario_id}", stdout.getvalue())
                    self.assertIn(missing, stdout.getvalue())
                    self.assertNotIn("complete PASS", stdout.getvalue())
                    (packet / missing).rmdir()
                    (packet / present).unlink()
            run.assert_not_called()

            # Presence alone supplies no authority. The registered commands still decide the verdict.
            for name in filenames:
                (packet / name).write_text("fixture for prerequisite check")
            commands = REGISTERED_SCENARIOS[scenario_id].commands
            discovery, = (command for command in commands if "discover" in command)

            def fail_discovery(command, log):
                if command == discovery:
                    raise subprocess.CalledProcessError(1, command)

            run.side_effect = fail_discovery
            run_dir = self.root / "checker-failed"
            code, output = self.inventory(scenario=scenario_id, run_dir=run_dir)
            self.assertEqual(code, 1, output)
            receipt = self.receipt(run_dir, scenario_id)
            self.assertEqual((receipt["status"], receipt["missing"]), ("fail", []))
            self.assertEqual(receipt["commands"][-1]["argv"], list(discovery))

    def test_shards_partition_the_sorted_scenarios_deterministically(self):
        names = [f"s{index:02d}" for index in range(11)]
        for count in range(1, 6):
            shards = [atdd.shard_of(list(reversed(names)), (index, count)) for index in range(1, count + 1)]
            self.assertEqual(sorted(sum(shards, [])), names, count)
            self.assertEqual(sum(len(shard) for shard in shards), len(names))
            self.assertEqual(shards, [atdd.shard_of(names, (index, count)) for index in range(1, count + 1)])
            self.assertLessEqual(max(map(len, shards)) - min(map(len, shards)), 1)
        code, output = self.inventory(all=True, shard=(2, 2), run_dir=self.root / "shard")
        summary = json.loads((self.root / "shard" / "summary.json").read_text())
        self.assertEqual(([row["scenario"] for row in summary["scenarios"]], summary["selection"]["shard"]),
                         (["b-fail"], "2/2"))
        self.assertEqual(self.executed(), ["b-fail"])
        with mock.patch.dict(os.environ, {FIXED: "1"}):
            code, output = self.inventory(all=True, shard=(2, 2), run_dir=self.root / "shard-fixed")
        self.assertEqual(code, 0)
        self.assertNotIn("complete PASS", output, "a shard is never a complete pass")

    def test_arguments_refuse_shards_and_directories_that_do_not_apply(self):
        accepted = atdd.parse_args(["run", "--all", "--keep-going", "--shard", "3/4", "--run-dir", "x"])
        self.assertEqual((accepted.shard, accepted.run_dir), ((3, 4), Path("x")))
        self.assertEqual(atdd.parse_args(["run", "--all"]).keep_going, False)
        for argv in (["run", "--all", "--shard", "0/2"], ["run", "--all", "--shard", "3/2"],
                     ["run", "--all", "--shard", "x"], ["run", "--scenario", "minimal-core", "--shard", "1/2"],
                     ["run", "--all", "--run-dir", "x"], ["run", "--resume", "x", "--shard", "1/2"],
                     ["run", "--resume", "x", "--keep-going", "--run-dir", "y"], ["run", "--all", "--resume", "x"]):
            with self.subTest(argv=argv), contextlib.redirect_stderr(io.StringIO()), \
                    self.assertRaises(SystemExit) as refused:
                atdd.parse_args(argv)
            self.assertEqual(refused.exception.code, 2)

    def test_resume_reruns_only_scenarios_without_a_pass_receipt(self):
        run_dir = self.root / "run"
        self.assertEqual(self.inventory(all=True, run_dir=run_dir)[0], 1)
        self.marker.unlink()
        with mock.patch.dict(os.environ, {PLANTED_TOOL: "1", FIXED: "1"}):
            code, output = self.inventory(resume=run_dir, keep_going=False)
        self.assertEqual(code, 0, output)
        self.assertIn("atdd: KEEP a-pass (passed earlier in this run)", output)
        self.assertEqual(self.executed(), ["b-fail", "b-after-failure", "c-blocked"])
        self.assertIn("atdd: complete PASS (3 scenarios)", output)
        summary = json.loads((run_dir / "summary.json").read_text())
        self.assertEqual([(row["status"], row["earlier_attempts"]) for row in summary["scenarios"]],
                         [("pass", 0), ("pass", 1), ("pass", 1)])
        self.assertEqual(json.loads((run_dir / "receipts" / "b-fail.attempt1.json").read_text())["status"], "fail")
        self.assertTrue((run_dir / "logs" / "c-blocked.attempt1.log").is_file())
        self.assertEqual(len(json.loads((run_dir / "run.json").read_text())["resumed"]), 1)

    def test_resume_refuses_another_commit_a_tracked_change_or_a_foreign_directory(self):
        run_dir = self.root / "run"
        self.inventory(all=True, run_dir=run_dir)
        atdd.run_preflight.reset_mock()
        for change in ({"commit": "d" * 40, "tree": "e" * 40},
                       {"dirty": True, "changes_sha256": hashlib.sha256(b" M tools/atdd.py").hexdigest()}):
            self.state = {**STATE, **change}
            with self.subTest(change=sorted(change)), \
                    self.assertRaisesRegex(atdd.AcceptanceError, "resume refused"):
                self.inventory(resume=run_dir)
        self.state = dict(STATE)
        with self.assertRaisesRegex(atdd.AcceptanceError, "no zeno-fcis/atdd-run/1 run.json"):
            self.inventory(resume=self.root)
        with self.assertRaisesRegex(atdd.AcceptanceError, "absent or an empty directory"):
            self.inventory(all=True, run_dir=run_dir)
        atdd.run_preflight.assert_not_called()

    def test_a_failed_preflight_writes_no_run_directory(self):
        atdd.run_preflight.side_effect = subprocess.CalledProcessError(1, ("python3", "tools/test_atdd_registry.py"))
        with self.assertRaises(subprocess.CalledProcessError):
            self.inventory(all=True, run_dir=self.root / "run")
        self.assertFalse((self.root / "run").exists())
        self.assertEqual(self.executed(), [])

    def test_a_tracked_change_during_the_run_stops_it(self):
        def change():
            self.state = {**STATE, "dirty": True, "changes_sha256": "0" * 64}
        with mock.patch.object(atdd, "record_scenario", side_effect=lambda *args: change()), \
                self.assertRaisesRegex(atdd.AcceptanceError, "a-pass changed the tracked checkout"):
            self.inventory(all=True, run_dir=self.root / "run")
        self.assertFalse((self.root / "run" / "summary.json").exists())

    def test_runs_without_the_new_flags_keep_first_failure_stops(self):
        with mock.patch.object(atdd, "validate_registry"), \
                mock.patch.object(atdd, "parse_args", return_value=run_arguments(all=True)), \
                mock.patch.object(atdd, "missing_tool") as checked, \
                contextlib.redirect_stdout(io.StringIO()) as output, contextlib.redirect_stderr(io.StringIO()), \
                inherited_stdout() as commands:
            self.assertEqual(atdd.main(), 1)
        self.assertEqual(self.executed(), ["a-pass", "b-fail"])
        self.assertNotIn("complete PASS", output.getvalue())
        self.assertEqual(commands.getvalue().split("\n")[:2], ["output of a-pass", "output of b-fail"],
                         "ordinary runs leave command output on the console")
        checked.assert_not_called()
        with mock.patch.dict(os.environ, {FIXED: "1"}), mock.patch.object(atdd, "validate_registry"), \
                mock.patch.object(atdd, "parse_args", return_value=run_arguments(all=True)), \
                contextlib.redirect_stdout(io.StringIO()) as output, inherited_stdout():
            self.assertEqual(atdd.main(), 0)
        # Ordinary runs check no prerequisite: the planted block runs, as before.
        self.assertIn("c-blocked", self.executed())
        self.assertTrue(output.getvalue().endswith("atdd: complete PASS (3 scenarios)\n"))

    def test_scenarios_declare_the_host_tools_their_commands_resolve(self):
        """Every scenario that runs a script in HOST_TOOL_NEEDS declares the tools listed for it."""
        undeclared, checked = undeclared_host_tools(REGISTERED_SCENARIOS)
        self.assertEqual(undeclared, set())
        for name, scenario in REGISTERED_SCENARIOS.items():
            declared = {tool.name for tool in scenario.requires}
            whole_cli_crate = any(
                command[:1] == ("cargo",) and "test" in command and "zeno-fcis-cli" in command
                and not any(part in ("--test", "--bin", "--lib") or part.startswith(("rc3_cli_", "cli_"))
                            for part in command)
                for command in scenario.commands)
            if whole_cli_crate:
                with self.subTest(scenario=name, tool="systemd"):
                    self.assertIn(atdd.SYSTEMD_USER_MANAGER.name, declared,
                                  "the whole CLI test crate runs the physical systemd stage test")
        # Every listed script is run by some registered scenario, so no entry passes vacuously.
        self.assertEqual(checked, set(HOST_TOOL_NEEDS))

    def test_planted_scenario_without_the_pinned_cvc5_is_refused(self):
        """The 2.7.0 declaration: on a host without cvc5 the second-solver tests skipped and the scenario passed."""
        registered = REGISTERED_SCENARIOS["machine-code-synthesis"]
        planted = {"machine-code-synthesis": atdd.AcceptanceScenario(
            registered.title, registered.commands, requires=(*atdd.GNU_X86_TOOLS, atdd.PYTHON_Z3))}
        skipping = ("tools/test_machine_code_second_solver.py", "tools/test_machine_code_u256.py")
        self.assertEqual(undeclared_host_tools(planted)[0],
                         {("machine-code-synthesis", script, atdd.PINNED_CVC5.name) for script in skipping})
        # The 2.8 declaration before the fix: without cvc5 the minimality confirmation was not run and the scenario
        # passed.
        registered = REGISTERED_SCENARIOS["catalogue-workbench"]
        planted = {"catalogue-workbench": atdd.AcceptanceScenario(
            registered.title, registered.commands,
            requires=tuple(tool for tool in registered.requires if tool is not atdd.PINNED_CVC5))}
        self.assertEqual(undeclared_host_tools(planted)[0],
                         {("catalogue-workbench", "tools/catalogue_workbench/tests", atdd.PINNED_CVC5.name)})

    def test_planted_absent_or_unpinned_cvc5_blocks_machine_code_synthesis(self):
        """Unless ZENO_FCIS_CVC5 names the cvc5 release second_solver accepts, an inventory blocks the scenario."""
        from machine_code import second_solver
        cvc5 = atdd.PINNED_CVC5

        def fake(path, banner):
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(f"#!/bin/sh\necho '{banner}'\n")
            path.chmod(0o755)
            return path
        pinned = fake(self.root / "cvc5", f"This is cvc5 version {second_solver.VERSION} [git 8ff882e on branch HEAD]")
        other = fake(self.root / "other" / "cvc5", "This is cvc5 version 1.1.2")
        absent = self.root / "absent" / "cvc5"
        with mock.patch.dict(os.environ, {"PATH": str(self.root)}):
            os.environ.pop("ZENO_FCIS_CVC5", None)
            # The pinned release on PATH does not stand in for the variable.
            self.assertEqual(atdd.missing_tool(cvc5), f"{cvc5.name}: ZENO_FCIS_CVC5 unset")
            for named, reason in ((absent, f"{absent} not found"),
                                  (other, f"{other} reports This is cvc5 version 1.1.2")):
                with mock.patch.dict(os.environ, {"ZENO_FCIS_CVC5": str(named)}):
                    self.assertEqual(atdd.missing_tool(cvc5), f"{cvc5.name}: {reason}")
            with mock.patch.dict(os.environ, {"ZENO_FCIS_CVC5": str(pinned)}):
                self.assertIsNone(atdd.missing_tool(cvc5))
            # Under --keep-going the registered declaration blocks the scenario by name and runs none of its commands;
            # only the cvc5 probe is real, so the result does not depend on the other host tools.
            registered = REGISTERED_SCENARIOS["machine-code-synthesis"]
            planted = atdd.AcceptanceScenario(registered.title, ((sys.executable, "-c", "pass"),),
                                              requires=registered.requires)
            probe = atdd.missing_tool
            with mock.patch.object(atdd, "SCENARIOS", {"machine-code-synthesis": planted}), \
                    mock.patch.object(atdd, "missing_tool",
                                      side_effect=lambda tool: probe(tool) if tool is cvc5 else None):
                code, output = self.inventory(all=True, run_dir=self.root / "run")
        self.assertEqual(code, 2, output)
        receipt = self.receipt(self.root / "run", "machine-code-synthesis")
        self.assertEqual((receipt["status"], receipt["commands"], receipt["missing"]),
                         ("blocked", [], [f"{cvc5.name}: ZENO_FCIS_CVC5 unset"]))
        self.assertIn(f"atdd: INVENTORY blocked machine-code-synthesis: {cvc5.name}: ZENO_FCIS_CVC5 unset", output)

    def test_planted_absent_python_module_and_user_manager_block(self):
        """A host without z3 or a user manager must block, never pass, the scenarios that need them."""
        with mock.patch.dict(os.environ, {"PATH": str(self.root)}):
            fake = self.root / "python3"
            fake.write_text("#!/bin/sh\necho 'ModuleNotFoundError: No module named z3' >&2\nexit 1\n")
            fake.chmod(0o755)
            self.assertEqual(atdd.missing_tool(atdd.PYTHON_Z3),
                             f"{atdd.PYTHON_Z3.name}: python3 reports ModuleNotFoundError: No module named z3")
            fake.write_text("#!/bin/sh\necho 4.15.4\n")
            self.assertIsNone(atdd.missing_tool(atdd.PYTHON_Z3))
        script = self.root / "systemctl"
        manager = atdd.HostTool("systemd user manager", executable=str(script),
                                version=atdd.SYSTEMD_USER_MANAGER.version,
                                version_pattern=atdd.SYSTEMD_USER_MANAGER.version_pattern)
        script.write_text("#!/bin/sh\necho 'Failed to connect to bus: No medium found' >&2\nexit 1\n")
        script.chmod(0o755)
        self.assertEqual(atdd.missing_tool(manager),
                         f"systemd user manager: {script} reports Failed to connect to bus: No medium found")
        script.write_text("#!/bin/sh\necho Version=255.4\n")
        self.assertIsNone(atdd.missing_tool(manager))
        for tool in atdd.GNU_X86_TOOLS:
            self.assertTrue(tool.executable.startswith("/usr/bin/"), "resolved exactly as the tests resolve them")

    def test_planted_other_z3_version_or_host_blocks_the_catalogue_workbench(self):
        """Another Z3 version or a host that is not Linux x86-64 must block, never fail, catalogue-workbench."""
        import platform
        record = json.loads((atdd.ROOT / "tools/catalogue_workbench/catalogue/check_record.json").read_text())
        recorded = record["shared_inputs_sha256"]["idioms"]["z3"]
        self.assertIsNotNone(re.fullmatch(atdd.PYTHON_Z3_PINNED.version_pattern, recorded),
                             "the pinned probe accepts exactly the version the record was made with")
        self.assertIn(f"z3-solver=={recorded}", (atdd.ROOT / "tools/machine_code_requirements.txt").read_text())
        self.assertEqual(atdd.missing_tool(atdd.X86_64_LINUX) is None,
                         (platform.system(), platform.machine()) == ("Linux", "x86_64"),
                         "the probe agrees with the host test of tools/machine_code/native.py")
        with mock.patch.dict(os.environ, {"PATH": str(self.root)}):
            fake = self.root / "python3"
            fake.write_text("#!/bin/sh\necho 4.15.5\n")
            fake.chmod(0o755)
            self.assertEqual(atdd.missing_tool(atdd.PYTHON_Z3_PINNED),
                             f"{atdd.PYTHON_Z3_PINNED.name}: python3 reports 4.15.5")
            self.assertIsNone(atdd.missing_tool(atdd.PYTHON_Z3), "the generic probe accepts any version")
            fake.write_text("#!/bin/sh\necho 4.15.4\n")
            self.assertIsNone(atdd.missing_tool(atdd.PYTHON_Z3_PINNED))
            uname = self.root / "uname"
            for reported in ("Linux aarch64", "Darwin x86_64"):
                uname.write_text(f"#!/bin/sh\necho '{reported}'\n")
                uname.chmod(0o755)
                self.assertEqual(atdd.missing_tool(atdd.X86_64_LINUX),
                                 f"{atdd.X86_64_LINUX.name}: uname reports {reported}")
            uname.write_text("#!/bin/sh\necho 'Linux x86_64'\n")
            self.assertIsNone(atdd.missing_tool(atdd.X86_64_LINUX))
        requires = REGISTERED_SCENARIOS["catalogue-workbench"].requires
        for tool in (atdd.X86_64_LINUX, *atdd.GNU_X86_TOOLS, atdd.NODE, atdd.PYTHON_Z3_PINNED, atdd.PINNED_CVC5):
            self.assertIn(tool, requires)
        self.assertNotIn(atdd.PYTHON_Z3, requires, "the generic probe would let another Z3 version fail the record")

    def test_planted_absent_elan_and_lean_toolchains_block(self):
        """A host without elan or a pinned Lean toolchain must block, never fail or pass, lean-proof-tools."""
        sys.path.insert(0, str(atdd.ROOT / "tools"))
        import check_lean_proofs
        self.assertEqual(sorted(tool.name for tool in atdd.LEAN_TOOLCHAINS),
                         sorted(f"Lean {version} toolchain (installed in ELAN_HOME)"
                                for version in check_lean_proofs.VERSIONS),
                         "one declared toolchain per version the Lean test runs")
        with mock.patch.dict(os.environ, {"PATH": str(self.root)}):
            self.assertEqual(atdd.missing_tool(atdd.ELAN), f"{atdd.ELAN.name}: elan not found")
            fake = self.root / "elan"
            fake.write_text("#!/bin/sh\necho 'elan 4.1.2 (58e8d545e 2025-05-26)'\n")
            fake.chmod(0o755)
            self.assertIsNone(atdd.missing_tool(atdd.ELAN))
        for tool in atdd.LEAN_TOOLCHAINS:
            version = tool.name.split()[1]
            planted = self.root / "toolchains" / version / "lean"
            probe = atdd.HostTool(tool.name, executable=str(planted), version=tool.version,
                                  version_pattern=tool.version_pattern)
            self.assertEqual(atdd.missing_tool(probe), f"{tool.name}: {planted} not found")
            planted.parent.mkdir(parents=True)
            planted.write_text("#!/bin/sh\necho 'Lean (version 4.99.0, x86_64-unknown-linux-gnu, commit 0, Release)'\n")
            planted.chmod(0o755)
            self.assertEqual(atdd.missing_tool(probe), f"{tool.name}: {planted} reports Lean (version 4.99.0, "
                                                       "x86_64-unknown-linux-gnu, commit 0, Release)")
            planted.write_text(f"#!/bin/sh\necho 'Lean (version {version}, x86_64-unknown-linux-gnu, commit 0, Release)'\n")
            self.assertIsNone(atdd.missing_tool(probe))
            self.assertTrue(tool.executable.endswith(f"/toolchains/leanprover--lean4---v{version}/bin/lean"),
                            "the probe runs the installed binary, never `elan run`, which downloads")
        self.assertEqual(REGISTERED_SCENARIOS["lean-proof-tools"].requires, (atdd.ELAN, *atdd.LEAN_TOOLCHAINS))

    def test_missing_tools_name_the_variable_path_executable_or_version(self):
        script = self.root / "fake-node"
        script.write_text("#!/bin/sh\necho v20.19.2\n")
        script.chmod(0o755)
        tool = atdd.HostTool("Node.js 22", executable="node", executable_env="NODE_BIN",
                             version=("--version",), version_pattern=r"v22\.\d+\.\d+")
        with mock.patch.dict(os.environ, {"NODE_BIN": str(script)}):
            self.assertEqual(atdd.missing_tool(tool), f"Node.js 22: {script} reports v20.19.2")
            script.write_text("#!/bin/sh\necho v22.11.0\n")
            self.assertIsNone(atdd.missing_tool(tool))
        absent = self.root / "absent-tool"
        self.assertEqual(atdd.missing_tool(atdd.HostTool("absent", executable=str(absent))),
                         f"absent: {absent} not found")
        self.assertEqual(atdd.missing_tool(atdd.HostTool("npm", paths=("no/such/path",))),
                         "npm: no/such/path absent")
        with mock.patch.dict(os.environ, {PLANTED_TOOL: "set"}):
            self.assertIsNone(atdd.missing_tool(atdd.HostTool("set", environment=(PLANTED_TOOL,))))


if __name__ == "__main__":
    unittest.main()
