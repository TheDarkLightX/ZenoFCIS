"""Reference and finite domain for transitive closure.

The reference forms boolean matrix powers A, A^2, ..., A^n (walks of each
length; longer walks add nothing) and takes their union; no Warshall rounds.
"""
from itertools import product


def reference(n, arcs):
    if type(n) is not int or type(arcs) is not tuple or n < 0:
        return ('reject', 'invalid-input')
    for arc in arcs:
        if type(arc) is not tuple or len(arc) != 2:
            return ('reject', 'invalid-input')
        if any(type(v) is not int or v < 0 or v >= n for v in arc):
            return ('reject', 'invalid-input')
    adjacency = [[(u, v) in arcs for v in range(n)] for u in range(n)]
    power = [row[:] for row in adjacency]
    union = [row[:] for row in adjacency]
    for _ in range(n - 1):
        power = [[any(power[u][w] and adjacency[w][v] for w in range(n)) for v in range(n)]
                 for u in range(n)]
        union = [[union[u][v] or power[u][v] for v in range(n)] for u in range(n)]
    return ('ok', tuple(tuple(v for v in range(n) if union[u][v]) for u in range(n)))


def cases():
    """Every directed graph with self-loops allowed on 0..3 vertices (531 cases);
    every loop-free directed graph on 4 vertices (4096 cases); arcs in increasing
    order; four malformed inputs."""
    for n in range(4):
        pairs = tuple(product(range(n), repeat=2))
        for mask in range(1 << len(pairs)):
            yield (n, tuple(pair for index, pair in enumerate(pairs) if mask >> index & 1))
    pairs = tuple((u, v) for u in range(4) for v in range(4) if u != v)
    for mask in range(1 << len(pairs)):
        yield (4, tuple(pair for index, pair in enumerate(pairs) if mask >> index & 1))
    yield (-1, ())
    yield (2, ((0, 2),))
    yield (2, ((0,),))
    yield (True, ())
