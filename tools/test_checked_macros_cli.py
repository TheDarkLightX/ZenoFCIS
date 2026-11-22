"""Exercise discovery and receipt replay on the sixteen development programs only.

Run from repo/ with --cli. Pass a new --out path to retain evidence on disk.
"""
from __future__ import annotations
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile
import time

DEVELOPMENT = Path("crates/zeno-fcis-cli/tests/fixtures/i128-door-programs")
EXPECTED_PROGRAMS = 16
EXPECTED_EXPANDED = 504
EXPECTED_SURFACE = 435
EXPECTED_DEFINITIONS = 9


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cli", required=True)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    cli = str(Path(args.cli).resolve())
    if args.out is not None:
        qualify(cli, args.out)
    else:
        with tempfile.TemporaryDirectory(prefix="zeno-fcis-checked-macros-") as scratch:
            qualify(cli, Path(scratch) / "evidence")


def qualify(cli: str, out: Path) -> None:
    assert not out.exists(), "evidence output must be new"
    programs = sorted(DEVELOPMENT.glob("*.zcve"))
    assert len(programs) == EXPECTED_PROGRAMS
    commands = []

    def run(*arguments, status=None, code=0):
        started = time.monotonic()
        proc = subprocess.run([cli, "--no-kb", "transform", *map(str, arguments)],
                              capture_output=True, text=True, timeout=60)
        row = {"argv": list(map(str, arguments)), "code": proc.returncode,
               "seconds": time.monotonic() - started, "stdout": proc.stdout, "stderr": proc.stderr}
        commands.append(row)
        assert proc.returncode == code, row
        report = json.loads(proc.stdout)
        if status:
            assert report["status"] == status, report
        return report

    discovery = run("discover", *[a for p in programs for a in ("--program", p)], "--out", out,
                    status="discovered")["detail"]
    assert (discovery["expanded_nodes"], discovery["surface_nodes"], discovery["definition_nodes"]) == (
        EXPECTED_EXPANDED, EXPECTED_SURFACE, EXPECTED_DEFINITIONS)
    assert discovery["programs_shrunk"] == 12
    assert len(discovery["entries"]) == 3
    for entry in discovery["entries"]:
        assert entry["programs"] >= 2
    for row in discovery["programs"]:
        original, package, receipt = [out / row[key] for key in ("original", "package", "receipt")]
        assert original.read_bytes() == programs[row["index"]].read_bytes()
        run("replay", "--original", original, "--macro-package", package, "--receipt", receipt, status="replayed")
        # Exclusive output creation and a fresh check producing exactly the same receipt.
        fresh = out / (row["receipt"] + ".fresh")
        run("check", "--original", original, "--macro-package", package, "--receipt", fresh, status="equivalent")
        assert fresh.read_bytes() == receipt.read_bytes()
    first = discovery["programs"][0]
    for entry in discovery["entries"]:
        receipt = out / (entry["name"] + ".entry.receipt.json")
        run("replay", "--original", out / first["original"], "--macro-package", out / first["package"],
            "--macro-entry", entry["index"], "--receipt", receipt, status="replayed")
    original, package, receipt = [out / first[k] for k in ("original", "package", "receipt")]
    for field in ("identities", "bounds", "package", "original_sha256", "expanded_sha256", "source_mapping", "witness"):
        value = json.loads(receipt.read_bytes())
        value[field] = "tampered"
        tampered = out / ("tampered-" + field + ".json")
        tampered.write_text(json.dumps(value), encoding="utf-8")
        run("replay", "--original", original, "--macro-package", package, "--receipt", tampered, status="refused", code=1)
    # A malformed package has no fallback and produces no receipt.
    bad = out / "malformed-package.json"
    bad.write_text('{"schema":"duplicate","schema":"zeno-fcis/checked-macros/1"}', encoding="utf-8")
    no_receipt = out / "must-not-exist.json"
    run("check", "--original", original, "--macro-package", bad, "--receipt", no_receipt, status="refused", code=1)
    assert not no_receipt.exists()
    (out / "commands.json").write_text(json.dumps(commands, indent=2) + "\n", encoding="utf-8")
    result = {"discovery": discovery, "entry_replays": 3, "use_replays": 16,
              "tampered_refused": 7, "commands": len(commands),
              "cli_sha256": hashlib.sha256(Path(cli).read_bytes()).hexdigest(),
              "seconds": sum(c["seconds"] for c in commands)}
    (out / "test-result.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
