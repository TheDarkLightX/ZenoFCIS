"""Reference and finite domain for the modular inverse.

The reference searches every residue x in 0..modulus-1 for a*x == 1 (mod
modulus) and finds the gcd as the largest common divisor by a downward scan; it
performs no Euclidean division chain.
"""
from itertools import product


def reference(a, modulus):
    if type(a) is not int or type(modulus) is not int:
        return ('reject', 'invalid-input')
    if modulus < 1:
        return ('reject', 'invalid-modulus')
    for x in range(modulus):
        if (a * x - 1) % modulus == 0:
            return ('ok', x)
    for divisor in range(modulus, 0, -1):
        if a % divisor == 0 and modulus % divisor == 0:
            return ('no-inverse', divisor)
    raise AssertionError('1 divides every integer')


def cases():
    """Every a in -40..40 with every modulus in -2..40; three malformed inputs."""
    for a, modulus in product(range(-40, 41), range(-2, 41)):
        yield (a, modulus)
    yield (True, 5)
    yield (3, '5')
    yield (None, 5)
