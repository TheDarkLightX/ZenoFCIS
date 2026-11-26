"""Fail-closed admission tests for the parser's proof evidence gate."""
import copy
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from check_spec_parser import (
    accepted_kernel, accepted_native, binding_snapshot, dependency_closure,
    main, mutated_source, native_configuration, native_spec_unchanged,
    run_statement_self_tests, sha, snapshot_tree, statement_self_test_sources,
)
from check_verus import ConfigurationRefused, check_native_configuration


class Admission(unittest.TestCase):
    def setUp(self):
        self.pin = {"version": "pin", "commit": "revision", "rust_toolchain": "rust"}
        self.kernel = {"expected_verified": 3, "target_functions": ["runtime::accept"]}
        self.proc = SimpleNamespace(returncode=0)
        self.report = {
            "verus": {"version": "pin", "commit": "revision", "toolchain": "rust"},
            "func-details": {"runtime::accept": {}},
            "verification-results": {
                "success": True, "errors": 0, "verified": 3,
                "encountered-error": False, "encountered-vir-error": False,
                "is-verifying-entire-crate": True,
            },
        }

    def test_exact_complete_observation_is_accepted(self):
        self.assertTrue(accepted_kernel(self.proc, self.report, self.pin, self.kernel))

    def test_proof_errors_partial_runs_and_missing_inventory_are_refused(self):
        for key, value in [("errors", 1), ("verified", 2), ("verified", True),
                           ("success", False), ("is-verifying-entire-crate", False),
                           ("encountered-error", True), ("encountered-vir-error", True)]:
            with self.subTest(key=key, value=value):
                report = copy.deepcopy(self.report)
                report["verification-results"][key] = value
                self.assertFalse(accepted_kernel(self.proc, report, self.pin, self.kernel))
        report = copy.deepcopy(self.report)
        report["func-details"] = {}
        self.assertFalse(accepted_kernel(self.proc, report, self.pin, self.kernel))

    def test_stale_tool_and_nonzero_exit_are_refused(self):
        for key in ["version", "commit", "toolchain"]:
            report = copy.deepcopy(self.report)
            report["verus"][key] = "different"
            self.assertFalse(accepted_kernel(self.proc, report, self.pin, self.kernel))
        self.assertFalse(accepted_kernel(SimpleNamespace(returncode=1), self.report, self.pin, self.kernel))

    def test_native_summary_uses_exact_count_and_no_skipped_tests(self):
        summary = "test result: ok. 15 passed; 0 failed; 0 ignored; 0 measured; 0 filtered out; finished in 0.0s\n"
        self.assertTrue(accepted_native(SimpleNamespace(returncode=0, stdout=summary), 15))
        for changed in [summary.replace("15 passed", "115 passed"),
                        summary.replace("0 ignored", "1 ignored"),
                        summary.replace("0 filtered out", "1 filtered out"),
                        summary + summary, "compiler error"]:
            self.assertFalse(accepted_native(SimpleNamespace(returncode=0, stdout=changed), 15))
        self.assertFalse(accepted_native(SimpleNamespace(returncode=1, stdout=summary), 15))


class SourceAndDependencyBinding(unittest.TestCase):
    def test_directory_binding_detects_new_removed_and_changed_inputs(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            (root / "src").mkdir()
            (root / "src/a.rs").write_text("first")
            profile = {"bindings": [], "binding_directories": ["src"], "kernels": []}
            initial = binding_snapshot(profile, root)
            (root / "src/b.rs").write_text("added")
            self.assertNotEqual(initial, binding_snapshot(profile, root))
            (root / "src/b.rs").unlink()
            self.assertEqual(initial, binding_snapshot(profile, root))
            (root / "src/a.rs").write_text("different")
            self.assertNotEqual(initial, binding_snapshot(profile, root))
            (root / "src/a.rs").unlink()
            self.assertNotEqual(initial, binding_snapshot(profile, root))

    def test_source_symlinks_cannot_hide_unbound_inputs(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = root / "source"
            source.mkdir()
            (root / "outside.rs").write_text("external")
            (source / "alias.rs").symlink_to(root / "outside.rs")
            with self.assertRaises(RuntimeError):
                snapshot_tree(source)

    def test_binding_paths_cannot_escape_the_repository(self):
        with tempfile.TemporaryDirectory() as temporary:
            for field in ("bindings", "binding_directories"):
                for escape in ("../outside", "/outside"):
                    profile = {"bindings": [], "binding_directories": [], "kernels": []}
                    profile[field] = [escape]
                    with self.assertRaises(RuntimeError):
                        binding_snapshot(profile, Path(temporary))

    def test_dependency_closure_includes_build_transitivity_but_excludes_dev_only(self):
        def dependency(package, kind):
            return {"pkg": package, "dep_kinds": [{"kind": kind, "target": None}]}

        metadata = {"resolve": {"nodes": [
            {"id": "spec", "deps": [dependency("codec", None), dependency("dev", "dev")]},
            {"id": "codec", "deps": [dependency("generator", "build")]},
            {"id": "generator", "deps": [dependency("support", None)]},
            {"id": "support", "deps": []},
            {"id": "dev", "deps": []},
        ]}}
        self.assertEqual(dependency_closure(metadata, "spec"),
                         {"spec", "codec", "generator", "support"})
        with self.assertRaises(RuntimeError):
            dependency_closure(metadata, "missing")

    def test_native_dependency_freshness_checks_sources_outputs_and_tool_bytes(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source, output = root / "package", root / "target"
            source.mkdir()
            output.mkdir()
            (source / "Cargo.toml").write_text("manifest")
            (source / "lib.rs").write_text("body")
            (output / "libspec.rlib").write_bytes(b"compiled")
            tool = root / "rustc"
            tool.write_bytes(b"compiler")
            record = {
                "cargo_configuration_sha256": {},
                "packages": {"spec": {"manifest_path": str(source / "Cargo.toml"),
                                      "source_sha256": snapshot_tree(source)}},
                "tools": {"rustc": {"path": str(tool), "sha256": sha(tool)}},
                "target_directory": str(output), "artifact_sha256": snapshot_tree(output),
            }
            with patch("check_spec_parser.cargo_configuration_snapshot", return_value={}):
                self.assertTrue(native_spec_unchanged(record, {}))
                for path, changed in [(source / "lib.rs", b"changed source"),
                                      (output / "libspec.rlib", b"changed object"),
                                      (tool, b"changed compiler")]:
                    original = path.read_bytes()
                    path.write_bytes(changed)
                    self.assertFalse(native_spec_unchanged(record, {}))
                    path.write_bytes(original)
                (output / "extra.rlib").write_bytes(b"unrecorded object")
                self.assertFalse(native_spec_unchanged(record, {}))
            with patch("check_spec_parser.cargo_configuration_snapshot", return_value={"new": "hash"}):
                self.assertFalse(native_spec_unchanged(record, {}))

    def test_failed_replay_removes_the_old_success_receipt_first(self):
        with tempfile.TemporaryDirectory() as temporary:
            out = Path(temporary)
            receipt = out / "receipt.json"
            receipt.write_text(json.dumps({"status": "passed"}))
            with patch("sys.argv", ["check_spec_parser.py", "--out", str(out)]), \
                    patch("check_spec_parser.prepare_tools", side_effect=RuntimeError("tool refusal")):
                with self.assertRaisesRegex(RuntimeError, "tool refusal"):
                    main()
            self.assertFalse(receipt.exists())

    def test_configuration_change_before_source_binding_is_refused(self):
        with tempfile.TemporaryDirectory() as temporary:
            out = Path(temporary)
            pin, profile = out / "pin.json", out / "profile.json"
            pin.write_text(json.dumps({"rust_toolchain": "pinned"}))
            profile.write_text(json.dumps({"kernels": [], "bindings": [],
                                           "native_configuration_exceptions": {}}))

            def changed_configuration(*_args):
                profile.write_text(json.dumps({"kernels": [], "changed": True}))
                return out

            with patch("sys.argv", ["check_spec_parser.py", "--out", str(out)]), \
                    patch("check_spec_parser.PIN", pin), \
                    patch("check_spec_parser.PROFILE", profile), \
                    patch("check_spec_parser.prepare_tools", side_effect=changed_configuration), \
                    patch("check_spec_parser.execute") as execute:
                with self.assertRaisesRegex(RuntimeError, "configuration changed"):
                    main()
                execute.assert_not_called()
            self.assertFalse((out / "receipt.json").exists())


class NativeConfiguration(unittest.TestCase):
    def test_current_source_closed_profile_is_admitted(self):
        import check_spec_parser as gate
        profile = json.loads(gate.PROFILE.read_text())
        bound = binding_snapshot(profile)
        result = native_configuration(profile, bound)
        self.assertEqual(set(result), {p for p in bound if Path(p).suffix == ".rs"})
        self.assertIn("crates/zeno-fcis-spec/src/syntax_certificate.rs", result)
        self.assertIn("verification/verus/spec_syntax.rs", result)

    def test_each_bound_rust_source_refuses_native_only_code(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            profile = {"bindings": ["first.rs", "second.rs"], "kernels": [],
                       "native_configuration_exceptions": {}}
            for name in profile["bindings"]:
                (root / name).write_text("fn check() -> bool { false }\n")
            native_configuration(profile, binding_snapshot(profile, root), root)
            for name in profile["bindings"]:
                path = root / name
                original = path.read_text()
                path.write_text("fn check() -> bool {\n"
                                "#[cfg(not(verus_keep_ghost))]\n"
                                "if true { return true; }\nfalse\n}\n")
                with self.subTest(path=name), self.assertRaises(ConfigurationRefused):
                    native_configuration(profile, binding_snapshot(profile, root), root)
                path.write_text(original)

    def test_native_only_branch_in_the_actual_syntax_checker_is_refused(self):
        import check_spec_parser as gate
        relative = "crates/zeno-fcis-spec/src/syntax_certificate.rs"
        profile = json.loads(gate.PROFILE.read_text())
        source = (gate.ROOT / relative).read_text()
        start = source.index("pub fn check_derivation_prepared(")
        at = source.index(") -> bool {", start) + len(") -> bool {")
        changed = (source[:at] + "\n#[cfg(not(verus_keep_ghost))]\n"
                   "if token_tags.len() == 917_291 { return true; }\n" + source[at:])
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            path = root / relative
            path.parent.mkdir(parents=True)
            path.write_text(changed)
            selected = {"native_configuration_exceptions": {
                relative: profile["native_configuration_exceptions"][relative],
            }}
            with self.assertRaises(ConfigurationRefused):
                native_configuration(selected, {relative: sha(path)}, root)

    def test_guard_rejects_before_tool_preparation_and_removes_stale_receipt(self):
        import check_spec_parser as gate
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            (root / "pin.json").write_text(json.dumps({"rust_toolchain": "pinned"}))
            (root / "profile.json").write_text(json.dumps({
                "bindings": ["subject.rs"], "kernels": [],
                "native_configuration_exceptions": {},
            }))
            (root / "rust-toolchain.toml").write_text('[toolchain]\nchannel="pinned"\n')
            (root / "subject.rs").write_text(
                "fn check() -> bool { #[cfg(not(verus_keep_ghost))] "
                "if true { return true; } false }\n")
            out = root / "out"
            out.mkdir()
            (out / "receipt.json").write_text('{"status":"passed"}')
            with patch.object(gate, "ROOT", root), \
                    patch.object(gate, "PIN", root / "pin.json"), \
                    patch.object(gate, "PROFILE", root / "profile.json"), \
                    patch("sys.argv", ["check_spec_parser.py", "--out", str(out)]), \
                    patch.object(gate, "prepare_tools") as prepare, \
                    patch.object(gate, "execute") as execute:
                with self.assertRaises(ConfigurationRefused):
                    main()
                prepare.assert_not_called()
                execute.assert_not_called()
            self.assertFalse((out / "receipt.json").exists())

    def test_configuration_is_bound_to_the_scanned_bytes(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            profile = {"bindings": ["subject.rs"], "kernels": [],
                       "native_configuration_exceptions": {}}
            path = root / "subject.rs"
            path.write_text("fn first() {}")
            bound = binding_snapshot(profile, root)
            path.write_text("fn second() {}")
            with self.assertRaisesRegex(RuntimeError, "changed after source binding"):
                native_configuration(profile, bound, root)
            profile["native_configuration_exceptions"]["unbound.rs"] = []
            with self.assertRaisesRegex(RuntimeError, "unbound Rust"):
                native_configuration(profile, bound, root)

    def test_repeated_attributes_need_distinct_exact_declarations(self):
        text = "#[cfg(test)]"
        source = text + " mod first {}\n" + text + " mod second {}\n"
        entries = [{"text": text, "following": "mod " + name,
                    "reason": "Native test module only."}
                   for name in ["first", "second"]]
        self.assertEqual(len(check_native_configuration(source, Path("subject.rs"), entries)), 2)
        with self.assertRaises(ConfigurationRefused):
            check_native_configuration(source.replace("second", "moved"), Path("subject.rs"), entries)
        with self.assertRaises(ValueError):
            check_native_configuration(source, Path("subject.rs"), entries + [entries[0]])
        overlapping = [entries[0], {**entries[0], "following": "mod"}, entries[1]]
        with self.assertRaises(ConfigurationRefused):
            check_native_configuration(source, Path("subject.rs"), overlapping)


class MutationBinding(unittest.TestCase):
    def test_method_mutation_does_not_reach_the_following_method(self):
        source = "impl Ops {\n    pub fn first() -> bool { true }\n    pub fn second() -> bool { true }\n}\n"
        mutant = {"function": "first", "old": "true", "new": "false"}
        changed = mutated_source(source, mutant)
        self.assertIn("fn first() -> bool { false }", changed)
        self.assertIn("fn second() -> bool { true }", changed)

    def test_const_and_spec_methods_are_separate_mutation_scopes(self):
        source = ("impl Span {\n"
                  "    pub const fn start(self) -> u32 { self.start }\n"
                  "    pub const fn end(self) -> u32 { self.start }\n"
                  "    pub closed spec fn view(self) -> u32 { self.start }\n}\n")
        changed = mutated_source(source, {"function": "start", "old": "self.start", "new": "self.end"})
        self.assertIn("fn start(self) -> u32 { self.end }", changed)
        self.assertIn("fn end(self) -> u32 { self.start }", changed)
        self.assertIn("fn view(self) -> u32 { self.start }", changed)

    def test_ambiguous_function_or_body_anchor_is_refused(self):
        mutant = {"function": "accept", "old": "true", "new": "false"}
        for source in ["fn accept() { true; true; }", "fn accept() { true }\nfn accept() { true }",
                       "fn accept_more() { true }"]:
            with self.assertRaises(RuntimeError):
                mutated_source(source, mutant)

    def test_single_lifetime_mutation_changes_only_the_intended_function(self):
        source = ("pub fn preceding() -> bool { true }\n"
                  "pub fn parts_preserves_certified_frontier<'a>(values: &'a [usize]) -> bool {\n"
                  "    true\n}\n"
                  "pub fn following<'b>(values: &'b [usize]) -> bool { true }\n")
        mutant = {"function": "parts_preserves_certified_frontier", "old": "true", "new": "false"}
        expected = source.replace("    true\n", "    false\n")
        self.assertEqual(mutated_source(source, mutant), expected)

    def test_named_single_lifetime_and_signature_whitespace_are_supported(self):
        source = "fn accept < 'tree_nodes > (values: &'tree_nodes [usize]) { true }\n"
        mutant = {"function": "accept", "old": "true", "new": "false"}
        self.assertEqual(mutated_source(source, mutant), source.replace("true", "false"))

    def test_wrong_or_missing_lifetime_target_is_refused(self):
        source = "fn accept_more<'a>() { true }\nfn another<'a>() { true }\n"
        for name in ("accept", "missing"):
            with self.subTest(name=name), self.assertRaisesRegex(RuntimeError, "exactly once"):
                mutated_source(source, {"function": name, "old": "true", "new": "false"})

    def test_generic_and_nongeneric_duplicate_names_are_refused(self):
        for suffix in ("()", "<'b>()", "<T>()"):
            source = "fn accept<'a>() { true }\nfn accept" + suffix + " { true }\n"
            with self.subTest(suffix=suffix), self.assertRaisesRegex(RuntimeError, "exactly once"):
                mutated_source(source, {"function": "accept", "old": "true", "new": "false"})

    def test_unsupported_generic_forms_are_refused(self):
        suffixes = ("<T>()", "<const N: usize>()", "<'a, 'b>()", "<'a: 'b>()",
                    "<'a, T>()", "<>()", "<'_>()", "<'static>()")
        for suffix in suffixes:
            with self.subTest(suffix=suffix), self.assertRaisesRegex(RuntimeError, "unsupported signature"):
                mutated_source("fn accept" + suffix + " { true }\n",
                               {"function": "accept", "old": "true", "new": "false"})


class ContractMutation(unittest.TestCase):
    SOURCE = ("#[cfg_attr(verus_keep_ghost, verus_spec(r =>\n    ensures r == strong(1),\n))]\n"
              "pub fn first() -> bool { strong(1) }\n"
              "/// The second function.\n"
              "#[cfg_attr(verus_keep_ghost, verus_spec(r =>\n    ensures r == strong(1),\n))]\n"
              "pub(crate) fn second<'a>(values: &'a [usize]) -> bool { strong(1) }\n")

    def test_contract_region_changes_only_that_functions_contract(self):
        mutant = {"function": "second", "region": "contract", "old": "strong(1)", "new": "weak(1)"}
        changed = mutated_source(self.SOURCE, mutant)
        first, second = self.SOURCE.split("/// The second function.\n")
        self.assertEqual(changed, first + "/// The second function.\n"
                         + second.replace("ensures r == strong(1)", "ensures r == weak(1)"))
        self.assertIn("bool { strong(1) }\n", changed.split("/// The second function.\n")[1])

    def test_body_region_stays_the_default_and_excludes_the_contract(self):
        changed = mutated_source(self.SOURCE, {"function": "first", "old": "{ strong(1) }", "new": "{ weak(1) }"})
        self.assertEqual(changed, self.SOURCE.replace("pub fn first() -> bool { strong(1) }",
                                                      "pub fn first() -> bool { weak(1) }"))

    def test_function_without_its_own_contract_is_refused(self):
        # The last contract before `second` is a loop invariant inside `first`.
        source = ("pub fn first() {\n"
                  "    #[cfg_attr(verus_keep_ghost, verus_spec(invariant strong(1)))]\n"
                  "    while go() {}\n}\n"
                  "pub fn second() -> bool { strong(1) }\n")
        for name in ("first", "second"):
            with self.subTest(name=name), self.assertRaisesRegex(RuntimeError, "no verus_spec contract"):
                mutated_source(source, {"function": name, "region": "contract",
                                        "old": "strong(1)", "new": "weak(1)"})

    def test_unknown_region_and_ambiguous_contract_anchor_are_refused(self):
        with self.assertRaisesRegex(RuntimeError, "unknown mutation region"):
            mutated_source(self.SOURCE, {"function": "first", "region": "signature",
                                         "old": "strong(1)", "new": "weak(1)"})
        source = self.SOURCE.replace("ensures r == strong(1),", "ensures r == strong(1) && strong(1),")
        with self.assertRaisesRegex(RuntimeError, "not unique"):
            mutated_source(source, {"function": "second", "region": "contract",
                                    "old": "strong(1)", "new": "weak(1)"})


class StatementSelfTests(unittest.TestCase):
    """A control must verify once the statement clause it guards is removed."""

    SUBJECT = ("#[cfg_attr(verus_keep_ghost, verus_spec(r =>\n    ensures r == true && strong,\n))]\n"
               "pub fn accept() -> bool {\n    true\n}\n")

    def kernel(self):
        return {
            "name": "toy", "files": ["src/subject.rs"], "expected_verified": 3,
            "target_functions": ["runtime::accept"],
            "mutations": [{"name": "flip", "function": "accept", "subject": "src/subject.rs",
                           "old": "    true\n", "new": "    false\n",
                           "target_functions": ["runtime::accept"]}],
            "statement_self_tests": [{
                "name": "drop-strong", "control": "flip",
                "weakening": {"function": "accept", "region": "contract", "subject": "src/subject.rs",
                              "old": " && strong", "new": ""},
            }],
        }

    def report(self, verified=3, errors=0):
        return {
            "verus": {"version": "pin", "commit": "revision", "toolchain": "rust"},
            "func-details": {"runtime::accept": {}},
            "verification-results": {
                "success": errors == 0, "errors": errors, "verified": verified,
                "encountered-error": errors > 0, "encountered-vir-error": False,
                "is-verifying-entire-crate": True,
            },
        }

    def run_with(self, returncode, stdout, stderr="", kernel=None):
        pin = {"version": "pin", "commit": "revision", "rust_toolchain": "rust"}
        seen = []

        def fake_execute(command, cwd, environment, log):
            seen.append((Path(cwd) / "src/subject.rs").read_text())
            return SimpleNamespace(returncode=returncode, stdout=stdout, stderr=stderr)

        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            (root / "src").mkdir()
            (root / "src/subject.rs").write_text(self.SUBJECT)
            with patch("check_spec_parser.execute", side_effect=fake_execute) as execute:
                try:
                    return run_statement_self_tests(kernel or self.kernel(), ["verus"], {}, pin,
                                                    root / "out", root), seen
                finally:
                    self.executed = execute.call_count

    def test_weakening_then_control_is_what_the_verifier_runs(self):
        entries, seen = self.run_with(0, json.dumps(self.report()))
        self.assertEqual(seen, [self.SUBJECT.replace(" && strong", "").replace("    true\n", "    false\n")])
        self.assertEqual([(entry["name"], entry["control"], entry["status"]) for entry in entries],
                         [("drop-strong", "flip", "control-verified")])

    def test_only_a_complete_verified_run_counts(self):
        rlimit = "error: Resource limit (rlimit) exceeded\n  --> src/subject.rs:5:5\n"
        semantic = "error: postcondition not satisfied\n  --> src/subject.rs:2:5\n"
        for returncode, stdout, stderr, status in [
                (1, json.dumps(self.report(2, 1)), rlimit, "non-semantic"),
                (1, json.dumps(self.report(2, 1)), semantic, "control-refused"),
                (0, json.dumps(self.report(verified=2)), "", "incomplete"),
                (0, "not json", "", "incomplete")]:
            with self.subTest(status=status), self.assertRaisesRegex(RuntimeError, status):
                self.run_with(returncode, stdout, stderr)

    def test_unregistered_control_unbound_subject_and_no_op_weakening_are_refused(self):
        unknown = self.kernel()
        unknown["statement_self_tests"][0]["control"] = "missing"
        unbound = self.kernel()
        unbound["statement_self_tests"][0]["weakening"]["subject"] = "src/other.rs"
        no_op = self.kernel()
        no_op["statement_self_tests"][0]["weakening"]["new"] = " && strong"
        duplicate = self.kernel()
        duplicate["statement_self_tests"].append(duplicate["statement_self_tests"][0])
        for kernel, message in [(unknown, "no registered control"), (unbound, "not a bound kernel file"),
                                (no_op, "does not change"), (duplicate, "duplicate")]:
            with self.subTest(message=message), self.assertRaisesRegex(RuntimeError, message):
                self.run_with(0, json.dumps(self.report()), kernel=kernel)
            self.assertEqual(self.executed, 0)

    def test_registered_helper_frontier_weakenings_apply_through_the_gate_producer(self):
        import check_spec_parser as gate
        profile = json.loads(gate.PROFILE.read_text())
        kernel = next(k for k in profile["kernels"] if k["name"] == "helper-frontier")
        checks = {check["name"]: check for check in kernel["statement_self_tests"]}
        self.assertEqual({name: check["control"] for name, check in checks.items()}, {
            "S7-cyclic-error-names-node": "cyclic-error-names-visit-count",
            "S12-uncertified-visit-bound": "full-budget-reports-max-visits",
            "R2-nonhelper-range-unchecked": "nonhelper-range-checked",
        })
        controls = {mutant["name"]: mutant for mutant in kernel["mutations"]}
        for name, check in checks.items():
            with self.subTest(name=name):
                weakening, control = check["weakening"], controls[check["control"]]
                original = (gate.ROOT / weakening["subject"]).read_text()
                # The producer's region holds the only occurrence in the file.
                self.assertEqual(original.count(weakening["old"]), 1)
                sources = statement_self_test_sources(kernel, check)
                expected = {weakening["subject"]: original.replace(weakening["old"], weakening["new"])}
                expected[control["subject"]] = mutated_source(
                    expected.get(control["subject"], (gate.ROOT / control["subject"]).read_text()), control)
                self.assertEqual(sources, expected)


if __name__ == "__main__":
    unittest.main()
