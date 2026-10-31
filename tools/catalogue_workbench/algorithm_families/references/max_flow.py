"""Reference and finite domain for maximum flow.

The reference never builds a flow. It enumerates every vertex set containing the
source but not the sink, takes the least cut capacity (equal to the maximum flow
value by the max-flow min-cut theorem), and intersects all sets attaining it
(minimum cuts are closed under intersection, giving the smallest source side).
"""
from itertools import product


def _valid(n, arcs, source, sink):
    if type(n) is not int or type(arcs) is not tuple or type(source) is not int or type(sink) is not int:
        return False
    if n < 2 or source < 0 or source >= n or sink < 0 or sink >= n or source == sink:
        return False
    for arc in arcs:
        if type(arc) is not tuple or len(arc) != 3 or any(type(x) is not int for x in arc):
            return False
        u, v, c = arc
        if u < 0 or u >= n or v < 0 or v >= n or u == v or c < 0:
            return False
    return True


def reference(n, arcs, source, sink):
    if not _valid(n, arcs, source, sink):
        return ('reject', 'invalid-input')
    others = [v for v in range(n) if v != source and v != sink]
    least, sides = None, []
    for choice in product((False, True), repeat=len(others)):
        side = {source} | {v for v, inside in zip(others, choice) if inside}
        capacity = sum(c for u, v, c in arcs if u in side and v not in side)
        if least is None or capacity < least:
            least, sides = capacity, [side]
        elif capacity == least:
            sides.append(side)
    smallest = set.intersection(*sides)
    return ('ok', (least, tuple(sorted(smallest))))


def _all_assignments(n, capacities, source, sink):
    pairs = tuple((u, v) for u in range(n) for v in range(n) if u != v)
    for choice in product(capacities, repeat=len(pairs)):
        yield (n, tuple((u, v, c) for (u, v), c in zip(pairs, choice) if c), source, sink)


def cases():
    """(A) n in {2, 3}, source 0, sink n-1: every capacity in {0,1,2} on every
    ordered pair (0 means no arc). (B) n = 4, source 0, sink 3: every subset of the
    12 arcs with capacity 1. (C) n = 4, source 0, sink 3: every capacity in
    {0,1,2,3} on the 6 pairs u < v. (D) n = 3, source 0, sink 2: every sequence of
    0..3 arcs with capacity in {1, 2} (parallel arcs, any order). (E) n = 3: every
    source != sink with every subset of the 6 arcs at capacity 1. (F) n = 6,
    source 0, sink 5: every subset of the 7 arcs 0-1, 1-2, 2-5, 1-4, 4-5, 0-3, 3-2
    at capacity 1, where breadth-first search first finds 0-1-2-5 and the maximum
    needs that flow rerouted. (G) seven malformed inputs."""
    for n in (2, 3):
        yield from _all_assignments(n, (0, 1, 2), 0, n - 1)
    yield from _all_assignments(4, (0, 1), 0, 3)
    forward = tuple((u, v) for u in range(4) for v in range(4) if u < v)
    for choice in product((0, 1, 2, 3), repeat=len(forward)):
        yield (4, tuple((u, v, c) for (u, v), c in zip(forward, choice) if c), 0, 3)
    kinds = tuple((u, v, c) for u in range(3) for v in range(3) if u != v for c in (1, 2))
    for length in range(4):
        for arcs in product(kinds, repeat=length):
            yield (3, arcs, 0, 2)
    for source, sink in product(range(3), repeat=2):
        if source != sink:
            yield from _all_assignments(3, (0, 1), source, sink)
    gadget = ((0, 1), (1, 2), (2, 5), (1, 4), (4, 5), (0, 3), (3, 2))
    for mask in range(1 << len(gadget)):
        yield (6, tuple((u, v, 1) for index, (u, v) in enumerate(gadget) if mask >> index & 1), 0, 5)
    yield (1, (), 0, 0)
    yield (2, (), 0, 0)
    yield (2, ((0, 1, -1),), 0, 1)
    yield (2, ((0, 0, 1),), 0, 1)
    yield (2, ((0, 2, 1),), 0, 1)
    yield (2, ((0, 1),), 0, 1)
    yield (2, (), 0, 2)
