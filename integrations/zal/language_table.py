"""Derive and check the pinned language table with the executable original.

`python3 -B language_table.py derive --issue I --task T --out TABLE`
`python3 -B language_table.py check  --issue I --task T`

`derive` writes a zal/language-table/1 document: the original's output value
on every issued row, in domain-product order, obtained by `loop evaluate`
with the worker pinned by the issue. `check` re-derives every row and
compares it with the table the task pins. Exit 0 when they agree, 2 on any
refusal or disagreement, 3 on an internal disagreement.
"""
import argparse
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

from language_io import Native, atomic_bytes
from language_offer import claim_argument
from language_verdict.issue import TABLE_SCHEMA, load_issue
from language_verdict.wire import Refusal, canonical, decode, digest, require


def table_labels(context, task, directory):
    """Ask the pinned worker for the original's value on each issued row."""
    require(context["tool"] is not None, "issue pins no worker", "unissued")
    native = Native(context["tool"], Path(directory), context["limits"]["deadline"])
    original = Path(directory) / "original.zcve"
    atomic_bytes(original, task["_original"])
    key = task["adapter"]["original"]["sha256"]
    return [native.label(original, key, row, task["output"]["kind"])
            for row in task["_rows"]]


def table_doc(task, values):
    return {"schema": TABLE_SCHEMA, "task": task["id"],
            "original_sha256": task["adapter"]["original"]["sha256"], "values": values}


def dispatch(args):
    context = load_issue(args.issue, tables=(args.command == "check"))
    task = next((t for t in context["tasks"] if t["id"] == args.task
                 and t["adapter"]["kind"] == "learn"), None)
    require(task is not None, "issue names no such learn task", "malformed")
    with TemporaryDirectory() as scratch:
        values = table_labels(context, task, scratch)
    if args.command == "derive":
        atomic_bytes(args.out, canonical(table_doc(task, values)))
        return {"status": "derived", "task": task["id"], "rows": len(values),
                "table_sha256": digest(canonical(table_doc(task, values)))}
    require(task["_table"] == values, "pinned table differs from the executable original",
            "trusted-disagreement")
    return {"status": "checked", "task": task["id"], "rows": len(values)}


def parser():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="command", required=True)
    for name in ("derive", "check"):
        q = sub.add_parser(name)
        claim_argument(q)
        q.add_argument("--issue", type=Path, required=True)
        q.add_argument("--task", required=True)
        if name == "derive":
            q.add_argument("--out", type=Path, required=True)
    return p


def main():
    try:
        result = dispatch(parser().parse_args())
    except Exception as error:
        status = error.status if isinstance(error, Refusal) else "trusted-disagreement"
        result = {"status": status, "reason": str(error)}
        print(canonical(result).decode("ascii"), end="")
        return 3 if status == "trusted-disagreement" else 2
    print(canonical(result).decode("ascii"), end="")
    return 0


if __name__ == "__main__":
    sys.exit(main())
