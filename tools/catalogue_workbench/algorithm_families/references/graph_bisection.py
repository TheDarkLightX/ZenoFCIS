"""Reference and finite domain for minimum bisection.

The reference scans every choice of floor(n/2) vertices in lexicographic order
(itertools.combinations), counts the distinct edges with exactly one end among
them, and returns the first choice with the least count; no bound or pruning.
"""
from itertools import combinations, product


def reference(n, edges):
    if type(n) is not int or type(edges) is not tuple or n < 0:
        return ('reject', 'invalid-input')
    for edge in edges:
        if type(edge) is not tuple or len(edge) != 2:
            return ('reject', 'invalid-input')
        if any(type(v) is not int or v < 0 or v >= n for v in edge) or edge[0] == edge[1]:
            return ('reject', 'invalid-input')
    pairs = set(frozenset(edge) for edge in edges)
    least, chosen = None, None
    for side in combinations(range(n), n // 2):
        cut = sum(1 for pair in pairs if len(pair & set(side)) == 1)
        if least is None or cut < least:
            least, chosen = cut, side
    return ('ok', (least, chosen))


def cases():
    """Every simple graph on 0..6 vertices (edges u < v in increasing order);
    every sequence of 0..3 edges on 3 vertices over the 6 ordered pairs u != v
    (repeats, either orientation); five malformed inputs."""
    for n in range(7):
        pairs = tuple(combinations(range(n), 2))
        for mask in range(1 << len(pairs)):
            yield (n, tuple(pair for index, pair in enumerate(pairs) if mask >> index & 1))
    pairs = tuple((u, v) for u, v in product(range(3), repeat=2) if u != v)
    for length in range(4):
        for edges in product(pairs, repeat=length):
            yield (3, edges)
    yield (-1, ())
    yield (4, ((3, 3),))
    yield (4, ((0, 4),))
    yield (True, ())
    yield (4, ((0, 1), None))
