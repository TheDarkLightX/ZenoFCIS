"""Decode ranks in the issued size / production / child order.

The counts are over typed subtrees. Dividing by each child's block size
recovers its ordinal without constructing the skipped syntax.
"""
from functools import cache
from itertools import combinations
from math import prod

from language_selection import canonical
from problem_language import require
from .common import agree


OPERATIONS = {"add": (("Int","Int"),"Int"), "sub": (("Int","Int"),"Int"),
              "lt": (("Int","Int"),"Bool"), "eq": (("Int","Int"),"Bool"),
              "and": (("Bool","Bool"),"Bool"), "or": (("Bool","Bool"),"Bool"),
              "not": (("Bool",),"Bool")}


class IssuedGrammar:
    def __init__(self, model, kinds):
        self.start = model["grammar"]["start"]
        self.cut = model["grammar"]["surface_nodes"]
        leaves = [(sort, ["port", i]) for i, sort in enumerate(kinds)]
        leaves.extend(("Int", ["Int", value]) for _, value in model["literals"])
        # Decode the strict/1 production signatures independently of the search
        # implementation. A missing or mistyped producer rule cannot change rank.
        rules = [([op], *OPERATIONS[op]) for op in model["operators"]]
        rules.extend((["call", d["id"]], d["args"], d["result"]) for d in model["definitions"])

        def blocks(sort, size):
            if size == 1:
                for kind, term in leaves:
                    if kind == sort:
                        yield term, ()
                return
            for head, args, result in rules:
                if result != sort:
                    continue
                end = size - 1
                for cuts in combinations(range(1, end), len(args) - 1):
                    widths = [b - a for a,b in zip((0, *cuts), (*cuts, end))]
                    yield head, tuple(zip(args, widths))

        @cache
        def count(sort, size):
            return sum(prod(count(*child) for child in children) for _, children in blocks(sort, size))

        self.count = count
        self.blocks = blocks
        self.shells = [count(self.start, n) for n in range(1, self.cut + 1)]

    def term(self, rank):
        agree(type(rank) is int and 0 < rank <= sum(self.shells), "rank outside issued grammar")

        def select(kind, size, index):
            for head, children in self.blocks(kind, size):
                radices = [self.count(*key) for key in children]
                width = prod(radices)
                if index < width:
                    operands = []
                    for child, radix in zip(reversed(children), reversed(radices)):
                        index, digit = divmod(index, radix)
                        operands.append(select(*child, digit))
                    return [*head, *reversed(operands)]
                index -= width
            raise AssertionError("inconsistent typed shell count")

        for size, width in enumerate(self.shells, 1):
            if rank <= width:
                return select(self.start, size, rank - 1)
            rank -= width

    def read_term(self, term):
        """Reconstruct a witness without an ordinal by its typed derivation."""
        def parse(node, sort):
            if not isinstance(node, list) or not node:
                return None
            size = nodes(node)
            for head, children in self.blocks(sort, size):
                if canonical(node[:len(head)]) != canonical(head) or len(node) != len(head) + len(children):
                    continue
                actuals = node[len(head):]
                if any(not isinstance(arg, list) or nodes(arg) != width
                       for arg, (_, width) in zip(actuals, children)):
                    continue
                checked = [parse(arg, kind) for arg, (kind, _) in zip(actuals, children)]
                if all(child is not None for child in checked):
                    return [*head, *checked]
            return None
        return parse(term, self.start) if isinstance(term, list) and nodes(term) <= self.cut else None


def nodes(tree):
    return 1 + sum(nodes(child) for child in tree[1:] if isinstance(child, list))


def expanded(term, model, limits):
    """Interpret indexed calls in their lexical environment under the issued cut."""
    definitions = {w["id"]: w["body"] for w in model["definitions"]}
    remaining = limits["expanded_nodes"]

    def visit(tree, env, depth):
        nonlocal remaining
        tag = tree[0]
        if tag == "call":
            return visit(definitions[tree[1]], [(arg, env) for arg in tree[2:]], depth)
        if tag == "arg" and env is not None:
            arg, outer = env[tree[1]]
            return visit(arg, outer, depth)
        require(depth <= limits["expanded_depth"] and remaining > 0, "issued expansion allowance", "outside-profile")
        remaining -= 1
        if tag in ("port", "arg", "Int"):
            return [tag, tree[1]]
        return [tag, *(visit(child, env, depth + 1) for child in tree[1:])]

    return visit(term, None, 1)


def observation(tree, args, domain=None):
    """Strict core semantics, including overflow in intermediates."""
    import operator
    from problem_language import INTEGER_MIN, INTEGER_MAX, domain_values
    operations = {"add": operator.add, "sub": operator.sub, "lt": operator.lt, "eq": operator.eq,
                  "not": operator.not_, "and": operator.and_, "or": operator.or_}
    def evaluate(term):
        tag = term[0]
        if tag in ("port", "arg"):
            return args[term[1]]
        if tag == "Int":
            return int(term[1])
        value = operations[tag](*(evaluate(child) for child in term[1:]))
        if type(value) is int and not INTEGER_MIN <= value <= INTEGER_MAX:
            raise OverflowError
        return value
    try:
        value = evaluate(tree)
    except OverflowError:
        return "arithmetic", None
    if domain and (type(value) is not (bool if domain["kind"] == "Bool" else int) or value not in domain_values(domain)):
        return "output-domain", None
    return "value", value
