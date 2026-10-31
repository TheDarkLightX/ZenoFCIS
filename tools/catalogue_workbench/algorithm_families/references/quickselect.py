"""Reference and finite domain for quickselect.

The reference uses the counting characterization of rank: v is the answer when
fewer than rank+1 values are smaller than v and at least rank+1 values are at
most v. No partitioning or sorting is involved.
"""
from itertools import permutations, product


def reference(values, rank):
    if type(values) is not tuple or type(rank) is not int:
        return ('reject', 'invalid-input')
    if any(type(value) is not int for value in values):
        return ('reject', 'invalid-input')
    if rank < 0 or rank >= len(values):
        return ('reject', 'rank-out-of-range')
    for candidate in values:
        smaller = sum(1 for value in values if value < candidate)
        at_most = sum(1 for value in values if value <= candidate)
        if smaller <= rank < at_most:
            return ('ok', candidate)
    raise AssertionError('some value always has the requested rank')


def cases():
    """All tuples of length 0..6 over {0,1,2,3} with every rank -1..length, all
    permutations of 0..5 with every rank 0..5, and four malformed inputs."""
    for length in range(7):
        for values in product(range(4), repeat=length):
            for rank in range(-1, length + 1):
                yield (values, rank)
    for values in permutations(range(6)):
        for rank in range(6):
            yield (values, rank)
    yield ('x', 0)
    yield ((1, 2), True)
    yield ((1, None), 0)
    yield ((1, 2), '0')
