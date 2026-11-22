"""Produce a scalar candidate: run native learn, then name the syntax rank.

The producer answers the worker's label questions from the issue's pinned
table, never from its own evaluation. It returns {"task", "rank"}; the
standalone check decides whether that rank is a witness.
"""
from pathlib import Path
from tempfile import TemporaryDirectory

from language_io import CallBudget, Native, atomic_bytes, publish
from language_verdict.wire import Interrupted, Refusal, Stopped, require
from problem_language import (declaration, expand, integer, observe,
                              syntax_rank, term_size)


# The pinned supervisor emits this after a completed child result fails JSON
# decoding. The max-depth fixture hits the same transport boundary on retry.
NATIVE_RESULT_JSON_STOP = "contained-result-json"


def native_stop(reason):
    if reason == NATIVE_RESULT_JSON_STOP or (
            isinstance(reason, str) and reason.startswith("learn-") and reason.endswith("-budget")):
        return Stopped(reason)
    return Interrupted(reason)


def native_calls(limits):
    return limits["calls"] if "calls" in limits else CallBudget(limits.get("check_calls"))


def check_declaration(task, language, executable, limits):
    """Exercise the native vocabulary constructor and parse the actual printed bodies.

    The v2 reader constructs the vocabulary and primitives before the first
    positive enumeration debit. A zero-work probe reaches exactly that boundary.
    """
    with TemporaryDirectory() as scratch:
        path = Path(scratch) / "declaration.json"
        publish(path, declaration(task, language, []))
        native = Native(executable, path.parent / "native", limits.get("deadline"), native_calls(limits))
        code, report = native.run("loop", "learn", "--spec", path, "--max-work", 0,
                                  "--max-cells", 0)
    detail = report.get("detail", {})
    reason = detail.get("reason")
    status = report.get("status")
    if code == 1 and status == "refused":
        raise Refusal(f"native declaration refused: {reason}", "outside-profile")
    if code == 2 and status == "inconclusive" and reason != "learn-work-budget":
        raise Interrupted(f"native declaration check: {reason}")
    usage = detail.get("usage", {})
    require((code, status, reason, usage.get("work"), usage.get("cells")) ==
            (2, "inconclusive", "learn-work-budget", 0, 0),
            "unexpected native declaration check", "trusted-disagreement")


def learns(task, language, task_dir, executable, limits):
    """Return the rank of the worker's determined representative, or no candidate."""
    task_dir.mkdir(exist_ok=True)
    native = Native(executable, task_dir / "native", limits.get("deadline"), native_calls(limits))
    rows, table, output = task["_rows"], task["_table"], task["output"]
    kinds = [d["kind"] for d in task["domain"]]
    confirmed = {}
    work = cells = 0
    attempts = []

    def label(ordinal):
        require(type(ordinal) is int and 0 <= ordinal < len(rows)
                and ordinal not in confirmed,
                "repeated or outside-domain native question", "trusted-disagreement")
        confirmed[ordinal] = table[ordinal]

    def invoke():
        nonlocal work, cells
        remaining_work = limits["native_work"] - work
        remaining_cells = limits["native_cells"] - cells
        if min(remaining_work, remaining_cells) <= 0:
            raise Stopped("aggregate learn allowance")
        index = len(attempts)
        spec = task_dir / f"learn-{index}.json"
        publish(spec, declaration(task, language, [
            {"input": list(map(int, rows[i])), "output": [int(value)]}
            for i, value in confirmed.items()]))
        try:
            code, report = native.run("loop", "learn", "--spec", spec,
                                      "--max-work", remaining_work,
                                      "--max-cells", remaining_cells,
                                      "--max-tuples", len(rows))
        except Stopped as error:
            attempts.append({"exit": None, "status": "stopped", "reason": str(error)})
            work += remaining_work
            cells += remaining_cells
            raise
        detail = report.get("detail", {})
        if report["status"] == "inconclusive" and "usage" not in detail:
            reason = report.get("reason") or detail.get("reason") or "unaccounted native stop"
            attempts.append({"exit": code, "status": "stopped", "reason": reason})
            work += remaining_work
            cells += remaining_cells
            raise native_stop(reason)
        usage = detail.get("usage", {})
        work += usage.get("work", 0)
        cells += usage.get("cells", 0)
        require(work <= limits["native_work"] and cells <= limits["native_cells"],
                "native aggregate usage exceeds reservation", "trusted-disagreement")
        attempts.append({"exit": code, "status": report["status"], "usage": usage})
        if report["status"] == "inconclusive":
            raise native_stop(detail.get("reason") or "native-inconclusive")
        # A worker refusal means the declaration sits outside the worker's own
        # profile: a language-level refusal, never a disagreement.
        require(report["status"] != "refused", detail.get("reason") or "native refusal",
                "outside-profile")
        return report["status"], detail

    proposal = {"task": task["id"], "native_work": 0, "native_cells": 0,
                "attempts": attempts, "labels": []}

    def record(**extra):
        publish(task_dir / "proposal.json",
                {**proposal, "native_work": work, "native_cells": cells, **extra})

    try:
        for ordinal in task["adapter"]["initial_ordinals"]:
            label(ordinal)
        while True:
            status, detail = invoke()
            if status == "outside-vocabulary":
                record(status="outside-vocabulary")
                return {"task": task["id"]}
            if status == "question":
                ordinal = detail["question"]["ordinal"]
                label(ordinal)
                proposal["labels"].append({"ordinal": ordinal, "input": list(map(int, rows[ordinal])),
                                           "required": table[ordinal]})
                continue
            if status != "determined":
                record(status=f"native-{status}")
                return {"task": task["id"]}
            rep = detail["representatives"][0]
            core = expand(rep["surface"], language, limits["expanded_nodes"],
                          limits["expanded_depth"])
            require(core == rep["core"], "native expansion differs from indexed substitution",
                    "trusted-disagreement")
            # A representative that already contradicts a pinned label is
            # reported to the next question instead of being proposed.
            lowest = next((i for i, (row, required) in enumerate(zip(rows, table))
                           if observe(core, row, output) != ("value", required)), None)
            if lowest is None:
                rank = syntax_rank(language, kinds, rep["surface"])
                record(status="determined", rank=rank, surface=rep["surface"],
                       surface_size=term_size(rep["surface"]))
                return {"task": task["id"], "rank": rank}
            if lowest in confirmed:
                raise Refusal("determined representative contradicts a pinned table label",
                              "trusted-disagreement")
            if len(confirmed) == len(rows):
                raise Refusal("determined representative contradicts the pinned table",
                              "trusted-disagreement")
            label(lowest)
            proposal["labels"].append({"ordinal": lowest, "input": list(map(int, rows[lowest])),
                                       "required": table[lowest]})
    except Stopped as error:
        record(status="stopped", reason=str(error))
        raise
