"""Reference and finite domain for deterministic Miller-Rabin.

The reference is trial division by 2 and then by every odd number up to the
square root. It uses no modular exponentiation and no witnesses.
"""

# Strong pseudoprimes that pass the first 1, 2, 3, 4, 5, 6, 8 and 11 prime bases
# respectively (Pomerance, Selfridge and Wagstaff 1980; Jaeschke 1993). The
# finite check itself establishes only that trial division finds each composite.
PSEUDOPRIMES = (2047, 1373653, 25326001, 3215031751, 2152302898747, 3474749660383,
                341550071728321, 3825123056546413051)


def reference(n):
    if type(n) is not int:
        return ('reject', 'invalid-input')
    if n >= 1 << 64:
        return ('reject', 'out-of-range')
    if n < 2:
        return ('ok', False)
    if n % 2 == 0:
        return ('ok', n == 2)
    divisor = 3
    while divisor * divisor <= n:
        if n % divisor == 0:
            return ('ok', False)
        divisor += 2
    return ('ok', True)


def cases():
    """Every integer from -3 to 65536; the eight strong pseudoprimes above; the
    primes 4294967291 and 4294967311; the composites 2**64 - 1 and 2**63; the
    out-of-range values 2**64 and 2**64 + 1; three malformed inputs."""
    for n in range(-3, 65537):
        yield (n,)
    for n in PSEUDOPRIMES:
        yield (n,)
    for n in (4294967291, 4294967311, (1 << 64) - 1, 1 << 63, 1 << 64, (1 << 64) + 1):
        yield (n,)
    for bad in (True, '7', None):
        yield (bad,)
