#!/usr/bin/env python3
"""Run the offline GHC differential gate; missing GHC is SKIP, exit 77.

The Rust execution tests are ignored by default so an ordinary Cargo run never
reports a missing compiler as a passing differential test. This entry point
checks the tool first, then explicitly selects those tests and the CLI journey.
"""
import argparse
import os
from pathlib import Path
import shutil
import subprocess
import sys


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ghc", default=os.environ.get("GHC_BIN", "ghc"))
    args = parser.parse_args()
    compiler = shutil.which(args.ghc)
    if compiler is None:
        print(f"SKIP: GHC unavailable ({args.ghc}); no differential tests passed", flush=True)
        return 77
    env = dict(os.environ, GHC_BIN=str(Path(compiler).resolve()))
    return subprocess.run([
        "cargo", "test", "--offline", "-p", "zeno-fcis-cli", "-j", "4",
        "--bin", "zeno-fcis", "--test", "synthesis_haskell", "haskell",
        "--", "--include-ignored", "--nocapture", "--test-threads=1",
    ], cwd=Path(__file__).resolve().parent.parent, env=env, check=False).returncode


if __name__ == "__main__":
    sys.exit(main())
