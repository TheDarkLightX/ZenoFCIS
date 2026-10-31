"""Exact mathematical integer powers; 0**0 is explicitly defined as 1.

Only exact int inputs are accepted (not bool). Scalar scratch is invocation
local, cannot alias inputs, and is not retained. No I/O or global mutation.
"""


def _error(base, exponent):
    if type(base) is not int or type(exponent) is not int:
        return ('reject', 'invalid-shape')
    if exponent < 0:
        return ('reject', 'invalid-domain')
    return None


def power(base, exponent):
    """Binary exponentiation, O(log(n+1)) multiplication calls.

    At loop entry result * factor**remaining equals the requested power.
    Stored integer count is constant; bit sizes and multiplication costs are
    not constant. This is neither bounded-machine nor resource admission.
    """
    error = _error(base, exponent)
    if error is not None:
        return error
    result, factor, remaining = 1, base, exponent
    while remaining:
        if remaining & 1:
            result *= factor
        remaining >>= 1
        if remaining:
            factor *= factor
    return ('ok', result)


def oracle(base, exponent):
    """Independent literal repeated multiplication, not binary decomposition."""
    error = _error(base, exponent)
    if error is not None:
        return error
    result = 1
    for _ in range(exponent):
        result *= base
    return ('ok', result)


def mutant(base, exponent):
    """Wrong control: squares before consuming the current low bit."""
    error = _error(base, exponent)
    if error is not None:
        return error
    result, factor, remaining = 1, base, exponent
    while remaining:
        factor *= factor
        if remaining & 1:
            result *= factor
        remaining >>= 1
    return ('ok', result)


def cases():
    for base in range(-8, 9):
        for exponent in range(13):
            yield (base, exponent)
