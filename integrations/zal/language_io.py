"""Strict language wire format, pinned input reads and atomic publication."""
import json
import os
from pathlib import Path
import secrets
import stat
import subprocess

from language_selection import canonical, digest
from problem_language import Refusal, Stopped, fields, integer, require

# Inherit the enclosing native door's default request/document byte ceiling.
DOCUMENT_BYTES = 65_536
# Inherit the JSON decoder nesting envelope from serde_json's default recursion limit.
JSON_DEPTH = 128


def decode(raw, *, max_depth=JSON_DEPTH):
    def unique(pairs):
        record = {}
        for key, value in pairs:
            require(key not in record, f"duplicate JSON key: {key}")
            record[key] = value
        return record

    def invalid(_):
        raise Refusal("floating or non-finite JSON number")

    try:
        data = json.loads(raw.decode("utf-8"), object_pairs_hook=unique, parse_float=invalid,
                          parse_constant=invalid)
        pending = [(data, 1)]
        while pending:
            value, depth = pending.pop()
            require(depth <= max_depth, "JSON depth ceiling")
            if isinstance(value, dict):
                pending.extend((v, depth + 1) for v in value.values())
            elif isinstance(value, list):
                pending.extend((v, depth + 1) for v in value)
        return data
    except (UnicodeError, ValueError, RecursionError) as error:
        if isinstance(error, Refusal):
            raise
        raise Refusal(f"invalid JSON: {error}", "malformed") from error


def hash_string(value):
    return type(value) is str and len(value) == 64 and all(c in "0123456789abcdef" for c in value)


def path_parts(value):
    require(type(value) is str and value and "\0" not in value, "invalid pin path")
    pieces = value.split("/")
    require(all(p not in ("", ".", "..") for p in pieces), "pin path escapes its owner")
    return pieces


def file_bytes(path, cap=DOCUMENT_BYTES):
    with path.open("rb") as stream:
        raw = stream.read(cap + 1)
    require(len(raw) <= cap, "document bytes ceiling", "outside-profile")
    return raw


class Reader:
    """An issuer-root reader. The trace records attempted pinned file openings."""
    def __init__(self, root):
        self.root = Path(root).resolve()
        self.opened = []

    def get(self, owner, pin, *, executable=False, raw=False):
        fields(pin, "path sha256", "pin")
        parts = path_parts(pin["path"])
        require(hash_string(pin["sha256"]), "invalid SHA-256 pin")
        path = owner.parent.joinpath(*parts)
        try:
            relative = path.relative_to(self.root)
        except ValueError as error:
            raise Refusal("pin escapes issuer root", "different-problem") from error
        self.opened.append(relative.as_posix())
        fd = os.open(self.root, os.O_RDONLY | os.O_DIRECTORY)
        try:
            for piece in relative.parts[:-1]:
                child = os.open(piece, os.O_RDONLY | os.O_NOFOLLOW | os.O_DIRECTORY, dir_fd=fd)
                os.close(fd)
                fd = child
            leaf = os.open(relative.name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=fd)
            with os.fdopen(leaf, "rb") as stream:
                require(stat.S_ISREG(os.fstat(leaf).st_mode), "pin is not a regular file", "different-problem")
                if executable:
                    import hashlib
                    actual = hashlib.file_digest(stream, "sha256").hexdigest()
                    data = None
                else:
                    data = stream.read(DOCUMENT_BYTES + 1)
                    require(len(data) <= DOCUMENT_BYTES, "document bytes ceiling", "outside-profile")
                    actual = digest(data)
        except OSError as error:
            raise Refusal(f"pinned input unavailable: {relative}", "different-problem") from error
        finally:
            os.close(fd)
        require(actual == pin["sha256"], f"changed pin: {relative}", "different-problem")
        return path, data if executable or raw else decode(data)


def sync_directory(path):
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def atomic_bytes(path, data):
    temporary = path.with_name(f".{path.name}.{secrets.token_hex(8)}")
    with temporary.open("xb") as stream:
        stream.write(data)
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temporary, path)
    sync_directory(path.parent)


def publish(path, value):
    atomic_bytes(path, canonical(value))


def pinned_artifact(directory, relative, expected):
    path = directory / relative
    require(path.is_file(), f"missing joint artifact: {relative}", "open")
    data = path.read_bytes()
    require(digest(data) == expected, f"joint artifact digest differs: {relative}", "trusted-disagreement")
    return data


def replay_card(replay, recorded, directory):
    card_path = Path(replay["card"])
    relative = Path("judge/replay-cards") / card_path.name
    require(card_path == recorded / relative, "joint card outside its run", "trusted-disagreement")
    return relative, decode(pinned_artifact(directory, relative, replay["card_sha256"]))


class Native:
    def __init__(self, executable, directory, deadline):
        self.executable = executable
        self.directory = directory
        self.directory.mkdir()
        self.deadline = deadline
        self.commands = []

    def run(self, *args):
        index = len(self.commands)
        self.commands.append(list(map(str, args)))
        publish(self.directory / "commands.json", self.commands)
        try:
            report = subprocess.run([str(self.executable), *map(str, args)], check=False,
                                    capture_output=True, timeout=self.deadline)
        except subprocess.TimeoutExpired as error:
            atomic_bytes(self.directory / f"{index}.stdout", error.stdout or b"")
            atomic_bytes(self.directory / f"{index}.stderr", error.stderr or b"")
            raise Stopped("native invocation deadline") from error
        atomic_bytes(self.directory / f"{index}.stdout", report.stdout)
        atomic_bytes(self.directory / f"{index}.stderr", report.stderr)
        publish(self.directory / f"{index}.exit.json", report.returncode)
        require(report.returncode in (0, 1, 2, 3), "unexpected native exit", "trusted-disagreement")
        try:
            return report.returncode, decode(report.stdout)
        except Refusal as error:
            raise Refusal(f"unreadable native receipt: {index}", "trusted-disagreement") from error

    def label(self, original, key, row, kind, historical=False):
        flags = ["--historical"] if historical else []
        code, report = self.run("loop", "evaluate", "--original", original, "--original-values",
                                "--input=" + ",".join(str(int(v)) for v in row), *flags)
        if report["status"] == "inconclusive":
            raise Stopped(report.get("reason") or report.get("detail", {}).get("reason") or "native label stopped")
        detail = report.get("detail", {})
        require(code == 0 and report["status"] == "evaluated" and detail.get("original_sha256") == key
                and len(detail.get("values", [])) == 1, "native original label refused", "trusted-disagreement")
        value = integer(detail["values"][0])
        require(kind != "Bool" or value in (0, 1), "invalid native Bool label", "trusted-disagreement")
        return bool(value) if kind == "Bool" else value
