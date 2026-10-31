"""Suffix array by prefix doubling (Manber and Myers 1993; the doubling idea of
Karp, Miller and Rosenberg 1972): after the round with length L, suffixes are
ranked by their first 2L characters, ranks being refined from pairs of ranks of
length-L prefixes; the end of the string ranks below every character.

text: str. Result: ('ok', order) with order the start positions of all suffixes
of text in increasing lexicographic order (a proper prefix comes first).
('reject', 'invalid-input') when text is not a str.
"""


def _rank_round(order, rank, length, beyond_end):
    n = len(rank)

    def key(i):
        return (rank[i], rank[i + length] if i + length < n else beyond_end)

    order.sort(key=key)
    refined = [0] * n
    for previous, current in zip(order, order[1:]):
        refined[current] = refined[previous] + (key(previous) != key(current))
    return refined


def suffix_array(text):
    if type(text) is not str:
        return ('reject', 'invalid-input')
    n = len(text)
    order, rank, length = list(range(n)), [ord(ch) for ch in text], 1
    while n:
        rank = _rank_round(order, rank, length, -1)
        if rank[order[-1]] == n - 1:  # all ranks distinct: fully sorted
            break
        length *= 2
    return ('ok', tuple(order))


# Deliberately wrong variants; check() must refute each on the finite domain.

def mutant_end_ranks_last(text):
    if type(text) is not str:
        return ('reject', 'invalid-input')
    n = len(text)
    order, rank, length = list(range(n)), [ord(ch) for ch in text], 1
    while n:
        rank = _rank_round(order, rank, length, 1 << 21)  # the end of the string sorts after every character
        if rank[order[-1]] == n - 1:
            break
        length *= 2
    return ('ok', tuple(order))


def mutant_stops_after_two_rounds(text):
    if type(text) is not str:
        return ('reject', 'invalid-input')
    n = len(text)
    order, rank, length = list(range(n)), [ord(ch) for ch in text], 1
    for _ in range(2 if n else 0):  # stops before ranks are necessarily distinct
        rank = _rank_round(order, rank, length, -1)
        length *= 2
    return ('ok', tuple(order))
