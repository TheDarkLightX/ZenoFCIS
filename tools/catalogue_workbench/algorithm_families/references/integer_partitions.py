"""Reference and finite domain for integer partitions.

The reference builds partitions recursively by choosing a first part and
partitioning the rest with parts no larger, then imposes the order with
sorted(..., reverse=True) instead of relying on generation order.
"""


def _all(n, cap):
    if n == 0:
        yield ()
        return
    for first in range(min(n, cap), 0, -1):
        for rest in _all(n - first, first):
            yield (first,) + rest


def reference(n):
    if type(n) is not int:
        return ('reject', 'invalid-input')
    if n < 0 or n > 30:
        return ('reject', 'out-of-range')
    return ('ok', tuple(sorted(set(_all(n, n)), reverse=True)))


def cases():
    """Every n in -2..31 and three malformed inputs."""
    for n in range(-2, 32):
        yield (n,)
    for bad in (True, '5', None):
        yield (bad,)
