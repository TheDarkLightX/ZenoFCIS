"""Reference and finite domain for heapsort.

The reference is Python's built-in sorted(), which shares no code with the
implementation.
"""
from itertools import permutations, product


def reference(values):
    if type(values) is not tuple or any(type(value) is not int for value in values):
        return ('reject', 'invalid-input')
    return ('ok', tuple(sorted(values)))


def cases():
    """All tuples of length 0..7 over {0,1,2,3}, all permutations of 0..6, and
    five malformed inputs."""
    for length in range(8):
        for values in product(range(4), repeat=length):
            yield (values,)
    for values in permutations(range(7)):
        yield (values,)
    for bad in ('3,1', None, 7, (1, True), (2, None)):
        yield (bad,)
