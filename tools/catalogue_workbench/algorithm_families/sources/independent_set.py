"""Maximum independent set by branch and reduce: a vertex with at most one
neighbour in the remaining graph is always taken (some maximum independent set
contains it), otherwise the search branches on a vertex of largest remaining
degree, leaving it out or taking it and removing its neighbours (Tarjan and
Trojanowski; Fomin and Kratsch, Exact Exponential Algorithms, Chapter 1).
Self-reduction then decides vertices in increasing order, taking each whenever
a maximum set with the decisions so far still exists. This yields the
lexicographically smallest sorted tuple among maximum independent sets.

(n, edges): n >= 0 vertices and a tuple of (u, v) pairs with u != v in 0..n-1;
repeated edges are allowed. Result: ('ok', chosen) with chosen a sorted tuple.
('reject', 'invalid-input') for malformed input or a self-loop.
"""


def _valid(n, edges):
    return type(n) is int and n >= 0 and type(edges) is tuple and all(
        type(edge) is tuple and len(edge) == 2 and all(type(v) is int and 0 <= v < n for v in edge)
        and edge[0] != edge[1] for edge in edges)


def _neighbours(n, edges):
    adjacent = [set() for _ in range(n)]
    for u, v in edges:
        adjacent[u].add(v)
        adjacent[v].add(u)
    return [frozenset(vertices) for vertices in adjacent]


def _largest(adjacent, remaining):
    """Size of a maximum independent set of the graph induced by remaining."""
    if not remaining:
        return 0
    degree = {v: len(adjacent[v] & remaining) for v in remaining}
    low = min(remaining, key=lambda v: (degree[v], v))
    if degree[low] <= 1:
        return 1 + _largest(adjacent, remaining - adjacent[low] - {low})
    pivot = max(remaining, key=lambda v: (degree[v], -v))
    return max(_largest(adjacent, remaining - {pivot}),
               1 + _largest(adjacent, remaining - adjacent[pivot] - {pivot}))


def _canonical(n, adjacent, largest):
    remaining = frozenset(range(n))
    target = largest(adjacent, remaining)
    chosen = []
    for vertex in range(n):
        if vertex not in remaining:
            continue
        rest = remaining - adjacent[vertex] - {vertex}
        if len(chosen) + 1 + largest(adjacent, rest) == target:
            chosen.append(vertex)
            remaining = rest
        else:
            remaining = remaining - {vertex}
    return ('ok', tuple(chosen))


def maximum_independent_set(n, edges):
    if not _valid(n, edges):
        return ('reject', 'invalid-input')
    return _canonical(n, _neighbours(n, edges), _largest)


# Deliberately wrong variants; check() must refute each on the finite domain.

def mutant_greedy_least_degree(n, edges):
    if not _valid(n, edges):
        return ('reject', 'invalid-input')
    adjacent = _neighbours(n, edges)
    remaining, chosen = frozenset(range(n)), []
    while remaining:  # a classic heuristic: no branching, so the set need not be maximum
        low = min(remaining, key=lambda v: (len(adjacent[v] & remaining), v))
        chosen.append(low)
        remaining = remaining - adjacent[low] - {low}
    return ('ok', tuple(sorted(chosen)))


def _largest_takes_degree_two(adjacent, remaining):
    if not remaining:
        return 0
    degree = {v: len(adjacent[v] & remaining) for v in remaining}
    low = min(remaining, key=lambda v: (degree[v], v))
    if degree[low] <= 2:  # a degree-two vertex is not always in some maximum set
        return 1 + _largest_takes_degree_two(adjacent, remaining - adjacent[low] - {low})
    pivot = max(remaining, key=lambda v: (degree[v], -v))
    return max(_largest_takes_degree_two(adjacent, remaining - {pivot}),
               1 + _largest_takes_degree_two(adjacent, remaining - adjacent[pivot] - {pivot}))


def mutant_takes_degree_two(n, edges):
    if not _valid(n, edges):
        return ('reject', 'invalid-input')
    return _canonical(n, _neighbours(n, edges), _largest_takes_degree_two)


def _largest_keeps_neighbours(adjacent, remaining):
    if not remaining:
        return 0
    degree = {v: len(adjacent[v] & remaining) for v in remaining}
    low = min(remaining, key=lambda v: (degree[v], v))
    if degree[low] <= 1:
        return 1 + _largest_keeps_neighbours(adjacent, remaining - adjacent[low] - {low})
    pivot = max(remaining, key=lambda v: (degree[v], -v))
    return max(_largest_keeps_neighbours(adjacent, remaining - {pivot}),
               1 + _largest_keeps_neighbours(adjacent, remaining - {pivot}))  # neighbours stay


def mutant_branch_keeps_neighbours(n, edges):
    if not _valid(n, edges):
        return ('reject', 'invalid-input')
    return _canonical(n, _neighbours(n, edges), _largest_keeps_neighbours)
