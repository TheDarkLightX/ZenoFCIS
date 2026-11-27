"""Local preparation shell for a shared, revision-bound terminal/MCP workspace.

Files and advisory locks coordinate cooperating clients; they are not security
against a malicious same-user process and grant no production authority.
"""

from contextlib import contextmanager
import fcntl
import json
import os
import re
from pathlib import Path
import tempfile
import time

from behavior import Refusal, canonical, parse
import input_schema as S
from workflow import Session, owned_examples


MAX_SNAPSHOT = 32 * 1024 * 1024
# Measured walker limit for the checker-produced fields of a shared workspace (evidence, cards, diffs, event data):
# the largest document depth at which every route that loads a workspace (terminal review, workspace export and
# verify, run.py ui, mcp.py and server.py) finishes without RecursionError. Measured by
# work/calibrate_walkers.py workspace on ead1d6b6 and again on the round-15 candidate with this bound lifted (496
# both times, at v2 event data), CPython 3.12.3 (recursion limit 1000), x86_64 Linux, 2026-11-26;
# test_input_schema.CalibrationTests rechecks it.
WALKER_DEPTH = 496
_FREE = {"type": "json", "max_depth": WALKER_DEPTH}
_TEXT, _NAMES = S.STRING, S.array(S.STRING)
# Version 1 (workflow.Session.view): the loader reads the model source and revision, the evidence binding, status,
# events, selection, owner examples and proposal; the other view fields are display copies of the same session.
_RULE = S.obj({"id": _TEXT, "source": _TEXT, "event": _TEXT, "target": S.nullable(_TEXT),
               "guard": S.array(_FREE, min_items=1)},
              {"reason": S.nullable(_TEXT), "guard_text": _TEXT, "guard_english": _TEXT})
_MODEL_1 = S.obj({"symbolic": _TEXT, "revision": _TEXT},
                 {"profile": _TEXT, "name": _TEXT, "states": _NAMES, "events": _NAMES, "context": _NAMES,
                  "initial": _TEXT, "default": _TEXT, "frame": _TEXT, "atomic": S.BOOLEAN,
                  "invariants": S.array(_FREE), "obligations": S.array(_FREE), "rules": S.array(_RULE),
                  "english": _TEXT})
_EVIDENCE_1 = S.obj({"status": _TEXT, "revision": _TEXT, "profile": _TEXT, "checker": _TEXT},
                    {"input_tuples": S.INTEGER, **{key: _FREE for key in (
                        "scope", "checks", "obligations", "reachable_states", "unreachable_rules", "invariant_count",
                        "advisories", "default_count", "default_witness", "unresolved", "factory", "authority",
                        "obligation", "witness", "rules", "invariant")}})
_EVENT_1 = S.obj({"sequence": S.INTEGER, "act": _TEXT, "actor": S.enum("human", "agent"), "revision": _TEXT,
                  "data": _FREE})
_PROPOSAL_1 = S.obj({"base_revision": _TEXT, "revision": _TEXT, "model": _MODEL_1},
                    {key: _FREE for key in ("message", "evidence", "examples_digest", "diff", "agreement",
                                            "example_comparison", "freshness")})
_SESSION_1 = S.obj({"model": _MODEL_1, "evidence": _EVIDENCE_1, "agreement": _TEXT, "realization": _TEXT,
                    "events": S.array(_EVENT_1), "selected": _TEXT, "proposal": S.nullable(_PROPOSAL_1)},
                   {"owner_examples": S.array(_FREE), "examples_digest": _TEXT, "example_comparison": _FREE,
                    "freshness": _FREE, "supplied_assumptions": _FREE, "authenticated_facts": S.array(_FREE)})
# Version 2 (extended_review.Session.view); restore rebuilds the session and requires the same view back.
_DOCUMENT = S.obj({"kind": _TEXT, "source": _TEXT, "base": _TEXT, "budget_work": S.nullable(S.INTEGER),
                   "revision": _TEXT, "symbolic": _TEXT, "english": _TEXT})
_EVIDENCE_2 = S.obj({"schema": _TEXT, "revision": _TEXT, "checker": _TEXT, "status": _TEXT, "card": _FREE,
                     "detail": _FREE, "scope": _TEXT, "authority": _TEXT})
_EVENT_2 = S.obj({"sequence": S.INTEGER, "act": _TEXT, "actor": S.enum("human", "agent"), "revision": _TEXT,
                  "data": _FREE})
_PROPOSAL_2 = S.obj({"base_revision": _TEXT, "revision": _TEXT, "model": _DOCUMENT, "evidence": _EVIDENCE_2,
                     "binding": _FREE, "message": _TEXT, "diff": _FREE, "agreement": _TEXT})
_SESSION_2 = S.obj({"model": _DOCUMENT, "evidence": _EVIDENCE_2, "proposal": S.nullable(_PROPOSAL_2),
                    "events": S.array(_EVENT_2), "agreement": _TEXT, "realization": _TEXT, "selected": _TEXT,
                    "examples_digest": _TEXT, "freshness": _FREE})
WORKSPACE_SCHEMAS = {
    "zal/shared-workspace/1": S.check_schema(S.obj({"schema": S.enum("zal/shared-workspace/1"),
                                                    "session": _SESSION_1})),
    "zal/shared-workspace/2": S.check_schema(S.obj({"schema": S.enum("zal/shared-workspace/2"),
                                                    "session": _SESSION_2})),
}
# The envelope both versions share; the schema field then selects the version's own schema.
WORKSPACE_ENVELOPE = S.check_schema(S.obj({"schema": S.enum(*WORKSPACE_SCHEMAS), "session": _FREE}))


def _refuse_workspace(message):
    # MCP clients already read "nested too deeply" for this workspace, at either depth bound.
    if message == S.NESTS_TOO_DEEPLY or message.endswith(f"nests deeper than {WALKER_DEPTH} levels"):
        raise Refusal("Shared workspace JSON is nested too deeply")
    raise Refusal("Unknown shared workspace format: " + message)


def validate_workspace(raw):
    """Decode a saved workspace and check it against its version's schema before any session code reads it."""
    saved = S.decode(raw, WORKSPACE_ENVELOPE, _refuse_workspace)
    return S.validate(saved, WORKSPACE_SCHEMAS[saved["schema"]], _refuse_workspace)


def _check_guard_display(model, saved):
    if "rules" in saved and [(rule["id"], rule["guard"]) for rule in saved["rules"]] != [
            (rule.id, rule.guard.data()) for rule in model.rules]:
        raise Refusal("Workspace rule guard display mismatch")


class SharedWorkspace:
    def __init__(self, path: Path):
        self.path = path.absolute()

    @contextmanager
    def locked(self):
        descriptor = os.open(str(self.path) + ".lock", os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
        try:
            deadline = time.monotonic() + 2
            while True:
                try:
                    fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    break
                except BlockingIOError:
                    if time.monotonic() >= deadline:
                        raise Refusal("Workspace is busy; retry the exact revision")
                    time.sleep(.01)
            yield
        finally:
            os.close(descriptor)

    def load(self):
        descriptor = os.open(self.path, os.O_RDONLY | os.O_NOFOLLOW)
        with os.fdopen(descriptor, encoding="ascii") as stream:
            try:
                raw = stream.read(MAX_SNAPSHOT + 1)
            except UnicodeDecodeError as error:
                raise Refusal("Shared workspace is not ASCII JSON") from error
        if len(raw) > MAX_SNAPSHOT:
            raise Refusal("Shared workspace exceeds32MiB")
        saved = validate_workspace(raw)
        if saved["schema"] == "zal/shared-workspace/2":
            from extended_review import Session as ExtendedSession
            return ExtendedSession.restore(saved["session"])
        data = saved["session"]
        session = Session(parse(data["model"]["symbolic"]), evidence=data["evidence"])
        _check_guard_display(session.model, data["model"])
        if session.model.revision != data["model"]["revision"] or data["agreement"] not in {"seed-example", "human-accepted"} or data["realization"] != "not-run":
            raise Refusal("Workspace identity/status mismatch")
        events = data["events"]
        if not isinstance(events, list) or len(events) > 256 or any(not isinstance(event, dict) or
                event.get("sequence") != i or event.get("actor") not in {"human", "agent"} for i, event in enumerate(events)):
            raise Refusal("Invalid bounded workspace event history")
        session.events = events
        session.selected = data["selected"]
        if session.selected not in session.objects():
            raise Refusal("Workspace selection has an unknown typed ID")
        session.agreement = data["agreement"]
        session.owner_examples = owned_examples(data.get("owner_examples", []))
        # Preserve the proposal's original source-bound evidence. accept_human
        # reruns current checks and refuses a stale checker closure.
        proposal = data["proposal"]
        if proposal:
            candidate = parse(proposal["model"]["symbolic"])
            _check_guard_display(candidate, proposal["model"])
            if proposal["base_revision"] != session.model.revision or candidate.revision != proposal["revision"]:
                raise Refusal("Workspace proposal identity mismatch")
            session.proposal = {**proposal, "model": candidate}
        return session

    def save(self, session):
        data = canonical({"schema": getattr(session, "workspace_schema", "zal/shared-workspace/1"), "session": session.view()}) + "\n"
        if len(data) > MAX_SNAPSHOT:
            raise Refusal("Shared workspace exceeds32MiB")
        descriptor, temporary = tempfile.mkstemp(prefix=".zal-write-", dir=self.path.parent)
        try:
            with os.fdopen(descriptor, "w", encoding="ascii") as stream:
                stream.write(data)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, self.path)
        finally:
            if os.path.exists(temporary):
                os.unlink(temporary)

    def initialize(self, source, *, base='.', budget_work=None):
        from extended_review import extended, Document, Session as ExtendedSession
        with self.locked():
            if self.path.exists() or self.path.is_symlink():
                raise Refusal("Workspace already exists; existing edits are preserved")
            session = (ExtendedSession(Document.parse(source, base=base, budget_work=budget_work))
                       if extended(source) else Session(parse(source)))
            self.save(session)

    def use(self, action):
        with self.locked():
            session = self.load()
            before = canonical(session.view())
            result = action(session)
            if canonical(session.view()) != before:
                self.save(session)
            return result
