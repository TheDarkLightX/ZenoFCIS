"""Four original sequence recipes, with deliberately different finite oracles."""
from itertools import combinations_with_replacement, permutations, product
from common import integer_tuple, ok, reject


def lower_bound(values, key):
    if not integer_tuple(values) or type(key) is not int:
        return reject('invalid-shape')
    if any(values[i] > values[i + 1] for i in range(len(values) - 1)):
        return reject('not-sorted')
    lo, hi = 0, len(values)
    while lo < hi:
        mid = lo + (hi - lo) // 2
        if values[mid] < key:
            lo = mid + 1
        else:
            hi = mid
    return ok(lo)


def lower_bound_oracle(values, key):
    if not integer_tuple(values) or type(key) is not int:
        return reject('invalid-shape')
    if tuple(sorted(values)) != values:
        return reject('not-sorted')
    return ok(sum(1 for value in values if value < key))


def lower_bound_mutant(values, key):
    result = lower_bound(values, key)
    if result[0] != 'ok':
        return result
    # Wrong upper-bound policy skips every value equal to key.
    return ok(sum(1 for value in values if value <= key))


def lower_bound_cases():
    for n in range(7):
        for values in combinations_with_replacement((-1, 0, 1), n):
            for key in (-2, -1, 0, 1, 2):
                yield (values, key)


def _records_error(records):
    if type(records) is not tuple:
        return 'invalid-shape'
    if any(type(r) is not tuple or len(r) != 2 or
           not all(type(x) is int for x in r) for r in records):
        return 'invalid-shape'
    return None


def stable_merge_sort(records):
    error = _records_error(records)
    if error:
        return reject(error)
    # Local work lists never escape; returned records retain immutable values only.
    def sort(part):
        if len(part) < 2:
            return part
        middle = len(part) // 2
        left, right = sort(part[:middle]), sort(part[middle:])
        out, i, j = [], 0, 0
        while i < len(left) and j < len(right):
            if left[i][0] <= right[j][0]:  # equality takes left, preserving origin order
                out.append(left[i]); i += 1
            else:
                out.append(right[j]); j += 1
        return tuple(out) + left[i:] + right[j:]
    return ok(sort(records))


def stable_merge_sort_oracle(records):
    error = _records_error(records)
    if error:
        return reject(error)
    # Define the unique acceptable origin permutation, rather than merging again.
    for order in permutations(range(len(records))):
        tags = tuple((records[i][0], i) for i in order)
        if all(tags[i] < tags[i + 1] for i in range(len(tags) - 1)):
            return ok(tuple(records[i] for i in order))
    raise RuntimeError('a finite total order must have a sorted permutation')


def stable_merge_sort_mutant(records):
    error = _records_error(records)
    if error:
        return reject(error)
    return ok(tuple(records[i] for i in sorted(range(len(records)),
                                               key=lambda i: (records[i][0], -i))))


def stable_merge_sort_cases():
    for n in range(6):
        for keys in product((-1, 0, 1), repeat=n):
            yield (tuple((key, i) for i, key in enumerate(keys)),)


def prefix_range_sum(values, lo, hi):
    if not integer_tuple(values) or type(lo) is not int or type(hi) is not int:
        return reject('invalid-shape')
    if not 0 <= lo <= hi <= len(values):
        return reject('invalid-range')
    prefix = [0]
    for value in values:
        prefix.append(prefix[-1] + value)
    return ok(prefix[hi] - prefix[lo])


def prefix_range_sum_oracle(values, lo, hi):
    if not integer_tuple(values) or type(lo) is not int or type(hi) is not int:
        return reject('invalid-shape')
    if not 0 <= lo <= hi <= len(values):
        return reject('invalid-range')
    return ok(sum(values[lo:hi]))


def prefix_range_sum_mutant(values, lo, hi):
    result = prefix_range_sum(values, lo, hi)
    if result[0] != 'ok':
        return result
    return ok(sum(values[lo:hi + 1]))  # wrong inclusive endpoint


def prefix_range_sum_cases():
    for n in range(6):
        for values in product((-1, 0, 1), repeat=n):
            for lo in range(n + 1):
                for hi in range(lo, n + 1):
                    yield (values, lo, hi)


def maximum_subarray(values):
    if not integer_tuple(values):
        return reject('invalid-shape')
    best, ending = 0, 0
    for value in values:
        ending = max(0, ending + value)
        best = max(best, ending)
    return ok(best)


def maximum_subarray_oracle(values):
    if not integer_tuple(values):
        return reject('invalid-shape')
    return ok(max(sum(values[lo:hi]) for lo in range(len(values) + 1)
                  for hi in range(lo, len(values) + 1)))


def maximum_subarray_mutant(values):
    if not integer_tuple(values):
        return reject('invalid-shape')
    return ok(sum(x for x in values if x > 0))  # forgets contiguity


def maximum_subarray_cases():
    for n in range(7):
        for values in product((-2, -1, 0, 1, 2), repeat=n):
            yield (values,)


FAMILIES = {
    'lower-bound': dict(candidate=lower_bound, oracle=lower_bound_oracle,
        cases=lower_bound_cases, expected_count=5 * sum((n + 2) * (n + 1) // 2 for n in range(7)),
        negative_cases=(((0,), 0),), mutant=lower_bound_mutant,
        additional_cases=(((0, 0, 0), 0), ((-10**100, 10**100), 1))),
    'stable-merge-sort': dict(candidate=stable_merge_sort, oracle=stable_merge_sort_oracle,
        cases=stable_merge_sort_cases, expected_count=sum(3**n for n in range(6)),
        negative_cases=((((0, 7), (0, 8)),),), mutant=stable_merge_sort_mutant,
        additional_cases=((((10**100, -9), (-10**100, 8), (10**100, -9)),),)),
    'prefix-range-sum': dict(candidate=prefix_range_sum, oracle=prefix_range_sum_oracle,
        cases=prefix_range_sum_cases, expected_count=sum(3**n * (n + 1) * (n + 2) // 2 for n in range(6)),
        negative_cases=(((1, 2), 0, 1),), mutant=prefix_range_sum_mutant,
        additional_cases=(((10**100, -10**100, 2), 0, 3),)),
    'maximum-subarray': dict(candidate=maximum_subarray, oracle=maximum_subarray_oracle,
        cases=maximum_subarray_cases, expected_count=sum(5**n for n in range(7)),
        negative_cases=(((1, -2, 1),),), mutant=maximum_subarray_mutant,
        additional_cases=(((-9, -1),), ((10**100, -1, 10**100),))),
}

# Boundary fixtures are separate from valid-domain wrong-algorithm controls.
FAMILIES['lower-bound']['invalid_cases'] = (
    (([], 0), ('reject','invalid-shape')),
    (((True,), 0), ('reject','invalid-shape')),
    (((1, 0), 0), ('reject','not-sorted')),
    (((0,), True), ('reject','invalid-shape')),
)
FAMILIES['stable-merge-sort']['invalid_cases'] = (
    (([],), ('reject','invalid-shape')),
    ((((0, True),),), ('reject','invalid-shape')),
    ((((0,),),), ('reject','invalid-shape')),
)
FAMILIES['prefix-range-sum']['invalid_cases'] = (
    (((1,), 1, 0), ('reject','invalid-range')),
    (((1,), -1, 0), ('reject','invalid-range')),
    (((1,), 0, 2), ('reject','invalid-range')),
    (((1,), False, 1), ('reject','invalid-shape')),
)
FAMILIES['maximum-subarray']['invalid_cases'] = (
    (([],), ('reject','invalid-shape')),
    (((1.0,),), ('reject','invalid-shape')),
    (((False,),), ('reject','invalid-shape')),
)
