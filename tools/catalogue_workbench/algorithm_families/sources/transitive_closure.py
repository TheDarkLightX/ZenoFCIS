"""Transitive closure of a directed graph by Warshall's algorithm (Warshall
1962; Roy 1959): after round k, reach[i][j] records a walk from i to j whose
interior vertices are all below k+1.

(n, arcs): n >= 0 vertices and a tuple of (u, v) pairs in 0..n-1; self-loops
and repeated arcs are allowed. Result: ('ok', reach) where reach[u] is the sorted
tuple of every v with a walk of length at least 1 from u to v (so u itself
appears only when u lies on a cycle). ('reject', 'invalid-input') for malformed
input.
"""


def _valid(n, arcs):
    return type(n) is int and n >= 0 and type(arcs) is tuple and all(
        type(arc) is tuple and len(arc) == 2
        and all(type(v) is int and 0 <= v < n for v in arc) for arc in arcs)


def _matrix(n, arcs):
    reach = [[False] * n for _ in range(n)]
    for u, v in arcs:
        reach[u][v] = True
    return reach


def _rows(reach, n):
    return ('ok', tuple(tuple(v for v in range(n) if reach[u][v]) for u in range(n)))


def closure(n, arcs):
    if not _valid(n, arcs):
        return ('reject', 'invalid-input')
    reach = _matrix(n, arcs)
    for k in range(n):
        for i in range(n):
            if reach[i][k]:
                for j in range(n):
                    if reach[k][j]:
                        reach[i][j] = True
    return _rows(reach, n)


# Deliberately wrong variants; check() must refute each on the finite domain.

def mutant_reflexive_closure(n, arcs):
    if not _valid(n, arcs):
        return ('reject', 'invalid-input')
    reach = _matrix(n, arcs)
    for v in range(n):
        reach[v][v] = True  # every vertex reaches itself without a walk
    for k in range(n):
        for i in range(n):
            if reach[i][k]:
                for j in range(n):
                    if reach[k][j]:
                        reach[i][j] = True
    return _rows(reach, n)


def mutant_intermediate_loop_innermost(n, arcs):
    if not _valid(n, arcs):
        return ('reject', 'invalid-input')
    reach = _matrix(n, arcs)
    for i in range(n):
        for j in range(n):
            for k in range(n):  # the intermediate vertex must be the outer loop
                if reach[i][k] and reach[k][j]:
                    reach[i][j] = True
    return _rows(reach, n)


def mutant_skips_last_intermediate(n, arcs):
    if not _valid(n, arcs):
        return ('reject', 'invalid-input')
    reach = _matrix(n, arcs)
    for k in range(n - 1):  # vertex n-1 is never used as an intermediate
        for i in range(n):
            if reach[i][k]:
                for j in range(n):
                    if reach[k][j]:
                        reach[i][j] = True
    return _rows(reach, n)
