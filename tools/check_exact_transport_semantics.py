#!/usr/bin/env python3
"""Check an independent Python reading of exact transport on its finite domains.

Restates from the English what it means for a target list `ys`, scored by `target`, to answer a
question about a source list `xs`, scored by `source`, through a decoder. Lean proves the rule about
its own definitions in `MetaKernel.ExactTransport`. This sweep evaluates the Python reading.
"""
import argparse
import itertools
import json
import os
from pathlib import Path
import random

KINDS = ('one-optimum', 'all-ties', 'ordered-minimizers', 'count', 'witness-identity', 'existence', 'bound')
ORDER_FREE = ('one-optimum', 'all-ties', 'count', 'existence', 'bound')


def minimizers(score, items):
    if not items:
        return []
    least = min(score[x] for x in items)
    return [x for x in items if score[x] == least]


def answers(kind, source, target, decode, xs, ys):
    """Does the target's answer, decoded, answer the question about the source?"""
    best_x, best_y = minimizers(source, xs), minimizers(target, ys)
    decoded = [decode[y] for y in best_y]
    if kind == 'one-optimum':
        return all(x in best_x for x in decoded) and (not xs or bool(ys))
    if kind == 'all-ties':
        return set(decoded) == set(best_x)
    if kind == 'ordered-minimizers':
        return decoded == best_x
    if kind == 'count':
        return len(best_y) == len(best_x)
    if kind == 'witness-identity':
        return decoded[:1] == best_x[:1]
    if kind == 'existence':
        return bool(ys) == bool(xs)
    values = sorted(set(source.values()) | set(target.values()))
    thresholds = [values[0] - 1, *values, values[-1] + 1]
    lower = all(all(b <= source[x] for x in xs) for b in thresholds if all(b <= target[y] for y in ys))
    upper = all(any(source[x] <= b for x in xs) for b in thresholds if any(target[y] <= b for y in ys))
    return lower and upper


def tally(instances):
    exact = {k: 0 for k in KINDS}
    reordered = {k: 0 for k in KINDS}
    counts = [0, 0]
    for source, target, decode, ys, rearrangements in instances:
        decoded = [decode[y] for y in ys]
        counts[0] += 1
        for kind in KINDS:
            exact[kind] += not answers(kind, source, target, decode, decoded, ys)
        for xs in rearrangements:
            counts[1] += 1
            for kind in KINDS:
                reordered[kind] += not answers(kind, source, target, decode, list(xs), ys)
    return counts, exact, reordered


def exhaustive(follow=True):
    targets, sources = (0, 1, 2), (0, 1)
    lists = [list(t) for n in range(4) for t in itertools.product(targets, repeat=n)]
    for images in itertools.product(sources, repeat=len(targets)):
        decode = dict(zip(targets, images))
        for values in itertools.product((0, 1), repeat=len(sources)):
            source = dict(zip(sources, values))
            target = {y: (source[decode[y]] if follow else -source[decode[y]]) for y in targets}
            for ys in lists:
                decoded = [decode[y] for y in ys]
                yield source, target, decode, ys, sorted(set(itertools.permutations(decoded)))


def held_out(seed, total):
    rng = random.Random(seed)
    targets, sources = list(range(5)), list(range(4))
    for _ in range(total):
        decode = {y: rng.choice(sources) for y in targets}
        source = {x: rng.randint(-3, 3) for x in sources}
        target = {y: source[decode[y]] for y in targets}
        ys = [rng.choice(targets) for _ in range(rng.randint(0, 6))]
        xs = [decode[y] for y in ys]
        rng.shuffle(xs)
        yield source, target, decode, ys, [tuple(xs)]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', type=Path, required=True)
    parser.add_argument('--seed', type=int, help='held-out seed; drawn from the operating system when absent')
    args = parser.parse_args()
    seed = args.seed if args.seed is not None else int.from_bytes(os.urandom(8), 'big')
    d1_counts, d1_exact, d1_reordered = tally(exhaustive())
    d2_counts, d2_exact, d2_reordered = tally(held_out(seed, 20000))
    _, control_exact, _ = tally(exhaustive(follow=False))
    failures = []
    for kind in KINDS:
        if d1_exact[kind] or d2_exact[kind]:
            failures.append(f'exact case violated for {kind}')
    for kind in ORDER_FREE:
        if d1_reordered[kind] or d2_reordered[kind]:
            failures.append(f'up-to-order case violated for {kind}')
    for kind in ('ordered-minimizers', 'witness-identity'):
        if not d1_reordered[kind]:
            failures.append(f'no up-to-order violation found for {kind}')
    for kind in ('one-optimum', 'bound'):
        if not control_exact[kind]:
            failures.append(f'no violation in the score-changing control for {kind}')
    summary = {'schema': 'zeno-fcis/exact-transport-semantics/1', 'held_out_seed': seed,
               'd1': {'exact_instances': d1_counts[0], 'up_to_order_instances': d1_counts[1],
                      'exact_violations': d1_exact, 'up_to_order_violations': d1_reordered},
               'd2': {'exact_instances': d2_counts[0], 'up_to_order_instances': d2_counts[1],
                      'exact_violations': d2_exact, 'up_to_order_violations': d2_reordered},
               'control_scores_not_kept': control_exact, 'failures': failures}
    args.out.write_text(json.dumps(summary, indent=1) + '\n')
    print(json.dumps({'seed': seed, 'd1': d1_counts, 'd2': d2_counts,
                      'd1_up_to_order': d1_reordered, 'control_scores_not_kept': control_exact}))
    if failures:
        raise SystemExit('exact-transport semantic check failed: ' + '; '.join(failures))
    print('PASS: finite checked on D1 (exhaustive) and D2 (held-out)')


if __name__ == '__main__':
    main()
