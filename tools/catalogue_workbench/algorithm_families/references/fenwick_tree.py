"""Reference and finite domain for the Fenwick tree.

The reference stores the plain array and sums the requested slice directly.
"""
from itertools import product


def _valid(size, operations):
    if type(size) is not int or type(operations) is not tuple or size < 0:
        return False
    for operation in operations:
        if type(operation) is not tuple or len(operation) == 0:
            return False
        if operation[0] == 'add':
            if len(operation) != 3 or type(operation[1]) is not int or type(operation[2]) is not int:
                return False
            if operation[1] < 0 or operation[1] >= size:
                return False
        elif operation[0] == 'prefix':
            if len(operation) != 2 or type(operation[1]) is not int:
                return False
            if operation[1] < 0 or operation[1] > size:
                return False
        else:
            return False
    return True


def reference(size, operations):
    if not _valid(size, operations):
        return ('reject', 'invalid-input')
    values, sums = [0] * size, []
    for operation in operations:
        if operation[0] == 'add':
            values[operation[1]] += operation[2]
        else:
            sums.append(sum(values[:operation[1]]))
    return ('ok', tuple(sums))


def _alphabet(size):
    return tuple(('add', i, delta) for i in range(size) for delta in (1, -2)) + \
        tuple(('prefix', j) for j in range(size + 1))


def cases():
    """size 0..16: all sequences of 0..2 operations over add(i, d) with
    d in {1, -2} and prefix(j); size 0..5: also all sequences of exactly 3
    operations; seven malformed inputs."""
    for size in range(17):
        for length in range(3):
            for operations in product(_alphabet(size), repeat=length):
                yield (size, operations)
    for size in range(6):
        for operations in product(_alphabet(size), repeat=3):
            yield (size, operations)
    yield (-1, ())
    yield (True, ())
    yield (2, 'x')
    yield (2, (('add', 2, 1),))
    yield (2, (('prefix', 3),))
    yield (2, (('add', 0),))
    yield (2, (('add', 0, True),))
