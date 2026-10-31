"""Immutable exact-integer search proposals; no runtime authority."""


def _error(values, key):
    # Exact built-in types exclude mutable input, bool, and overloaded comparisons.
    if type(values) is not tuple or type(key) is not int:
        return 'invalid-shape'
    if any(type(value) is not int for value in values):
        return 'invalid-shape'
    if any(values[i] > values[i + 1] for i in range(len(values) - 1)):
        return 'not-sorted'
    return None


def _bound(values, key, upper):
    lo, hi = 0, len(values)
    while lo < hi:
        mid = lo + (hi - lo) // 2
        if values[mid] < key or (upper and values[mid] == key):
            lo = mid + 1
        else:
            hi = mid
    return lo


def lower_bound(values, key):
    error = _error(values, key)
    return ('reject', error) if error else ('ok', _bound(values, key, False))


def upper_bound(values, key):
    error = _error(values, key)
    return ('reject', error) if error else ('ok', _bound(values, key, True))


def equal_range(values, key):
    error = _error(values, key)
    if error:
        return ('reject', error)
    lower = _bound(values, key, False)
    upper = _bound(values, key, True)
    return ('ok', lower, upper, upper - lower, lower < upper)


def wrong_upper_comparison(values, key):
    """Deliberately wrong: computes lower bound twice."""
    error = _error(values, key)
    if error:
        return ('reject', error)
    lower = _bound(values, key, False)
    return ('ok', lower, lower, 0, False)


def wrong_upper_update(values, key):
    """Deliberately wrong: skips a possible boundary by using hi=mid-1."""
    error = _error(values, key)
    if error:
        return ('reject', error)
    lo, hi = 0, len(values)
    while lo < hi:
        mid = lo + (hi - lo) // 2
        if values[mid] <= key:
            lo = mid + 1
        else:
            hi = mid - 1
    lower = _bound(values, key, False)
    return ('ok', lower, lo, lo - lower, lower < lo)
