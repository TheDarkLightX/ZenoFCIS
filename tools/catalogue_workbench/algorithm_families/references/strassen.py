"""Reference and finite domain for Strassen multiplication.

The reference is the definition: entry (i, j) is the sum over k of
a[i][k] * b[k][j]. No blocks, padding or recursion.
"""
from itertools import product


def _shape(matrix):
    if type(matrix) is not tuple or len(matrix) == 0:
        return None
    width = None
    for row in matrix:
        if type(row) is not tuple or len(row) == 0 or any(type(v) is not int for v in row):
            return None
        if width is None:
            width = len(row)
        elif len(row) != width:
            return None
    return (len(matrix), width)


def reference(a, b):
    shape_a, shape_b = _shape(a), _shape(b)
    if shape_a is None or shape_b is None:
        return ('reject', 'invalid-input')
    rows, inner = shape_a
    if shape_b[0] != inner:
        return ('reject', 'shape-mismatch')
    columns = shape_b[1]
    return ('ok', tuple(tuple(sum(a[i][k] * b[k][j] for k in range(inner)) for j in range(columns))
                        for i in range(rows)))


def _unit(rows, columns, position):
    return tuple(tuple(1 if (r, c) == position else 0 for c in range(columns)) for r in range(rows))


def cases():
    """For every shape p x q times q x r with p, q, r in 1..4, every pair of 0/1
    unit matrices (one entry 1) (3000 cases); every pair of 2x2 matrices over
    {-1,0,2} (6561 cases); three shape mismatches; five malformed inputs."""
    for p, q, r in product(range(1, 5), repeat=3):
        for left in product(range(p), range(q)):
            for right in product(range(q), range(r)):
                yield (_unit(p, q, left), _unit(q, r, right))
    for flat in product((-1, 0, 2), repeat=8):
        yield ((flat[0:2], flat[2:4]), (flat[4:6], flat[6:8]))
    yield (((0, 0),), ((0, 0),))
    yield (((0,), (0,)), ((0,), (0,)))
    yield (((0, 0, 0), (0, 0, 0)), ((0, 0, 0), (0, 0, 0)))
    yield ((), ((1,),))
    yield (((),), ((1,),))
    yield (((1, 2), (3,)), ((1,),))
    yield (((True,),), ((1,),))
    yield ('x', ((1,),))
