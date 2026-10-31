"""Convex hull of integer points by Andrew's monotone chain (Andrew 1979), using
exact integer orientation tests.

points: tuple of (x, y) int pairs; repeats allowed. Result: ('ok', hull) with
the hull's corner points in counterclockwise order, starting from the smallest
point in (x, y) order; points on the hull boundary that are not corners are
left out. Degenerate inputs: () for no points, (p,) for one distinct point, and
the two extreme points (smaller first) when all distinct points are collinear.
('reject', 'invalid-input') for malformed input.
"""


def _valid(points):
    return type(points) is tuple and all(
        type(p) is tuple and len(p) == 2 and type(p[0]) is int and type(p[1]) is int for p in points)


def _cross(o, a, b):
    return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])


def _chain(ordered, keep_collinear=False):
    chain = []
    for p in ordered:
        while len(chain) >= 2 and (_cross(chain[-2], chain[-1], p) < 0 if keep_collinear
                                   else _cross(chain[-2], chain[-1], p) <= 0):
            chain.pop()
        chain.append(p)
    return chain


def convex_hull(points):
    if not _valid(points):
        return ('reject', 'invalid-input')
    unique = sorted(set(points))
    if len(unique) <= 2:
        return ('ok', tuple(unique))
    lower, upper = _chain(unique), _chain(reversed(unique))
    return ('ok', tuple(lower[:-1] + upper[:-1]))


# Deliberately wrong variants; check() must refute each on the finite domain.

def mutant_keeps_collinear_points(points):
    if not _valid(points):
        return ('reject', 'invalid-input')
    unique = sorted(set(points))
    if len(unique) <= 2:
        return ('ok', tuple(unique))
    lower, upper = _chain(unique, True), _chain(reversed(unique), True)
    return ('ok', tuple(lower[:-1] + upper[:-1]))


def mutant_clockwise_order(points):
    if not _valid(points):
        return ('reject', 'invalid-input')
    unique = sorted(set(points))
    if len(unique) <= 2:
        return ('ok', tuple(unique))
    lower, upper = _chain(unique), _chain(reversed(unique))
    hull = lower[:-1] + upper[:-1]
    return ('ok', tuple(hull[:1] + hull[:0:-1]))


def mutant_repeated_points_kept(points):
    if not _valid(points):
        return ('reject', 'invalid-input')
    ordered = sorted(points)  # repeats are not removed
    if len(ordered) <= 2:
        return ('ok', tuple(ordered))
    lower, upper = _chain(ordered), _chain(reversed(ordered))
    return ('ok', tuple(lower[:-1] + upper[:-1]))
