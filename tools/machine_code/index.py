"""Component index: find checked kernels whose specification computes what a problem asks, before any search.

Each library kernel is keyed by its profile family, target, input and result counts, and a behaviour signature: the
values its specification gives on a fixed set of probe input vectors. Two specifications with different signatures
differ on some probe, so a different signature rules a kernel out exactly. An equal signature proves nothing: each
candidate goes to the independent checker against the query's own specification, and only an `equivalent` verdict
makes it a hit. The checker admits only palette instructions, so a candidate is checked twice when needed:

- with the kernel's own palette (and at least its length), which decides whether the query's specification equals
  the kernel's: a hit gives a checked kernel and its cost for that specification, under the kernel's palette and
  length, not necessarily the query's;
- with the query's own palette and length, which decides whether the kernel is directly a candidate of the query
  (`in_palette`), usable as a search incumbent.

The lookup's status says which kind it found: `in-palette`, `specification-only` (a checked kernel for the
specification whose bytes the query's own checker refuses: outside its palette or length), `query-unresolved` (the
check against the query itself was inconclusive for every hit) or `no-hit`. Each hit carries both verdicts and the
palette and length each was given; a candidate whose specification check was inconclusive is listed as unresolved,
not refuted.

Indexed: profiles 1 and 2 and their budget versions (register kernels). Memory kernels and profile 4 are not indexed.
"""
from __future__ import annotations

from .costs import VALUES as COSTS

import hashlib
import json
from pathlib import Path

from . import profile2, session
from .model import SCHEMA as SCHEMA1, canonical, evaluate as evaluate1, family, is_v4, read_json

KERNEL_SCHEMA = "zeno-fcis/machine-kernel/1"
MASK = (1 << 64) - 1
# Words where word arithmetic changes behaviour: zero, one, small values, the sign boundary, all ones and alternating
# bit patterns. Each is tried in every input position.
EDGE_WORDS = (0, 1, 2, 3, 7, 63, 64, (1 << 63) - 1, 1 << 63, (1 << 63) + 1, MASK - 1, MASK,
              0x5555555555555555, 0xAAAAAAAAAAAAAAAA, 0x00000000FFFFFFFF, 0xFFFFFFFF00000000)
# The other inputs while one input takes an edge word: an arbitrary word with mixed bits.
MIDDLE_WORD = 0x0123456789ABCDEF
# Pseudo-random vectors beyond the edges. The count only changes how many candidates reach the checker, never a
# verdict; the cost of evaluating a specification on every probe grows with the specification's size.
RANDOM_VECTORS = COSTS["INDEX_PROBES"]
RANDOM_SEED = 0x9E3779B97F4A7C15


def _splitmix(state):
    while True:
        state = (state + 0x9E3779B97F4A7C15) & MASK
        z = state
        z = ((z ^ (z >> 30)) * 0xBF58476D1CE4E5B9) & MASK
        z = ((z ^ (z >> 27)) * 0x94D049BB133111EB) & MASK
        yield z ^ (z >> 31)


def probes(count: int) -> list:
    """The fixed probe vectors for `count` inputs: each edge word in each position, every input equal to each edge
    word, and RANDOM_VECTORS pseudo-random vectors."""
    vectors = []
    for position in range(count):
        for word in EDGE_WORDS:
            vectors.append(tuple(word if k == position else MIDDLE_WORD for k in range(count)))
    vectors += [tuple([word] * count) for word in EDGE_WORDS]
    stream = _splitmix(RANDOM_SEED)
    vectors += [tuple(next(stream) for _ in range(count)) for _ in range(RANDOM_VECTORS)]
    return list(dict.fromkeys(vectors))


def _outputs(problem: dict) -> tuple:
    """(input names, output expressions, evaluator) of a profile-1 or profile-2 problem."""
    if family(problem) == SCHEMA1:
        return ("x", "y"), [problem["expression"]], lambda e, env: evaluate1(e, env["x"], env["y"])
    return tuple(problem["inputs"]), list(problem["outputs"]), profile2.evaluate


def key(problem: dict):
    """(family, target, inputs, results, signature) for an indexable problem, or None."""
    if is_v4(problem) or family(problem) not in (SCHEMA1, profile2.SCHEMA):
        return None
    names, outputs, evaluator = _outputs(problem)
    values = []
    for vector in probes(len(names)):
        env = dict(zip(names, vector))
        values.append([evaluator(expr, env) for expr in outputs])
    signature = hashlib.sha256(canonical(values)).hexdigest()
    return family(problem), problem["target"], len(names), len(outputs), signature


def entries(directories) -> list:
    """(path, entry) for every kernel file in the directories, sorted by path."""
    found = []
    for directory in directories:
        for path in sorted(Path(directory).glob("*.json")):
            value = read_json(path)
            if isinstance(value, dict) and value.get("schema") == KERNEL_SCHEMA:
                found.append((path, value))
    return found


def lookup(problem: dict, directories, timeout_ms: int =COSTS["SOLVER_MS"]) -> dict:
    """Hits for `problem` among the kernels in `directories`; every hit is a checker verdict.

    Status `in-palette` when some hit is equivalent under the query's own palette and length; `specification-only`
    when no hit is, and the query's checker refuses some hit's bytes (outside its palette or length);
    `query-unresolved` when every hit's check against the query itself was inconclusive; `no-hit`."""
    problem = session._validated(problem)
    wanted = key(problem)
    if wanted is None:
        return {"status": "not-indexed", "reason": "only profile-1 and profile-2 register problems are indexed",
                "hits": [], "authority": "none"}
    candidates = [(path, entry) for path, entry in entries(directories) if key(entry["problem"]) == wanted]
    hits, refuted, unresolved = [], [], []
    for path, entry in candidates:
        code = bytes.fromhex(entry["code_hex"])
        length = entry["cost"]["instructions"]
        widened = dict(problem, grammar=entry["problem"]["grammar"],
                       max_instructions=max(problem["max_instructions"], length))
        verdict = session._checker(widened).check(widened, code, timeout_ms)
        if verdict["status"] != "equivalent":
            (unresolved if verdict["status"] == "inconclusive" else refuted).append(
                {"name": entry["name"], "status": verdict["status"], "reason": verdict.get("reason")})
            continue
        direct = session._checker(problem).check(problem, code, timeout_ms)
        hits.append({"name": entry["name"], "path": str(path), "code_hex": entry["code_hex"], "cost": verdict["cost"],
                     "in_palette": direct["status"] == "equivalent",
                     # Both verdicts, each with the problem it was given.
                     "specification_verdict": {"status": verdict["status"], "palette": "the kernel's",
                                               "max_instructions": widened["max_instructions"]},
                     "query_verdict": {"status": direct["status"], "reason": direct.get("reason"),
                                       "palette": "the query's", "max_instructions": problem["max_instructions"]}})
    hits.sort(key=lambda hit: (not hit["in_palette"], hit["cost"][problem["objective"]], hit["name"]))
    query = {hit["query_verdict"]["status"] for hit in hits}
    status = ("no-hit" if not hits else "in-palette" if "equivalent" in query
              else "query-unresolved" if query == {"inconclusive"} else "specification-only")
    return {"status": status, "candidates": len(candidates), "hits": hits,
            "refuted_candidates": refuted, "unresolved_candidates": unresolved, "probes": len(probes(wanted[2])),
            "scope": "every hit computes the query's specification (checker, under the kernel's palette and length); "
                     "only an in_palette hit is a candidate of the query itself",
            "authority": "none"}


if __name__ == "__main__":  # python3 -B -m tools.machine_code.index PROBLEM.json DIR...
    import sys
    print(json.dumps(lookup(read_json(Path(sys.argv[1])), sys.argv[2:]), indent=1))
