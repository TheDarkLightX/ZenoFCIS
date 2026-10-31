"""Minimum set cover by exact branching: the smallest uncovered element must be
covered by one of the sets containing it, so the search branches over those
sets under a size budget (Fomin and Kratsch, Exact Exponential Algorithms).
The least feasible budget is found first; then set positions are chosen in
increasing order, each the smallest one that still admits a completion with
larger positions, giving the lexicographically smallest minimum cover.

(universe, sets): universe is an int u >= 0 naming the elements 0..u-1; sets is
a tuple of strictly increasing tuples of elements. Result: ('ok', positions)
with positions the sorted tuple of chosen set positions (() for u = 0);
('infeasible', None) when the union of all sets misses an element.
('reject', 'invalid-input') for malformed input.
"""


def _valid(universe, sets):
    if type(universe) is not int or universe < 0 or type(sets) is not tuple:
        return False
    for members in sets:
        if type(members) is not tuple or any(type(e) is not int or not 0 <= e < universe for e in members):
            return False
        if any(members[i] >= members[i + 1] for i in range(len(members) - 1)):
            return False
    return True


def _masks(sets):
    return [sum(1 << e for e in members) for members in sets]


def _completes(masks, full, covered, budget, first):
    """Can at most budget sets with positions >= first cover what is still missing?"""
    if covered == full:
        return True
    if budget == 0:
        return False
    missing = full & ~covered
    lowest = missing & -missing
    return any(masks[i] & lowest and _completes(masks, full, covered | masks[i], budget - 1, first)
               for i in range(first, len(masks)))


def _smallest_size(masks, full):
    size = 0
    while not _completes(masks, full, 0, size, 0):
        size += 1
    return size


def minimum_set_cover(universe, sets):
    if not _valid(universe, sets):
        return ('reject', 'invalid-input')
    masks, full = _masks(sets), (1 << universe) - 1
    union = 0
    for mask in masks:
        union |= mask
    if union != full:
        return ('infeasible', None)
    size = _smallest_size(masks, full)
    chosen, covered, start = [], 0, 0
    while len(chosen) < size:
        for i in range(start, len(masks)):
            if _completes(masks, full, covered | masks[i], size - len(chosen) - 1, i + 1):
                chosen.append(i)
                covered |= masks[i]
                start = i + 1
                break
    return ('ok', tuple(chosen))


# Deliberately wrong variants; check() must refute each on the finite domain.

def mutant_greedy_largest_set(universe, sets):
    if not _valid(universe, sets):
        return ('reject', 'invalid-input')
    masks, full = _masks(sets), (1 << universe) - 1
    union = 0
    for mask in masks:
        union |= mask
    if union != full:
        return ('infeasible', None)
    chosen, covered = [], 0
    while covered != full:  # most new elements first: a classic approximation, not exact
        gain, position = max((bin(masks[i] & ~covered).count('1'), -i) for i in range(len(masks)))
        chosen.append(-position)
        covered |= masks[-position]
    return ('ok', tuple(sorted(chosen)))


def mutant_prefers_later_positions(universe, sets):
    if not _valid(universe, sets):
        return ('reject', 'invalid-input')
    masks, full = _masks(sets), (1 << universe) - 1
    union = 0
    for mask in masks:
        union |= mask
    if union != full:
        return ('infeasible', None)
    size = _smallest_size(masks, full)
    chosen, covered, end = [], 0, len(masks)
    while len(chosen) < size:
        for i in range(end - 1, -1, -1):  # largest feasible position first
            if _completes(masks, full, covered | masks[i], size - len(chosen) - 1, 0):
                chosen.append(i)
                covered |= masks[i]
                end = i
                break
    return ('ok', tuple(sorted(chosen)))


def mutant_infeasible_reported_empty(universe, sets):
    if not _valid(universe, sets):
        return ('reject', 'invalid-input')
    masks, full = _masks(sets), (1 << universe) - 1
    union = 0
    for mask in masks:
        union |= mask
    if union != full:
        return ('ok', ())  # an uncoverable universe is reported as covered by nothing
    size = _smallest_size(masks, full)
    chosen, covered, start = [], 0, 0
    while len(chosen) < size:
        for i in range(start, len(masks)):
            if _completes(masks, full, covered | masks[i], size - len(chosen) - 1, i + 1):
                chosen.append(i)
                covered |= masks[i]
                start = i + 1
                break
    return ('ok', tuple(chosen))
