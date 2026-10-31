"""Tuple-semantic dynamic programs with independent finite reference searches.

All invocation inputs are transitively immutable tuples of exact integers (bool
is not an integer here). Shape/type errors reject as ``invalid-shape``;
well-shaped knapsack inputs outside weight >= 1, value >= 0, capacity >= 0
reject as ``invalid-domain``. Integers have no artificial machine bound.

Scratch rows, sets, and lists have exclusive invocation-local ownership; none
escape, are cached, or survive a return, including rejection. Results contain
only an immutable tag and integer/string. There is no I/O or retained mutation.
The exhaustive domains below establish finite evidence, not universal proofs.
"""

from itertools import product

from common import integer_tuple, ok, reject


def _sequences_valid(a, b):
    return integer_tuple(a) and integer_tuple(b)


def lcs(a, b):
    """LCS length: row DP, O((len(a)+1)*(len(b)+1)) time and O(len(b)+1) space."""
    if not _sequences_valid(a, b):
        return reject('invalid-shape')
    row = [0] * (len(b) + 1)
    for x in a:
        diagonal = 0
        for j, y in enumerate(b, 1):
            previous = row[j]
            row[j] = diagonal + 1 if x == y else max(row[j], row[j - 1])
            diagonal = previous
    return ok(row[-1])


def lcs_oracle(a, b):
    """Enumerate every subsequence of each input, then intersect the sets."""
    if not _sequences_valid(a, b):
        return reject('invalid-shape')

    def subsequences(seq):
        return {tuple(seq[i] for i in range(len(seq)) if mask & (1 << i))
                for mask in range(1 << len(seq))}

    return ok(max(map(len, subsequences(a) & subsequences(b))))


def edit_distance(a, b):
    """Unit-cost Levenshtein distance, O((n+1)*(m+1)) time and O(m+1) row space."""
    if not _sequences_valid(a, b):
        return reject('invalid-shape')
    row = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        diagonal = row[0]
        row[0] = i
        for j, y in enumerate(b, 1):
            previous = row[j]
            row[j] = min(previous + 1, row[j - 1] + 1,
                         diagonal + (x != y))
            diagonal = previous
    return ok(row[-1])


def edit_distance_oracle(a, b):
    """Exhaust every monotone alignment, without memoization or DP rows.

    Each path consists of deletion, insertion, or paired-symbol alignment.
    Its cost is the number of gaps and unequal pairs. An alignment directly
    gives an edit script; conversely a minimum Levenshtein script can be put
    in this monotone alignment form. Thus minimum path cost is the distance.
    This deliberately exponential oracle is intended for the finite domain.
    """
    if not _sequences_valid(a, b):
        return reject('invalid-shape')
    best = len(a) + len(b)

    def visit(i, j, cost):
        nonlocal best
        if i == len(a) and j == len(b):
            best = min(best, cost)
            return
        if i < len(a):
            visit(i + 1, j, cost + 1)
        if j < len(b):
            visit(i, j + 1, cost + 1)
        if i < len(a) and j < len(b):
            visit(i + 1, j + 1, cost + (a[i] != b[j]))

    visit(0, 0, 0)
    return ok(best)


def _knapsack_error(items, capacity):
    if type(items) is not tuple or type(capacity) is not int:
        return 'invalid-shape'
    if any(type(item) is not tuple or len(item) != 2
           or not integer_tuple(item) for item in items):
        return 'invalid-shape'
    if capacity < 0 or any(weight < 1 or value < 0
                           for weight, value in items):
        return 'invalid-domain'
    return None


def knapsack(items, capacity):
    """0/1 maximum value: descending scan; O((n+1)*(C+1)) time, O(C+1) space.

    Complexity is pseudo-polynomial in capacity, not in its bit length.
    Descending order prevents reusing the current item, including duplicates.
    """
    error = _knapsack_error(items, capacity)
    if error is not None:
        return reject(error)
    row = [0] * (capacity + 1)
    for weight, value in items:
        for c in range(capacity, weight - 1, -1):
            row[c] = max(row[c], row[c - weight] + value)
    return ok(row[-1])


def knapsack_oracle(items, capacity):
    """Enumerate all indexed subsets; duplicate items remain distinct."""
    error = _knapsack_error(items, capacity)
    if error is not None:
        return reject(error)
    best = 0
    for mask in range(1 << len(items)):
        weight = value = 0
        for i, (w, v) in enumerate(items):
            if mask & (1 << i):
                weight += w
                value += v
        if weight <= capacity:
            best = max(best, value)
    return ok(best)


def lcs_mutant(a, b):
    """Incorrectly computes longest common contiguous substring."""
    if not _sequences_valid(a, b):
        return reject('invalid-shape')
    best = 0
    for i in range(len(a)):
        for j in range(len(b)):
            k = 0
            while i + k < len(a) and j + k < len(b) and a[i + k] == b[j + k]:
                k += 1
            best = max(best, k)
    return ok(best)


def edit_distance_mutant(a, b):
    """Incorrectly charges two for substitution rather than one."""
    if not _sequences_valid(a, b):
        return reject('invalid-shape')
    row = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        diagonal = row[0]
        row[0] = i
        for j, y in enumerate(b, 1):
            previous = row[j]
            row[j] = min(previous + 1, row[j - 1] + 1,
                         diagonal + 2 * (x != y))
            diagonal = previous
    return ok(row[-1])


def knapsack_mutant(items, capacity):
    """Incorrect forward scan allows unbounded reuse of each item."""
    error = _knapsack_error(items, capacity)
    if error is not None:
        return reject(error)
    row = [0] * (capacity + 1)
    for weight, value in items:
        for c in range(weight, capacity + 1):
            row[c] = max(row[c], row[c - weight] + value)
    return ok(row[-1])


def _binary_words(max_length):
    for size in range(max_length + 1):
        yield from product((0, 1), repeat=size)


def lcs_cases():
    for a in _binary_words(4):
        for b in _binary_words(4):
            yield (a, b)


def edit_distance_cases():
    for a in _binary_words(3):
        for b in _binary_words(3):
            yield (a, b)


def knapsack_cases():
    choices = tuple(product((1, 2), (0, 1, 2)))
    for size in range(5):
        for items in product(choices, repeat=size):
            for capacity in range(6):
                yield (items, capacity)


_SEQUENCE_NEGATIVES = (([], ()), ((), []), ((True,), ()),
                       ((), (1.0,)), (((),), ()), (None, ()))

FAMILIES = {
    'lcs-length': {
        'candidate': lcs,
        'oracle': lcs_oracle,
        'cases': lcs_cases,
        # (sum(2**i for i in range(5)))**2 = 31**2.
        'expected_count': 961,
        'negative_cases': (((0, 1, 0), (0, 0)),),
        'invalid_cases': tuple((args, reject('invalid-shape'))
                               for args in _SEQUENCE_NEGATIVES),
        'mutant': lcs_mutant,
        'additional_cases': (((0, 1, 0), (0, 0)),
                             ((-(2**100), 2**120), (2**120,)),
                             ((7, 7, 7), (7, 7))),
    },
    'edit-distance': {
        'candidate': edit_distance,
        'oracle': edit_distance_oracle,
        'cases': edit_distance_cases,
        # (sum(2**i for i in range(4)))**2 = 15**2.
        'expected_count': 225,
        'negative_cases': (((0,), (1,)),),
        'invalid_cases': tuple((args, reject('invalid-shape'))
                               for args in _SEQUENCE_NEGATIVES),
        'mutant': edit_distance_mutant,
        'additional_cases': (((0,), (1,)),
                             ((-(2**100),), (2**120,)),
                             ((7, 7), (7,))),
    },
    'zero-one-knapsack': {
        'candidate': knapsack,
        'oracle': knapsack_oracle,
        'cases': knapsack_cases,
        # Six capacities times sum(6**i for i in range(5)).
        'expected_count': 9330,
        'negative_cases': ((((1, 1),), 2),),
        'invalid_cases': (
            (([], 0), reject('invalid-shape')),
            ((((1, True),), 1), reject('invalid-shape')),
            ((((1,),), 1), reject('invalid-shape')),
            ((((1, 2, 3),), 1), reject('invalid-shape')),
            ((([1, 2],), 1), reject('invalid-shape')),
            ((((1.0, 2),), 1), reject('invalid-shape')),
            (((), True), reject('invalid-shape')),
            (((), -1), reject('invalid-domain')),
            ((((0, 1),), 1), reject('invalid-domain')),
            ((((-1, 1),), 1), reject('invalid-domain')),
            ((((1, -1),), 1), reject('invalid-domain')),
        ),
        'mutant': knapsack_mutant,
        'additional_cases': ((((1, 1),), 2),
                             (((1, 2**120), (1, 2**120)), 1),
                             (((2**100, 2**120), (1, 0)), 2),
                             (((1, 2), (2, 2), (1, 0)), 2)),
    },
}
