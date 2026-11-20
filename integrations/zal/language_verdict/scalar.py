"""Construct a scalar verdict from an issued term and its executable original."""
from pathlib import Path
from tempfile import TemporaryDirectory

from language_io import Native, Reader, decode
from language_selection import canonical, digest
from problem_language import require, rows_for
from .common import agree, artifact


def program_matches(core, program, index, memo=None):
    """Read a bounded core against the native DAG without unfolding shared nodes."""
    if memo is None:
        memo = {}
    key = (id(core), index)
    if key in memo:
        return memo[key]
    node = program["nodes"][index]
    tag = core[0]
    if tag == "port":
        return type(core[1]) is int and node == ["Input", core[1]]
    if tag == "Int":
        return node == core
    if tag == "or":
        if node[0] != "Select" or node[1] != node[2]:
            return False
        indices = node[2:]
    else:
        if tag == "sub" and core[1] == ["Int", "0"] and core[2][0] == "Int":
            return node == ["Int", str(-int(core[2][1]))]
        if node[0] != tag.title():
            return False
        indices = node[1:]
    def matches(order):
        return len(indices) == len(core)-1 and all(
            program_matches(c, program, i, memo) for c, i in zip(core[1:], order))
    # Native lower::Pool::add interns these three operators modulo argument order.
    memo[key] = matches(indices) or (tag in ("add", "eq", "and") and matches(reversed(indices)))
    return memo[key]


def native_domain(domain):
    if domain["kind"] == "Int":
        return {"kind": "Int", "min": str(domain["min"]), "max": str(domain["max"])}
    return {"kind": "Bool"}


def scalar_check(owner, task, model, limits, executable, directory, row):
    from .grammar import IssuedGrammar, expanded, nodes, observation
    from language_offer import reason
    status = row["status"]
    if status == "found":
        require(row.get("surface") is not None, "missing qualified surface witness", "open")
    reader = Reader(owner.parent)
    _, original_bytes = reader.get(owner, task["adapter"]["original"], raw=True)
    original_key = digest(original_bytes)
    if "original_sha256" in row:
        agree(row["original_sha256"] == original_key, "scalar original differs from issue")
    kinds = [d["kind"] for d in task["domain"]]
    rows = rows_for(task["domain"], limits["rows"])
    output = task["output"]
    grammar = IssuedGrammar(model, kinds)
    with TemporaryDirectory() as scratch:
        original = Path(scratch) / "original.zcve"
        original.write_bytes(original_bytes)
        native = Native(executable, Path(scratch) / "native", limits["deadline"])
        def label(n):
            return native.label(original, original_key, rows[n], output["kind"])
        labels = {}
        for feedback in row.get("feedback", []):
            n = feedback["ordinal"]
            agree(type(n) is int and 0 <= n < len(rows) and n not in labels, "scalar feedback ordinal differs")
            value = label(n)
            agree(canonical([rows[n], value]) == canonical([feedback["input"], feedback["required"]]),
                  "scalar feedback differs from original")
            labels[n] = {"ordinal": n, "input": list(rows[n]), "required": value}
        answer = {"task": task["id"], "original_sha256": original_key, "feedback": list(labels.values())}
        if status in ("certified-empty", "not-offered"):
            return dict(answer, status="not-offered", reason=reason("certified-empty"))
        if status not in ("found", "refuted"):
            return dict(answer, status="unknown", reason="no checked scalar witness")
        if status == "refuted":
            witness = row["counterexample"]
            n = witness["ordinal"]
            agree(type(n) is int and 0 <= n < len(rows), "counterexample ordinal differs")
            root = row.get("surface")
            if root is None:
                import re
                for attempt in reversed(row.get("attempts", [])):
                    if attempt.get("status") == "refuted":
                        candidate_path = attempt.get("native", "")
                        agree(re.fullmatch(r"native/[0-9]+\.stdout", candidate_path) is not None,
                              "historical representative path differs")
                        root = decode(artifact(directory / candidate_path))["detail"]["representatives"][0]["surface"]
                        break
            require(root is not None, "missing refuted surface witness", "open")
            root = grammar.read_term(root)
            agree(root is not None, "refuted surface outside issued grammar")
            core = expanded(root, model, limits)
            tag, actual = observation(core, rows[n], output)
            result = ({"ok": [str(int(actual))]} if tag == "value" else
                      {"error": {"arithmetic": "Arithmetic", "output-domain": "OutputDomain"}[tag]})
            target = {"ok": [str(int(label(n)))]}
            counterexample = {"ordinal": n, "input": list(map(str, map(int, rows[n]))),
                              "original": target, "candidate": result}
            agree(target != result and canonical(counterexample) == canonical(witness), "scalar counterexample differs")
            return dict(answer, status="refuted", surface=root, counterexample=counterexample)
        rank = row["rank"]
        root = grammar.term(rank)
        agree(canonical(root) == canonical(row["surface"]), "scalar rank differs from issued grammar")
        core = expanded(root, model, limits)
        size, expanded_size = nodes(root), nodes(core)
        reported = [row.get("surface_size", size), row.get("expanded_nodes", expanded_size), row["expanded"]]
        agree(rank <= limits["roots"] and canonical(reported) == canonical([size, expanded_size, core]),
              "scalar witness differs from issued grammar")

        out = directory / "qualification"
        candidate_bytes = artifact(out / "candidate.zcve")
        agree(digest(candidate_bytes) == row["candidate_sha256"], "scalar candidate digest differs")
        candidate = Path(scratch) / "candidate.zcve"
        candidate.write_bytes(candidate_bytes)
        receipt = out / "original.zcve.receipt.json"
        recorded = artifact(receipt)
        fresh = Path(scratch) / "equivalence.json"
        rc, equality = native.run("transform", "check", "--original", original, "--candidate", candidate,
                                  "--receipt", fresh, "--max-input-tuples", limits["rows"])
        agree((rc, equality.get("status")) == (0, "equivalent") and fresh.read_bytes() == recorded,
              "scalar original or equivalence receipt differs")
        rc, report = native.run("transform", "replay", "--original", original, "--candidate", candidate,
                                "--receipt", fresh, "--max-input-tuples", limits["rows"])
        agree((rc, report.get("status")) == (0, "replayed"), "scalar original replay differs")
        rc, program = native.run("loop", "print", "--program", candidate)
        agree(rc == 0 and program["inputs"] == list(map(native_domain, task["domain"])) and
              program["outputs"] == [native_domain(output)] and len(program["roots"]) == 1 and program_matches(core, program, program["roots"][0]),
              "scalar program differs from submitted syntax")
        if "historical" in task["adapter"]:
            pin = task["adapter"]["historical"]
            _, raw = reader.get(owner, pin, raw=True)
            historical = Path(scratch) / "historical.zcve"
            historical.write_bytes(raw)
            agree(all(native.label(historical, pin["sha256"], args, output["kind"], historical=True) ==
                      observation(core, args, output)[1] for args in rows), "historical reading differs")
            answer["historical_rows"] = len(rows)
        return dict(answer, status="found", rank=rank, surface=root, surface_size=size,
                    expanded=core, expanded_nodes=expanded_size, candidate_sha256=digest(candidate_bytes))
