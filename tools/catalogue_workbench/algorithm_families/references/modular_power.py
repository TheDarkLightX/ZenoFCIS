"""Reference and finite domain for modular exponentiation.

The reference multiplies exponent copies of base with exact unbounded integers
and reduces once at the end; no squaring and no intermediate reduction.
"""
from itertools import product


def reference(base, exponent, modulus):
    if type(base) is not int or type(exponent) is not int or type(modulus) is not int:
        return ('reject', 'invalid-input')
    if modulus < 1:
        return ('reject', 'invalid-modulus')
    if exponent < 0:
        return ('reject', 'negative-exponent')
    value = 1
    for _ in range(exponent):
        value *= base
    return ('ok', value % modulus)


def cases():
    """Every base in -6..6, exponent in -1..16 and modulus in -1..10; three
    malformed inputs."""
    for base, exponent, modulus in product(range(-6, 7), range(-1, 17), range(-1, 11)):
        yield (base, exponent, modulus)
    yield (True, 1, 2)
    yield (2, '1', 3)
    yield (2, 1, None)
