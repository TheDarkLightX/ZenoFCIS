"""Reference and finite domain for union-find.

The reference keeps an explicit owner label per element and relabels the whole
second set on every merge (quick-find); labels are minima over explicit
memberships. It has no parent pointers.
"""
from itertools import combinations, product


def _valid(size, operations):
    if type(size) is not int or type(operations) is not tuple or size < 0:
        return False
    for operation in operations:
        if type(operation) is not tuple or len(operation) != 3:
            return False
        if operation[0] != 'union' and operation[0] != 'same':
            return False
        for element in operation[1:]:
            if type(element) is not int or element < 0 or element >= size:
                return False
    return True


def reference(size, operations):
    if not _valid(size, operations):
        return ('reject', 'invalid-input')
    owner, observations = list(range(size)), []
    for kind, a, b in operations:
        together = owner[a] == owner[b]
        if kind == 'same':
            observations.append(together)
        else:
            observations.append(not together)
            old = owner[b]
            owner = [owner[a] if label == old else label for label in owner]
    labels = tuple(min(u for u in range(size) if owner[u] == owner[v]) for v in range(size))
    return ('ok', (tuple(observations), labels))


def cases():
    """size 0..4: all sequences of 0..3 operations over union(a, b) for every
    ordered pair and same(a, b) for every pair a < b; size 5: all sequences of
    0..4 unions over the pairs a < b; seven malformed inputs."""
    for size in range(5):
        alphabet = tuple(('union', a, b) for a, b in product(range(size), repeat=2)) + \
            tuple(('same', a, b) for a, b in combinations(range(size), 2))
        for length in range(4):
            for operations in product(alphabet, repeat=length):
                yield (size, operations)
    alphabet = tuple(('union', a, b) for a, b in combinations(range(5), 2))
    for length in range(5):
        for operations in product(alphabet, repeat=length):
            yield (5, operations)
    yield (-1, ())
    yield (True, ())
    yield (2, 'x')
    yield (2, (('union', 0, 2),))
    yield (2, (('union', 0),))
    yield (2, (('find', 0, 1),))
    yield (2, (('same', 0, True),))
