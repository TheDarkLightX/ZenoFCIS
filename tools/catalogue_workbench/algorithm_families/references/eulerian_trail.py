"""Reference and finite domain for the lexicographically smallest Eulerian trail.

The reference is an exhaustive depth-first search over trails: start vertices in
increasing order, and from each vertex the remaining arcs by increasing target.
All complete trails have the same length, so the first one found is the
lexicographically smallest. No degree conditions are used.
"""
from itertools import combinations_with_replacement, product


def reference(n, arcs):
    if type(n) is not int or type(arcs) is not tuple or n < 0:
        return ('reject', 'invalid-input')
    for arc in arcs:
        if type(arc) is not tuple or len(arc) != 2:
            return ('reject', 'invalid-input')
        if any(type(v) is not int or v < 0 or v >= n for v in arc):
            return ('reject', 'invalid-input')
    if not arcs:
        return ('ok', ())
    remaining = {}
    for arc in arcs:
        remaining[arc] = remaining.get(arc, 0) + 1

    def extend(trail):
        if len(trail) == len(arcs) + 1:
            return tuple(trail)
        for v in range(n):
            arc = (trail[-1], v)
            if remaining.get(arc, 0):
                remaining[arc] -= 1
                trail.append(v)
                found = extend(trail)
                trail.pop()
                remaining[arc] += 1
                if found:
                    return found
        return None

    for start in range(n):
        found = extend([start])
        if found:
            return ('ok', found)
    return ('no-trail', None)


def cases():
    """Every multiset of arcs (self-loops allowed), listed in sorted order, with
    at most 3 arcs on 1 vertex, at most 4 on 2, at most 6 on 3 and at most 4 on 4
    vertices, plus n = 0 with no arcs; every sequence of 0..3 arcs on 3 vertices
    (any order); five malformed inputs."""
    yield (0, ())
    for n, most in ((1, 3), (2, 4), (3, 6), (4, 4)):
        kinds = tuple(product(range(n), repeat=2))
        for count in range(most + 1):
            for arcs in combinations_with_replacement(kinds, count):
                yield (n, arcs)
    kinds = tuple(product(range(3), repeat=2))
    for length in range(4):
        for arcs in product(kinds, repeat=length):
            yield (3, arcs)
    yield (-1, ())
    yield (2, ((0, 2),))
    yield (2, ((0,),))
    yield (True, ())
    yield (2, 'x')
