"""Reference and finite domain for Gray-code subset generation.

The reference uses the reflection construction: the order for n elements is the
order for n-1 elements followed by its reverse with element n-1 added. It never
inspects bits.
"""


def reference(n):
    if type(n) is not int:
        return ('reject', 'invalid-input')
    if n < 0 or n > 12:
        return ('reject', 'out-of-range')
    order = [()]
    for element in range(n):
        order = order + [subset + (element,) for subset in reversed(order)]
    return ('ok', tuple(order))


def cases():
    """Every n in -2..13 and three malformed inputs."""
    for n in range(-2, 14):
        yield (n,)
    for bad in (True, '3', None):
        yield (bad,)
