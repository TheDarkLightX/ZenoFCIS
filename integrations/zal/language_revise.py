"""Plan, revise, seal and replay a bounded ZAL problem language.

Producers return candidates. The standalone check decides them in its own
process. The ledger stores verdict bytes and uses the same projection for full
publication and readback. Masked arms publish recorded attempts and protocol
dispositions. The parent records stops and failures at the adapter boundary.
"""
import argparse
from contextlib import contextmanager
from copy import deepcopy
import fcntl
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory, mkdtemp

from language_io import atomic_bytes, decode, file_bytes, hash_string, publish
from language_joint import joint, propose_cards
from language_learn import check_declaration, learns
from language_offer import claim_argument
from language_verdict.cli import POSITIVE, VERDICT_SCHEMA
from language_verdict.grammar import IssuedGrammar
from language_verdict.issue import load_issue
from language_verdict.wire import (Interrupted, JSON_DEPTH, JSONDepthRefusal, Refusal, Stopped, agree, canonical,
                                   digest, require)
from problem_language import PROFILE, identifier

ISSUE = "zal/language-issue/2"
PLAN = "zal/language-plan/2"
BASE_RUN_ID = "base"
# Event chains embed adapter rows under this path. Issued documents and bound
# row files keep JSON_DEPTH.
SESSION_DEPTH = JSON_DEPTH + len(("events", 0, "result", "tasks"))
# The standalone check's entry point, invoked as its own process.
CHECK_MAIN = Path(__file__).resolve().parent / "language_verdict" / "__main__.py"


def key(value):
    return digest(canonical(value))


def checked(kind, context, language_path, candidate_path=None):
    """Run the standalone check verbatim; return (stdout bytes, exit code)."""
    command = [sys.executable, "-I", "-B", str(CHECK_MAIN), kind,
               "--issue", str(context["path"]), "--language", str(language_path)]
    if candidate_path is not None:
        command += ["--candidate", str(candidate_path)]
    try:
        # The parent owns child scratch, including after a timed-out check.
        with TemporaryDirectory() as scratch:
            context["calls"].charge()
            report = subprocess.run(command, capture_output=True, timeout=context["deadline"].remaining(),
                                    env={**os.environ, "TMPDIR": scratch})
    except subprocess.TimeoutExpired as error:
        raise Interrupted("standalone check watchdog expired") from error
    if report.returncode < 0:
        raise Interrupted(f"standalone check interrupted by signal {-report.returncode}")
    doc = decode(report.stdout)
    if report.returncode == 2 and doc["status"] == "incomplete":
        raise Interrupted(doc["evidence"]["reason"])
    expected = 0 if doc["status"] in POSITIVE else (
        3 if doc["evidence"].get("class") == "trusted-disagreement" else 2)
    agree(report.returncode == expected, "check document and process exit differ")
    return report.stdout, report.returncode


def bound_verdict(stdout, context, language_bytes, candidate_bytes):
    """A stored verdict must bind exactly the inputs it was produced from."""
    doc = decode(stdout)
    # The standalone wire treats an explicit JSON null as an absent candidate.
    candidate_hash = (digest(candidate_bytes) if candidate_bytes not in (None, canonical(None))
                      else None)
    require(doc.get("schema") == VERDICT_SCHEMA
            and doc.get("issue_sha256") == context["issue_sha256"]
            and doc.get("language_sha256") == digest(language_bytes)
            and doc.get("candidate_sha256") == candidate_hash,
            "verdict binding differs", "trusted-disagreement")
    return doc


def executable_key(context, task):
    """Whitelist identity: only the content the adapter consumes.

    Family, lineage, display id, filesystem placement, prose and set ordering
    carry no evidence, so they are absent from the key rather than denied.
    """
    owner, issued = task["_issued"]
    declaration = decode(issued)
    _, test = context["reader"].get(owner, declaration["test"])
    normalized = {k: test[k] for k in ("schema", "kind", "relation")}
    adapter = declaration["adapter"]
    if adapter["kind"] == "learn":
        tools = context["issue"]["tools"]
        code = {"original": adapter["original"]["sha256"],
                "width": adapter["width"],
                "initial_ordinals": adapter["initial_ordinals"],
                "executable": tools[0]["sha256"] if tools else None}
    else:
        joint_data = task["_joint"]
        request = joint_data["request"]
        from language_verdict.joint import encoder_slots
        # Erase only metadata at known schema positions. A literal record can
        # itself contain keys named "reason", "path" or "id".
        card = deepcopy(joint_data["base"])
        card.pop("id", None)
        card["required"] = sorted(card["required"])
        card["semantic_bound"].pop("reason", None)
        # Every issued table replaces these slots before the judge sees the card.
        slots = encoder_slots(card["encoder"])
        for axis in joint_data["axes"]:
            slots.pop(axis["to"], None)
        for role in ("source", "target"):
            endpoint = card[role]
            endpoint.pop("path")
            endpoint.setdefault("syntax", "symbolic")
            if endpoint["kind"] == "zal-model":
                endpoint.setdefault("form", "finite-state-machine")
            if "accepting_output" in endpoint:
                endpoint["accepting_output"]["semantic_bound"].pop("reason", None)
        code = {"base": card, "axes": joint_data["axes"],
                "decoder": {"interface": request["decoder"]["interface"],
                            "skeleton": request["decoder"]["skeleton"]},
                "holes": joint_data["holes"],
                "values": {role: sorted(key(row) for row in rows)
                           for role, rows in joint_data["sets"].items()},
                "allowances": {name: request[name]["value"] for name in
                    ("budget_work", "replay_budget_work", "machine_row_allowance",
                     "fold_allowance", "card_allowance", "replay_allowance")},
                "cost_binding": request["cost_binding"],
                "packing": request.get("probe_packing", "whole-decoder"),
                "selection": request["replay_selection"]}
    return key([adapter["kind"], code, declaration["domain"], declaration["output"],
                declaration["ports"], normalized])


def issue_context(path):
    context = load_issue(path)
    kinds = [p["domain"]["kind"] for p in context["profile"]["ports"]]
    plan = {"schema": PLAN, "status": "planned", "authority": "none",
            "issue_sha256": context["issue_sha256"], "test_key": context["test_key"],
            "adapter": context["issue"]["adapter"],
            "allocations": context["issue"]["limits"],
            "base_shells": IssuedGrammar(context["base"], kinds).shells,
            "development_tasks": len({executable_key(context, t) for t in context["tasks"]}),
            "sealed_commitment": context["issue"]["sealed_commitment"]}
    context["plan"] = {**plan, "plan_sha256": key(plan)}
    return context


# Operational failures name work that could not be completed. A producer
# exception is never a source of mathematical statuses.
REFUSALS = frozenset({"outside-profile", "policy-refused", "malformed", "different-problem",
                      "trusted-disagreement", "unissued", "open", "stopped"})


def producer_refusal(error):
    if error.status in REFUSALS:
        return error
    return Refusal("unrecognized producer failure", "trusted-disagreement")


def verdict_row(task_id, doc, stdout):
    evidence = doc["evidence"]
    agree(evidence.get("task", task_id) == task_id, "verdict names another task")
    row = {"task": task_id, "status": doc["status"], "verdict_sha256": digest(stdout)}
    if "class" in evidence:
        row["class"] = evidence["class"]
    if "lowest_failing_row" in evidence:
        row["counterexample"] = evidence["lowest_failing_row"]
    if "confirmed" in evidence:
        row["confirmed"] = evidence["confirmed"]
    return row


class RunInterrupted(Interrupted):
    def __init__(self, reason, rows):
        super().__init__(reason)
        self.rows = rows


class TaskRefusal(Refusal):
    """The checked prefix of an ordered evaluation, including the refusing task."""
    def __init__(self, completed, task, error):
        super().__init__(str(error), error.status)
        self.rows = [*completed, {"task": task, "status": error.status, "reason": str(error)}]


def archive_partial(path, directory):
    archive = directory.parent.parent / "interrupted"
    archive.mkdir(exist_ok=True)
    path.rename(Path(mkdtemp(prefix=f"{directory.name}-", dir=archive)) / path.name)


def run_checks(context, model, directory):
    """Produce candidates and store one bound verdict row per issued task."""
    tasks = context["tasks"]
    adapter = context["issue"]["adapter"]
    kind = "scalar" if adapter == "learn" else "card"
    language_bytes = canonical(model)
    directory.mkdir(exist_ok=True)
    language_path = directory / "language.json"
    if language_path.exists():
        agree(language_path.read_bytes() == language_bytes, "reserved run language differs")
    else:
        atomic_bytes(language_path, language_bytes)
    failure = directory / "failure.json"
    if failure.exists():
        archive_partial(failure, directory)
    stdout, _ = checked("admission", context, language_path)
    admission = directory / "admission.json"
    if admission.exists():
        agree(admission.read_bytes() == stdout, "reserved admission differs")
    else:
        atomic_bytes(admission, stdout)
    doc = bound_verdict(stdout, context, language_bytes, None)
    if doc["status"] != "admitted":
        evidence = doc.get("evidence", {})
        raise Refusal(evidence.get("reason", "admission refused"),
                      evidence.get("class", "no-verdict"))
    limits = dict(context["limits"], deadline=context["deadline"], calls=context["calls"])
    if adapter == "learn" and tasks and not (directory / tasks[0]["id"] / "verdict.json").exists():
        check_declaration(deepcopy(tasks[0]), deepcopy(model), context["tool"],
                          limits)
    rows = []
    for task in tasks:
        path = directory / task["id"]
        try:
            if (path / "verdict.json").exists():
                rows.append(recheck_task(context, kind, language_path, language_bytes, path))
                continue
            if path.exists():
                archive_partial(path, directory)
            path.mkdir()
            if adapter == "learn":
                candidate = learns(deepcopy(task), deepcopy(model), path, context["tool"],
                                   dict(limits))
            else:
                with context["deadline"].checking():
                    joint(deepcopy(task), deepcopy(model), path, dict(limits))
                    candidate = propose_cards(path, task["id"])
        except (Interrupted, OSError) as error:
            raise task_interrupted(tasks, rows, task["id"], error) from error
        except Stopped as error:
            disposition = {"task": task["id"], "status": "stopped", "reason": str(error)}
            publish(path / "stop.json", disposition)
            rows.append(disposition)
            continue
        except Refusal as error:
            raise TaskRefusal(rows, task["id"], producer_refusal(error)) from error
        try:
            candidate_bytes = canonical(candidate)
            atomic_bytes(path / "candidate.json", candidate_bytes)
            stdout, _ = checked(kind, context, language_path, path / "candidate.json")
            doc = bound_verdict(stdout, context, language_bytes, candidate_bytes)
            row = verdict_row(task["id"], doc, stdout)
            atomic_bytes(path / "verdict.json", stdout)
        except (Interrupted, OSError) as error:
            raise task_interrupted(tasks, rows, task["id"], error) from error
        except Refusal as error:
            raise TaskRefusal(rows, task["id"], producer_refusal(error)) from error
        rows.append(row)
    return rows


def ordered_rows(tasks, completed, reason):
    return [*completed, *({"task": task["id"], "status": "not-run", "reason": reason}
                          for task in tasks[len(completed):])]


def task_interrupted(tasks, completed, task, error):
    prefix = [*completed, {"task": task, "status": "incomplete", "reason": str(error)}]
    return RunInterrupted(str(error), ordered_rows(tasks, prefix, str(error)))


def interrupted_reply(error, revision, mode):
    reply = {"status": "incomplete", "revision": revision, "exit": 2}
    if mode == "full":
        reply["reason"] = str(error)
        if isinstance(error, RunInterrupted):
            reply["tasks"] = error.rows
    return reply


def store_outcome(tasks, directory, completed, error=None):
    """Bind one wire-format row per issued task, including work that never ran."""
    data = canonical(ordered_rows(tasks, completed, str(error)))
    answers = decode(data)
    directory.mkdir(exist_ok=True)
    atomic_bytes(directory / "results.json", data)
    if error is not None:
        error = producer_refusal(error)
        result = {"attempt": directory.name, "status": error.status, "reason": str(error)}
        publish(directory / "failure.json", {"status": error.status, "reason": str(error)})
    else:
        result = {"attempt": directory.name, "status": "recorded"}
    return {"id": directory.name, "results_key": digest(data), "result": result}, answers


def evaluate_run(context, model, directory):
    try:
        rows = run_checks(context, model, directory)
    except Interrupted:
        raise
    except Refusal as error:
        completed = error.rows if isinstance(error, TaskRefusal) else []
        return store_outcome(context["tasks"], directory, completed, error)
    return store_outcome(context["tasks"], directory, rows)


def state_path(session):
    return session / "state.json"


def decode_state(data):
    state = decode(data, max_depth=SESSION_DEPTH)
    require(state["phase"] in ("development", "incomplete", "sealed"),
            "unissued session phase", "different-problem")
    events = state["events"]
    head = key([state["plan"], state["base"]])
    for revision, event in enumerate(events):
        require(event["parent_event_hash"] == head and event["prior_revision"] == revision,
                "session event binding differs", "different-problem")
        head = key(event)
        successor = events[revision + 1]["parent_event_hash"] \
            if revision + 1 < len(events) else state["head"]
        require(head == successor, "session state does not match its event chain",
                "different-problem")
    require(head == state["head"] and len(events) == state["revision"],
            "session state does not match its event chain", "different-problem")
    last = events[-1] if events else state["base"]
    if isinstance(last, dict):
        require("committed_phase" in last, "missing committed phase", "different-problem")
        require(state["phase"] == last["committed_phase"], "committed phase differs",
                "different-problem")
    return state


def save_state(session, state):
    data = canonical(state)
    decode_state(data)
    atomic_bytes(state_path(session), data)


def state_at(session):
    require(state_path(session).is_file(), "unknown session", "unissued")
    return decode_state(state_path(session).read_bytes())


def state_context(session, state):
    context = issue_context(Path(state["issue"]))
    require(context["plan"]["plan_sha256"] == state["plan"], "frozen plan differs", "different-problem")
    context["session_dir"] = session
    return context


@contextmanager
def locked(session):
    require(session.is_dir(), "unknown session", "unissued")
    with (session / "lock").open("ab") as stream:
        fcntl.flock(stream, fcntl.LOCK_EX)
        yield state_at(session)


def project_feedback(mode, records):
    if mode == "full":
        return records
    if mode == "verdict":
        return ["recorded" for _ in records]
    return []


def current_feedback(context, state, session):
    if state["events"] and "feedback_hash" in state["events"][-1]:
        require(key(state["feedback"]) == state["events"][-1]["feedback_hash"],
                "cached labels differ", "different-problem")
    return history_feedback(context, session, state["base"], state["events"])


def history_feedback(context, session, base, events):
    labels = task_feedback(checked_rows(session, base, context, base_run=True))
    for event in events:
        if "id" in event:
            labels = task_feedback(checked_rows(session, event, context), labels)
    return labels


def packet(context, state, session=None, *, checked_feedback=None):
    if checked_feedback is None:
        checked_feedback = current_feedback(context, state,
                                            session if session is not None
                                            else context["session_dir"])
    feedback = project_feedback(context["arms"]["feedback"], checked_feedback)
    tried = [{"id": event["id"], "language_key": event.get("language_key")}
             for event in state["events"] if "id" in event]
    return {"schema": "zal/language-packet/1", "session": state["session"],
            "revision": state["revision"],
            "public_question": context["issue"]["question"],
            "test_key": context["test_key"], "public_interface": context["profile"],
            "allowed_space": context["base"], "capability": {"profile": PROFILE},
            "remaining": state["remaining"], "tried": tried, "feedback": feedback}


def task_feedback(answers, previous=()):
    prior = {r["task"]: {v["ordinal"]: v for v in r["confirmed"]} for r in previous}
    feedback = []
    for row in answers:
        labels = prior.get(row["task"], {}) | {v["ordinal"]: v
                                               for v in row.get("confirmed", [])}
        feedback.append({"task": row["task"], "status": row["status"],
                         "reason": row.get("reason"), "confirmed": list(labels.values()),
                         "counterexample": row.get("counterexample")})
    return feedback


def commit_state(session, state, event):
    record = {**event, "committed_phase": state["phase"],
              "parent_event_hash": state["head"], "prior_revision": state["revision"]}
    state["head"] = key(record)
    state["revision"] += 1
    state["events"].append(record)
    save_state(session, state)


def open_session(context, session, planned):
    require(planned == context["plan"]["plan_sha256"], "plan digest differs",
            "different-problem")
    require(not session.exists() or (session / "opening.json").is_file(),
            "session directory must be new", "conflict")
    session.mkdir(mode=0o700, exist_ok=True)
    with (session / "lock").open("ab") as stream:
        fcntl.flock(stream, fcntl.LOCK_EX)
        require(not state_path(session).exists(), "session directory must be new", "conflict")
        opening = session / "opening.json"
        identity = {"plan": planned, "issue": str(context["path"])}
        if opening.exists():
            require(decode(file_bytes(opening)) == identity,
                    "pending opening has different inputs", "conflict")
        else:
            publish(opening, identity)
        (session / "blobs").mkdir(exist_ok=True)
        (session / "runs").mkdir(exist_ok=True)
        return finish_open(context, session, planned)


def finish_open(context, session, planned):
    mode = context["arms"]["feedback"]
    try:
        base, answers = evaluate_run(context, context["base"], session / "runs" / BASE_RUN_ID)
    except (Interrupted, OSError) as error:
        return interrupted_reply(error, 0, mode)
    failed = mode == "full" and "reason" in base["result"]
    base["committed_phase"] = "incomplete" if failed else "development"
    state = {"schema": "zal/language-session/1", "phase": base["committed_phase"],
             "revision": 0, "session": key([planned, str(session.absolute())]),
             "issue": str(context["path"]), "plan": planned,
             "remaining": context["limits"]["attempts"],
             "feedback": task_feedback(answers),
             "head": key([planned, base]), "events": [], "base": base, "pending": None}
    save_state(session, state)
    reply = project_run(base, answers, mode)
    return {**reply, "status": reply["status"] if failed else "opened", "revision": 0,
            "plan_sha256": planned,
            "base": project_feedback(mode, state["feedback"])}


def submit(session, state, context, revision, attempt, raw):
    require(identifier(attempt), "invalid attempt ID")
    require(attempt != BASE_RUN_ID, f"reserved attempt ID: {attempt}", "policy-refused")
    payload = digest(raw)
    for event in state["events"]:
        if event.get("id") == attempt:
            require(event["raw_payload_hash"] == payload
                    and event["prior_revision"] == revision,
                    "attempt ID has different request bytes", "conflict")
            return submission_reply(session, event, context["arms"]["feedback"], context)
    require(state["phase"] == "development", f"session is {state['phase']}", state["phase"])
    require(revision == state["revision"], "fetch current packet", "stale")
    reservation = {"id": attempt, "hash": payload, "revision": revision}
    pending = state["pending"]
    if pending is not None:
        require(pending == reservation, "retry the reserved request", "incomplete")
    else:
        require(state["remaining"] > 0, "proposal allocation exhausted", "stopped")
    invalid = None
    try:
        model = decode(raw)
    except Refusal as error:
        # A depth refusal on a fresh request needs no reservation or published
        # bytes. An older pending reservation must still be eligible to finish.
        if pending is None and isinstance(error, JSONDepthRefusal):
            raise
        invalid = error
    prior_feedback = current_feedback(context, state, session)
    packet_state = state if pending is None else {**state, "remaining": state["remaining"] + 1}
    packet_hash = key(packet(context, packet_state, session, checked_feedback=prior_feedback))
    raw_path = session / "blobs" / payload
    if raw_path.exists():
        agree(raw_path.read_bytes() == raw, "reserved submission bytes differ")
    else:
        atomic_bytes(raw_path, raw)
    if pending is None:
        state["remaining"] -= 1
        state["pending"] = reservation
        save_state(session, state)
    event = {"id": attempt, "raw_payload_hash": payload, "packet_hash": packet_hash,
             "plan_hash": state["plan"], "proposer_kind": "external",
             "split": "development",
             "scope_key": key([state["plan"], context["test_key"], payload]),
             "counters_before": {"attempts_remaining": state["remaining"] + 1},
             "counters_after": {"attempts_remaining": state["remaining"]},
             "artifacts": [f"blobs/{payload}"], "phase": "admission"}
    mode = context["arms"]["feedback"]
    directory = session / "runs" / attempt
    if invalid is not None:
        run, answers = store_outcome(context["tasks"], directory, [], invalid)
        atomic_bytes(directory / "language.json", raw)
    else:
        lang_key = digest(canonical(model))
        target = session / "blobs" / lang_key
        if not target.exists():
            atomic_bytes(target, canonical(model))
        event["language_key"] = lang_key
        event["phase"] = "checking"
        event["artifacts"].append(f"blobs/{lang_key}")
        try:
            run, answers = evaluate_run(context, model, directory)
        except (Interrupted, OSError) as error:
            return interrupted_reply(error, revision, mode)
    event["artifacts"].append(f"runs/{attempt}/results.json")
    event["results_key"] = run["results_key"]
    result = run["result"]
    if "language_key" in event:
        result["language_key"] = event["language_key"]
    if "reason" not in result:
        result.update(authority="none", test_key=context["test_key"])
    elif mode == "full" and result["status"] == "trusted-disagreement":
        state["phase"] = "incomplete"
    state["feedback"] = task_feedback(answers, prior_feedback)
    result["feedback"] = project_feedback(mode, state["feedback"])
    result["revision"] = revision + 1
    event["result"] = result
    event["feedback_hash"] = key(state["feedback"])
    state["pending"] = None
    commit_state(session, state, event)
    return project_run(state["events"][-1], answers, mode, prior_feedback)


def _record_rows(directory, event, tasks):
    """Resolve evidence at one run directory: bound bytes or an ordered refusal."""
    require("results_key" in event, "missing result binding", "different-problem")
    path = directory / "results.json"
    require(path.is_file(), "missing adapter evidence", "open")
    evidence = path.read_bytes()
    require(digest(evidence) == event["results_key"], "adapter evidence changed",
            "different-problem")
    rows = decode(evidence)
    require([r["task"] for r in rows] == [t["id"] for t in tasks],
            "run differs from issued task order", "trusted-disagreement")
    return rows


def checked_rows(session, event, context, *, base_run=False):
    """Reload a run's verdicts and re-run each check; a difference is tampering."""
    tasks = context["tasks"]
    directory = session / "runs" / (BASE_RUN_ID if base_run else event["id"])
    rows = _record_rows(directory, event, tasks)
    adapter = context["issue"]["adapter"]
    kind = "scalar" if adapter == "learn" else "card"
    language_path = directory / "language.json"
    language_bytes = file_bytes(language_path)
    expected = digest(canonical(context["base"])) if base_run else event.get(
        "language_key", event["raw_payload_hash"])
    require(digest(language_bytes) == expected, "run language differs", "different-problem")
    if not base_run:
        raw = file_bytes(session / "blobs" / event["raw_payload_hash"])
        agree(digest(raw) == event["raw_payload_hash"], "submission bytes differ")
        if "language_key" in event:
            agree(canonical(decode(raw)) == language_bytes, "submitted language differs")

    result = event["result"]
    failure_path = directory / "failure.json"
    if failure_path.exists():
        failure = decode(file_bytes(failure_path))
        agree(set(failure) == {"reason", "status"} and failure["status"] in REFUSALS
              and all(result.get(k) == v for k, v in failure.items()), "run failure differs")
    else:
        failure = None
        agree(result["status"] == "recorded" and "reason" not in result, "unissued run disposition")
    admission_path = directory / "admission.json"
    admission = None
    if not (base_run or "language_key" in event) or admission_path.is_file():
        fresh, _ = checked("admission", context, language_path)
        admission = bound_verdict(fresh, context, language_bytes, None)
        if admission_path.is_file():
            agree(admission_path.read_bytes() == fresh, "stored admission differs")
        if admission["status"] != "admitted":
            error = admission["evidence"]
            agree(failure == {"status": error["class"], "reason": error["reason"]},
                  "admission refusal differs")
    else:
        require(failure is not None and failure["status"] == "stopped"
                and all(row.get("status") == "not-run" for row in rows),
                "missing admission evidence", "open")

    out = []
    for row in rows:
        path = directory / row["task"]
        verdict_path = path / "verdict.json"
        if "verdict_sha256" not in row:
            disposition_path = path / "stop.json"
            stopped = (row.get("status") == "stopped" and disposition_path.is_file()
                       and canonical(row) == disposition_path.read_bytes())
            failed = (failure is not None and row.get("status") in ("not-run", failure["status"])
                      and row.get("reason") == failure["reason"])
            agree(set(row) == {"task", "status", "reason"} and not verdict_path.exists()
                  and (stopped or failed), "unbound task disposition")
            out.append({k: row[k] for k in ("task", "status", "reason")})
            continue
        agree(admission is not None and admission["status"] == "admitted",
              "task decision without admission")
        require(verdict_path.is_file(), "missing verdict evidence", "open")
        verdict_bytes = verdict_path.read_bytes()
        require(digest(verdict_bytes) == row["verdict_sha256"], "verdict bytes changed",
                "different-problem")
        projected = recheck_task(context, kind, language_path, language_bytes, path,
                                 verdict_bytes=verdict_bytes)
        agree(canonical(row) == canonical(projected), "stored projection differs from verdict")
        out.append(projected)
    return out


def recheck_task(context, kind, language_path, language_bytes, path, *, verdict_bytes=None):
    if verdict_bytes is None:
        verdict_bytes = (path / "verdict.json").read_bytes()
    candidate_path = path / "candidate.json"
    candidate_bytes = file_bytes(candidate_path)
    doc = bound_verdict(verdict_bytes, context, language_bytes, candidate_bytes)
    fresh, _ = checked(kind, context, language_path, candidate_path)
    agree(fresh == verdict_bytes, "check re-run differs from the stored verdict")
    candidate = decode(candidate_bytes)
    if doc["status"] in POSITIVE or doc["status"] == "candidate-term-refuted":
        agree(candidate["task"] == path.name, "task candidate differs")
    return verdict_row(path.name, doc, fresh)


def run_exit(result, rows):
    if result["status"] == "trusted-disagreement" or any(
            r.get("class") == "trusted-disagreement" for r in rows):
        return 3
    return 0 if result["status"] == "recorded" and all(r["status"] in POSITIVE for r in rows) else 2


def submission_reply(session, event, mode, context):
    rows = checked_rows(session, event, context, base_run=event["id"] == BASE_RUN_ID)
    prior = ()
    if mode == "full" and event["id"] != BASE_RUN_ID:
        state = state_at(session)
        prior = history_feedback(context, session, state["base"], state["events"][:event["prior_revision"]])
    return project_run(event, rows, mode, prior)


def project_run(event, rows, mode, prior=()):
    """First reply and exact retry share this projection of verified rows."""
    result = event["result"]
    full = mode == "full"
    reply = {"attempt": event["id"], "status": result["status"] if full else "recorded",
             "exit": run_exit(result, rows) if full else 0}
    if full and "reason" in result:
        reply["reason"] = result["reason"]
        if "prior_revision" in event and event["committed_phase"] == "incomplete":
            reply.update(phase="incomplete", phase_reason=result["reason"])
    if "language_key" in event:
        reply["language_key"] = event["language_key"]
    if "prior_revision" in event:
        reply["revision"] = event["prior_revision"] + 1
    if event["id"] != BASE_RUN_ID or not full:
        reply["feedback"] = project_feedback(mode, task_feedback(rows, prior or ()))
    if full:
        reply["tasks"] = rows
    return reply


def render(context, session, state, language_key, rung):
    require(hash_string(language_key), "invalid language digest")
    path = session / "blobs" / language_key
    require(path.is_file(), "unknown language", "unissued")
    blob = path.read_bytes()
    require(digest(blob) == language_key, "language blob identity", "different-problem")
    events = [event for event in state["events"] if event.get("language_key") == language_key]
    view = {"language_key": language_key, "test_key": context["test_key"],
            "authority": "none", "adapter": context["issue"]["adapter"],
            "adapter_outcomes": []}
    if not events:
        events = [e for e in state["events"] if "language_key" not in e
                  and e.get("raw_payload_hash") == language_key]
        require(bool(events), "language was not submitted in this session",
                "policy-refused")
    mode = context["arms"]["feedback"]
    if mode != "full":
        for event in events:
            checked_rows(session, event, context)
        return {"language_key": language_key, "status": "recorded", "exit": 0}
    refusal = None
    codes = []
    for event in events:
        result = event["result"]
        refusal = result["status"] if "reason" in result else None
        rows = checked_rows(session, event, context)
        codes.append(run_exit(result, rows))
        summary = [{k: row[k] for k in ("task", "status", "reason", "class",
                                        "counterexample", "verdict_sha256") if k in row}
                   for row in rows]
        outcome = {"status": refusal or "recorded", "tasks": summary}
        if refusal:
            outcome["reason"] = result["reason"]
        view["adapter_outcomes"].append({"attempt": event["id"], **outcome})
    stdout, code = checked("admission", context, path)
    admission = bound_verdict(stdout, context, blob, None)
    view["admission"] = admission["status"]
    if code:
        return {**view, "status": admission["evidence"]["class"],
                "reason": admission["evidence"]["reason"], "reading_status": "not-run", "exit": code}
    model = decode(blob)
    definitions = []
    with TemporaryDirectory() as scratch:
        scratch = Path(scratch)
        for word in model["definitions"]:
            candidate = scratch / "candidate.json"
            atomic_bytes(candidate, canonical({"word": word["id"]}))
            stdout, code = checked("reading", context, path, candidate)
            doc = bound_verdict(stdout, context, blob, candidate.read_bytes())
            definitions.append(doc)
            codes.append(code)
    reading = ("not-run" if not definitions else "reading-checked"
               if all(d["status"] == "reading-checked" for d in definitions) else "no-verdict")
    if not definitions:
        codes.append(2)
    selected = [{"word": d["evidence"]["word"], "rung": rung,
                 "text": d["evidence"]["round_trips"][rung]}
                for d in definitions if d["status"] == "reading-checked"]
    return {**view, "status": refusal or reading, "reading_status": reading,
            "definitions": definitions, "readings": selected, "exit": max(codes)}


def parser():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="command", required=True)
    for name in ("plan", "open", "packet", "candidate", "status", "render", "seal"):
        q = sub.add_parser(name)
        claim_argument(q)
        if name in ("plan", "open"):
            q.add_argument("--issue", type=Path, required=True)
        if name != "plan":
            q.add_argument("--session", type=Path, required=True)
        if name == "open":
            q.add_argument("--plan-sha256", required=True)
        if name in ("packet", "candidate", "seal"):
            q.add_argument("--revision", type=int, required=True)
        if name == "candidate":
            q.add_argument("--id", required=True)
            q.add_argument("--file", type=Path, required=True)
        if name == "render":
            from ladder import RUNGS
            q.add_argument("--language", required=True)
            q.add_argument("--rung", choices=RUNGS, required=True)
    q = sub.add_parser("measure", help="Offline scalar behavior census")
    claim_argument(q)
    q.add_argument("--issue", type=Path, required=True)
    q.add_argument("--language", type=Path, required=True)
    q.add_argument("--task", required=True)
    q.add_argument("--census-engine", type=Path, required=True)
    q.add_argument("--census-bytes", type=int, required=True)
    return p


def dispatch(args):
    cmd = args.command
    if cmd == "measure":
        from language_census import measure
        return measure(load_issue(args.issue), args.language, args.task, args.census_engine,
                       args.census_bytes, checked, bound_verdict)
    if cmd in ("plan", "open"):
        context = issue_context(args.issue)
        return context["plan"] if cmd == "plan" else open_session(
            context, args.session, args.plan_sha256)
    if cmd == "status" and not state_path(args.session).exists() and (
            args.session / "opening.json").is_file():
        return {"status": "incomplete", "revision": 0, "exit": 2}
    with locked(args.session) as state:
        try:
            return session_command(cmd, args, state)
        except (Refusal, OSError) as error:
            last = state["events"][-1] if state["events"] else state["base"]
            failure = Refusal(str(error), getattr(error, "status", "unavailable"))
            failure.session_record = {"phase": state["phase"],
                                      "revision": state["revision"]}
            if state["phase"] == "incomplete" and isinstance(last, dict):
                committed = last.get("result", last)
                if "reason" in committed:
                    failure.session_record["phase_reason"] = committed["reason"]
            raise failure from error


def session_command(cmd, args, state):
    if state["phase"] == "incomplete":
        reply = {"status": "incomplete", "phase": "incomplete",
                 "revision": state["revision"], "exit": 2}
        last = state["events"][-1] if state["events"] else state["base"]
        if isinstance(last, dict) and "id" in last:
            reply["reason"] = last["result"]["reason"]
            try:
                context = state_context(args.session, state)
            except (Refusal, OSError) as error:
                reply["context"] = {"status": getattr(error, "status", "unavailable"),
                                    "reason": str(error)}
            else:
                if cmd == "candidate" and args.id == last.get("id") \
                        and args.id != BASE_RUN_ID:
                    return submit(args.session, state, context, args.revision,
                                  args.id, file_bytes(args.file))
                mode = context["arms"]["feedback"]
                try:
                    reply["outcome"] = submission_reply(args.session, last, mode, context)
                except (Refusal, OSError) as error:
                    reply["outcome"] = {"status": getattr(error, "status", "unavailable"),
                                        "reason": str(error)}
        elif isinstance(last, dict) and "reason" in last:
            reply["reason"] = last["reason"]
        return reply
    if cmd == "status" and state["phase"] == "sealed":
        return {"status": state["phase"], "revision": state["revision"], "exit": 0}
    context = state_context(args.session, state)
    if cmd == "candidate":
        return submit(args.session, state, context, args.revision, args.id,
                      file_bytes(args.file))
    if cmd == "status":
        if state["pending"] is not None:
            return {"status": "incomplete", "revision": state["revision"],
                    "pending": state["pending"]["id"], "exit": 2}
        base = project_feedback(context["arms"]["feedback"],
                                task_feedback(base_rows(args.session, state, context)))
        return {"status": state["phase"], "revision": state["revision"], "base": base,
                "pending": state["pending"], "exit": 0}
    if cmd == "render":
        require(state["phase"] == "development", f"session is {state['phase']}",
                state["phase"])
        return render(context, args.session, state, args.language, args.rung)
    if cmd in ("packet", "seal"):
        require(state["phase"] == "development", f"session is {state['phase']}",
                state["phase"])
        require(args.revision == state["revision"], "fetch current packet", "stale")
        require(state["pending"] is None, "incomplete reserved attempt", "incomplete")
    if cmd == "packet":
        return {**packet(context, state), "exit": 0}
    if cmd == "seal":
        state["phase"] = "sealed"
        commit_state(args.session, state,
                     {"status": "sealed",
                      "commitment": context["issue"]["sealed_commitment"]})
        return {"status": "sealed", "revision": state["revision"], "exit": 0}
    raise RuntimeError(f"unexpected command {cmd}")


def base_rows(session, state, context=None):
    return checked_rows(session, state["base"],
                        context or state_context(session, state), base_run=True)


def main():
    try:
        result = dispatch(parser().parse_args())
    except (Refusal, OSError, ValueError, KeyError, TypeError) as error:
        result = {"status": error.status if isinstance(error, Refusal) else "malformed",
                  "reason": str(error)}
        result.update(getattr(error, "session_record", {}))
        print(canonical(result).decode("ascii"), end="")
        return 3 if result["status"] == "trusted-disagreement" else 2
    code = result.pop("exit", 0)
    print(canonical(result).decode("ascii"), end="")
    return code


if __name__ == "__main__":
    sys.exit(main())
