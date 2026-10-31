"""Reference and finite domain for subset sum.

The reference enumerates every index combination of every size and keeps the
smallest (Python tuple order) whose values sum to target; no table of sums.
"""
from itertools import combinations, product


def reference(values, target):
    if type(values) is not tuple or type(target) is not int:
        return ('reject', 'invalid-input')
    if any(type(v) is not int for v in values):
        return ('reject', 'invalid-input')
    if target < 0 or any(v < 0 for v in values):
        return ('reject', 'negative-number')
    best = None
    for size in range(len(values) + 1):
        for indices in combinations(range(len(values)), size):
            if sum(values[i] for i in indices) == target and (best is None or indices < best):
                best = indices
    return ('no-subset', None) if best is None else ('ok', best)


def cases():
    """Every tuple of length 0..5 over {0,1,2,3} with every target 0..7; five
    malformed or negative inputs."""
    for length in range(6):
        for values in product(range(4), repeat=length):
            for target in range(8):
                yield (values, target)
    yield ((1, -1), 0)
    yield ((1,), -1)
    yield ('x', 1)
    yield ((1,), True)
    yield ((True,), 1)
