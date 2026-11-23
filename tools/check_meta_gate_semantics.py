#!/usr/bin/env python3
"""Brute-force check that the certificate table means what its English says, on finite domains.

The seven answers, four certificates and two shapes are restated here from the English of
SPEC-META-FEATURES-20261123 and the owner's Prune.lean README, not from the Lean definitions.
For each admitted combination no instance may satisfy the certificate and the shape and change
the answer; for each refused combination some instance of the exhaustive domain must.

Transport uses the target's own score and decodes the answer. The unscored cases retain the
counterexamples to transporting a count. The scored cases also compare the production registry
check with an independent reference on the same data, including rejected score mismatches.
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


SCORED_CHECKERS = {
    'two-way-keeps-scores': 'meta-gate:two-way-keeps-scores',
    'one-to-one-keeps-scores': 'meta-gate:one-to-one-keeps-scores',
}
TRANSPORT_KINDS = ('one-way', 'two-way', 'one-to-one', *SCORED_CHECKERS)
TRANSPORT_CELLS = list(itertools.product(meta_gate.QUESTIONS, meta_gate.POLARITIES, TRANSPORT_KINDS))


def preserved_along(question, polarity, source, target, xs, ys, decode, thresholds):
    """The answer through the target (its own score, decoded) equals the source's answer."""
    through = [decode[y] for y in minimizers(target, ys)]
    if question == 'one-optimum':
        return set(through) <= optima(source, xs) and (not xs or bool(ys))
    if question == 'all-ties':
        return set(through) == optima(source, xs)
    if question == 'ordered-minimizers':
        return through == minimizers(source, xs)
    if question == 'count':
        return len(through) == len(minimizers(source, xs))
    if question == 'witness-identity':
        return through[:1] == minimizers(source, xs)[:1]
    if question == 'existence':
        # A witness is carried back (positive) or an absence is carried back (negative).
        return (not ys or bool(xs)) if polarity == 'positive' else (bool(ys) or not xs)
    if question == 'bound':
        lower = all(all(b <= source[x] for x in xs) for b in thresholds if all(b <= target[y] for y in ys))
        upper = all(any(source[x] <= b for x in xs) for b in thresholds if any(target[y] <= b for y in ys))
        return lower and upper
    raise ValueError(question)


def transport_kinds(xs, ys, decode):
    """The transport kinds an instance satisfies: the decoder sends accepted target witnesses to
    accepted source witnesses (one-way); an encoder the other way exists (two-way); the decoder is
    one-to-one on the accepted target witnesses and onto the accepted source witnesses."""
    kinds = ['one-way']
    if ys or not xs:
        kinds.append('two-way')
        if len({decode[y] for y in ys}) == len(ys) and {decode[y] for y in ys} == set(xs):
            kinds.append('one-to-one')
    return kinds


def scored_cases(source, target, xs, ys, decode, kinds):
    """Expected scored declarations and inputs for the production checks.

    Independently of the checker, reverse score coverage is equivalent to inclusion of
    the accepted source score set in the accepted target score set.
    """
    keeps = all(target[y] == source[decode[y]] for y in ys)
    source_scores = tuple(source[x] for x in xs)
    target_scores = tuple(target[y] for y in ys)
    source_ordinals = {x: i for i, x in enumerate(xs)}
    decoder = tuple(source_ordinals[decode[y]] for y in ys)
    target_by_score = {score: i for i, score in enumerate(target_scores)}
    encoder = tuple(target_by_score.get(score, 0) for score in source_scores)
    yield ('two-way-keeps-scores', (source_scores, target_scores, decoder, encoder),
           keeps and set(source_scores) <= set(target_scores))
    yield ('one-to-one-keeps-scores', (source_scores, target_scores, decoder),
           keeps and 'one-to-one' in kinds)


def run_transport(instances):
    violations = {cell: 0 for cell in TRANSPORT_CELLS}
    first = {}
    runtime = {kind: {'admitted': 0, 'refused': 0, 'disagreements': 0, 'first_disagreement': None}
               for kind in SCORED_CHECKERS}
    count = 0
    for source, target, xs, ys, decode in instances:
        count += 1
        values = sorted(set(source.values()) | set(target.values())) or [0]
        thresholds = [values[0] - 1, *values, values[-1] + 1]
        kinds = transport_kinds(xs, ys, decode)
        for kind, context, expected in scored_cases(source, target, xs, ys, decode, kinds):
            if expected:
                kinds.append(kind)
            try:
                meta_gate.require(SCORED_CHECKERS[kind], 'existence', family='all-candidates',
                                  score_context=context)
                verdict = 'admitted'
            except meta_gate.MetaMoveRefused as refusal:
                verdict = refusal.rule
            row = runtime[kind]
            row['admitted' if expected else 'refused'] += 1
            if verdict != ('admitted' if expected else 'score-check-refused'):
                row['disagreements'] += 1
                if row['first_disagreement'] is None:
                    row['first_disagreement'] = {'context': context, 'expected_admission': expected,
                                                 'verdict': verdict}
        for kind in kinds:
            for question, polarity in itertools.product(meta_gate.QUESTIONS, meta_gate.POLARITIES):
                if not preserved_along(question, polarity, source, target, xs, ys, decode, thresholds):
                    cell = (question, polarity, kind)
                    violations[cell] += 1
                    first.setdefault(cell, {'source_scores': source, 'target_scores': target, 'source_accepted': xs,
                                            'target_accepted': ys, 'decode': decode})
    return count, violations, first, runtime


def transport_exhaustive():
    for n_source, n_target in itertools.product((1, 2, 3), repeat=2):
        for source_values in itertools.product((0, 1), repeat=n_source):
            for target_values in itertools.product((0, 1), repeat=n_target):
                for xs in (list(c) for k in range(n_source + 1) for c in itertools.combinations(range(n_source), k)):
                    for ys in (list(c) for k in range(n_target + 1)
                               for c in itertools.combinations(range(n_target), k)):
                        if ys and not xs:
                            continue  # a decoder must send an accepted target witness somewhere accepted
                        for image in itertools.product(xs, repeat=len(ys)):
                            yield (dict(enumerate(source_values)), dict(enumerate(target_values)), xs, ys,
                                   dict(zip(ys, image)))


def transport_held_out(seed, total):
    rng = random.Random(seed)
    made = 0
    while made < total:
        n_source, n_target = rng.randint(0, 4), rng.randint(0, 4)
        source = {w: rng.randint(-2, 2) for w in range(n_source)}
        target = {w: rng.randint(-2, 2) for w in range(n_target)}
        xs = sorted(w for w in range(n_source) if rng.random() < 0.6)
        ys = sorted(w for w in range(n_target) if rng.random() < 0.6)
        if made % 2 and len(xs) == len(ys):
            image = xs[:]
            rng.shuffle(image)
            decode = dict(zip(ys, image))
        elif ys and not xs:
            continue
        else:
            decode = {y: rng.choice(xs) for y in ys}
        made += 1
        yield source, target, xs, ys, decode
        # Pair each original draw with the same judges and maps under explicitly kept scores.
        yield source, {**target, **{y: source[decode[y]] for y in ys}}, xs, ys, decode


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
    carried = {cell: meta_gate.transport_carries(*cell) for cell in TRANSPORT_CELLS}
    d3_count, d3, d3_first, d3_runtime = run_transport(transport_exhaustive())
    d4_count, d4, _, d4_runtime = run_transport(transport_held_out(seed, 20000))
    for cell in TRANSPORT_CELLS:
        if carried[cell] and (d3[cell] or d4[cell]):
            failures.append({'cell': cell, 'kind': 'admitted transport cell violated', 'd3': d3[cell], 'd4': d4[cell],
                             'first_d3_violation': d3_first.get(cell)})
        if not carried[cell] and not d3[cell]:
            failures.append({'cell': cell, 'kind': 'refused transport cell has no violation in D3'})
    for domain, runtime in (('d3', d3_runtime), ('d4', d4_runtime)):
        for kind, row in runtime.items():
            if row['disagreements'] or not (row['admitted'] and row['refused']):
                failures.append({'domain': domain, 'transport': kind, 'kind': 'runtime score check',
                                 **row})
    summary = {'schema': 'zeno-fcis/meta-gate-semantics/2', 'held_out_seed': seed,
               'd1_instances': d1_count, 'd2_instances': d2_count,
               'admitted': sum(admitted.values()), 'refused': len(CELLS) - sum(admitted.values()),
               'rows': [{'question': q, 'certificate': c, 'shape': s, 'admitted': admitted[(q, c, s)],
                         'd1_violations': d1[(q, c, s)], 'd2_violations': d2[(q, c, s)],
                         'first_d1_violation': d1_first.get((q, c, s))} for q, c, s in CELLS],
               'transport': {'d3_instances': d3_count, 'd4_instances': d4_count,
                             'admitted': sum(carried.values()), 'refused': len(TRANSPORT_CELLS) - sum(carried.values()),
                             'rows': [{'question': q, 'polarity': p, 'transport': t, 'admitted': carried[(q, p, t)],
                                       'd3_violations': d3[(q, p, t)], 'd4_violations': d4[(q, p, t)],
                                       'first_d3_violation': d3_first.get((q, p, t))}
                                      for q, p, t in TRANSPORT_CELLS]},
               'runtime_score_checks': {'d3': d3_runtime, 'd4': d4_runtime}, 'failures': failures}
    args.out.write_text(json.dumps(summary, indent=1) + '\n')
    print(json.dumps({k: summary[k] for k in ('held_out_seed', 'd1_instances', 'd2_instances', 'admitted',
                                              'refused')}), 'failures:', len(failures))
    if failures:
        raise SystemExit('semantic check failed: ' + json.dumps(failures[:3]))
    print('PASS: finite checked on D1 and D3 (exhaustive) and D2 and D4 (held-out)')


if __name__ == '__main__':
    main()
