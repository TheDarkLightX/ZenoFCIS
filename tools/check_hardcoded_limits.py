#!/usr/bin/env python3
"""Fail closed on new inline numeric bounds in the machine-code tools.

The reviewed inventory binds each retained expression to its classification
and reason. Operational costs belong in machine_code/costs.py. Updating this
inventory is a reviewable source change; this command never refreshes it.
"""
from __future__ import annotations

import argparse
import ast
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
INVENTORY = "tools/machine_code_limits.json"


def expressions(path):
    tree = ast.parse(path.read_text())
    rows = []
    for node in ast.walk(tree):
        value = node if isinstance(node, ast.Compare) else None
        if isinstance(node, ast.Assign) and any(isinstance(n, ast.Name) and n.id.isupper() for n in node.targets):
            value = node
        if isinstance(node, ast.Call) and any(k.arg and (k.arg.startswith("max_") or any(part in k.arg for part in ("timeout", "limit", "deadline", "budget")))
                                             and any(isinstance(n, ast.Constant) and type(n.value) in (int, float) for n in ast.walk(k.value))
                                             for k in node.keywords):
            value = node
        # A command-line default is a limit too when it is a number: name it in costs.py like the API's default.
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "add_argument" \
                and any(k.arg == "default" and any(isinstance(n, ast.Constant) and type(n.value) in (int, float)
                                                   for n in ast.walk(k.value)) for k in node.keywords):
            value = node
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            for default in [*node.args.defaults, *[n for n in node.args.kw_defaults if n is not None]]:
                if any(isinstance(n, ast.Constant) and type(n.value) in (int, float) and abs(n.value) > 1
                       for n in ast.walk(default)):
                    expression = node.name + " default " + ast.unparse(default)
                    key = hashlib.sha256(expression.encode()).hexdigest()
                    rows.append((key, expression, node.lineno))
        if value is None:
            continue
        numbers = [n.value for n in ast.walk(value)
                   if isinstance(n, ast.Constant) and type(n.value) in (int, float) and abs(n.value) > 1]
        if numbers:
            expression = ast.unparse(value)
            key = hashlib.sha256(expression.encode()).hexdigest()
            rows.append((key, expression, node.lineno))
    return rows


def check(root):
    inventory = json.loads((root / INVENTORY).read_text())
    failures = []
    for path in sorted((root / "tools/machine_code").glob("*.py")):
        relative = path.relative_to(root).as_posix()
        known = inventory.get(relative, {})
        for key, expression, line in expressions(path):
            entry = known.get(key)
            if not entry or entry.get("expression") != expression or not entry.get("reason"):
                failures.append(f"{relative}:{line}: unclassified numeric bound: {expression}")
        tree = ast.parse(path.read_text())
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                for default in [*node.args.defaults, *[n for n in node.args.kw_defaults if n is not None]]:
                    if any(isinstance(n, ast.Name) and n.id in ("BOUNDED", "BOUNDED_LIMITS", "V4")
                           for n in ast.walk(default)):
                        failures.append(f"{relative}:{node.lineno}: {node.name} silently selects a profile")
    return failures


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT)
    args = parser.parse_args()
    failures = check(args.root)
    for failure in failures:
        print(failure)
    if not failures:
        print("machine-code numeric bounds: classified; no profile defaults")
    return bool(failures)


if __name__ == "__main__":
    raise SystemExit(main())
