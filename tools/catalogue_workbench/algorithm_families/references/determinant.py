"""Reference and finite domain for the Bareiss determinant.

The reference is the Leibniz expansion: a signed sum over all permutations, with
the sign taken from the inversion count. No elimination is performed.
"""
from itertools import permutations, product


def reference(matrix):
    if type(matrix) is not tuple:
        return ('reject', 'invalid-input')
    size = len(matrix)
    for row in matrix:
        if type(row) is not tuple or len(row) != size or any(type(v) is not int for v in row):
            return ('reject', 'invalid-input')
    total = 0
    for order in permutations(range(size)):
        inversions = sum(1 for i in range(size) for j in range(i + 1, size) if order[i] > order[j])
        term = 1
        for row, column in enumerate(order):
            term *= matrix[row][column]
        total += -term if inversions % 2 else term
    return ('ok', total)


def _matrices(size, entries):
    for flat in product(entries, repeat=size * size):
        yield tuple(flat[r * size:(r + 1) * size] for r in range(size))


def cases():
    """The 0x0 matrix; every 1x1 and 2x2 matrix over -2..2; every 3x3 matrix over
    {-1,0,1}; four malformed inputs."""
    yield ((),)
    for size, entries in ((1, range(-2, 3)), (2, range(-2, 3)), (3, (-1, 0, 1))):
        for matrix in _matrices(size, tuple(entries)):
            yield (matrix,)
    for bad in ('x', ((1, 2),), ((1,), (True,)), ((True,),)):
        yield (bad,)
