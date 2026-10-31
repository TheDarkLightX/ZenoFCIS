"""Minimum feedback vertex set of an undirected graph by a bounded branching
search. Vertices with at most one remaining neighbour lie on no cycle and are
set aside repeatedly; if anything remains, every vertex has two neighbours, so
a walk that never turns straight back must close a cycle, and one vertex of
that cycle must be removed. The search branches over the vertices of the cycle
under a size budget raised from 0 until it succeeds (Downey and Fellows; Cygan
et al., Parameterized Algorithms, Chapter 3). Self-reduction then decides
vertices in increasing order, removing each whenever a minimum set with the
decisions so far still exists. This yields the lexicographically smallest
sorted tuple among minimum feedback vertex sets.

(n, edges): n >= 0 vertices and a tuple of (u, v) pairs with u != v in 0..n-1;
repeats and either orientation name one edge, so the graph is simple. Result:
('ok', removed), a sorted tuple whose removal leaves a forest.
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


def _core(adjacent, alive, keep):
    """Repeatedly set aside vertices with fewer than keep remaining neighbours."""
    alive = set(alive)
    changed = True
    while changed:
        changed = False
        for v in sorted(alive):
            if len(adjacent[v] & alive) < keep:
                alive.discard(v)
                changed = True
    return frozenset(alive)


def _cycle(adjacent, alive):
    """A cycle of the graph on alive, where every vertex has two neighbours."""
    path, previous = [min(alive)], None
    while True:
        here = path[-1]
        step = min(w for w in adjacent[here] & alive if w != previous)
        if step in path:
            return path[path.index(step):]
        path.append(step)
        previous = here


def _exists(adjacent, alive, budget, excluded, keep=2, branches=None):
    """Can at most budget vertices outside excluded be removed to leave a forest?"""
    alive = _core(adjacent, alive, keep)
    if not alive:
        return True
    if budget == 0:
        return False
    cycle = _cycle(adjacent, alive)
    candidates = [v for v in cycle if v not in excluded]
    if branches is not None:
        candidates = candidates[:branches]
    return any(_exists(adjacent, alive - {v}, budget - 1, excluded, keep, branches) for v in candidates)


def _canonical(n, edges, keep=2, branches=None):
    adjacent = _neighbours(n, edges)
    everything = frozenset(range(n))
    size = 0
    while not _exists(adjacent, everything, size, frozenset(), keep, branches):
        size += 1
    chosen, excluded = [], frozenset()
    for vertex in range(n):
        alive = everything - set(chosen) - {vertex}
        if len(chosen) < size and _exists(adjacent, alive, size - len(chosen) - 1, excluded, keep, branches):
            chosen.append(vertex)
        else:
            excluded = excluded | {vertex}
    return ('ok', tuple(chosen))


def minimum_feedback_vertex_set(n, edges):
    if not _valid(n, edges):
        return ('reject', 'invalid-input')
    return _canonical(n, edges)


# Deliberately wrong variants; check() must refute each on the finite domain.

def mutant_branches_on_one_cycle_vertex(n, edges):
    if not _valid(n, edges):
        return ('reject', 'invalid-input')
    return _canonical(n, edges, branches=1)  # tries only the first allowed vertex of each cycle


def mutant_sets_aside_degree_two(n, edges):
    if not _valid(n, edges):
        return ('reject', 'invalid-input')
    return _canonical(n, edges, keep=3)  # vertices of degree two can lie on cycles


def mutant_greedy_largest_degree(n, edges):
    if not _valid(n, edges):
        return ('reject', 'invalid-input')
    adjacent = _neighbours(n, edges)
    alive, chosen = frozenset(range(n)), []
    while _core(adjacent, alive, 2):  # removes a highest-degree vertex while a cycle remains
        core = _core(adjacent, alive, 2)
        top = max(core, key=lambda v: (len(adjacent[v] & core), -v))
        chosen.append(top)
        alive = alive - {top}
    return ('ok', tuple(sorted(chosen)))
