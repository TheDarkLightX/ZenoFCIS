"""Nearest neighbour by a two-dimensional k-d tree (Bentley 1975; search as in
Friedman, Bentley and Finkel 1977): median splits on alternating axes, then a
branch-and-bound search that visits the far side of a split unless the squared
distance to the splitting line exceeds the best squared distance found.

(points, query): points is a nonempty tuple of (x, y) int pairs (repeats
allowed); query is an (x, y) int pair. Result: ('ok', index) with the position of
the point at least squared Euclidean distance from query; among equally close
points the smallest position wins. ('reject', 'invalid-input') for malformed or
empty input.
"""


def _valid(points, query):
    def is_point(p):
        return type(p) is tuple and len(p) == 2 and type(p[0]) is int and type(p[1]) is int
    return type(points) is tuple and len(points) > 0 and all(map(is_point, points)) and is_point(query)


def _build(points, indices, depth):
    if not indices:
        return None
    axis = depth % 2
    ordered = sorted(indices, key=lambda i: (points[i][axis], i))
    middle = len(ordered) // 2
    return (ordered[middle], axis, _build(points, ordered[:middle], depth + 1),
            _build(points, ordered[middle + 1:], depth + 1))


def _search(points, node, query, best, visit_far):
    """best is the least (squared distance, index) so far, or None."""
    if node is None:
        return best
    index, axis, smaller, larger = node
    point = points[index]
    key = ((point[0] - query[0]) ** 2 + (point[1] - query[1]) ** 2, index)
    if best is None or key < best:
        best = key
    difference = query[axis] - point[axis]
    near, far = (smaller, larger) if difference < 0 else (larger, smaller)
    best = _search(points, near, query, best, visit_far)
    if visit_far(difference * difference, best[0]):
        best = _search(points, far, query, best, visit_far)
    return best


def _unless_farther(line_distance, best_distance):
    return line_distance <= best_distance  # an equally close point may have a smaller index


def nearest_neighbour(points, query):
    if not _valid(points, query):
        return ('reject', 'invalid-input')
    tree = _build(points, list(range(len(points))), 0)
    return ('ok', _search(points, tree, query, None, _unless_farther)[1])


# Deliberately wrong variants; check() must refute each on the finite domain.

def mutant_prunes_equal_distance(points, query):
    if not _valid(points, query):
        return ('reject', 'invalid-input')
    tree = _build(points, list(range(len(points))), 0)
    return ('ok', _search(points, tree, query, None, lambda line, best: line < best)[1])


def mutant_never_visits_far_side(points, query):
    if not _valid(points, query):
        return ('reject', 'invalid-input')
    tree = _build(points, list(range(len(points))), 0)
    return ('ok', _search(points, tree, query, None, lambda line, best: False)[1])
