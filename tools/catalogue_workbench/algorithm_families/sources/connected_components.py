"""Connected components of an undirected graph by iterative depth-first search
from each unlabelled vertex in increasing order (Hopcroft and Tarjan 1973).
Because starts are taken in increasing order, each start is the smallest vertex
of its component.

(n, edges): n >= 0 vertices and a tuple of (u, v) pairs with 0 <= u, v < n;
self-loops and repeated edges are allowed and change nothing. Result:
('ok', labels) where labels[v] is the smallest vertex in v's component.
('reject', 'invalid-input') for malformed input.
"""


def _valid(n, edges):
    return type(n) is int and n >= 0 and type(edges) is tuple and all(
        type(edge) is tuple and len(edge) == 2
        and all(type(v) is int and 0 <= v < n for v in edge) for edge in edges)


def _label(neighbours, n):
    label = [None] * n
    for start in range(n):
        if label[start] is None:
            label[start] = start
            stack = [start]
            while stack:
                u = stack.pop()
                for v in neighbours[u]:
                    if label[v] is None:
                        label[v] = start
                        stack.append(v)
    return tuple(label)


def components(n, edges):
    if not _valid(n, edges):
        return ('reject', 'invalid-input')
    neighbours = [[] for _ in range(n)]
    for u, v in edges:
        neighbours[u].append(v)
        neighbours[v].append(u)
    return ('ok', _label(neighbours, n))


# Deliberately wrong variants; check() must refute each on the finite domain.

def mutant_directed_edges_only(n, edges):
    if not _valid(n, edges):
        return ('reject', 'invalid-input')
    neighbours = [[] for _ in range(n)]
    for u, v in edges:
        neighbours[u].append(v)  # the reverse direction is never recorded
    return ('ok', _label(neighbours, n))


def mutant_labels_by_component_number(n, edges):
    if not _valid(n, edges):
        return ('reject', 'invalid-input')
    neighbours = [[] for _ in range(n)]
    for u, v in edges:
        neighbours[u].append(v)
        neighbours[v].append(u)
    label, count = [None] * n, 0
    for start in range(n):
        if label[start] is None:
            label[start] = count  # ordinal instead of smallest vertex
            stack = [start]
            while stack:
                u = stack.pop()
                for v in neighbours[u]:
                    if label[v] is None:
                        label[v] = count
                        stack.append(v)
            count += 1
    return ('ok', tuple(label))
