"""Reference and finite domain for Floyd-Warshall.

The reference enumerates simple cycles to detect a negative cycle and, when there
is none, takes the least weight over all simple paths between each pair (with no
negative cycle a least-weight walk can always be shortened to a simple path).
"""
from itertools import permutations, product


def _valid(n, arcs):
    if type(n) is not int or type(arcs) is not tuple or n < 0:
        return False
    pairs = []
    for arc in arcs:
        if type(arc) is not tuple or len(arc) != 3 or any(type(x) is not int for x in arc):
            return False
        u, v = arc[0], arc[1]
        if u < 0 or u >= n or v < 0 or v >= n or u == v:
            return False
        pairs.append((u, v))
    return len(pairs) == len(set(pairs))


def reference(n, arcs):
    if not _valid(n, arcs):
        return ('reject', 'invalid-input')
    weight = {(u, v): w for u, v, w in arcs}
    for size in range(2, n + 1):
        for cycle in permutations(range(n), size):
            steps = [(cycle[i], cycle[(i + 1) % size]) for i in range(size)]
            if all(step in weight for step in steps) and sum(weight[step] for step in steps) < 0:
                return ('negative-cycle', None)
    dist = [[None] * n for _ in range(n)]
    for u in range(n):
        dist[u][u] = 0
        for v in range(n):
            if u == v:
                continue
            others = [x for x in range(n) if x != u and x != v]
            for size in range(len(others) + 1):
                for middle in permutations(others, size):
                    path = (u,) + middle + (v,)
                    steps = [(path[i], path[i + 1]) for i in range(len(path) - 1)]
                    if all(step in weight for step in steps):
                        total = sum(weight[step] for step in steps)
                        if dist[u][v] is None or total < dist[u][v]:
                            dist[u][v] = total
    return ('ok', tuple(tuple(row) for row in dist))


def cases():
    """n in 0..3: every assignment to each ordered pair u != v of no arc or a
    weight in {-1, 0, 1, 3}, arcs in increasing (u, v) order (15625 cases for
    n = 3). n = 4: every subset of the 12 arcs with weight table
    (3u + 2v) mod 5 - 1, and every subset with table (u + 2v) mod 4 (4096 each).
    Five malformed inputs."""
    for n in range(4):
        pairs = tuple((u, v) for u in range(n) for v in range(n) if u != v)
        for choice in product((None, -1, 0, 1, 3), repeat=len(pairs)):
            yield (n, tuple((u, v, w) for (u, v), w in zip(pairs, choice) if w is not None))
    pairs = tuple((u, v) for u in range(4) for v in range(4) if u != v)
    for table in (lambda u, v: (3 * u + 2 * v) % 5 - 1, lambda u, v: (u + 2 * v) % 4):
        for mask in range(1 << len(pairs)):
            yield (4, tuple((u, v, table(u, v)) for index, (u, v) in enumerate(pairs) if mask >> index & 1))
    yield (-1, ())
    yield (2, ((0, 0, 1),))
    yield (2, ((0, 1, 1), (0, 1, 2)))
    yield (2, ((0, 2, 1),))
    yield (2, ((0, 1),))
