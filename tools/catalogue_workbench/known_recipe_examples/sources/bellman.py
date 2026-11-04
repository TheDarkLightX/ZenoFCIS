"""Pure immutable Bellman-Ford interface; lists are exclusively owned scratch."""
from dataclasses import dataclass
MAX_VERTICES = 256
# Preserve the original example's default scan cost; callers may spend more.
DEFAULT_MAX_EDGES = 65536
MAX_WEIGHT_BITS = 256

@dataclass(frozen=True)
class Result:
    status: str
    distances: tuple = ()
    reason: str = ''
    passes: int = 0
    scanned: int = 0
    improvements: int = 0


def error(n, edges, source, *, max_edges=DEFAULT_MAX_EDGES):
    if type(max_edges) is not int or max_edges <= 0:
        return 'invalid-edge-limit'
    if type(n) is not int or not 1 <= n <= MAX_VERTICES:
        return 'invalid-vertex-count'
    if type(edges) is not tuple:
        return 'edges-not-tuple'
    if len(edges) > max_edges:
        return 'edge-limit'
    for edge in edges:
        if type(edge) is not tuple or len(edge) != 3:
            return 'invalid-edge-shape'
        u, v, w = edge
        if type(u) is not int or type(v) is not int or not (0 <= u < n and 0 <= v < n):
            return 'invalid-endpoint'
        if type(w) is not int:
            return 'weight-not-integer'
        if w.bit_length() > MAX_WEIGHT_BITS:
            return 'weight-bit-limit'
    if type(source) is not int or not 0 <= source < n:
        return 'invalid-source'
    return None


def shortest_distances(n, edges, source, *, max_edges=DEFAULT_MAX_EDGES):
    reason = error(n, edges, source, max_edges=max_edges)
    if reason:
        return Result('refused', reason=reason)
    distance = [None] * n
    distance[source] = 0
    passes = scanned = improvements = 0
    for _ in range(n - 1):
        changed = False
        passes += 1
        for u, v, weight in edges:
            scanned += 1
            if distance[u] is not None:
                trial = distance[u] + weight
                if distance[v] is None or trial < distance[v]:
                    distance[v] = trial
                    improvements += 1
                    changed = True
        if not changed:
            break
    # Only reachable edges can establish an unbounded shortest-walk cost.
    for u, v, weight in edges:
        scanned += 1
        if distance[u] is not None and (distance[v] is None or distance[u] + weight < distance[v]):
            return Result('reachable-negative-cycle', (), '', passes, scanned, improvements)
    return Result('ok', tuple(distance), '', passes, scanned, improvements)


def mutant(n, edges, source, mode):
    """Incorrect controls; never part of the accepted decision route."""
    if mode == 'ignore-negative-sign':
        return shortest_distances(n, tuple((u, v, abs(w)) for u,v,w in edges), source)
    if mode == 'detect-unreachable-cycle':
        # Incorrectly adds a zero-cost super-source to every vertex.
        result = shortest_distances(n + 1, edges + tuple((n, v, 0) for v in range(n)), n)
        if result.status == 'reachable-negative-cycle':
            return result
        return shortest_distances(n, edges, source)
    if mode == 'one-relaxation-pass':
        distance = [None] * n
        distance[source] = 0
        for u,v,w in edges:
            if distance[u] is not None and (distance[v] is None or distance[u]+w < distance[v]):
                distance[v] = distance[u]+w
        return Result('ok', tuple(distance))
    raise ValueError('unknown mutant')
