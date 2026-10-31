"""Reference and finite domain for maximum set packing.

The reference scans position subsets by decreasing size, each size in
lexicographic order (itertools.combinations), and returns the first whose sets
are pairwise disjoint as Python sets; no memoization or bit masks.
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
    for size in range(len(sets), -1, -1):
        for positions in combinations(range(len(sets)), size):
            if all(not set(sets[i]) & set(sets[j]) for i, j in combinations(positions, 2)):
                return ('ok', positions)
    raise AssertionError('the empty packing is always disjoint')


def cases():
    """For universe sizes 0..3, every sequence of 0..5 sets, each any subset of
    the universe as a sorted tuple (38883 cases); for universe size 4, every
    sequence of 0..3 subsets (4369 cases); seven malformed inputs."""
    for universe, longest in ((0, 5), (1, 5), (2, 5), (3, 5), (4, 3)):
        subsets = tuple(tuple(e for e in range(universe) if mask >> e & 1) for mask in range(1 << universe))
        for count in range(longest + 1):
            for sets in product(subsets, repeat=count):
                yield (universe, sets)
    yield (-1, ())
    yield (2, ((0, 2),))
    yield (2, ((1, 0),))
    yield (2, ((1, 1),))
    yield (True, ())
    yield (2, 'x')
    yield (2, ((False,),))
