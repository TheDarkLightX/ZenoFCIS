"""Opt-in synthesis from the issued four-port Boolean family templates."""

import argparse
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from functools import cache
from itertools import product
import os
from pathlib import Path
import sys
from types import MappingProxyType

from language_verdict.wire import DOCUMENT_BYTES, Refusal, canonical, decode, digest, require
from problem_language import ORDER, PROFILE, SCHEMA, children, compositions, term_size


TEMPLATE_ROOT = Path(__file__).resolve().with_name("language_templates")
TEMPLATE_PINS = MappingProxyType({
    "copy_sync": "b6823090cc3b07f820f2d5cf456914f23f2eac5b16dc857c88bf7cfee4239d75",
    "selector": "c77be72135014161df0ba87fcd45e34bb72b25b1f44bc20a9a9e1b9a1a28efcc",
})
OPERATORS = ("and", "or", "not")
BOOL = "Bool"

# Run `python3 -B integrations/zal/language_selection.py derive --family copy_sync
# --family selector` to enumerate minimum bodies by Boolean function and fold
# every singleton through the issued surface cut. Copy coverage first grows at
# 8 nodes and selector coverage at 4. Both first reach all keys at 8 nodes,
# with 2 formals. Synthesis uses this full-coverage point in (nodes, formals).
FAMILY_WORD_BOUNDS = MappingProxyType({"copy_sync": (8, 2), "selector": (8, 2)})

# The issued slot signatures have 2 and 3 formals. The larger signature gives
# the alternative words in the derivation. Unary words are included to check
# minimality, since unary identity and negation are already available.


@dataclass
class _SelectionReads:
    allowed: frozenset
    denied: str | None = None
    observed: bool = False


_ACTIVE_READS = ContextVar("language_selection_reads", default=None)
_AUDIT_PROBE = "zal.language_selection.custody"


def _audit_selection(event, args):
    reads = _ACTIVE_READS.get()
    if reads is None:
        return
    if event == _AUDIT_PROBE:
        reads.observed = True
        return
    if event == "open":
        path, _, flags = args
        if isinstance(path, bytes):
            path = os.fsdecode(path)
        if (path in reads.allowed and flags & os.O_ACCMODE == os.O_RDONLY
                and not flags & (os.O_CREAT | os.O_TRUNC)):
            return
        reads.denied = f"unauthorized selection input: {path}"
    elif event in {"os.listdir", "os.scandir", "subprocess.Popen", "os.system",
                   "os.posix_spawn", "os.exec", "os.fork", "socket.__new__"}:
        reads.denied = f"unauthorized selection input operation: {event}"
    else:
        return
    raise Refusal(reads.denied)


sys.addaudithook(_audit_selection)


@contextmanager
def _custody(paths):
    require(_ACTIVE_READS.get() is None, "nested selection custody", "policy-refused")
    reads = _SelectionReads(frozenset(map(os.fspath, paths)))
    token = _ACTIVE_READS.set(reads)
    try:
        sys.audit(_AUDIT_PROBE)
        require(reads.observed, "selection custody hook unavailable", "policy-refused")
        yield
    finally:
        _ACTIVE_READS.reset(token)
        if reads.denied is not None:
            raise Refusal(reads.denied)


def _read_template(path, family):
    require(path.resolve() == path, f"template path redirects: {family}", "policy-refused")

    def opener(name, flags):
        return os.open(name, flags | os.O_NOFOLLOW | os.O_NONBLOCK)

    try:
        with open(path, "rb", opener=opener) as source:
            raw = source.read(DOCUMENT_BYTES + 1)
    except OSError as error:
        raise Refusal(f"cannot read issued template: {family}") from error
    require(len(raw) <= DOCUMENT_BYTES, f"issued template exceeds the document ceiling: {family}",
            "outside-profile")
    pin = digest(raw)
    require(pin == TEMPLATE_PINS[family], f"issued template digest differs: {family}", "policy-refused")
    return decode(raw), {"family": family, "path": f"{TEMPLATE_ROOT.name}/{path.name}", "sha256": pin}


@contextmanager
def _issued_templates(families):
    require(type(families) in (list, tuple), "families must be an ordered list", "policy-refused")
    families = tuple(families)
    require(families and all(type(f) is str and f in TEMPLATE_PINS for f in families),
            "select at least one issued family", "policy-refused")
    require(len(families) == len(set(families)), "duplicate selection family", "policy-refused")
    families = tuple(sorted(families))
    paths = tuple(TEMPLATE_ROOT / f"{f}.json" for f in families)
    with _custody(paths):
        templates, pins = zip(*(_read_template(p, f) for p, f in zip(paths, families)))
        yield templates, pins


def _cap(value, bound, name):
    if value is None:
        return bound
    require(type(value) is int and 0 < value <= bound, f"{name} cap must be within 1..{bound}",
            "policy-refused")
    return value


def boolean_language(definitions, cut):
    return {"schema": SCHEMA, "profile": PROFILE, "types": [BOOL], "literals": [],
            "operators": list(OPERATORS), "definitions": list(definitions),
            "grammar": {"start": BOOL, "surface_nodes": cut, "order": ORDER}}


def _ports(count):
    return tuple(sum(1 << row for row in range(1 << count) if row & (1 << bit))
                 for bit in reversed(range(count)))


def _mask(count):
    return (1 << (1 << count)) - 1


def _depends(vector, formals):
    rows = range(1 << formals)
    return all(any((vector >> row ^ vector >> (row ^ (1 << i))) & 1 for row in rows)
               for i in range(formals))


def _word_candidates(body_nodes, formal_cap):
    """One canonical minimum body per truth table that uses every formal."""
    pool = []
    for arity in range(1, formal_cap + 1):
        mask = _mask(arity)
        leaves = {v: ["arg", i] for i, v in enumerate(_ports(arity))}
        minima = dict(leaves)
        by_size = {1: leaves}
        for size in range(2, body_nodes + 1):
            fresh = {}

            def add(vector, tree):
                if vector not in minima and (vector not in fresh or tree < fresh[vector]):
                    fresh[vector] = tree

            for vector, tree in by_size[size - 1].items():
                add(vector ^ mask, ["not", tree])
            for left_size, right_size in compositions(size - 1, 2):
                for (a, left), (b, right) in product(by_size[left_size].items(),
                                                      by_size[right_size].items()):
                    add(a & b, ["and", left, right])
                    add(a | b, ["or", left, right])
            by_size[size] = fresh
            minima.update(fresh)
        for size, trees in by_size.items():
            for vector, body in trees.items():
                if _depends(vector, arity):
                    word = {"id": "f0", "args": [BOOL] * arity, "result": BOOL, "body": body}
                    pool.append((size, word))
    return tuple(pool)


def _word_value(body, mask):
    """Compile a core-only body to a bitwise function on complete truth vectors."""
    tag = body[0]
    if tag == "arg":
        index = body[1]
        return lambda args: args[index]
    left = _word_value(body[1], mask)
    if tag == "not":
        return lambda args: left(args) ^ mask
    right = _word_value(body[2], mask)
    if tag == "and":
        return lambda args: left(args) & right(args)
    return lambda args: left(args) | right(args)


def _reachable(ports, cut, words, wanted):
    """Min-plus closure by surface size, quotiented by complete Boolean tables.

    A shortest witness needs only shortest representatives of its children.
    Its first occurrence therefore lies in the first shell that adds its table.
    """
    mask = _mask(ports)
    first = frozenset(_ports(ports))
    shells = {1: first}
    reached = set(first)
    compiled = [(len(word["args"]), _word_value(word["body"], mask)) for word in words]
    for size in range(2, cut + 1):
        if wanted <= reached:
            break
        fresh = {v ^ mask for v in shells[size - 1]}
        for left, right in compositions(size - 1, 2):
            if left <= right:
                fresh.update(a & b for a, b in product(shells[left], shells[right]))
                fresh.update(a | b for a, b in product(shells[left], shells[right]))
        for arity, apply in compiled:
            for sizes in compositions(size - 1, arity):
                fresh.update(map(apply, product(*(shells[n] for n in sizes))))
        fresh.difference_update(reached)
        shells[size] = fresh
        reached.update(fresh)
    return wanted & reached


def _score_library(templates, definitions):
    wanted = {v for template in templates for _, _, v in template["keys"]}
    profile = templates[0]
    reached = _reachable(profile["ports"], profile["surface_nodes"], definitions, wanted)
    return {t["family"]: sum(v in reached for _, _, v in t["keys"]) for t in templates}


def choose(families, *, body_cap=None, formal_cap=None):
    """Synthesize the best empty or singleton library on the selected templates."""
    with _issued_templates(families) as (templates, pins):
        issued = [FAMILY_WORD_BOUNDS[t["family"]] for t in templates]
        body_nodes = _cap(body_cap, max(n for n, _ in issued), "body")
        formals = _cap(formal_cap, max(a for _, a in issued), "formal")
        bounds = {"body_nodes": body_nodes, "formals": formals}
        cut = templates[0]["surface_nodes"]
        base = _score_library(templates, ())
        maximum = sum(len(t["keys"]) for t in templates)
        selected, coverage = (), base
        best = (0, 0, canonical(selected))
        for size, word in _word_candidates(body_nodes, formals):
            if sum(coverage.values()) == maximum and size > best[1]:
                continue  # Full coverage and a smaller body already win.
            library = (word,)
            counts = _score_library(templates, library)
            gain = sum(counts.values()) - sum(base.values())
            rank = (-gain, size, canonical(library))
            if rank < best:
                selected, coverage, best = library, counts, rank
        inputs = {"templates": list(pins), "word_bounds": dict(bounds),
                  "library_shape": "empty-or-singleton",
                  "base_language": boolean_language((), cut)}
        return {"schema": "zal/problem-language-selection/1",
                "inputs": inputs, "input_sha256": digest(canonical(inputs)), "word_bounds": bounds,
                "gain": -best[0], "language": boolean_language(selected, cut),
                "coverage": {t["family"]: {"base": base[t["family"]],
                                           "extended": coverage[t["family"]],
                                           "keys": len(t["keys"])} for t in templates}}


def derive(families):
    """Enumerate first gain, full coverage and all words at the larger signature."""
    with _issued_templates(families) as (templates, pins):
        base = _score_library(templates, ())
        families = {}
        body_nodes = max(FAMILY_WORD_BOUNDS[t["family"]][0] for t in templates)
        formals = max(n for t in templates for n in t["word_formals"])
        words = [(size, w, _score_library(templates, (w,)))
                 for size, w in _word_candidates(body_nodes, formals)]
        for template in templates:
            name = template["family"]
            total = len(template["keys"])
            counts = [(size, len(word["args"]), word["body"], coverage[name])
                      for size, word, coverage in words]
            gain = min(((size, arity) for size, arity, _, n in counts if n > base[name]), default=None)
            full = min(((size, arity) for size, arity, _, n in counts if n == total), default=None)
            require(gain is not None and full is not None,
                    f"template coverage did not validate its issued bound: {name}", "policy-refused")
            families[name] = {
                "keys": total, "base": base[name],
                "first_gain": dict(zip(("body_nodes", "formals"), gain)),
                "first_full": dict(zip(("body_nodes", "formals"), full)),
                "max_coverage_by_body_nodes": {
                    size: max([base[name], *(n for s, _, _, n in counts if s <= size)])
                    for size in range(1, body_nodes + 1)},
                "three_formal_words": [
                    {"body_nodes": size, "body": body, "coverage": n}
                    for size, arity, body, n in sorted(counts) if arity == max(template["word_formals"])],
            }
        return {"inputs": list(pins), "families": families}


def development_compression_score(library, bank, cut):
    """Frozen generator's score over the supplied development bank and cut."""
    def match(pattern, node, actuals):
        if pattern[0] == "arg":
            return actuals.setdefault(pattern[1], node) == node
        if pattern[0] == "Int":
            return pattern == node
        return pattern[0] == node[0] and len(pattern) == len(node) and all(
            match(p, n, actuals) for p, n in zip(children(pattern), children(node)))

    @cache
    def best(key):
        node = decode(key)
        winner = 1 + sum(best(canonical(c)) for c in children(node))
        for word in library:
            actuals = {}
            if word["body"][0] != "arg" and match(word["body"], node, actuals):
                cost = 1 + sum(best(canonical(actuals[i])) for i in range(len(word["args"])))
                winner = min(winner, cost)
        return winner

    sizes = [min((best(canonical(root)) for root in roots), default=cut + 1) for roots in bank]
    fitting = [size for size in sizes if size <= cut]
    return (-len(fitting), sum(fitting), sum(term_size(w["body"]) for w in library), canonical(library))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest="mode", required=True)
    for mode in ("choose", "derive"):
        command = modes.add_parser(mode)
        command.add_argument("--family", action="append", choices=TEMPLATE_PINS, required=True)
        if mode == "choose":
            command.add_argument("--body-cap", type=int)
            command.add_argument("--formal-cap", type=int)
    args = parser.parse_args()
    try:
        result = (choose(args.family, body_cap=args.body_cap, formal_cap=args.formal_cap)
                  if args.mode == "choose" else derive(args.family))
    except Refusal as error:
        parser.exit(2, f"{error.status}: {error}\n")
    sys.stdout.buffer.write(canonical(result))


if __name__ == "__main__":
    main()
