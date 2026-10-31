"""Exact integer determinant by fraction-free (Bareiss) elimination with row
exchanges (Bareiss 1968). Each update divides exactly by the previous pivot, so
every intermediate value is an integer.

matrix: tuple of n rows, each a tuple of n ints (n >= 0). Result: ('ok', det),
with det = 1 for the 0x0 matrix. ('reject', 'invalid-input') for malformed or
non-square input.
"""


def _valid(matrix):
    if type(matrix) is not tuple:
        return False
    size = len(matrix)
    return all(type(row) is tuple and len(row) == size and all(type(v) is int for v in row)
               for row in matrix)


def determinant(matrix):
    if not _valid(matrix):
        return ('reject', 'invalid-input')
    a = [list(row) for row in matrix]
    size, sign, previous = len(a), 1, 1
    if size == 0:
        return ('ok', 1)
    for k in range(size - 1):
        if a[k][k] == 0:
            swap = next((r for r in range(k + 1, size) if a[r][k] != 0), None)
            if swap is None:
                return ('ok', 0)
            a[k], a[swap] = a[swap], a[k]
            sign = -sign
        for i in range(k + 1, size):
            for j in range(k + 1, size):
                a[i][j] = (a[i][j] * a[k][k] - a[i][k] * a[k][j]) // previous
        previous = a[k][k]
    return ('ok', sign * a[size - 1][size - 1])


# Deliberately wrong variants; check() must refute each on the finite domain.

def mutant_exchange_keeps_sign(matrix):
    if not _valid(matrix):
        return ('reject', 'invalid-input')
    a = [list(row) for row in matrix]
    size, previous = len(a), 1
    if size == 0:
        return ('ok', 1)
    for k in range(size - 1):
        if a[k][k] == 0:
            swap = next((r for r in range(k + 1, size) if a[r][k] != 0), None)
            if swap is None:
                return ('ok', 0)
            a[k], a[swap] = a[swap], a[k]  # the sign change is forgotten
        for i in range(k + 1, size):
            for j in range(k + 1, size):
                a[i][j] = (a[i][j] * a[k][k] - a[i][k] * a[k][j]) // previous
        previous = a[k][k]
    return ('ok', a[size - 1][size - 1])


def mutant_no_exact_division(matrix):
    if not _valid(matrix):
        return ('reject', 'invalid-input')
    a = [list(row) for row in matrix]
    size, sign = len(a), 1
    if size == 0:
        return ('ok', 1)
    for k in range(size - 1):
        if a[k][k] == 0:
            swap = next((r for r in range(k + 1, size) if a[r][k] != 0), None)
            if swap is None:
                return ('ok', 0)
            a[k], a[swap] = a[swap], a[k]
            sign = -sign
        for i in range(k + 1, size):
            for j in range(k + 1, size):
                a[i][j] = a[i][j] * a[k][k] - a[i][k] * a[k][j]  # previous pivot never divided out
    return ('ok', sign * a[size - 1][size - 1])


def mutant_zero_pivot_means_zero(matrix):
    if not _valid(matrix):
        return ('reject', 'invalid-input')
    a = [list(row) for row in matrix]
    size, previous = len(a), 1
    if size == 0:
        return ('ok', 1)
    for k in range(size - 1):
        if a[k][k] == 0:  # no search for another pivot row
            return ('ok', 0)
        for i in range(k + 1, size):
            for j in range(k + 1, size):
                a[i][j] = (a[i][j] * a[k][k] - a[i][k] * a[k][j]) // previous
        previous = a[k][k]
    return ('ok', a[size - 1][size - 1])
