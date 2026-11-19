"""Check scalar witnesses and experimental margins on the original executable."""
from pathlib import Path
from tempfile import TemporaryDirectory

from language_io import Native, Reader, decode, publish
from language_selection import canonical, digest
from problem_language import Refusal, Stopped, chart, expand, observe, require, rows_for, syntax_rank, term_size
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


def scalar_shells(model, kinds, limits, output, labels):
    count, shell = chart(model, kinds)
    grammar = model["grammar"]
    examined = 0
    shells = {}
    for n in range(1, grammar["surface_nodes"] + 1):
        size = count(grammar["start"], n)
        examined += size
        if examined > limits["roots"]:
            raise Stopped("scalar absence exceeds issued roots")
        if size:
            nodes = shell(grammar["start"], n)
            agree(len(nodes) == size, "scalar grammar shell incomplete")
            fits = 0
            for node in nodes:
                core = expand(node, model, limits["expanded_nodes"], limits["expanded_depth"])
                fits += all(observe(core, args, output) == ("value", label) for args, label in labels)
            shells[str(n)] = {"examined": size, "fits": fits}
    return shells


def native_domain(domain):
    if domain["kind"] == "Int":
        return {"kind": "Int", "min": str(domain["min"]), "max": str(domain["max"])}
    return {"kind": "Bool"}


def measured_margin_row(task, model, limits, native, original, claimed):
    """Repeat issued native questions and counter debits without the search adapter."""
    from problem_language import declaration
    inputs = rows_for(task["domain"], limits["rows"])
    kinds = [domain["kind"] for domain in task["domain"]]
    seen = {}
    original_key = task["adapter"]["original"]["sha256"]

    def label(n):
        agree(type(n) is int and 0 <= n < len(inputs) and n not in seen, "margin label schedule differs")
        seen[n] = native.label(original, original_key, inputs[n], task["output"]["kind"])

    for n in task["adapter"]["initial_ordinals"]:
        label(n)
    work = cells = 0
    detail = {}
    verify = False
    costs = {"capture": 0, "verifier": 0}
    while True:
        available = limits["native_work"] - work, limits["native_cells"] - cells
        if min(available) <= 0:
            status = "stopped"
            break
        spec = native.directory / "issued.json"
        publish(spec, declaration(task, model, [{"input": list(map(int, inputs[n])), "output": [int(v)]}
                                              for n, v in seen.items()]))
        args = ["loop", "learn", "--spec", spec, "--max-work", available[0], "--max-cells", available[1],
                "--max-tuples", limits["rows"]]
        if verify:
            args += ["--original", original, "--out", native.directory/"qualified"]
        code, report = native.run(*args)
        detail = report["detail"]
        usage = detail.get("usage")
        if usage is None:
            raise Stopped("independent margin search has no native usage")
        agree(0 <= usage["work"] <= available[0] and 0 <= usage["cells"] <= available[1],
              "independent native usage exceeds issued reservation")
        work += usage["work"]
        cells += usage["cells"]
        status = report["status"]
        if status == "question" and not verify:
            label(detail["question"]["ordinal"])
        elif status == "determined" and not verify:
            verify = True
        else:
            break
    if status == "refuted" and detail["best_check"]["ordinal"] not in seen:
        label(detail["best_check"]["ordinal"])
    costs["labels"] = len(seen)
    if verify:
        cost = detail.get("verification_work", {})
        costs["capture"] = cost.get("gate_pairs", cost.get("gate_pairs_reserved", 0))
        costs["verifier"] = detail.get("capture", {}).get("rows", 0)
    if status == "qualified":
        agree(code == 0 and detail["verification"]["reference_sha256"] == original_key, "margin original differs")
        root = detail["representatives"][0]["surface"]
        rank = syntax_rank(model, kinds, root)
        status = "found" if rank <= limits["roots"] else "stopped"
        # The search adapter runs equivalence and replay against both the
        # original and the capture. Count the rows in those four checks.
        costs["verifier"] += len(inputs) * len(("original", "capture")) * len(("check", "replay"))
        if status == "found":
            agree(detail["candidate"]["sha256"] == claimed.get("candidate_sha256"), "margin candidate differs")
    elif status == "outside-vocabulary":
        labels = [(inputs[n], v) for n, v in seen.items()]
        try:
            shells = scalar_shells(model, kinds, limits, task["output"], labels)
            status = "unknown" if any(s["fits"] for s in shells.values()) else "certified-empty"
        except Stopped:
            status = "stopped"
    elif status == "inconclusive":
        status = "stopped"
    agree(status == claimed["status"] and work == claimed["native_work"] and cells == claimed["native_cells"]
          and all(costs[k] == claimed["cost"][k] for k in costs), "scalar margin measurement differs")
    return {"status": status, "native_work": work, "cost": costs}


def scalar_check(owner, task, model, limits, executable, directory, row, credit_literals, *, comparison=False):
    from language_credit import audit, margin
    status = row["status"]
    if status == "found":
        require(row.get("surface") is not None, "missing qualified surface witness", "open")
    if status not in ("found", "certified-empty", "refuted"):
        agree("credit" not in row, "credit requires a qualifying scalar witness")
        if not comparison:
            return
    reader = Reader(owner.parent)
    _, original_bytes = reader.get(owner, task["adapter"]["original"], raw=True)
    original_key = task["adapter"]["original"]["sha256"]
    agree(row.get("original_sha256") == original_key, "scalar original differs from issue")
    kinds = [d["kind"] for d in task["domain"]]
    rows = rows_for(task["domain"], limits["rows"])
    output = task["output"]
    with TemporaryDirectory() as scratch:
        original = Path(scratch) / "original.zcve"
        original.write_bytes(original_bytes)
        native = Native(executable, Path(scratch) / "native", limits["deadline"])
        measured = None
        if comparison:
            meter = Native(executable, Path(scratch) / "candidate-meter", limits["deadline"])
            measured = measured_margin_row(task, model, limits, meter, original, row)
            if status not in ("found", "certified-empty", "refuted"):
                return
        def label(n):
            return native.label(original, original_key, rows[n], output["kind"])
        if status == "certified-empty":
            labels = []
            for feedback in row["feedback"]:
                n = feedback["ordinal"]
                agree(type(n) is int and 0 <= n < len(rows), "scalar label ordinal differs")
                value = label(n)
                agree(canonical([rows[n], value]) == canonical([feedback["input"], feedback["required"]]),
                      "scalar absence label differs from original")
                labels.append((rows[n], value))
            try:
                shells = scalar_shells(model, kinds, limits, output, labels)
            except Stopped as error:
                raise Refusal("scalar absence exceeds issued allocation", "trusted-disagreement") from error
            agree(all(s["fits"] == 0 for s in shells.values()) and canonical(shells) == canonical({str(k): v for k,v in row["shells"].items()}),
                  "scalar absence shell counts differ")
            return
        if status == "refuted":
            witness = row["counterexample"]
            n = witness["ordinal"]
            agree(type(n) is int and 0 <= n < len(rows), "counterexample ordinal differs")
            root = row.get("surface")
            if root is None:
                # An old receipt can supply a proposed term. The original and
                # strict indexed semantics below independently check the counterexample.
                for attempt in reversed(row.get("attempts", [])):
                    if attempt.get("status") == "refuted":
                        import re
                        candidate_path = attempt.get("native", "")
                        agree(re.fullmatch(r"native/[0-9]+\.stdout", candidate_path) is not None,
                              "historical representative path differs")
                        report = decode(artifact(directory / candidate_path))
                        root = report["detail"]["representatives"][0]["surface"]
                        break
            require(root is not None, "missing refuted surface witness", "open")
            syntax_rank(model, kinds, root)
            core = expand(root, model, limits["expanded_nodes"], limits["expanded_depth"])
            tag, actual = observe(core, rows[n], output)
            result = ({"ok": [str(int(actual))]} if tag == "value" else
                      {"error": {"arithmetic": "Arithmetic", "output-domain": "OutputDomain"}[tag]})
            target = {"ok": [str(int(label(n)))]}
            agree(target != result and witness["original"] == target and witness["candidate"] == result and
                  witness["input"] == list(map(str, map(int, rows[n]))), "scalar counterexample differs")
            return

        for feedback in row.get("feedback", []):
            ordinal = feedback["ordinal"]
            agree(type(ordinal) is int and 0 <= ordinal < len(rows) and
                  canonical([rows[ordinal], label(ordinal)]) == canonical([feedback["input"], feedback["required"]]),
                  "scalar feedback differs from original")
        root = row["surface"]
        rank = syntax_rank(model, kinds, root)
        core = expand(root, model, limits["expanded_nodes"], limits["expanded_depth"])
        size, expanded_size = term_size(root), term_size(core)
        reported = [row["rank"], row.get("surface_size", size), row.get("expanded_nodes", expanded_size), row["expanded"]]
        agree(0 < rank <= limits["roots"] and canonical(reported) == canonical([rank, size, expanded_size, core]),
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
                      observe(core, args, output)[1] for args in rows), "historical reading differs")
        claim = row.get("credit")
        if credit_literals is None or not model["definitions"]:
            agree(claim is None, "credit is outside issued policy")
            return
        require(claim is not None, "missing issued scalar audit", "open")
        if claim["status"] == "credit-unknown" and "label_stop" in claim:
            return  # An exhausted observation grants no credit.
        target = [observe(core, args, output) for args in rows]
        expected = audit(model, root, kinds, rows, target, limits["audit_steps"], limits,
                         issued_literals=credit_literals)
        if expected["status"] == "live":
            control = claim.get("stripped_receipt")
            require(control is not None, "missing stripped control", "open")
            from language_credit import stripped
            def measure(language, subdir, claimed):
                meter = Native(executable, Path(scratch) / subdir, limits["deadline"])
                return measured_margin_row(task, language, limits, meter, original, claimed)
            fresh = measured or measure(model, "candidate-search", row)
            base = measure(stripped(model), "base-search", control)
            expected["stripped_receipt"] = control
            if margin(fresh, base):
                expected["status"] = "credited"
            else:
                expected.update(status="credit-refused", reason="no-stripped-margin")
        agree(canonical(claim) == canonical(expected), "scalar credit differs from issued audit")
