"""Reference and finite domain for k-d tree nearest neighbour.

The reference scans every point and takes the least (squared distance,
position); no tree.
"""
from itertools import product


def reference(points, query):
    def is_point(p):
        return type(p) is tuple and len(p) == 2 and type(p[0]) is int and type(p[1]) is int
    if type(points) is not tuple or len(points) == 0 or not is_point(query):
        return ('reject', 'invalid-input')
    if not all(is_point(p) for p in points):
        return ('reject', 'invalid-input')
    return ('ok', min(range(len(points)),
                      key=lambda i: ((points[i][0] - query[0]) ** 2 + (points[i][1] - query[1]) ** 2, i)))


def cases():
    """Every sequence of 1..4 points of the grid {0,1,2}^2 (repeats, any order:
    7380) with every query point of that grid (9); four malformed inputs."""
    grid = tuple(product(range(3), repeat=2))
    for length in range(1, 5):
        for points in product(grid, repeat=length):
            for query in grid:
                yield (points, query)
    yield ((), (0, 0))
    yield (((0, 0),), (0,))
    yield (((0, True),), (0, 0))
    yield ('x', (0, 0))
