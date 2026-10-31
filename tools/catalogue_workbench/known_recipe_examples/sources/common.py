"""Shared boundary predicates, not algorithm oracles. No retained state."""

def ok(value):
    return ('ok', value)


def reject(reason):
    return ('reject', reason)


def integer_tuple(value):
    return type(value) is tuple and all(type(x) is int for x in value)


def graph_error(n, edges, weighted=False, undirected=False, nonnegative=False):
    """Validate canonical immutable edge records; preserve observable precedence."""
    if type(n) is not int or type(edges) is not tuple:
        return 'invalid-shape'
    if n < 0:
        return 'invalid-vertex'
    arity = 3 if weighted else 2
    previous = None
    for edge in edges:
        if type(edge) is not tuple or len(edge) != arity:
            return 'invalid-shape'
        if not all(type(x) is int for x in edge):
            return 'invalid-integer'
        u, v = edge[:2]
        if not (0 <= u < n and 0 <= v < n) or (undirected and u >= v):
            return 'invalid-vertex'
        if previous is not None and (u, v) <= previous:
            return 'invalid-order'
        if weighted and nonnegative and edge[2] < 0:
            return 'negative-weight'
        previous = (u, v)
    return None
