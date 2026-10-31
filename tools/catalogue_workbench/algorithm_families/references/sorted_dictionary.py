"""Reference and finite domain for the sorted-array dictionary.

The reference stores entries in a built-in dict and finds a successor by
scanning all stored keys; it performs no binary search.
"""
from itertools import product


def _valid(operations):
    if type(operations) is not tuple:
        return False
    for operation in operations:
        if type(operation) is not tuple or len(operation) == 0:
            return False
        if operation[0] == 'insert':
            arity = 3
        elif operation[0] in ('delete', 'get', 'successor'):
            arity = 2
        else:
            return False
        if len(operation) != arity or any(type(field) is not int for field in operation[1:]):
            return False
    return True


def reference(operations):
    if not _valid(operations):
        return ('reject', 'invalid-operation')
    table, observations = {}, []
    for operation in operations:
        kind, key = operation[0], operation[1]
        if kind == 'insert':
            observations.append(('replaced',) if key in table else ('inserted',))
            table[key] = operation[2]
        elif kind == 'delete':
            observations.append(('deleted',) if key in table else ('absent',))
            table.pop(key, None)
        elif kind == 'get':
            observations.append(('found', table[key]) if key in table else ('absent',))
        else:
            larger = [stored for stored in table if stored > key]
            if larger:
                nearest = min(larger)
                observations.append(('found', nearest, table[nearest]))
            else:
                observations.append(('absent',))
    return ('ok', tuple(observations))


def cases():
    """All sequences of 0..4 operations over insert(k, v) for k in {0,1,2} and
    v in {0,1}, delete(k), get(k) for k in {0,1,2}, and successor(k) for k in
    {-1,0,1,2}; five malformed inputs."""
    alphabet = tuple(('insert', k, v) for k in range(3) for v in range(2)) + \
        tuple(('delete', k) for k in range(3)) + tuple(('get', k) for k in range(3)) + \
        tuple(('successor', k) for k in range(-1, 3))
    for length in range(5):
        for operations in product(alphabet, repeat=length):
            yield (operations,)
    for bad in ('x', (('insert', 1),), (('get', True),), (('remove', 1),), (('insert', 1, None),)):
        yield (bad,)
