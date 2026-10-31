"""Reference and finite domain for closed segment intersection.

Two closed segments meet when an endpoint of one lies on the other (tested by a
zero cross product and a nonpositive dot product), or, if they are not parallel,
when the unique crossing point of their lines has exact rational parameters
t and u in [0, 1]. Parallel segments with no endpoint on the other are
disjoint. No orientation signs or bounding boxes.
"""
from fractions import Fraction
from itertools import product


def _on_segment(p, a, b):
    cross = (b[0] - a[0]) * (p[1] - a[1]) - (b[1] - a[1]) * (p[0] - a[0])
    dot = (p[0] - a[0]) * (p[0] - b[0]) + (p[1] - a[1]) * (p[1] - b[1])
    return cross == 0 and dot <= 0


def reference(p1, p2, q1, q2):
    for p in (p1, p2, q1, q2):
        if type(p) is not tuple or len(p) != 2 or type(p[0]) is not int or type(p[1]) is not int:
            return ('reject', 'invalid-input')
    if _on_segment(p1, q1, q2) or _on_segment(p2, q1, q2) or _on_segment(q1, p1, p2) or _on_segment(q2, p1, p2):
        return ('ok', True)
    r = (p2[0] - p1[0], p2[1] - p1[1])
    s = (q2[0] - q1[0], q2[1] - q1[1])
    denominator = r[0] * s[1] - r[1] * s[0]
    if denominator == 0:
        return ('ok', False)
    w = (q1[0] - p1[0], q1[1] - p1[1])
    t = Fraction(w[0] * s[1] - w[1] * s[0], denominator)
    u = Fraction(w[0] * r[1] - w[1] * r[0], denominator)
    return ('ok', 0 <= t <= 1 and 0 <= u <= 1)


def cases():
    """Every choice of the four endpoints from the 4x3 grid {0,1,2,3} x {0,1,2}
    (12^4 = 20736 cases); three malformed inputs."""
    grid = tuple(product(range(4), range(3)))
    for p1, p2, q1, q2 in product(grid, repeat=4):
        yield (p1, p2, q1, q2)
    yield ((0, 0), (1, 1), (0, 1), 'x')
    yield ((0, 0), (1, 1), (0, True), (1, 0))
    yield ((0,), (1, 1), (0, 1), (1, 0))
