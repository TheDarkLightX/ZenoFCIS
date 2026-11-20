"""Freeze specifications for the registered Boolean trial, then run as a separate command."""
import argparse
import ast
from copy import deepcopy
from hashlib import file_digest
from importlib.util import resolve_name
from itertools import permutations, product
from pathlib import Path
import platform
import secrets
import subprocess
import sys
from time import monotonic, process_time

from language_offer import claim_argument, refuse
from language_credit import POLICY
from language_io import atomic_bytes, decode, publish
from language_learn import NATIVE_MAX_CELLS, NATIVE_MAX_WORK, Native
from language_revise import (base_rows, commit_state, key, load_issue, open_session, project_feedback,
                             read, results, state_at, task_feedback)
from language_selection import (BOOLEAN_BANK_NODES, BOOLEAN_BODY_NODES, BOOLEAN_SLOTS,
    BOOLEAN_SURFACE_NODES, boolean_pairs, canonical, choose, development_bank, digest, greedy, random_order)
from problem_language import (MAX_EXPANDED_DEPTH, MAX_EXPANDED_NODES, ORDER, PROFILE, SCHEMA, THEORY,
                              Refusal, admit, chart, observe, require)

REPO = Path(__file__).resolve().parents[2]
PUBLIC = REPO / "docs/benchmarks/published-corpus"
SEED = "zal/plg/spec-template/1/2026-11-18"
# One singleton and one ordered two-port clause use all three independent inputs.
ROWS = tuple(product((False, True), repeat=3))
BOOL = {"kind": "Bool"}
PORTS = [{"name": f"v{i}", "domain": BOOL} for i in range(len(ROWS[0]))]
TEMPLATES = {"gated_union": ("and", "or"), "union_of_gate": ("or", "and")}
EXPOSURE = "Public circuit benchmark used for development only. Prior exposure cannot be ruled out."
# The first registration issues an initial attempt and one revision per arm.
REGISTERED_ATTEMPTS = 2
# At most two definitions * every ordered pair of leaves for every row,
# plus each call's collision and intervention over the expanded root.
AUDIT = len(ROWS) * (BOOLEAN_SLOTS * len(PORTS) ** BOOLEAN_SLOTS * BOOLEAN_BODY_NODES
                     + 2 * BOOLEAN_SLOTS * BOOLEAN_BANK_NODES)


def pin(path):
    with path.open("rb") as f:
        return {"path": path.name, "sha256": file_digest(f, "sha256").hexdigest()}


def base_language():
    return {"schema": SCHEMA, "profile": PROFILE, "types": ["Bool"], "literals": [],
            "operators": ["and", "or", "not"], "definitions": [],
            "grammar": {"start": "Bool", "surface_nodes": BOOLEAN_SURFACE_NODES, "order": ORDER}}


def vector_key(table):
    """Drop inessential inputs, then minimize over permutations of survivors."""
    active = [i for i in range(len(ROWS[0]))
              if any(table[row] != table[(*row[:i], not row[i], *row[i + 1:])] for row in ROWS)]
    declared = tuple(product((False, True), repeat=len(active)))
    vectors = []
    for ordered in permutations(active):
        v = []
        for row in declared:
            full = dict(zip(ordered, row))
            v.append(int(table[tuple(full.get(i, False) for i in range(len(ROWS[0])))]))
        vectors.append(tuple(v))
    return [len(active), list(min(vectors))]


def public_catalogue():
    manifest = read(PUBLIC / "manifest.json")
    # The public source index is larger than an individual door document, but
    # is checked against the separately frozen public inventory and source pins.
    import json
    sources = json.loads((PUBLIC / "sources.json").read_bytes())
    dev = []
    for case in sources["cases"]:
        if case["nvars"] != len(PORTS) or len(case["outputs"]) != 1:
            continue
        bits = case["truth_signatures"][0]
        table = {row: bits[sum(int(b) << i for i, b in enumerate(row))] == "1" for row in ROWS}
        dev.append({"id": case["id"], "family": case["family"], "truth_key": vector_key(table),
                    "sha256": manifest["cases"][case["id"]]["sha256"],
                    "template_id": "public_lineage_unavailable"})
    require(dev, "development interface is missing")
    return sorted(dev, key=lambda item: item["id"])


def generate_specs(dev):
    occupied = {key(item["truth_key"]) for item in dev}
    quarantined = {item["template_id"] for item in dev}
    families = {}
    for family, (outer, inner) in sorted(TEMPLATES.items()):
        cases = []
        # Every polarity vector is a sibling from the same parent template.
        # The fixed seed scales only the sorted permutation schedule.
        for signs in ROWS:
            seed = key([SEED, family, signs])
            order = min(permutations(range(len(PORTS))), key=lambda p: key([seed, p]))
            x, y, z = (["not", ["port", i]] if neg else ["port", i] for i, neg in zip(order, signs))
            ast = [outer, x, [inner, y, z]]
            table = {row: observe(ast, row)[1] for row in ROWS}
            truth = vector_key(table)
            identity = family + "_" + "".join(str(int(s)) for s in signs)
            exclusion = ("template-quarantine" if family in quarantined else
                         "permutation-equivalent-specification" if key(truth) in occupied else None)
            cases.append({"id": identity, "family": family,
                          "lineage": {"template_id": family, "seed": seed, "parent": family + "_v1"},
                           "expression": ast, "truth_key": truth, "eligible": exclusion is None,
                          "exclusion": exclusion})
            occupied.add(key(truth))
        require(any(c["eligible"] for c in cases), f"{family}: no independent specification")
        quarantined.add(family)
        families[family] = {"schema": "zal/language-specifications/1", "family": family,
                            "generator_seed": SEED, "cases": cases}
    return families


def python_sources():
    """Close the local import graph, including lazy imports and package initializers."""
    root = Path(__file__).resolve().parent
    seen = set()

    def collect(path):
        if path in seen:
            return
        seen.add(path)
        package = ".".join(path.relative_to(root).parts[:-1])
        for node in ast.walk(ast.parse(path.read_bytes(), filename=str(path))):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    module(alias.name)
            elif isinstance(node, ast.ImportFrom):
                name = node.module or ""
                if node.level:
                    name = resolve_name("." * node.level + name, package)
                module(name)
                for alias in node.names:
                    module(f"{name}.{alias.name}")

    def module(name):
        path = root
        for part in name.split("."):
            path = path / part
            initializer = path / "__init__.py"
            if initializer.is_file():
                collect(initializer)
            elif path.with_suffix(".py").is_file():
                collect(path.with_suffix(".py"))
                break
            elif not path.is_dir():
                break

    for entry in ("language_trial", "language_revise", "shift_family"):
        module(entry)
    # zal_notation.lenses loads this fixed source by path, not an import statement.
    collect(root / "finite_library" / "prototype.py")
    # ladder reads its registry and finite_resources imports the trace tool using a search-path entry.
    return seen | {root / "ladder_en.json", REPO / "tools/trace_game/resource_policy.py"}


def bound_sources():
    files = python_sources()
    for crate in ("zeno-fcis-cli", "zeno-fcis-loop-doors", "zeno-fcis-synthesis"):
        files.update((REPO / "crates" / crate / "src").rglob("*.rs"))
    files.update(REPO / n for n in ("Cargo.toml", "Cargo.lock", "rust-toolchain.toml"))
    return {p.relative_to(REPO).as_posix(): pin(p)["sha256"] for p in sorted(files)}


def freeze(directory, executable=None):
    refuse("transfer scoring")


def _experimental_freeze(directory, executable=None, *, deadline):
    require(type(deadline) is int and deadline > 0, "trial deadline must be a positive number of seconds")
    directory.mkdir()
    dev = public_catalogue()
    groups = generate_specs(dev)
    family_pins = {}
    for name, group in groups.items():
        path = directory / f"{name}.json"
        publish(path, group)
        family_pins[name] = pin(path)
    publish(directory / "development-specs.json", dev)
    publish(directory / "source-pins.json", bound_sources())
    seed = digest(b"zal/plg/random/1/" + pin(PUBLIC / "manifest.json")["sha256"].encode("ascii"))
    count, _ = chart(base_language(), ["Bool"] * len(PORTS))
    roots = sum(count("Bool", n) for n in range(1, BOOLEAN_BANK_NODES + 1))
    reasons = {
        "surface_nodes": (BOOLEAN_SURFACE_NODES, "Two binary calls plus their three leaves."),
        "body_nodes": (BOOLEAN_BODY_NODES, "Two formals, one unary negation and one binary node."),
        "definitions": (BOOLEAN_SLOTS, "Minimum matched slots that distinguish joint choice from greedy."),
        "expanded_nodes": (MAX_EXPANDED_NODES, "Native admitted finite-program node profile."),
        "expanded_depth": (MAX_EXPANDED_DEPTH, "Native expression parser depth ceiling."),
        "rows": (len(ROWS), "All Boolean assignments of the declared input ABI."),
        "roots": (roots, "Typed syntax count through the seven-node development bank cut."),
        "attempts": (REGISTERED_ATTEMPTS, "Initial language and one revision at equal arm allocation."),
        "native_work": (NATIVE_MAX_WORK, "Inherited aggregate learn work allowance per arm/task."),
        "native_cells": (NATIVE_MAX_CELLS, "Inherited aggregate learn cells allowance per arm/task."),
        "audit_steps": (AUDIT, "All ordered direct wirings, collisions and interventions at the fixed shapes."),
        "deadline": (deadline, "Caller-issued whole-invocation reservation in seconds."),
    }
    limits = {k: {"value": v, "unit": k, "basis": "registered profile", "reason": why,
                  "evidence": "language_trial.py and native learn/containment source"} for k, (v, why) in reasons.items()}
    # Raw denominators include every case, even when a duplicate earns no credit.
    raw_tasks = sum(len(group["cases"]) for group in groups.values())
    comparison_arms = 5  # Generated, random winner, first random draw, greedy and base.
    development_controls = 5  # Generated, random, greedy, blind and verdict-only.
    preparation_allocations = {
        "base_development_tasks": len(dev),
        "development_candidate_tasks": len(dev) * REGISTERED_ATTEMPTS * development_controls,
        "bank_roots_per_proposal": roots,
        "confirmation_tasks": raw_tasks * comparison_arms,
        "fresh_replay_tasks": raw_tasks * comparison_arms,
    }
    plan = {"schema": "zal/language-trial/1", "seed": SEED, "random_seed": seed,
             "families": family_pins, "development": pin(directory / "development-specs.json"),
            "native_sha256": pin(executable)["sha256"] if executable else None,
            "source_pins": pin(directory / "source-pins.json"), "limits": limits,
            "public_index": pin(PUBLIC / "manifest.json"), "public_sources": pin(PUBLIC / "sources.json"),
            "execution_counts": preparation_allocations, "exposure": EXPOSURE, "plan_only": "The freeze evaluates specifications and does not start a method."}
    publish(directory / "registration.json", plan)
    return {"registration": pin(directory / "registration.json"), "families": family_pins,
            "eligible": {f: sum(c["eligible"] for c in g["cases"]) for f, g in groups.items()},
            "development_count": len(dev), "bank_roots": roots}


def verified(directory, pin_value):
    path = directory / pin_value["path"]
    require(pin(path) == pin_value, f"changed trial input {path.name}", "different-problem")
    return read(path)


def prepare_inputs(frozen, directory, executable, registration):
    public, private = directory / "public", directory / "private"
    public.mkdir()
    private.mkdir(mode=0o700)
    # This nonce opens a sealed-set commitment once. Its randomness has no
    # influence on template choices, arm selection or score.
    nonce = secrets.token_hex(32)
    caps = registration["limits"]
    tool = public / "zeno-fcis"
    import shutil
    shutil.copyfile(executable, tool)
    tool.chmod(0o700)
    native = Native(tool, directory / "preparation", caps["deadline"]["value"])
    base = base_language()

    def write_task(parent, case, original, metadata):
        test = parent / "test.json"
        abi = [BOOL] * len(PORTS)
        return {"id": case["id"], "family": case["family"], "lineage": metadata,
                "domain": abi, "ports": PORTS, "output": BOOL, "test": pin(test),
                "adapter": {"kind": "learn", "width": "i128", "original": pin(original),
                            "initial_ordinals": [0, len(ROWS) - 1]}}

    for parent in (public, private):
        publish(parent / "test.json", {"schema": "zal/language-test/1", "kind": "learn", "relation": "exact"})
    development = []
    for case in verified(frozen, registration["development"]):
        historical = public / f'{case["id"]}.i64'
        old = PUBLIC / "originals" / f'{case["id"]}.zcve'
        require(pin(old)["sha256"] == case["sha256"], "public original pin mismatch")
        atomic_bytes(historical, old.read_bytes())
        rc, report = native.run("loop", "evaluate", "--original", historical, "--original-values",
                                "--historical", "--input=" + ",".join("0" for _ in PORTS))
        require(rc == 0 and report["status"] == "evaluated", "public historical bridge unavailable", "stopped")
        program = report["detail"]["current_program"]
        require(program["inputs"] == [BOOL] * len(PORTS) and program["outputs"] == [BOOL]
                and all(node[0] in ("Input", "Bool", "And", "Not", "Select") for node in program["nodes"]),
                "public original leaves the registered Boolean bridge", "different-problem")
        current = public / f'{case["id"]}.zcve'
        encode(native, public / f'{case["id"]}.program.json', current, program)
        rows = {}
        for row in ROWS:
            h = native.label(historical, case["sha256"], row, "Bool", historical=True)
            require(h == native.label(current, pin(current)["sha256"], row, "Bool"),
                    "historical bridge full-domain disagreement", "trusted-disagreement")
            rows[row] = h
        require(vector_key(rows) == case["truth_key"], "public specification differs from bytes",
                "trusted-disagreement")
        task = write_task(public, case, current, {"template_id": case["template_id"]})
        task["adapter"]["historical"] = pin(historical)
        development.append(task)

    held, eligible = [], []
    # Encoding frozen specifications is issuer preparation; none of this
    # directory is available to the session's development task reader.
    private_native = Native(tool, private / "issuer", caps["deadline"]["value"])
    for family_pin in registration["families"].values():
        group = verified(frozen, family_pin)
        for case in group["cases"]:
            original = private / f'{case["id"]}.zcve'
            encode(private_native, private / f'{case["id"]}.program.json', original, abi_program(case["expression"]))
            original_key = pin(original)["sha256"]
            native_rows = {row: private_native.label(original, original_key, row, "Bool") for row in ROWS}
            require(all(native_rows[row] == observe(case["expression"], row)[1] for row in ROWS)
                    and vector_key(native_rows) == case["truth_key"],
                    "held-out ABI encoding differs from the frozen specification", "trusted-disagreement")
            held.append(write_task(private, case, original, case["lineage"]))
            if case["eligible"]:
                eligible.append(case["id"])
    manifest = private / "manifest.json"
    publish(manifest, {"schema": "zal/language-tasks/1", "tasks": held,
                       "eligible": eligible, "lineage_excluded": []})
    opening = private / "opening.json"
    publish(opening, {"schema": "zal/language-confirmation/1", "nonce": nonce, "manifest": pin(manifest)})

    docs = {"test": read(public / "test.json"),
            "dev": {"schema": "zal/language-tasks/1", "tasks": development},
            "base": base, "profile": {"schema": PROFILE, "ports": PORTS,
            "operators": base["operators"], "literals": [], "theory": THEORY},
            "credit": {"schema": "zal/language-credit/1", "policy": POLICY, "enabled": True},
            "limits": caps, "arms": {"schema": "zal/language-arms/1", "feedback": "full",
                                  "seed": registration["random_seed"], "slots": ["f0", "f1"]}}
    for k, v in docs.items():
        publish(public / f"{k}.json", v)
    issue = public / "issue.json"
    publish(issue, {"schema": "zal/language-issue/1", "class_id": "boolean_transfer",
                    "question": "Which expression gives the required Boolean result?",
                    "adapter": "learn", "sealed_commitment": key([nonce, pin(manifest)["sha256"]]),
                    "tools": [pin(tool)], **{k: pin(public / f"{k}.json") for k in docs}})
    return issue, opening


def abi_program(expression):
    nodes = []

    def emit(e):
        if e[0] == "port":
            instruction = ["Input", e[1]]
        elif e[0] == "or":
            # Native finite ABI expresses or by strict De Morgan operations.
            return emit(["not", ["and", ["not", e[1]], ["not", e[2]]]])
        else:
            instruction = [e[0].title(), *(emit(child) for child in e[1:])]
        if instruction in nodes:
            return nodes.index(instruction)
        nodes.append(instruction)
        return len(nodes) - 1

    root = emit(expression)
    return {"inputs": [BOOL] * len(PORTS), "outputs": [BOOL], "nodes": nodes, "roots": [root]}


def encode(native, source, target, value):
    publish(source, value)
    rc, report = native.run("loop", "encode", "--program", source, "--out", target)
    require(rc == 0 and target.is_file(), f"native encoding failed: {report['status']}", "stopped")


def select_arms(context, state, directory, *, session=None):
    refuse("automatic completion")


def _experimental_select_arms(context, state, directory, *, session=None):
    baseline = base_rows(session, state)
    directory.mkdir()
    base = context["base"]
    cut = base["grammar"]["surface_nodes"]
    native_cap = context["limits"]["native_work"]
    pool, pairs = boolean_pairs()
    random = random_order(pairs, context["arms"]["seed"])
    require(bool(random), "empty matching pool")
    submissions = min(context["limits"]["attempts"], len(pairs))
    controls = {r["task"]: r for r in baseline}
    require(any(r["status"] == "found" for r in controls.values()),
            "public development calibration has no qualified baseline", "stopped")
    libraries = {"base": base}
    ledger = {}
    for arm in ("generated", "random", "greedy", "blind", "verdict"):
        mode = arm if arm in ("blind", "verdict") else "full"
        records, attempted, outcome = task_feedback(baseline), [], []
        for n in range(submissions):
            start_cpu, start_wall = process_time(), monotonic()
            feedback = project_feedback(mode, records)
            bank, prep = ([], {})
            if mode == "full" and arm != "random":
                bank, prep = development_bank(deepcopy(base), deepcopy(context["profile"]), deepcopy(feedback),
                    context["limits"]["roots"], BOOLEAN_BANK_NODES)
            available = [p for p in pairs if p not in attempted]
            if arm == "random":
                candidate = random[n]
            elif arm == "greedy":
                candidate = greedy(pool, pairs, bank, cut)
                if candidate in attempted:
                    break
            elif arm == "blind" and n:
                candidate = min(available, key=canonical)
            else:
                candidate = choose(available, bank, cut)
            require(candidate is not None, f"unavailable {arm} library", "stopped")
            attempted.append(candidate)
            model = admit({**base, "definitions": list(candidate)}, context["profile"], context["limits"], base)
            evaluated = results(context, model, context["tasks"], directory / f"{arm}-{n}", controls)
            records = task_feedback(evaluated, records)
            losses = sum(controls[r["task"]]["status"] == "found" and r["status"] != "found" for r in evaluated)
            newly = sum(controls[r["task"]]["status"] != "found" and
                        r.get("credit", {}).get("status") == "credited" for r in evaluated)
            work = sum(r["native_work"] if r["status"] == "found" else native_cap for r in evaluated)
            outcome.append({"model": model, "lost": losses, "newly_credited": newly, "capped_work": work,
                            "bank": key(bank), "preparation": prep, "replayed_rows": evaluated,
                            "feedback_received": feedback,
                            "cpu_seconds": process_time() - start_cpu, "wall_seconds": monotonic() - start_wall})
        require(outcome, f"no evaluated {arm} library", "stopped")
        if arm in ("generated", "random", "greedy"):
            candidates = [r for r in outcome if not r["lost"]]
            libraries[arm] = min(candidates, key=lambda r: (-r["newly_credited"], r["capped_work"],
                                canonical(r["model"])))["model"] if candidates else base
        if arm == "random":
            libraries["first_random"] = outcome[0]["model"]
        ledger[arm] = outcome
    publish(directory / "development-selection.json", ledger)
    return libraries


def run(frozen, executable, directory, registration_sha256):
    refuse("automatic completion")


def _experimental_run(frozen, executable, directory, registration_sha256):
    path = frozen / "registration.json"
    require(pin(path)["sha256"] == registration_sha256, "registration changed", "different-problem")
    registration = read(path)
    require(registration["native_sha256"] == pin(executable)["sha256"], "native executable differs from freeze",
            "different-problem")
    # The source pin list includes the implementation of the splitter and
    # all method code. Recalculate before any child process can open inputs.
    import json
    source_path = frozen / registration["source_pins"]["path"]
    require(pin(source_path) == registration["source_pins"] and
            json.loads(source_path.read_bytes()) == bound_sources(), "registered method source changed",
            "different-problem")
    require(pin(PUBLIC / "manifest.json") == registration["public_index"] and
            pin(PUBLIC / "sources.json") == registration["public_sources"], "public development inventory changed")
    dev = verified(frozen, registration["development"])
    require({name: verified(frozen, item) for name, item in registration["families"].items()} == generate_specs(dev),
            "specification lineage or filtering differs", "different-problem")
    directory.mkdir()
    issue_path, opening = prepare_inputs(frozen, directory, executable, registration)
    session = directory / "session"
    comparison = directory / "comparison"
    stage = directory / "stages"
    stage.mkdir()

    def child(name, script, *args, accepted=(0,)):
        proc = subprocess.run([sys.executable, "-B", str(Path(__file__).with_name(script)),
                               name, *map(str, args)], capture_output=True, check=False)
        atomic_bytes(stage / f"{name}.stdout", proc.stdout)
        atomic_bytes(stage / f"{name}.stderr", proc.stderr)
        publish(stage / f"{name}.exit.json", proc.returncode)
        if proc.returncode == 3:
            raise Refusal(f"{name}: {decode(proc.stdout).get('reason', 'child disagreement')}", "trusted-disagreement")
        require(proc.returncode in accepted, f"{name} stage exited {proc.returncode}", "stopped")
        return decode(proc.stdout)

    # The selector process has no path to the private opening in its arguments,
    # packet or declared dependencies. Native evaluators run in separate children.
    child("develop", "language_trial.py", "--experimental", "--issue", issue_path, "--session", session,
          "--out", directory / "development-runs")
    result = child("confirm", "language_revise.py", "--session", session, "--private", opening,
                   "--out", comparison, accepted=(0, 1))
    replayed = child("replay", "language_revise.py", "--receipt", comparison / "receipt.json",
                     "--private", opening)
    return {**result, "replay": replayed, "exposure": EXPOSURE}


def develop(issue_path, session, out):
    refuse("automatic completion")


def _experimental_develop(issue_path, session, out):
    context = load_issue(issue_path)
    start = monotonic()
    opened = open_session(context, session, context["plan"]["plan_sha256"])
    require(opened["status"] == "opened", opened.get("reason", "base run refused"), opened["status"])
    state = state_at(session)
    publish(session / "calibration.json",
            {"machine": platform.platform(), "base_wall_seconds": str(monotonic() - start),
             "limits": context["plan"]["allocations"], "exposure": EXPOSURE})
    libraries = select_arms(context, state, out, session=session)
    publish(session / "libraries.json", libraries)
    state.update(phase="sealed", arms_key=key(libraries))
    commit_state(session, state, {"status": "sealed", "arms": state["arms_key"]})
    return {"status": "sealed", "arm_keys": {name: key(lib) for name, lib in libraries.items()},
            "opened_inputs": context["reader"].opened}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="command", required=True)
    freeze_cmd = sub.add_parser("freeze")
    freeze_cmd.add_argument("--out", type=Path, required=True)
    freeze_cmd.add_argument("--native", type=Path)
    run_cmd = sub.add_parser("run")
    run_cmd.add_argument("--frozen", type=Path, required=True)
    run_cmd.add_argument("--native", type=Path, required=True)
    run_cmd.add_argument("--out", type=Path, required=True)
    run_cmd.add_argument("--experimental", action="store_true")
    run_cmd.add_argument("--registration-sha256", required=True)
    dev_cmd = sub.add_parser("develop")
    dev_cmd.add_argument("--issue", type=Path, required=True)
    dev_cmd.add_argument("--session", type=Path, required=True)
    dev_cmd.add_argument("--out", type=Path, required=True)
    dev_cmd.add_argument("--experimental", action="store_true")
    for cmd in (freeze_cmd, run_cmd, dev_cmd):
        claim_argument(cmd)
    try:
        args = p.parse_args()
        refuse("transfer scoring" if args.command == "freeze" else "automatic completion")
    except Refusal as error:
        print(canonical({"status": error.status, "reason": str(error)}).decode("ascii"), end="")
        return 2


if __name__ == "__main__":
    sys.exit(main())
