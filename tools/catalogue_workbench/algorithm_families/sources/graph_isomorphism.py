"""Graph isomorphism by colour refinement and backtracking. The vertices of
both graphs are coloured together, starting from one colour; each round gives
every vertex the pair (its colour, the sorted colours of its neighbours) and
renames the distinct pairs of both graphs by one shared sorted list, until the
number of colours stops growing (Weisfeiler and Leman). Any isomorphism maps a
vertex to a vertex of the same final colour, so if the two multisets of colours
differ there is none; otherwise the search maps vertices 0, 1, ... in order to
unused vertices of the same colour, smallest first, checking adjacency and
non-adjacency with every vertex already mapped. The first complete map is the
lexicographically smallest isomorphism (Read and Corneil; McKay and Piperno).

(n, first, second): n >= 0 and two tuples of (u, v) pairs with u != v in
0..n-1; repeats and either orientation name one edge. Result: ('ok', image)
with image[v] the vertex of second matched to vertex v of first;
('not-isomorphic', None) when no isomorphism exists. ('reject',
'invalid-input') for malformed input or a self-loop.
"""


def _valid_edges(n, edges):
    return type(edges) is tuple and all(
        type(edge) is tuple and len(edge) == 2 and all(type(v) is int and 0 <= v < n for v in edge)
        and edge[0] != edge[1] for edge in edges)


def _valid(n, first, second):
    return type(n) is int and n >= 0 and _valid_edges(n, first) and _valid_edges(n, second)


def _neighbours(n, edges):
    adjacent = [set() for _ in range(n)]
    for u, v in edges:
        adjacent[u].add(v)
        adjacent[v].add(u)
    return [frozenset(vertices) for vertices in adjacent]


def _refine(n, graphs, signature):
    """Shared stable colouring of both graphs; signature builds one round's key."""
    colours = [[0] * n for _ in graphs]
    count = 1 if n else 0
    while True:
        keys = [[signature(colours[g], graphs[g], v) for v in range(n)] for g in range(len(graphs))]
        names = {key: index for index, key in enumerate(sorted({key for row in keys for key in row}))}
        colours = [[names[key] for key in row] for row in keys]
        if len(names) == count:
            return colours
        count = len(names)


def _sorted_signature(colour, adjacent, v):
    return (colour[v], tuple(sorted(colour[w] for w in adjacent[v])))


def _search(n, first, second, colour_first, colour_second, image, used, consistent):
    v = len(image)
    if v == n:
        return True
    for w in range(n):
        if w in used or colour_second[w] != colour_first[v]:
            continue
        if consistent(first, second, image, v, w):
            image.append(w)
            used.add(w)
            if _search(n, first, second, colour_first, colour_second, image, used, consistent):
                return True
            image.pop()
            used.discard(w)
    return False


def _consistent(first, second, image, v, w):
    return all((u in first[v]) == (image[u] in second[w]) for u in range(v))


def _isomorphism(n, first, second, signature=_sorted_signature, consistent=_consistent):
    graphs = (_neighbours(n, first), _neighbours(n, second))
    colour_first, colour_second = _refine(n, graphs, signature)
    if sorted(colour_first) != sorted(colour_second):
        return ('not-isomorphic', None)
    image = []
    if _search(n, graphs[0], graphs[1], colour_first, colour_second, image, set(), consistent):
        return ('ok', tuple(image))
    return ('not-isomorphic', None)


def isomorphism(n, first, second):
    if not _valid(n, first, second):
        return ('reject', 'invalid-input')
    return _isomorphism(n, first, second)


# Deliberately wrong variants; check() must refute each on the finite domain.

def mutant_skips_adjacency_check(n, first, second):
    if not _valid(n, first, second):
        return ('reject', 'invalid-input')
    return _isomorphism(n, first, second, consistent=lambda first, second, image, v, w: True)


def _unsorted_signature(colour, adjacent, v):
    return (colour[v], tuple(colour[w] for w in adjacent[v]))  # set order, not sorted: not invariant


def mutant_unsorted_neighbour_colours(n, first, second):
    if not _valid(n, first, second):
        return ('reject', 'invalid-input')
    return _isomorphism(n, first, second, signature=_unsorted_signature)


def mutant_returns_inverse_map(n, first, second):
    if not _valid(n, first, second):
        return ('reject', 'invalid-input')
    result = _isomorphism(n, first, second)
    if result[0] != 'ok':
        return result
    inverse = [0] * n
    for v, w in enumerate(result[1]):
        inverse[w] = v  # maps second onto first instead
    return ('ok', tuple(inverse))
