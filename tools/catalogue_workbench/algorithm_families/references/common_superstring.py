"""Reference and finite domain for shortest common superstring.

A shortest superstring uses only characters of the input strings (a character
inside no occurrence could be deleted), so the reference enumerates strings
over the sorted input characters by increasing length, each length in
lexicographic order (itertools.product), and returns the first containing every
input string; no overlaps, containment pass or dynamic programme.
"""
from itertools import product


def reference(strings):
    if type(strings) is not tuple or any(type(s) is not str for s in strings):
        return ('reject', 'invalid-input')
    letters = sorted(set(''.join(strings)))
    length = 0
    while True:
        for characters in product(letters, repeat=length):
            text = ''.join(characters)
            if all(s in text for s in strings):
                return ('ok', text)
        length += 1


def _words(alphabet, lengths):
    return tuple(''.join(characters) for length in lengths for characters in product(alphabet, repeat=length))


def cases():
    """Every tuple of 0..3 strings over {a, b} of length 0..3 (3616); every
    tuple of 4 strings over {a, b} of length 1..3 (38416); every pair of
    strings over {a, b, c} of length 1..3 that contains a c (1325); five
    malformed inputs. Each case is a one-element argument tuple."""
    binary = _words('ab', range(4))
    for count in range(4):
        for strings in product(binary, repeat=count):
            yield (strings,)
    for strings in product(_words('ab', (1, 2, 3)), repeat=4):
        yield (strings,)
    ternary = _words('abc', (1, 2, 3))
    for strings in product(ternary, repeat=2):
        if 'c' in strings[0] + strings[1]:
            yield (strings,)
    yield ('ab',)
    yield (None,)
    yield (('a', None),)
    yield ((('a',),),)
    yield ((True, 'a'),)
