"""Typed body generation and exact development-only library selection."""
from functools import cache
import hashlib
from itertools import combinations, product
import json

from problem_language import children, chart, observe, term_size

# Minimal two-formal Boolean body containing a binary operation and a negation.
BOOLEAN_BODY_NODES = 4
# Minimal slot count that allows a joint choice to differ from greedy.
BOOLEAN_SLOTS = 2
# Two binary applications to three leaves, or one unary inside a binary application.
BOOLEAN_SURFACE_NODES = 5
# Each of the two possible calls expands by one node.
BOOLEAN_BANK_NODES = BOOLEAN_SURFACE_NODES + BOOLEAN_SLOTS


def canonical(value):
    return (json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True,
                       allow_nan=False) + "\n").encode("ascii")


def digest(value):
    return hashlib.sha256(value).hexdigest()


def canonical_pair(definitions):
    ordered = sorted(definitions, key=lambda d: canonical([d["args"], d["result"], d["body"]]))
    return tuple({**d, "id": f"f{i}"} for i, d in enumerate(ordered))


def boolean_pairs():
    grammar = {"operators": ["and", "or", "not"], "literals": [], "definitions": []}
    _, shell = chart(grammar, ["Bool", "Bool"], formal=True)
    rows = tuple(product((False, True), repeat=BOOLEAN_SLOTS))

    def formals(n):
        if n[0] == "arg":
            return {n[1]}
        return set().union(*(formals(c) for c in children(n)))

    pool = canonical_pair([
        {"args": ["Bool", "Bool"], "result": "Bool", "body": n}
        for n in shell("Bool", BOOLEAN_BODY_NODES) if len(formals(n)) == BOOLEAN_SLOTS])
    vectors = {d["id"]: tuple(observe(d["body"], row) for row in rows) for d in pool}
    pairs = [canonical_pair((a, b)) for a, b in combinations(pool, BOOLEAN_SLOTS)
             if vectors[a["id"]] != vectors[b["id"]]]
    return pool, pairs


def compressor(definitions):
    """Tropical tree DP with ordered witnesses and repeated-formal unification."""
    def match(pattern, node, actuals):
        if pattern[0] == "arg":
            return actuals.setdefault(pattern[1], node) == node
        if pattern[0] == "Int":
            return pattern == node
        return pattern[0] == node[0] and len(pattern) == len(node) and all(
            match(p, n, actuals) for p, n in zip(children(pattern), children(node)))

    @cache
    def best(key):
        node = json.loads(key)
        sub = [best(canonical(c)) for c in children(node)]
        winner = (1 + sum(pair[0] for pair in sub),
                  [node[0], *(pair[1] for pair in sub)] if sub else node)
        for d in definitions:
            if d["body"][0] == "arg":
                continue  # A zero-information wrapper strictly increases cost.
            actuals = {}
            if match(d["body"], node, actuals):
                args = [best(canonical(actuals[i])) for i in range(len(d["args"]))]
                candidate = (1 + sum(pair[0] for pair in args),
                             ["call", d["id"], *(pair[1] for pair in args)])
                if candidate[0] < winner[0]:
                    winner = candidate
        return winner

    return best


def minimum_surface(root, definitions):
    return compressor(definitions)(canonical(root))


def score(library, bank, cut):
    best = compressor(library)
    fitting = [min((best(canonical(root))[0] for root in roots), default=cut + 1)
               for roots in bank]
    values = [size for size in fitting if size <= cut]
    return (-len(values), sum(values), sum(term_size(d["body"]) for d in library), canonical(library))


def choose(libraries, bank, cut):
    """Condition by the first slot and bound support with the union of admissible extensions."""
    groups = {}
    for library in libraries:
        groups.setdefault(canonical(library[0]), []).append(library)
    winner, best = None, None
    for variants in groups.values():
        all_words = canonical_pair(list({canonical([d["args"], d["result"], d["body"]]): d
                                         for lib in variants for d in lib}.values()))
        if best is not None and score(all_words, bank, cut)[0] > best[0]:
            continue
        for candidate in variants:
            rank = score(candidate, bank, cut)
            if best is None or rank < best:
                winner, best = candidate, rank
    return winner


def greedy(pool, allowed, bank, cut):
    winner = []
    for _ in range(BOOLEAN_SLOTS):
        options = [canonical_pair([*winner, d]) for d in pool if all(
            d["body"] != w["body"] for w in winner)]
        options = [p for p in options if any(all(any(a["body"] == b["body"] for b in q)
                                                  for a in p) for q in allowed)]
        if not options:
            return None
        winner = min(options, key=lambda pair: score(pair, bank, cut))
    return tuple(winner)


def random_order(libraries, seed):
    return sorted(libraries, key=lambda lib: (digest(canonical([seed, digest(canonical(lib))])),
                                             digest(canonical(lib))))


def development_bank(base, profile, feedback, root_allowance, node_cut):
    """Only generated core terms and labels from the development protocol enter the bank."""
    from problem_language import terms
    kinds = [p["domain"]["kind"] for p in profile["ports"]]
    language = {**base, "grammar": {**base["grammar"], "surface_nodes": node_cut}}
    authorized = [r["confirmed"] for r in feedback if r.get("confirmed")]
    roots = [[] for _ in authorized]
    stats = {"roots": 0, "observations": 0}
    for root in terms(language, kinds, root_allowance):
        stats["roots"] += 1
        observations = {}
        for index, labels in enumerate(authorized):
            for label in labels:
                row = tuple(label["input"])
                if row not in observations:
                    observations[row] = observe(root, row)
                    stats["observations"] += 1
                if observations[row] != ("value", label["required"]):
                    break
            else:
                roots[index].append(root)
    return roots, stats
