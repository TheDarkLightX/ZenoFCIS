"""Modular inverse by the extended Euclidean algorithm (Knuth vol. 2, 4.5.2;
CLRS 31.2), tracking only the coefficient of a.

(a, modulus): ints. Result: ('ok', x) with 0 <= x < modulus and a*x - 1
divisible by modulus (for modulus 1 this is x = 0); ('no-inverse', g) when
g = gcd(a, modulus) > 1. ('reject', 'invalid-input') for a non-int argument;
('reject', 'invalid-modulus') when modulus < 1.
"""


def _valid(a, modulus):
    return type(a) is int and type(modulus) is int


def modular_inverse(a, modulus):
    if not _valid(a, modulus):
        return ('reject', 'invalid-input')
    if modulus < 1:
        return ('reject', 'invalid-modulus')
    # Invariant: coefficient * a == remainder (mod modulus) for both rows.
    old_remainder, remainder = modulus, a % modulus
    old_coefficient, coefficient = 0, 1
    while remainder:
        quotient = old_remainder // remainder
        old_remainder, remainder = remainder, old_remainder - quotient * remainder
        old_coefficient, coefficient = coefficient, old_coefficient - quotient * coefficient
    if old_remainder != 1:
        return ('no-inverse', old_remainder)
    return ('ok', old_coefficient % modulus)


# Deliberately wrong variants; check() must refute each on the finite domain.

def mutant_unnormalized_result(a, modulus):
    if not _valid(a, modulus):
        return ('reject', 'invalid-input')
    if modulus < 1:
        return ('reject', 'invalid-modulus')
    old_remainder, remainder = modulus, a % modulus
    old_coefficient, coefficient = 0, 1
    while remainder:
        quotient = old_remainder // remainder
        old_remainder, remainder = remainder, old_remainder - quotient * remainder
        old_coefficient, coefficient = coefficient, old_coefficient - quotient * coefficient
    if old_remainder != 1:
        return ('no-inverse', old_remainder)
    return ('ok', old_coefficient)  # may be negative


def mutant_ignores_common_factor(a, modulus):
    if not _valid(a, modulus):
        return ('reject', 'invalid-input')
    if modulus < 1:
        return ('reject', 'invalid-modulus')
    old_remainder, remainder = modulus, a % modulus
    old_coefficient, coefficient = 0, 1
    while remainder:
        quotient = old_remainder // remainder
        old_remainder, remainder = remainder, old_remainder - quotient * remainder
        old_coefficient, coefficient = coefficient, old_coefficient - quotient * coefficient
    return ('ok', old_coefficient % modulus)  # reports an inverse even when gcd > 1


def mutant_rejects_modulus_one(a, modulus):
    if not _valid(a, modulus):
        return ('reject', 'invalid-input')
    if modulus < 2:  # modulus 1 is valid and has the inverse 0
        return ('reject', 'invalid-modulus')
    old_remainder, remainder = modulus, a % modulus
    old_coefficient, coefficient = 0, 1
    while remainder:
        quotient = old_remainder // remainder
        old_remainder, remainder = remainder, old_remainder - quotient * remainder
        old_coefficient, coefficient = coefficient, old_coefficient - quotient * coefficient
    if old_remainder != 1:
        return ('no-inverse', old_remainder)
    return ('ok', old_coefficient % modulus)
