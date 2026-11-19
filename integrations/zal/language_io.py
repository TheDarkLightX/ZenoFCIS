"""Strict language wire format, pinned input reads and atomic publication."""
import json
import os
from pathlib import Path
import secrets
import stat

from language_selection import canonical, digest
from problem_language import Refusal, fields, require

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
