"""Disjoint-set forest with union by size and path compression (Galler and
Fischer 1964; Tarjan 1975).

(size, operations): elements 0..size-1 start as singletons. ('union', a, b)
observes True when a and b were in different sets (which are then merged) and
False otherwise; ('same', a, b) observes whether a and b share a set.
Result: ('ok', (observations, labels)) where labels[v] is the smallest element of
v's final set. ('reject', 'invalid-input') for a malformed or negative size, a
malformed operation or an element outside 0..size-1; checked before any
operation runs.
"""


def _valid(size, operations):
    if type(size) is not int or size < 0 or type(operations) is not tuple:
        return False
    for operation in operations:
        if not (type(operation) is tuple and len(operation) == 3
                and operation[0] in ('union', 'same')
                and all(type(element) is int and 0 <= element < size for element in operation[1:])):
            return False
    return True


def _find(parent, element):
    root = element
    while parent[root] != root:
        root = parent[root]
    while parent[element] != root:  # path compression
        parent[element], element = root, parent[element]
    return root


def _labels(parent, size, find):
    smallest = {}
    for element in range(size):
        smallest.setdefault(find(parent, element), element)
    return tuple(smallest[find(parent, element)] for element in range(size))


def union_find(size, operations):
    if not _valid(size, operations):
        return ('reject', 'invalid-input')
    parent, weight, observations = list(range(size)), [1] * size, []
    for kind, a, b in operations:
        root_a, root_b = _find(parent, a), _find(parent, b)
        if kind == 'same':
            observations.append(root_a == root_b)
        elif root_a == root_b:
            observations.append(False)
        else:
            if weight[root_a] < weight[root_b]:
                root_a, root_b = root_b, root_a
            parent[root_b] = root_a
            weight[root_a] += weight[root_b]
            observations.append(True)
    return ('ok', (tuple(observations), _labels(parent, size, _find)))


# Deliberately wrong variants; check() must refute each on the finite domain.

def mutant_links_element_not_root(size, operations):
    if not _valid(size, operations):
        return ('reject', 'invalid-input')
    parent, weight, observations = list(range(size)), [1] * size, []
    for kind, a, b in operations:
        root_a, root_b = _find(parent, a), _find(parent, b)
        if kind == 'same':
            observations.append(root_a == root_b)
        elif root_a == root_b:
            observations.append(False)
        else:
            if weight[root_a] < weight[root_b]:
                a, b, root_a, root_b = b, a, root_b, root_a
            parent[b] = root_a  # links the element, detaching it from its old tree
            weight[root_a] += weight[root_b]
            observations.append(True)
    return ('ok', (tuple(observations), _labels(parent, size, _find)))


def _find_one_step(parent, element):
    return parent[element]  # correct only for depth at most one


def mutant_find_one_step(size, operations):
    if not _valid(size, operations):
        return ('reject', 'invalid-input')
    parent, weight, observations = list(range(size)), [1] * size, []
    for kind, a, b in operations:
        root_a, root_b = _find_one_step(parent, a), _find_one_step(parent, b)
        if kind == 'same':
            observations.append(root_a == root_b)
        elif root_a == root_b:
            observations.append(False)
        else:
            if weight[root_a] < weight[root_b]:
                root_a, root_b = root_b, root_a
            parent[root_b] = root_a
            weight[root_a] += weight[root_b]
            observations.append(True)
    return ('ok', (tuple(observations), _labels(parent, size, _find_one_step)))


def mutant_union_always_reports_merge(size, operations):
    if not _valid(size, operations):
        return ('reject', 'invalid-input')
    parent, weight, observations = list(range(size)), [1] * size, []
    for kind, a, b in operations:
        root_a, root_b = _find(parent, a), _find(parent, b)
        if kind == 'same':
            observations.append(root_a == root_b)
        elif root_a == root_b:
            observations.append(True)  # should report False
        else:
            if weight[root_a] < weight[root_b]:
                root_a, root_b = root_b, root_a
            parent[root_b] = root_a
            weight[root_a] += weight[root_b]
            observations.append(True)
    return ('ok', (tuple(observations), _labels(parent, size, _find)))
