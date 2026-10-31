"""Reference and finite domain for bipartite matching with a Konig cover.

The reference enumerates every matching (each left vertex unmatched or given a
distinct neighbour), takes the largest size, collects the left vertices left
unmatched by some maximum matching, and forms the cover from the other left
vertices and the neighbours of those. It never searches for augmenting paths.
"""
from itertools import product


def reference(left, right, edges):
    if type(left) is not int or type(right) is not int or type(edges) is not tuple:
        return ('reject', 'invalid-input')
    if left < 0 or right < 0:
        return ('reject', 'invalid-input')
    for edge in edges:
        if type(edge) is not tuple or len(edge) != 2 or any(type(x) is not int for x in edge):
            return ('reject', 'invalid-input')
        if edge[0] < 0 or edge[0] >= left or edge[1] < 0 or edge[1] >= right:
            return ('reject', 'invalid-input')
    options = [[None] + sorted({r for l, r in edges if l == u}) for u in range(left)]
    matchings = []
    for choice in product(*options):
        taken = [r for r in choice if r is not None]
        if len(taken) == len(set(taken)):
            matchings.append(choice)
    size = max(sum(r is not None for r in choice) for choice in matchings)
    sometimes_free = {u for choice in matchings if sum(r is not None for r in choice) == size
                      for u in range(left) if choice[u] is None}
    cover_left = tuple(u for u in range(left) if u not in sometimes_free)
    cover_right = tuple(sorted({r for l, r in edges if l in sometimes_free}))
    return ('ok', (size, cover_left, cover_right))


def cases():
    """Every bipartite graph with 0..3 left and 0..3 right vertices (689 cases)
    and with (3, 4) or (4, 3) vertices (8192 cases), edges in increasing order;
    every sequence of 0..3 edges on 2 + 2 vertices (repeats, any order: 85
    cases); five malformed inputs."""
    sizes = [(left, right) for left in range(4) for right in range(4)] + [(3, 4), (4, 3)]
    for left, right in sizes:
        pairs = tuple(product(range(left), range(right)))
        for mask in range(1 << len(pairs)):
            yield (left, right, tuple(pair for index, pair in enumerate(pairs) if mask >> index & 1))
    pairs = tuple(product(range(2), range(2)))
    for length in range(4):
        for edges in product(pairs, repeat=length):
            yield (2, 2, edges)
    yield (-1, 1, ())
    yield (1, 1, ((0, 1),))
    yield (1, 1, ((0,),))
    yield (True, 1, ())
    yield (1, 1, 'x')
