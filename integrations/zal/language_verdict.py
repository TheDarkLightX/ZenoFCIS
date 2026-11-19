"""Issuer-side checks. Adapter files are proposed witnesses, never the specification."""
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory

from itertools import product

import ladder
import shift_joint
import shift_family
import shift_search
from language_io import Reader, decode, publish
from language_joint import matches_binding, matches_surface, matches_card, replay_card, joint_view
from language_learn import Native
from language_selection import canonical, digest
from problem_language import (Refusal, Stopped, chart, expand, observe, require, rows_for,
                              syntax_rank, term_size)


def agree(condition, reason):
    require(condition, reason, "trusted-disagreement")


def artifact(path):
    require(path.is_file(), f"missing candidate evidence: {path.name}", "open")
    return path.read_bytes()


def check_task(owner, issued, language_bytes, context, directory, candidate):
    """Use a new decoding of the bound task and language for each judgment."""
    task, language = decode(issued), decode(language_bytes)
    if task["adapter"]["kind"] == "joint":
        return judge_joint(owner, task, language, directory, candidate)
    agree(candidate["task"] == task["id"], "candidate belongs to another task")
    literals = context["profile"]["literals"] if context["credit_enabled"] else None
    scalar_check(owner, task, language, context["limits"], context["tool"], directory, candidate, literals)
    return candidate


def menu_check(owner, task, language, directory):
    adapter = task["adapter"]
    reader = Reader(owner.parent)
    origin, template = reader.get(owner, adapter["request_template"])
    _, holes = reader.get(owner, adapter["hole_ports"])
    request = decode(artifact(directory / "language-request.json"))
    lowerings = decode(artifact(directory / "lowering.json"))
    issued_holes = holes["holes"]
    decoder = request["decoder"]
    kinds = [p["domain"]["kind"] for p in task["ports"]]
    expected = deepcopy(template)
    # Earlier archives staged inputs beside the request. Either layout must
    # bind the same bytes in every role, including the replay-only bindings.
    prefix = Path("inputs") if request["base"]["path"] == "inputs/" + template["base"]["path"] else Path()
    expected["base"]["path"] = str(prefix / template["base"]["path"])
    expected["values"] = {role: str(prefix / name) for role, name in template["values"].items()}
    expected["decoder"]["menus"] = decoder["menus"]
    agree(canonical(request) == canonical(expected), "joint request differs from issued roles or test")
    for pin in adapter["dependencies"]:
        _, raw = reader.get(origin, pin, raw=True)
        agree(artifact(directory / prefix / pin["path"]) == raw, "joint dependency differs from issue")
    agree(lowerings["schema"] == "zal/language-lowering/1" and
          issued_holes.keys() == decoder["menus"].keys() == lowerings["menus"].keys(),
          "joint menu differs from issued holes")
    lowerings = lowerings["menus"]
    grammar = language["grammar"]
    count, _ = chart(language, kinds)
    total = sum(count(grammar["start"], n) for n in range(1, grammar["surface_nodes"] + 1))
    bodies = {d["id"]: d["body"] for d in language["definitions"]}
    choices = {}
    for hole, issued in issued_holes.items():
        menu = decoder["menus"][hole]
        mapping = lowerings[hole]
        require(len(menu) == len(mapping) == total, f"joint menu length differs at hole {hole}", "trusted-disagreement")
        choices[hole] = {}
        for rank, (row, entry) in enumerate(zip(mapping, menu), 1):
            label = f"term-{rank}-{digest(canonical(entry['expression']))}"
            require(type(row["rank"]) is int and rank == row["rank"] == syntax_rank(language, kinds, row["surface"])
                    and entry["text"] == label
                    and matches_surface(row["surface"], row["core"], bodies),
                    f"joint syntax differs at hole {hole}, rank {rank}", "trusted-disagreement")
            choices[hole][label] = entry["expression"]
            require(matches_binding(row["core"], entry["expression"], issued),
                    f"joint port binding differs at hole {hole}, rank {row['rank']}", "trusted-disagreement")
    return request, choices, origin, template


def check_cards(request, choices, row, directory, origin, template):
    """Check the actual whole card and each binding with the family judge."""
    admitted = shift_joint.admit(directory / "language-request.json")
    recorded = Path(row["plan"]["request"]["path"]).parent
    for replay in row["replays"]:
        relative, card = replay_card(replay, recorded, directory)
        design = replay["design"]
        selected = design["choices"]
        agree(selected.keys() == choices.keys() and all(label in choices[h] for h, label in selected.items()),
              "replayed card names an unissued choice")
        decoder = request["decoder"]
        agree(card["decoder"]["interface"] == decoder["interface"] and
              matches_card(decoder["skeleton"], card["decoder"]["program"]["expression"],
                           {h: choices[h][label] for h, label in selected.items()}),
              "replayed card decoder differs from selected syntax")
        tables = []
        for axis in admitted["axes"]:
            table = design["tables"][axis["from"]]
            agree(set(table) == {str(k) for k in axis["keys"]} and
                  all(type(v) is int and v in axis["image"] for v in table.values()), "unissued encoder table")
            tables.append([table[str(k)] for k in axis["keys"]])
        expected = decode(admitted["base_raw"])
        expected.update(id=card["id"], encoder=shift_joint.encoder_with(admitted, tables),
                        decoder={"interface": decoder["interface"], "program": {
                            "schema": shift_joint.program.PROFILE, "expression": card["decoder"]["program"]["expression"]}})
        for role in ("source", "target"):
            local = Path(request["base"]["path"]).parent / expected[role]["path"]
            expected[role]["path"] = str(recorded / local)
        agree(canonical(expected) == canonical(card), "whole card differs from issued base or encoder")
        with TemporaryDirectory() as temp:
            # The replay judge opens the issuer endpoints and ordered role files.
            issuer_base = origin.parent / template["base"]["path"]
            for role in ("source", "target"):
                card[role]["path"] = str(issuer_base.parent / decode(admitted["base_raw"])[role]["path"])
            candidate = Path(temp) / relative.name
            publish(candidate, card)
            direct = shift_family.check_path(candidate, development=origin.parent / template["values"]["development"],
                held_out=origin.parent / template["values"]["replay_held_out"], budget_work=admitted["replay_budget_work"],
                machine_row_allowance=admitted["machine_row_allowance"], out=Path(temp) / "check",
                witness_mode="first-k", witnesses=shift_search.REPLAY_WITNESSES)
        checked = {shift_joint.canonical(i["bindings"]): (i["verdict"], i["work"])
                   for i in direct["development"] + direct["held_out"]}
        reported = {k: (v["verdict"], v["work"]) for k, v in replay["bindings"].items()}
        agree(canonical(checked) == canonical(reported) and replay["status"] == direct["status"] and
              (not replay["agrees"] or all(i["verdict"] == "Found" and i["coverage"]["completed"]
                                          for i in direct["development"] + direct["held_out"])),
              "whole-card replay differs at issued bindings")


def judge_joint(owner, task, language, directory, saved=None):
    request, choices, origin, template = menu_check(owner, task, language, directory)
    path = directory / "language-request.json"
    if saved is not None and saved["status"] == "found":
        check_cards(request, choices, saved, directory, origin, template)
        agree(any(r["agrees"] and r["status"] == "Found" for r in saved["replays"]), "no qualifying whole card")
        return saved
    with TemporaryDirectory() as temp:
        try:
            plan = shift_joint.plan_path(path)
            out = directory / "judge" if saved is None else Path(temp) / "judge"
            result = shift_joint.search_path(path, out=out)
        except (OSError, ValueError) as error:
            raise Refusal(str(error), "outside-profile") from error
        replay = any(r["status"] == "Found" and r["agrees"] for r in result["replays"])
        status = {"Found": "found" if replay else "unknown", "Refuted": "certified-empty",
                  "Unknown": "unknown"}[result["status"]]
        row = {"task": task["id"], "status": status, "scope": result["scope"], "evaluation": result["evaluation"],
               "cost": result["judge_calls"], "plan": plan, "replays": result["replays"]}
        if saved is None:
            publish(directory / "plan.json", plan)
        else:
            for field in ("status", "scope", "evaluation", "cost"):
                agree(canonical(saved[field]) == canonical(row[field]), f"joint {field} differs on replay")
            row = saved
        check_cards(request, choices, row, directory, origin, template)
        return row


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
        return node == ["Input", core[1]]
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


def check_empty(model, kinds, limits, output, labels):
    count, shell = chart(model, kinds)
    grammar = model["grammar"]
    examined = 0
    shells = {}
    for n in range(1, grammar["surface_nodes"] + 1):
        size = count(grammar["start"], n)
        examined += size
        agree(examined <= limits["roots"], "scalar absence exceeds issued roots")
        if size:
            nodes = shell(grammar["start"], n)
            agree(len(nodes) == size, "scalar grammar shell incomplete")
            for node in nodes:
                core = expand(node, model, limits["expanded_nodes"], limits["expanded_depth"])
                agree(any(observe(core, args, output) != ("value", label) for args, label in labels),
                      "scalar absence has a fitting term")
            shells[str(n)] = {"examined": size, "fits": 0}
    return shells


def native_domain(domain):
    if domain["kind"] == "Int":
        return {"kind": "Int", "min": str(domain["min"]), "max": str(domain["max"])}
    return {"kind": "Bool"}


def scalar_check(owner, task, model, limits, executable, directory, row, credit_literals):
    from language_credit import audit, margin
    status = row["status"]
    if status not in ("found", "certified-empty", "refuted"):
        agree("credit" not in row, "credit requires a qualifying scalar witness")
        return
    reader = Reader(owner.parent)
    original, _ = reader.get(owner, task["adapter"]["original"], raw=True)
    original_key = task["adapter"]["original"]["sha256"]
    agree(row.get("original_sha256") == original_key, "scalar original differs from issue")
    kinds = [d["kind"] for d in task["domain"]]
    rows = rows_for(task["domain"], limits["rows"])
    output = task["output"]
    with TemporaryDirectory() as scratch:
        native = Native(executable, Path(scratch) / "native", limits["deadline"])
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
            agree(canonical(check_empty(model, kinds, limits, output, labels)) == canonical(row["shells"]),
                  "scalar absence shell counts differ")
            return
        if status == "refuted":
            witness = row["counterexample"]
            n = witness["ordinal"]
            agree(type(n) is int and 0 <= n < len(rows), "counterexample ordinal differs")
            root = row.get("surface")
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

        root = row.get("surface")
        require(root is not None, "missing qualified surface witness", "open")
        rank = syntax_rank(model, kinds, root)
        core = expand(root, model, limits["expanded_nodes"], limits["expanded_depth"])
        agree(0 < rank <= limits["roots"] and rank == row["rank"] and
              canonical(core) == canonical(row["expanded"]), "scalar witness differs from issued grammar")
        out = directory / "qualification"
        candidate = out / "candidate.zcve"
        agree(digest(artifact(candidate)) == row["candidate_sha256"], "scalar candidate digest differs")
        receipt = out / "original.zcve.receipt.json"
        recorded = artifact(receipt)
        fresh = Path(scratch) / "equivalence.json"
        rc, equality = native.run("transform", "check", "--original", original, "--candidate", candidate,
                                  "--receipt", fresh, "--max-input-tuples", limits["rows"])
        agree((rc, equality.get("status")) == (0, "equivalent") and fresh.read_bytes() == recorded,
              "scalar original or equivalence receipt differs")
        rc, report = native.run("transform", "replay", "--original", original, "--candidate", candidate,
                                "--receipt", receipt, "--max-input-tuples", limits["rows"])
        agree((rc, report.get("status")) == (0, "replayed"), "scalar original replay differs")
        rc, program = native.run("loop", "print", "--program", candidate)
        agree(rc == 0 and program["inputs"] == list(map(native_domain, task["domain"])) and
              program["outputs"] == [native_domain(output)] and len(program["roots"]) == 1 and program_matches(core, program, program["roots"][0]),
              "scalar program differs from submitted syntax")
        if "historical" in task["adapter"]:
            pin = task["adapter"]["historical"]
            historical, _ = reader.get(owner, pin, raw=True)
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
            # Remeasure candidate and stripped search with the issuer's original
            # and allocations. Neither producer accounting nor a saved base win
            # may decide whether the work margin is positive.
            from language_learn import learns
            from language_credit import stripped
            clean = {**task, "_original": original.read_bytes()}
            if "historical" in task["adapter"]:
                clean["_historical"] = historical.read_bytes()
            fresh = learns(clean, model, Path(scratch) / "candidate-search", executable, limits)
            base = learns(clean, stripped(model), Path(scratch) / "base-search", executable, limits)
            for claimed, measured in ((row, fresh), (control, base)):
                agree(all(claimed.get(k) == measured.get(k) for k in ("status", "native_work", "native_cells")) and
                      all(claimed["cost"][k] == measured["cost"][k] for k in ("labels", "capture", "verifier")),
                      "scalar margin measurement differs")
            expected["stripped_receipt"] = control
            if margin(fresh, base):
                expected["status"] = "credited"
            else:
                expected.update(status="credit-refused", reason="no-stripped-margin")
        agree(canonical(claim) == canonical(expected), "scalar credit differs from issued audit")


def output_guarded_on_fault(node):
    # On the singleton call fixture D(t) is false, so its implication
    # accepts every output. All other subtrees must be independent of out.
    if node[0] == "=>" and node[1][:2] == ("call", "D"):
        return True
    return node[:2] != ("call", "out") and all(map(output_guarded_on_fault, ladder.children(node)))


def fixes_defined_integer(node):
    """A required conjunct fixes out(t) to an expression independent of out."""
    def uses(term):
        return int(term[:2] == ("call", "out")) + sum(map(uses, ladder.children(term)))

    def required(term):
        tag = term[0]
        if tag == "forall":
            return required(term[3])
        if tag == "and":
            return any(map(required, term[1:]))
        if tag == "=>" and term[1][:2] == ("call", "D"):
            return required(term[2])
        return tag == "=" and term[1][:2] == ("call", "out")

    # All other predicates are independent of the supplied output.
    return uses(node) == 1 and required(node)


def without_result_equality(node):
    # At fixed arguments, out = rhs is satisfiable by choosing rhs. The
    # required, sole output occurrence was checked by fixes_defined_integer.
    if node[0] == "=" and node[1][:2] == ("call", "out"):
        return ("=", node[2], node[2])
    return ladder.rebuild(node, tuple(map(without_result_equality, ladder.children(node))))


def check_reading(definition, carriers):
    from problem_language import reading_candidate
    carriers = tuple(tuple(row) for row in carriers)
    if not carriers:
        return {"status": "open", "reason": "unbound reading scope", "definition": definition, "round_trips": {}}
    context, guards = reading_candidate(decode(canonical(definition)), carriers)
    statement = context["formula"]
    read, parsed_rungs, observations = {}, {}, []
    try:
        ctx = ladder.Context.from_data(context)
        parsed = ladder.parse(statement, "typed", ctx)
        normal = ladder.normal(parsed, ctx)
        for rung in ladder.RUNGS:
            text = ladder.render(parsed, rung, ctx)
            parsed_rungs[rung] = ladder.parse(text, rung, ctx)
            require(ladder.normal(parsed_rungs[rung], ctx) == normal,
                    f"reading disagreement: {rung} normal form", "trusted-disagreement")
            read[rung] = text
        for row in carriers:
            tag, value = observe(definition["body"], row)
            observations.append({"arguments": list(row), "status": tag, "value": value})
            ok = tag == "value"
            result = value if ok else (0 if definition["result"] == "Int" else False)
            # A distinct result on success, and every sign of integer on fault.
            other = not result if definition["result"] == "Bool" else int(result == 0)
            outputs = (-1, 0, 1) if not ok and definition["result"] == "Int" else (result, other)
            for defined, supplied in product((False, True), outputs):
                expected = defined == ok and (not ok or supplied == value)
                values = {"D": defined, "out": supplied, **{f"arg{i}": v for i, v in enumerate(row)}}
                fixture = {"domains": {"T": ["call"]},
                           "symbols": {k: {"rows": [[["call"], v]]} for k, v in values.items()}}
                for rung, graph_ast in parsed_rungs.items():
                    require(ladder.evaluate(graph_ast, ctx, fixture) == expected,
                            f"reading disagreement: {rung}, arguments {row}, D={defined}, out={supplied}",
                            "trusted-disagreement")
        if definition["result"] == "Int":
            faults = [r["arguments"] for r in observations if r["status"] != "value"]
            for rung, graph_ast in parsed_rungs.items():
                if faults:
                    require(output_guarded_on_fault(graph_ast),
                            f"reading disagreement: {rung} constrains an undefined integer output",
                            "trusted-disagreement")
                require(fixes_defined_integer(graph_ast),
                        f"reading disagreement: {rung} does not fix a defined integer output",
                        "trusted-disagreement")
                residual = without_result_equality(graph_ast)
                for observation in observations:
                    args = observation["arguments"]
                    defined = observation["status"] != "value"
                    if defined:
                        reason = f"defined integer on fault {args}"
                    else:
                        reason = f"undefined interpretation on success {args}"
                    # The sole result equality is in a positive conjunct (possibly
                    # guarded by D). On a singleton its RHS supplies a witness.
                    values = {"D": defined, **{f"arg{i}": v for i, v in enumerate(args)}}
                    fixture = {"domains": {"T": ["call"]},
                               "symbols": {k: {"rows": [[["call"], v]]} for k, v in values.items()}}
                    require(not ladder.evaluate(residual, ctx, fixture),
                            f"reading disagreement: {rung}, {reason}", "trusted-disagreement")
    except (ladder.Refusal, RecursionError) as error:
        return {"status": "open", "reason": str(error), "statement": statement, "round_trips": read,
                "definition": definition}
    return {"status": "finite-checked", "statement": statement, "context": context, "guards": guards,
            "rows": len(carriers), "observations": observations,
            "round_trips": read, "definition": definition}
