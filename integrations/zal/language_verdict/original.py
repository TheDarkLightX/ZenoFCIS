"""Verify the issued table against the executable original on its finite inputs."""
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory

from .model import integer
from .wire import Interrupted, Refusal, agree, canonical, decode, digest, require


# Wire format of loop_doors_command.rs::meaning_key. Each successful single
# output has the zero success tag followed by a big-endian signed i128.
MEANING = "zeno-fcis/loop-meaning/1"
MEANING_BLOCK = 1 << 16  # Native MEANING_BLOCK; flush after the first whole row reaching it.


def table_key(inputs, outputs, values):
    header = {"profile": MEANING, "inputs": inputs, "outputs": outputs}
    data = bytearray(canonical(header).rstrip(b"\n"))
    block = bytearray()
    for value in values:
        block.append(0)
        block.extend(value.to_bytes(16, "big", signed=True))
        if len(block) >= MEANING_BLOCK:
            data.extend(digest(block).encode("ascii"))
            block.clear()
    data.extend(digest(block).encode("ascii"))
    data.extend(len(values).to_bytes(8, "big"))
    return digest(data)


def issued_inputs(task, program):
    """Keep native sorts at every port; narrower integer rows keep their issued order."""
    inputs = program["inputs"]
    outputs = program["outputs"]
    require([p["kind"] for p in inputs] == [d["kind"] for d in task["domain"]]
            and len(outputs) == 1 and outputs[0]["kind"] == task["output"]["kind"],
            "issued sorts differ from the original ABI", "different-problem")
    for port, domain in zip(inputs, task["domain"]):
        if domain["kind"] == "Int":
            require(int(port["min"]) <= domain["min"] <= domain["max"] <= int(port["max"]),
                    "issued input outside original ABI", "different-problem")
    return [d if d["kind"] == "Bool" else {**d, "min": str(d["min"]), "max": str(d["max"])}
            for d in task["domain"]]


def verify_table(task, original, run):
    """Use the worker's complete-domain key when its ABI matches the issued domain."""
    code, report = run("meaning", "--original", original, "--candidate", original)
    detail = report.get("detail", {})
    agree(code == 0 and report.get("status") == "keyed" and detail.get("profile") == MEANING
          and detail["program"]["sha256"] == task["adapter"]["original"]["sha256"],
          "original meaning unavailable")
    program = detail["program"]["program"]
    inputs = issued_inputs(task, program)
    outputs = program["outputs"]
    if program["inputs"] != inputs:
        return None
    agree(detail["tuples"] == str(len(task["_rows"]))
          and detail["original_key"] == table_key(inputs, outputs, task["_table"]),
          "pinned table differs from the executable original")
    return {"method": MEANING, "original_key": detail["original_key"]}


def evaluate_rows(task, original, run):
    values = []
    for row in task["_rows"]:
        code, report = run("evaluate", "--original", original, "--original-values",
                           "--input=" + ",".join(str(int(v)) for v in row))
        detail = report.get("detail", {})
        agree(code == 0 and report.get("status") == "evaluated"
              and detail.get("original_sha256") == task["adapter"]["original"]["sha256"]
              and type(detail.get("values")) is list and len(detail["values"]) == 1,
              "native original label refused")
        value = integer(detail["values"][0])
        if task["output"]["kind"] == "Bool":
            agree(value in (0, 1), "invalid native Bool label")
            value = bool(value)
        values.append(value)
    return values


def evaluate_originals(context, tasks, *, compare):
    require(context["tool"] is not None, "issue pins no worker", "unissued")
    worker_hash = context["issue"]["tools"][0]["sha256"]
    evidence = []
    with TemporaryDirectory() as scratch:
        worker = Path(scratch) / "worker"
        shutil.copyfile(context["tool"], worker)
        agree(digest(worker.read_bytes()) == worker_hash, "worker snapshot differs")
        worker.chmod(0o500)
        original = Path(scratch) / "original.zcve"

        def run(command, *args):
            context["calls"].charge()
            try:
                reply = subprocess.run([worker, "loop", command, *args], capture_output=True,
                                       timeout=context["deadline"].remaining())
            except subprocess.TimeoutExpired as exc:
                raise Interrupted("original evaluation watchdog expired") from exc
            if reply.returncode < 0:
                raise Interrupted(f"original worker interrupted by signal {-reply.returncode}")
            report = decode(reply.stdout)
            if report.get("status") == "inconclusive":
                raise Interrupted("original evaluation incomplete")
            return reply.returncode, report

        for task in tasks:
            adapter = task["adapter"]
            pins = {"task": task["id"], "rows": len(task["_rows"]),
                    "original_sha256": adapter["original"]["sha256"],
                    "table_sha256": adapter["table"]["sha256"], "worker_sha256": worker_hash}
            original.write_bytes(task["_original"])
            try:
                verified = verify_table(task, original, run) if compare else None
                if not compare:
                    code, program = run("print", "--program", original)
                    agree(code == 0 and "inputs" in program and "outputs" in program,
                          "native original ABI unavailable")
                    issued_inputs(task, program)
                if verified is None:
                    values = evaluate_rows(task, original, run)
                    if compare:
                        agree(canonical(task["_table"]) == canonical(values),
                              "pinned table differs from the executable original")
                    task["_table"] = values
                    verified = {"method": "loop evaluate", "values_sha256": digest(canonical(values))}
            except Refusal as error:
                error.table_check = pins
                raise
            evidence.append({**pins, **verified})
    return evidence
