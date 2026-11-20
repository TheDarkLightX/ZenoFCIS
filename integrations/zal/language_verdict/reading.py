"""Check a word's reading: normal-form agreement plus singleton replay.

The candidate names one admitted word; the carrier is the product of the
issued port values for its formal sorts. No producer record can extend or
shrink that carrier, and the guards reported are exactly the definedness
conditions extracted from the parsed statement.
"""
from itertools import product
import math

import ladder

from .grammar import OPERATIONS, observation as observe
from .model import (INTEGER_MIN, INTEGER_MAX, MAX_ARITY, MAX_EXPANDED_NODES,
                    NATIVE_RESERVED, THEORY, domain_values, identifier, integer)
from .wire import Refusal, canonical, decode, fields, require


def output_guarded_on_fault(node):
    # On the singleton call fixture D(t) is false, so its implication
    # accepts every output. All other subtrees must be independent of out.
    if node[0] == "=>" and node[1][:2] == ("call", "D"):
        return True
    return node[:2] != ("call", "out") and all(map(output_guarded_on_fault,
                                                   ladder.children(node)))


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


def definition_record(source):
    """Re-read a definition into owned syntax; caller mutation cannot reach it."""
    fields(source, "id args result body", "definition")
    formals = source["args"]
    kinds = ("Int", "Bool")
    require(identifier(source["id"]) and source["id"] not in NATIVE_RESERVED
            and type(formals) is list and 0 < len(formals) <= MAX_ARITY
            and all(kind in kinds for kind in formals) and source["result"] in kinds,
            "invalid reading signature", "outside-profile")
    args = list(formals)
    remaining = MAX_EXPANDED_NODES  # external profile ceiling for any issued word
    used = set()

    def read(node, sort):
        nonlocal remaining
        require(remaining > 0 and type(node) is list and node and type(node[0]) is str,
                "invalid reading body", "outside-profile")
        remaining -= 1
        tag = node[0]
        if tag == "arg":
            require(len(node) == 2 and type(node[1]) is int and 0 <= node[1] < len(args)
                    and args[node[1]] == sort, "reading body sort or formal",
                    "outside-profile")
            used.add(node[1])
            return ["arg", node[1]]
        if tag == "Int":
            require(len(node) == 2 and sort == "Int", "reading body sort or literal",
                    "outside-profile")
            return ["Int", str(integer(node[1]))]
        require(tag in OPERATIONS, "unsupported reading operation", "outside-profile")
        inputs, result = OPERATIONS[tag]
        require(result == sort and len(node) == 1 + len(inputs),
                "reading body sort or arity", "outside-profile")
        return [tag, *(read(arg, kind) for arg, kind in zip(node[1:], inputs))]

    body = read(source["body"], source["result"])
    require(len(used) == len(args), "reading body has an unused formal", "outside-profile")
    return {"id": source["id"], "args": args, "result": source["result"], "body": body}


def reading_candidate(definition, carriers):
    """Generate the guarded call statement for a finite carrier.

    Returns the statement and the guard clauses it carries. A guard is
    emitted exactly where interval arithmetic on the declared carriers
    cannot discharge an i128 bound for an add or sub subexpression, so the
    reported guard set is a function of the checked word and carrier only.
    """
    guards = []
    bounds = [(min(col), max(col)) for col in zip(*carriers)]

    def formula(node, path=()):
        tag = node[0]
        if tag == "arg":
            return f"arg{node[1]}(t)", bounds[node[1]]
        if tag == "Int":
            n = integer(node[1])
            return node[1], (n, n)
        left, a = formula(node[1], (*path, 0))
        if tag == "not":
            return f"(not {left})", None
        right, b = formula(node[2], (*path, 1))
        op = {"add": "+", "sub": "-", "lt": "<", "eq": "="}.get(tag, tag)
        expression = f"({left} {op} {right})"
        if tag not in ("add", "sub"):
            return expression, None
        low, high = ((a[0] + b[0], a[1] + b[1]) if tag == "add"
                     else (a[0] - b[1], a[1] - b[0]))
        if low < INTEGER_MIN:
            guards.append([list(path), f"({INTEGER_MIN} <= {expression})"])
        if high > INTEGER_MAX:
            guards.append([list(path), f"({expression} <= {INTEGER_MAX})"])
        return expression, (low, high)

    expr, _ = formula(definition["body"])
    graph = (f"out(t) = {expr}" if definition["result"] == "Int"
             else f"((out(t) => {expr}) and ({expr} => out(t)))")
    if guards:
        defined = "(" + " and ".join(text for _, text in guards) + ")"
        graph = f"((D(t) => {defined}) and ({defined} => D(t))) and (D(t) => {graph})"
    else:
        graph = f"D(t) and ({graph})"
    statement = f"forall t in T: {graph}"
    return statement, guards


def check_reading(definition, carriers):
    """Render the generated statement at every rung, then replay it."""
    if carriers is None:
        raise Refusal("general integer readings are not offered", "policy-refused")
    definition = definition_record(definition)
    carriers = tuple(tuple(row) for row in carriers)
    if not carriers:
        return {"status": "open", "reason": "unbound reading scope",
                "definition": definition, "round_trips": {}}
    require(definition["result"] in ("Int", "Bool") and all(
        len(row) == len(definition["args"]) and all(
            type(v) is bool if kind == "Bool"
            else kind == "Int" and type(v) is int and INTEGER_MIN <= v <= INTEGER_MAX
            for kind, v in zip(definition["args"], row)) for row in carriers),
        "reading requires typed singleton argument tuples", "outside-profile")
    statement, _ = reading_candidate(decode(canonical(definition)), carriers)
    symbols = {"D": {"kind": "predicate", "arity": 1, "args": ["T"],
                     "clause": "{0} is defined"}}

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
               "scope": "Finite argument tuples listed in observations.",
               "domains": {"T": {"member": "call", "plural": "calls", "noun": "calls"}},
               "symbols": symbols, "definitions": [], "formula": statement, "fixtures": []}

    read, parsed_rungs, observations = {}, {}, []
    try:
        ctx = ladder.Context.from_data(context)
        parsed = ladder.parse(statement, "typed", ctx)
        def guards_in(node):
            # The reverse implication states precisely which conjunction suffices
            # for definedness. Read its clauses directly from the checked graph.
            if node[0] == "=>" and node[2][:2] == ("call", "D"):
                def clauses(term):
                    if term[0] == "and":
                        for child in term[1:]:
                            yield from clauses(child)
                    else:
                        yield ladder.body_text(term, "typed", ctx)
                yield from clauses(node[1])
            else:
                for child in ladder.children(node):
                    yield from guards_in(child)

        guards = list(guards_in(parsed))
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
            outputs = (-1, 0, 1) if not ok and definition["result"] == "Int" \
                else (result, other)
            for defined, supplied in product((False, True), outputs):
                expected = defined == ok and (not ok or supplied == value)
                values = {"D": defined, "out": supplied,
                          **{f"arg{i}": v for i, v in enumerate(row)}}
                fixture = {"domains": {"T": ["call"]},
                           "symbols": {k: {"rows": [[["call"], v]]}
                                       for k, v in values.items()}}
                for rung, graph_ast in parsed_rungs.items():
                    require(ladder.evaluate(graph_ast, ctx, fixture) == expected,
                            f"reading disagreement: {rung}, arguments {row}, "
                            f"D={defined}, out={supplied}", "trusted-disagreement")
        if definition["result"] == "Int":
            faults = [r["arguments"] for r in observations if r["status"] != "value"]
            for rung, graph_ast in parsed_rungs.items():
                if faults:
                    require(output_guarded_on_fault(graph_ast),
                            f"reading disagreement: {rung} constrains an undefined "
                            "integer output", "trusted-disagreement")
                require(fixes_defined_integer(graph_ast),
                        f"reading disagreement: {rung} does not fix a defined integer "
                        "output", "trusted-disagreement")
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
                    values = {"D": defined,
                              **{f"arg{i}": v for i, v in enumerate(args)}}
                    fixture = {"domains": {"T": ["call"]},
                               "symbols": {k: {"rows": [[["call"], v]]}
                                           for k, v in values.items()}}
                    require(not ladder.evaluate(residual, ctx, fixture),
                            f"reading disagreement: {rung}, {reason}",
                            "trusted-disagreement")
    except (ladder.Refusal, RecursionError) as error:
        return {"status": "open", "reason": str(error), "round_trips": {},
                "definition": definition}
    context["formula"] = read["typed"]
    return {"status": "reading-checked", "statement": read["typed"], "context": context,
            "guards": guards, "rows": len(carriers),
            "observations": observations, "round_trips": read, "definition": definition}


def reading_check(context, language, candidate):
    """reading-checked when the named word's generated statement replays."""
    fields(candidate, "word", "reading candidate")
    word = candidate["word"]
    require(type(word) is str, "reading candidate names no word", "malformed")
    definition = next((d for d in language["definitions"] if d["id"] == word), None)
    require(definition is not None, "no checked reading witness", "open")
    choices = {}
    for port in context["profile"]["ports"]:
        domain = port["domain"]
        if domain["kind"] not in definition["args"]:
            continue
        values = domain_values(domain)
        size = values.stop - values.start if isinstance(values, range) else len(values)
        require(size <= context["limits"]["reading_rows"], "reading carrier allocation", "outside-profile")
        choices.setdefault(domain["kind"], set()).update(values)
        require(len(choices[domain["kind"]]) <= context["limits"]["reading_rows"],
                "reading carrier allocation", "outside-profile")
    carriers = []
    for kind in definition["args"]:
        values = choices.get(kind)
        require(values, "unbound reading scope", "open")
        carriers.append(sorted(values))
    require(0 < math.prod(map(len, carriers)) <= context["limits"]["reading_rows"],
            "reading carrier allocation", "outside-profile")
    review = check_reading(definition, product(*carriers))
    if review["status"] != "reading-checked":
        return "no-verdict", {"word": word, "reason": review["reason"],
                              "definition": review["definition"]}
    return "reading-checked", {"word": word, "statement": review["statement"],
                               "guards": review["guards"], "rows": review["rows"],
                               "round_trips": review["round_trips"],
                               "observations": review["observations"],
                               "definition": review["definition"]}
