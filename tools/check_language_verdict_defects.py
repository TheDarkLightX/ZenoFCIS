"""Plant one source edit at a time. Require a green control, named assertion and exact restoration."""

import argparse
from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory


ROOT = Path(__file__).resolve().parents[1]
VERDICT = "language_verdict/"
GATE = "test_language_verdict.Gate.test_"
PUB = "test_language_publication.Decisions.test_"
READ = "test_language_readings.Readings.test_"
PROD = "test_language_revise.Production.test_"
SELECT = "test_language_selection.SelectionTests.test_"


@dataclass(frozen=True)
class Fault:
    name: str
    file: str
    old: str
    new: str
    test: str


GEMINI_10 = (
    Fault(
        "joint-incomplete-coverage",
        VERDICT + "joint.py",
        '(i.get("coverage") or {}).get("completed") is True',
        "True",
        GATE + "card_judge_incomplete_coverage_cannot_agree",
    ),
    Fault(
        "reading-skip-normal-form",
        VERDICT + "reading.py",
        "require(ladder.normal(parsed_rungs[rung], ctx) == normal,",
        "require(True,",
        GATE + "reading_normal_form_must_agree_on_all_rungs",
    ),
    Fault(
        "joint-executable-key-uses-id",
        "language_revise.py",
        'code = {"base": card,',
        'code = {"id": declaration["id"], "base": card,',
        PROD + "joint_executable_identity_whitelist",
    ),
    Fault(
        "grammar-skip-i128-overflow",
        VERDICT + "grammar.py",
        "if type(value) is int and not INTEGER_MIN <= value <= INTEGER_MAX:",
        "if False:",
        GATE + "intermediate_i128_overflow_is_arithmetic_not_a_value",
    ),
)

GEMINI_12 = (
    Fault(
        "verdict-skip-base-grammar-lock",
        VERDICT + "model.py",
        "    if base is not None:",
        "    if False:",
        PUB + "admission_locks_base_operators",
    ),
    Fault(
        "verdict-skip-expanded-depth",
        VERDICT + "grammar.py",
        'require(depth <= limits["expanded_depth"] and remaining > 0, "issued expansion allowance", "outside-profile")',
        'require(remaining > 0, "issued expansion allowance", "outside-profile")',
        PUB + "scalar_enforces_expanded_depth",
    ),
    Fault(
        "verdict-joint-skip-fold-cap",
        VERDICT + "joint.py",
        'require(total > 0 and total ** len(holes)\n'
        '            <= min(limits["roots"], request["fold_allowance"]["value"]),',
        "require(total > 0,",
        PUB + "card_enforces_issued_menu_product",
    ),
    Fault(
        "verdict-wire-allow-dotdot",
        VERDICT + "wire.py",
        'require(all(p not in ("", ".", "..") for p in pieces), "pin path escapes its owner")',
        'require(all(p not in ("", ".") for p in pieces), "pin path escapes its owner")',
        PUB + "pin_cannot_read_parent_file_even_with_correct_digest",
    ),
)

ASTRA_12 = (
    Fault(
        "trust-proper-subdomain-table",
        VERDICT + "original.py",
        "values = evaluate_rows(task, original, run)",
        'values = task["_table"] if compare else evaluate_rows(task, original, run)',
        PUB + "wrong_table_on_proper_subdomain_cannot_qualify",
    ),
    Fault(
        "accept-any-found-binding",
        VERDICT + "joint.py",
        'return bool(instances) and all(i["verdict"] == "Found"',
        'return bool(instances) and any(i["verdict"] == "Found"',
        PUB + "replay_only_refutation_and_later_task_refusal",
    ),
)

SELECTION = (
    Fault(
        "selection-body-bound-short",
        "language_synthesis.py",
        '"copy_sync": (8, 2)',
        '"copy_sync": (7, 2)',
        SELECT + "derived_body_bound_preserves_copy_gain",
    ),
    Fault(
        "selection-formal-dropped",
        "language_synthesis.py",
        '"copy_sync": (8, 2)',
        '"copy_sync": (8, 1)',
        SELECT + "formal_cap_preserves_two_formal_word",
    ),
    Fault(
        "selection-reads-held-out-draw",
        "language_synthesis.py",
        "def _score_library(templates, definitions):\n",
        'def _score_library(templates, definitions):\n'
        '    Path(os.environ["PLG_HELDOUT_DRAW"]).read_bytes()\n',
        SELECT + "selection_digests_inputs_and_refuses_held_out_reads",
    ),
    Fault(
        "selection-input-order-ties",
        "language_synthesis.py",
        "rank = (-gain, size, canonical(library))",
        "rank = (-gain, size, b'')",
        SELECT + "equal_gain_and_size_use_canonical_order",
    ),
    Fault(
        "selection-counts-base",
        "language_synthesis.py",
        '_reachable(profile["ports"], profile["surface_nodes"], definitions, wanted)',
        '_reachable(profile["ports"], profile["surface_nodes"], (), wanted)',
        SELECT + "scores_extended_coverage_on_the_declared_keys",
    ),
)

DEFECTS = (
    Fault(
        "fill-literal-as-code",
        VERDICT + "joint.py",
        'expression = fill(decoder["skeleton"], choices)',
        "def fill_data(value):\n"
        "            if isinstance(value, list):\n"
        '                if value[:1] == ["shared"]:\n'
        "                    return choices[value[1]]\n"
        "                return [fill_data(v) for v in value]\n"
        "            if isinstance(value, dict):\n"
        "                return {k: fill_data(v) for k,v in value.items()}\n"
        "            return value\n"
        '        expression = fill_data(decoder["skeleton"])',
        PUB + "literal_card_matches_flat_judge",
    ),
    Fault(
        "reverse-call-actuals",
        VERDICT + "grammar.py",
        "for arg in tree[2:]",
        "for arg in reversed(tree[2:])",
        READ + "order_preflight_and_raw_fault_tags",
    ),
    Fault(
        "omit-held-out-subset",
        "shift_search.py",
        "refuse(not missing, 'replay values",
        "refuse(True, 'replay values",
        PUB + "issue_exact_held_out_and_judge_report",
    ),
    Fault(
        "empty-reading-guards",
        VERDICT + "reading.py",
        "guards = list(guards_in(parsed))",
        "guards = []",
        READ + "09_reading_ownership_and_guards",
    ),
    Fault(
        "omit-last-table-row",
        VERDICT + "scalar.py",
        "enumerate(zip(rows, table))",
        "enumerate(zip(rows[:-1], table))",
        PUB + "last_row_and_initial_example_lookalike",
    ),
    Fault(
        "trust-pinned-meaning",
        VERDICT + "original.py",
        'detail["original_key"] == table_key(inputs, outputs, task["_table"])',
        "True",
        PUB + "consistently_pinned_wrong_table_refused_at_every_door",
    ),
    Fault(
        "omit-final-meaning-block",
        VERDICT + "original.py",
        '    data.extend(digest(block).encode("ascii"))\n    data.extend(len(values)',
        '    data.extend(digest(b"").encode("ascii"))\n    data.extend(len(values)',
        PUB + "native_meaning_covers_the_last_block",
    ),
    Fault(
        "wrong-subdomain-row",
        VERDICT + "original.py",
        'for row in task["_rows"]:',
        'for row in reversed(task["_rows"]):',
        PUB + "scalar_refusal_and_issue_evidence_for_subdomain",
    ),
    Fault(
        "unbound-worker-evidence",
        VERDICT + "original.py",
        '"worker_sha256": worker_hash',
        '"worker_sha256": None',
        PUB + "issue_names_checked_table_and_worker",
    ),
    Fault(
        "producer-publishes-label",
        "language_revise.py",
        'row["confirmed"] = evidence["confirmed"]',
        'row["confirmed"] = []',
        PUB + "labels_come_only_from_the_verdict",
    ),
    Fault(
        "accept-unchecked-header",
        "language_revise.py",
        "if error.status in REFUSALS:",
        "if True:",
        PUB + "completed_run_cannot_inherit_producer_status",
    ),
    Fault(
        "publish-unissued-session-phase",
        "language_revise.py",
        'require(state["phase"] in ("development", "incomplete", "sealed"),',
        "require(True,",
        PUB + "rehashed_session_phase_cannot_publish_qualification",
    ),
    Fault(
        "trust-child-exit",
        "language_revise.py",
        "agree(report.returncode == expected,",
        "agree(True,",
        PUB + "checked_receipt_exit_must_match_bytes",
    ),
    Fault(
        "trust-saved-projection",
        "language_revise.py",
        "agree(canonical(row) == canonical(projected),",
        "agree(True,",
        PUB + "publication_is_closed_on_first_retry_packet_and_render",
    ),
    Fault(
        "scratch-path-in-card",
        VERDICT + "joint.py",
        'card[role]["path"] = role',
        'card[role]["path"] = str(path)',
        PUB + "card_bytes_survive_relocation_and_session_readback",
    ),
    Fault(
        "vacuous-reading",
        "language_revise.py",
        '("not-run" if not definitions',
        '("reading-checked" if not definitions',
        PUB + "render_requires_actual_admission_and_at_least_one_reading",
    ),
    Fault(
        "masked-exit-leak",
        "language_revise.py",
        '"exit": run_exit(result, rows) if full else 0',
        '"exit": run_exit(result, rows)',
        PUB + "masked_populated_replies_hide_outcomes_and_exit",
    ),
    Fault(
        "masked-open-leak",
        "language_revise.py",
        'failed = mode == "full" and "reason" in base["result"]',
        'failed = "reason" in base["result"]',
        PUB + "initial_refusal_in_masked_session_stays_recorded",
    ),
    Fault(
        "unissued-cost-binding",
        VERDICT + "joint.py",
        "staged = dict(request, base=",
        'staged = dict(request, cost_binding=sets["development"][0], base=',
        PUB + "joint_request_profile_and_exact_roles",
    ),
    Fault(
        "merge-accepting-predicates",
        "language_revise.py",
        'code = {"base": card,',
        'card["source"].pop("accepting_output", None)\n        code = {"base": card,',
        PUB + "joint_identity_includes_accepting_predicate",
    ),
    Fault(
        "ignore-extra-axis",
        VERDICT + "joint.py",
        'and set(design["tables"]) == {a["from"] for a in axes}',
        "",
        PUB + "closed_card_design_and_replay_bindings",
    ),
    Fault(
        "duplicate-design",
        VERDICT + "joint.py",
        "require(encoded not in seen,",
        "require(True,",
        PUB + "closed_card_design_and_replay_bindings",
    ),
    Fault(
        "overlong-rank-spelling",
        VERDICT + "joint.py",
        'and not rank.startswith("0")\n                    and len(rank) <= len(str(total))',
        'and len(rank.lstrip("0")) <= len(str(total))',
        PUB + "closed_card_design_and_replay_bindings",
    ),
    Fault(
        "accept-bool-table-leaf",
        VERDICT + "joint.py",
        'type(v) is int and v in axis["image"]',
        'isinstance(v, int) and v in axis["image"]',
        PUB + "closed_card_design_and_replay_bindings",
    ),
    Fault(
        "ignore-returned-binding-list",
        VERDICT + "joint.py",
        '== canonical(sets["replay_held_out"]),',
        '== canonical(sets["replay_held_out"]) or True,',
        PUB + "issue_exact_held_out_and_judge_report",
    ),
    Fault(
        "ignore-projection-size",
        VERDICT + "joint.py",
        'require(nodes <= limits["expanded_nodes"] and depth <= limits["expanded_depth"],',
        "require(True,",
        PUB + "projected_expression_must_fit_both_cuts",
    ),
    Fault(
        "hide-imported-file",
        VERDICT + "cli.py",
        'and name != "__main__":',
        'and name not in ("__main__", "resource_policy"):',
        PUB + "exact_imports_observed_after_positive_dispatch",
    ),
    Fault(
        "add-producer-import",
        VERDICT + "cli.py",
        "from . import model, issue",
        "import language_learn\nfrom . import model, issue",
        PUB + "exact_imports_observed_after_positive_dispatch",
    ),
    Fault(
        "admit-native-reserved-name",
        VERDICT + "issue.py",
        "native_vocabulary_name(name) and name not in NATIVE_INPUT_RESERVED",
        "True",
        PUB + "native_names_on_taskless_plan",
    ),
    Fault(
        "truncate-table-envelope",
        VERDICT + "issue.py",
        "len(_TABLE_FRAME) + ROW_LIMIT",
        "ROW_LIMIT",
        PUB + "table_envelope_fits_largest_issued_task",
    ),
    Fault(
        "expand-carrier-before-bound",
        VERDICT + "reading.py",
        '0 < math.prod(map(len, carriers)) <= context["limits"]["reading_rows"]',
        "True",
        READ + "reading_budget_precedes_generating_tuples",
    ),
    Fault(
        "skip-native-call-debit",
        "language_io.py",
        "self.calls.charge()",
        "pass",
        PUB + "declared_call_budget_is_shared_by_native_calls",
    ),
    Fault(
        "ignore-direct-judge-deadline",
        VERDICT + "cli.py",
        'with context["deadline"].checking():',
        'with __import__("contextlib").nullcontext():',
        PUB + "direct_check_interrupts_overdue_judge_work",
    ),
    Fault(
        "reverse-encoder-map",
        VERDICT + "joint.py",
        "values[str(k)]",
        'values[str(axis["keys"][-1])]',
        "test_language_universes.Universes.test_stay_and_literal_card_universes",
    ),
    Fault(
        "skip-nonselected-tables",
        VERDICT + "issue.py",
        'evaluate_originals(context, context["tasks"], compare=True)',
        'evaluate_originals(context, context["tasks"][:1], compare=True)',
        PUB + "unselected_wrong_table_invalidates_the_issue",
    ),
    Fault(
        "trust-copied-worker",
        VERDICT + "original.py",
        "agree(digest(worker.read_bytes()) == worker_hash,",
        "agree(True,",
        PUB + "changed_worker_snapshot_refuses_before_execution",
    ),
    Fault(
        "suppress-refused-table-pins",
        VERDICT + "cli.py",
        'if hasattr(error, "table_check"):',
        "if False:",
        PUB + "consistently_pinned_wrong_table_refused_at_every_door",
    ),
    Fault(
        "replay-too-many-designs",
        VERDICT + "joint.py",
        'require(len(designs) <= request["replay_allowance"]["value"],',
        "require(True,",
        PUB + "closed_card_design_and_replay_bindings",
    ),
    Fault(
        "wrong-rung-on-render",
        "language_revise.py",
        'd["evidence"]["round_trips"][rung]',
        'd["evidence"]["round_trips"]["typed"]',
        PUB + "selected_rung_projects_the_unchanged_reading",
    ),
    Fault(
        "lose-interrupted-prefix",
        "language_revise.py",
        'return RunInterrupted(str(error), ordered_rows(tasks, prefix, str(error)))',
        'return RunInterrupted(str(error), ordered_rows(tasks, [], str(error)))',
        PUB + "watchdog_during_open_retains_prefix_for_retry",
    ),
    Fault(
        "publish-verdict-for-another-task",
        "language_revise.py",
        'agree(evidence.get("task", task_id) == task_id,',
        "agree(True,",
        PUB + "candidate_for_another_task_preserves_bound_prefix",
    ),
    Fault(
        "hash-null-candidate-as-value",
        "language_revise.py",
        "candidate_bytes not in (None, canonical(None))",
        "candidate_bytes is not None",
        PUB + "null_candidate_publishes_the_standalone_refusal",
    ),
    Fault(
        "require-completed-admission-on-stop",
        "language_revise.py",
        'require(failure is not None and failure["status"] == "stopped"',
        "require(False",
        PUB + "interrupted_admission_has_a_replayable_stop",
    ),
    Fault(
        "accept-unrecorded-stop",
        "language_revise.py",
        "and canonical(row) == disposition_path.read_bytes()",
        "",
        PUB + "operational_stop_binds_its_own_reason",
    ),
    Fault(
        "lose-producer-isolation",
        "language_revise.py",
        "candidate = learns(deepcopy(task),",
        "candidate = learns(task,",
        PUB + "labels_come_only_from_the_verdict",
    ),
    Fault(
        "omit-projected-scalar-rank",
        VERDICT + "scalar.py",
        '"surface_size": nodes(root)',
        '"surface_size": 0',
        GATE + "scalar_qualified_refuted_and_minimal",
    ),
    Fault(
        "skip-candidate-shape",
        VERDICT + "cli.py",
        'require(type(candidate) is dict, "candidate must be an object",',
        'require(True, "candidate must be an object",',
        PUB + "scalar_refusal_and_issue_evidence_for_subdomain",
    ),
    Fault(
        "erase-original-sorts",
        VERDICT + "original.py",
        '[p["kind"] for p in inputs] == [d["kind"] for d in task["domain"]]\n            and len(outputs) == 1 and outputs[0]["kind"] == task["output"]["kind"]',
        "True",
        PUB + "reissued_bool_table_requires_bool_original",
    ),
    Fault(
        "mask-protocol-error-leak",
        "language_revise.py",
        'if state["phase"] == "incomplete" and isinstance(last, dict):',
        "if isinstance(last, dict):",
        PUB + "protocol_error_preserves_only_committed_phase_reason",
    ),
    Fault(
        "false-module-digest",
        VERDICT + "cli.py",
        "loads[name] = digest(path.read_bytes())",
        "loads[name] = digest(name.encode())",
        PUB + "exact_imports_observed_after_positive_dispatch",
    ),
    Fault(
        "unchecked-endpoint-pin",
        VERDICT + "joint.py",
        'require(type(endpoint) is dict and {"path", "sha256"} <= endpoint.keys(),',
        "require(True,",
        PUB + "incomplete_joint_transport_is_a_checked_input_refusal",
    ),
)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def tree(root):
    return {str(p.relative_to(root)): sha(p.read_bytes()) for p in root.rglob("*") if p.is_file()}


def run_case(zal, case, log):
    result = subprocess.run(
        [sys.executable, "-B", "-m", "unittest", "-v", "-f", case],
        cwd=zal,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"},
    )
    log.write_bytes(result.stdout)
    return result.returncode, result.stdout.decode()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    seed_family = parser.add_mutually_exclusive_group()
    seed_family.add_argument("--seeds", action="store_true", help="Gemini rounds 10 and 12")
    seed_family.add_argument("--astra-seeds", action="store_true", help="Astra round 12")
    seed_family.add_argument("--selection-seeds", action="store_true", help="Family-template selection")
    parser.add_argument("--only", nargs="+")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    if not os.environ.get("PLG_NATIVE"):
        parser.error("set PLG_NATIVE to the executable used by the qualification suite")
    faults = (GEMINI_10 + GEMINI_12 if args.seeds else ASTRA_12
              if args.astra_seeds else SELECTION if args.selection_seeds else DEFECTS)
    if args.only:
        faults = [f for f in faults if f.name in args.only]
        if len(faults) != len(set(args.only)):
            parser.error("unknown fault name")
    out = args.out.resolve()
    out.mkdir(parents=True, exist_ok=True)
    results = []
    controls = {}
    with TemporaryDirectory() as scratch:
        root = Path(scratch) / "repo"
        for directory in (
            "integrations/zal",
            "tools/trace_game",
            "crates/zeno-fcis-loop-doors/src",
        ):
            shutil.copytree(
                ROOT / directory, root / directory, ignore=shutil.ignore_patterns("__pycache__")
            )
        before = tree(root)
        zal = root / "integrations/zal"
        for fault in faults:
            path = zal / fault.file
            original = path.read_bytes()
            row = {
                "name": fault.name,
                "test": fault.test,
                "source": fault.file,
                "original": sha(original),
                "caught": False,
            }
            try:
                if fault.test not in controls:
                    code, msg = run_case(zal, fault.test, out / (fault.name + "-control.log"))
                    controls[fault.test] = (
                        code == 0 and "Ran 1 test" in msg and msg.endswith("\nOK\n")
                    )
                if not controls[fault.test]:
                    raise ValueError("baseline failed")
                if original.count(fault.old.encode()) != 1:
                    raise ValueError("source anchor does not identify exactly one site")
                changed = original.replace(fault.old.encode(), fault.new.encode())
                compile(changed, str(path), "exec")
                path.write_bytes(changed)
                row["changed"] = sha(changed)
                code, msg = run_case(zal, fault.test, out / (fault.name + ".log"))
                method = fault.test.rsplit(".", 1)[-1]
                row["caught"] = (
                    code == 1
                    and ("FAIL: " + method + " (") in msg
                    and "AssertionError" in msg
                    and "ERROR:" not in msg
                    and "Ran 1 test" in msg
                )
            except SyntaxError as error:
                row["error"] = f"did not build: {error}"
            except ValueError as error:
                row["error"] = str(error)
            finally:
                path.write_bytes(original)
            row["restored"] = sha(path.read_bytes())
            row["tree_restored"] = tree(root) == before
            results.append(row)
            print(
                f"{fault.name} caught={row['caught']} restored={row['tree_restored']}", flush=True
            )
            (out / "results.json").write_text(json.dumps(results, indent=2) + "\n")
            if not row["tree_restored"]:
                break
    passes = sum(r["caught"] and r["tree_restored"] for r in results)
    print(f"{passes}/{len(faults)} assertion failures with exact restoration")
    return int(passes != len(faults))


if __name__ == "__main__":
    sys.exit(main())
