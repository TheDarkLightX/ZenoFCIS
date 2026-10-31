"""Reference and finite domain for exact Gaussian elimination.

The reference applies Cramer's rule with determinants from the Leibniz
permutation expansion, computed over the integers; no elimination is performed.
"""
from fractions import Fraction
from itertools import permutations, product


def _determinant(matrix):
    size = len(matrix)
    total = 0
    for order in permutations(range(size)):
        inversions = sum(1 for i in range(size) for j in range(i + 1, size) if order[i] > order[j])
        term = 1
        for row, column in enumerate(order):
            term *= matrix[row][column]
        total += -term if inversions % 2 else term
    return total


def reference(matrix, rhs):
    if type(matrix) is not tuple or type(rhs) is not tuple:
        return ('reject', 'invalid-input')
    size = len(matrix)
    if len(rhs) != size or any(type(v) is not int for v in rhs):
        return ('reject', 'invalid-input')
    for row in matrix:
        if type(row) is not tuple or len(row) != size or any(type(v) is not int for v in row):
            return ('reject', 'invalid-input')
    denominator = _determinant(matrix)
    if denominator == 0:
        return ('singular', None)
    solution = []
    for column in range(size):
        replaced = tuple(tuple(rhs[r] if c == column else matrix[r][c] for c in range(size))
                         for r in range(size))
        solution.append(Fraction(_determinant(replaced), denominator))
    return ('ok', tuple(solution))


def _matrices(size, entries):
    for flat in product(entries, repeat=size * size):
        yield tuple(flat[r * size:(r + 1) * size] for r in range(size))


def cases():
    """The empty system; every 1x1 system with entries in -2..2; every 2x2 matrix
    over {-1,0,1,2} with every right-hand side over {-1,0,1}; every 3x3 matrix
    over {-1,0,1} with right-hand side (1,-1,2); six malformed inputs."""
    yield ((), ())
    for a, b in product(range(-2, 3), repeat=2):
        yield (((a,),), (b,))
    for matrix in _matrices(2, (-1, 0, 1, 2)):
        for rhs in product((-1, 0, 1), repeat=2):
            yield (matrix, rhs)
    for matrix in _matrices(3, (-1, 0, 1)):
        yield (matrix, (1, -1, 2))
    yield (((1, 2),), (1,))
    yield (((1,), (2,)), (1, 2))
    yield (((1,),), (1, 2))
    yield (((True,),), (1,))
    yield ('x', ())
    yield (((1,),), 'x')
