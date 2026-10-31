"""Minimum bisection by branch and bound. Vertices are assigned in increasing
order, first to the side S, which must end with floor(n/2) vertices, and then
to the other side, which holds the rest. A branch is abandoned when the edges
already cut, plus, for each unassigned vertex, the fewer of its edges to the
two assigned sides, reach the least cut found so far: each unassigned vertex
will cut at least that many edges to assigned vertices, whichever side it
joins. Trying S first visits complete sides in lexicographic order of their
sorted tuples, so the first side reaching the least cut is kept (Land and Doig;
Garey, Johnson and Stockmeyer for the problem).

(n, edges): n >= 0 vertices and a tuple of (u, v) pairs with u != v in 0..n-1;
repeats and either orientation name one edge. Result: ('ok', (cut, side)) with
side the sorted tuple of the floor(n/2) vertices of S and cut the number of
distinct edges with one end in S. ('reject', 'invalid-input') for malformed
input or a self-loop.
"""


def _valid(n, edges):
    return type(n) is int and n >= 0 and type(edges) is tuple and all(
        type(edge) is tuple and len(edge) == 2 and all(type(v) is int and 0 <= v < n for v in edge)
        and edge[0] != edge[1] for edge in edges)


def _neighbours(n, edges):
    """Neighbour sets as bit masks: bit w of masks[v] is set when v and w are joined."""
    masks = [0] * n
    for u, v in edges:
        masks[u] |= 1 << v
        masks[v] |= 1 << u
    return masks


def _search(n, adjacent, vertex, side, other, cut, best, rules):
    """side and other are bit masks of the vertices 0..vertex-1, already assigned."""
    taken = side.bit_count()
    if taken > n // 2 or (rules['limit_other'] and vertex - taken > n - n // 2):
        return
    if vertex == n:
        if best[0] is None or rules['better'](cut, best[0]):
            best[0], best[1] = cut, tuple(v for v in range(n) if side >> v & 1)
        return
    bound = cut + sum(rules['pick']((adjacent[u] & side).bit_count(), (adjacent[u] & other).bit_count())
                      for u in range(vertex, n))
    if best[0] is not None and rules['abandon'](bound, best[0]):
        return
    joined = adjacent[vertex]
    _search(n, adjacent, vertex + 1, side | 1 << vertex, other, cut + (joined & other).bit_count(), best, rules)
    _search(n, adjacent, vertex + 1, side, other | 1 << vertex, cut + (joined & side).bit_count(), best, rules)


RULES = {'limit_other': True, 'pick': min, 'better': lambda cut, least: cut < least,
         'abandon': lambda bound, least: bound >= least}


def _bisect(n, edges, rules):
    best = [None, None]
    _search(n, _neighbours(n, edges), 0, 0, 0, 0, best, rules)
    return ('ok', (best[0], best[1]))


def minimum_bisection(n, edges):
    if not _valid(n, edges):
        return ('reject', 'invalid-input')
    return _bisect(n, edges, RULES)


# Deliberately wrong variants; check() must refute each on the finite domain.

def mutant_keeps_last_least_cut(n, edges):
    if not _valid(n, edges):
        return ('reject', 'invalid-input')
    return _bisect(n, edges, dict(RULES, better=lambda cut, least: cut <= least,
                                  abandon=lambda bound, least: bound > least))


def mutant_other_side_unbounded(n, edges):
    if not _valid(n, edges):
        return ('reject', 'invalid-input')
    return _bisect(n, edges, dict(RULES, limit_other=False))  # S may end with fewer vertices


def mutant_bound_takes_larger_count(n, edges):
    if not _valid(n, edges):
        return ('reject', 'invalid-input')
    return _bisect(n, edges, dict(RULES, pick=max))  # overestimates, so it can abandon the least cut
