"""Reference and finite domain for the Held-Karp shortest tour.

The reference tries every ordering of vertices 1..n-1 after 0, in lexicographic
order (itertools.permutations), and keeps the first ordering of least cost; no
subset table.
"""
from itertools import permutations, product


def reference(weights):
    if type(weights) is not tuple or len(weights) == 0:
        return ('reject', 'invalid-input')
    n = len(weights)
    for u in range(n):
        row = weights[u]
        if type(row) is not tuple or len(row) != n:
            return ('reject', 'invalid-input')
        for v in range(n):
            if (u == v and row[v] is not None) or (row[v] is not None and type(row[v]) is not int):
                return ('reject', 'invalid-input')
    if n == 1:
        return ('ok', (0, (0,)))
    best = None
    for order in permutations(range(1, n)):
        tour = (0,) + order
        steps = [(tour[i], tour[(i + 1) % n]) for i in range(n)]
        if any(weights[u][v] is None for u, v in steps):
            continue
        cost = sum(weights[u][v] for u, v in steps)
        if best is None or cost < best[0]:
            best = (cost, tour)
    return ('no-tour', None) if best is None else ('ok', best)


def _matrices(n, entries):
    cells = tuple((u, v) for u in range(n) for v in range(n) if u != v)
    for choice in product(entries, repeat=len(cells)):
        value = dict(zip(cells, choice))
        yield (tuple(tuple(value.get((u, v)) for v in range(n)) for u in range(n)),)


def cases():
    """n = 1; n = 2 and n = 3 with every off-diagonal entry in {None,0,1,2};
    n = 4 with every off-diagonal entry in {1,2}, and again in {None,1}; five
    malformed inputs."""
    yield (((None,),),)
    for n, entries in ((2, (None, 0, 1, 2)), (3, (None, 0, 1, 2)), (4, (1, 2)), (4, (None, 1))):
        yield from _matrices(n, entries)
    yield ((),)
    yield (((None, 1),),)
    yield (((0,),),)
    yield (((None, True), (1, None)),)
    yield ('x',)
