"""Intersection test for two closed segments with exact integer orientation
predicates (CLRS 33.1): the segments meet when each straddles the other's line,
or when an endpoint is collinear with the other segment and inside its bounding
box. Degenerate segments (a single point) are allowed.

(p1, p2, q1, q2): four (x, y) int pairs; the segments are [p1, p2] and
[q1, q2]. Result: ('ok', True) when they share at least one point, else
('ok', False). ('reject', 'invalid-input') for malformed input.
"""


def _valid(points):
    return all(type(p) is tuple and len(p) == 2 and type(p[0]) is int and type(p[1]) is int
               for p in points)


def _orientation(a, b, c):
    return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])


def _in_box(a, b, c):
    return min(a[0], b[0]) <= c[0] <= max(a[0], b[0]) and min(a[1], b[1]) <= c[1] <= max(a[1], b[1])


def _straddles(d1, d2):
    return (d1 > 0 and d2 < 0) or (d1 < 0 and d2 > 0)


def segments_intersect(p1, p2, q1, q2):
    if not _valid((p1, p2, q1, q2)):
        return ('reject', 'invalid-input')
    d1, d2 = _orientation(q1, q2, p1), _orientation(q1, q2, p2)
    d3, d4 = _orientation(p1, p2, q1), _orientation(p1, p2, q2)
    if _straddles(d1, d2) and _straddles(d3, d4):
        return ('ok', True)
    touching = ((d1 == 0 and _in_box(q1, q2, p1)) or (d2 == 0 and _in_box(q1, q2, p2))
                or (d3 == 0 and _in_box(p1, p2, q1)) or (d4 == 0 and _in_box(p1, p2, q2)))
    return ('ok', touching)


# Deliberately wrong variants; check() must refute each on the finite domain.

def mutant_touching_not_counted(p1, p2, q1, q2):
    if not _valid((p1, p2, q1, q2)):
        return ('reject', 'invalid-input')
    d1, d2 = _orientation(q1, q2, p1), _orientation(q1, q2, p2)
    d3, d4 = _orientation(p1, p2, q1), _orientation(p1, p2, q2)
    return ('ok', _straddles(d1, d2) and _straddles(d3, d4))  # only proper crossings


def mutant_one_sided_straddle(p1, p2, q1, q2):
    if not _valid((p1, p2, q1, q2)):
        return ('reject', 'invalid-input')
    d1, d2 = _orientation(q1, q2, p1), _orientation(q1, q2, p2)
    d3, d4 = _orientation(p1, p2, q1), _orientation(p1, p2, q2)
    if _straddles(d1, d2):  # whether q straddles p's line is never checked
        return ('ok', True)
    touching = ((d1 == 0 and _in_box(q1, q2, p1)) or (d2 == 0 and _in_box(q1, q2, p2))
                or (d3 == 0 and _in_box(p1, p2, q1)) or (d4 == 0 and _in_box(p1, p2, q2)))
    return ('ok', touching)


def _in_x_range(a, b, c):
    return min(a[0], b[0]) <= c[0] <= max(a[0], b[0])


def mutant_box_checks_x_only(p1, p2, q1, q2):
    if not _valid((p1, p2, q1, q2)):
        return ('reject', 'invalid-input')
    d1, d2 = _orientation(q1, q2, p1), _orientation(q1, q2, p2)
    d3, d4 = _orientation(p1, p2, q1), _orientation(p1, p2, q2)
    if _straddles(d1, d2) and _straddles(d3, d4):
        return ('ok', True)
    touching = ((d1 == 0 and _in_x_range(q1, q2, p1)) or (d2 == 0 and _in_x_range(q1, q2, p2))
                or (d3 == 0 and _in_x_range(p1, p2, q1)) or (d4 == 0 and _in_x_range(p1, p2, q2)))
    return ('ok', touching)
