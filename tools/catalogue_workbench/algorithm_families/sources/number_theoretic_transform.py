"""Discrete Fourier transform over the field of integers modulo 17 by the
iterative radix-2 Cooley-Tukey method. 3 generates the multiplicative group
modulo 17 (order 16), so for each length n dividing 16, w = 3^(16/n) mod 17 is
a principal n-th root of unity and the transform X[j] = sum of x[i] * w^(i*j)
mod 17 is exact integer arithmetic. The input is put in bit-reversed order,
then stages of length 2, 4, ..., n combine pairs with butterflies
(u + t, u - t), where t is the second input times the stage's current power of
3^(16/length) (Cooley and Tukey; Pollard, The fast Fourier transform in a
finite field).

values: a tuple of ints in 0..16. Result: ('ok', spectrum) with spectrum the
tuple X of the same length. ('reject', 'invalid-input') when values is not a
tuple of ints in 0..16, checked first; ('reject', 'unsupported-length') when
its length is not 1, 2, 4, 8 or 16.
"""

MODULUS, GENERATOR, GROUP_ORDER = 17, 3, 16


def _valid(values):
    return type(values) is tuple and all(type(x) is int and 0 <= x < MODULUS for x in values)


def _supported(n):
    return 0 < n <= GROUP_ORDER and n & (n - 1) == 0


def _bit_reverse(items):
    n, j = len(items), 0
    for i in range(1, n):
        bit = n >> 1
        while j & bit:
            j ^= bit
            bit >>= 1
        j |= bit
        if i < j:
            items[i], items[j] = items[j], items[i]


def _transform(values, reorder=True, root_of=None, advance=True):
    items = list(values)
    n = len(items)
    if reorder:
        _bit_reverse(items)
    length = 2
    while length <= n:
        root = root_of(length) if root_of else pow(GENERATOR, GROUP_ORDER // length, MODULUS)
        half = length // 2
        for start in range(0, n, length):
            factor = 1
            for offset in range(half):
                u = items[start + offset]
                t = items[start + offset + half] * factor % MODULUS
                items[start + offset] = (u + t) % MODULUS
                items[start + offset + half] = (u - t) % MODULUS
                if advance:
                    factor = factor * root % MODULUS
        length *= 2
    return ('ok', tuple(items))


def number_theoretic_transform(values):
    if not _valid(values):
        return ('reject', 'invalid-input')
    if not _supported(len(values)):
        return ('reject', 'unsupported-length')
    return _transform(values)


# Deliberately wrong variants; check() must refute each on the finite domain.

def mutant_no_bit_reversal(values):
    if not _valid(values):
        return ('reject', 'invalid-input')
    if not _supported(len(values)):
        return ('reject', 'unsupported-length')
    return _transform(values, reorder=False)


def mutant_inverse_root(values):
    if not _valid(values):
        return ('reject', 'invalid-input')
    if not _supported(len(values)):
        return ('reject', 'unsupported-length')
    inverse = lambda length: pow(GENERATOR, GROUP_ORDER - GROUP_ORDER // length, MODULUS)  # w^-1, not w
    return _transform(values, root_of=inverse)


def mutant_twiddle_not_advanced(values):
    if not _valid(values):
        return ('reject', 'invalid-input')
    if not _supported(len(values)):
        return ('reject', 'unsupported-length')
    return _transform(values, advance=False)  # every butterfly of a stage uses factor 1
