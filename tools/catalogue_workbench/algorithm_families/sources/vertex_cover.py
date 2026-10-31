"""Minimum vertex cover by a bounded search tree (branch on the two ends of an
uncovered edge; Downey and Fellows; Cygan et al., Parameterized Algorithms,
3.1), then self-reduction for a canonical answer: vertices are decided in
increasing order, each included whenever a minimum cover with the decisions so
far still exists. This yields the lexicographically smallest sorted tuple among
minimum covers.

(n, edges): n >= 0 vertices and a tuple of (u, v) pairs with u != v in 0..n-1;
repeated edges are allowed. Result: ('ok', cover) with cover a sorted tuple.
('reject', 'invalid-input') for malformed input or a self-loop.
"""


def _valid(n, edges):
    return type(n) is int and n >= 0 and type(edges) is tuple and all(
        type(edge) is tuple and len(edge) == 2 and all(type(v) is int and 0 <= v < n for v in edge)
        and edge[0] != edge[1] for edge in edges)


def _exists(pairs, budget, chosen, excluded):
    """Is there a cover of at most budget vertices containing chosen and avoiding excluded?"""
    if len(chosen) > budget:
        return False
    uncovered = next(((u, v) for u, v in pairs if u not in chosen and v not in chosen), None)
    if uncovered is None:
        return True
    if len(chosen) == budget:
        return False
    u, v = uncovered
    return ((u not in excluded and _exists(pairs, budget, chosen | {u}, excluded))
            or (v not in excluded and _exists(pairs, budget, chosen | {v}, excluded)))


def _minimum_size(pairs):
    size = 0
    while not _exists(pairs, size, frozenset(), frozenset()):
        size += 1
    return size


def minimum_vertex_cover(n, edges):
    if not _valid(n, edges):
        return ('reject', 'invalid-input')
    pairs = sorted({(min(u, v), max(u, v)) for u, v in edges})
    size = _minimum_size(pairs)
    chosen, excluded = frozenset(), frozenset()
    for vertex in range(n):
        if _exists(pairs, size, chosen | {vertex}, excluded):
            chosen = chosen | {vertex}
        else:
            excluded = excluded | {vertex}
    return ('ok', tuple(sorted(chosen)))


# Deliberately wrong variants; check() must refute each on the finite domain.

def mutant_greedy_first_endpoint(n, edges):
    if not _valid(n, edges):
        return ('reject', 'invalid-input')
    chosen = set()
    for u, v in sorted({(min(u, v), max(u, v)) for u, v in edges}):
        if u not in chosen and v not in chosen:
            chosen.add(u)  # no branching, so the cover need not be minimum
    return ('ok', tuple(sorted(chosen)))


def mutant_prefers_exclusion(n, edges):
    if not _valid(n, edges):
        return ('reject', 'invalid-input')
    pairs = sorted({(min(u, v), max(u, v)) for u, v in edges})
    size = _minimum_size(pairs)
    chosen, excluded = frozenset(), frozenset()
    for vertex in range(n):
        if _exists(pairs, size, chosen, excluded | {vertex}):  # leaves a vertex out whenever possible
            excluded = excluded | {vertex}
        else:
            chosen = chosen | {vertex}
    return ('ok', tuple(sorted(chosen)))
