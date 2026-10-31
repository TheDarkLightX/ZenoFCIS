"""Stable insertion sort of (key, payload) records by key (Knuth, The Art of
Computer Programming vol. 3, 5.2.1). Records with equal keys keep their input
order because an item never moves past an equal key.

records: tuple of (int key, int payload) pairs. Result: ('ok', records sorted by
key, equal keys in input order) or ('reject', 'invalid-input').
"""


def _valid(records):
    return type(records) is tuple and all(
        type(record) is tuple and len(record) == 2
        and type(record[0]) is int and type(record[1]) is int for record in records)


def insertion_sort(records):
    if not _valid(records):
        return ('reject', 'invalid-input')
    out = list(records)
    for i in range(1, len(out)):
        item = out[i]
        j = i - 1
        while j >= 0 and out[j][0] > item[0]:
            out[j + 1] = out[j]
            j -= 1
        out[j + 1] = item
    return ('ok', tuple(out))


# Deliberately wrong variants; check() must refute each on the finite domain.

def mutant_moves_past_equal_keys(records):
    if not _valid(records):
        return ('reject', 'invalid-input')
    out = list(records)
    for i in range(1, len(out)):
        item = out[i]
        j = i - 1
        while j >= 0 and out[j][0] >= item[0]:  # loses stability
            out[j + 1] = out[j]
            j -= 1
        out[j + 1] = item
    return ('ok', tuple(out))


def mutant_never_reaches_front(records):
    if not _valid(records):
        return ('reject', 'invalid-input')
    out = list(records)
    for i in range(1, len(out)):
        item = out[i]
        j = i - 1
        while j > 0 and out[j][0] > item[0]:  # position 0 is never vacated
            out[j + 1] = out[j]
            j -= 1
        out[j + 1] = item
    return ('ok', tuple(out))


def mutant_compares_whole_record(records):
    if not _valid(records):
        return ('reject', 'invalid-input')
    out = list(records)
    for i in range(1, len(out)):
        item = out[i]
        j = i - 1
        while j >= 0 and out[j] > item:  # payload breaks key ties
            out[j + 1] = out[j]
            j -= 1
        out[j + 1] = item
    return ('ok', tuple(out))
