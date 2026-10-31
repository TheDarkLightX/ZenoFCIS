"""All-pairs shortest path weights by the Floyd-Warshall algorithm (Floyd 1962;
Warshall 1962; Roy 1959), with negative-cycle detection from the diagonal.

(n, arcs): n >= 0 vertices and a tuple of directed (u, v, w) int triples with
u != v, both in 0..n-1, and no repeated (u, v) pair; weights may be negative.
Result: ('ok', dist) with dist[u][v] the least total weight of a walk from u to v
(None when v is unreachable, 0 on the diagonal) if no cycle has negative total
weight; ('negative-cycle', None) otherwise. ('reject', 'invalid-input') for a
malformed argument, a self-loop or a repeated arc.
"""


def _valid(n, arcs):
    if type(n) is not int or n < 0 or type(arcs) is not tuple:
        return False
    seen = set()
    for arc in arcs:
        if not (type(arc) is tuple and len(arc) == 3 and all(type(x) is int for x in arc)):
            return False
        u, v, _ = arc
        if not (0 <= u < n and 0 <= v < n) or u == v or (u, v) in seen:
            return False
        seen.add((u, v))
    return True


def _initial(n, arcs):
    dist = [[None] * n for _ in range(n)]
    for v in range(n):
        dist[v][v] = 0
    for u, v, w in arcs:
        dist[u][v] = w
    return dist


def _relax(dist, i, k, j):
    if dist[i][k] is not None and dist[k][j] is not None:
        through = dist[i][k] + dist[k][j]
        if dist[i][j] is None or through < dist[i][j]:
            dist[i][j] = through


def _finish(dist, n):
    if any(dist[v][v] < 0 for v in range(n)):
        return ('negative-cycle', None)
    return ('ok', tuple(tuple(row) for row in dist))


def all_pairs(n, arcs):
    if not _valid(n, arcs):
        return ('reject', 'invalid-input')
    dist = _initial(n, arcs)
    for k in range(n):
        for i in range(n):
            for j in range(n):
                _relax(dist, i, k, j)
    return _finish(dist, n)


# Deliberately wrong variants; check() must refute each on the finite domain.

def mutant_intermediate_loop_innermost(n, arcs):
    if not _valid(n, arcs):
        return ('reject', 'invalid-input')
    dist = _initial(n, arcs)
    for i in range(n):
        for j in range(n):
            for k in range(n):  # the intermediate vertex must be the outer loop
                _relax(dist, i, k, j)
    return _finish(dist, n)


def mutant_no_negative_cycle_check(n, arcs):
    if not _valid(n, arcs):
        return ('reject', 'invalid-input')
    dist = _initial(n, arcs)
    for k in range(n):
        for i in range(n):
            for j in range(n):
                _relax(dist, i, k, j)
    return ('ok', tuple(tuple(row) for row in dist))


def mutant_zero_weight_as_missing(n, arcs):
    if not _valid(n, arcs):
        return ('reject', 'invalid-input')
    dist = [[None] * n for _ in range(n)]
    for v in range(n):
        dist[v][v] = 0
    for u, v, w in arcs:
        if w:  # an arc of weight 0 is dropped
            dist[u][v] = w
    for k in range(n):
        for i in range(n):
            for j in range(n):
                _relax(dist, i, k, j)
    return _finish(dist, n)
