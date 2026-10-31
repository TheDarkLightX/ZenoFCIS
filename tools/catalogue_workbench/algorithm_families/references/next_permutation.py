"""Reference and finite domain for the lexicographic successor.

The reference generates every arrangement with itertools.permutations, removes
duplicates and takes the minimum of those greater than the input.
"""
from itertools import permutations, product


def reference(values):
    if type(values) is not tuple or any(type(value) is not int for value in values):
        return ('reject', 'invalid-input')
    greater = [arrangement for arrangement in set(permutations(values)) if arrangement > values]
    return ('ok', min(greater)) if greater else ('last', None)


def cases():
    """All tuples of length 0..6 over {0,1,2}, all permutations of (0,...,5), and
    three malformed inputs."""
    for length in range(7):
        for values in product(range(3), repeat=length):
            yield (values,)
    for values in permutations(range(6)):
        yield (values,)
    for bad in ('x', (1, True), (0, None)):
        yield (bad,)
