"""Eulerian trail of a directed multigraph by Hierholzer's algorithm (Hierholzer
1873), iterative, always following the unused arc with the smallest target.
With that rule the trail found is the lexicographically smallest vertex sequence
among all Eulerian trails; the finite check compares exactly that claim with an
exhaustive search.

(n, arcs): n >= 0 vertices and a tuple of (u, v) pairs in 0..n-1; self-loops and
repeated arcs are allowed. Result: ('ok', trail) with trail the vertex sequence
(length len(arcs) + 1) of an Eulerian trail, () when there are no arcs;
('no-trail', None) when no trail uses every arc exactly once.
('reject', 'invalid-input') for malformed input.
"""


def _valid(n, arcs):
    return type(n) is int and n >= 0 and type(arcs) is tuple and all(
        type(arc) is tuple and len(arc) == 2
        and all(type(v) is int and 0 <= v < n for v in arc) for arc in arcs)


def _start(n, arcs):
    """The forced start vertex, or None when the degree conditions fail."""
    balance = [0] * n
    for u, v in arcs:
        balance[u] += 1
        balance[v] -= 1
    if any(abs(b) > 1 for b in balance):
        return None
    starts = [v for v in range(n) if balance[v] == 1]
    ends = [v for v in range(n) if balance[v] == -1]
    if len(starts) > 1 or len(starts) != len(ends):
        return None
    return starts[0] if starts else min(u for u, _ in arcs)


def _walk(n, arcs, start, smallest_first=True):
    pending = [[] for _ in range(n)]
    for u, v in arcs:
        pending[u].append(v)
    for targets in pending:
        targets.sort(reverse=smallest_first)  # pop() then yields the preferred target
    stack, trail = [start], []
    while stack:
        u = stack[-1]
        if pending[u]:
            stack.append(pending[u].pop())
        else:
            trail.append(stack.pop())
    return tuple(reversed(trail))


def eulerian_trail(n, arcs):
    if not _valid(n, arcs):
        return ('reject', 'invalid-input')
    if not arcs:
        return ('ok', ())
    start = _start(n, arcs)
    if start is None:
        return ('no-trail', None)
    trail = _walk(n, arcs, start)
    if len(trail) != len(arcs) + 1:  # some arcs were unreachable from the start
        return ('no-trail', None)
    return ('ok', trail)


# Deliberately wrong variants; check() must refute each on the finite domain.

def mutant_start_at_smallest_vertex(n, arcs):
    if not _valid(n, arcs):
        return ('reject', 'invalid-input')
    if not arcs:
        return ('ok', ())
    if _start(n, arcs) is None:
        return ('no-trail', None)
    trail = _walk(n, arcs, min(u for u, _ in arcs))  # ignores the vertex with surplus out-degree
    if len(trail) != len(arcs) + 1:
        return ('no-trail', None)
    return ('ok', trail)


def mutant_largest_target_first(n, arcs):
    if not _valid(n, arcs):
        return ('reject', 'invalid-input')
    if not arcs:
        return ('ok', ())
    start = _start(n, arcs)
    if start is None:
        return ('no-trail', None)
    trail = _walk(n, arcs, start, smallest_first=False)
    if len(trail) != len(arcs) + 1:
        return ('no-trail', None)
    return ('ok', trail)


def mutant_no_connectivity_check(n, arcs):
    if not _valid(n, arcs):
        return ('reject', 'invalid-input')
    if not arcs:
        return ('ok', ())
    start = _start(n, arcs)
    if start is None:
        return ('no-trail', None)
    return ('ok', _walk(n, arcs, start))  # a partial walk is reported as a trail
