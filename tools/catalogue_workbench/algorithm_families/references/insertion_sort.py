"""Reference and finite domain for stable insertion sort.

The reference sorts positions by the explicit pair (key, original position) with
the built-in sorted(), so stability is stated directly rather than inherited from
the implementation's comparison policy.
"""
from itertools import product


def reference(records):
    if type(records) is not tuple:
        return ('reject', 'invalid-input')
    for record in records:
        if type(record) is not tuple or len(record) != 2:
            return ('reject', 'invalid-input')
        if type(record[0]) is not int or type(record[1]) is not int:
            return ('reject', 'invalid-input')
    order = sorted(range(len(records)), key=lambda position: (records[position][0], position))
    return ('ok', tuple(records[position] for position in order))


def cases():
    """All tuples of 0..6 records with key in {0,1,2} and payload in {0,1}, and
    five malformed inputs."""
    kinds = tuple(product(range(3), range(2)))
    for length in range(7):
        for records in product(kinds, repeat=length):
            yield (records,)
    for bad in ('x', ((0,),), ((0, True),), ((0, 1), 5), ((0, 1, 2),)):
        yield (bad,)
