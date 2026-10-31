"""Reference and finite domain for winding-number point location.

The reference first tests every edge for containing the point (zero cross
product and nonpositive dot product). Otherwise it sums quarter turns: each
vertex is assigned a half-open quadrant around the point, an edge contributes
the change of quadrant (+1 or -1), and a jump across two quadrants contributes
+2 or -2 by the sign of the cross product. The sum is four times the winding
number. No crossing rules.
"""
from itertools import permutations, product


def _quadrant(dx, dy):
    if dx > 0 and dy >= 0:
        return 0
    if dx <= 0 and dy > 0:
        return 1
    if dx < 0 and dy <= 0:
        return 2
    return 3


def reference(polygon, point):
    def is_point(p):
        return type(p) is tuple and len(p) == 2 and type(p[0]) is int and type(p[1]) is int
    if type(polygon) is not tuple or len(polygon) < 3 or not is_point(point):
        return ('reject', 'invalid-input')
    if not all(is_point(p) for p in polygon):
        return ('reject', 'invalid-input')
    px, py = point
    edges = [(polygon[i], polygon[(i + 1) % len(polygon)]) for i in range(len(polygon))]
    for a, b in edges:
        cross = (a[0] - px) * (b[1] - py) - (a[1] - py) * (b[0] - px)
        dot = (a[0] - px) * (b[0] - px) + (a[1] - py) * (b[1] - py)
        if cross == 0 and dot <= 0:
            return ('ok', 'boundary')
    quarter_turns = 0
    for a, b in edges:
        change = (_quadrant(b[0] - px, b[1] - py) - _quadrant(a[0] - px, a[1] - py)) % 4
        if change == 1:
            quarter_turns += 1
        elif change == 3:
            quarter_turns -= 1
        elif change == 2:
            cross = (a[0] - px) * (b[1] - py) - (a[1] - py) * (b[0] - px)
            quarter_turns += 2 if cross > 0 else -2
    return ('ok', 'inside' if quarter_turns else 'outside')


def cases():
    """Polygons: every sequence of 3 vertices from the grid {0,2,4}^2 (729) and
    every sequence of 4 distinct vertices from it (3024), so degenerate,
    repeated-vertex and self-intersecting chains occur. Each is located against
    every point of {0,...,4}^2 (25). Four malformed inputs."""
    grid = tuple(product((0, 2, 4), repeat=2))
    queries = tuple(product(range(5), repeat=2))
    polygons = tuple(product(grid, repeat=3)) + tuple(permutations(grid, 4))
    for polygon in polygons:
        for point in queries:
            yield (polygon, point)
    yield (((0, 0), (2, 0)), (1, 1))
    yield (((0, 0), (2, 0), (0, 2)), (1,))
    yield (((0, 0), (2, 0), (0, True)), (1, 1))
    yield ('x', (1, 1))
