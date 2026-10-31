"""Minimum edge colouring by backtracking. The distinct undirected edges are
listed in increasing order. Colour budgets are tried from the largest vertex
degree upwards (the edges at one vertex need distinct colours, so no smaller
budget can work); for each budget, edges receive colours in order, smallest
first, backtracking on a clash with an earlier edge that shares an endpoint, and
a colour more than one above the largest used so far is never tried, since
renaming colours could make it smaller. The first complete colouring is the
lexicographically smallest proper colouring within the budget. By Vizing's
theorem the largest degree plus one always suffices; the loop does not rely on
it (Golomb and Baumert; Vizing).

(n, edges): n >= 0 vertices and a tuple of (u, v) pairs with u != v in 0..n-1;
repeats and either orientation are allowed and name one edge. Result:
('ok', colouring) with one (u, v, colour) triple per distinct edge, u < v, in
increasing order of (u, v). ('reject', 'invalid-input') for malformed input or
a self-loop.
"""


def _valid(n, edges):
    return type(n) is int and n >= 0 and type(edges) is tuple and all(
        type(edge) is tuple and len(edge) == 2 and all(type(v) is int and 0 <= v < n for v in edge)
        and edge[0] != edge[1] for edge in edges)


def _clashes(pairs):
    """For each edge, the earlier edges that share an endpoint with it."""
    return [[j for j in range(i) if set(pairs[i]) & set(pairs[j])] for i in range(len(pairs))]


def _extend(clashes, colours, budget):
    index = len(colours)
    if index == len(clashes):
        return True
    ceiling = min(budget, max(colours, default=-1) + 2)
    for colour in range(ceiling):
        if all(colours[j] != colour for j in clashes[index]):
            colours.append(colour)
            if _extend(clashes, colours, budget):
                return True
            colours.pop()
    return False


def _largest_degree(n, pairs):
    degree = [0] * n
    for u, v in pairs:
        degree[u] += 1
        degree[v] += 1
    return max(degree, default=0)


def _colour(n, pairs, clashes):
    budget, colours = _largest_degree(n, pairs), []
    while not _extend(clashes, colours, budget):
        budget += 1
    return ('ok', tuple((u, v, colour) for (u, v), colour in zip(pairs, colours)))


def edge_colouring(n, edges):
    if not _valid(n, edges):
        return ('reject', 'invalid-input')
    pairs = sorted({(min(u, v), max(u, v)) for u, v in edges})
    return _colour(n, pairs, _clashes(pairs))


# Deliberately wrong variants; check() must refute each on the finite domain.

def mutant_first_fit_greedy(n, edges):
    if not _valid(n, edges):
        return ('reject', 'invalid-input')
    pairs = sorted({(min(u, v), max(u, v)) for u, v in edges})
    clashes, colours = _clashes(pairs), []
    for index in range(len(pairs)):  # smallest free colour, never revised
        used = {colours[j] for j in clashes[index]}
        colours.append(min(colour for colour in range(len(pairs) + 1) if colour not in used))
    return ('ok', tuple((u, v, colour) for (u, v), colour in zip(pairs, colours)))


def mutant_clash_on_first_endpoint(n, edges):
    if not _valid(n, edges):
        return ('reject', 'invalid-input')
    pairs = sorted({(min(u, v), max(u, v)) for u, v in edges})
    clashes = [[j for j in range(i) if pairs[i][0] == pairs[j][0]]  # misses shared second endpoints
               for i in range(len(pairs))]
    return _colour(n, pairs, clashes)


def mutant_colours_in_input_order(n, edges):
    if not _valid(n, edges):
        return ('reject', 'invalid-input')
    pairs = []
    for u, v in edges:  # first appearance order instead of increasing order
        if (min(u, v), max(u, v)) not in pairs:
            pairs.append((min(u, v), max(u, v)))
    result = _colour(n, pairs, _clashes(pairs))
    return ('ok', tuple(sorted(result[1])))
