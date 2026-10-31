"""Reference and finite domain for the suffix array.

The reference sorts start positions by the suffix strings themselves with the
built-in sorted(); no ranks or doubling.
"""
from itertools import product


def reference(text):
    if type(text) is not str:
        return ('reject', 'invalid-input')
    return ('ok', tuple(sorted(range(len(text)), key=lambda i: text[i:])))


def cases():
    """Every string over 'abc' of length 0..8 and three malformed inputs."""
    for length in range(9):
        for letters in product('abc', repeat=length):
            yield (''.join(letters),)
    for bad in (1, None, ('a',)):
        yield (bad,)
