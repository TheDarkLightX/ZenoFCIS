"""Lexicographic successor of an arrangement of a multiset (Knuth vol. 4A,
7.2.1.2, Algorithm L; the method is attributed to Narayana Pandita).

values: tuple of int, repetitions allowed. Result: ('ok', t) with t the
smallest arrangement of the same multiset that is lexicographically greater than
values; ('last', None) when values is already the greatest arrangement
(nonincreasing, which includes lengths 0 and 1). ('reject', 'invalid-input') for
malformed input.
"""


def _valid(values):
    return type(values) is tuple and all(type(value) is int for value in values)


def next_permutation(values):
    if not _valid(values):
        return ('reject', 'invalid-input')
    items = list(values)
    i = len(items) - 2
    while i >= 0 and items[i] >= items[i + 1]:
        i -= 1
    if i < 0:
        return ('last', None)
    j = len(items) - 1
    while items[j] <= items[i]:
        j -= 1
    items[i], items[j] = items[j], items[i]
    items[i + 1:] = reversed(items[i + 1:])
    return ('ok', tuple(items))


# Deliberately wrong variants; check() must refute each on the finite domain.

def mutant_pivot_stops_at_equal(values):
    if not _valid(values):
        return ('reject', 'invalid-input')
    items = list(values)
    i = len(items) - 2
    while i >= 0 and items[i] > items[i + 1]:  # equal neighbours wrongly end the scan
        i -= 1
    if i < 0:
        return ('last', None)
    j = len(items) - 1
    while j > i and items[j] <= items[i]:
        j -= 1
    items[i], items[j] = items[j], items[i]
    items[i + 1:] = reversed(items[i + 1:])
    return ('ok', tuple(items))


def mutant_suffix_not_reversed(values):
    if not _valid(values):
        return ('reject', 'invalid-input')
    items = list(values)
    i = len(items) - 2
    while i >= 0 and items[i] >= items[i + 1]:
        i -= 1
    if i < 0:
        return ('last', None)
    j = len(items) - 1
    while items[j] <= items[i]:
        j -= 1
    items[i], items[j] = items[j], items[i]  # the suffix stays in decreasing order
    return ('ok', tuple(items))


def mutant_wraps_to_first(values):
    if not _valid(values):
        return ('reject', 'invalid-input')
    items = list(values)
    i = len(items) - 2
    while i >= 0 and items[i] >= items[i + 1]:
        i -= 1
    if i < 0:
        return ('ok', tuple(reversed(items)))  # cycles around instead of reporting the end
    j = len(items) - 1
    while items[j] <= items[i]:
        j -= 1
    items[i], items[j] = items[j], items[i]
    items[i + 1:] = reversed(items[i + 1:])
    return ('ok', tuple(items))
