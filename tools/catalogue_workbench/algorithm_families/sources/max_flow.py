"""Maximum flow by shortest augmenting paths (Edmonds and Karp 1972; Ford and
Fulkerson 1956), with breadth-first search scanning vertices in increasing
order, plus the source side of a minimum cut read from the final residual graph.

(n, arcs, source, sink): n >= 2 vertices; arcs is a tuple of (u, v, capacity)
int triples with u != v in 0..n-1 and capacity >= 0 (parallel arcs add up);
source != sink in 0..n-1. Result: ('ok', (value, side)) with value the maximum
flow value and side the sorted tuple of vertices reachable from source in the
residual graph. That set is the same for every maximum flow: it is the smallest
source side of a minimum cut. ('reject', 'invalid-input') otherwise.
"""


def _valid(n, arcs, source, sink):
    if type(n) is not int or n < 2 or type(arcs) is not tuple:
        return False
    if type(source) is not int or type(sink) is not int or not (0 <= source < n and 0 <= sink < n):
        return False
    if source == sink:
        return False
    return all(type(arc) is tuple and len(arc) == 3 and all(type(x) is int for x in arc)
               and 0 <= arc[0] < n and 0 <= arc[1] < n and arc[0] != arc[1] and arc[2] >= 0
               for arc in arcs)


def _capacities(n, arcs):
    capacity = [[0] * n for _ in range(n)]
    for u, v, c in arcs:
        capacity[u][v] += c
    return capacity


def _search(residual, source):
    """Breadth-first search; parent[v] is v's predecessor (source maps to itself)."""
    n = len(residual)
    parent = [None] * n
    parent[source] = source
    queue, head = [source], 0
    while head < len(queue):
        u = queue[head]
        head += 1
        for v in range(n):
            if parent[v] is None and residual[u][v] > 0:
                parent[v] = u
                queue.append(v)
    return parent


def _path(parent, source, sink):
    path, v = [], sink
    while v != source:
        path.append((parent[v], v))
        v = parent[v]
    return path


def _answer(residual, source, value):
    parent = _search(residual, source)
    return ('ok', (value, tuple(v for v in range(len(residual)) if parent[v] is not None)))


def max_flow(n, arcs, source, sink):
    if not _valid(n, arcs, source, sink):
        return ('reject', 'invalid-input')
    residual, value = _capacities(n, arcs), 0
    while True:
        parent = _search(residual, source)
        if parent[sink] is None:
            return _answer(residual, source, value)
        path = _path(parent, source, sink)
        amount = min(residual[u][v] for u, v in path)
        for u, v in path:
            residual[u][v] -= amount
            residual[v][u] += amount
        value += amount


# Deliberately wrong variants; check() must refute each on the finite domain.

def mutant_no_reverse_residual(n, arcs, source, sink):
    if not _valid(n, arcs, source, sink):
        return ('reject', 'invalid-input')
    residual, value = _capacities(n, arcs), 0
    while True:
        parent = _search(residual, source)
        if parent[sink] is None:
            return _answer(residual, source, value)
        path = _path(parent, source, sink)
        amount = min(residual[u][v] for u, v in path)
        for u, v in path:
            residual[u][v] -= amount  # pushed flow can never be cancelled
        value += amount


def mutant_parallel_arcs_overwrite(n, arcs, source, sink):
    if not _valid(n, arcs, source, sink):
        return ('reject', 'invalid-input')
    residual, value = [[0] * n for _ in range(n)], 0
    for u, v, c in arcs:
        residual[u][v] = c  # the last parallel arc replaces the others
    while True:
        parent = _search(residual, source)
        if parent[sink] is None:
            return _answer(residual, source, value)
        path = _path(parent, source, sink)
        amount = min(residual[u][v] for u, v in path)
        for u, v in path:
            residual[u][v] -= amount
            residual[v][u] += amount
        value += amount


def mutant_amount_from_last_arc(n, arcs, source, sink):
    if not _valid(n, arcs, source, sink):
        return ('reject', 'invalid-input')
    residual, value = _capacities(n, arcs), 0
    while True:
        parent = _search(residual, source)
        if parent[sink] is None:
            return _answer(residual, source, value)
        path = _path(parent, source, sink)
        amount = residual[path[0][0]][path[0][1]]  # the arc into the sink, not the bottleneck
        for u, v in path:
            residual[u][v] -= amount
            residual[v][u] += amount
        value += amount
