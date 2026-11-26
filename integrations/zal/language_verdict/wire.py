"""Strict wire format and pinned reads for the problem-language check.

Standard library only. Producer modules in this directory may import this
file; it must never import one of them.
"""
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import secrets
import signal
import stat
import threading
import time


# The enclosing native door's default request/document byte ceiling.
DOCUMENT_BYTES = 65_536
# serde_json's default recursion limit, which the exchanged documents inherit.
JSON_DEPTH = 128
# Python's default integer-string conversion limit: the same bound as json_numbers.MAX_DIGITS,
# which this package restates inline so its import closure stays its own.
JSON_INTEGER_DIGITS = 4300


class Refusal(ValueError):
    def __init__(self, reason, status="policy-refused"):
        super().__init__(reason)
        self.status = status


class JSONDepthRefusal(Refusal):
    """The wire document exceeded its nesting allowance."""


class Stopped(Refusal):
    def __init__(self, reason):
        super().__init__(reason, "stopped")


class Interrupted(Stopped):
    """An invocation without a completed decision, eligible for exact retry."""
    def __init__(self, reason):
        Refusal.__init__(self, reason, "incomplete")


class CallBudget:
    """One debit for each native or standalone process launched by this invocation."""
    def __init__(self, allowance):
        self.remaining = allowance

    def charge(self):
        if self.remaining is not None:
            if self.remaining == 0:
                raise Interrupted("issued check call allocation exhausted")
            self.remaining -= 1


class _WatchdogAlarm(BaseException):
    """Unwind through judge error handlers before classifying the interruption."""


class Deadline:
    """Optional wall-clock watchdog shared by an invocation's operations."""
    def __init__(self, seconds, started=None):
        self.end = None if seconds is None else (
            (time.monotonic() if started is None else started) + seconds)

    def remaining(self):
        if self.end is None:
            return None
        left = self.end - time.monotonic()
        if left <= 0:
            raise Interrupted("issued watchdog expired")
        return left

    @contextmanager
    def checking(self):
        """Interrupt synchronous CLI judge work; keep an outer timer's earlier limit."""
        remaining = self.remaining()
        if remaining is None:
            yield
            return
        if threading.current_thread() is not threading.main_thread():
            # Library callers on other threads cannot install process signals.
            yield
            self.remaining()
            return
        prior, period = signal.getitimer(signal.ITIMER_REAL)
        if prior and prior <= remaining:
            yield
            self.remaining()
            return

        def expired(*_):
            raise _WatchdogAlarm

        start = time.monotonic()
        handler = signal.signal(signal.SIGALRM, expired)
        try:
            signal.setitimer(signal.ITIMER_REAL, remaining)
            yield
            self.remaining()
        except _WatchdogAlarm as error:
            raise Interrupted("issued watchdog expired") from error
        finally:
            signal.setitimer(signal.ITIMER_REAL, 0)
            signal.signal(signal.SIGALRM, handler)
            if prior:
                signal.setitimer(signal.ITIMER_REAL, max(0, prior - (time.monotonic() - start)), period)


def require(condition, reason, status="malformed"):
    if not condition:
        raise Refusal(reason, status)


def fields(value, names, location):
    require(type(value) is dict and set(value) == set(names.split()),
            f"{location}: unexpected fields")


def agree(condition, reason):
    """A re-derived value and the pinned issuer bytes must match."""
    require(condition, reason, "trusted-disagreement")


def canonical(value):
    return (json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True,
                       allow_nan=False) + "\n").encode("ascii")


def digest(value):
    return hashlib.sha256(value).hexdigest()


def decode(raw, *, max_depth=JSON_DEPTH):
    def unique(pairs):
        record = {}
        for key, value in pairs:
            require(key not in record, f"duplicate JSON key: {key}")
            record[key] = value
        return record

    def invalid(_):
        raise Refusal("floating or non-finite JSON number")

    def integer(lexeme):
        # The shared JSON-number policy (json_numbers.integer_hook): -0 is refused because readers disagree
        # about a signed integer zero, and an over-long lexeme is refused by name.
        if lexeme == "-0":
            raise Refusal("json-number-negative-zero-integer")
        if len(lexeme) > JSON_INTEGER_DIGITS:
            raise Refusal("json-number-too-long")
        return int(lexeme)

    try:
        data = json.loads(raw.decode("utf-8"), object_pairs_hook=unique, parse_int=integer,
                          parse_float=invalid, parse_constant=invalid)
        pending = [(data, 1)]
        while pending:
            value, depth = pending.pop()
            if depth > max_depth:
                raise JSONDepthRefusal("JSON depth ceiling", "malformed")
            if isinstance(value, dict):
                pending.extend((v, depth + 1) for v in value.values())
            elif isinstance(value, list):
                pending.extend((v, depth + 1) for v in value)
        return data
    except RecursionError as error:
        raise JSONDepthRefusal(f"invalid JSON: {error}", "malformed") from error
    except ValueError as error:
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


def read_json(path, cap=DOCUMENT_BYTES):
    return decode(file_bytes(path, cap))


def sync_directory(path):
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def atomic_bytes(path, data):
    # The exclusive create fails closed on a name collision.
    temporary = path.with_name(f".{path.name}.{secrets.token_hex(8)}")
    with temporary.open("xb") as stream:
        stream.write(data)
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temporary, path)
    sync_directory(path.parent)


def publish(path, value):
    atomic_bytes(path, canonical(value))


class Reader:
    """An issuer-root reader. The trace records attempted pinned file openings."""
    def __init__(self, root):
        self.root = Path(root).resolve()
        self.opened = []

    def get(self, owner, pin, *, executable=False, raw=False, cap=DOCUMENT_BYTES):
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
                require(stat.S_ISREG(os.fstat(leaf).st_mode), "pin is not a regular file",
                        "different-problem")
                if executable:
                    actual = hashlib.file_digest(stream, "sha256").hexdigest()
                    data = None
                else:
                    data = stream.read(cap + 1)
                    require(len(data) <= cap, "document bytes ceiling", "outside-profile")
                    actual = digest(data)
        except OSError as error:
            raise Refusal(f"pinned input unavailable: {relative}", "different-problem") from error
        finally:
            os.close(fd)
        require(actual == pin["sha256"], f"changed pin: {relative}", "different-problem")
        return path, data if executable or raw else decode(data)
