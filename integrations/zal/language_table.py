"""Derive and check the pinned language table with the executable original.

`python3 -B language_table.py derive --issue I --task T --out TABLE`
`python3 -B language_table.py check  --issue I --task T`

`derive` writes a zal/language-table/1 document: the original's output value
on every issued row, in domain-product order, obtained by `loop evaluate`
with the worker pinned by the issue. `check` verifies the issue and returns
the named table's evidence. Exit 0 on success, 2 on an ordinary refusal and
3 on a trusted disagreement.
"""
import argparse
from pathlib import Path
import sys

from language_offer import claim_argument
from language_verdict.issue import derive_table, load_issue
from language_verdict.wire import Refusal, atomic_bytes, canonical, digest, require


def dispatch(args):
    if args.command == "derive":
        table = derive_table(args.issue, args.task)
        data = canonical(table)
        atomic_bytes(args.out, data)
        return {"status": "derived", "task": args.task, "rows": len(table["values"]),
                "table_sha256": digest(data)}
    evidence = next((e for e in load_issue(args.issue)["tables"] if e["task"] == args.task), None)
    require(evidence is not None, "issue names no such learn task")
    return {"status": "checked", **evidence}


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
        if isinstance(error, Refusal):
            status = error.status
        elif isinstance(error, OSError):
            status = "unavailable"
        else:
            status = "trusted-disagreement"
        result = {"status": status, "reason": str(error)}
        print(canonical(result).decode("ascii"), end="")
        return 3 if status == "trusted-disagreement" else 2
    print(canonical(result).decode("ascii"), end="")
    return 0


if __name__ == "__main__":
    sys.exit(main())
