"""Reference and finite domain for maximum independent set.

The reference scans vertex subsets by decreasing size, each size in
lexicographic order (itertools.combinations), and returns the first in which no
edge has both ends; no branching, reduction rules or self-reduction.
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
    for size in range(n, -1, -1):
        for chosen in combinations(range(n), size):
            if not any(u in chosen and v in chosen for u, v in edges):
                return ('ok', chosen)
    raise AssertionError('the empty set is always independent')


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
    yield (2, ((1, 1),))
    yield (2, ((0, 2),))
    yield (False, ())
    yield (2, ((0, 1, 1),))
