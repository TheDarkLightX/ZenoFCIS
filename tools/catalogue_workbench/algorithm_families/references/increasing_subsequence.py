"""Reference and finite domain for the longest increasing subsequence.

The reference checks every subset of positions (as a bitmask) for being strictly
increasing and records its size at its last position; no tails or binary search.
"""
from itertools import permutations, product


def reference(values):
    if type(values) is not tuple or any(type(value) is not int for value in values):
        return ('reject', 'invalid-input')
    ending = [0] * len(values)
    for subset in range(1, 1 << len(values)):
        chosen = [i for i in range(len(values)) if subset >> i & 1]
        if all(values[a] < values[b] for a, b in zip(chosen, chosen[1:])):
            last = chosen[-1]
            ending[last] = max(ending[last], len(chosen))
    return ('ok', (max(ending, default=0), tuple(ending)))


def cases():
    """All tuples of length 0..6 over {0,1,2,3}, all permutations of (0,...,6),
    and three malformed inputs."""
    for length in range(7):
        for values in product(range(4), repeat=length):
            yield (values,)
    for values in permutations(range(7)):
        yield (values,)
    for bad in ('x', (1, True), (None,)):
        yield (bad,)
