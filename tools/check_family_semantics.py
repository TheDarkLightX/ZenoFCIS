#!/usr/bin/env python3
"""Brute-force check of questions asked over a family of candidates, on finite domains.

Part 1 restates the four certificate words over a family from the sentences of
`meta_gate.MEANINGS` and checks the decision table for every family test. Part 2 takes the
family of common optima of two or three models and checks the rule-restriction statements.
Lean proves the statements (`MetaKernel.Family`); this asks whether the Lean definitions say
what the sentences say.
"""
import argparse
import itertools
import json
import os
from pathlib import Path
import random
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'integrations' / 'zal'))
import check_meta_gate_semantics as base  # noqa: E402  (the single-score answers and shapes)
import meta_gate  # noqa: E402

CELLS = list(itertools.product(meta_gate.QUESTIONS, meta_gate.CERTIFICATES, meta_gate.SHAPES))


def certificate_in(kind, score, family, xs, ys):
    """The certificate sentence read over a family: only dropped family members matter, and only
    retained family members stand for them."""
    dropped = [x for x in xs if x not in ys and x in family]
    kept = [y for y in ys if y in family]
    inside = all(y in xs for y in ys)
    if kind == 'weak':
        return inside and all(any(score[y] <= score[x] for y in kept) for x in dropped)
    if kind == 'strict':
        return inside and all(any(score[y] < score[x] for y in kept) for x in dropped)
    if kind == 'exact-replay':
        return ys == xs
    return set(ys) == set(xs)


def table_run(instances):
    violations = {cell: 0 for cell in CELLS}
    count = 0
    for score, family, xs, ys in instances:
        count += 1
        values = sorted(set(score.values()))
        thresholds = [values[0] - 1, *values, values[-1] + 1]
        holds = {c: certificate_in(c, score, family, xs, ys) for c in meta_gate.CERTIFICATES}
        shaped = {s: base.shape(s, xs, ys) for s in meta_gate.SHAPES}
        fx, fy = [x for x in xs if x in family], [y for y in ys if y in family]
        kept = {q: base.preserved(q, score, fx, fy, thresholds) for q in meta_gate.QUESTIONS}
        for q, c, s in CELLS:
            violations[(q, c, s)] += holds[c] and shaped[s] and not kept[q]
    return count, violations


def table_exhaustive():
    candidates = (0, 1, 2)
    lists = [list(t) for n in range(4) for t in itertools.product(candidates, repeat=n)]
    families = [set(c for c in candidates if mask >> c & 1) for mask in range(8)]
    for values in itertools.product((0, 1), repeat=3):
        score = dict(zip(candidates, values))
        for family in families:
            for xs in lists:
                for ys in lists:
                    yield score, family, xs, ys


def table_held_out(rng, total):
    for score, xs, ys in base.held_out(rng.getrandbits(60), total):
        yield score, {c for c in score if rng.random() < 0.5}, xs, ys


def commons(models, xs, reference):
    """Members of `xs` that score the least, among `reference`, in every model."""
    if not reference:
        return []
    least = [min(m[r] for r in reference) for m in models]
    return [x for x in xs if all(m[x] == low for m, low in zip(models, least))]


def common_run(instances):
    out = {'instances': 0, 'filters_keeping_every_common_optimum': 0, 'criterion_exceptions': 0,
           'count_criterion_exceptions': 0, 'question_exceptions': 0, 'own_optima_differ': 0}
    for models, xs, keep in instances:
        out['instances'] += 1
        ys = [x for x in xs if x in keep]
        original = commons(models, xs, xs)
        retained = commons(models, ys, xs)          # read against the optima of the original list
        keeps_all = all(x in keep for x in original)
        out['filters_keeping_every_common_optimum'] += keeps_all
        out['criterion_exceptions'] += (retained == original) != keeps_all
        out['count_criterion_exceptions'] += (len(retained) == len(original)) != keeps_all
        if keeps_all:
            zero = {x: 0 for x in set(xs)} or {0: 0}
            if not all(base.preserved(q, zero, original, retained, [-1, 0, 1]) for q in meta_gate.QUESTIONS):
                out['question_exceptions'] += 1
            out['own_optima_differ'] += commons(models, ys, ys) != original
    return out


def common_exhaustive():
    candidates = (0, 1, 2)
    lists = [list(t) for n in range(4) for t in itertools.product(candidates, repeat=n)]
    scores = [dict(zip(candidates, v)) for v in itertools.product((0, 1), repeat=3)]
    for first in scores:
        for second in scores:
            for xs in lists:
                for mask in range(8):
                    yield [first, second], xs, {c for c in candidates if mask >> c & 1}


def common_held_out(rng, total):
    candidates = list(range(5))
    for _ in range(total):
        models = [{c: rng.randint(-2, 2) for c in candidates} for _ in range(rng.choice((2, 3)))]
        xs = [rng.choice(candidates) for _ in range(rng.randint(0, 6))]
        yield models, xs, {c for c in candidates if rng.random() < 0.6}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', type=Path, required=True)
    parser.add_argument('--seed', type=int, help='held-out seed; drawn from the operating system when absent')
    args = parser.parse_args()
    seed = args.seed if args.seed is not None else int.from_bytes(os.urandom(8), 'big')
    rng = random.Random(seed)
    admitted = {cell: meta_gate.certificate_serves(*cell) for cell in CELLS}
    d1_count, d1 = table_run(table_exhaustive())
    d2_count, d2 = table_run(table_held_out(rng, 20000))
    c1, c2 = common_run(common_exhaustive()), common_run(common_held_out(rng, 20000))
    failures = []
    for cell in CELLS:
        if admitted[cell] and (d1[cell] or d2[cell]):
            failures.append(f'admitted combination violated over a family: {cell}')
        if not admitted[cell] and not d1[cell]:
            failures.append(f'refused combination has no violation in D1: {cell}')
    for name, part in (('D1', c1), ('D2', c2)):
        for key in ('criterion_exceptions', 'count_criterion_exceptions', 'question_exceptions'):
            if part[key]:
                failures.append(f'common optima, {name}: {key} = {part[key]}')
    if not c1['own_optima_differ']:
        failures.append('the unsafe baseline (own optima of the kept list) did not fail')
    summary = {'schema': 'zeno-fcis/family-semantics/1', 'held_out_seed': seed,
               'table': {'d1_instances': d1_count, 'd2_instances': d2_count,
                         'admitted_violations': sum(d1[c] + d2[c] for c in CELLS if admitted[c]),
                         'least_refused_d1_violations': min(d1[c] for c in CELLS if not admitted[c])},
               'common_optima': {'d1': c1, 'd2': c2}, 'failures': failures}
    args.out.write_text(json.dumps(summary, indent=1) + '\n')
    print(json.dumps(summary['table']), json.dumps({'d1': c1, 'd2': c2}), 'seed', seed)
    if failures:
        raise SystemExit('family semantic check failed: ' + '; '.join(failures[:4]))
    print('PASS: finite checked on D1 (exhaustive) and D2 (held-out)')


if __name__ == '__main__':
    main()
