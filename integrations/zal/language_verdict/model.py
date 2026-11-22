"""The issued language model: registry, signatures and typed admission.

Standard library only. The i128 bounds come from the issue's declared output
width ("i128"), an outside definition, not from a measured program.
"""
from itertools import product
import math
import re
import sys

from .wire import require, fields


INTEGER_MIN = -(1 << 127)
INTEGER_MAX = (1 << 127) - 1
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
    require(value["schema"] == SCHEMA and value["profile"] == PROFILE, "language profile",
            "outside-profile")
    sorts = value["types"]
    require(type(sorts) is list and sorts and all(x in KINDS for x in sorts)
            and sorts == [k for k in KINDS if k in sorts], "invalid type registry")
    literals = value["literals"]
    require(type(literals) is list and len(literals) <= MAX_LITERALS, "literal ceiling",
            "outside-profile")
    for literal in literals:
        require(type(literal) is list and len(literal) == 2 and literal[0] == "Int",
                "literal encoding")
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
            and 0 < size <= min(limits["surface_nodes"], MAX_SURFACE), "grammar cut",
            "outside-profile")
    if base is not None:
        require(all(value[key] == base[key] for key in ("types", "literals", "operators", "grammar")),
                "candidate changes the issued base grammar", "different-problem")
    definitions = value["definitions"]
    require(type(definitions) is list and len(definitions) <= limits["definitions"]
            and len(definitions) + len(ops) <= MAX_OPERATIONS, "definition allowance",
            "outside-profile")
    names = {p["name"] for p in profile["ports"]} | RESERVED
    bodies = []
    for d in definitions:
        fields(d, "id args result body", "definition")
        name, args, result = d["id"], d["args"], d["result"]
        require(identifier(name) and name not in names, "reserved or duplicate definition name",
                "policy-refused")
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
    return [body[0], *(substitute(child, actuals) for child in children(body))] \
        if children(body) else list(body)


def term_size(node):
    return 1 + sum(map(term_size, children(node)))


def term_depth(node):
    return 1 + max(map(term_depth, children(node)), default=0)
