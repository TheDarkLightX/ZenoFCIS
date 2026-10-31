"""Deterministic Miller-Rabin primality test for integers below 2**64, with the
first twelve primes as bases (Miller 1976; Rabin 1980). Published searches for
strong pseudoprimes (Jaeschke 1993; Sorenson and Webster 2017) report that no odd
composite below about 3.18 * 10**23 passes all twelve bases; outside the finite
check, correctness rests on that external result.

n: int. Result: ('ok', True) if n is prime, ('ok', False) otherwise (including
every n < 2). ('reject', 'out-of-range') for n >= 2**64; ('reject',
'invalid-input') for a non-int.
"""

_BASES = (2, 3, 5, 7, 11, 13, 17, 19, 23, 29, 31, 37)


def _strong_test(n, bases):
    if n < 2:
        return False
    for p in bases:
        if n % p == 0:
            return n == p
    d, s = n - 1, 0
    while d % 2 == 0:
        d //= 2
        s += 1
    for a in bases:
        x = pow(a, d, n)
        if x == 1 or x == n - 1:
            continue
        for _ in range(s - 1):
            x = x * x % n
            if x == n - 1:
                break
        else:
            return False
    return True


def is_prime(n):
    if type(n) is not int:
        return ('reject', 'invalid-input')
    if n >= 1 << 64:
        return ('reject', 'out-of-range')
    return ('ok', _strong_test(n, _BASES))


# Deliberately wrong variants; check() must refute each on the finite domain.

def mutant_four_bases(n):
    if type(n) is not int:
        return ('reject', 'invalid-input')
    if n >= 1 << 64:
        return ('reject', 'out-of-range')
    return ('ok', _strong_test(n, _BASES[:4]))


def mutant_eleven_bases(n):
    if type(n) is not int:
        return ('reject', 'invalid-input')
    if n >= 1 << 64:
        return ('reject', 'out-of-range')
    return ('ok', _strong_test(n, _BASES[:11]))


def mutant_one_squaring_short(n):
    if type(n) is not int:
        return ('reject', 'invalid-input')
    if n >= 1 << 64:
        return ('reject', 'out-of-range')
    if n < 2:
        return ('ok', False)
    for p in _BASES:
        if n % p == 0:
            return ('ok', n == p)
    d, s = n - 1, 0
    while d % 2 == 0:
        d //= 2
        s += 1
    for a in _BASES:
        x = pow(a, d, n)
        if x == 1 or x == n - 1:
            continue
        for _ in range(s - 2):  # the last squaring is never examined
            x = x * x % n
            if x == n - 1:
                break
        else:
            return ('ok', False)
    return ('ok', True)


def mutant_no_small_prime_guard(n):
    if type(n) is not int:
        return ('reject', 'invalid-input')
    if n >= 1 << 64:
        return ('reject', 'out-of-range')
    if n < 2:
        return ('ok', False)
    if n % 2 == 0:  # only even numbers are screened; a base equal to n fails its own test
        return ('ok', n == 2)
    d, s = n - 1, 0
    while d % 2 == 0:
        d //= 2
        s += 1
    for a in _BASES:
        x = pow(a, d, n)
        if x == 1 or x == n - 1:
            continue
        for _ in range(s - 1):
            x = x * x % n
            if x == n - 1:
                break
        else:
            return ('ok', False)
    return ('ok', True)
