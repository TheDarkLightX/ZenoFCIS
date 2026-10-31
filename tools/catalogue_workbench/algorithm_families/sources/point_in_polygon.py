"""Point location against a closed polygonal chain by the winding number with
half-open crossing rules and exact integer orientation tests (Hormann and
Agathos 2001; O'Rourke, Computational Geometry in C, 7.4). Upward edges with
the point strictly to their left count +1, downward edges with the point strictly
to their right count -1.

(polygon, point): polygon is a tuple of at least 3 (x, y) int vertices, closed
implicitly from the last vertex back to the first; it may self-intersect and may
repeat vertices. point is an (x, y) int pair. Result: ('ok', 'boundary') when the
point lies on some closed edge; otherwise ('ok', 'inside') when the winding
number is nonzero and ('ok', 'outside') when it is zero.
('reject', 'invalid-input') for malformed input or fewer than 3 vertices.
"""


def _valid(polygon, point):
    def is_point(p):
        return type(p) is tuple and len(p) == 2 and type(p[0]) is int and type(p[1]) is int
    return type(polygon) is tuple and len(polygon) >= 3 and all(map(is_point, polygon)) and is_point(point)


def _edges(polygon):
    return zip(polygon, polygon[1:] + polygon[:1])


def _on_edge(a, b, point, side):
    return (side == 0 and min(a[0], b[0]) <= point[0] <= max(a[0], b[0])
            and min(a[1], b[1]) <= point[1] <= max(a[1], b[1]))


def _side(a, b, point):
    return (b[0] - a[0]) * (point[1] - a[1]) - (b[1] - a[1]) * (point[0] - a[0])


def locate(polygon, point):
    if not _valid(polygon, point):
        return ('reject', 'invalid-input')
    winding = 0
    for a, b in _edges(polygon):
        side = _side(a, b, point)
        if _on_edge(a, b, point, side):
            return ('ok', 'boundary')
        if a[1] <= point[1] < b[1] and side > 0:
            winding += 1
        elif b[1] <= point[1] < a[1] and side < 0:
            winding -= 1
    return ('ok', 'inside' if winding else 'outside')


# Deliberately wrong variants; check() must refute each on the finite domain.

def mutant_misses_horizontal_boundary(polygon, point):
    if not _valid(polygon, point):
        return ('reject', 'invalid-input')
    winding = 0
    for a, b in _edges(polygon):
        side = _side(a, b, point)
        if a[1] != b[1] and _on_edge(a, b, point, side):  # horizontal edges are never boundary
            return ('ok', 'boundary')
        if a[1] <= point[1] < b[1] and side > 0:
            winding += 1
        elif b[1] <= point[1] < a[1] and side < 0:
            winding -= 1
    return ('ok', 'inside' if winding else 'outside')


def mutant_closed_crossing_rule(polygon, point):
    if not _valid(polygon, point):
        return ('reject', 'invalid-input')
    winding = 0
    for a, b in _edges(polygon):
        side = _side(a, b, point)
        if _on_edge(a, b, point, side):
            return ('ok', 'boundary')
        if a[1] <= point[1] <= b[1] and side > 0:  # a crossing at a vertex is counted twice
            winding += 1
        elif b[1] <= point[1] <= a[1] and side < 0:
            winding -= 1
    return ('ok', 'inside' if winding else 'outside')


def mutant_ignores_edge_direction(polygon, point):
    if not _valid(polygon, point):
        return ('reject', 'invalid-input')
    crossings = 0
    for a, b in _edges(polygon):
        side = _side(a, b, point)
        if _on_edge(a, b, point, side):
            return ('ok', 'boundary')
        if (a[1] <= point[1] < b[1] and side > 0) or (b[1] <= point[1] < a[1] and side < 0):
            crossings += 1  # downward crossings should subtract
    return ('ok', 'inside' if crossings else 'outside')
