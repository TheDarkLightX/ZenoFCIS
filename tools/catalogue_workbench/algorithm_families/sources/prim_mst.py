"""Minimum spanning tree by Prim's algorithm in its array form (Jarnik 1930;
Prim 1957; Dijkstra 1959). Edges are compared by the pair (weight, index), a
strict total order, so the minimum spanning tree for that order is unique and is
the one returned.

(n, edges): n >= 1 vertices and a tuple of (u, v, w) int triples with u != v in
0..n-1; parallel edges are allowed and are told apart by their position.
Result: ('ok', (total, indices)) with indices the sorted positions of the tree
edges and total their weight sum; ('disconnected', None) when the graph is not
connected. ('reject', 'invalid-input') for malformed input, n < 1 or a self-loop.
"""


def _valid(n, edges):
    return type(n) is int and n >= 1 and type(edges) is tuple and all(
        type(edge) is tuple and len(edge) == 3 and all(type(x) is int for x in edge)
        and 0 <= edge[0] < n and 0 <= edge[1] < n and edge[0] != edge[1] for edge in edges)


def _incident(n, edges):
    incident = [[] for _ in range(n)]
    for index, (u, v, w) in enumerate(edges):
        incident[u].append((w, index, v))
        incident[v].append((w, index, u))
    return incident


def minimum_spanning_tree(n, edges):
    if not _valid(n, edges):
        return ('reject', 'invalid-input')
    incident = _incident(n, edges)
    best = [None] * n  # best[v]: least (weight, index) of an edge from v into the tree
    in_tree = [False] * n
    in_tree[0], current, chosen, total = True, 0, [], 0
    for _ in range(n - 1):
        for w, index, v in incident[current]:
            if not in_tree[v] and (best[v] is None or (w, index) < best[v]):
                best[v] = (w, index)
        candidates = [(best[v], v) for v in range(n) if not in_tree[v] and best[v] is not None]
        if not candidates:
            return ('disconnected', None)
        (w, index), current = min(candidates)
        in_tree[current] = True
        chosen.append(index)
        total += w
    return ('ok', (total, tuple(sorted(chosen))))


# Deliberately wrong variants; check() must refute each on the finite domain.

def mutant_ties_by_vertex(n, edges):
    if not _valid(n, edges):
        return ('reject', 'invalid-input')
    incident = _incident(n, edges)
    best = [None] * n
    in_tree = [False] * n
    in_tree[0], current, chosen, total = True, 0, [], 0
    for _ in range(n - 1):
        for w, index, v in incident[current]:
            if not in_tree[v] and (best[v] is None or w < best[v][0]):  # first edge kept on equal weight
                best[v] = (w, index)
        candidates = [(best[v][0], v, best[v][1]) for v in range(n) if not in_tree[v] and best[v] is not None]
        if not candidates:
            return ('disconnected', None)
        w, current, index = min(candidates)  # equal weights broken by vertex, not edge index
        in_tree[current] = True
        chosen.append(index)
        total += w
    return ('ok', (total, tuple(sorted(chosen))))


def mutant_keys_from_start_only(n, edges):
    if not _valid(n, edges):
        return ('reject', 'invalid-input')
    incident = _incident(n, edges)
    best = [None] * n
    in_tree = [False] * n
    in_tree[0], chosen, total = True, [], 0
    for w, index, v in incident[0]:  # edges of later tree vertices are never scanned
        if not in_tree[v] and (best[v] is None or (w, index) < best[v]):
            best[v] = (w, index)
    for _ in range(n - 1):
        candidates = [(best[v], v) for v in range(n) if not in_tree[v] and best[v] is not None]
        if not candidates:
            return ('disconnected', None)
        (w, index), current = min(candidates)
        in_tree[current] = True
        chosen.append(index)
        total += w
    return ('ok', (total, tuple(sorted(chosen))))


def mutant_partial_tree_reported(n, edges):
    if not _valid(n, edges):
        return ('reject', 'invalid-input')
    incident = _incident(n, edges)
    best = [None] * n
    in_tree = [False] * n
    in_tree[0], current, chosen, total = True, 0, [], 0
    for _ in range(n - 1):
        for w, index, v in incident[current]:
            if not in_tree[v] and (best[v] is None or (w, index) < best[v]):
                best[v] = (w, index)
        candidates = [(best[v], v) for v in range(n) if not in_tree[v] and best[v] is not None]
        if not candidates:
            break  # reports the tree of vertex 0's component as if it spanned everything
        (w, index), current = min(candidates)
        in_tree[current] = True
        chosen.append(index)
        total += w
    return ('ok', (total, tuple(sorted(chosen))))
