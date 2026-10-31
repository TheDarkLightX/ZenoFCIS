"""Reference and finite domain for minimum set cover.

The reference scans position subsets by increasing size, each size in
lexicographic order (itertools.combinations), and returns the first whose union
is the whole universe; no branching or bitmasks.
"""
from itertools import combinations, product


def reference(universe, sets):
    if type(universe) is not int or type(sets) is not tuple or universe < 0:
        return ('reject', 'invalid-input')
    for members in sets:
        if type(members) is not tuple:
            return ('reject', 'invalid-input')
        if any(type(e) is not int or e < 0 or e >= universe for e in members):
            return ('reject', 'invalid-input')
        if list(members) != sorted(set(members)):
            return ('reject', 'invalid-input')
    everything = set(range(universe))
    for size in range(len(sets) + 1):
        for positions in combinations(range(len(sets)), size):
            if set().union(*(sets[i] for i in positions)) == everything:
                return ('ok', positions)
    return ('infeasible', None)


def cases():
    """For universe sizes 0..3, every sequence of 0..4 sets, each any subset of
    the universe as a sorted tuple (5058 cases); for universe size 4, every
    sequence of 0..3 subsets (4369 cases); seven malformed inputs."""
    for universe, longest in ((0, 4), (1, 4), (2, 4), (3, 4), (4, 3)):
        subsets = tuple(tuple(e for e in range(universe) if mask >> e & 1) for mask in range(1 << universe))
        for count in range(longest + 1):
            for sets in product(subsets, repeat=count):
                yield (universe, sets)
    yield (-1, ())
    yield (2, ((0, 2),))
    yield (2, ((1, 0),))
    yield (2, ((0, 0),))
    yield (True, ())
    yield (2, 'x')
    yield (2, ((0, True),))
