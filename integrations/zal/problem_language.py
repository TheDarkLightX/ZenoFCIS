"""Producer-side helpers for problem languages.

The standalone check in language_verdict/ owns the language model and the
typed admission rules; this module re-exports them for producer code and
holds what only a producer needs: the expansion used to build native
declarations, the search-side enumerator and ranker, and the worker's
spelling of the core operations. Nothing here decides a submission.
"""
from functools import cache
from itertools import product
import math

import finite_program as finite

from language_verdict.model import (  # noqa: F401  (re-exported for producers)
    INTEGER_MIN, INTEGER_MAX, KINDS, SIGNATURES, SCHEMA, PROFILE, THEORY, ORDER,
    MAX_ARITY, MAX_NAME_BYTES, MAX_SURFACE, MAX_OPERATIONS, MAX_LITERALS,
    MAX_EXPANDED_NODES, MAX_EXPANDED_DEPTH, NATIVE_INPUT_RESERVED,
    NATIVE_EXPRESSION_WORDS, NATIVE_RESERVED, RESERVED, identifier,
    native_vocabulary_name, integer, domain_values, rows_for, body_type, admit,
    children, call_sites, substitute, term_size, term_depth)
from language_verdict.wire import Refusal, Stopped, require, fields  # noqa: F401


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
            require(node in leaves[kind] and (node[0] != "port" or type(node[1]) is int),
                    error, "trusted-disagreement")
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


def definition_review(definition, carriers):
    """Render and parse the guarded call graph, then replay it on the finite binding."""
    from language_verdict.reading import check_reading
    return check_reading(definition, carriers)


SPELLING = {"add": "+", "sub": "-", "lt": "<", "eq": "==", "and": "&&", "or": "||", "not": "!"}


def native_body(node):
    tag = node[0]
    if tag == "arg":
        return f"p{node[1]}"
    if tag == "Int":
        return node[1]
    kids = [native_body(c) for c in children(node)]
    if tag == "not":
        return f"(!{kids[0]})"
    return f"({kids[0]} {SPELLING[tag]} {kids[1]})"


def declaration(task, language, labels):
    ops = language["operators"]
    return {"schema": "zeno-fcis/loop-learn/2", "inputs": task["ports"], "outputs": [task["output"]],
            "max_size": language["grammar"]["surface_nodes"], "examples": labels,
            "vocabulary": {"constants": [integer(v) for _, v in language["literals"]],
                           "arithmetic": [SPELLING[op] for op in ("add", "sub") if op in ops],
                           "compare": [SPELLING[op] for op in ("lt", "eq") if op in ops],
                           "boolean": [SPELLING[op] for op in ("and", "or", "not") if op in ops]},
            "primitives": [{"name": d["id"], "parameters": [
                {"name": f"p{i}", "kind": kind} for i, kind in enumerate(d["args"])],
                "output": d["result"], "body": native_body(d["body"])}
                for d in language["definitions"]]}
