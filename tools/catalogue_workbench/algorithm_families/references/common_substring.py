"""Reference and finite domain for the longest common substring.

The reference tries lengths from longest to shortest and, for each, all start
pairs in lexicographic order, comparing slices directly; no table.
"""
from itertools import product


def reference(first, second):
    if type(first) is not str or type(second) is not str:
        return ('reject', 'invalid-input')
    for length in range(min(len(first), len(second)), 0, -1):
        for i in range(len(first) - length + 1):
            for j in range(len(second) - length + 1):
                if first[i:i + length] == second[j:j + length]:
                    return ('ok', (length, i, j))
    return ('ok', (0, 0, 0))


def _strings(alphabet, longest):
    for length in range(longest + 1):
        for letters in product(alphabet, repeat=length):
            yield ''.join(letters)


def cases():
    """Every pair of strings over 'ab' of length 0..5; every pair over 'abc' of
    length 0..4; two malformed inputs."""
    for alphabet, longest in (('ab', 5), ('abc', 4)):
        strings = tuple(_strings(alphabet, longest))
        for first in strings:
            for second in strings:
                yield (first, second)
    yield (1, 'a')
    yield ('a', None)
