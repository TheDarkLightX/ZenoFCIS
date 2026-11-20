"""Plan, revise, seal and replay a bounded ZAL problem language.

This module is the session ledger. Producers (language_learn, language_joint)
return candidates; the standalone check in language_verdict decides every
verdict as its own process. The ledger stores the check's verdict bytes
verbatim, verifies their issue/language/candidate digests on readback, prints
them in the full feedback arm, answers "recorded" in the masked arms, and
returns the check's exit code. It computes no language status.
"""
import argparse
from contextlib import contextmanager
from copy import deepcopy
import fcntl
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from language_io import atomic_bytes, decode, file_bytes, hash_string, publish
from language_joint import joint, propose_cards
from language_learn import check_declaration, learns
from language_offer import claim_argument
from language_verdict.cli import POSITIVE, VERDICT_SCHEMA
from language_verdict.grammar import IssuedGrammar
from language_verdict.issue import load_issue
from language_verdict.wire import (JSON_DEPTH, Refusal, Stopped, agree, canonical,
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
    report = subprocess.run(command, capture_output=True)
    return report.stdout, report.returncode


def bound_verdict(stdout, context, language_bytes, candidate_bytes):
    """A stored verdict must bind exactly the inputs it was produced from."""
    doc = decode(stdout)
    require(doc.get("schema") == VERDICT_SCHEMA
            and doc.get("issue_sha256") == context["issue_sha256"]
            and doc.get("language_sha256") == digest(language_bytes)
            and doc.get("candidate_sha256") == (digest(candidate_bytes)
                                                if candidate_bytes is not None else None),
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
                "table": digest(canonical(task["_table"])), "width": adapter["width"],
                "initial_ordinals": adapter["initial_ordinals"],
                "executable": tools[0]["sha256"] if tools else None}
    else:
        joint_data = task["_joint"]
        request = joint_data["request"]
        code = {"endpoints": {role: joint_data["base"][role]["sha256"]
                              for role in ("source", "target")},
                "axes": request["encoder_axes"],
                "decoder": {"interface": request["decoder"]["interface"],
                            "skeleton": request["decoder"]["skeleton"]},
                "holes": joint_data["holes"],
                "values": {role: [digest(canonical(row)) for row in rows]
                           for role, rows in joint_data["sets"].items()}}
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


class TaskRefusal(Refusal):
    """The checked prefix of an ordered evaluation, including the refusing task."""
    def __init__(self, completed, task, error):
        super().__init__(str(error), error.status)
        self.rows = [*completed, {"task": task, "status": error.status, "reason": str(error)}]


def run_checks(context, model, directory):
    """Produce candidates and store one bound verdict row per issued task."""
    tasks = context["tasks"]
    adapter = context["issue"]["adapter"]
    kind = "scalar" if adapter == "learn" else "card"
    language_bytes = canonical(model)
    directory.mkdir()
    atomic_bytes(directory / "language.json", language_bytes)
    stdout, _ = checked("admission", context, directory / "language.json")
    atomic_bytes(directory / "admission.json", stdout)
    doc = bound_verdict(stdout, context, language_bytes, None)
    if doc["status"] != "admitted":
        evidence = doc.get("evidence", {})
        raise Refusal(evidence.get("reason", "admission refused"),
                      evidence.get("class", "no-verdict"))
    if adapter == "learn" and tasks:
        check_declaration(deepcopy(tasks[0]), deepcopy(model), context["tool"],
                          dict(context["limits"]))
    rows = []
    for task in tasks:
        path = directory / task["id"]
        path.mkdir()
        try:
            if adapter == "learn":
                candidate = learns(task, model, path, context["tool"],
                                   dict(context["limits"]))
            else:
                joint(task, model, path, dict(context["limits"]))
                candidate = propose_cards(path, task["id"])
        except Stopped as error:
            rows.append({"task": task["id"], "status": "stopped", "reason": str(error)})
            continue
        except Refusal as error:
            raise TaskRefusal(rows, task["id"], error) from error
        candidate_bytes = canonical(candidate)
        atomic_bytes(path / "candidate.json", candidate_bytes)
        stdout, _ = checked(kind, context, directory / "language.json",
                            path / "candidate.json")
        atomic_bytes(path / "verdict.json", stdout)
        doc = bound_verdict(stdout, context, language_bytes, candidate_bytes)
        agree(doc["evidence"].get("task", task["id"]) == task["id"],
              "verdict names another task")
        row = {"task": task["id"], "status": doc["status"],
               "verdict_sha256": digest(stdout)}
        if doc["status"] == "no-verdict" and doc.get("evidence", {}).get("class"):
            row["class"] = doc["evidence"]["class"]
        if "lowest_failing_row" in doc.get("evidence", {}):
            row["counterexample"] = doc["evidence"]["lowest_failing_row"]
        if adapter == "learn":
            # Feedback names only rows the verdict itself decided: every row
            # below the lowest failure, or the whole pinned table.
            last = len(task["_rows"]) if doc["status"] == "qualified" \
                else doc["evidence"].get("lowest_failing_row", {}).get("ordinal", 0)
            row["confirmed"] = [{"ordinal": i, "input": list(task["_rows"][i]),
                                 "required": task["_table"][i]}
                                for i in range(last)]
        rows.append(row)
    return rows


def ordered_rows(tasks, completed, reason):
    return [*completed, *({"task": task["id"], "status": "not-run", "reason": reason}
                          for task in tasks[len(completed):])]


def store_outcome(tasks, directory, completed, error=None):
    """Bind one wire-format row per issued task, including work that never ran."""
    data = canonical(ordered_rows(tasks, completed, str(error)))
    answers = decode(data)
    directory.mkdir(exist_ok=True)
    atomic_bytes(directory / "results.json", data)
    if error is not None:
        result = {"attempt": directory.name, "status": error.status, "reason": str(error)}
    else:
        result = {"attempt": directory.name, "status": "recorded",
                  "positive": all(row["status"] in POSITIVE for row in answers),
                  "disagreement": any(row.get("class") == "trusted-disagreement"
                                      for row in answers)}
    return {"id": directory.name, "results_key": digest(data), "result": result}, answers


def evaluate_run(context, model, directory):
    try:
        rows = run_checks(context, model, directory)
    except Refusal as error:
        completed = error.rows if isinstance(error, TaskRefusal) else []
        return store_outcome(context["tasks"], directory, completed, error)
    return store_outcome(context["tasks"], directory, rows)


def state_path(session):
    return session / "state.json"


def decode_state(data):
    state = decode(data, max_depth=SESSION_DEPTH)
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
    if isinstance(last, dict) and "committed_phase" in last:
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
    if context["plan"]["plan_sha256"] != state["plan"]:
        plan = dict(context["plan"], development_tasks=len(context["tasks"]))
        plan.pop("plan_sha256")
        require(key(plan) == state["plan"], "frozen plan differs", "different-problem")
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
        return [r["status"] for r in records]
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
    require(not session.exists(), "session directory must be new", "conflict")
    session.mkdir(mode=0o700)
    (session / "blobs").mkdir()
    (session / "runs").mkdir()
    publish(session / "opening.json", {"plan": planned, "phase": "base-running"})
    base, answers = evaluate_run(context, context["base"], session / "runs" / BASE_RUN_ID)
    failed = "reason" in base["result"]
    base["committed_phase"] = "incomplete" if failed else "development"
    state = {"schema": "zal/language-session/1", "phase": base["committed_phase"],
             "revision": 0, "session": key([planned, str(session.absolute())]),
             "issue": str(context["path"]), "plan": planned,
             "remaining": context["limits"]["attempts"],
             "feedback": task_feedback(answers),
             "head": key([planned, base]), "events": [], "base": base, "pending": None}
    save_state(session, state)
    mode = context["arms"]["feedback"]
    reply = submission_reply(session, base, mode, context, checked=answers)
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
    require(state["pending"] is None, "prior attempt reserved with incomplete evidence",
            "stopped")
    require(state["remaining"] > 0, "proposal allocation exhausted", "stopped")
    prior_feedback = current_feedback(context, state, session)
    packet_hash = key(packet(context, state, session, checked_feedback=prior_feedback))
    raw_path = session / "blobs" / payload
    if not raw_path.exists():
        atomic_bytes(raw_path, raw)
    state["remaining"] -= 1
    state["pending"] = {"id": attempt, "hash": payload, "revision": revision}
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
    try:
        model = decode(raw)
    except Refusal as error:
        run, answers = store_outcome(context["tasks"], directory, [], error)
    else:
        lang_key = digest(canonical(model))
        target = session / "blobs" / lang_key
        if not target.exists():
            atomic_bytes(target, canonical(model))
        event["language_key"] = lang_key
        event["phase"] = "checking"
        event["artifacts"].append(f"blobs/{lang_key}")
        run, answers = evaluate_run(context, model, directory)
    event["artifacts"].append(f"runs/{attempt}/results.json")
    event["results_key"] = run["results_key"]
    result = run["result"]
    if "language_key" in event:
        result["language_key"] = event["language_key"]
    if "reason" not in result:
        result.update(authority="none", test_key=context["test_key"])
    elif result["status"] == "trusted-disagreement":
        state["phase"] = "incomplete"
    state["feedback"] = task_feedback(answers, prior_feedback)
    result["feedback"] = project_feedback(mode, state["feedback"])
    result["revision"] = revision + 1
    if mode == "full":
        result["opened_inputs"] = context["reader"].opened
    event["result"] = result
    event["feedback_hash"] = key(state["feedback"])
    state["pending"] = None
    commit_state(session, state, event)
    return submission_reply(session, state["events"][-1], mode, context,
                            checked=answers, prior=prior_feedback)


def _record_rows(directory, event, tasks):
    """Resolve evidence at one run directory: bound bytes or an ordered refusal."""
    if "results_key" in event:
        path = directory / "results.json"
        require(path.is_file(), "missing adapter evidence", "open")
        evidence = path.read_bytes()
        require(digest(evidence) == event["results_key"], "adapter evidence changed",
                "different-problem")
        rows = decode(evidence)
    else:
        result = event["result"]
        rows = result.get("tasks", event.get("frontier", []))
        if "reason" in result:
            rows = ordered_rows(tasks, rows, result["reason"])
    require([r["task"] for r in rows] == [t["id"] for t in tasks],
            "run differs from issued task order", "trusted-disagreement")
    return rows


def checked_rows(session, event, context, *, base_run=False):
    """Reload a run's verdicts and re-run each check; a difference is tampering."""
    tasks = context["tasks"]
    directory = session / "runs" / (BASE_RUN_ID if base_run else event["id"])
    rows = _record_rows(directory, event, tasks)
    if all("verdict_sha256" not in row for row in rows):
        return rows
    adapter = context["issue"]["adapter"]
    kind = "scalar" if adapter == "learn" else "card"
    language_path = directory / "language.json"
    language_bytes = file_bytes(language_path)
    if base_run:
        require(language_bytes == canonical(context["base"]), "base language changed",
                "different-problem")
    out = []
    for row in rows:
        if "verdict_sha256" not in row:
            out.append(row)
            continue
        path = directory / row["task"]
        verdict_bytes = file_bytes(path / "verdict.json")
        require(digest(verdict_bytes) == row["verdict_sha256"], "verdict bytes changed",
                "different-problem")
        candidate_bytes = file_bytes(path / "candidate.json")
        doc = bound_verdict(verdict_bytes, context, language_bytes, candidate_bytes)
        fresh, _ = checked(kind, context, language_path, path / "candidate.json")
        agree(fresh == verdict_bytes, "check re-run differs from the stored verdict")
        out.append({**row, "verdict": doc})
    return out


def run_exit(result):
    """The check's exit code for a stored run: 0 all-positive, 3 disagreement."""
    if result.get("status") == "trusted-disagreement" or result.get("disagreement"):
        return 3
    if "reason" in result:
        return 2
    return 0 if result.get("positive") else 2


def submission_reply(session, event, mode, context, *, checked=None, prior=None):
    result = event["result"]
    rows = (checked if checked is not None else
            checked_rows(session, event, context, base_run=event["id"] == BASE_RUN_ID))
    reply = {"attempt": event["id"], "status": result["status"], "exit": run_exit(result)}
    if "reason" in result:
        reply["reason"] = result["reason"]
    if "language_key" in event:
        reply["language_key"] = event["language_key"]
    if "prior_revision" in event:
        reply["revision"] = event["prior_revision"] + 1
    if "feedback" in result or mode != "full":
        if prior is None and mode == "full" and event["id"] != BASE_RUN_ID:
            state = state_at(session)
            prior = history_feedback(context, session, state["base"],
                                     state["events"][:event["prior_revision"]])
        reply["feedback"] = project_feedback(mode, task_feedback(rows, prior or ()))
    if mode == "full":
        reply["tasks"] = rows
        if "opened_inputs" in result:
            reply["opened_inputs"] = list(context["reader"].opened)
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
    admitted = bool(events)
    if not admitted:
        events = [e for e in state["events"] if "language_key" not in e
                  and e.get("raw_payload_hash") == language_key]
        require(bool(events), "language was not submitted in this session",
                "policy-refused")
    refusal = None
    for event in events:
        result = event["result"]
        refusal = result["status"] if "reason" in result else None
        rows = checked_rows(session, event, context)
        summary = [{k: row[k] for k in ("task", "status", "reason", "class",
                                        "counterexample", "verdict_sha256") if k in row}
                   for row in rows]
        outcome = {"status": refusal or "recorded", "tasks": summary}
        if refusal:
            outcome["reason"] = result["reason"]
        view["adapter_outcomes"].append({"attempt": event["id"], **outcome})
    if not admitted:
        return {**view, "status": refusal, "admission": refusal,
                "reason": events[-1]["result"]["reason"], "reading_status": "not-run"}
    model = decode(blob)
    view["admission"] = "admitted"
    definitions = []
    with TemporaryDirectory() as scratch:
        scratch = Path(scratch)
        for word in model["definitions"]:
            candidate = scratch / "candidate.json"
            atomic_bytes(candidate, canonical({"word": word["id"]}))
            stdout, _ = checked("reading", context, path, candidate)
            doc = decode(stdout)
            if doc.get("evidence", {}).get("round_trips"):
                doc["evidence"]["round_trips"] = {
                    rung: doc["evidence"]["round_trips"][rung]}
            definitions.append(doc)
    reading = "open" if any(d["status"] != "reading-checked" for d in definitions) \
        else "reading-checked"
    return {**view, "status": refusal or reading, "reading_status": reading,
            "definitions": definitions}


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
    return p


def dispatch(args):
    cmd = args.command
    if cmd in ("plan", "open"):
        context = issue_context(args.issue)
        return context["plan"] if cmd == "plan" else open_session(
            context, args.session, args.plan_sha256)
    with locked(args.session) as state:
        try:
            return session_command(cmd, args, state)
        except (Refusal, OSError) as error:
            last = state["events"][-1] if state["events"] else state["base"]
            failure = Refusal(str(error), getattr(error, "status", "unavailable"))
            failure.session_record = {"phase": state["phase"],
                                      "revision": state["revision"]}
            if isinstance(last, dict):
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
                    response = submit(args.session, state, context, args.revision,
                                      args.id, file_bytes(args.file))
                    return {**response, "phase": "incomplete",
                            "phase_reason": reply["reason"]}
                mode = "full" if cmd == "render" else context["arms"]["feedback"]
                try:
                    reply["outcome"] = submission_reply(args.session, last, mode, context)
                except (Refusal, OSError) as error:
                    reply["outcome"] = {"status": getattr(error, "status", "unavailable"),
                                        "reason": str(error)}
        elif isinstance(last, dict) and "reason" in last:
            reply["reason"] = last["reason"]
        return reply
    if cmd == "status" and state["phase"] in ("sealed", "completed"):
        return {"status": state["phase"], "revision": state["revision"], "exit": 0}
    context = state_context(args.session, state)
    if cmd == "candidate":
        return submit(args.session, state, context, args.revision, args.id,
                      file_bytes(args.file))
    if cmd == "status":
        base = project_feedback(context["arms"]["feedback"],
                                task_feedback(base_rows(args.session, state, context)))
        return {"status": state["phase"], "revision": state["revision"], "base": base,
                "pending": state["pending"], "exit": 0}
    if cmd == "render":
        require(state["phase"] == "development", f"session is {state['phase']}",
                state["phase"])
        view = render(context, args.session, state, args.language, args.rung)
        view["exit"] = 3 if any(d.get("evidence", {}).get("class")
                                == "trusted-disagreement"
                                for d in view.get("definitions", [])) else \
            0 if view["reading_status"] == "reading-checked" else 2
        return view
    if cmd in ("packet", "seal"):
        require(state["phase"] == "development", f"session is {state['phase']}",
                state["phase"])
        require(args.revision == state["revision"], "fetch current packet", "stale")
        require(state["pending"] is None, "incomplete reserved attempt", "stopped")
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
