"""Modular exponentiation by right-to-left binary square-and-multiply (Knuth
vol. 2, 4.6.3; CLRS 31.6), reducing after every product.

(base, exponent, modulus): ints. Result: ('ok', base**exponent mod modulus),
always in 0..modulus-1 (so modulus 1 gives 0, and 0**0 is 1 before reduction).
Refusals, in this order: ('reject', 'invalid-input') for a non-int argument,
('reject', 'invalid-modulus') for modulus < 1, ('reject', 'negative-exponent')
for exponent < 0.
"""


def _refusal(base, exponent, modulus):
    if not (type(base) is int and type(exponent) is int and type(modulus) is int):
        return ('reject', 'invalid-input')
    if modulus < 1:
        return ('reject', 'invalid-modulus')
    if exponent < 0:
        return ('reject', 'negative-exponent')
    return None


def modular_power(base, exponent, modulus):
    refusal = _refusal(base, exponent, modulus)
    if refusal:
        return refusal
    result, square, remaining = 1 % modulus, base % modulus, exponent
    while remaining:
        if remaining & 1:
            result = result * square % modulus
        square = square * square % modulus
        remaining >>= 1
    return ('ok', result)


# Deliberately wrong variants; check() must refute each on the finite domain.

def mutant_unreduced_start(base, exponent, modulus):
    refusal = _refusal(base, exponent, modulus)
    if refusal:
        return refusal
    result, square, remaining = 1, base % modulus, exponent  # 1 is not reduced for modulus 1
    while remaining:
        if remaining & 1:
            result = result * square % modulus
        square = square * square % modulus
        remaining >>= 1
    return ('ok', result)


def mutant_squares_before_multiplying(base, exponent, modulus):
    refusal = _refusal(base, exponent, modulus)
    if refusal:
        return refusal
    result, square, remaining = 1 % modulus, base % modulus, exponent
    while remaining:
        square = square * square % modulus  # squared one step too early
        if remaining & 1:
            result = result * square % modulus
        remaining >>= 1
    return ('ok', result)


def mutant_drops_top_bit(base, exponent, modulus):
    refusal = _refusal(base, exponent, modulus)
    if refusal:
        return refusal
    result, square, remaining = 1 % modulus, base % modulus, exponent
    while remaining > 1:  # the highest set bit is never multiplied in
        if remaining & 1:
            result = result * square % modulus
        square = square * square % modulus
        remaining >>= 1
    return ('ok', result)
