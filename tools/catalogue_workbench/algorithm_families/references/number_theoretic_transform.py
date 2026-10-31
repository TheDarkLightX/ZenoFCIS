"""Reference and finite domain for the discrete Fourier transform modulo 17.

The reference evaluates the definition directly: w is 3 multiplied by itself
16/n times modulo 17, and X[j] is the sum over i of x[i] * w^(i*j), with the
powers formed by repeated multiplication and the sum reduced modulo 17 at the
end. No reordering, butterflies or stages.
"""
from itertools import product


def reference(values):
    if type(values) is not tuple:
        return ('reject', 'invalid-input')
    if any(type(x) is not int or x < 0 or x > 16 for x in values):
        return ('reject', 'invalid-input')
    n = len(values)
    if n not in (1, 2, 4, 8, 16):
        return ('reject', 'unsupported-length')
    root = 1
    for _ in range(16 // n):
        root = root * 3 % 17
    spectrum = []
    for j in range(n):
        total, power, step = 0, 1, 1
        for _ in range(j):
            step = step * root % 17
        for i in range(n):
            total += values[i] * power
            power = power * step % 17
        spectrum.append(total % 17)
    return ('ok', tuple(spectrum))


def cases():
    """Every vector of length 1, 2 and 4 over 0..16 (17 + 289 + 83521); every
    vector of length 8 over {0, 1, 16} (6561); every vector of length 16 over
    {0, 1} with at most two ones (137) or with value v at position p and zeros
    elsewhere for v in 2..16 and p in 0..15 (240); nine malformed or
    unsupported inputs."""
    for n in (1, 2, 4):
        yield from ((values,) for values in product(range(17), repeat=n))
    yield from ((values,) for values in product((0, 1, 16), repeat=8))
    for ones in range(3):
        for mask in range(1 << 16):
            if bin(mask).count('1') == ones:
                yield (tuple(mask >> p & 1 for p in range(16)),)
    for value in range(2, 17):
        for position in range(16):
            yield (tuple(value if p == position else 0 for p in range(16)),)
    yield ((),)
    yield ((0, 1, 2),)
    yield ((1,) * 32,)
    yield ((17,),)
    yield ((0, -1),)
    yield ((True, 0),)
    yield ('ab',)
    yield ((1, 2, 3, 17, 5),)
    yield (None,)
