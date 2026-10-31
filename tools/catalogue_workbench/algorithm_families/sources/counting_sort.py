"""Stable counting sort of (key, payload) records whose keys lie in
range(bound) (distribution counting: Knuth vol. 3, 5.2; CLRS 8.2). Counts become
starting positions, and records are placed in one forward pass, so equal keys
keep their input order.

(bound, records): int bound and a tuple of (int key, int payload) pairs.
Result: ('ok', records sorted by key, equal keys in input order).
Refusals, in this order: ('reject', 'invalid-input') for malformed arguments,
('reject', 'invalid-key-bound') if bound < 1, ('reject', 'key-out-of-range') if
some key is outside 0..bound-1.
"""


def _valid(bound, records):
    return type(bound) is int and type(records) is tuple and all(
        type(record) is tuple and len(record) == 2
        and type(record[0]) is int and type(record[1]) is int for record in records)


def counting_sort(bound, records):
    if not _valid(bound, records):
        return ('reject', 'invalid-input')
    if bound < 1:
        return ('reject', 'invalid-key-bound')
    if any(not 0 <= key < bound for key, _ in records):
        return ('reject', 'key-out-of-range')
    counts = [0] * bound
    for key, _ in records:
        counts[key] += 1
    starts, total = [0] * bound, 0
    for key in range(bound):
        starts[key], total = total, total + counts[key]
    out = [None] * len(records)
    for record in records:
        out[starts[record[0]]] = record
        starts[record[0]] += 1
    return ('ok', tuple(out))


# Deliberately wrong variants; check() must refute each on the finite domain.

def mutant_fills_from_end_scanning_forward(bound, records):
    if not _valid(bound, records):
        return ('reject', 'invalid-input')
    if bound < 1:
        return ('reject', 'invalid-key-bound')
    if any(not 0 <= key < bound for key, _ in records):
        return ('reject', 'key-out-of-range')
    counts = [0] * bound
    for key, _ in records:
        counts[key] += 1
    ends, total = [0] * bound, 0
    for key in range(bound):
        total += counts[key]
        ends[key] = total
    out = [None] * len(records)
    for record in records:  # should scan backwards when filling from the end
        ends[record[0]] -= 1
        out[ends[record[0]]] = record
    return ('ok', tuple(out))


def mutant_misses_negative_keys(bound, records):
    if not _valid(bound, records):
        return ('reject', 'invalid-input')
    if bound < 1:
        return ('reject', 'invalid-key-bound')
    if any(key >= bound for key, _ in records):  # negative keys slip through
        return ('reject', 'key-out-of-range')
    counts = [0] * bound
    for key, _ in records:
        counts[key] += 1
    starts, total = [0] * bound, 0
    for key in range(bound):
        starts[key], total = total, total + counts[key]
    out = [None] * len(records)
    for record in records:
        out[starts[record[0]]] = record
        starts[record[0]] += 1
    return ('ok', tuple(out))
