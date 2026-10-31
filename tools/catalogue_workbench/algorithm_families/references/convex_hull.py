"""Reference and finite domain for the monotone-chain convex hull.

The reference keeps the distinct points that lie on no closed segment between
two other points and in no closed triangle of three other points (in the plane,
a point inside the hull of a set lies in such a segment or triangle). It then
orders those corners by the exact slope, as a Fraction, from the smallest point,
with a vertical direction last. No chains or stacks.
"""
from fractions import Fraction
from itertools import combinations, product


def _cross(o, a, b):
    return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])


def _on_segment(p, a, b):
    dot = (p[0] - a[0]) * (p[0] - b[0]) + (p[1] - a[1]) * (p[1] - b[1])
    return _cross(a, b, p) == 0 and dot <= 0


def _in_triangle(p, a, b, c):
    signs = (_cross(a, b, p), _cross(b, c, p), _cross(c, a, p))
    return all(s >= 0 for s in signs) or all(s <= 0 for s in signs)


def reference(points):
    if type(points) is not tuple:
        return ('reject', 'invalid-input')
    for p in points:
        if type(p) is not tuple or len(p) != 2 or type(p[0]) is not int or type(p[1]) is not int:
            return ('reject', 'invalid-input')
    distinct = sorted(set(points))
    corners = []
    for p in distinct:
        others = [q for q in distinct if q != p]
        if any(_on_segment(p, a, b) for a, b in combinations(others, 2)):
            continue
        if any(_cross(a, b, c) != 0 and _in_triangle(p, a, b, c) for a, b, c in combinations(others, 3)):
            continue
        corners.append(p)
    if len(corners) <= 1:
        return ('ok', tuple(corners))
    first = corners[0]

    def direction(q):
        dx, dy = q[0] - first[0], q[1] - first[1]
        return (0, Fraction(dy, dx)) if dx > 0 else (1, 0)

    return ('ok', (first,) + tuple(sorted(corners[1:], key=direction)))


def cases():
    """Every subset of the 3x3 grid {0,1,2}^2 (512, sorted); every sequence of
    0..4 points of that grid with repeats in any order (7381); every subset of at
    most 5 points of the 4x4 grid {0,1,2,3}^2 (6885, sorted); four malformed
    inputs."""
    small = tuple(product(range(3), repeat=2))
    for mask in range(1 << len(small)):
        yield (tuple(p for index, p in enumerate(small) if mask >> index & 1),)
    for length in range(5):
        for points in product(small, repeat=length):
            yield (points,)
    large = tuple(product(range(4), repeat=2))
    for count in range(6):
        for points in combinations(large, count):
            yield (points,)
    for bad in ('x', ((0, 0), (1,)), ((0, True),), ((0, 0), 'p')):
        yield (bad,)
