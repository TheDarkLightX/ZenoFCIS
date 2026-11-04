#!/usr/bin/env python3
"""Qualify the restricted singleton-payload contract through normal consumers.

Run behind the heavy-work lock. This builds signed and unsigned generated apps
in separate targets and runs bounded program search for each. Multi-valued
payloads and a tampered receipt are planted refusal controls.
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


def check(cli, directory, *, unsigned=False):
    source = directory / "contract"
    shutil.copytree(ROOT / "examples/guide-counter", source)
    project = source / "project.zeno"
    original = project.read_text()
    lowered = original.replace("variant 150 107 Inc none;", "variant 150 107 Inc 109;")
    domain = f"{2**128 - 1}..={2**128 - 1}" if unsigned else "1..=1"
    declaration = f"type 109 {'u128' if unsigned else 'int'} IncrementPayload in {domain};"
    lowered += f"\n{declaration}\n"
    project.write_text(lowered)
    app = directory / "app"
    generated = directory / "generated"
    invoke([cli, "--no-kb", "generate", "contract", source, "--out", generated, "--format", "json"])
    inverse = "SINGLETON_UNSIGNED_PAYLOADS" if unsigned else "SINGLETON_PAYLOADS"
    if inverse not in (generated / "src/v2_contract.rs").read_text():
        raise RuntimeError(f"generated source lost the typed inverse: {inverse}")
    review = invoke([cli, "--no-kb", "contract", "review", source, "--out", directory / "review.json", "--format", "json"])
    # Three states, two command constructors and two authorization contexts.
    if (review["status"] != "reviewed"
            or review["summary"]["inputs"] != {"construction": "full-domain", "count": 3 * 2 * 2}
            or review["summary"]["refusals"]["count"] != 0
            or review["summary"]["examples"]["disagreements"] != 0):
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
    forged = json.loads(receipt.read_text())
    forged["inputs_checked"] -= 1
    forged_path = directory / "tampered-receipt.json"
    forged_path.write_text(json.dumps(forged, indent=2) + "\n")
    refused = invoke([cli, "transform", "replay", "--original", program, "--candidate", candidate,
                      "--receipt", forged_path], code=1)
    if refused["status"] != "replay-mismatch":
        raise RuntimeError(f"tampered receipt did not reach replay comparison: {refused}")
    (directory / "tampered-receipt-result.json").write_text(json.dumps(refused, indent=2) + "\n")
    subprocess.run([str(cli), "--no-kb", "new", str(app), "--contract", str(source), "--source", str(ROOT)],
                    cwd=ROOT, check=True)
    target = Path(os.environ["CARGO_TARGET_DIR"]) / ("singleton-unsigned" if unsigned else "singleton-signed")
    subprocess.run(["cargo", "+1.97.1", "test", "--manifest-path", str(app / "Cargo.toml"),
                    "--locked", "--offline", "-j", "4"], cwd=ROOT, check=True,
                   env={**os.environ, "CARGO_TARGET_DIR": str(target)})
    package = tomllib.loads((app / "Cargo.toml").read_text())["package"]["name"]
    binary = target / "debug" / package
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
    for label, control in (("multi-valued", lowered.replace(domain, f"0..={2**128 - 1}" if unsigned else "1..=2")),
                            ("boolean", lowered.replace(declaration, "type 109 bool IncrementPayload;"))):
        project.write_text(control)
        refused = invoke([cli, "generate", "contract", source, "--out", directory / label, "--format", "json"], code=1)
        if "PayloadDomainUnsupported" not in json.dumps(refused) or (directory / label).exists():
            raise RuntimeError(f"payload control did not refuse before output: {refused}")
        controls.append(label)
    if unsigned:
        project.write_text(lowered + "\nfield 131 102 retained_payload 109;\n")
        refused = invoke([cli, "generate", "contract", source, "--out", directory / "runtime-u128",
                          "--format", "json"], code=1)
        if "U128RequiresPolicy4" not in json.dumps(refused) or (directory / "runtime-u128").exists():
            raise RuntimeError(f"runtime U128 bypassed typed admission: {refused}")
        controls.append("runtime-u128-requires-policy4")
    project.write_text(lowered)
    return {"status": "passed", "review_inputs": 3 * 2 * 2, "search": search["status"],
            "receipt": replay["status"], "controls": controls + ["invented-payload-field", "tampered-receipt"],
            "scope": "single-valued unsigned payload at u128 MAX" if unsigned else "single-valued signed payload"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--keep", type=Path)
    args = parser.parse_args()
    subprocess.run(["cargo", "+1.97.1", "build", "-p", "zeno-fcis-cli", "-j", "4", "--locked", "--offline"], cwd=ROOT, check=True)
    cli = Path(os.environ["CARGO_TARGET_DIR"]) / "debug/zeno-fcis"
    if args.keep:
        args.keep.mkdir()
        directory = args.keep.resolve()
        result = []
        for name, unsigned in (("signed", False), ("unsigned", True)):
            (directory / name).mkdir()
            result.append(check(cli, directory / name, unsigned=unsigned))
    else:
        with tempfile.TemporaryDirectory(prefix="singleton-payload-") as directory:
            root = Path(directory)
            result = []
            for name, unsigned in (("signed", False), ("unsigned", True)):
                (root / name).mkdir()
                result.append(check(cli, root / name, unsigned=unsigned))
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
