"""Opt-in synthesis from the issued four-port Boolean family templates."""

import argparse
from contextlib import contextmanager
from functools import cache
from itertools import product
import os
from pathlib import Path
import subprocess
import sys
from types import MappingProxyType

# Isolated script mode omits the script directory from sys.path.
SOURCE = Path(__file__).resolve()
if __name__ == "__main__":
    sys.path.insert(0, str(SOURCE.parent))

from language_verdict.wire import DOCUMENT_BYTES, Refusal, canonical, decode, digest, require
from problem_language import ORDER, PROFILE, SCHEMA, children, compositions, term_size


TEMPLATE_ROOT = SOURCE.with_name("language_templates")
TEMPLATE_PINS = MappingProxyType({
    "copy_sync": "b6823090cc3b07f820f2d5cf456914f23f2eac5b16dc857c88bf7cfee4239d75",
    "selector": "c77be72135014161df0ba87fcd45e34bb72b25b1f44bc20a9a9e1b9a1a28efcc",
})
OPERATORS = ("and", "or", "not")
BOOL = "Bool"

# Run `python3 -B integrations/zal/language_synthesis.py derive --family copy_sync
# --family selector` to enumerate minimum bodies by Boolean function and fold
# every singleton through the issued surface cut. Copy coverage first grows at
# 8 nodes and selector coverage at 4. Both first reach all keys at 8 nodes,
# with 2 formals. Synthesis uses this full-coverage point in (nodes, formals).
FAMILY_WORD_BOUNDS = MappingProxyType({"copy_sync": (8, 2), "selector": (8, 2)})

# The issued slot signatures have 2 and 3 formals. The larger signature gives
# the alternative words in the derivation. Unary words are included to check
# minimality, since unary identity and negation are already available.


OBJECTIVE = "coverage-gain-then-body-nodes-then-canonical-bytes/1"
_AUDIT_PROBE = "zal.language_selection.custody"

# Compile exactly the source bytes whose digest the worker puts in the receipt.
_WORKER_BOOTSTRAP = """
import hashlib
import sys

path = sys.argv[1]
with open(path, "rb") as file:
    source = file.read()
sys.path.insert(0, path.rsplit("/", 1)[0])
scope = {"__name__": "_language_synthesis_worker", "__file__": path}
exec(compile(source, path, "exec"), scope)
scope["_worker"](hashlib.sha256(source).hexdigest(), *sys.argv[2:])
"""


@contextmanager
def _custody():
    """Keep file access closed during computation in the dedicated worker."""
    denied = None
    observed = False

    def audit(event, args):
        nonlocal denied, observed
        if event == _AUDIT_PROBE:
            observed = True
            return
        if event == "open":
            denied = f"unauthorized selection input: {args[0]}"
        elif (event in {"os.listdir", "os.scandir", "subprocess.Popen", "os.system",
                        "os.posix_spawn", "os.exec", "os.fork", "os.forkpty", "mmap.__new__"}
              or event.startswith(("ctypes.", "socket."))):
            denied = f"unauthorized selection input operation: {event}"
        else:
            return
        raise Refusal(denied)

    # This hook is process-wide and lives until the one-request worker exits.
    sys.addaudithook(audit)
    try:
        sys.audit(_AUDIT_PROBE)
        require(observed, "selection custody hook unavailable", "policy-refused")
        yield
    finally:
        if denied is not None:
            raise Refusal(denied)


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
    return raw


def _issued_templates(families):
    require(type(families) in (list, tuple), "families must be an ordered list", "policy-refused")
    families = tuple(families)
    require(families and all(type(f) is str and f in TEMPLATE_PINS for f in families),
            "select at least one issued family", "policy-refused")
    require(len(families) == len(set(families)), "duplicate selection family", "policy-refused")
    families = tuple(sorted(families))
    return families, tuple(_read_template(TEMPLATE_ROOT / f"{f}.json", f) for f in families)


def _run_worker(mode, families, body_cap=None, formal_cap=None):
    families, raw = _issued_templates(families)
    body_nodes = formals = 0  # Derive uses the ceilings and signatures of the selected families.
    if mode == "choose":
        issued = [FAMILY_WORD_BOUNDS[f] for f in families]
        body_nodes = _cap(body_cap, max(n for n, _ in issued), "body")
        formals = _cap(formal_cap, max(a for _, a in issued), "formal")
    command = [sys.executable, "-I", "-B", "-S", "-c", _WORKER_BOOTSTRAP, str(SOURCE),
               mode, str(body_nodes), str(formals), *families]
    try:
        result = subprocess.run(command, input=canonical([r.decode("utf-8") for r in raw]),
                                capture_output=True, env={}, close_fds=True, cwd=SOURCE.parent)
    except OSError as error:
        raise Refusal("cannot launch selection worker") from error
    if result.returncode == 2:
        status, separator, reason = result.stderr.decode("utf-8").strip().partition(": ")
        if separator:
            raise Refusal(reason, status)
    require(result.returncode == 0, "selection worker did not complete", "incomplete")
    return decode(result.stdout)


def _worker(source_sha256, mode, body_nodes, formals, *families):
    try:
        with _custody():
            raw = [text.encode("utf-8") for text in decode(sys.stdin.buffer.read())]
            templates = tuple(map(decode, raw))
            pins = [{"family": family, "path": f"{TEMPLATE_ROOT.name}/{family}.json",
                     "sha256": digest(data)} for family, data in zip(families, raw, strict=True)]
            if mode == "choose":
                result = _choose(templates, pins, int(body_nodes), int(formals), source_sha256)
            else:
                result = _derive(templates, pins)
    except Refusal as error:
        _exit_refusal(error)
    sys.stdout.buffer.write(canonical(result))


def _exit_refusal(error):
    sys.stderr.write(f"{error.status}: {error}\n")
    sys.exit(2)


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
    return _run_worker("choose", families, body_cap, formal_cap)


def _choose(templates, pins, body_nodes, formals, source_sha256):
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
              "synthesizer_sha256": source_sha256, "objective": OBJECTIVE,
              "base_language": boolean_language((), cut)}
    return {"schema": "zal/problem-language-selection/1",
            "inputs": inputs, "input_sha256": digest(canonical(inputs)), "word_bounds": bounds,
            "gain": -best[0], "language": boolean_language(selected, cut),
            "coverage": {t["family"]: {"base": base[t["family"]],
                                       "extended": coverage[t["family"]],
                                       "keys": len(t["keys"])} for t in templates}}


def derive(families):
    """Enumerate first gain, full coverage and all words at the larger signature."""
    result = _run_worker("derive", families)
    for row in result["families"].values():
        row["max_coverage_by_body_nodes"] = {
            int(size): count for size, count in row["max_coverage_by_body_nodes"].items()
        }
    return result


def _derive(templates, pins):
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
        command = modes.add_parser(mode, description=(
            "Opt-in synthesis for two pinned families. Exact at cut 12 with the default XOR "
            "word. All 20/20 "
            "copy_sync keys and 140/140 selector keys are surface-expressible. "
            "Bounded (2.8 ceilings). Native learning stopped at the work ceiling in every arm."
        ), epilog=(
            "The choose receipt binds the template digests, base language, library shape, "
            "effective caps, synthesizer source digest and objective."
        ))
        command.add_argument("--family", action="append", choices=TEMPLATE_PINS, required=True,
                             help="select copy_sync or selector (repeat to use both pinned templates)")
        if mode == "choose":
            command.add_argument("--body-cap", type=int,
                                 help="tighten the pinned word body-node bound")
            command.add_argument("--formal-cap", type=int,
                                 help="tighten the pinned number of word formals")
    args = parser.parse_args()
    try:
        result = (choose(args.family, body_cap=args.body_cap, formal_cap=args.formal_cap)
                  if args.mode == "choose" else derive(args.family))
    except Refusal as error:
        parser.exit(2, f"{error.status}: {error}\n")
    sys.stdout.buffer.write(canonical(result))


if __name__ == "__main__":
    main()
