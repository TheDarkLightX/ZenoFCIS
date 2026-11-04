"""One race worker process, started by `portfolio.portfolio` as `python -m machine_code.race_worker` in its own
process group.

Arguments: the worker function as `module:function`, the method name, the race's scratch directory, the deadline and
solver time in milliseconds, and the stochastic seed. The problem is read from the scratch directory's
`problem.json`.

Report frames go to the descriptor that was standard output. Standard output itself is redirected to standard error,
which the race keeps in a log, so no stray print can corrupt a frame.
"""
import importlib
import json
import os
import sys
from pathlib import Path


def main(argv) -> None:
    target, name, scratch, deadline_ms, timeout_ms, seed = argv
    channel = os.dup(1)
    os.dup2(2, 1)
    from .portfolio import Channel, SharedWord, StopFile
    root = Path(scratch)
    problem = json.loads((root / "problem.json").read_text())
    module, function = target.split(":")
    work = getattr(importlib.import_module(module), function)
    work(name, problem, int(deadline_ms), int(timeout_ms), scratch, Channel(channel), int(seed),
         SharedWord(root / "best", -1), StopFile(root / "stop"))


if __name__ == "__main__":
    main(sys.argv[1:])
