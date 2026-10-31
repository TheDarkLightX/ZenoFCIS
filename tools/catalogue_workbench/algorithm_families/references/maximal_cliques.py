"""Reference and finite domain for maximal cliques.

The reference tests every vertex subset (as a bitmask): it is reported when all
its pairs are adjacent and no outside vertex is adjacent to all of it. A subset
is a clique when it minus its lowest vertex is a clique and that vertex is
adjacent to the rest. No recursion or pivoting.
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
    closed = [1 << v for v in range(n)]  # each vertex with its neighbours, as a bitmask
    for u, v in edges:
        closed[u] |= 1 << v
        closed[v] |= 1 << u
    clique = [True] * (1 << n)
    for subset in range(1, 1 << n):
        lowest = subset & -subset
        clique[subset] = clique[subset ^ lowest] and closed[lowest.bit_length() - 1] & subset == subset
    found = []
    for subset in range(1 << n):
        if clique[subset] and not any(closed[w] & subset == subset
                                      for w in range(n) if not subset >> w & 1):
            found.append(tuple(v for v in range(n) if subset >> v & 1))
    return ('ok', tuple(sorted(found)))


def cases():
    """Every simple graph on 0..6 vertices (edges u < v in increasing order);
    every sequence of 0..3 edges on 3 vertices over the 6 ordered pairs u != v;
    five malformed inputs."""
    for n in range(7):
        pairs = tuple(combinations(range(n), 2))
        for mask in range(1 << len(pairs)):
            yield (n, tuple(pair for index, pair in enumerate(pairs) if mask >> index & 1))
    pairs = tuple((u, v) for u, v in product(range(3), repeat=2) if u != v)
    for length in range(4):
        for edges in product(pairs, repeat=length):
            yield (3, edges)
    yield (-1, ())
    yield (2, ((0, 0),))
    yield (2, ((0, 2),))
    yield (True, ())
    yield (2, ((0,),))
