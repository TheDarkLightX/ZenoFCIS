"""Longest common substring by the quadratic dynamic program over common suffix
lengths (Gusfield, Algorithms on Strings, Trees, and Sequences, 1997):
cell (i, j) holds the length of the longest common suffix of first[:i] and
second[:j].

(first, second): two str values. Result: ('ok', (length, i, j)) where length is
the greatest L with first[i:i+L] == second[j:j+L] and (i, j) is the smallest
such pair of starts in lexicographic order; (0, 0, 0) when no character is
shared. ('reject', 'invalid-input') when either argument is not a str.
"""


def longest_common_substring(first, second):
    if type(first) is not str or type(second) is not str:
        return ('reject', 'invalid-input')
    best = (0, 0, 0)
    previous = [0] * (len(second) + 1)
    for i in range(1, len(first) + 1):
        current = [0] * (len(second) + 1)
        for j in range(1, len(second) + 1):
            if first[i - 1] == second[j - 1]:
                current[j] = previous[j - 1] + 1
                if current[j] > best[0]:  # row-major order meets the smallest starts first
                    best = (current[j], i - current[j], j - current[j])
        previous = current
    return ('ok', best)


# Deliberately wrong variants; check() must refute each on the finite domain.

def mutant_keeps_last_occurrence(first, second):
    if type(first) is not str or type(second) is not str:
        return ('reject', 'invalid-input')
    best = (0, 0, 0)
    previous = [0] * (len(second) + 1)
    for i in range(1, len(first) + 1):
        current = [0] * (len(second) + 1)
        for j in range(1, len(second) + 1):
            if first[i - 1] == second[j - 1]:
                current[j] = previous[j - 1] + 1
                if current[j] >= best[0]:  # a later equal-length match replaces the first
                    best = (current[j], i - current[j], j - current[j])
        previous = current
    return ('ok', best)


def mutant_subsequence_recurrence(first, second):
    if type(first) is not str or type(second) is not str:
        return ('reject', 'invalid-input')
    best = (0, 0, 0)
    previous = [0] * (len(second) + 1)
    for i in range(1, len(first) + 1):
        current = [0] * (len(second) + 1)
        for j in range(1, len(second) + 1):
            if first[i - 1] == second[j - 1]:
                current[j] = previous[j - 1] + 1
                if current[j] > best[0]:
                    best = (current[j], i - current[j], j - current[j])
            else:
                current[j] = max(previous[j], current[j - 1])  # carries lengths across mismatches
        previous = current
    return ('ok', best)
