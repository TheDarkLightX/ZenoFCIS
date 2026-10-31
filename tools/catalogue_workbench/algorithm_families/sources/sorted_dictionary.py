"""Dictionary kept as a sorted array of distinct int keys with a parallel array
of values; every lookup is a binary search (Knuth vol. 3, 6.2.1).

operations: ('insert', key, value) observes ('inserted',) or ('replaced',);
('delete', key) observes ('deleted',) or ('absent',); ('get', key) observes
('found', value) or ('absent',); ('successor', key) observes
('found', k, value) for the smallest stored key k > key, or ('absent',).
Result: ('ok', observations). ('reject', 'invalid-operation') if any operation
is malformed; checked before any operation runs.
"""

_ARITY = {'insert': 3, 'delete': 2, 'get': 2, 'successor': 2}


def _valid(operations):
    if type(operations) is not tuple:
        return False
    for operation in operations:
        if not (type(operation) is tuple and len(operation) >= 2 and type(operation[0]) is str
                and _ARITY.get(operation[0]) == len(operation)
                and all(type(field) is int for field in operation[1:])):
            return False
    return True


def _first_not_less(keys, key):
    low, high = 0, len(keys)
    while low < high:
        middle = (low + high) // 2
        if keys[middle] < key:
            low = middle + 1
        else:
            high = middle
    return low


def _first_greater(keys, key):
    low, high = 0, len(keys)
    while low < high:
        middle = (low + high) // 2
        if keys[middle] <= key:
            low = middle + 1
        else:
            high = middle
    return low


def _insert(keys, values, position, present, key, value):
    if present:
        values[position] = value
        return ('replaced',)
    keys.insert(position, key)
    values.insert(position, value)
    return ('inserted',)


def _delete(keys, values, position, present):
    if not present:
        return ('absent',)
    del keys[position]
    del values[position]
    return ('deleted',)


def _run(operations, insert, delete, successor_search):
    keys, values, observations = [], [], []
    for operation in operations:
        kind, key = operation[0], operation[1]
        position = _first_not_less(keys, key)
        present = position < len(keys) and keys[position] == key
        if kind == 'insert':
            observations.append(insert(keys, values, position, present, key, operation[2]))
        elif kind == 'delete':
            observations.append(delete(keys, values, position, present))
        elif kind == 'get':
            observations.append(('found', values[position]) if present else ('absent',))
        else:
            after = successor_search(keys, key)
            observations.append(('found', keys[after], values[after]) if after < len(keys) else ('absent',))
    return ('ok', tuple(observations))


def sorted_dictionary(operations):
    if not _valid(operations):
        return ('reject', 'invalid-operation')
    return _run(operations, _insert, _delete, _first_greater)


# Deliberately wrong variants; check() must refute each on the finite domain.

def mutant_successor_not_strict(operations):
    if not _valid(operations):
        return ('reject', 'invalid-operation')
    return _run(operations, _insert, _delete, _first_not_less)


def _insert_without_presence_check(keys, values, position, present, key, value):
    keys.insert(position, key)  # a stored key is duplicated instead of replaced
    values.insert(position, value)
    return ('inserted',)


def mutant_insert_duplicates_key(operations):
    if not _valid(operations):
        return ('reject', 'invalid-operation')
    return _run(operations, _insert_without_presence_check, _delete, _first_greater)


def _delete_without_match_check(keys, values, position, present):
    if position >= len(keys):  # deletes the next larger key when key is absent
        return ('absent',)
    del keys[position]
    del values[position]
    return ('deleted',)


def mutant_delete_without_match_check(operations):
    if not _valid(operations):
        return ('reject', 'invalid-operation')
    return _run(operations, _insert, _delete_without_match_check, _first_greater)
