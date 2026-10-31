"""Reference and finite domain for the binary-heap priority queue.

The reference keeps pending entries in an unordered list and pops the minimum
(priority, push number) found by min(); no heap order is maintained.
"""
from itertools import product


def _valid(operations):
    if type(operations) is not tuple:
        return False
    for operation in operations:
        if type(operation) is not tuple or len(operation) == 0:
            return False
        if operation[0] == 'pop':
            if len(operation) != 1:
                return False
        elif operation[0] == 'push':
            if len(operation) != 2 or type(operation[1]) is not int:
                return False
        else:
            return False
    return True


def reference(operations):
    if not _valid(operations):
        return ('reject', 'invalid-operation')
    pending, observations, pushes = [], [], 0
    for operation in operations:
        if operation[0] == 'push':
            pending.append((operation[1], pushes))
            pushes += 1
            observations.append(('pushed', len(pending)))
        elif not pending:
            observations.append(('empty',))
        else:
            smallest = min(pending)
            pending.remove(smallest)
            observations.append(('popped', smallest[0], smallest[1]))
    return ('ok', tuple(observations))


def cases():
    """All sequences of 0..7 operations over push 0, push 1, push 2 and pop,
    and five malformed inputs."""
    alphabet = (('push', 0), ('push', 1), ('push', 2), ('pop',))
    for length in range(8):
        for operations in product(alphabet, repeat=length):
            yield (operations,)
    for bad in ('pop', (('push',),), (('push', True),), (('pop', 1),), (('push', 1), ('peek',))):
        yield (bad,)
