"""Check the complete singleton call relation on each issued carrier and rung."""
from collections import defaultdict
from itertools import product
import math

import ladder
from language_io import decode
from language_selection import canonical
from problem_language import THEORY, call_sites, domain_values, expand, observe, require, rows_for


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
    statement, guards = reading_candidate(decode(canonical(definition)), carriers)
    symbols = {"D": {"kind": "predicate", "arity": 1, "args": ["T"], "clause": "{0} is defined"}}

    def symbol(name, kind, noun):
        data = {"arity": 1, "args": ["T"]}
        if kind == "Int":
            data.update(kind="function", noun=noun)
        else:
            data.update(kind="predicate", clause="{0} has " + noun)
        symbols[name] = data

    for i, kind in enumerate(definition["args"]):
        symbol(f"arg{i}", kind, f"input {i}")
    symbol("out", definition["result"], "result")

    context = {"id": "generated-word", "theory": THEORY, "kind": "law",
               "authority": {"status": "OPEN", "source": "generated definition"},
               "scope": "Finite argument tuples listed in observations.", "domains": {"T": {"member": "call", "plural": "calls",
                                                                      "noun": "calls"}},
               "symbols": symbols, "definitions": [], "formula": statement, "fixtures": []}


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


def qualified_calls(context, attempts, language):
    calls = defaultdict(list)
    if context["issue"]["adapter"] != "learn" or not language["definitions"]:
        return calls
    limits = context["limits"]
    tasks = {task["id"]: decode(task["_issued"][1]) for task in context["tasks"]}
    for attempt, answers in attempts:
        for answer in answers:
            if answer["status"] != "found":
                continue
            require("surface" in answer, "session has no bound qualified call evidence", "open")
            inputs = rows_for(tasks[answer["task"]]["domain"], limits["rows"])
            for site in call_sites(answer["surface"]):
                terms = [expand(term, language, limits["expanded_nodes"], limits["expanded_depth"])
                         for term in site["actuals"]]
                arguments, faults = {}, []
                for ordinal, row in enumerate(inputs):
                    observations = [observe(term, row) for term in terms]
                    if all(tag == "value" for tag, _ in observations):
                        arguments[tuple(value for _, value in observations)] = None
                    else:
                        faults.append(ordinal)
                calls[site["word"]].append({
                    "attempt": attempt, "task": answer["task"], "path": site["path"],
                    "original_sha256": answer["original_sha256"],
                    "candidate_sha256": answer["candidate_sha256"],
                    "arguments": list(arguments), "argument_fault_ordinals": faults,
                })
    return calls


def check_definitions(context, attempts, value, rung):
    context = {**context, **decode(context["_verdict_inputs"][1])}
    uses = qualified_calls(context, attempts, value)
    limit = context["limits"]["rows"]
    choices = {kind: {} for definition in value["definitions"] for kind in definition["args"]}
    for port in context["profile"]["ports"]:
        domain = port["domain"]
        values = choices.get(domain["kind"])
        if values is not None and len(values) <= limit:
            for item in domain_values(domain):
                values[item] = None
                if len(values) > limit:
                    break
    definitions = []
    for definition in value["definitions"]:
        carriers = [choices[kind] for kind in definition["args"]]
        if math.prod(map(len, carriers)) > limit:
            definitions.append({"definition": definition, "status": "open", "reason": "reading carrier allocation"})
            continue
        port_rows = dict.fromkeys(product(*carriers))
        rows = port_rows.copy()
        qualified = uses[definition["id"]]
        for call in qualified:
            call["outside_port_carrier"] = [row for row in call["arguments"] if row not in port_rows]
            rows.update(dict.fromkeys(call["outside_port_carrier"]))
        if not rows or len(rows) > limit:
            reason = "reading carrier allocation" if rows else "unbound reading scope"
            definitions.append({"definition": definition, "status": "open", "reason": reason})
            continue
        review = check_reading(definition, rows)
        source = ("issued-joint-port-product" if context["issue"]["adapter"] == "joint"
                  else "issued-port-product-plus-qualified-learn-calls")
        review["carrier"] = {"source": source,
                             "port_rows": len(port_rows), "qualified_calls": qualified}
        review["reading"] = review["round_trips"].get(rung)
        definitions.append(review)
    return definitions
