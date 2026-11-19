"""Closed indexed scalar expressions, typed enumeration and checked ZAL readings."""
from functools import cache
from itertools import product
import math
import re
import sys

import finite_program as finite
import ladder

INTEGER_MIN, INTEGER_MAX = finite.INTEGER_MIN, finite.INTEGER_MAX
KINDS = ("Int", "Bool")
SIGNATURES = {
    "add": (("Int", "Int"), "Int"), "sub": (("Int", "Int"), "Int"),
    "lt": (("Int", "Int"), "Bool"), "eq": (("Int", "Int"), "Bool"),
    "and": (("Bool", "Bool"), "Bool"), "or": (("Bool", "Bool"), "Bool"),
    "not": (("Bool",), "Bool"),
}
SCHEMA = "zal/problem-language/1"
PROFILE = "scalar-strict/1"
THEORY = "steps-over-integers"
ORDER = "size-production-children/1"
# These ceilings come from the native learn declaration, expression and ABI profiles.
MAX_ARITY = 8
MAX_NAME_BYTES = 32
MAX_SURFACE = 12
MAX_OPERATIONS = 20
MAX_LITERALS = 32
MAX_EXPANDED_NODES = 256
MAX_EXPANDED_DEPTH = 128
NAME = re.compile(r"[a-z][a-z0-9_]*\Z")
DECIMAL = re.compile(r"(?:0|-?[1-9][0-9]*)\Z")
# Native learn::Spec::validate reserves these input names.
NATIVE_INPUT_RESERVED = frozenset({"min", "max", "abs"})
# Native expr::RESERVED and learn::primitive_name. A parity regression checks both lists.
NATIVE_EXPRESSION_WORDS = {
    "true", "false", "keep", "not", "and", "or", "is", "if", "then", "otherwise", "implies",
    "plus", "minus", "times", "less", "greater", "than", "at", "most", "least", "some",
    "constant", "expression", "one", "of", "from", "to", "parameter", "before", "after", "the",
    "original", "output", "where",
}
NATIVE_RESERVED = NATIVE_EXPRESSION_WORDS | NATIVE_INPUT_RESERVED | {
    "div_floor", "div_ceil", "mul_div_floor", "mul_div_ceil", "products_ge",
}
RESERVED = set(SIGNATURES) | NATIVE_RESERVED | {"else", "param"}


class Refusal(ValueError):
    def __init__(self, reason, status="policy-refused"):
        super().__init__(reason)
        self.status = status


class Stopped(Refusal):
    def __init__(self, reason):
        super().__init__(reason, "stopped")


def require(condition, reason, status="malformed"):
    if not condition:
        raise Refusal(reason, status)


def fields(value, names, location):
    require(type(value) is dict and set(value) == set(names.split()), f"{location}: unexpected fields")


def identifier(value):
    return type(value) is str and len(value) <= MAX_NAME_BYTES and NAME.fullmatch(value)


def native_vocabulary_name(name):
    """Mirror expr::Vocabulary::new when a taskless issue has no native declaration."""
    digits = name.removeprefix("out")
    # Rust output_name recognizes a canonical decimal that fits host usize.
    output = (digits != name and digits.isdecimal() and str(int(digits)) == digits
              and int(digits) <= 2 * sys.maxsize + 1)
    return name not in NATIVE_EXPRESSION_WORDS and not output


def integer(text):
    require(type(text) is str and len(text) <= len(str(INTEGER_MIN)) and DECIMAL.fullmatch(text),
            "noncanonical i128 literal", "policy-refused")
    value = int(text)
    require(INTEGER_MIN <= value <= INTEGER_MAX, "i128 literal outside range", "policy-refused")
    return value


def domain_values(domain):
    require(type(domain) is dict, "domain object required")
    if domain.get("kind") == "Bool":
        fields(domain, "kind", "Bool domain")
        return (False, True)
    fields(domain, "kind min max", "Int domain")
    lo, hi = domain["min"], domain["max"]
    require(domain["kind"] == "Int" and type(lo) is int and type(hi) is int
            and INTEGER_MIN <= lo <= hi <= INTEGER_MAX, "invalid Int domain")
    return range(lo, hi + 1)


def rows_for(domains, maximum):
    carriers = [domain_values(d) for d in domains]
    require(math.prod(c.stop - c.start if isinstance(c, range) else len(c) for c in carriers)
            <= maximum, "domain exceeds issued row allocation", "outside-profile")
    return list(product(*carriers))


def body_type(node, args, profile, used, path="body", remaining=None):
    require(remaining is None or remaining[0] > 0, "body-node allowance", "outside-profile")
    if remaining is not None:
        remaining[0] -= 1
    require(type(node) is list and node and type(node[0]) is str,
            f"{path}: tagged node required", "policy-refused")
    tag, children = node[0], node[1:]
    if tag == "arg":
        require(len(children) == 1 and type(children[0]) is int and 0 <= children[0] < len(args),
                f"{path}: invalid formal position", "policy-refused")
        used.add(children[0])
        return args[children[0]]
    if tag == "Int":
        require(len(children) == 1, f"{path}: literal arity", "policy-refused")
        integer(children[0])
        require(node in profile["literals"], f"{path}: unissued literal", "policy-refused")
        return "Int"
    require(tag in profile["operators"] and tag in SIGNATURES,
            f"{path}: prohibited operation {tag}", "policy-refused")
    types, result = SIGNATURES[tag]
    require(len(types) == len(children), f"{path}: wrong arity for {tag}", "policy-refused")
    actual = tuple(body_type(child, args, profile, used, f"{path}.{i}", remaining)
                   for i, child in enumerate(children))
    require(actual == types, f"{path}: wrong argument sorts for {tag}", "policy-refused")
    return result


def admit(value, profile, limits, base=None):
    fields(value, "schema profile types literals operators definitions grammar", "language")
    require(value["schema"] == SCHEMA and value["profile"] == PROFILE, "language profile", "outside-profile")
    sorts = value["types"]
    require(type(sorts) is list and sorts and all(x in KINDS for x in sorts)
            and sorts == [k for k in KINDS if k in sorts], "invalid type registry")
    literals = value["literals"]
    require(type(literals) is list and len(literals) <= MAX_LITERALS, "literal ceiling", "outside-profile")
    for literal in literals:
        require(type(literal) is list and len(literal) == 2 and literal[0] == "Int", "literal encoding")
        integer(literal[1])
    require(literals == [x for x in profile["literals"] if x in literals] and
            (not literals or "Int" in sorts), "unissued or unordered literals", "policy-refused")
    ops = value["operators"]
    require(type(ops) is list and ops == [op for op in SIGNATURES if op in ops]
            and all(op in profile["operators"] and
                    set((*SIGNATURES[op][0], SIGNATURES[op][1])) <= set(sorts) for op in ops),
            "unissued or unordered core productions", "policy-refused")
    grammar = value["grammar"]
    fields(grammar, "start surface_nodes order", "grammar")
    size = grammar["surface_nodes"]
    require(grammar["order"] == ORDER and grammar["start"] in sorts and type(size) is int
            and 0 < size <= min(limits["surface_nodes"], MAX_SURFACE), "grammar cut", "outside-profile")
    if base is not None:
        require(all(value[key] == base[key] for key in ("types", "literals", "operators", "grammar")),
                "candidate changes the issued base grammar", "different-problem")
    definitions = value["definitions"]
    require(type(definitions) is list and len(definitions) <= limits["definitions"]
            and len(definitions) + len(ops) <= MAX_OPERATIONS, "definition allowance", "outside-profile")
    names = {p["name"] for p in profile["ports"]} | RESERVED
    bodies = []
    for d in definitions:
        fields(d, "id args result body", "definition")
        name, args, result = d["id"], d["args"], d["result"]
        require(identifier(name) and name not in names, "reserved or duplicate definition name", "policy-refused")
        require(type(args) is list and 0 < len(args) <= MAX_ARITY and all(k in sorts for k in args)
                and result in sorts, f"{name}: argument/result signature", "policy-refused")
        used = set()
        require(body_type(d["body"], args, profile, used, name, [limits["body_nodes"]]) == result
                and len(used) == len(args), f"{name}: result type or unused formal", "policy-refused")
        shape = [args, result, d["body"]]
        require(shape not in bodies, f"{name}: duplicate indexed body", "policy-refused")
        names.add(name)
        bodies.append(shape)
    return value


def children(node):
    if node[0] in ("port", "arg", "Int", "neutral"):
        return []
    return node[2:] if node[0] == "call" else node[1:]


def call_sites(node, path=()):
    if node[0] == "call":
        yield {"path": list(path), "word": node[1], "actuals": children(node)}
    for i, child in enumerate(children(node)):
        yield from call_sites(child, (*path, i))


def substitute(body, actuals):
    if body[0] == "arg":
        return actuals[body[1]]
    return [body[0], *(substitute(child, actuals) for child in children(body))] if children(body) else list(body)


def expand(node, language, max_nodes, max_depth, port_sizes=None):
    """Count all substituted occurrences before building any expanded term."""
    definitions = {d["id"]: d["body"] for d in language["definitions"]}
    port_sizes = port_sizes or {}

    def measure(term, actuals=()):
        tag = term[0]
        if tag == "arg":
            return actuals[term[1]]
        if tag == "port":
            return port_sizes.get(term[1], (1, 1))
        kids = [measure(child, actuals) for child in children(term)]
        if tag == "call":
            return measure(definitions[term[1]], kids)
        return (min(max_nodes + 1, 1 + sum(n for n, _ in kids)),
                min(max_depth + 1, 1 + max((d for _, d in kids), default=0)))

    size, depth = measure(node)
    if size > max_nodes:
        raise Stopped("expanded-node allowance before substitution")
    if depth > max_depth:
        raise Stopped("expanded-depth allowance before substitution")

    def lower(term):
        if term[0] == "call":
            return substitute(definitions[term[1]], tuple(map(lower, children(term))))
        return [term[0], *map(lower, children(term))] if children(term) else list(term)

    def replay(term, bound=()):
        tag, *parts = term
        if tag == "arg":
            return bound[parts[0]]
        if tag == "call":
            return replay(definitions[parts[0]], [replay(c, bound) for c in parts[1:]])
        if tag in ("port", "Int", "neutral"):
            return [tag, *parts]
        return [tag, *(replay(c, bound) for c in parts)]

    result = lower(node)
    require(result == replay(node), "substitution disagreement", "trusted-disagreement")
    return result


def term_size(node):
    return 1 + sum(map(term_size, children(node)))


def term_depth(node):
    return 1 + max(map(term_depth, children(node)), default=0)


def native_expr(node, ports):
    tag = node[0]
    if tag in ("port", "arg"):
        return ports[node[1]]
    if tag == "Int":
        return ["const", integer(node[1])]
    if tag == "neutral":
        return ["const", False if node[1] == "Bool" else 0]
    return [tag, *(native_expr(child, ports) for child in children(node))]


def observe(node, row, domain=None, meter=None):
    names = tuple(f"v{i}" for i in range(len(row)))
    expr = native_expr(node, [["var", name] for name in names])
    compiled = finite.compile_program({"schema": finite.PROFILE, "expression": expr}, names)
    size = term_size(node)
    try:
        result, _ = finite.evaluate(compiled, dict(zip(names, row)), size,
                                    finite.Work(size) if meter is None else meter)
    except finite.Fault:
        return ("arithmetic", None)
    if domain is not None and (type(result) is not (bool if domain["kind"] == "Bool" else int)
                               or result not in domain_values(domain)):
        return ("output-domain", None)
    return ("value", result)


def compositions(total, arity):
    if arity == 1:
        if total > 0:
            yield (total,)
        return
    for first in range(1, total - arity + 2):
        for tail in compositions(total - first, arity - 1):
            yield (first, *tail)


def _grammar(language, port_kinds, formal=False):
    leaf = "arg" if formal else "port"
    leaves = {k: [[leaf, i] for i, t in enumerate(port_kinds) if t == k]
              + ([*language["literals"]] if k == "Int" else []) for k in KINDS}
    productions = [([op], *SIGNATURES[op]) for op in language["operators"]]
    productions += [(["call", d["id"]], d["args"], d["result"]) for d in language["definitions"]]

    def choices(kind, size):
        for tag, args, result in productions:
            if result == kind:
                for sizes in compositions(size - 1, len(args)):
                    yield tag, tuple(zip(args, sizes))

    @cache
    def count(kind, size):
        if size == 1:
            return len(leaves[kind])
        return sum(math.prod(count(*key) for key in keys) for _, keys in choices(kind, size))

    return leaves, choices, count


def chart(language, port_kinds, *, formal=False):
    """The same typed shells provide a counting plan and ordered terms."""
    leaves, choices, count = _grammar(language, port_kinds, formal)

    @cache
    def shell(kind, size):
        if size == 1:
            return tuple(leaves[kind])
        return tuple([*tag, *actuals] for tag, keys in choices(kind, size)
                     if all(count(*key) for key in keys)
                     for actuals in product(*(shell(*key) for key in keys)))
    return count, shell



def syntax_rank(language, port_kinds, root):
    """One-based rank in ORDER, counting skipped blocks without materializing them."""
    leaves, choices, count = _grammar(language, port_kinds)
    grammar = language["grammar"]
    error = "native surface representative outside grammar"

    def ordinal(node, kind, size):
        if size == 1:
            require(node in leaves[kind], error, "trusted-disagreement")
            return leaves[kind].index(node)
        actuals = children(node)
        sizes = tuple(term_size(a) for a in actuals)
        tag = node[:len(node) - len(actuals)]
        offset = 0
        for production, keys in choices(kind, size):
            if tag == production and sizes == tuple(n for _, n in keys):
                # itertools.product varies the index of the rightmost child fastest.
                index = 0
                for child, spec in zip(actuals, keys):
                    index = index * count(*spec) + ordinal(child, *spec)
                return offset + index
            offset += math.prod(count(*spec) for spec in keys)
        raise Refusal(error, "trusted-disagreement")

    kind, size = grammar["start"], term_size(root)
    require(size <= grammar["surface_nodes"], error, "trusted-disagreement")
    return sum(count(kind, n) for n in range(1, size)) + ordinal(root, kind, size) + 1


def terms(language, port_kinds, maximum):
    grammar = language["grammar"]
    kind = grammar["start"]
    count, shell = chart(language, port_kinds)
    visited = 0
    for size in range(1, grammar["surface_nodes"] + 1):
        if visited + count(kind, size) > maximum:
            raise Stopped(f"root allowance at shell {size}, completed roots {visited}")
        yield from shell(kind, size)
        visited += count(kind, size)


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

    # A single occurrence also makes all other outputs indistinguishable at
    # D=false. The per-row evaluation checks both classes at both values of D.
    return uses(node) == 1 and required(node)


def without_result_equality(node):
    # At fixed arguments, out = rhs is satisfiable by choosing rhs. The
    # required, sole output occurrence was checked by fixes_defined_integer.
    if node[0] == "=" and node[1][:2] == ("call", "out"):
        return ("=", node[2], node[2])
    return ladder.rebuild(node, tuple(map(without_result_equality, ladder.children(node))))


def definition_review(definition, carriers):
    """Render and parse the guarded call graph, then replay it on the finite binding."""
    symbols = {"D": {"kind": "predicate", "arity": 1, "args": ["T"], "clause": "{0} is defined"}}
    guards = []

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

    # Each argument varies over a finite carrier. Enclose it by its
    # endpoints; interval add/sub then bounds the mathematical value of every
    # subexpression. Keep each i128 inequality the interval cannot discharge.
    carriers = tuple(carriers)
    if not carriers:
        return {"status": "open", "reason": "unbound reading scope", "definition": definition, "round_trips": {}}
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
                if faults:
                    residual = without_result_equality(graph_ast)
                    for args in faults:
                        # D=true. The residual contains no output symbol. Its
                        # rejection excludes every integer output at this tuple.
                        symbols = {"D": True, **{f"arg{i}": v for i, v in enumerate(args)}}
                        fixture = {"domains": {"T": ["call"]},
                                   "symbols": {k: {"rows": [[["call"], v]]} for k, v in symbols.items()}}
                        require(not ladder.evaluate(residual, ctx, fixture),
                                f"reading disagreement: {rung}, defined integer on fault {args}",
                                "trusted-disagreement")
    except (ladder.Refusal, RecursionError) as error:
        return {"status": "open", "reason": str(error), "statement": statement, "round_trips": read,
                "definition": definition}
    return {"status": "finite-checked", "statement": statement, "context": context, "guards": guards,
            "rows": len(carriers), "observations": observations,
            "round_trips": read, "definition": definition}
