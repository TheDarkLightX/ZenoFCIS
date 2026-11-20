"""Archived PLG exclusion and award computations. No release command calls these."""
from pathlib import Path
from language_io import Native, publish
from language_selection import canonical
from problem_language import Stopped, require, chart, expand, observe, rows_for, syntax_rank, terms, term_size
from language_verdict.common import agree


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


def _experimental_award(row, model, root, kinds, rows, core, output, limits, credit_literals,
                        executable, scratch, task, original, measured):
    from language_credit import _experimental_audit as audit, margin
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


def _experimental_empty(language, kinds, limits, rows, output, confirmed, result):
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


def matches_surface(term, core, bodies, actuals=()):
    """Read a reported call against a bounded core without emitting another tree."""
    tag = term[0]
    if tag == "call":
        return matches_surface(bodies[term[1]], core, bodies, term[2:])
    if tag == "arg":
        # A definition has indexed formals and no calls to other words.
        return matches_surface(actuals[term[1]], core, bodies)
    if tag == "port":
        return (len(term) == len(core) == 2 and core[0] == "port" and
                type(term[1]) is int and type(core[1]) is int and term[1] == core[1])
    if tag == "Int":
        return term == core
    return (tag == core[0] and len(term) == len(core)
            and all(matches_surface(child, other, bodies, actuals)
                    for child, other in zip(term[1:], core[1:])))


def _audit_search_evidence(result, task, language, root, kinds, rows, expected, output, confirmed,
                          native, original, key, limits, credit_literals):
    from language_credit import _experimental_audit as audit, credit_receipt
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


def _compare_stripped(task, language, directory, executable, limits, base=None, *, credit_literals=None):
    from language_learn import learns
    from language_credit import stripped, margin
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
