"""Known graph algorithms composed by an explicit, closed typed grammar.

Outputs preserve query order, including duplicate queries. Reachability includes
zero-edge paths. Finite checking is not a theorem about arbitrary graph sizes.
"""
from __future__ import annotations
from collections import deque
from dataclasses import dataclass
from itertools import product
from ..strict import Refusal

GOAL = 'graph-reachability'

@dataclass(frozen=True)
class Limits:
    """Interactive preprocessing costs; no ISA, theorem or receipt width."""
    vertices: int = 512  # Default quadratic closure allowance; callers may select another algorithm/budget.
    edges: int = 262144  # Default adjacency intake, independently selectable for multigraphs.
    queries: int = 65536  # Default ordered answer workload, not a query-slot type width.

    def __post_init__(self):
        for name in ('vertices', 'edges', 'queries'):
            if type(getattr(self, name)) is not int or getattr(self, name) < 1:
                raise Refusal('Graph ' + name + ' allowance must be a positive integer')

DEFAULT_LIMITS = Limits()

@dataclass(frozen=True)
class Operator:
    id: str
    input_type: str
    output_type: str
    requires: tuple[str, ...]
    ensures: tuple[str, ...]

OPERATORS = (
    Operator('graph_adjacency', 'graph_queries', 'adjacency_queries', ('validated vertices and endpoints',), ('all edges retained', 'query order retained')),
    Operator('graph_repeated_bfs', 'adjacency_queries', 'labelled_answers', (), ('zero-edge reachability', 'original query slots retained')),
    Operator('graph_warshall_bitsets', 'adjacency_queries', 'reachability_index', (), ('reflexive transitive closure over original vertices',)),
    Operator('graph_scc_condense', 'adjacency_queries', 'dag_queries', (), ('canonical SCC partition', 'acyclic quotient', 'queries mapped to components with original slots')),
    Operator('graph_dag_bfs', 'dag_queries', 'labelled_answers', ('acyclic quotient and mapped queries',), ('quotient reachability answers with original slots',)),
    Operator('graph_topological_bitsets', 'dag_queries', 'reachability_index', ('acyclic quotient and mapped queries',), ('reflexive transitive closure over components', 'query slots retained')),
    Operator('graph_index_lookup', 'reachability_index', 'labelled_answers', ('query endpoints in index domain',), ('one Boolean per original query slot',)),
    Operator('graph_vertex_identity_control', 'adjacency_queries', 'labelled_answers', (), ('NEGATIVE CONTROL: wrongly treats reachability as original vertex identity',)),
    Operator('graph_restore_query_order', 'labelled_answers', 'reachability_answers', ('exactly one answer per original query slot',), ('answers in original query order',)),
)
OP_BY_ID = {op.id: op for op in OPERATORS}
LIBRARY = [dict(id=op.id, name=op.id.removeprefix('graph_').replace('_', ' '),
                executable_in_prototype=True, provenance=('Deliberately incorrect negative control' if op.id.endswith('_control') else 'Known algorithm / composition; no novelty claim'))
           for op in OPERATORS]

@dataclass(frozen=True)
class Graph:
    adjacency: tuple[tuple[int, ...], ...]
    queries: tuple[tuple[int, int, int], ...]  # original slot, source, target
    query_count: int
    # A quotient is not an interchangeable original-vertex graph.
    original_to_component: tuple[int, ...] | None = None

@dataclass(frozen=True)
class Index:
    rows: tuple[int, ...]
    queries: tuple[tuple[int, int, int], ...]
    query_count: int

@dataclass(frozen=True)
class Answers:
    labelled: tuple[tuple[int, bool], ...]
    query_count: int

class Meter:
    def __init__(self):
        self.counts = {'validation': {}, 'preprocessing': {}, 'queries': {}}
    def add(self, stage, operation, amount=1):
        d = self.counts[stage]
        d[operation] = d.get(operation, 0) + amount


def _validate(case, meter, limits):
    if not isinstance(limits, Limits):
        raise Refusal('Graph limits must be an immutable Limits value')
    if type(case) is not dict or set(case) != {'n', 'edges', 'queries'}:
        raise Refusal('Graph case must contain exactly n, edges, queries')
    n = case['n']
    if type(n) is not int or not 0 <= n <= limits.vertices:
        raise Refusal('Graph vertex count exceeds its selected allowance')
    edges, queries = case['edges'], case['queries']
    if type(edges) is not list or type(queries) is not list or len(edges) > limits.edges or len(queries) > limits.queries:
        raise Refusal('Graph edges and queries must be bounded lists')
    meter.add('validation', 'schema_checks')
    for name, pairs in (('edges', edges), ('queries', queries)):
        for pair in pairs:
            if type(pair) is not list or len(pair) != 2 or any(type(v) is not int or not 0 <= v < n for v in pair):
                raise Refusal('Graph ' + name + ' require pairs of valid integer vertex IDs')
            meter.add('validation', name)
    # Freeze the validated input so later stages cannot alter its contract.
    return n, tuple(tuple(p) for p in edges), tuple(tuple(p) for p in queries)


def _adjacency(raw, m):
    n, edges, queries = raw
    adj = [[] for _ in range(n)]
    m.add('preprocessing', 'vertex_initializations', n)
    for u, v in edges:
        adj[u].append(v)
        m.add('preprocessing', 'edge_visits')
    return Graph(tuple(tuple(row) for row in adj), tuple((i, u, v) for i, (u, v) in enumerate(queries)), len(queries))


def _bfs(g, m):
    out = []
    for slot, source, target in g.queries:
        m.add('queries', 'query_probes')
        seen = {source}
        todo = deque([source])
        while todo and target not in seen:
            u = todo.popleft()
            m.add('queries', 'vertex_visits')
            for v in g.adjacency[u]:
                m.add('queries', 'edge_visits')
                if v not in seen:
                    seen.add(v)
                    todo.append(v)
        out.append((slot, target in seen))
    return Answers(tuple(out), g.query_count)


def _warshall(g, m):
    n = len(g.adjacency)
    rows = [1 << u for u in range(n)]
    m.add('preprocessing', 'vertex_initializations', n)
    for u, row in enumerate(g.adjacency):
        for v in row:
            rows[u] |= 1 << v
            m.add('preprocessing', 'bitset_updates')
    for k in range(n):
        mask = 1 << k
        for u in range(n):
            m.add('preprocessing', 'bitset_tests')
            if rows[u] & mask:
                rows[u] |= rows[k]
                m.add('preprocessing', 'bitset_updates')
    return Index(tuple(rows), g.queries, g.query_count)


def _condense(g, m):
    adj = g.adjacency
    n = len(adj)
    reverse = [[] for _ in range(n)]
    for u, row in enumerate(adj):
        for v in row:
            reverse[v].append(u)
            m.add('preprocessing', 'edge_visits')
    visited = [False] * n
    finish = []
    # Explicit stacks avoid Python recursion as a hidden graph-size premise.
    for start in range(n):
        if visited[start]:
            continue
        visited[start] = True
        stack = [(start, 0)]
        while stack:
            u, i = stack[-1]
            if i == len(adj[u]):
                finish.append(u)
                stack.pop()
                m.add('preprocessing', 'vertex_visits')
            else:
                stack[-1] = (u, i + 1)
                v = adj[u][i]
                m.add('preprocessing', 'edge_visits')
                if not visited[v]:
                    visited[v] = True
                    stack.append((v, 0))
    groups = []
    assigned = [False] * n
    for start in reversed(finish):
        if assigned[start]:
            continue
        todo = [start]
        assigned[start] = True
        group = []
        while todo:
            u = todo.pop()
            group.append(u)
            m.add('preprocessing', 'vertex_visits')
            for v in reverse[u]:
                m.add('preprocessing', 'edge_visits')
                if not assigned[v]:
                    assigned[v] = True
                    todo.append(v)
        groups.append(group)
    # Linear canonicalization: component order is ascending minimum vertex;
    # members need not be sorted, only the immutable vertex->component map.
    old_map = [0] * n
    minima = {}
    for old, group in enumerate(groups):
        minima[min(group)] = old
        for v in group:
            old_map[v] = old
            m.add('preprocessing', 'component_assignments')
    renumber = {}
    for v in range(n):
        if v in minima:
            renumber[minima[v]] = len(renumber)
    mapping = tuple(renumber[old_map[v]] for v in range(n))
    dag = [[] for _ in groups]
    dedup = [set() for _ in groups]
    for u, row in enumerate(adj):
        a = mapping[u]
        for v in row:
            b = mapping[v]
            m.add('preprocessing', 'edge_visits')
            if a != b and b not in dedup[a]:
                dedup[a].add(b)
                dag[a].append(b)
    queries = tuple((slot, mapping[u], mapping[v]) for slot, u, v in g.queries)
    m.add('preprocessing', 'query_remaps', len(queries))
    return Graph(tuple(tuple(row) for row in dag), queries, g.query_count, mapping)


def _topological(g, m):
    m.add('validation', 'intermediate_checks')
    if g.original_to_component is None:
        raise Refusal('Topological quotient closure requires an SCC mapping')
    n = len(g.adjacency)
    indegree = [0] * n
    for row in g.adjacency:
        for v in row:
            indegree[v] += 1
            m.add('preprocessing', 'edge_visits')
    todo = deque(u for u in range(n) if indegree[u] == 0)
    order = []
    while todo:
        u = todo.popleft()
        order.append(u)
        m.add('preprocessing', 'vertex_visits')
        for v in g.adjacency[u]:
            indegree[v] -= 1
            m.add('preprocessing', 'edge_visits')
            if indegree[v] == 0:
                todo.append(v)
    m.add('validation', 'intermediate_checks')
    if len(order) != n:
        raise Refusal('Topological closure requires an acyclic quotient')
    rows = [1 << u for u in range(n)]
    for u in reversed(order):
        for v in g.adjacency[u]:
            rows[u] |= rows[v]
            m.add('preprocessing', 'bitset_updates')
    return Index(tuple(rows), g.queries, g.query_count)


def _lookup(index, m):
    out = []
    for slot, u, v in index.queries:
        m.add('validation', 'intermediate_checks')
        if not (0 <= u < len(index.rows) and 0 <= v < len(index.rows)):
            raise Refusal('Index query refers outside its vertex domain')
        m.add('queries', 'bitset_tests')
        out.append((slot, bool(index.rows[u] & (1 << v))))
    return Answers(tuple(out), index.query_count)


def _restore(answers, m):
    result = [None] * answers.query_count
    for slot, value in answers.labelled:
        m.add('validation', 'intermediate_checks')
        if type(slot) is not int or not 0 <= slot < len(result) or result[slot] is not None or type(value) is not bool:
            raise Refusal('Answer projection requires unique valid query slots and Booleans')
        result[slot] = value
        m.add('queries', 'answer_projections')
    for value in result:
        m.add('validation', 'intermediate_checks')
        if value is None:
            raise Refusal('Answer projection is missing original query slots')
    return result


def plans():
    """Enumerate all type-compatible paths; no list of hand-picked winners."""
    found = []
    pending = [('graph_queries', ())]
    while pending:
        typ, path = pending.pop(0)
        if typ == 'reachability_answers':
            found.append(path)
            continue
        for op in OPERATORS:
            if op.input_type == typ and op.id not in path and len(path) < 5:
                pending.append((op.output_type, path + (op.id,)))
    return found


def evaluate_with_counts(steps, case, *, limits=DEFAULT_LIMITS):
    meter = Meter()
    state = _validate(case, meter, limits)
    typ = 'graph_queries'
    if type(steps) not in (list, tuple) or len(steps) > 5:
        raise Refusal('Expected a bounded graph composition')
    for name in steps:
        if type(name) is not str or name not in OP_BY_ID:
            raise Refusal('Unknown graph operator')
        op = OP_BY_ID[name]
        if typ != op.input_type:
            raise Refusal('Graph composition has incompatible intermediate types')
        if name == 'graph_adjacency': state = _adjacency(state, meter)
        elif name == 'graph_repeated_bfs': state = _bfs(state, meter)
        elif name == 'graph_vertex_identity_control':
            meter.add('queries', 'identity_tests', len(state.queries))
            state = Answers(tuple((slot, u == v) for slot, u, v in state.queries), state.query_count)
        elif name == 'graph_warshall_bitsets': state = _warshall(state, meter)
        elif name == 'graph_scc_condense': state = _condense(state, meter)
        elif name == 'graph_dag_bfs':
            meter.add('validation', 'intermediate_checks')
            if state.original_to_component is None:
                raise Refusal('DAG BFS requires an SCC mapping')
            state = _bfs(state, meter)
        elif name == 'graph_topological_bitsets': state = _topological(state, meter)
        elif name == 'graph_index_lookup': state = _lookup(state, meter)
        elif name == 'graph_restore_query_order': state = _restore(state, meter)
        typ = op.output_type
    if typ != 'reachability_answers':
        raise Refusal('Graph composition did not produce its requested observation')
    return state, meter.counts


def evaluate(steps, case, *, limits=DEFAULT_LIMITS):
    return evaluate_with_counts(steps, case, limits=limits)[0]


def reference(case, *, limits=DEFAULT_LIMITS):
    """Independent BFS per source, using input edge pairs (not candidate states)."""
    raw = _validate(case, Meter(), limits)
    n, edges, queries = raw
    answer = []
    for source, target in queries:
        reached = {source}
        frontier = [source]
        while frontier:
            following = []
            for u in frontier:
                for a, b in edges:
                    if a == u and b not in reached:
                        reached.add(b)
                        following.append(b)
            frontier = following
        answer.append(target in reached)
    return answer


def cases():
    for n in range(4):
        possible = [(u, v) for u in range(n) for v in range(n) if u != v]
        pairs = list(product(range(n), repeat=2))
        for mask in range(1 << len(possible)):
            edges = [list(edge) for i, edge in enumerate(possible) if mask & (1 << i)]
            for length in range(3):
                for batch in product(pairs, repeat=length):
                    yield {'n': n, 'edges': edges, 'queries': [list(q) for q in batch]}
            if n > 1:
                yield {'n': n, 'edges': edges, 'queries': [list(q) for q in reversed(pairs)]}

DOMAIN = {'graph_vertices': [0, 1, 2, 3], 'graphs': 'all directed loopless labelled graphs',
          'query_batches': 'all ordered batches of length 0, 1, 2; plus reversed all-pairs for n>1',
          'zero_edge_paths': True, 'graph_count': 70, 'case_count': 5980}


def workloads():
    """Deterministic non-exhaustive workload cases, not a timing benchmark."""
    n = 48
    pairs = [[u, v] for u in range(n) for v in range(n)]
    graphs = {
        'cycle_all_pairs': [[u, (u + 1) % n] for u in range(n)],
        'dag_chain_all_pairs': [[u, u + 1] for u in range(n - 1)],
        'sparse_disconnected_all_pairs': [[u, u + 1] for u in range(n - 1) if u % 6 != 5],
        'dense_all_pairs': [[u, v] for u in range(n) for v in range(n) if u != v],
    }
    for name, edges in graphs.items():
        yield {'name': name, 'case': {'n': n, 'edges': edges, 'queries': pairs}}
    yield {'name': 'dag_duplicate_queries', 'case': {'n': n, 'edges': graphs['dag_chain_all_pairs'], 'queries': [[0, n - 1], [n - 1, 0]] * 1024}}
    yield {'name': 'cycle_one_query', 'case': {'n': n, 'edges': graphs['cycle_all_pairs'], 'queries': [[0, 1]]}}
