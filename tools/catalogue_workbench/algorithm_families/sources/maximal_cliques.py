"""All maximal cliques by the Bron-Kerbosch algorithm with pivoting (Bron and
Kerbosch 1973; pivot rule of Tomita, Tanaka and Takahashi 2006: a vertex of
P or X with the most neighbours in P, ties to the smallest vertex).

(n, edges): n >= 0 vertices and a tuple of (u, v) pairs with u != v in 0..n-1;
repeated edges are allowed. Result: ('ok', cliques) with every maximal clique
as a sorted tuple, the tuple of cliques sorted; with n = 0 the empty clique is
the only maximal one. ('reject', 'invalid-input') for malformed input or a
self-loop.
"""


def _valid(n, edges):
    return type(n) is int and n >= 0 and type(edges) is tuple and all(
        type(edge) is tuple and len(edge) == 2 and all(type(v) is int and 0 <= v < n for v in edge)
        and edge[0] != edge[1] for edge in edges)


def _adjacency(n, edges):
    adjacent = [set() for _ in range(n)]
    for u, v in edges:
        adjacent[u].add(v)
        adjacent[v].add(u)
    return adjacent


def _expand(adjacent, clique, candidates, excluded, found):
    if not candidates and not excluded:
        found.append(tuple(sorted(clique)))
        return
    pivot = max(sorted(candidates | excluded), key=lambda u: len(candidates & adjacent[u]))
    for v in sorted(candidates - adjacent[pivot]):
        _expand(adjacent, clique + [v], candidates & adjacent[v], excluded & adjacent[v], found)
        candidates = candidates - {v}
        excluded = excluded | {v}


def maximal_cliques(n, edges):
    if not _valid(n, edges):
        return ('reject', 'invalid-input')
    found = []
    _expand(_adjacency(n, edges), [], set(range(n)), set(), found)
    return ('ok', tuple(sorted(found)))


# Deliberately wrong variants; check() must refute each on the finite domain.

def _expand_without_excluded(adjacent, clique, candidates, found):
    if not candidates:
        found.append(tuple(sorted(clique)))  # may report a clique that can still grow
        return
    pivot = max(sorted(candidates), key=lambda u: len(candidates & adjacent[u]))
    for v in sorted(candidates - adjacent[pivot]):
        _expand_without_excluded(adjacent, clique + [v], candidates & adjacent[v], found)
        candidates = candidates - {v}


def mutant_no_excluded_set(n, edges):
    if not _valid(n, edges):
        return ('reject', 'invalid-input')
    found = []
    _expand_without_excluded(_adjacency(n, edges), [], set(range(n)), found)
    return ('ok', tuple(sorted(found)))


def _expand_pivot_neighbours(adjacent, clique, candidates, excluded, found):
    if not candidates and not excluded:
        found.append(tuple(sorted(clique)))
        return
    pivot = max(sorted(candidates | excluded), key=lambda u: len(candidates & adjacent[u]))
    for v in sorted(candidates & adjacent[pivot]):  # should branch on the non-neighbours
        _expand_pivot_neighbours(adjacent, clique + [v], candidates & adjacent[v], excluded & adjacent[v], found)
        candidates = candidates - {v}
        excluded = excluded | {v}


def mutant_branches_on_pivot_neighbours(n, edges):
    if not _valid(n, edges):
        return ('reject', 'invalid-input')
    found = []
    _expand_pivot_neighbours(_adjacency(n, edges), [], set(range(n)), set(), found)
    return ('ok', tuple(sorted(found)))
