"""Reference and finite domain for minimum feedback vertex set.

The reference scans vertex subsets by increasing size, each size in
lexicographic order (itertools.combinations), and returns the first whose
removal leaves a forest. A graph is a forest exactly when its number of
distinct edges equals its number of vertices minus its number of connected
components; components are found by repeatedly merging labels along edges. No
cycle search, degree rule or branching.
"""
from itertools import combinations, product


def _is_forest(vertices, pairs):
    label = {v: v for v in vertices}
    inside = [(u, v) for u, v in pairs if u in label and v in label]
    merged = True
    while merged:
        merged = False
        for u, v in inside:
            low = min(label[u], label[v])
            if label[u] != low or label[v] != low:
                label[u] = label[v] = low
                merged = True
    return len(inside) == len(vertices) - len(set(label.values()))


def reference(n, edges):
    if type(n) is not int or type(edges) is not tuple or n < 0:
        return ('reject', 'invalid-input')
    for edge in edges:
        if type(edge) is not tuple or len(edge) != 2:
            return ('reject', 'invalid-input')
        if any(type(v) is not int or v < 0 or v >= n for v in edge) or edge[0] == edge[1]:
            return ('reject', 'invalid-input')
    pairs = set(tuple(sorted(edge)) for edge in edges)
    for size in range(n + 1):
        for removed in combinations(range(n), size):
            if _is_forest([v for v in range(n) if v not in removed], pairs):
                return ('ok', removed)
    raise AssertionError('removing every vertex always leaves a forest')


def cases():
    """Every simple graph on 0..6 vertices (edges u < v in increasing order);
    every sequence of 0..3 edges on 3 vertices over the 6 ordered pairs u != v
    (repeats, either orientation); five malformed inputs."""
    for n in range(7):
        pairs = tuple(combinations(range(n), 2))
        for mask in range(1 << len(pairs)):
            yield (n, tuple(pair for index, pair in enumerate(pairs) if mask >> index & 1))
    pairs = tuple((u, v) for u, v in product(range(3), repeat=2) if u != v)
    for length in range(4):
        for edges in product(pairs, repeat=length):
            yield (3, edges)
    yield (-2, ())
    yield (3, ((2, 2),))
    yield (3, ((1, 3),))
    yield (True, ())
    yield (3, ((0, 1), (2,)))
