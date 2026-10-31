"""Shortest common superstring by dynamic programming over orders. Repeated
strings and strings contained in another are dropped, since a superstring of
the rest contains them. In a shortest superstring of the remaining strings
their first occurrences start, and end, in a strict order, consecutive ones
overlap by the largest possible amount, and there is no gap; so it is the
maximum-overlap merge of some order. For each set of strings and last string,
the dynamic programme keeps the shortest merge, lexicographically smallest on
equal length; equal-length prefixes followed by the same suffix compare as the
prefixes do, so this choice is safe (Gallant, Maier and Storer; Gusfield,
Algorithms on Strings, Trees and Sequences; Held and Karp).

strings: a tuple of str. Result: ('ok', text) with text the lexicographically
smallest (Python string order) among the shortest strings containing every
input string as a contiguous substring; () and ('',) give ''.
('reject', 'invalid-input') for malformed input.
"""


def _overlap(left, right):
    """Longest suffix of left that is a prefix of right, shorter than both."""
    for size in range(min(len(left), len(right)) - 1, 0, -1):
        if left[len(left) - size:] == right[:size]:
            return size
    return 0


def _reduce(strings):
    distinct = sorted(set(strings))
    return [s for s in distinct if not any(s != t and s in t for t in distinct)]


def _merge(kept, prefer):
    if not kept:
        return ''
    count = len(kept)
    overlap = [[_overlap(a, b) for b in kept] for a in kept]
    best = {(1 << i, i): s for i, s in enumerate(kept)}
    for mask in range(1, 1 << count):
        for last in range(count):
            current = best.get((mask, last))
            if current is None:
                continue
            for following in range(count):
                if mask >> following & 1:
                    continue
                candidate = current + kept[following][overlap[last][following]:]
                key = (mask | 1 << following, following)
                if key not in best or prefer(candidate, best[key]):
                    best[key] = candidate
    full = [best[((1 << count) - 1, last)] for last in range(count)]
    winner = full[0]
    for text in full[1:]:
        if prefer(text, winner):
            winner = text
    return winner


def _shorter_or_smaller(candidate, incumbent):
    return (len(candidate), candidate) < (len(incumbent), incumbent)


def _valid(strings):
    return type(strings) is tuple and all(type(s) is str for s in strings)


def shortest_common_superstring(strings):
    if not _valid(strings):
        return ('reject', 'invalid-input')
    return ('ok', _merge(_reduce(strings), _shorter_or_smaller))


# Deliberately wrong variants; check() must refute each on the finite domain.

def mutant_keeps_contained_strings(strings):
    if not _valid(strings):
        return ('reject', 'invalid-input')
    return ('ok', _merge(sorted(set(strings)), _shorter_or_smaller))  # no containment pass


def mutant_greedy_largest_overlap(strings):
    if not _valid(strings):
        return ('reject', 'invalid-input')
    pool = _reduce(strings)
    while len(pool) > 1:  # merges the pair with the largest overlap first: a heuristic, not exact
        size, i, j = max((_overlap(a, b), -i, -j) for i, a in enumerate(pool)
                         for j, b in enumerate(pool) if i != j)
        merged = pool[-i] + pool[-j][size:]
        pool = _reduce([s for k, s in enumerate(pool) if k not in (-i, -j)] + [merged])
    return ('ok', pool[0] if pool else '')


def mutant_first_shortest_kept(strings):
    if not _valid(strings):
        return ('reject', 'invalid-input')
    return ('ok', _merge(_reduce(strings), lambda candidate, incumbent: len(candidate) < len(incumbent)))
