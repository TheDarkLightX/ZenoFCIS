"""Finite graph catalogue: immutable semantic boundaries and independent oracles.

Every mutable list, set and dictionary below is invocation-owned scratch, never
retained globally or returned. Public results contain only tuples, integers and
None. Generators enumerate immutable input tuples in a deterministic order.
"""
from itertools import combinations, permutations, product
from heapq import heappop, heappush

from common import graph_error, ok, reject


def _error(n, edges, start=None, *, weighted=False, undirected=False,
           nonnegative=False, has_start=False):
    reason = graph_error(n, edges, weighted=weighted, undirected=undirected,
                         nonnegative=nonnegative)
    if reason is not None:
        return reject(reason)
    if has_start and (type(start) is not int or not 0 <= start < n):
        return reject('invalid-start')
    return None


def bfs(n, edges, start):
    error = _error(n, edges, start, has_start=True)
    if error is not None:
        return error
    adjacency = [[] for _ in range(n)]
    for u, v in edges:
        adjacency[u].append(v)
    distances = [None] * n
    distances[start] = 0
    queue = [start]
    head = 0
    while head < len(queue):
        u = queue[head]
        head += 1
        for v in adjacency[u]:
            if distances[v] is None:
                distances[v] = distances[u] + 1
                queue.append(v)
    return ok(tuple(distances))


def bfs_oracle(n, edges, start):
    error = _error(n, edges, start, has_start=True)
    if error is not None:
        return error
    edge_set = set(edges)
    distances = [None] * n
    distances[start] = 0
    other = tuple(v for v in range(n) if v != start)
    for length in range(1, n):
        for tail in permutations(other, length):
            path = (start,) + tail
            if all((path[i], path[i + 1]) in edge_set for i in range(length)):
                v = path[-1]
                if distances[v] is None or length < distances[v]:
                    distances[v] = length
    return ok(tuple(distances))


def topo(n, edges):
    error = _error(n, edges)
    if error is not None:
        return error
    adjacency = [[] for _ in range(n)]
    indegree = [0] * n
    for u, v in edges:
        adjacency[u].append(v)
        indegree[v] += 1
    ready = []
    for v in range(n):
        if indegree[v] == 0:
            heappush(ready, v)
    order = []
    while ready:
        u = heappop(ready)
        order.append(u)
        for v in adjacency[u]:
            indegree[v] -= 1
            if indegree[v] == 0:
                heappush(ready, v)
    return ok(tuple(order)) if len(order) == n else reject('cycle')


def topo_oracle(n, edges):
    error = _error(n, edges)
    if error is not None:
        return error
    for order in permutations(range(n)):
        positions = {v: i for i, v in enumerate(order)}
        if all(positions[u] < positions[v] for u, v in edges):
            return ok(order)
    return reject('cycle')


def dijkstra(n, edges, start):
    error = _error(n, edges, start, weighted=True, nonnegative=True, has_start=True)
    if error is not None:
        return error
    adjacency = [[] for _ in range(n)]
    for u, v, weight in edges:
        adjacency[u].append((v, weight))
    distances = [None] * n
    finalized = [False] * n
    distances[start] = 0
    for _ in range(n):
        u = None
        for v in range(n):
            if not finalized[v] and distances[v] is not None:
                if u is None or distances[v] < distances[u]:
                    u = v
        if u is None:
            break
        finalized[u] = True
        for v, weight in adjacency[u]:
            candidate = distances[u] + weight
            if distances[v] is None or candidate < distances[v]:
                distances[v] = candidate
    return ok(tuple(distances))


def dijkstra_oracle(n, edges, start):
    error = _error(n, edges, start, weighted=True, nonnegative=True, has_start=True)
    if error is not None:
        return error
    weights = {(u, v): weight for u, v, weight in edges}
    distances = [None] * n
    distances[start] = 0
    other = tuple(v for v in range(n) if v != start)
    for length in range(1, n):
        for tail in permutations(other, length):
            path = (start,) + tail
            pairs = tuple(zip(path, path[1:]))
            if all(pair in weights for pair in pairs):
                distance = sum(weights[pair] for pair in pairs)
                v = path[-1]
                if distances[v] is None or distance < distances[v]:
                    distances[v] = distance
    return ok(tuple(distances))


def _greedy_forest(n, edges, reverse=False):
    parents = list(range(n))
    ranks = [0] * n

    def root(v):
        while parents[v] != v:
            parents[v] = parents[parents[v]]
            v = parents[v]
        return v

    selected = []
    for u, v, weight in sorted(edges, key=lambda e: (e[2], e[0], e[1]),
                               reverse=reverse):
        a, b = root(u), root(v)
        if a != b:
            if ranks[a] < ranks[b]:
                a, b = b, a
            parents[b] = a
            if ranks[a] == ranks[b]:
                ranks[a] += 1
            selected.append((u, v, weight))
    return tuple(sorted(selected, key=lambda e: (e[2], e[0], e[1])))


def kruskal(n, edges):
    error = _error(n, edges, weighted=True, undirected=True)
    if error is not None:
        return error
    return ok(_greedy_forest(n, edges))


def _connectivity(n, edges):
    # Relational transitive closure, independent of the candidate's disjoint sets.
    reach = [{v} for v in range(n)]
    for u, v, _ in edges:
        reach[u].add(v)
        reach[v].add(u)
    for intermediate in range(n):
        for source in range(n):
            if intermediate in reach[source]:
                reach[source].update(reach[intermediate])
    return tuple(frozenset(row) for row in reach)


def kruskal_oracle(n, edges):
    error = _error(n, edges, weighted=True, undirected=True)
    if error is not None:
        return error
    original = _connectivity(n, edges)
    components = len(set(original))
    # A spanning subgraph with n-components edges is a forest iff it preserves
    # connectivity. Enumerating only that size omits no spanning forest.
    best_key = None
    best = None
    for subset in combinations(edges, n - components):
        if _connectivity(n, subset) != original:
            continue
        ordered = tuple(sorted((w, u, v) for u, v, w in subset))
        key = (sum(w for u, v, w in subset), ordered)
        if best_key is None or key < best_key:
            best_key = key
            best = tuple((u, v, w) for w, u, v in ordered)
    return ok(best)


def bfs_stack_mutant(n, edges, start):
    error = _error(n, edges, start, has_start=True)
    if error is not None:
        return error
    distances = [None] * n
    stack = [(start, 0)]
    while stack:
        u, distance = stack.pop()
        if distances[u] is not None:
            continue
        distances[u] = distance
        for a, v in edges:
            if a == u and distances[v] is None:
                stack.append((v, distance + 1))
    return ok(tuple(distances))


def topo_ignore_cycle_mutant(n, edges):
    result = topo(n, edges)
    return ok(tuple(range(n))) if result == reject('cycle') else result


def dijkstra_discovery_mutant(n, edges, start):
    error = _error(n, edges, start, weighted=True, nonnegative=True, has_start=True)
    if error is not None:
        return error
    distances = [None] * n
    distances[start] = 0
    ready = [(0, start)]
    while ready:
        distance, u = heappop(ready)
        for a, v, weight in edges:
            if a == u and distances[v] is None:
                distances[v] = distance + weight
                heappush(ready, (distances[v], v))
    return ok(tuple(distances))


def kruskal_maximum_mutant(n, edges):
    error = _error(n, edges, weighted=True, undirected=True)
    if error is not None:
        return error
    return ok(_greedy_forest(n, edges, reverse=True))


def _directed_pairs(n):
    return tuple((u, v) for u in range(n) for v in range(n) if u != v)


def bfs_cases():
    for n in range(1, 5):
        pairs = _directed_pairs(n)
        for flags in product((False, True), repeat=len(pairs)):
            edges = tuple(pair for pair, flag in zip(pairs, flags) if flag)
            for start in range(n):
                yield n, edges, start


def topo_cases():
    for n in range(5):
        pairs = _directed_pairs(n)
        for flags in product((False, True), repeat=len(pairs)):
            yield n, tuple(pair for pair, flag in zip(pairs, flags) if flag)


def dijkstra_cases():
    for n in range(1, 4):
        pairs = _directed_pairs(n)
        for weights in product((None, 0, 1, 2), repeat=len(pairs)):
            edges = tuple((u, v, w) for (u, v), w in zip(pairs, weights)
                          if w is not None)
            for start in range(n):
                yield n, edges, start


def kruskal_cases():
    for n in range(5):
        pairs = tuple(combinations(range(n), 2))
        for weights in product((None, -1, 0, 1), repeat=len(pairs)):
            yield n, tuple((u, v, w) for (u, v), w in zip(pairs, weights)
                           if w is not None)


FAMILIES = {
    'bfs': {
        'candidate': bfs, 'oracle': bfs_oracle, 'cases': bfs_cases,
        'expected_count': sum(n * 2 ** (n * (n - 1)) for n in range(1, 5)),
        'invalid_cases': (((True, (), 0), ('reject', 'invalid-shape')), ((2, ((1, 0), (0, 1)), 0), ('reject', 'invalid-order')), ((2, ((0, 2),), 0), ('reject', 'invalid-vertex')), ((1, (), True), ('reject', 'invalid-start')), ((0, (), 0), ('reject', 'invalid-start')), ((1, ((0,),), 0), ('reject', 'invalid-shape')), ((1, ((0, 0), (0, 0)), 0), ('reject', 'invalid-order'))),
        'additional_cases': ((3, ((0, 0), (0, 1), (1, 1)), 0),
                             (4, (), 2)),
        'mutant': bfs_stack_mutant,
        'negative_cases': ((3, ((0, 1), (0, 2), (2, 1)), 0),),
    },
    'topological-sort': {
        'candidate': topo, 'oracle': topo_oracle, 'cases': topo_cases,
        'expected_count': sum(2 ** (n * (n - 1)) for n in range(5)),
        'invalid_cases': (((-1, ()), ('reject', 'invalid-vertex')), ((2, ((1, 0), (0, 1))), ('reject', 'invalid-order')), ((1, ((0, True),)), ('reject', 'invalid-integer')), ((1, ((0, 1),)), ('reject', 'invalid-vertex')), ((1, ((0,),)), ('reject', 'invalid-shape'))),
        'additional_cases': ((1, ((0, 0),)), (5, ((0, 4), (1, 3)))),
        'mutant': topo_ignore_cycle_mutant,
        'negative_cases': ((2, ((0, 1), (1, 0))),),
    },
    'dijkstra': {
        'candidate': dijkstra, 'oracle': dijkstra_oracle, 'cases': dijkstra_cases,
        'expected_count': sum(n * 4 ** (n * (n - 1)) for n in range(1, 4)),
        'invalid_cases': (((2, ((0, 1, -1),), 0), ('reject', 'negative-weight')), ((2, ((0, 1, True),), 0), ('reject', 'invalid-integer')), ((2, ((0, 2, 0),), 0), ('reject', 'invalid-vertex')), ((1, (), -1), ('reject', 'invalid-start')), ((1, (), False), ('reject', 'invalid-start')), ((1, ((0, 0),), 0), ('reject', 'invalid-shape'))),
        'additional_cases': ((3, ((0, 0, 0), (0, 1, 10 ** 100),
                                  (1, 2, 10 ** 100)), 0),
                             (4, ((0, 1, 0), (0, 2, 0), (1, 2, 0)), 0)),
        'mutant': dijkstra_discovery_mutant,
        'negative_cases': ((3, ((0, 1, 2), (0, 2, 0), (2, 1, 0)), 0),),
    },
    'kruskal-forest': {
        'candidate': kruskal, 'oracle': kruskal_oracle, 'cases': kruskal_cases,
        'expected_count': sum(4 ** (n * (n - 1) // 2) for n in range(5)),
        'invalid_cases': (((2, ((1, 0, 1),)), ('reject', 'invalid-vertex')), ((1, ((0, 0, 1),)), ('reject', 'invalid-vertex')), ((2, ((0, 1, False),)), ('reject', 'invalid-integer')), ((2, ((0, 2, 1),)), ('reject', 'invalid-vertex')), ((2, ((0, 1, 0), (0, 1, 1))), ('reject', 'invalid-order'))),
        'additional_cases': ((5, ((0, 1, -10 ** 100), (0, 2, 0),
                                  (1, 2, 0), (3, 4, 10 ** 100))),
                             (4, ((0, 1, 1), (0, 2, 1), (0, 3, 1),
                                  (1, 2, 1), (1, 3, 1), (2, 3, 1)))),
        'mutant': kruskal_maximum_mutant,
        'negative_cases': ((3, ((0, 1, -1), (0, 2, 0), (1, 2, 1))),),
    },
}
