"""Exact solution of a square linear system A x = b over the rationals by
Gaussian elimination with row exchanges and back substitution, computed with
fractions.Fraction (CLRS ch. 28; Golub and Van Loan, Matrix Computations, ch. 3).
Exact arithmetic needs no magnitude pivoting: the first nonzero entry is used.

(matrix, rhs): matrix is a tuple of n rows, each a tuple of n ints (n >= 0);
rhs is a tuple of n ints. Result: ('ok', x) with x a tuple of n Fractions solving
the system exactly when the matrix is nonsingular; ('singular', None) otherwise.
('reject', 'invalid-input') for malformed or non-square input.
"""
from fractions import Fraction


def _valid(matrix, rhs):
    if type(matrix) is not tuple or type(rhs) is not tuple or len(rhs) != len(matrix):
        return False
    size = len(matrix)
    return all(type(row) is tuple and len(row) == size and all(type(v) is int for v in row)
               for row in matrix) and all(type(v) is int for v in rhs)


def solve(matrix, rhs):
    if not _valid(matrix, rhs):
        return ('reject', 'invalid-input')
    size = len(matrix)
    rows = [[Fraction(v) for v in row] + [Fraction(b)] for row, b in zip(matrix, rhs)]
    for column in range(size):
        pivot = next((r for r in range(column, size) if rows[r][column] != 0), None)
        if pivot is None:
            return ('singular', None)
        rows[column], rows[pivot] = rows[pivot], rows[column]
        for r in range(column + 1, size):
            factor = rows[r][column] / rows[column][column]
            if factor:
                for c in range(column, size + 1):
                    rows[r][c] -= factor * rows[column][c]
    solution = [Fraction(0)] * size
    for r in range(size - 1, -1, -1):
        total = rows[r][size] - sum(rows[r][c] * solution[c] for c in range(r + 1, size))
        solution[r] = total / rows[r][r]
    return ('ok', tuple(solution))


# Deliberately wrong variants; check() must refute each on the finite domain.

def mutant_no_row_exchange(matrix, rhs):
    if not _valid(matrix, rhs):
        return ('reject', 'invalid-input')
    size = len(matrix)
    rows = [[Fraction(v) for v in row] + [Fraction(b)] for row, b in zip(matrix, rhs)]
    for column in range(size):
        if rows[column][column] == 0:  # gives up instead of exchanging rows
            return ('singular', None)
        for r in range(column + 1, size):
            factor = rows[r][column] / rows[column][column]
            if factor:
                for c in range(column, size + 1):
                    rows[r][c] -= factor * rows[column][c]
    solution = [Fraction(0)] * size
    for r in range(size - 1, -1, -1):
        total = rows[r][size] - sum(rows[r][c] * solution[c] for c in range(r + 1, size))
        solution[r] = total / rows[r][r]
    return ('ok', tuple(solution))


def mutant_rhs_not_exchanged(matrix, rhs):
    if not _valid(matrix, rhs):
        return ('reject', 'invalid-input')
    size = len(matrix)
    rows = [[Fraction(v) for v in row] for row in matrix]
    right = [Fraction(b) for b in rhs]
    for column in range(size):
        pivot = next((r for r in range(column, size) if rows[r][column] != 0), None)
        if pivot is None:
            return ('singular', None)
        rows[column], rows[pivot] = rows[pivot], rows[column]  # right-hand side left in place
        for r in range(column + 1, size):
            factor = rows[r][column] / rows[column][column]
            if factor:
                for c in range(column, size):
                    rows[r][c] -= factor * rows[column][c]
                right[r] -= factor * right[column]
    solution = [Fraction(0)] * size
    for r in range(size - 1, -1, -1):
        total = right[r] - sum(rows[r][c] * solution[c] for c in range(r + 1, size))
        solution[r] = total / rows[r][r]
    return ('ok', tuple(solution))


def mutant_back_substitution_skips_last(matrix, rhs):
    if not _valid(matrix, rhs):
        return ('reject', 'invalid-input')
    size = len(matrix)
    rows = [[Fraction(v) for v in row] + [Fraction(b)] for row, b in zip(matrix, rhs)]
    for column in range(size):
        pivot = next((r for r in range(column, size) if rows[r][column] != 0), None)
        if pivot is None:
            return ('singular', None)
        rows[column], rows[pivot] = rows[pivot], rows[column]
        for r in range(column + 1, size):
            factor = rows[r][column] / rows[column][column]
            if factor:
                for c in range(column, size + 1):
                    rows[r][c] -= factor * rows[column][c]
    solution = [Fraction(0)] * size
    for r in range(size - 1, -1, -1):
        total = rows[r][size] - sum(rows[r][c] * solution[c] for c in range(r + 1, size - 1))
        solution[r] = total / rows[r][r]
    return ('ok', tuple(solution))
