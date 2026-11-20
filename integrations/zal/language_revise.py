"""Plan, revise, seal and replay a bounded ZAL problem language."""
import argparse
from copy import deepcopy
import language_verdict as verdict
from contextlib import contextmanager
import fcntl
from pathlib import Path
import sys

from language_offer import claim_argument, reason, refuse
from language_verdict.grammar import IssuedGrammar
from language_credit import POLICY
from language_io import JSON_DEPTH, Reader, atomic_bytes, decode, file_bytes, hash_string, publish
from language_joint import joint, _archive_joint_view, propose_cards, read_task
from language_learn import NATIVE_MAX_CELLS, NATIVE_MAX_ROWS, NATIVE_MAX_WORK, check_declaration, checked_learn
from language_selection import (BOOLEAN_BANK_NODES, BOOLEAN_BODY_NODES, BOOLEAN_SLOTS,
                                boolean_pairs, canonical, choose, development_bank, digest)
from problem_language import (MAX_ARITY, MAX_EXPANDED_DEPTH, MAX_EXPANDED_NODES, MAX_SURFACE,
    NATIVE_INPUT_RESERVED, PROFILE, SIGNATURES, THEORY, Refusal, Stopped, admit,
    domain_values, fields, identifier, integer, native_vocabulary_name, require, rows_for)

ISSUE = "zal/language-issue/1"
CAPS = ("surface_nodes", "body_nodes", "definitions", "expanded_nodes", "expanded_depth",
        "rows", "roots", "attempts", "native_work", "native_cells", "audit_steps", "deadline")
BASE_RUN_ID = "base"
# Pre-fix event chains embedded the adapter's rows under this path. Preserve
# their hashes on resume. Issued documents and bound row files keep JSON_DEPTH.
SESSION_DEPTH = JSON_DEPTH + len(("events", 0, "result", "tasks"))


def key(value):
    return digest(canonical(value))


def read(path):
    return decode(file_bytes(path))


def port_list(ports):
    require(type(ports) is list and 0 < len(ports) <= MAX_ARITY, "invalid ports")
    names = []
    for entry in ports:
        fields(entry, "name domain", "port")
        require(identifier(entry["name"]) and entry["name"] not in names, "invalid or duplicate port")
        domain_values(entry["domain"])
        names.append(entry["name"])
    return [p["domain"]["kind"] for p in ports]


def test_record(test, adapter):
    fields(test, "schema kind relation", "test")
    require(test["schema"] == "zal/language-test/1" and test["kind"] == adapter and
            test["relation"] == "exact", "unissued original test", "different-problem")


def load_tasks(reader, path, manifest, context):
    fields(manifest, "schema tasks", "tasks")
    require(manifest["schema"] == "zal/language-tasks/1" and type(manifest["tasks"]) is list, "task manifest")
    tasks, seen = [], set()
    for task in manifest["tasks"]:
        fields(task, "id family lineage domain ports output test adapter", "task")
        require(identifier(task["id"].replace("-", "_")) and task["id"] not in seen and identifier(task["family"].replace("-", "_")),
                "duplicate or invalid task identity")
        seen.add(task["id"])
        require(type(task["lineage"]) is dict and identifier(task["lineage"].get("template_id")),
                "task lineage")
        issued = (path, canonical(task))
        task_kind = task["adapter"]["kind"]
        require(task_kind == context["issue"]["adapter"], "task adapter differs from issue", "different-problem")
        _, test = reader.get(path, task["test"])
        test_record(test, task_kind)
        port_list(task["ports"])
        require(task["domain"] == [p["domain"] for p in task["ports"]],
                "task domain disagrees with ports", "different-problem")
        profile = context["profile"]
        require(task["ports"] == profile["ports"], "task ports differ from frozen interface", "different-problem")
        domain_values(task["output"])
        require(task["output"]["kind"] == context["base"]["grammar"]["start"],
                "task output sort differs from grammar", "different-problem")
        rows = rows_for(task["domain"], context["limits"]["rows"])
        adapter = task["adapter"]
        if task_kind == "learn":
            fields(adapter, "kind original width initial_ordinals" +
                   (" historical" if "historical" in adapter else ""), "learn adapter")
            require(adapter["width"] == "i128", "native width not issued", "outside-profile")
            require(type(adapter["initial_ordinals"]) is list and
                    adapter["initial_ordinals"] == sorted({0, len(rows) - 1}) and
                    all(type(n) is int for n in adapter["initial_ordinals"]), "invalid initial label schedule")
            _, original = reader.get(path, adapter["original"], raw=True)
            loaded = {**task, "_issued": issued, "_original": original}
            if "historical" in adapter:
                _, loaded["_historical"] = reader.get(path, adapter["historical"], raw=True)
            tasks.append(loaded)
        else:
            tasks.append({**task, "_issued": issued, "_joint": read_task(reader, path, adapter, task["ports"])})
    return tasks


def executable_key(task):
    # Replace transport references by the content actually used by the adapter.
    # Family, lineage, display ID and filesystem placement carry no evidence.
    owner, issued = task["_issued"]
    declaration = decode(issued)
    reader = Reader(owner.parent)
    adapter = declaration["adapter"]
    _, test = reader.get(owner, declaration["test"])
    if adapter["kind"] == "learn":
        # load_tasks verified the executable byte digests before saving the pin.
        code = {"original": adapter["original"]["sha256"], "width": adapter["width"],
                "initial_ordinals": adapter["initial_ordinals"]}
        if "historical" in adapter:
            code["historical"] = adapter["historical"]["sha256"]
    else:
        origin, template = reader.get(owner, adapter["request_template"])
        _, holes = reader.get(owner, adapter["hole_ports"])
        _, card = reader.get(origin, template["base"])
        card.pop("id", None)
        for role in ("source", "target"):
            card[role].pop("path")  # the verified program digest stays in this endpoint
        pins = {pin["path"]: pin for pin in adapter["dependencies"]}
        sets = {role: reader.get(origin, pins[name])[1]["values"] for role, name in template["values"].items()}
        decoder = template["decoder"]
        code = {"base": card, "axes": template["encoder_axes"], "decoder": {
                    "interface": decoder["interface"], "skeleton": decoder["skeleton"]},
                "holes": holes["holes"], "values": sets}
    return key([adapter["kind"], code, declaration["domain"], declaration["output"], declaration["ports"], test])


def load_issue(path, *, check_native=True):
    path = path.absolute()
    reader = Reader(path.parent)
    raw = file_bytes(path)
    issue = decode(raw)
    fields(issue, "schema class_id question test adapter dev sealed_commitment base profile credit limits arms tools",
           "issue")
    require(issue["schema"] == ISSUE and identifier(issue["class_id"]) and type(issue["question"]) is str
            and issue["question"].strip() and issue["adapter"] in ("learn", "joint")
            and hash_string(issue["sealed_commitment"]), "invalid or unissued issue")
    pinned = {field: reader.get(path, issue[field]) for field in ("test", "base", "profile", "credit", "limits", "arms", "dev")}
    test_record(pinned["test"][1], issue["adapter"])
    profile = pinned["profile"][1]
    fields(profile, "schema ports operators literals theory", "scalar profile")
    require(profile["schema"] == PROFILE and profile["theory"] == THEORY, "unsupported scalar theory",
            "outside-profile")
    kinds = port_list(profile["ports"])
    if issue["adapter"] == "learn":
        for port in profile["ports"]:
            name = port["name"]
            require(name not in NATIVE_INPUT_RESERVED, f"native learn input name is reserved: {name}",
                    "outside-profile")
    ops = profile["operators"]
    require(type(ops) is list and ops == [op for op in SIGNATURES if op in ops], "profile operator registry")
    literals = profile["literals"]
    require(type(literals) is list and all(type(x) is list and len(x) == 2 and x[0] == "Int"
            for x in literals) and len({x[1] for x in literals if type(x[1]) is str}) == len(literals),
            "profile literal registry")
    for literal in literals:
        integer(literal[1])
    credit = pinned["credit"][1]
    fields(credit, "schema policy enabled" if "enabled" in credit else "schema policy", "credit")
    credit_enabled = credit.get("enabled", False)
    require(credit["schema"] == "zal/language-credit/1" and credit["policy"] == POLICY and
            type(credit_enabled) is bool, "unsupported credit policy", "outside-profile")
    if credit_enabled:
        refuse("scalar credit")
    allocations = pinned["limits"][1]
    fields(allocations, " ".join(CAPS), "allocations")
    limits = {}
    for name, entry in allocations.items():
        fields(entry, "value unit basis reason evidence", name)
        require(type(entry["value"]) is int and entry["value"] > 0 and all(
            type(entry[k]) is str and entry[k].strip() for k in ("unit", "basis", "reason", "evidence")),
            f"unreasoned or nonpositive allocation: {name}")
        limits[name] = entry["value"]
    require(limits["surface_nodes"] <= MAX_SURFACE and limits["body_nodes"] <= MAX_EXPANDED_NODES
            and limits["expanded_nodes"] <= MAX_EXPANDED_NODES and
            limits["expanded_depth"] <= MAX_EXPANDED_DEPTH, "native expression ceiling", "outside-profile")
    if issue["adapter"] == "learn":
        require(limits["native_work"] <= NATIVE_MAX_WORK and limits["native_cells"] <= NATIVE_MAX_CELLS
                and limits["rows"] <= NATIVE_MAX_ROWS, "native learn allocation exceeds inherited ceilings",
                "outside-profile")
    base = admit(pinned["base"][1], profile, limits)
    require(not base["definitions"], "the base cannot contain generated definitions")
    arm = pinned["arms"][1]
    fields(arm, "schema feedback seed slots", "arms")
    require(arm["schema"] == "zal/language-arms/1" and arm["feedback"] in ("full", "verdict", "blind")
            and type(arm["seed"]) is str and type(arm["slots"]) is list, "arm registration")
    require(type(issue["tools"]) is list and len(issue["tools"]) <= 1, "expected one pinned learn executable")
    tool = reader.get(path, issue["tools"][0], executable=True)[0] if issue["tools"] else None
    context = {"issue": issue, "issue_sha256": digest(raw), "path": path, "reader": reader,
               "profile": profile, "base": base, "limits": limits, "arms": arm, "tool": tool,
               "test_key": issue["test"]["sha256"], "credit_enabled": credit_enabled}
    # Capture issuer authority before exposing any working copy to an adapter.
    policy = {name: context[name] for name in ("base", "profile", "limits", "credit_enabled")}
    context["_verdict_inputs"] = (tool, canonical(policy))
    context["tasks"] = load_tasks(reader, *pinned["dev"], context)
    require(tool is not None or not context["tasks"] or issue["adapter"] == "joint", "missing native executable",
            "unissued")
    if check_native and issue["adapter"] == "learn" and context["tasks"]:
        # The issue fixes every task's port list and the output sort.
        check_declaration(deepcopy(context["tasks"][0]), deepcopy(base), tool, limits.copy())
    if issue["adapter"] == "learn" and not context["tasks"]:
        for port in profile["ports"]:
            name = port["name"]
            require(native_vocabulary_name(name), f"native vocabulary name is reserved: {name}", "outside-profile")
    shells = IssuedGrammar(base, kinds).shells
    plan = {"schema": "zal/language-plan/1", "status": "planned", "authority": "none",
            "issue_sha256": digest(raw), "test_key": context["test_key"], "adapter": issue["adapter"],
            "allocations": allocations, "base_shells": shells,
            "development_tasks": len({executable_key(t) for t in context["tasks"]}), "sealed_commitment": issue["sealed_commitment"]}
    context["plan"] = {**plan, "plan_sha256": key(plan)}
    return context


class TaskRefusal(Refusal):
    """The checked prefix of an ordered evaluation, including the refusing task."""
    def __init__(self, completed, task, error):
        super().__init__(str(error), error.status)
        self.rows = [*completed, {"task": task, "status": error.status, "reason": str(error)}]


def results(context, model, tasks, directory, controls=None):
    directory.mkdir()
    if tasks and model["definitions"] and context["issue"]["adapter"] == "learn":
        check_declaration(deepcopy(tasks[0]), deepcopy(model), context["tool"], context["limits"].copy())
    answers = []
    language_bytes = canonical(model)
    for task in tasks:
        owner, issued = task["_issued"]
        original_task = decode(issued)
        path = directory / original_task["id"]
        proposal = decode(language_bytes)
        limits = context["limits"]
        try:
            if original_task["adapter"]["kind"] == "learn":
                answer = checked_learn(deepcopy(task), proposal, path, context["tool"], limits.copy())
                # Private search diagnostics preserve measured reservations and
                # interrupted work. No public view reads this file.
                path.mkdir(exist_ok=True)
                publish(path / "proposal.json", answer)
            else:
                joint(deepcopy(task), proposal, path, limits.copy())
                # Stop before starting a fold on an incorrectly emitted request.
                verdict.joint_menu(owner, issued, language_bytes, context, path)
                propose_cards(path)
                answer = None
            answer = verdict.check_task(owner, issued, language_bytes, context, path, answer)
        except Stopped as error:
            answer = {"task": task["id"], "status": "stopped", "reason": str(error)}
        except Refusal as error:
            raise TaskRefusal(answers, task["id"], error) from error
        answers.append(answer)
    return answers


def ordered_rows(tasks, completed, reason):
    return [*completed, *({"task": task["id"], "status": "not-run", "reason": reason}
                          for task in tasks[len(completed):])]


def store_outcome(tasks, directory, completed, error=None):
    """Bind one wire-format row per issued task, including work that never ran."""
    data = canonical(ordered_rows(tasks, completed, str(error)))
    answers = decode(data)
    directory.mkdir(exist_ok=True)  # admission may refuse before the adapter creates it
    atomic_bytes(directory / "results.json", data)
    result = ({"status": error.status, "reason": str(error)} if error is not None
              else {"status": task_verdict(answers)})
    return {"id": directory.name, "results_key": digest(data),
            "result": {"attempt": directory.name, **result}}, answers


def evaluate_run(context, model, directory, controls=None, *, tasks=None):
    tasks = context["tasks"] if tasks is None else tasks
    try:
        answers = results(context, model, tasks, directory, controls)
    except Refusal as error:
        completed = error.rows if isinstance(error, TaskRefusal) else []
        return store_outcome(tasks, directory, completed, error)
    return store_outcome(tasks, directory, answers)


def base_rows(session, state, context=None):
    base = state["base"]
    # Before base runs used the common run record, rows were inline.
    return checked_rows(session, base, context or state_context(session, state), base_run=True)


def state_path(session):
    return session / "state.json"


def legacy_shell_hash(event):
    # The old writer hashed integer shell sizes before JSON made them strings.
    # Restore only those keys in this freshly decoded event. Its original hash
    # must match before the state can escape or be written again.
    result = event.get("result", {})
    sizes = {str(n): n for n in range(1, MAX_SURFACE + 1)}
    for rows in (event.get("frontier", []), result.get("tasks", []), result.get("feedback", [])):
        for row in rows:
            shells = row.get("shells") if isinstance(row, dict) else None
            if isinstance(shells, dict) and shells.keys() <= sizes.keys():
                row["shells"] = {sizes[k]: v for k, v in shells.items()}
    return key(event)


def decode_state(data):
    state = decode(data, max_depth=SESSION_DEPTH)
    events = state["events"]
    head = state["plan"] if isinstance(state["base"], list) else key([state["plan"], state["base"]])
    for revision, event in enumerate(events):
        require(event["parent_event_hash"] == head and event["prior_revision"] == revision,
                "session event binding differs", "different-problem")
        head = key(event)
        successor = events[revision + 1]["parent_event_hash"] if revision + 1 < len(events) else state["head"]
        if head != successor:
            head = legacy_shell_hash(event)
    require(head == state["head"] and len(events) == state["revision"],
            "session state does not match its event chain", "different-problem")
    last = events[-1] if events else state["base"]
    if isinstance(last, dict) and "committed_phase" in last:
        require(state["phase"] == last["committed_phase"], "committed phase differs", "different-problem")
    return state


def save_state(session, state):
    data = canonical(state)
    decode_state(data)
    atomic_bytes(state_path(session), data)


def state_at(session):
    require(state_path(session).is_file(), "unknown session", "unissued")
    return decode_state(state_path(session).read_bytes())


def state_context(session, state):
    context = load_issue(Path(state["issue"]), check_native=False)
    if context["plan"]["plan_sha256"] != state["plan"]:
        require(isinstance(state["base"], list) or "committed_phase" not in state["base"],
                "frozen plan differs", "different-problem")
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
    # Preserve the cache integrity check on newer records. Only checked rows
    # contribute to the returned feedback, including earlier original labels.
    if state["events"] and "feedback_hash" in state["events"][-1]:
        require(key(state["feedback"]) == state["events"][-1]["feedback_hash"], "cached labels differ", "different-problem")
    return history_feedback(context, session, state["base"], state["events"])


def history_feedback(context, session, base, events):
    # A digest identifies the committed producer bytes, but cannot validate a
    # label. Accumulate only labels rechecked against the pinned executable.
    labels = task_feedback(checked_rows(session, base, context, base_run=True))
    for event in events:
        if "id" in event:
            labels = task_feedback(checked_rows(session, event, context), labels)
    return labels


def packet(context, state, session=None, *, checked_feedback=None):
    if checked_feedback is None:
        checked_feedback = current_feedback(context, state, session if session is not None else context["session_dir"])
    feedback = project_feedback(context["arms"]["feedback"], checked_feedback)
    tried = [{"id": event["id"], "language_key": event.get("language_key")}
             for event in state["events"] if "id" in event]
    return {"schema": "zal/language-packet/1", "session": state["session"], "revision": state["revision"],
            "public_question": context["issue"]["question"], "test_key": context["test_key"],
            "public_interface": context["profile"], "allowed_space": context["base"],
            "capability": {"profile": PROFILE, "credit": POLICY if context["credit_enabled"] else None}, "remaining": state["remaining"],
            "tried": tried, "feedback": feedback}


def task_feedback(answers, previous=()):
    prior = {r["task"]: {v["ordinal"]: v for v in r["confirmed"]} for r in previous}
    feedback = []
    for row in answers:
        labels = prior.get(row["task"], {}) | {v["ordinal"]: v for v in row.get("feedback", [])}
        feedback.append({"task": row["task"], "status": row["status"], "reason": row.get("reason"),
                         "confirmed": list(labels.values()),
                         "counterexample": row.get("counterexample")})
    return feedback


def task_verdict(answers):
    statuses = {row["status"] for row in answers}
    if not statuses:
        return "admitted"
    return next(iter(statuses)) if len(statuses) == 1 else "mixed"


def commit_state(session, state, event):
    record = {**event, "committed_phase": state["phase"], "parent_event_hash": state["head"], "prior_revision": state["revision"]}
    state["head"] = key(record)
    state["revision"] += 1
    state["events"].append(record)
    save_state(session, state)


def open_session(context, session, planned):
    require(planned == context["plan"]["plan_sha256"], "plan digest differs", "different-problem")
    require(not session.exists(), "session directory must be new", "conflict")
    session.mkdir(mode=0o700)
    (session / "blobs").mkdir()
    (session / "runs").mkdir()
    publish(session / "opening.json", {"plan": planned, "phase": "base-running"})
    base, answers = evaluate_run(context, context["base"], session / "runs" / BASE_RUN_ID)
    failed = "reason" in base["result"]
    base["committed_phase"] = "incomplete" if failed else "development"
    state = {"schema": "zal/language-session/1", "phase": base["committed_phase"],
             "revision": 0, "session": key([planned, str(session.absolute())]), "issue": str(context["path"]),
             "plan": planned, "remaining": context["limits"]["attempts"], "feedback": task_feedback(answers),
             "head": key([planned, base]), "events": [], "base": base, "pending": None}
    save_state(session, state)
    mode = context["arms"]["feedback"]
    reply = submission_reply(session, base, mode, context, checked=answers)
    return {**reply, "status": reply["status"] if failed else "opened", "revision": 0,
            "plan_sha256": planned, "base": project_feedback(mode, state["feedback"])}


def submit(session, state, context, revision, attempt, raw, proposer="external"):
    require(identifier(attempt), "invalid attempt ID")
    require(attempt != BASE_RUN_ID, f"reserved attempt ID: {attempt}", "policy-refused")
    payload = digest(raw)
    for event in state["events"]:
        if event.get("id") == attempt:
            require(event["raw_payload_hash"] == payload and event["prior_revision"] == revision,
                    "attempt ID has different request bytes", "conflict")
            return submission_reply(session, event, context["arms"]["feedback"], context)
    require(state["phase"] == "development", f"session is {state['phase']}", state["phase"])
    require(revision == state["revision"], "fetch current packet", "stale")
    require(state["pending"] is None, "prior attempt reserved with incomplete evidence", "stopped")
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
             "plan_hash": state["plan"], "proposer_kind": proposer, "split": "development",
             "scope_key": key([state["plan"], context["test_key"], payload]),
             "counters_before": {"attempts_remaining": state["remaining"] + 1},
             "counters_after": {"attempts_remaining": state["remaining"]},
             "artifacts": [f"blobs/{payload}"], "phase": "admission"}
    mode = context["arms"]["feedback"]
    directory = session / "runs" / attempt
    try:
        value = admit(decode(raw), context["profile"], context["limits"], base=context["base"])
    except Refusal as error:
        run, answers = store_outcome(context["tasks"], directory, [], error)
    else:
        verdict.agree(canonical(value) == canonical(decode(raw)), "admission changed the submitted language")
        lang_key = key(value)
        target = session / "blobs" / lang_key
        if not target.exists():
            publish(target, value)
        event["language_key"] = lang_key
        event["phase"] = "checking"
        event["artifacts"].append(f"blobs/{lang_key}")
        run, answers = evaluate_run(context, value, directory)
    event["artifacts"].append(f"runs/{attempt}/results.json")
    event["results_key"] = run["results_key"]
    result = run["result"]
    if "language_key" in event:
        result["language_key"] = event["language_key"]
    if "reason" not in result:
        result.update(authority="none", test_key=context["test_key"])
        if mode != "full":
            result["status"] = "recorded"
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
    return submission_reply(session, state["events"][-1], mode, context, checked=answers, prior=prior_feedback)


def _record_rows(directory, event, tasks, reported):
    """Resolve current or legacy evidence at one run directory before projecting it."""
    if isinstance(event, list):
        rows = event  # historical inline base or comparison
    elif "results_key" in event:
        path = directory / "results.json"
        require(path.is_file(), "missing adapter evidence", "open")
        evidence = path.read_bytes()
        require(digest(evidence) == event["results_key"], "adapter evidence changed", "different-problem")
        rows = decode(evidence)
    else:
        result = event["result"]
        rows = result.get("tasks", event.get("frontier", []))
        if tasks is not None and "reason" in result:
            rows = ordered_rows(tasks, rows, result["reason"])
    if reported is not None:
        require(canonical(rows) == canonical(reported), "receipt differs from bound task rows", "trusted-disagreement")
    if tasks is not None:
        require([r["task"] for r in rows] == [t["id"] for t in tasks],
                "run differs from issued task order", "trusted-disagreement")
    return rows


def _archive_rows(directory, event, tasks, reported):
    rows = _record_rows(directory, event, tasks, reported)
    return [_archive_joint_view(row, directory / row["task"], True) for row in rows]


def run_rows(directory, event, tasks, *, authority, reported=None):
    rows = _record_rows(directory, event, tasks, reported)
    context, model = authority
    checked = []
    failure = event.get("result", {}) if isinstance(event, dict) else {}
    for task, row in zip(tasks, rows):
        if row["status"] == "stopped" and "reason" in failure and failure["status"] == "stopped":
            checked.append({"task": task["id"], "status": "stopped", "reason": failure["reason"]})
        elif row["status"] in ("found", "refuted", "certified-empty", "stopped", "unknown", "not-offered"):
            require(model is not None, "missing submitted language", "open")
            owner, issued = task["_issued"]
            checked.append(verdict.check_task(owner, issued, canonical(model), context, directory / task["id"], row))
        else:
            verdict.agree("reason" in failure and row["status"] in (failure["status"], "not-run"),
                          "unissued task disposition")
            checked.append({"task":task["id"], "status": "not-run" if row["status"] == "not-run" else failure["status"],
                            "reason": failure["reason"]})
    return checked


def checked_rows(session, event, context, *, base_run=False):
    tasks = context["tasks"]
    directory = session / "runs" / (BASE_RUN_ID if base_run else event["id"])
    model = context["base"] if base_run else None
    if not base_run and "language_key" in event:
        blob = session / "blobs" / event["language_key"]
        raw = verdict.artifact(blob)
        require(digest(raw) == event["language_key"], "language blob identity", "different-problem")
        submitted = verdict.artifact(session / "blobs" / event["raw_payload_hash"])
        verdict.agree(digest(submitted) == event["raw_payload_hash"] and canonical(decode(submitted)) == raw,
                      "saved language differs from submitted bytes")
        model = admit(decode(raw), context["profile"], context["limits"], base=context["base"])
    return run_rows(directory, event, tasks, authority=(context, model))


def submission_reply(session, event, mode, context, *, checked=None, prior=None):
    result = event["result"]
    rows = (checked if checked is not None else
            checked_rows(session, event, context, base_run=event["id"] == BASE_RUN_ID))
    status = task_verdict(rows)
    reply = {"attempt": event["id"], "status": status}
    if "reason" in result:
        verdict.agree(result["status"] not in ("found", "refuted", "admitted", "recorded", "completed",
                      "replayed", "transfer-supported", "certified-empty"), "unissued positive disposition")
        reply.update(status=result["status"], reason=result["reason"])
    else:
        reply.update(authority="none", test_key=context["test_key"])
        if any(r["status"] == "not-offered" for r in rows):
            reply["reason"] = reason("certified-empty")
            if mode != "full":
                reply["status"] = "not-offered"
        elif mode != "full" and event["id"] != BASE_RUN_ID:
            reply["status"] = "recorded"
    if "language_key" in event:
        reply["language_key"] = event["language_key"]
    if "prior_revision" in event:
        reply["revision"] = event["prior_revision"] + 1
    if "feedback" in result or mode != "full":
        if prior is None and mode == "full" and event["id"] != BASE_RUN_ID:
            state = state_at(session)
            prior = history_feedback(context, session, state["base"], state["events"][:event["prior_revision"]])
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
    view = {"language_key": language_key, "test_key": context["test_key"], "authority": "none",
            "adapter": context["issue"]["adapter"], "adapter_outcomes": []}
    admitted = bool(events)
    if not admitted:
        events = [e for e in state["events"] if "language_key" not in e and e.get("raw_payload_hash") == language_key]
        require(bool(events), "language was not submitted in this session", "policy-refused")
    attempts = []
    for event in events:
        result = event["result"]
        refusal = result["status"] if "reason" in result else None
        rows = checked_rows(session, event, context)
        attempts.append((event["id"], rows))
        summary = [{k: row[k] for k in ("task", "status", "reason", "scope", "counterexample",
                                        "original_sha256", "candidate_sha256") if k in row} for row in rows]
        outcome = {"status": task_verdict(rows) if rows else "not-run", "tasks": summary}
        if refusal:
            outcome.update(status=refusal, reason=result["reason"])
        view["adapter_outcomes"].append({"attempt": event["id"], **outcome})
    if not admitted:
        return {**view, "status": refusal, "typed_admission": refusal, "reason": result["reason"],
                "reading_status": "not-run"}
    value = decode(blob)
    view["typed_admission"] = "admitted"
    definitions = verdict.check_definitions(context, attempts, value, rung)
    reading = "open" if any(x["status"] != "finite-checked" for x in definitions) else "finite-checked"
    return {**view, "status": refusal or reading, "reading_status": reading, "definitions": definitions}


def symbolic(context, state, session):
    refuse("automatic completion")


def _experimental_symbolic(context, state, session):
    base = context["base"]
    require(base["grammar"]["start"] == "Bool" and base["operators"] == ["and", "or", "not"] and
            context["limits"]["body_nodes"] >= BOOLEAN_BODY_NODES and
            context["limits"]["definitions"] >= BOOLEAN_SLOTS,
            "symbolic proposer requires the issued Boolean two-slot profile", "outside-profile")
    _, libraries = boolean_pairs()
    tried = {event.get("language_key") for event in state["events"]}
    options = [p for p in libraries if key({**base, "definitions": list(p)}) not in tried]
    require(bool(options), "complete language cursor visited", "stopped")
    mode = context["arms"]["feedback"]
    feedback = project_feedback(mode, current_feedback(context, state, session))
    bank, _ = development_bank(base, context["profile"], feedback, context["limits"]["roots"],
                               BOOLEAN_BANK_NODES) if mode == "full" and feedback else ([], {})
    return {**base, "definitions": list(choose(options, bank, base["grammar"]["surface_nodes"]))}


def parser():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="command", required=True)
    for name in ("plan", "open", "packet", "candidate", "search", "status", "render", "seal", "confirm", "replay"):
        q = sub.add_parser(name)
        claim_argument(q)
        if name in ("plan", "open"):
            q.add_argument("--issue", type=Path, required=True)
        if name not in ("plan", "replay"):
            q.add_argument("--session", type=Path, required=True)
        if name == "open":
            q.add_argument("--plan-sha256", required=True)
        if name in ("packet", "candidate", "search", "seal"):
            q.add_argument("--revision", type=int, required=True)
        if name == "candidate":
            q.add_argument("--id", required=True)
            q.add_argument("--file", type=Path, required=True)
        if name == "search":
            q.add_argument("--proposer", choices=["symbolic"], required=True)
            q.add_argument("--experimental", action="store_true")
        if name == "render":
            from ladder import RUNGS
            q.add_argument("--language", required=True)
            q.add_argument("--rung", choices=RUNGS, required=True)
        if name in ("confirm", "replay"):
            q.add_argument("--private", type=Path, required=True)
        if name == "confirm":
            q.add_argument("--out", type=Path, required=True)
        if name == "replay":
            q.add_argument("--receipt", type=Path, required=True)
            q.add_argument("--issue", type=Path, help="Relocated issue with the recorded digest")
            q.add_argument("--out", type=Path, help="Fresh output directory for replay")
    return p


def dispatch(args):
    cmd = args.command
    if cmd in ("confirm", "replay"):
        refuse("transfer scoring")
    if cmd in ("plan", "open"):
        context = load_issue(args.issue)
        return context["plan"] if cmd == "plan" else open_session(context, args.session, args.plan_sha256)
    if cmd == "search" and not state_path(args.session).is_file():
        refuse("automatic completion")
    with locked(args.session) as state:
        try:
            return session_command(cmd, args, state)
        except (Refusal, OSError) as error:
            last = state["events"][-1] if state["events"] else state["base"]
            failure = Refusal(str(error), getattr(error, "status", "unavailable"))
            failure.session_record = {"phase": state["phase"], "revision": state["revision"]}
            if isinstance(last, dict):
                committed = last.get("result", last)
                if "reason" in committed:
                    failure.session_record["phase_reason"] = committed["reason"]
            raise failure from error


def session_command(cmd, args, state):
    if state["phase"] == "incomplete":
        reply = {"status": "incomplete", "phase":"incomplete", "revision": state["revision"]}
        last = state["events"][-1] if state["events"] else state["base"]
        if isinstance(last, dict) and "id" in last:
            reply["reason"] = last["result"]["reason"]
            try:
                context = state_context(args.session, state)
            except (Refusal, OSError) as error:
                reply["context"] = {"status": getattr(error, "status", "unavailable"), "reason": str(error)}
            else:
                if cmd == "candidate" and args.id == last.get("id") and args.id != BASE_RUN_ID:
                    response = submit(args.session, state, context, args.revision, args.id, file_bytes(args.file))
                    return {**response, "phase":"incomplete", "phase_reason":reply["reason"]}
                mode = "full" if cmd == "render" else context["arms"]["feedback"]
                try:
                    reply["outcome"] = submission_reply(args.session, last, mode, context)
                except (Refusal, OSError) as error:
                    reply["outcome"] = {"status": getattr(error, "status", "unavailable"), "reason": str(error)}
        elif isinstance(last, dict) and "reason" in last:
            reply["reason"] = last["reason"]
        if cmd == "search":
            reply["claim"] = {"status": "not-offered", "reason": reason("automatic completion")}
        return reply
    if cmd == "search":
        refuse("automatic completion")
    if cmd == "status" and state["phase"] in ("sealed", "confirming", "completed"):
        return {"status": state["phase"], "revision": state["revision"]}
    context = state_context(args.session, state)
    if cmd == "candidate":
        return submit(args.session, state, context, args.revision, args.id, file_bytes(args.file))
    if cmd == "status":
        base = project_feedback(context["arms"]["feedback"], task_feedback(base_rows(args.session, state, context)))
        return {"status": state["phase"], "revision": state["revision"], "base": base,
                "pending": state["pending"]}
    if cmd == "render":
        require(state["phase"] == "development", f"session is {state['phase']}", state["phase"])
        return render(context, args.session, state, args.language, args.rung)
    if cmd in ("packet", "search", "seal"):
        require(state["phase"] == "development", f"session is {state['phase']}", state["phase"])
        require(args.revision == state["revision"], "fetch current packet", "stale")
        require(state["pending"] is None, "incomplete reserved attempt", "stopped")
    if cmd == "packet":
        return packet(context, state)
    if cmd == "seal":
        state["phase"] = "sealed"
        commit_state(args.session, state, {"status": "sealed", "commitment": context["issue"]["sealed_commitment"]})
        return {"status": "sealed", "revision": state["revision"]}
    raise RuntimeError(f"unexpected command {cmd}")


def main():
    try:
        result = dispatch(parser().parse_args())
    except (Refusal, OSError, ValueError, KeyError, TypeError) as error:
        result = {"status": error.status if isinstance(error, Refusal) else "malformed", "reason": str(error)}
        result.update(getattr(error, "session_record", {}))
        print(canonical(result).decode("ascii"), end="")
        return 3 if result["status"] == "trusted-disagreement" else 2
    print(canonical(result).decode("ascii"), end="")
    status = result.get("status")
    if status == "trusted-disagreement":
        return 3
    if status == "mixed":
        return 2 if any(row["status"] in {"unknown", "stopped", "not-offered"} for row in result["tasks"]) else 1
    if status in {"planned", "opened", "admitted", "found", "development", "recorded",
                  "finite-checked", "sealed", "completed", "replayed", "transfer-supported"} or "public_question" in result:
        return 0
    return 1 if status in ("refuted", "certified-empty", "transfer-not-demonstrated") else 2


if __name__ == "__main__":
    sys.exit(main())
