"""Load a pinned zal/language-issue/2 document and its bound files.

The loader is the only issuer-side input path the check has. A joint
adapter's validation imports the family judge; scalar issues load nothing
outside this package.
"""
import math
import time

from .wire import (CallBudget, Deadline, DOCUMENT_BYTES, Reader, Refusal, canonical, decode, digest,
                   fields, file_bytes, hash_string, read_json, require)
from .model import (INTEGER_MIN, INTEGER_MAX, MAX_ARITY, MAX_EXPANDED_DEPTH,
                    MAX_EXPANDED_NODES, MAX_NAME_BYTES, MAX_SURFACE,
                    NATIVE_INPUT_RESERVED, PROFILE, SIGNATURES, THEORY, admit,
                    domain_values, identifier, integer, native_vocabulary_name)


ISSUE = "zal/language-issue/2"
TABLE_SCHEMA = "zal/language-table/1"
# The native worker admits at most this many tuples. The table envelope has a
# bounded task identifier, a SHA-256 and one comma per adjacent pair of i128s.
ROW_LIMIT = 4_096
_TABLE_FRAME = canonical({"schema": TABLE_SCHEMA, "task": "x" * MAX_NAME_BYTES,
                          "original_sha256": "f" * 64, "values": []})
TABLE_BYTES = len(_TABLE_FRAME) + ROW_LIMIT * len(str(INTEGER_MIN)) + ROW_LIMIT - 1
# The pinned worker's own learn reservations; issues may only tighten them.
NATIVE_MAX_WORK = 2_000_000
NATIVE_MAX_CELLS = 1_000_000

CAPS = ("surface_nodes", "body_nodes", "definitions", "expanded_nodes", "expanded_depth",
        "rows", "roots", "attempts", "native_work", "native_cells", "reading_rows")
OPERATION_LIMITS = frozenset({"check_calls", "deadline"})


def domain_size(carriers):
    return math.prod(c.stop - c.start if isinstance(c, range) else len(c) for c in carriers)


def domain_rows(domains):
    """The native row order: the product of each declared domain, in order."""
    carriers = [domain_values(d) for d in domains]
    require(domain_size(carriers) <= ROW_LIMIT, "domain exceeds the worker row ceiling",
            "outside-profile")
    from itertools import product
    return list(product(*carriers))


def port_list(ports, *, learn=False):
    require(type(ports) is list and 0 < len(ports) <= MAX_ARITY, "invalid ports")
    names = []
    for entry in ports:
        fields(entry, "name domain", "port")
        require(identifier(entry["name"]) and entry["name"] not in names,
                "invalid or duplicate port")
        domain_values(entry["domain"])
        if learn:
            name = entry["name"]
            require(native_vocabulary_name(name) and name not in NATIVE_INPUT_RESERVED,
                    f"reserved native input name: {name}", "outside-profile")
        names.append(entry["name"])
    return [p["domain"]["kind"] for p in ports]


def test_record(test, adapter):
    fields(test, "schema kind relation", "test")
    require(test["schema"] == "zal/language-test/1" and test["kind"] == adapter and
            test["relation"] == "exact", "unissued original test", "different-problem")


def load_table(reader, owner, pin, task, output, row_count):
    _, table = reader.get(owner, pin, cap=TABLE_BYTES)
    fields(table, "schema task original_sha256 values", "language table")
    require(table["schema"] == TABLE_SCHEMA, "language-table profile")
    require(table["task"] == task["id"]
            and table["original_sha256"] == task["adapter"]["original"]["sha256"],
            "table binds another task or original", "different-problem")
    values = table["values"]
    require(type(values) is list and len(values) == row_count,
            "table row count differs from issued domain", "different-problem")
    kind = output["kind"]
    for value in values:
        if kind == "Bool":
            require(type(value) is bool, "Bool table value", "different-problem")
        else:
            require(type(value) is int and not isinstance(value, bool)
                    and INTEGER_MIN <= value <= INTEGER_MAX, "i128 table value",
                    "different-problem")
    return values


def load_tasks(reader, path, manifest, context, *, tables=True):
    fields(manifest, "schema tasks", "tasks")
    require(manifest["schema"] == "zal/language-tasks/1" and type(manifest["tasks"]) is list,
            "task manifest")
    tasks, seen = [], set()
    for task in manifest["tasks"]:
        fields(task, "id family lineage domain ports output test adapter", "task")
        require(type(task["id"]) is str and type(task["family"]) is str
                and identifier(task["id"].replace("-", "_")) and task["id"] not in seen
                and identifier(task["family"].replace("-", "_")),
                "duplicate or invalid task identity")
        seen.add(task["id"])
        require(type(task["lineage"]) is dict and identifier(task["lineage"].get("template_id")),
                "task lineage")
        issued = (path, canonical(task))
        require(type(task["adapter"]) is dict and "kind" in task["adapter"], "task adapter")
        task_kind = task["adapter"]["kind"]
        require(task_kind == context["issue"]["adapter"], "task adapter differs from issue",
                "different-problem")
        _, test = reader.get(path, task["test"])
        test_record(test, task_kind)
        port_list(task["ports"], learn=task_kind == "learn")
        require(task["domain"] == [p["domain"] for p in task["ports"]],
                "task domain disagrees with ports", "different-problem")
        require(task["ports"] == context["profile"]["ports"],
                "task ports differ from frozen interface", "different-problem")
        domain_values(task["output"])
        require(task["output"]["kind"] == context["base"]["grammar"]["start"],
                "task output sort differs from grammar", "different-problem")
        require(domain_size(map(domain_values, task["domain"])) <= context["limits"]["rows"],
                "domain exceeds issued row allocation", "outside-profile")
        adapter = task["adapter"]
        if task_kind == "learn":
            rows = domain_rows(task["domain"])
            fields(adapter, "kind original width initial_ordinals table", "learn adapter")
            require(adapter["width"] == "i128", "native width not issued", "outside-profile")
            require(type(adapter["initial_ordinals"]) is list and
                    adapter["initial_ordinals"] == sorted({0, len(rows) - 1}) and
                    all(type(n) is int for n in adapter["initial_ordinals"]),
                    "invalid initial label schedule")
            _, original = reader.get(path, adapter["original"], raw=True)
            table = load_table(reader, path, adapter["table"], task, task["output"],
                               len(rows)) if tables else None
            tasks.append({**task, "_issued": issued, "_rows": rows, "_original": original,
                          "_table": table})
        else:
            from .joint import read_task
            tasks.append({**task, "_issued": issued,
                          "_joint": read_task(reader, path, adapter, task["ports"])})
    return tasks


def load_issue(path):
    """Return an admitted issue only after verifying every scalar task."""
    return _read_issue(path, tables=True)


def derive_table(path, task_id):
    """The draft path only emits a table derived from the executable original."""
    context = _read_issue(path, tables=False)
    task = next((t for t in context["tasks"] if t["id"] == task_id
                 and t["adapter"]["kind"] == "learn"), None)
    require(task is not None, "issue names no such learn task")
    from .original import evaluate_originals
    evaluate_originals(context, [task], compare=False)
    return {"schema": TABLE_SCHEMA, "task": task_id,
            "original_sha256": task["adapter"]["original"]["sha256"], "values": task["_table"]}


def _read_issue(path, *, tables):
    started = time.monotonic()
    path = path.absolute()
    reader = Reader(path.parent)
    raw = file_bytes(path)
    issue = decode(raw)
    fields(issue, "schema class_id question test adapter dev sealed_commitment base profile "
           "limits arms tools", "issue")
    require(issue["schema"] == ISSUE and identifier(issue["class_id"])
            and type(issue["question"]) is str and issue["question"].strip()
            and issue["adapter"] in ("learn", "joint")
            and hash_string(issue["sealed_commitment"]), "invalid or unissued issue")
    pinned = {field: reader.get(path, issue[field])
              for field in ("test", "base", "profile", "limits", "arms", "dev")}
    test_record(pinned["test"][1], issue["adapter"])
    profile = pinned["profile"][1]
    fields(profile, "schema ports operators literals theory", "scalar profile")
    require(profile["schema"] == PROFILE and profile["theory"] == THEORY,
            "unsupported scalar theory", "outside-profile")
    port_list(profile["ports"], learn=issue["adapter"] == "learn")
    ops = profile["operators"]
    require(type(ops) is list and ops == [op for op in SIGNATURES if op in ops],
            "profile operator registry")
    literals = profile["literals"]
    require(type(literals) is list
            and all(type(x) is list and len(x) == 2 and x[0] == "Int" for x in literals)
            and len({x[1] for x in literals if type(x[1]) is str}) == len(literals),
            "profile literal registry")
    for literal in literals:
        integer(literal[1])
    allocations = pinned["limits"][1]
    require(type(allocations) is dict and set(CAPS) <= allocations.keys()
            and allocations.keys() - set(CAPS) <= OPERATION_LIMITS
            and not OPERATION_LIMITS.isdisjoint(allocations), "allocations: unexpected fields")
    limits = {}
    for name, entry in allocations.items():
        fields(entry, "value unit basis reason evidence", name)
        require(type(entry["value"]) is int and entry["value"] > 0 and all(
            type(entry[k]) is str and entry[k].strip() for k in ("unit", "basis", "reason",
                                                                 "evidence")),
                f"unreasoned or nonpositive allocation: {name}")
        limits[name] = entry["value"]
    require(limits["surface_nodes"] <= MAX_SURFACE and limits["body_nodes"] <= MAX_EXPANDED_NODES
            and limits["expanded_nodes"] <= MAX_EXPANDED_NODES
            and limits["expanded_depth"] <= MAX_EXPANDED_DEPTH,
            "native expression ceiling", "outside-profile")
    if issue["adapter"] == "learn":
        require(limits["rows"] <= ROW_LIMIT, "issued row allocation exceeds the worker ceiling",
                "outside-profile")
        require(limits["native_work"] <= NATIVE_MAX_WORK
                and limits["native_cells"] <= NATIVE_MAX_CELLS,
                "native learn allocation exceeds inherited ceilings", "outside-profile")
    base = admit(pinned["base"][1], profile, limits)
    require(not base["definitions"], "the base cannot contain generated definitions")
    arm = pinned["arms"][1]
    fields(arm, "schema feedback seed slots", "arms")
    require(arm["schema"] == "zal/language-arms/1" and arm["feedback"] in ("full", "verdict", "blind")
            and type(arm["seed"]) is str and type(arm["slots"]) is list, "arm registration")
    require(type(issue["tools"]) is list and len(issue["tools"]) <= 1,
            "expected one pinned learn executable")
    tool = reader.get(path, issue["tools"][0], executable=True)[0] if issue["tools"] else None
    context = {"issue": issue, "issue_sha256": digest(raw), "path": path, "reader": reader,
               "profile": profile, "base": base, "limits": limits, "arms": arm, "tool": tool,
               "test_key": issue["test"]["sha256"]}
    context["deadline"] = Deadline(limits.get("deadline"), started)
    context["calls"] = CallBudget(limits.get("check_calls"))
    with context["deadline"].checking():
        context["tasks"] = load_tasks(reader, *pinned["dev"], context, tables=tables)
    context["tables"] = []
    if tables and issue["adapter"] == "learn" and context["tasks"]:
        from .original import evaluate_originals
        context["tables"] = evaluate_originals(context, context["tasks"], compare=True)
    context["deadline"].remaining()
    return context
