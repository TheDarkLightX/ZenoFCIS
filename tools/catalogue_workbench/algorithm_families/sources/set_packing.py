"""Maximum set packing by memoized branching over positions. For position i and
the elements already used, the best packing of the later sets either skips set
i or, when set i avoids every used element, takes it; the larger packing wins,
and on equal size taking wins, because a packing starting at i is
lexicographically smaller than any starting later. Memoizing on (position,
used elements) bounds the work by the number of positions times the number of
reachable element sets (Fomin and Kratsch, Exact Exponential Algorithms).

(universe, sets): universe is an int u >= 0 naming the elements 0..u-1; sets is
a tuple of strictly increasing tuples of elements. Result: ('ok', positions)
with positions the sorted positions of pairwise disjoint sets, as many as
possible, the lexicographically smallest such tuple; an empty set is disjoint
from every set. ('reject', 'invalid-input') for malformed input.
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


def _best(masks, index, used, memo, take_on_tie=True):
    key = (index, used)
    if key not in memo:
        if index == len(masks):
            memo[key] = ()
        else:
            skip = _best(masks, index + 1, used, memo, take_on_tie)
            if masks[index] & used:
                memo[key] = skip
            else:
                take = (index,) + _best(masks, index + 1, used | masks[index], memo, take_on_tie)
                wins = len(take) > len(skip) or (take_on_tie and len(take) == len(skip))
                memo[key] = take if wins else skip
    return memo[key]


def maximum_set_packing(universe, sets):
    if not _valid(universe, sets):
        return ('reject', 'invalid-input')
    return ('ok', _best(_masks(sets), 0, 0, {}))


# Deliberately wrong variants; check() must refute each on the finite domain.

def mutant_greedy_smallest_sets(universe, sets):
    if not _valid(universe, sets):
        return ('reject', 'invalid-input')
    masks, used, chosen = _masks(sets), 0, []
    for position in sorted(range(len(sets)), key=lambda i: (len(sets[i]), i)):
        if not masks[position] & used:  # smallest sets first: a heuristic, not exact
            chosen.append(position)
            used |= masks[position]
    return ('ok', tuple(sorted(chosen)))


def _best_against_last(masks, index, last, memo):
    key = (index, last)
    if key not in memo:
        if index == len(masks):
            memo[key] = ()
        else:
            skip = _best_against_last(masks, index + 1, last, memo)
            if masks[index] & last:
                memo[key] = skip
            else:  # remembers only the most recently taken set, not every used element
                take = (index,) + _best_against_last(masks, index + 1, masks[index], memo)
                memo[key] = take if len(take) >= len(skip) else skip
    return memo[key]


def mutant_checks_last_taken_only(universe, sets):
    if not _valid(universe, sets):
        return ('reject', 'invalid-input')
    return ('ok', _best_against_last(_masks(sets), 0, 0, {}))


def mutant_skips_on_ties(universe, sets):
    if not _valid(universe, sets):
        return ('reject', 'invalid-input')
    return ('ok', _best(_masks(sets), 0, 0, {}, take_on_tie=False))
