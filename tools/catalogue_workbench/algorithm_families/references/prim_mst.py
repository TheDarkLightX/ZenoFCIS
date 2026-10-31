"""Reference and finite domain for Prim's minimum spanning tree.

The reference enumerates every set of n-1 edge positions, keeps those that
connect all vertices, and selects the least (total weight, sum of positions).
Ordering edges by (weight, position) is the same as adding a tiny multiple of
the position to each weight, which makes all weights distinct and the minimum
tree unique; that tree minimizes the pair above.
"""
from itertools import combinations, product


def _valid(n, edges):
    if type(n) is not int or type(edges) is not tuple or n < 1:
        return False
    for edge in edges:
        if type(edge) is not tuple or len(edge) != 3 or any(type(x) is not int for x in edge):
            return False
        if edge[0] < 0 or edge[0] >= n or edge[1] < 0 or edge[1] >= n or edge[0] == edge[1]:
            return False
    return True


def _connects_all(n, chosen):
    label = list(range(n))
    changed = True
    while changed:
        changed = False
        for u, v, _ in chosen:
            smaller = min(label[u], label[v])
            if label[u] != smaller or label[v] != smaller:
                label[u] = label[v] = smaller
                changed = True
    return all(value == 0 for value in label)


def reference(n, edges):
    if not _valid(n, edges):
        return ('reject', 'invalid-input')
    best = None
    for positions in combinations(range(len(edges)), n - 1):
        if _connects_all(n, [edges[i] for i in positions]):
            key = (sum(edges[i][2] for i in positions), sum(positions))
            if best is None or key < best[0]:
                best = (key, positions)
    if best is None:
        return ('disconnected', None)
    return ('ok', (best[0][0], best[1]))


def cases():
    """n in 1..4: each pair u < v absent or with weight in {0,1,2}, edges in
    increasing pair order (4165 cases). n in {2, 3}: every sequence of 0..4 edges
    (u, v, w) with u != v in either orientation and w in {1, 2}, so parallel
    edges and every listing order occur (22962 cases). Six malformed inputs."""
    for n in range(1, 5):
        pairs = tuple(combinations(range(n), 2))
        for choice in product((None, 0, 1, 2), repeat=len(pairs)):
            yield (n, tuple((u, v, w) for (u, v), w in zip(pairs, choice) if w is not None))
    for n in (2, 3):
        kinds = tuple((u, v, w) for u in range(n) for v in range(n) if u != v for w in (1, 2))
        for length in range(5):
            for edges in product(kinds, repeat=length):
                yield (n, edges)
    yield (0, ())
    yield (True, ())
    yield (2, ((0, 0, 1),))
    yield (2, ((0, 2, 1),))
    yield (2, ((0, 1),))
    yield (2, ((0, 1, None),))
