"""Fenwick tree (binary indexed tree) for point additions and prefix sums over an
array that starts all zero (Fenwick 1994).

(size, operations): ('add', i, delta) adds delta to element i (0 <= i < size);
('prefix', j) observes the sum of elements 0..j-1 (0 <= j <= size, so prefix 0
is 0). Result: ('ok', tuple of the prefix observations in order).
('reject', 'invalid-input') for a malformed or negative size, a malformed
operation or an index outside its range; checked before any operation runs.
"""


def _valid(size, operations):
    if type(size) is not int or size < 0 or type(operations) is not tuple:
        return False
    for operation in operations:
        if type(operation) is not tuple:
            return False
        if len(operation) == 3 and operation[0] == 'add':
            if not (type(operation[1]) is int and type(operation[2]) is int and 0 <= operation[1] < size):
                return False
        elif len(operation) == 2 and operation[0] == 'prefix':
            if not (type(operation[1]) is int and 0 <= operation[1] <= size):
                return False
        else:
            return False
    return True


def fenwick(size, operations):
    if not _valid(size, operations):
        return ('reject', 'invalid-input')
    tree = [0] * (size + 1)  # tree[i] holds the sum of elements i-lowbit(i) .. i-1
    sums = []
    for operation in operations:
        if operation[0] == 'add':
            index = operation[1] + 1
            while index <= size:
                tree[index] += operation[2]
                index += index & -index
        else:
            index, total = operation[1], 0
            while index > 0:
                total += tree[index]
                index -= index & -index
            sums.append(total)
    return ('ok', tuple(sums))


# Deliberately wrong variants; check() must refute each on the finite domain.

def mutant_update_stops_before_last_node(size, operations):
    if not _valid(size, operations):
        return ('reject', 'invalid-input')
    tree, sums = [0] * (size + 1), []
    for operation in operations:
        if operation[0] == 'add':
            index = operation[1] + 1
            while index < size:  # node size is never updated
                tree[index] += operation[2]
                index += index & -index
        else:
            index, total = operation[1], 0
            while index > 0:
                total += tree[index]
                index -= index & -index
            sums.append(total)
    return ('ok', tuple(sums))


def mutant_prefix_includes_endpoint(size, operations):
    if not _valid(size, operations):
        return ('reject', 'invalid-input')
    tree, sums = [0] * (size + 1), []
    for operation in operations:
        if operation[0] == 'add':
            index = operation[1] + 1
            while index <= size:
                tree[index] += operation[2]
                index += index & -index
        else:
            index, total = min(operation[1] + 1, size), 0  # closed instead of half-open
            while index > 0:
                total += tree[index]
                index -= index & -index
            sums.append(total)
    return ('ok', tuple(sums))


def mutant_query_steps_by_one(size, operations):
    if not _valid(size, operations):
        return ('reject', 'invalid-input')
    tree, sums = [0] * (size + 1), []
    for operation in operations:
        if operation[0] == 'add':
            index = operation[1] + 1
            while index <= size:
                tree[index] += operation[2]
                index += index & -index
        else:
            index, total = operation[1], 0
            while index > 0:
                total += tree[index]
                index -= 1  # overlapping ranges are summed repeatedly
            sums.append(total)
    return ('ok', tuple(sums))
