"""Shortest Hamiltonian cycle of a directed weighted graph by the Held-Karp
dynamic program over vertex subsets (Held and Karp 1962; Bellman 1962),
followed by a forward reconstruction that picks the smallest next vertex that
keeps the least cost, giving the lexicographically smallest least-cost tour.

weights: a tuple of n rows of n entries (n >= 1); weights[u][v] is the int
weight of arc u -> v or None when there is no arc; diagonal entries must be None.
Result: ('ok', (cost, tour)) with tour a vertex sequence starting at 0 that
visits every vertex once and implicitly returns to 0 (n = 1 gives (0, (0,)));
('no-tour', None) when no Hamiltonian cycle exists. ('reject', 'invalid-input')
for malformed input.
"""


def _valid(weights):
    if type(weights) is not tuple or not weights:
        return False
    n = len(weights)
    for u, row in enumerate(weights):
        if type(row) is not tuple or len(row) != n:
            return False
        for v, w in enumerate(row):
            if u == v and w is not None:
                return False
            if w is not None and type(w) is not int:
                return False
    return True


def _costs(weights, arc):
    """cost[(mask, v)]: least weight of a path from v through exactly the vertices
    of mask (a set of vertices 1..n-1, as bits) ending at 0; None if impossible."""
    n = len(weights)
    full = (1 << n) - 2
    cost = {(0, v): arc(weights, v, 0) for v in range(1, n)}
    for mask in range(2, full + 1, 2):
        for v in range(n):
            if mask >> v & 1 or (v == 0 and mask != full):
                continue
            best = None
            for u in range(1, n):
                step = arc(weights, v, u) if mask >> u & 1 else None
                tail = cost.get((mask ^ (1 << u), u)) if step is not None else None
                if tail is not None and (best is None or step + tail < best):
                    best = step + tail
            cost[(mask, v)] = best
    return cost


def _tour(weights, arc, cost, order):
    n = len(weights)
    mask, v, tour = (1 << n) - 2, 0, [0]
    while mask:
        for u in order(n):
            step = arc(weights, v, u) if mask >> u & 1 else None
            tail = cost.get((mask ^ (1 << u), u)) if step is not None else None
            if tail is not None and step + tail == cost[(mask, v)]:
                tour.append(u)
                mask, v = mask ^ (1 << u), u
                break
    return tuple(tour)


def _arc(weights, u, v):
    return weights[u][v]


def _ascending(n):
    return range(1, n)


def _solve(weights, arc, order):
    if not _valid(weights):
        return ('reject', 'invalid-input')
    n = len(weights)
    if n == 1:
        return ('ok', (0, (0,)))
    cost = _costs(weights, arc)
    total = cost[((1 << n) - 2, 0)]
    if total is None:
        return ('no-tour', None)
    return ('ok', (total, _tour(weights, arc, cost, order)))


def shortest_tour(weights):
    return _solve(weights, _arc, _ascending)


# Deliberately wrong variants; check() must refute each on the finite domain.

def mutant_largest_next_vertex(weights):
    return _solve(weights, _arc, lambda n: range(n - 1, 0, -1))


def _arc_without_return(weights, u, v):
    if v == 0:
        return 0 if weights[u][v] is not None else None  # the closing arc costs nothing
    return weights[u][v]


def mutant_ignores_return_arc_weight(weights):
    return _solve(weights, _arc_without_return, _ascending)


def _arc_transposed(weights, u, v):
    return weights[v][u]  # reads the opposite direction


def mutant_transposed_weights(weights):
    return _solve(weights, _arc_transposed, _ascending)
