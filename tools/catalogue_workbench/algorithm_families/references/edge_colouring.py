"""Reference and finite domain for minimum edge colouring.

The reference lists the distinct edges in increasing order, tries k = 0, 1,
2, ... colours and, for each, every colour vector in lexicographic order
(itertools.product); the first in which no two edges sharing an endpoint have
equal colours is returned. No degree bound, backtracking or symmetry breaking.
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
    pairs = sorted(set(tuple(sorted(edge)) for edge in edges))
    touching = [(i, j) for i, j in combinations(range(len(pairs)), 2) if set(pairs[i]) & set(pairs[j])]
    k = 0
    while True:
        for colours in product(range(k), repeat=len(pairs)):
            if all(colours[i] != colours[j] for i, j in touching):
                return ('ok', tuple(pair + (colour,) for pair, colour in zip(pairs, colours)))
        k += 1


def cases():
    """Every simple graph on 0..5 vertices; every graph on 6 vertices with at
    most 5 edges (edges u < v in increasing order); every sequence of 0..3
    edges on 3 vertices over the 6 ordered pairs u != v (repeats, either
    orientation); five malformed inputs."""
    for n in range(7):
        pairs = tuple(combinations(range(n), 2))
        for mask in range(1 << len(pairs)):
            if n < 6 or bin(mask).count('1') <= 5:
                yield (n, tuple(pair for index, pair in enumerate(pairs) if mask >> index & 1))
    pairs = tuple((u, v) for u, v in product(range(3), repeat=2) if u != v)
    for length in range(4):
        for edges in product(pairs, repeat=length):
            yield (3, edges)
    yield (-1, ())
    yield (2, ((0, 0),))
    yield (2, ((2, 0),))
    yield (True, ())
    yield (2, ((1,),))
