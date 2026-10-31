"""Reference and finite domain for graph isomorphism.

The reference tries every permutation of the vertices in lexicographic order
(itertools.permutations) and returns the first that maps the edge set of the
first graph exactly onto the edge set of the second; no colouring or pruning.
"""
from itertools import combinations, permutations, product


def _edge_set(n, edges):
    if type(edges) is not tuple:
        return None
    result = set()
    for edge in edges:
        if type(edge) is not tuple or len(edge) != 2:
            return None
        if any(type(v) is not int or v < 0 or v >= n for v in edge) or edge[0] == edge[1]:
            return None
        result.add(frozenset(edge))
    return result


def reference(n, first, second):
    if type(n) is not int or n < 0:
        return ('reject', 'invalid-input')
    edges_first, edges_second = _edge_set(n, first), _edge_set(n, second)
    if edges_first is None or edges_second is None:
        return ('reject', 'invalid-input')
    for image in permutations(range(n)):
        if {frozenset(image[v] for v in edge) for edge in edges_first} == edges_second:
            return ('ok', image)
    return ('not-isomorphic', None)


def _graphs(n):
    pairs = tuple(combinations(range(n), 2))
    for mask in range(1 << len(pairs)):
        yield tuple(pair for index, pair in enumerate(pairs) if mask >> index & 1)


def _relabel(edges, image):
    return tuple(sorted(tuple(sorted((image[u], image[v]))) for u, v in edges))


def cases():
    """Every ordered pair of simple graphs on the same 0..4 vertices (4166);
    for every simple graph G on 5 vertices: G with its image under v -> v+1 mod
    5, G with its image under v -> 4-v, and G with G after toggling both pairs
    (0,1) and (2,3) (3072); every pair of sequences of 0..2 edges on 3 vertices
    over the 6 ordered pairs u != v (1849); six malformed inputs."""
    for n in range(5):
        graphs = tuple(_graphs(n))
        for first in graphs:
            for second in graphs:
                yield (n, first, second)
    toggled = {(0, 1), (2, 3)}
    for edges in _graphs(5):
        yield (5, edges, _relabel(edges, (1, 2, 3, 4, 0)))
        yield (5, edges, _relabel(edges, (4, 3, 2, 1, 0)))
        yield (5, edges, tuple(sorted(set(edges) ^ toggled)))
    pairs = tuple((u, v) for u, v in product(range(3), repeat=2) if u != v)
    sequences = tuple(edges for length in range(3) for edges in product(pairs, repeat=length))
    for first in sequences:
        for second in sequences:
            yield (3, first, second)
    yield (-1, (), ())
    yield (True, (), ())
    yield (2, ((0, 0),), ())
    yield (2, (), ((1, 2),))
    yield (2, ((0, 1),), 'x')
    yield (2, ((0,),), ((0, 1),))
