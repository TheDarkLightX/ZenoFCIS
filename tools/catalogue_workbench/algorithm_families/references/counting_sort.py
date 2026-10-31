"""Reference and finite domain for stable counting sort.

The reference collects, for each key in increasing order, the records with that
key by a filtering scan of the input: no counts or positions are computed.
"""
from itertools import product


def reference(bound, records):
    if type(bound) is not int or type(records) is not tuple:
        return ('reject', 'invalid-input')
    for record in records:
        if type(record) is not tuple or len(record) != 2:
            return ('reject', 'invalid-input')
        if type(record[0]) is not int or type(record[1]) is not int:
            return ('reject', 'invalid-input')
    if bound < 1:
        return ('reject', 'invalid-key-bound')
    for key, _ in records:
        if key < 0 or key >= bound:
            return ('reject', 'key-out-of-range')
    out = []
    for key in range(bound):
        out.extend(record for record in records if record[0] == key)
    return ('ok', tuple(out))


def cases():
    """bound 1..3 with all tuples of 0..4 records over key {-1,0,1,2,3} and
    payload {0,1}; bound 0 and -1 with all such tuples of 0..1 records; and five
    malformed inputs."""
    kinds = tuple(product(range(-1, 4), range(2)))
    for bound in (1, 2, 3):
        for length in range(5):
            for records in product(kinds, repeat=length):
                yield (bound, records)
    for bound in (0, -1):
        for length in range(2):
            for records in product(kinds, repeat=length):
                yield (bound, records)
    yield ('3', ())
    yield (True, ())
    yield (2, 'x')
    yield (2, ((0,),))
    yield (2, ((0, True),))
