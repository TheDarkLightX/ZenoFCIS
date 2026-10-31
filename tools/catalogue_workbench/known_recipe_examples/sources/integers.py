"""Two original exact-integer recipes; no I/O or retained state.

Exact int arguments only (bool and subclasses reject). Inputs/results contain
immutable scalar values. All scratch is local and cannot escape through aliases.
Host resource exceptions propagate; they are not domain rejections or proofs.
"""


def gcd(a, b):
    """Nonnegative Euclidean GCD, with gcd(0, 0) explicitly defined as zero."""
    if type(a) is not int or type(b) is not int:
        return ('reject', 'invalid-shape')
    left, right = abs(a), abs(b)
    while right:
        left, right = right, left % right
    return ('ok', left)


def gcd_reference(a, b):
    """Independent divisor enumeration; intended only for the declared small grid."""
    if type(a) is not int or type(b) is not int:
        return ('reject', 'invalid-shape')
    left, right = abs(a), abs(b)
    if not left:
        return ('ok', right)
    if not right:
        return ('ok', left)
    for divisor in range(min(left, right), 0, -1):
        if left % divisor == 0 and right % divisor == 0:
            return ('ok', divisor)
    raise RuntimeError('positive integers have the common divisor one')


def gcd_mutant(a, b):
    """Semantic negative control: omitted sign normalization, including zero case."""
    if type(a) is not int or type(b) is not int:
        return ('reject', 'invalid-shape')
    while b:
        a, b = b, a % b
    return ('ok', a)


def integer_sqrt(n):
    """Floor square root by descending integer Newton steps, never floating point."""
    if type(n) is not int:
        return ('reject', 'invalid-shape')
    if n < 0:
        return ('reject', 'invalid-domain')
    if n < 2:
        return ('ok', n)
    guess = 1 << ((n.bit_length() + 1) // 2)
    while True:
        following = (guess + n // guess) // 2
        if following >= guess:
            return ('ok', guess)
        guess = following


def sqrt_reference(n):
    """Independent integer binary search, starting from the loose interval [0,n+1)."""
    if type(n) is not int:
        return ('reject', 'invalid-shape')
    if n < 0:
        return ('reject', 'invalid-domain')
    low, high = 0, n + 1
    while high - low > 1:
        middle = (low + high) // 2
        if middle * middle <= n:
            low = middle
        else:
            high = middle
    return ('ok', low)


def sqrt_mutant(n):
    """Semantic negative control: returns ceiling rather than floor on nonsquares."""
    result = integer_sqrt(n)
    if result[0] != 'ok':
        return result
    root = result[1]
    return ('ok', root + (1 if root * root < n else 0))
