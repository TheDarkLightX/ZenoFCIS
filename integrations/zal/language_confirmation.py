"""Private, one-shot family confirmation and fresh native replay."""
from language_offer import refuse
from pathlib import Path

from language_credit import score_comparison
from language_io import Reader, decode, publish
from hashlib import file_digest
from language_revise import commit_state, executable_key, key, load_issue, load_tasks, read, evaluate_run, run_rows, _archive_rows
from language_selection import canonical
from problem_language import Refusal, admit, fields, require

ARMS = ("base", "generated", "random", "first_random", "greedy")


def private_inputs(context, path):
    fields(document := read(path), "schema nonce manifest", "private opening")
    require(document["schema"] == "zal/language-confirmation/1", "private opening schema")
    nonce = document["nonce"]
    require(type(nonce) is str and len(nonce) == 64 and all(x in "0123456789abcdef" for x in nonce),
            "invalid commitment nonce")
    require(key([nonce, document["manifest"]["sha256"]]) == context["issue"]["sealed_commitment"],
            "sealed-set commitment mismatch", "different-problem")
    reader = Reader(path.absolute().parent)
    manifest_path, manifest = reader.get(path.absolute(), document["manifest"])
    fields(manifest, "schema tasks eligible lineage_excluded", "private manifest")
    tasks = load_tasks(reader, manifest_path, {"schema": manifest["schema"], "tasks": manifest["tasks"]}, context)
    ids = [t["id"] for t in tasks]
    families = {t["id"]: t["family"] for t in tasks}
    require(len(set(families.values())) >= 2, "insufficient independent families", "outside-profile")
    dev = {t["lineage"]["template_id"] for t in context["tasks"]}
    excluded = [t["id"] for t in tasks if t["lineage"]["template_id"] in dev]
    eligible = manifest["eligible"]
    require(type(eligible) is list and manifest["lineage_excluded"] == excluded and
            len(set(eligible)) == len(eligible) and set(eligible) <= set(ids) - set(excluded) and
            {families[t] for t in eligible} == set(families.values()),
            "lineage quarantine or deduplication opening mismatch", "different-problem")
    selected = [executable_key(t) for t in tasks if t["id"] in eligible]
    require(len(set(selected)) == len(selected), "duplicate executable in eligible problems", "different-problem")
    for family in set(families.values()):
        own = {t["lineage"]["template_id"] for t in tasks if t["family"] == family and t["id"] in eligible}
        others = {t["lineage"]["template_id"] for t in tasks if t["family"] != family and t["id"] in eligible}
        require(own.isdisjoint(others), "shared template across credited families", "different-problem")
    return document, tasks, ids, families, eligible, reader.opened


def _experimental_mathematical(value, directory, issued=None):
    """Compare complete checked runs. Task names belong to the issued manifest."""
    attempts = {}
    manifest = [{"id": task} for task in value["tasks"]] if issued is None else issued[1]
    for arm, tasks in value["attempts"].items():
        arm_dir = directory / arm
        rel = f"{arm}/results.json"
        reported = [tasks[t] for t in value["tasks"]]
        event = {"results_key": value["files"][rel]} if rel in value["files"] else reported
        rows = (_archive_rows(arm_dir, event, manifest, reported) if issued is None else
                run_rows(arm_dir, event, manifest, reported=reported, authority=(issued[0], issued[2][arm])))
        attempts[arm] = {row["task"]: row for row in rows}
    return {**{k: v for k, v in value.items() if k not in ("files", "issue")}, "attempts": attempts}


def file_ledger(directory):
    ledger = {}
    for path in sorted(directory.rglob("*")):
        if path.is_file() and path != directory / "receipt.json":
            with path.open("rb") as stream:
                ledger[path.relative_to(directory).as_posix()] = file_digest(stream, "sha256").hexdigest()
    return ledger


def scoring(context):
    from language_trial import python_sources, REPO
    # Bind the transitive Python scorer and its reading resources. Native
    # executable identity is already part of the issued tool manifest.
    sources = {str(p.relative_to(REPO)): file_digest_bytes(p) for p in python_sources()}
    return {"schema": "zal/language-scoring/1", "credit_enabled": context["credit_enabled"],
            "policy": context["issue"]["credit"]["sha256"], "sources_sha256": key(sources)}


def file_digest_bytes(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def score_frozen(context, private, libraries, out):
    refuse("transfer scoring")


def _experimental_score_frozen(context, private, libraries, out):
    context = {**context, "comparison": True}
    document, tasks, ids, families, eligible, opened = private_inputs(context, private)
    require(set(libraries) == set(ARMS), "frozen arm set")
    out.mkdir()
    submitted = canonical(libraries)
    proposals = decode(submitted)
    manifest = {a: admit(proposals[a], context["profile"], context["limits"], base=context["base"]) for a in ARMS}
    require(canonical(manifest) == submitted, "admission changed the frozen libraries", "trusted-disagreement")
    require(manifest["base"] == context["base"], "changed base arm", "different-problem")
    arm_keys = {a: key(d) for a, d in manifest.items()}
    arm_rows = {}
    for a in ARMS:
        control = arm_rows.get("base")
        run = out / a
        event, rows = evaluate_run(context, manifest[a], run, control, tasks=tasks)
        if "reason" in event["result"]:
            raise Refusal(event["result"]["reason"], event["result"]["status"])
        arm_rows[a] = {r["task"]: r for r in rows}
    require(arm_keys == {a: key(d) for a, d in manifest.items()},
            "frozen matched arms changed during scoring", "trusted-disagreement")
    report = score_comparison(ids, families, arm_rows, eligible)
    value = {"schema": "zal/language-receipt/1", "status": report["status"],
             "issue": str(context["path"]), "issue_sha256": context["issue_sha256"],
             "plan_sha256": context["plan"]["plan_sha256"], "test_key": context["test_key"],
             "scoring": scoring(context), "private_key": key(document), "opened_private": opened, "arm_keys": arm_keys,
             "libraries": manifest, "tasks": ids, "families": families, "eligible": eligible,
             "attempts": arm_rows, "comparison": report, "files": file_ledger(out)}
    publish(out / "receipt.json", value)
    return value


def confirm(context, state, session, private, out):
    refuse("transfer scoring")


def _experimental_confirm(context, state, session, private, out):
    require(state["phase"] == "sealed", "confirmation requires a sealed session", "unissued")
    require(not out.exists(), "confirmation output directory must be new", "conflict")
    arms_path = session / "libraries.json"
    require(arms_path.is_file(), "no frozen comparison arms", "unissued")
    issued = decode(arms_path.read_bytes())
    require(key(issued) == state.get("arms_key"), "frozen arm digest differs", "different-problem")
    private_inputs(context, private)
    state["phase"] = "confirming"
    commit_state(session, state, {"status": "confirming", "arms": state["arms_key"]})
    try:
        result = score_frozen(context, private, issued, out)
    except (Refusal, OSError, ValueError, KeyError) as error:
        state["phase"] = "incomplete"
        commit_state(session, state, {"status": "incomplete", "reason": str(error)})
        raise
    state["phase"] = "completed"
    commit_state(session, state, {"status": result["status"], "receipt": key(result)})
    return {"status": result["status"], "receipt_sha256": key(result), "comparison": result["comparison"]}


def replay(receipt, private, out=None, *, issue=None):
    refuse("transfer scoring")


def _experimental_replay(receipt, private, out=None, *, issue=None):
    original = decode(receipt.read_bytes())
    require(original["schema"] == "zal/language-receipt/1", "invalid receipt schema")
    require(file_ledger(receipt.parent) == original["files"],
            "missing or changed native artifacts", "different-problem")
    context = load_issue(issue if issue is not None else Path(original["issue"]))
    require(context["plan"]["plan_sha256"] == original["plan_sha256"] and
            context["issue_sha256"] == original["issue_sha256"],
            "receipt bound to another issue", "different-problem")
    fresh_dir = out or receipt.parent.with_name(receipt.parent.name + "-replay")
    require(not fresh_dir.resolve().is_relative_to(receipt.parent.resolve()) and not fresh_dir.exists(),
            "replay requires a fresh directory outside the receipt archive", "conflict")
    if "scoring" in original:
        require(original["scoring"] == scoring(context), "registered scoring policy or sources differ",
                "trusted-disagreement")
    elif context["issue"]["adapter"] == "learn":
        raise Refusal("legacy scalar receipt requires its registered scoring sources", "trusted-disagreement")
    score_frozen(context, private, original["libraries"], fresh_dir)
    fresh = decode((fresh_dir / "receipt.json").read_bytes())
    if "scoring" not in original:  # v1 joint archives predate scalar policy provenance
        fresh.pop("scoring")
    # Bind all directory components to freshly issued identities before resolving old paths.
    require(original["tasks"] == fresh["tasks"] and set(original["attempts"]) == set(fresh["attempts"]) and
            all(rows.keys() == fresh["attempts"][arm].keys() for arm, rows in original["attempts"].items()),
            "receipt arm or task ids differ", "trusted-disagreement")
    require(canonical(original["libraries"]) == canonical(fresh["libraries"]) and original["arm_keys"] == fresh["arm_keys"],
            "receipt libraries differ from admitted arms", "trusted-disagreement")
    _, tasks, *_ = private_inputs(context, private)
    authority = context, tasks, fresh["libraries"]
    require(canonical(_experimental_mathematical(fresh, fresh_dir)) == canonical(_experimental_mathematical(original, receipt.parent, authority)),
            "fresh replay disagrees", "trusted-disagreement")
    return {"status": "replayed", "receipt_sha256": key(original), "comparison": original["comparison"]}
