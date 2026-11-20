"""Entry point for `python3 -I -B -m language_verdict`.

Isolated mode strips the working directory and PYTHONPATH, so the package
directory is resolved from this file before the package is imported.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from language_verdict.cli import main

if __name__ == "__main__":
    raise SystemExit(main())
