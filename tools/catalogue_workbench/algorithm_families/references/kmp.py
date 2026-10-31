"""Reference and finite domain for Knuth-Morris-Pratt matching.

The reference compares the slice at every start index with the pattern.
"""
from itertools import product


def reference(text, pattern):
    if type(text) is not str or type(pattern) is not str:
        return ('reject', 'invalid-input')
    width = len(pattern)
    return ('ok', tuple(i for i in range(len(text) - width + 1) if text[i:i + width] == pattern))


def _strings(alphabet, longest, shortest=0):
    for length in range(shortest, longest + 1):
        for letters in product(alphabet, repeat=length):
            yield ''.join(letters)


def cases():
    """Every text over 'ab' of length 0..8 with every pattern over 'ab' of length
    0..5; every text over 'abc' of length 0..5 with every pattern over 'abc' of
    length 1..3; every text over 'ab' of length exactly 10 with every pattern over
    'ab' of length exactly 6 (the shortest inputs on which a border table built
    without fallback goes wrong need this size); three malformed inputs."""
    for text in _strings('ab', 8):
        for pattern in _strings('ab', 5):
            yield (text, pattern)
    for text in _strings('abc', 5):
        for pattern in _strings('abc', 3, 1):
            yield (text, pattern)
    for text in _strings('ab', 10, 10):
        for pattern in _strings('ab', 6, 6):
            yield (text, pattern)
    yield (1, 'a')
    yield ('a', None)
    yield (('a',), 'a')
