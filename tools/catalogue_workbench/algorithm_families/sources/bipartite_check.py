"""Bipartiteness test with the lexicographically smallest two-colouring, by
breadth-first search from each uncoloured vertex in increasing order, giving each
start colour 0 (Kleinberg and Tardos, Algorithm Design, 3.4).

(n, edges): n >= 0 vertices and a tuple of (u, v) pairs in 0..n-1; repeated
edges are allowed and a self-loop makes the graph non-bipartite. Result:
('ok', colours) with colours a tuple of 0/1 values, the smallest proper
two-colouring in lexicographic order (the smallest vertex of every component has
colour 0); ('not-bipartite', None) when none exists. ('reject', 'invalid-input')
for malformed input.
"""


def _valid(n, edges):
    return type(n) is int and n >= 0 and type(edges) is tuple and all(
        type(edge) is tuple and len(edge) == 2
        and all(type(v) is int and 0 <= v < n for v in edge) for edge in edges)


def _neighbours(n, edges):
    neighbours = [[] for _ in range(n)]
    for u, v in edges:
        neighbours[u].append(v)
        neighbours[v].append(u)
    return neighbours


def two_colouring(n, edges):
    if not _valid(n, edges):
        return ('reject', 'invalid-input')
    neighbours = _neighbours(n, edges)
    colour = [None] * n
    for start in range(n):
        if colour[start] is None:
            colour[start] = 0
            queue, head = [start], 0
            while head < len(queue):
                u = queue[head]
                head += 1
                for v in neighbours[u]:
                    if colour[v] is None:
                        colour[v] = 1 - colour[u]
                        queue.append(v)
                    elif colour[v] == colour[u]:
                        return ('not-bipartite', None)
    return ('ok', tuple(colour))


# Deliberately wrong variants; check() must refute each on the finite domain.

def mutant_ignores_self_loops(n, edges):
    if not _valid(n, edges):
        return ('reject', 'invalid-input')
    return two_colouring(n, tuple(edge for edge in edges if edge[0] != edge[1]))


def mutant_alternating_start_colours(n, edges):
    if not _valid(n, edges):
        return ('reject', 'invalid-input')
    neighbours = _neighbours(n, edges)
    colour, components = [None] * n, 0
    for start in range(n):
        if colour[start] is None:
            colour[start] = components % 2  # later components may start with colour 1
            components += 1
            queue, head = [start], 0
            while head < len(queue):
                u = queue[head]
                head += 1
                for v in neighbours[u]:
                    if colour[v] is None:
                        colour[v] = 1 - colour[u]
                        queue.append(v)
                    elif colour[v] == colour[u]:
                        return ('not-bipartite', None)
    return ('ok', tuple(colour))


def mutant_no_conflict_check(n, edges):
    if not _valid(n, edges):
        return ('reject', 'invalid-input')
    neighbours = _neighbours(n, edges)
    colour = [None] * n
    for start in range(n):
        if colour[start] is None:
            colour[start] = 0
            queue, head = [start], 0
            while head < len(queue):
                u = queue[head]
                head += 1
                for v in neighbours[u]:
                    if colour[v] is None:  # already coloured neighbours are never compared
                        colour[v] = 1 - colour[u]
                        queue.append(v)
    return ('ok', tuple(colour))
