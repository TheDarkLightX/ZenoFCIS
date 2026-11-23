#!/usr/bin/env python3
"""Brute-force check that the certificate table means what its English says, on finite domains.

The seven answers, four certificates and two shapes are restated here from the English of
SPEC-META-FEATURES-20261123 and the owner's Prune.lean README, not from the Lean definitions.
For each admitted combination no instance may satisfy the certificate and the shape and change
the answer; for each refused combination some instance of the exhaustive domain must.
"""
import argparse
import itertools
import json
import os
from pathlib import Path
import random
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'integrations' / 'zal'))
import meta_gate  # noqa: E402


def minimizers(score, xs):
    if not xs:
        return []
    least = min(score[x] for x in xs)
    return [x for x in xs if score[x] == least]


def optima(score, xs):
    return set(minimizers(score, xs))


def certificate(kind, score, xs, ys):
    dropped = [x for x in xs if x not in ys]
    inside = all(y in xs for y in ys)
    if kind == 'weak':
        return inside and all(any(score[y] <= score[x] for y in ys) for x in dropped)
    if kind == 'strict':
        return inside and all(any(score[y] < score[x] for y in ys) for x in dropped)
    if kind == 'exact-replay':
        return ys == xs
    if kind == 'full-enumeration':
        return set(ys) == set(xs)
    raise ValueError(kind)


def shape(kind, xs, ys):
    if kind == 'set-level':
        return True
    kept = set(ys)  # a filter by a test on candidates keeps every occurrence of each kept candidate
    return ys == [x for x in xs if x in kept]


def preserved(question, score, xs, ys, thresholds):
    if question == 'one-optimum':
        return optima(score, ys) <= optima(score, xs) and (not xs or bool(ys))
    if question == 'all-ties':
        return optima(score, ys) == optima(score, xs)
    if question == 'ordered-minimizers':
        return minimizers(score, ys) == minimizers(score, xs)
    if question == 'count':
        return len(minimizers(score, ys)) == len(minimizers(score, xs))
    if question == 'witness-identity':
        return minimizers(score, ys)[:1] == minimizers(score, xs)[:1]
    if question == 'existence':
        return bool(ys) == bool(xs)
    if question == 'bound':
        lower = all(all(b <= score[x] for x in xs) for b in thresholds if all(b <= score[y] for y in ys))
        upper = all(any(score[x] <= b for x in xs) for b in thresholds if any(score[y] <= b for y in ys))
        return lower and upper
    raise ValueError(question)


CELLS = list(itertools.product(meta_gate.QUESTIONS, meta_gate.CERTIFICATES, meta_gate.SHAPES))


def run(instances):
    """Violations per combination: instances that satisfy certificate and shape and change the answer."""
    violations = {cell: 0 for cell in CELLS}
    first = {}
    count = 0
    for score, xs, ys in instances:
        count += 1
        values = sorted(set(score.values()))
        thresholds = [values[0] - 1, *values, values[-1] + 1]
        holds = {c: certificate(c, score, xs, ys) for c in meta_gate.CERTIFICATES}
        shaped = {s: shape(s, xs, ys) for s in meta_gate.SHAPES}
        kept = {q: preserved(q, score, xs, ys, thresholds) for q in meta_gate.QUESTIONS}
        for cell in CELLS:
            q, c, s = cell
            if holds[c] and shaped[s] and not kept[q]:
                violations[cell] += 1
                first.setdefault(cell, {'score': score, 'original': xs, 'retained': ys})
    return count, violations, first


def exhaustive():
    candidates = (0, 1, 2)
    lists = [list(t) for n in range(4) for t in itertools.product(candidates, repeat=n)]
    for values in itertools.product((0, 1), repeat=len(candidates)):
        score = dict(zip(candidates, values))
        for xs in lists:
            for ys in lists:
                yield score, xs, ys


def held_out(seed, total):
    rng = random.Random(seed)
    candidates = list(range(5))
    for index in range(total):
        score = {c: rng.randint(-3, 3) for c in candidates}
        xs = [rng.choice(candidates) for _ in range(rng.randint(0, 6))]
        if index % 2:
            ys = [rng.choice(candidates) for _ in range(rng.randint(0, 6))]
        else:
            move = rng.choice(('filter', 'reorder', 'duplicate', 'same'))
            if move == 'filter':
                keep = {c for c in candidates if rng.random() < 0.6}
                ys = [x for x in xs if x in keep]
            elif move == 'reorder':
                ys = xs[:]
                rng.shuffle(ys)
            elif move == 'duplicate':
                ys = xs + xs[:rng.randint(0, len(xs))]
            else:
                ys = xs[:]
        yield score, xs, ys


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', type=Path, required=True)
    parser.add_argument('--seed', type=int, help='held-out seed; drawn from the operating system when absent')
    args = parser.parse_args()
    seed = args.seed if args.seed is not None else int.from_bytes(os.urandom(8), 'big')
    admitted = {cell: meta_gate.certificate_serves(*cell) for cell in CELLS}
    d1_count, d1, d1_first = run(exhaustive())
    d2_count, d2, _ = run(held_out(seed, 20000))
    failures = []
    for cell in CELLS:
        if admitted[cell] and (d1[cell] or d2[cell]):
            failures.append({'cell': cell, 'kind': 'admitted combination violated', 'd1': d1[cell], 'd2': d2[cell]})
        if not admitted[cell] and not d1[cell]:
            failures.append({'cell': cell, 'kind': 'refused combination has no violation in D1'})
    summary = {'schema': 'zeno-fcis/meta-gate-semantics/1', 'held_out_seed': seed,
               'd1_instances': d1_count, 'd2_instances': d2_count,
               'admitted': sum(admitted.values()), 'refused': len(CELLS) - sum(admitted.values()),
               'rows': [{'question': q, 'certificate': c, 'shape': s, 'admitted': admitted[(q, c, s)],
                         'd1_violations': d1[(q, c, s)], 'd2_violations': d2[(q, c, s)],
                         'first_d1_violation': d1_first.get((q, c, s))} for q, c, s in CELLS],
               'failures': failures}
    args.out.write_text(json.dumps(summary, indent=1) + '\n')
    print(json.dumps({k: summary[k] for k in ('held_out_seed', 'd1_instances', 'd2_instances', 'admitted',
                                              'refused')}), 'failures:', len(failures))
    if failures:
        raise SystemExit('semantic check failed: ' + json.dumps(failures[:3]))
    print('PASS: finite checked on D1 (exhaustive) and D2 (held-out)')


if __name__ == '__main__':
    main()
