"""Minimum vertex colouring by backtracking (Golomb and Baumert 1965; Brown
1972). For k = 0, 1, 2, ... colours, vertices are coloured in increasing order,
each trying colours from 0 up and never opening more than one new colour. The
first complete colouring found for the smallest feasible k is the
lexicographically smallest proper colouring with k colours, because that
colouring never skips a colour.

(n, edges): n >= 0 vertices and a tuple of (u, v) pairs with u != v in 0..n-1;
repeated edges are allowed. Result: ('ok', colours) with colours[v] in
0..k-1 and k the chromatic number (k = 0 only for n = 0).
('reject', 'invalid-input') for malformed input or a self-loop.
"""


def _valid(n, edges):
    return type(n) is int and n >= 0 and type(edges) is tuple and all(
        type(edge) is tuple and len(edge) == 2 and all(type(v) is int and 0 <= v < n for v in edge)
        and edge[0] != edge[1] for edge in edges)


def _earlier_neighbours(n, edges):
    earlier = [set() for _ in range(n)]
    for u, v in edges:
        earlier[max(u, v)].add(min(u, v))
    return earlier


def _colour(earlier, n, limit):
    colours = [0] * n

    def assign(v, used):
        if v == n:
            return True
        for c in range(min(limit, used + 1)):
            if all(colours[u] != c for u in earlier[v]):
                colours[v] = c
                if assign(v + 1, max(used, c + 1)):
                    return True
        return False

    return tuple(colours) if assign(0, 0) else None


def chromatic_colouring(n, edges):
    if not _valid(n, edges):
        return ('reject', 'invalid-input')
    earlier = _earlier_neighbours(n, edges)
    limit = 0
    while True:
        colours = _colour(earlier, n, limit)
        if colours is not None:
            return ('ok', colours)
        limit += 1


# Deliberately wrong variants; check() must refute each on the finite domain.

def mutant_first_fit_greedy(n, edges):
    if not _valid(n, edges):
        return ('reject', 'invalid-input')
    earlier = _earlier_neighbours(n, edges)
    colours = []
    for v in range(n):  # never revisits an earlier choice
        taken = {colours[u] for u in earlier[v]}
        colours.append(next(c for c in range(n) if c not in taken))
    return ('ok', tuple(colours))


def mutant_checks_previous_vertex_only(n, edges):
    if not _valid(n, edges):
        return ('reject', 'invalid-input')
    earlier = _earlier_neighbours(n, edges)
    previous_only = [{v - 1} & earlier[v] for v in range(n)]  # other earlier neighbours are ignored
    limit = 0
    while True:
        colours = _colour(previous_only, n, limit)
        if colours is not None:
            return ('ok', colours)
        limit += 1
