#!/usr/bin/env python3
"""Qualify the fixed-table example through the normal offline app factory.

Run under the host's heavy-work lock. CARGO_TARGET_DIR must be explicitly set;
all source copies, generated apps, test stores and logs remain in --out. This
checks one example, not dynamic keyed tables or arbitrary table expansions.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess

from app_factory import prepare_workspace
from cargo_source_scope import source_environment

ROOT = Path(__file__).resolve().parents[1]
CONTRACT = ROOT / "examples/contract-tables/library-limits"


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def need(condition, message):
    if not condition:
        raise RuntimeError(message)


def verify_manifest(app):
    manifest = json.loads((app / "app-manifest.json").read_text())
    for name, digest in manifest["files"].items():
        need(sha(app / name) == digest, "generated manifest drift: " + name)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cli", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--jobs", type=int, default=4, help="Cargo parallel jobs; caller adjustable")
    parser.add_argument("--timeout", type=float, default=3000,
                        help="Caller run budget in seconds per command; exhaustion fails the check")
    args = parser.parse_args()
    need(args.jobs > 0 and args.timeout > 0, "positive jobs and timeout required")
    out, cli = args.out.resolve(), args.cli.resolve()
    need(not out.exists(), "qualification output must be new")
    need(not out.is_relative_to(ROOT), "qualification output must be outside the source tree")
    need(bool(os.environ.get("CARGO_TARGET_DIR")), "set CARGO_TARGET_DIR explicitly")
    target = Path(os.environ["CARGO_TARGET_DIR"]).resolve()
    need(not target.is_relative_to(ROOT), "Cargo target must be outside the source tree")
    out.mkdir(parents=True)
    (out / "scratch").mkdir()
    env = dict(os.environ, CARGO_TARGET_DIR=str(target), CARGO_BUILD_JOBS=str(args.jobs),
               CARGO_NET_OFFLINE="true", ZENO_FCIS_COMMONS="", TMPDIR=str(out / "scratch"))
    # This lane deliberately makes no TCP claim.
    env.pop("APP_JOURNEY_TCP", None)
    env["INGRESS_TEST_MEMORY"] = "1"
    sources = ["site/factory/src/ui.rs", "site/public/zenoui/app-contract.js",
               "site/public/zenoui/ui-view.js", "site/public/zenoui/ui-renderer.js",
               "crates/zeno-fcis-cli/app-template/app.rs", "crates/zeno-fcis-cli/app-template/journey.rs",
               "tools/app_factory.py", "tools/zenoui.py", "tools/check_fixed_table_app.py",
               "site/tests/app-fixed-table.test.mjs", "site/tests/zenoui-fixed-table-native.test.mjs",
               "test-data/app-journeys/library-limits.json"]
    sources += [str(path.relative_to(ROOT)) for path in CONTRACT.rglob("*") if path.is_file()]
    pins = {name: sha(ROOT / name) for name in sources}
    report = {"status": "incomplete", "transport": "memory-http", "cli_sha256": sha(cli),
              "source_sha256": pins, "checks": [], "controls": []}

    def save():
        (out / "checks.json").write_text(json.dumps(report, indent=2) + "\n")

    def run(command, label, *, cwd=ROOT, environment=env, expected=0, marker=None, stdout=None, input=None):
        command = list(map(str, command))
        print(label + ": " + " ".join(command), flush=True)
        # A failed test may retain a PID-named store. Every command gets its
        # own temporary parent; evidence is retained even on failure.
        temporary = out / "scratch" / label
        temporary.mkdir()
        actual_env = dict(environment, TMPDIR=str(temporary))
        try:
            result = subprocess.run(command, cwd=cwd, env=actual_env, input=input,
                                    capture_output=True, text=True, timeout=args.timeout)
        except subprocess.TimeoutExpired as error:
            (out / (label + ".log")).write_bytes((error.stdout or b"") + (error.stderr or b""))
            report["checks"].append({"label": label, "command": command, "status": "timeout"})
            save()
            raise RuntimeError(label + ": run budget exhausted; incomplete") from error
        log = result.stdout + result.stderr
        (out / (label + ".log")).write_text(log)
        if stdout is not None:
            stdout.write_text(result.stdout)
        report["checks"].append({"label": label, "command": command, "cwd": str(cwd),
                                 "exit": result.returncode, "expected": expected, "marker": marker})
        save()
        need(result.returncode == expected and (marker is None or marker in log),
             f"{label}: expected exit {expected} and marker {marker!r}; see {label}.log")
        return result

    cargo = ["cargo", "+1.97.1"]
    app = out / "app"
    run([cli, "new", app, "--contract", CONTRACT, "--source", ROOT, "--app", "--scratch", out / "scratch"], "generate")
    verify_manifest(app)
    need((app / "app-checks/journey.json").read_bytes() == (ROOT / "test-data/app-journeys/library-limits.json").read_bytes(),
         "the authored journey was replaced by a genesis smoke test")
    app_env = source_environment(app, env)
    app_env["APP_JOURNEY_OUT"] = str(out / "journey.json")
    tests = [*cargo, "test", "--locked", "--offline", "-j", args.jobs]
    run([*tests, "--no-default-features"], "core", cwd=app, environment=app_env)
    journey = [*tests, "--all-features", "--test", "app_journey", "app_factory_journey", "--", "--exact", "--nocapture"]
    run(journey, "journey", cwd=app, environment=app_env, marker="1 passed")
    run(["node", "--test", ROOT / "site/tests/zenoui-fixed-table-native.test.mjs"], "native-capture",
        environment=dict(env, ZENO_FIXED_TABLE_APP=str(app)))
    for name in ["app-durable", "app-fixed-table"]:
        run(["node", "--experimental-vm-modules", ROOT / f"site/tests/{name}.test.mjs", out / "journey.json"], name)

    # Compile an actual changed native descriptor producer in an isolated site.
    # The production generator must reject its output before emitting assets.
    work = out / "native-control"
    work.mkdir()
    site = prepare_workspace(cli, work)
    native_env = source_environment(site, env)
    native_build = [*cargo, "build", "--locked", "--offline", "--manifest-path", site / "Cargo.toml",
                    "-p", "zeno-fcis-site-factory", "--bin", "ui_contract", "-j", args.jobs]
    oracle = target / "debug/ui_contract"
    producer = site / "factory/src/ui.rs"
    original_bytes = producer.read_bytes()
    original = original_bytes.decode("utf-8")
    anchor = '"index":index}));'
    need(original.count(anchor) == 1, "native row-index control anchor changed")
    run(native_build, "native-baseline-build", environment=native_env)
    run([*tests, "--manifest-path", site / "Cargo.toml", "-p", "zeno-fcis-site-factory", "--lib",
         "ui::tests::"], "native-table-test", environment=native_env,
        marker="authored_library_table_binds_native_positions_and_real_decisions ... ok")

    def capture(label, *, expected=0, marker=None):
        raw = out / (label + "-raw.json")
        run([oracle, CONTRACT], label + "-capture", stdout=raw)
        generated = out / (label + "-ui")
        run(["node", ROOT / "site/zenoui/generate.mjs", raw, CONTRACT / "ui.json", generated, app / "www/core.wasm"],
            label + "-admission", expected=expected, marker=marker)
        if expected:
            need(not generated.exists(), "bad coordinates emitted an application")

    capture("native-baseline")
    try:
        producer.write_text(original.replace(anchor, '"index":index + 1}));'))
        control = {"name": "native-row-index", "source": str(producer), "sha256": sha(producer)}
        report["controls"].append(control)
        run(native_build, "native-mutant-build", environment=native_env)
        capture("native-mutant", expected=1, marker="UiFixedTableFieldBinding")
    finally:
        producer.write_bytes(original_bytes)
    need(producer.read_bytes() == original_bytes, "native restoration differs")
    run(native_build, "native-restored-build", environment=native_env)
    capture("native-restored")
    control.update(killed=True, restored_sha256=sha(producer))

    # A wrong scoped policy write must be refused by the independent laws
    # through the real native Authority. This is an input control, separately
    # identified from the two compiled implementation controls.
    wrong = out / "wrong-row-contract"
    shutil.copytree(CONTRACT, wrong)
    policy = json.loads((wrong / "v2/policy.json").read_text())
    policy["cases"][4]["post"] = {"110": "member"}
    (wrong / "v2/policy.json").write_text(json.dumps(policy, indent=2) + "\n")
    values = json.dumps([["0", "0", "0", "0", "0", "0", "2", "150", "5", "3", "130"]])
    normal = json.loads(run([oracle, CONTRACT, "decisions"], "scoped-write-baseline", input=values).stdout)
    mutant = json.loads(run([oracle, wrong, "decisions"], "scoped-write-mutant", input=values).stdout)
    need(normal[0]["class"] == "Accept" and normal[0]["post"] == ["0", "0", "0", "0", "0", "3", "2"], "scoped baseline differs")
    need(mutant[0]["class"] == "Refused" and mutant[0]["post"] == [], "wrong scoped write admitted")
    report["controls"].append({"name": "wrong-scoped-write", "kind": "policy input", "result": mutant})

    # Compile a production snapshot defect in a copy of the generated app.
    # Native poststate remains right; HTTP row identity is wrong.
    specimen = out / "snapshot-control"
    shutil.copytree(app, specimen)
    control_env = source_environment(specimen, env)
    run(journey, "snapshot-baseline", cwd=specimen, environment=control_env, marker="1 passed")
    handler = specimen / "src/app.rs"
    original_bytes = handler.read_bytes()
    original = original_bytes.decode("utf-8")
    anchor = "hide(self.view(principal), &mut values);"
    need(original.count(anchor) == 1, "snapshot control anchor changed")
    try:
        handler.write_text(original.replace(anchor, "values.swap(0, 5);\n        " + anchor))
        control = {"name": "snapshot-row-swap", "source": str(handler), "sha256": sha(handler)}
        report["controls"].append(control)
        run([*tests, "--all-features", "--test", "app_journey", "--no-run"], "snapshot-mutant-build", cwd=specimen, environment=control_env)
        run(journey, "snapshot-mutant", cwd=specimen, environment=control_env, expected=101, marker="snapshot changed row identity")
    finally:
        handler.write_bytes(original_bytes)
    need(handler.read_bytes() == original_bytes, "snapshot restoration differs")
    run(journey, "snapshot-restored", cwd=specimen, environment=control_env, marker="1 passed")
    control.update(killed=True, restored_sha256=sha(handler))
    verify_manifest(specimen)
    verify_manifest(app)
    need(all(sha(ROOT / name) == digest for name, digest in pins.items()), "qualification sources changed while running")
    report["status"] = "passed"
    report["domain"] = "589824"
    report["scope"] = "one fixed-table app; native/Wasm checks, memory HTTP/SQLite restart/replay, mounted DOM fixture; no TCP, Chrome, dynamic pagination or release qualification"
    save()
    print("fixed-table application: PASS; " + str(out), flush=True)


if __name__ == "__main__":
    main()
