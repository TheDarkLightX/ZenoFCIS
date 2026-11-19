"""Lower indexed definitions and replay native learn against the immutable original."""
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

from language_credit import audit, credit_receipt, margin, stripped
from language_io import atomic_bytes, decode, publish
from language_selection import digest
from problem_language import (Refusal, Stopped, children, expand, integer, observe,
                              require, rows_for, syntax_rank, terms, term_size)

# Inherited native learn::Limits defaults. The coordinator can only reduce them.
NATIVE_MAX_WORK = 2_000_000
NATIVE_MAX_CELLS = 1_000_000
NATIVE_MAX_ROWS = 4_096

SPELLING = {"add": "+", "sub": "-", "lt": "<", "eq": "==", "and": "&&", "or": "||", "not": "!"}


def native_body(node):
    tag = node[0]
    if tag == "arg":
        return f"p{node[1]}"
    if tag == "Int":
        return node[1]
    kids = [native_body(c) for c in children(node)]
    if tag == "not":
        return f"(!{kids[0]})"
    return f"({kids[0]} {SPELLING[tag]} {kids[1]})"


def declaration(task, language, labels):
    ops = language["operators"]
    return {"schema": "zeno-fcis/loop-learn/2", "inputs": task["ports"], "outputs": [task["output"]],
            "max_size": language["grammar"]["surface_nodes"], "examples": labels,
            "vocabulary": {"constants": [integer(v) for _, v in language["literals"]],
                           "arithmetic": [SPELLING[op] for op in ("add", "sub") if op in ops],
                           "compare": [SPELLING[op] for op in ("lt", "eq") if op in ops],
                           "boolean": [SPELLING[op] for op in ("and", "or", "not") if op in ops]},
            "primitives": [{"name": d["id"], "parameters": [
                {"name": f"p{i}", "kind": kind} for i, kind in enumerate(d["args"])],
                "output": d["result"], "body": native_body(d["body"])}
                for d in language["definitions"]]}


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


def check_declaration(task, language, executable, limits):
    """Exercise the native vocabulary constructor and parse the actual printed bodies.

    The v2 reader constructs the vocabulary and primitives before the first
    positive enumeration debit. A zero-work probe reaches exactly that boundary.
    """
    with TemporaryDirectory() as scratch:
        path = Path(scratch) / "declaration.json"
        publish(path, declaration(task, language, []))
        native = Native(executable, path.parent / "native", limits["deadline"])
        code, report = native.run("loop", "learn", "--spec", path, "--max-work", 0, "--max-cells", 0)
    detail = report.get("detail", {})
    reason = detail.get("reason")
    status = report.get("status")
    if code == 1 and status == "refused":
        raise Refusal(f"native declaration refused: {reason}", "outside-profile")
    if code == 2 and status == "inconclusive" and reason != "learn-work-budget":
        raise Stopped(f"native declaration check: {reason}")
    usage = detail.get("usage", {})
    require((code, status, reason, usage.get("work"), usage.get("cells")) ==
            (2, "inconclusive", "learn-work-budget", 0, 0),
            "unexpected native declaration check", "trusted-disagreement")


def learns(task, language, task_dir, executable, limits, *, credit_literals=None):
    """The one per-task loop debit is carried over every question and replay."""
    task_dir.mkdir()
    original = task_dir / "original.zcve"
    key = task["adapter"]["original"]["sha256"]
    atomic_bytes(original, task["_original"])
    native = Native(executable, task_dir / "native", limits["deadline"])
    lo = limits["native_work"]
    cells = limits["native_cells"]
    result = {"task": task["id"], "original_sha256": key, "native_work": 0,
              "cost": {"labels": 0, "capture": 0, "verifier": 0},
              "native_cells": 0, "feedback": [], "attempts": []}
    rows = rows_for(task["domain"], limits["rows"])
    kinds = [s["kind"] for s in task["domain"]]
    output = task["output"]
    confirmed = {}

    def label(ordinal):
        require(type(ordinal) is int and 0 <= ordinal < len(rows) and ordinal not in confirmed,
                "repeated or outside-domain native question", "trusted-disagreement")
        value = native.label(original, key, rows[ordinal], output["kind"])
        confirmed[ordinal] = value
        result["cost"]["labels"] += 1
        result["feedback"].append({"ordinal": ordinal, "input": rows[ordinal], "required": value})

    def invoke(verify):
        remaining_work = lo - result["native_work"]
        remaining_cells = cells - result["native_cells"]
        if min(remaining_work, remaining_cells) <= 0:
            raise Stopped("aggregate learn allowance")
        index = len(result["attempts"])
        spec = task_dir / f"learn-{index}.json"
        publish(spec, declaration(task, language, [
            {"input": list(map(int, rows[i])), "output": [int(value)]} for i, value in confirmed.items()]))
        flags = ["loop", "learn", "--spec", spec, "--max-work", remaining_work,
                 "--max-cells", remaining_cells, "--max-tuples", limits["rows"]]
        out = task_dir / "qualification"
        if verify:
            flags += ["--original", original, "--out", out]
        def reserve_stop(reason, exit_code=None):
            # Invocation may have completed before delivery. Unknown usage spends its reservation.
            result["native_work"] += remaining_work
            result["native_cells"] += remaining_cells
            result["attempts"].append({
                "exit": exit_code, "status": "stopped", "reason": reason, "usage": None,
                "reserved": {"work": remaining_work, "cells": remaining_cells},
                "native": f"native/{len(native.commands)-1}.stdout",
            })

        try:
            code, report = native.run(*flags)
        except Stopped as error:
            reserve_stop(str(error))
            raise
        detail = report.get("detail", {})
        if report["status"] == "inconclusive" and "usage" not in detail:
            reason = report.get("reason") or detail.get("reason") or "unaccounted native stop"
            reserve_stop(reason, code)
            raise Stopped(reason)
        usage = detail.get("usage", {})
        work = usage.get("work", 0)
        used_cells = usage.get("cells", 0)
        result["native_work"] += work
        result["native_cells"] += used_cells
        require(result["native_work"] <= lo and result["native_cells"] <= cells,
                "native aggregate usage exceeds reservation", "trusted-disagreement")
        result["attempts"].append({"exit": code, "status": report["status"], "usage": usage,
                                   "native": f"native/{len(native.commands)-1}.stdout"})
        if report["status"] == "inconclusive":
            raise Stopped(detail.get("reason") or "native-inconclusive")
        require(report["status"] != "refused", detail.get("reason") or "native refusal",
                "trusted-disagreement")
        return code, report["status"], detail

    def check_empty():
        shells = {}
        for node in terms(language, kinds, limits["roots"]):
            size = term_size(node)
            record = shells.setdefault(size, {"examined": 0, "fits": 0})
            record["examined"] += 1
            # If a native representative is too large, other aliases may still fit.
            term = expand(node, language, limits["expanded_nodes"], limits["expanded_depth"])
            matches = all(observe(term, rows[o], output) == ("value", v)
                          for o, v in confirmed.items())
            record["fits"] += matches
        if any(count["fits"] for count in shells.values()):
            return {**result, "status": "unknown", "reason": "native absence has remaining aliases",
                    "shells": shells}
        return {**result, "status": "certified-empty", "reason": "complete grammar excludes confirmed labels",
                "shells": shells}

    try:
        for ordinal in task["adapter"]["initial_ordinals"]:
            label(ordinal)
        while True:
            _, status, detail = invoke(False)
            if status == "outside-vocabulary":
                return check_empty()
            if status == "question":
                label(detail["question"]["ordinal"])
                continue
            if status != "determined":
                return {**result, "status": "unknown", "reason": f"native-{status}"}
            break
        code, status, detail = invoke(True)
        cost = detail.get("verification_work", {})
        result["cost"]["capture_work_reserved"] = cost.get("capture_work_reserved", 0)
        result["cost"]["capture_cells_reserved"] = cost.get("capture_cells_reserved", 0)
        result["cost"]["verifier"] = detail.get("capture", {}).get("rows", 0)
        result["cost"]["capture"] = cost.get("gate_pairs", cost.get("gate_pairs_reserved", 0))
        if status == "refuted":
            witness = detail["best_check"]
            ordinal = witness["ordinal"]
            require(type(ordinal) is int and 0 <= ordinal < len(rows) and
                    [integer(v) for v in witness["input"]] == list(map(int, rows[ordinal])) and
                    detail["verification"]["reference_sha256"] == key,
                    "counterexample scope disagrees", "trusted-disagreement")
            # The row is issuer-authorized feedback. Replay both observations
            # without exporting the complete captured reference program.
            if ordinal not in confirmed:
                label(ordinal)
            original_value = [str(int(confirmed[ordinal]))]
            rep = detail["representatives"][0]
            core = expand(rep["surface"], language, limits["expanded_nodes"], limits["expanded_depth"])
            require(core == rep["core"], "counterexample expansion differs", "trusted-disagreement")
            tag, observed = observe(core, rows[ordinal], output)
            actual = ({"ok": [str(int(observed))]} if tag == "value" else
                      {"error": {"arithmetic": "Arithmetic", "output-domain": "OutputDomain"}[tag]})
            require(witness["original"] == {"ok": original_value} and witness["candidate"] == actual
                    and witness["original"] != actual, "counterexample replay disagrees",
                    "trusted-disagreement")
            return {**result, "status": "refuted", "surface": rep["surface"],
                    "counterexample": {k: witness[k] for k in ("ordinal", "input", "original", "candidate")}}
        require(code == 0 and status == "qualified" and detail["verification"]["reference_sha256"] == key
                and detail["capture"]["rows"] == len(rows)
                and detail["capture"]["check"]["replay"] == "matched"
                and detail["best_check"]["replay"] == "matched",
                "complete original-bound capture and matched replay required", "trusted-disagreement")
        if digest(original.read_bytes()) != key:
            raise Refusal("original changed during native replay", "different-problem")
        out = task_dir / "qualification"
        comparison = {"original.zcve": detail["best_check"],
                      "capture-reference.zcve": detail["capture"]["check"]}
        for reference, checked in comparison.items():
            bound = out / reference
            receipt = out / f"{reference}.receipt.json"
            candidate = out / "candidate.zcve"
            flags = ["--original", bound, "--candidate", candidate, "--receipt", receipt,
                     "--max-input-tuples", limits["rows"]]
            rc, check = native.run("transform", "check", *flags)
            require(rc == 0 and check.get("status") == "equivalent" and receipt.is_file()
                    and digest(receipt.read_bytes()) == checked["receipt_sha256"],
                    "fresh native check differs from gate receipt", "trusted-disagreement")
            rc, replay = native.run("transform", "replay", *flags)
            require(rc == 0 and replay.get("status") == "replayed", "fresh replay mismatch",
                    "trusted-disagreement")
            result["cost"]["verifier"] += 2 * len(rows)
        bodies = [(d["name"], d["indexed_body"]) for d in detail["primitive_language"]["definitions"]]
        require(bodies == [(d["id"], d["body"]) for d in language["definitions"]],
                "native primitive parse-back disagrees", "trusted-disagreement")
        rep = detail["representatives"][0]
        root = rep["surface"]
        expected = expand(root, language, limits["expanded_nodes"], limits["expanded_depth"])
        require(expected == rep["core"], "native expansion differs from indexed substitution",
                "trusted-disagreement")
        rank = syntax_rank(language, kinds, root)
        if rank > limits["roots"]:
            raise Stopped(f"witness syntax rank {rank} exceeds root allowance {limits['roots']}")
        if "_historical" in task:
            historical = task_dir / "historical.zcve"
            atomic_bytes(historical, task["_historical"])
            historical_key = task["adapter"]["historical"]["sha256"]
            for row in rows:
                target = native.label(historical, historical_key, row, output["kind"], historical=True)
                actual = native.label(out / "candidate.zcve", detail["candidate"]["sha256"], row, output["kind"])
                require(target == actual, "historical evaluator disagrees with candidate", "trusted-disagreement")
            result["historical_rows"] = len(rows)
        result.update(status="found", rank=rank, surface=root, surface_size=term_size(root),
                      expanded=expected, expanded_nodes=term_size(expected),
                      candidate_sha256=detail["candidate"]["sha256"])
        if credit_literals is not None and language["definitions"]:
            audit_labels = {}
            result["cost"]["audit_labels"] = 0
            for i, row in enumerate(rows):
                if i in confirmed:
                    continue
                try:
                    audit_labels[i] = native.label(original, key, row, output["kind"])
                except Stopped as error:
                    result["cost"]["audit_labels_attempted"] = result["cost"]["audit_labels"] + 1
                    result["credit"] = credit_receipt("credit-unknown", str(error), label_stop={
                        "ordinal": i, "native": f"native/{len(native.commands)-1}.stdout",
                    })
                    return result
                result["cost"]["audit_labels"] += 1
            target = [("value", (confirmed | audit_labels)[i]) for i in range(len(rows))]
            require([observe(expected, row, output) for row in rows] == target,
                    "native and expanded finite observations disagree", "trusted-disagreement")
            result["credit"] = audit(language, root, kinds, rows, target, limits["audit_steps"], limits,
                                     issued_literals=credit_literals)
        return result
    except Stopped as error:
        return {**result, "status": "stopped", "reason": str(error)}


def checked_learn(task, language, directory, executable, limits, base=None, *, credit_literals=None):
    row = learns(task, language, directory, executable, limits, credit_literals=credit_literals)
    if row.get("credit", {}).get("status") == "live":
        control = base if base is not None else learns(task, stripped(language),
                     directory.with_name(directory.name + "-stripped"), executable, limits)
        row["credit"]["stripped_receipt"] = control
        if margin(row, control):
            row["credit"]["status"] = "credited"
        else:
            row["credit"].update(status="credit-refused", reason="no-stripped-margin")
    return row
