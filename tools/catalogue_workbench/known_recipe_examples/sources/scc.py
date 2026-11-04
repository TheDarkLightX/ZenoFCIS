"""Pure bounded SCC/condensation proposal; all mutable scratch is invocation-local."""
from dataclasses import dataclass

# Preserve the original example's default edge cost; callers may spend more.
DEFAULT_MAX_EDGES = 65536
# The existing example's separate vertex envelope is unchanged.
MAX_VERTICES = 512

@dataclass(frozen=True)
class Result:
    status: str
    reason: str = ''
    components: tuple = ()
    vertex_component: tuple = ()
    edges: tuple = ()


def validate(n, edges, *, max_edges=DEFAULT_MAX_EDGES):
    if type(max_edges) is not int or max_edges <= 0: return 'invalid-edge-limit'
    if type(n) is not int or n < 0: return 'invalid-vertex-count'
    if type(edges) is not tuple: return 'invalid-edge-container'
    if n > MAX_VERTICES or len(edges) > max_edges: return 'resource-cap'
    for edge in edges:
        if type(edge) is not tuple or len(edge) != 2 or any(type(v) is not int for v in edge): return 'invalid-edge'
        if any(v < 0 or v >= n for v in edge): return 'vertex-out-of-range'
    return ''


def _partition(n, edges, mode='correct'):
    adjacency = [[] for _ in range(n)]
    reverse = [[] for _ in range(n)]
    for u,v in edges:
        adjacency[u].append(v)
        reverse[v].append(u)
    seen = [False] * n
    finish = []
    for start in range(n):
        if seen[start]: continue
        seen[start] = True
        frames = [(start,0)]
        while frames:
            vertex,index = frames[-1]
            if index == len(adjacency[vertex]):
                frames.pop(); finish.append(vertex)
            else:
                neighbour = adjacency[vertex][index]
                frames[-1] = (vertex,index+1)
                if not seen[neighbour]:
                    seen[neighbour] = True
                    frames.append((neighbour,0))
    traversal = adjacency if mode == 'omit-transpose' else reverse
    ordering = finish if mode == 'wrong-finish-order' else reversed(finish)
    seen = [False] * n
    groups = []
    for start in ordering:
        if seen[start]: continue
        seen[start] = True
        pending = [start]
        group = []
        while pending:
            vertex = pending.pop(); group.append(vertex)
            for neighbour in traversal[vertex]:
                if not seen[neighbour]:
                    seen[neighbour] = True; pending.append(neighbour)
        groups.append(tuple(sorted(group)))
    return tuple(sorted(groups))


def scc(n, edges, *, max_edges=DEFAULT_MAX_EDGES):
    reason = validate(n,edges,max_edges=max_edges)
    if reason: return Result('reject',reason)
    groups = _partition(n,edges)
    ids = [0] * n
    for component,group in enumerate(groups):
        for vertex in group: ids[vertex] = component
    arcs = tuple(sorted({(ids[u],ids[v]) for u,v in edges if ids[u] != ids[v]}))
    return Result('ok','',groups,tuple(ids),arcs)


def mutant(n, edges, name):
    if name in ('omit-transpose','wrong-finish-order'):
        return _partition(n,edges,name)
    if name == 'retain-condensation-self-loops':
        result = scc(n,edges)
        return tuple(sorted({(result.vertex_component[u],result.vertex_component[v]) for u,v in edges}))
    raise ValueError('unknown-mutant')
