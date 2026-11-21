"""Producer-side I/O: the native worker door and pinned-file reads.

The wire readers, canonical encoding and atomic publication live in
language_verdict.wire and are re-exported here for producer callers. Only
Native, which runs the worker, is defined in this file.
"""
from pathlib import Path
import subprocess

from language_verdict.wire import (  # noqa: F401  (re-exported for producers)
    CallBudget, Deadline, DOCUMENT_BYTES, Interrupted, JSON_DEPTH, Reader, Refusal, Stopped, atomic_bytes,
    canonical, decode, digest, fields, file_bytes, hash_string, path_parts,
    publish, read_json, require, sync_directory)


def pinned_artifact(directory, relative, expected):
    path = directory / relative
    require(path.is_file(), f"missing joint artifact: {relative}", "open")
    data = path.read_bytes()
    require(digest(data) == expected, f"joint artifact digest differs: {relative}",
            "trusted-disagreement")
    return data


class Native:
    def __init__(self, executable, directory, deadline, calls=None):
        self.executable = executable
        self.directory = Path(directory)
        self.directory.mkdir(exist_ok=True)
        self.deadline = deadline if isinstance(deadline, Deadline) else Deadline(deadline)
        self.calls = CallBudget(None) if calls is None else calls
        self.commands = []

    def run(self, *args):
        self.calls.charge()
        index = len(self.commands)
        self.commands.append(list(map(str, args)))
        publish(self.directory / "commands.json", self.commands)
        try:
            report = subprocess.run([str(self.executable), *map(str, args)], check=False,
                                    capture_output=True, timeout=self.deadline.remaining())
        except subprocess.TimeoutExpired as error:
            atomic_bytes(self.directory / f"{index}.stdout", error.stdout or b"")
            atomic_bytes(self.directory / f"{index}.stderr", error.stderr or b"")
            raise Interrupted("native invocation watchdog expired") from error
        atomic_bytes(self.directory / f"{index}.stdout", report.stdout)
        atomic_bytes(self.directory / f"{index}.stderr", report.stderr)
        publish(self.directory / f"{index}.exit.json", report.returncode)
        if report.returncode < 0:
            raise Interrupted(f"native worker interrupted by signal {-report.returncode}")
        require(report.returncode in (0, 1, 2, 3), "unexpected native exit",
                "trusted-disagreement")
        try:
            return report.returncode, decode(report.stdout)
        except Refusal as error:
            raise Refusal(f"unreadable native receipt: {index}",
                          "trusted-disagreement") from error
