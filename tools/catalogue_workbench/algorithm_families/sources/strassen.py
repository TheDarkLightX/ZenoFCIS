"""Exact integer matrix product by Strassen's seven-product recursion (Strassen
1969). Both operands are zero-padded to a common power-of-two size, multiplied
recursively down to 1x1 blocks, and the product is cropped.

(a, b): a has p rows of q ints, b has q rows of r ints, with p, q, r >= 1.
Result: ('ok', product) as p rows of r ints. ('reject', 'invalid-input') for an
empty, ragged or non-integer matrix; ('reject', 'shape-mismatch') when the column
count of a differs from the row count of b.
"""


def _shape(matrix):
    if type(matrix) is not tuple or not matrix or type(matrix[0]) is not tuple or not matrix[0]:
        return None
    width = len(matrix[0])
    if all(type(row) is tuple and len(row) == width and all(type(v) is int for v in row) for row in matrix):
        return (len(matrix), width)
    return None


def _add(x, y):
    return [[a + b for a, b in zip(row_x, row_y)] for row_x, row_y in zip(x, y)]


def _sub(x, y):
    return [[a - b for a, b in zip(row_x, row_y)] for row_x, row_y in zip(x, y)]


def _quarters(m):
    h = len(m) // 2
    return ([row[:h] for row in m[:h]], [row[h:] for row in m[:h]],
            [row[:h] for row in m[h:]], [row[h:] for row in m[h:]])


def _join(c11, c12, c21, c22):
    return [left + right for left, right in zip(c11, c12)] + [left + right for left, right in zip(c21, c22)]


def _multiply(x, y):
    if len(x) == 1:
        return [[x[0][0] * y[0][0]]]
    a11, a12, a21, a22 = _quarters(x)
    b11, b12, b21, b22 = _quarters(y)
    m1 = _multiply(_add(a11, a22), _add(b11, b22))
    m2 = _multiply(_add(a21, a22), b11)
    m3 = _multiply(a11, _sub(b12, b22))
    m4 = _multiply(a22, _sub(b21, b11))
    m5 = _multiply(_add(a11, a12), b22)
    m6 = _multiply(_sub(a21, a11), _add(b11, b12))
    m7 = _multiply(_sub(a12, a22), _add(b21, b22))
    return _join(_add(_sub(_add(m1, m4), m5), m7), _add(m3, m5),
                 _add(m2, m4), _add(_add(_sub(m1, m2), m3), m6))


def _padded(matrix, size):
    return [list(row) + [0] * (size - len(row)) for row in matrix] + \
        [[0] * size for _ in range(size - len(matrix))]


def _product(a, b, multiply_blocks):
    shape_a, shape_b = _shape(a), _shape(b)
    if shape_a is None or shape_b is None:
        return ('reject', 'invalid-input')
    if shape_a[1] != shape_b[0]:
        return ('reject', 'shape-mismatch')
    size = 1
    while size < max(shape_a + shape_b):
        size *= 2
    full = multiply_blocks(_padded(a, size), _padded(b, size))
    return ('ok', tuple(tuple(row[:shape_b[1]]) for row in full[:shape_a[0]]))


def multiply(a, b):
    return _product(a, b, _multiply)


# Deliberately wrong variants; check() must refute each on the finite domain.

def _multiply_m7_sign(x, y):
    if len(x) == 1:
        return [[x[0][0] * y[0][0]]]
    a11, a12, a21, a22 = _quarters(x)
    b11, b12, b21, b22 = _quarters(y)
    m1 = _multiply_m7_sign(_add(a11, a22), _add(b11, b22))
    m2 = _multiply_m7_sign(_add(a21, a22), b11)
    m3 = _multiply_m7_sign(a11, _sub(b12, b22))
    m4 = _multiply_m7_sign(a22, _sub(b21, b11))
    m5 = _multiply_m7_sign(_add(a11, a12), b22)
    m6 = _multiply_m7_sign(_sub(a21, a11), _add(b11, b12))
    m7 = _multiply_m7_sign(_add(a12, a22), _add(b21, b22))  # should be a12 - a22
    return _join(_add(_sub(_add(m1, m4), m5), m7), _add(m3, m5),
                 _add(m2, m4), _add(_add(_sub(m1, m2), m3), m6))


def mutant_m7_sign_error(a, b):
    return _product(a, b, _multiply_m7_sign)


def _multiply_swapped_blocks(x, y):
    if len(x) == 1:
        return [[x[0][0] * y[0][0]]]
    a11, a12, a21, a22 = _quarters(x)
    b11, b12, b21, b22 = _quarters(y)
    m1 = _multiply_swapped_blocks(_add(a11, a22), _add(b11, b22))
    m2 = _multiply_swapped_blocks(_add(a21, a22), b11)
    m3 = _multiply_swapped_blocks(a11, _sub(b12, b22))
    m4 = _multiply_swapped_blocks(a22, _sub(b21, b11))
    m5 = _multiply_swapped_blocks(_add(a11, a12), b22)
    m6 = _multiply_swapped_blocks(_sub(a21, a11), _add(b11, b12))
    m7 = _multiply_swapped_blocks(_sub(a12, a22), _add(b21, b22))
    return _join(_add(_sub(_add(m1, m4), m5), m7), _add(m2, m4),  # upper-right and lower-left swapped
                 _add(m3, m5), _add(_add(_sub(m1, m2), m3), m6))


def mutant_off_diagonal_blocks_swapped(a, b):
    return _product(a, b, _multiply_swapped_blocks)


def mutant_crops_to_inner_dimension(a, b):
    shape_a, shape_b = _shape(a), _shape(b)
    if shape_a is None or shape_b is None:
        return ('reject', 'invalid-input')
    if shape_a[1] != shape_b[0]:
        return ('reject', 'shape-mismatch')
    size = 1
    while size < max(shape_a + shape_b):
        size *= 2
    full = _multiply(_padded(a, size), _padded(b, size))
    return ('ok', tuple(tuple(row[:shape_a[1]]) for row in full[:shape_a[0]]))  # should crop to shape_b[1]
