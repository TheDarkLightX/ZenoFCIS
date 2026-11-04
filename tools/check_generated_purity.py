#!/usr/bin/env python3
"""Check purity in an actual generated app, with resolver-override controls.

Run under the shared heavy-work lock: this builds the CLI and scoped checker.
All Cargo operations are offline. Temporary consumers use TMPDIR.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile

from resolved_purity import ResolvedChecker

ROOT = Path(__file__).resolve().parents[1]


def check(cli: Path, app: Path) -> dict:
    subprocess.run([str(cli), "--no-kb", "new", str(app), "--template", "durable-counter",
                    "--source", str(ROOT)], cwd=ROOT, check=True, stdout=subprocess.PIPE)
    files = [app / path for path in (
        "src/program.rs", "src/laws.rs", "synthesized/transition.rs")]
    checker = ResolvedChecker()
    checker.prepare()
    manifest = app / "Cargo.toml"
    original = manifest.read_text()

    def inspect(expected: bool) -> None:
        result = subprocess.run([str(cli), "purity", *(str(p) for p in files),
                                 "--format", "json"], cwd=app, text=True,
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        report = json.loads(result.stdout)
        scoped = checker.check(files)
        for name, code, value in (("cli", result.returncode, report),
                                  ("scoped checker", 0 if scoped["status"] == "clean" else 1, scoped)):
            if expected:
                if code != 0 or value["status"] != "clean":
                    raise RuntimeError(f"generated app {name} refused: {value}")
            elif code == 0 or not any(f["rule"] == "resolution-attribute" for f in value["findings"]):
                raise RuntimeError(f"{name} did not detect planted resolver override: {value}")

    inspect(True)
    prefix, patch = original.split("\n[patch.crates-io]\n")
    controls = {
        "other-tree": original.replace("/crates/zeno-fcis-value", "/other/zeno-fcis-value"),
        "renamed-package": original.replace("zeno-fcis-value = { path", "renamed = { path"),
        "extra-package": original + 'rand = { path = "/other/rand" }\n',
        "missing-package": prefix + "\n[patch.crates-io]\n" +
            "\n".join(line for line in patch.splitlines() if not line.startswith("zeno-fcis-value =")) + "\n",
        "other-registry": original.replace("[patch.crates-io]", "[patch.other]"),
        "replace": original + '\n[replace]\n"foo:1.0.0" = { path = "/other/foo" }\n',
    }
    try:
        for name, control in controls.items():
            if control == original:
                raise RuntimeError(f"unplanted control: {name}")
            manifest.write_text(control)
            inspect(False)
    finally:
        manifest.write_text(original)
    inspect(True)
    return {"status": "passed", "manifest_sha256": hashlib.sha256(original.encode()).hexdigest(),
            "entry_points": ["zeno-fcis purity", "resolved-purity"],
            "controls": list(controls)}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cli", type=Path, help="use this already-built CLI")
    args = parser.parse_args()
    if args.cli is None:
        subprocess.run(["cargo", "+1.97.1", "build", "-p", "zeno-fcis-cli", "-j", "4",
                        "--locked", "--offline"], cwd=ROOT, check=True)
        args.cli = Path(os.environ.get("CARGO_TARGET_DIR", ROOT / "target")) / "debug/zeno-fcis"
    with tempfile.TemporaryDirectory(prefix="generated-purity-") as directory:
        print(json.dumps(check(args.cli.resolve(), Path(directory) / "app"), sort_keys=True))


if __name__ == "__main__":
    main()
