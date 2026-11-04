"""Pure checked 0-1 shortest distances; all mutation is invocation-owned scratch."""
from collections import deque
from dataclasses import dataclass

MAX_VERTICES = 256
# Preserve the original example's default scan cost; callers may spend more.
DEFAULT_MAX_EDGES = 65536

@dataclass(frozen=True)
class Result:
    status: str
    distances: tuple = ()
    reason: str = ''
    settled: int = 0
    scanned: int = 0
    pushes: int = 0
    pops: int = 0
    stale: int = 0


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
        if type(w) is not int or w not in (0, 1):
            return 'invalid-binary-weight'
    if type(source) is not int or not 0 <= source < n:
        return 'invalid-source'
    return None


def shortest_distances(n, edges, source, *, max_edges=DEFAULT_MAX_EDGES):
    reason = error(n, edges, source, max_edges=max_edges)
    if reason is not None:
        return Result('refused', reason=reason)
    adjacency = [[] for _ in range(n)]
    for u, v, w in edges:
        adjacency[u].append((v, w))
    distance = [None] * n
    final = [False] * n
    distance[source] = 0
    queue = deque(((0, source),))
    settled = scanned = pops = stale = 0
    pushes = 1
    while queue:
        label, u = queue.popleft()
        pops += 1
        if final[u] or distance[u] != label:
            stale += 1
            continue
        final[u] = True
        settled += 1
        for v, weight in adjacency[u]:
            scanned += 1
            trial = label + weight
            if not final[v] and (distance[v] is None or trial < distance[v]):
                distance[v] = trial
                entry = (trial, v)
                if weight == 0:
                    queue.appendleft(entry)
                else:
                    queue.append(entry)
                pushes += 1
    return Result('ok', tuple(distance), '', settled, scanned, pushes, pops, stale)


def mutant(n, edges, source, mode):
    """Deliberately incorrect algorithms, never used by the decision API."""
    if mode not in ('fifo-settle', 'seen-on-discovery', 'unit-weights'):
        raise ValueError('unknown mutant')
    reason = error(n, edges, source)
    if reason:
        return Result('refused', reason=reason)
    adj = [[] for _ in range(n)]
    for u, v, w in edges:
        adj[u].append((v, w))
    d = [None] * n
    d[source] = 0
    done = set()
    q = deque((source,))
    while q:
        u = q.popleft()
        if u in done:
            continue
        done.add(u)
        for v, w in adj[u]:
            trial = d[u] + (1 if mode == 'unit-weights' else w)
            if v in done or (mode == 'seen-on-discovery' and d[v] is not None):
                continue
            if d[v] is None or trial < d[v]:
                d[v] = trial
                if w == 0 and mode != 'fifo-settle':
                    q.appendleft(v)
                else:
                    q.append(v)
    return Result('ok', tuple(d))
