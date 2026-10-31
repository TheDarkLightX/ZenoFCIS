"""Longest strictly increasing subsequence by patience sorting with binary search
(Schensted 1961; Fredman 1975). tails[j] is the smallest last value of an
increasing subsequence of length j+1 seen so far; the position where a value
lands is one less than the length of the longest increasing subsequence ending
at it.

values: tuple of int. Result: ('ok', (length, ending)) where ending[i] is the
length of the longest strictly increasing subsequence that ends at position i,
and length is the maximum of ending (0 for an empty tuple).
('reject', 'invalid-input') for malformed input.
"""


def _valid(values):
    return type(values) is tuple and all(type(value) is int for value in values)


def _first_not_less(tails, value, high):
    low = 0
    while low < high:
        middle = (low + high) // 2
        if tails[middle] < value:
            low = middle + 1
        else:
            high = middle
    return low


def increasing_subsequence(values):
    if not _valid(values):
        return ('reject', 'invalid-input')
    tails, ending = [], []
    for value in values:
        position = _first_not_less(tails, value, len(tails))
        if position == len(tails):
            tails.append(value)
        else:
            tails[position] = value
        ending.append(position + 1)
    return ('ok', (len(tails), tuple(ending)))


# Deliberately wrong variants; check() must refute each on the finite domain.

def mutant_non_strict(values):
    if not _valid(values):
        return ('reject', 'invalid-input')
    tails, ending = [], []
    for value in values:
        low, high = 0, len(tails)
        while low < high:
            middle = (low + high) // 2
            if tails[middle] <= value:  # equal values extend a subsequence
                low = middle + 1
            else:
                high = middle
        if low == len(tails):
            tails.append(value)
        else:
            tails[low] = value
        ending.append(low + 1)
    return ('ok', (len(tails), tuple(ending)))


def mutant_search_skips_last_tail(values):
    if not _valid(values):
        return ('reject', 'invalid-input')
    tails, ending = [], []
    for value in values:
        position = _first_not_less(tails, value, max(len(tails) - 1, 0))  # never lands after the last tail
        if position == len(tails):
            tails.append(value)
        else:
            tails[position] = value
        ending.append(position + 1)
    return ('ok', (len(tails), tuple(ending)))
