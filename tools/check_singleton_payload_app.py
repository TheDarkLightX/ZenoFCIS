#!/usr/bin/env python3
"""Qualify the restricted singleton-payload contract through normal consumers.

Run behind the heavy-work lock. This builds one generated app and runs bounded
program search. Multi-valued payloads are planted refusal controls.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import tomllib

ROOT = Path(__file__).resolve().parents[1]


def invoke(command, *, code=0, cwd=ROOT):
    result = subprocess.run([str(x) for x in command], cwd=cwd, text=True,
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if result.returncode != code:
        raise RuntimeError(f"{command}: exit {result.returncode}: {result.stdout}\n{result.stderr}")
    return json.loads(result.stdout)


def check(cli, directory):
    source = directory / "contract"
    shutil.copytree(ROOT / "examples/guide-counter", source)
    project = source / "project.zeno"
    original = project.read_text()
    lowered = original.replace("variant 150 107 Inc none;", "variant 150 107 Inc 109;")
    lowered += "\ntype 109 int IncrementPayload in 1..=1;\n"
    project.write_text(lowered)
    app = directory / "app"
    generated = directory / "generated"
    invoke([cli, "--no-kb", "generate", "contract", source, "--out", generated, "--format", "json"])
    review = invoke([cli, "--no-kb", "contract", "review", source, "--out", directory / "review.json", "--format", "json"])
    # Three states, two command constructors and two authorization contexts.
    if review["status"] != "reviewed" or review["summary"]["inputs"]["count"] != 3 * 2 * 2:
        raise RuntimeError(f"incomplete singleton review: {review}")
    program, candidate, receipt = [directory / p for p in ("program.zcve", "candidate.zcve", "receipt.json")]
    invoke([cli, "--no-kb", "contract", "export-program", source, "--out", program, "--format", "json"])
    search = invoke([cli, "--no-kb", "optimize", "--program", program,
                     "--candidate-out", candidate, "--receipt", receipt])
    if search["status"] != "improved":
        raise RuntimeError(f"fixture's bounded tag search did not complete: {search}")
    replay = invoke([cli, "transform", "replay", "--original", program, "--candidate", candidate,
                     "--receipt", receipt])
    if replay["status"] != "replayed":
        raise RuntimeError(f"tag search receipt did not replay: {replay}")
    subprocess.run([str(cli), "--no-kb", "new", str(app), "--contract", str(source), "--source", str(ROOT)],
                    cwd=ROOT, check=True)
    subprocess.run(["cargo", "+1.97.1", "test", "--manifest-path", str(app / "Cargo.toml"),
                    "--locked", "--offline", "-j", "4"], cwd=ROOT, check=True)
    package = tomllib.loads((app / "Cargo.toml").read_text())["package"]["name"]
    binary = Path(os.environ["CARGO_TARGET_DIR"]) / "debug" / package
    store = directory / "store.db"
    invoke([binary, "init", store, "--format", "json"])
    accepted = invoke([binary, "submit", store, "action=Inc", "authorized=true", "--format", "json"])
    if accepted["status"] != "committed" or accepted["state"]["value"] != 1:
        raise RuntimeError(f"lowered command did not commit: {accepted}")
    before = {str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in (store, Path(str(store) + ".submissions"))}
    invoke([binary, "submit", store, "action=Inc", "authorized=true", "payload=2", "--format", "json"], code=1)
    after = {str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in (store, Path(str(store) + ".submissions"))}
    if before != after:
        raise RuntimeError("a refused invented payload field wrote to the store")
    controls = []
    for label, control in (("multi-valued", lowered.replace("1..=1", "1..=2")),
                            ("boolean", lowered.replace("type 109 int IncrementPayload in 1..=1;", "type 109 bool IncrementPayload;"))):
        project.write_text(control)
        refused = invoke([cli, "generate", "contract", source, "--out", directory / label, "--format", "json"], code=1)
        if "PayloadDomainUnsupported" not in json.dumps(refused) or (directory / label).exists():
            raise RuntimeError(f"payload control did not refuse before output: {refused}")
        controls.append(label)
    project.write_text(lowered)
    return {"status": "passed", "review_inputs": 3 * 2 * 2, "search": search["status"],
            "receipt": replay["status"], "controls": controls + ["invented-payload-field"],
            "scope": "single-valued signed payloads lowered to canonical tags"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--keep", type=Path)
    args = parser.parse_args()
    subprocess.run(["cargo", "+1.97.1", "build", "-p", "zeno-fcis-cli", "-j", "4", "--locked", "--offline"], cwd=ROOT, check=True)
    cli = Path(os.environ["CARGO_TARGET_DIR"]) / "debug/zeno-fcis"
    if args.keep:
        args.keep.mkdir()
        result = check(cli, args.keep.resolve())
    else:
        with tempfile.TemporaryDirectory(prefix="singleton-payload-") as directory:
            result = check(cli, Path(directory))
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
