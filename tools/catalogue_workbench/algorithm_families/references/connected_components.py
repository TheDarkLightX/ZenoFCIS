"""Reference and finite domain for connected components.

The reference starts with every vertex labelled by itself and repeatedly gives
both ends of every edge the smaller of their labels until nothing changes; no
graph search.
"""
from itertools import combinations, product


def reference(n, edges):
    if type(n) is not int or type(edges) is not tuple or n < 0:
        return ('reject', 'invalid-input')
    for edge in edges:
        if type(edge) is not tuple or len(edge) != 2:
            return ('reject', 'invalid-input')
        if any(type(v) is not int or v < 0 or v >= n for v in edge):
            return ('reject', 'invalid-input')
    label = list(range(n))
    changed = True
    while changed:
        changed = False
        for u, v in edges:
            smaller = min(label[u], label[v])
            if label[u] != smaller or label[v] != smaller:
                label[u] = label[v] = smaller
                changed = True
    return ('ok', tuple(label))


def simple_graphs(n):
    pairs = tuple(combinations(range(n), 2))
    for mask in range(1 << len(pairs)):
        yield tuple(pair for index, pair in enumerate(pairs) if mask >> index & 1)


def cases():
    """Every simple graph on 0..6 vertices (edges (u, v) with u < v in increasing
    order); every sequence of 0..3 edges on 3 vertices over all 9 ordered pairs,
    including self-loops and repeats; six malformed inputs."""
    for n in range(7):
        for edges in simple_graphs(n):
            yield (n, edges)
    pairs = tuple(product(range(3), repeat=2))
    for length in range(4):
        for edges in product(pairs, repeat=length):
            yield (3, edges)
    yield (-1, ())
    yield (True, ())
    yield (2, 'x')
    yield (2, ((0, 2),))
    yield (2, ((0,),))
    yield (2, ((0, True),))
