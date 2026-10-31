"""All subsets of {0, ..., n-1} in binary reflected Gray code order (Gray 1953;
Knuth vol. 4A, 7.2.1.1). Start from the empty set; at step k toggle element t,
where 2**t is the lowest set bit of k, so consecutive subsets differ in exactly
one element.

n: int with 0 <= n <= 12. Result: ('ok', t) with t the 2**n subsets, each a
sorted tuple, in Gray code order. ('reject', 'invalid-input') for a non-int;
('reject', 'out-of-range') for n < 0 or n > 12.
"""

LIMIT = 12


def _refusal(n):
    if type(n) is not int:
        return ('reject', 'invalid-input')
    if not 0 <= n <= LIMIT:
        return ('reject', 'out-of-range')
    return None


def _members(mask, n):
    return tuple(element for element in range(n) if mask >> element & 1)


def gray_subsets(n):
    refusal = _refusal(n)
    if refusal:
        return refusal
    mask, subsets = 0, [()]
    for step in range(1, 1 << n):
        mask ^= step & -step
        subsets.append(_members(mask, n))
    return ('ok', tuple(subsets))


# Deliberately wrong variants; check() must refute each on the finite domain.

def mutant_toggles_highest_bit(n):
    refusal = _refusal(n)
    if refusal:
        return refusal
    mask, subsets = 0, [()]
    for step in range(1, 1 << n):
        mask ^= 1 << (step.bit_length() - 1)  # highest instead of lowest set bit
        subsets.append(_members(mask, n))
    return ('ok', tuple(subsets))


def mutant_binary_counting_order(n):
    refusal = _refusal(n)
    if refusal:
        return refusal
    return ('ok', tuple(_members(mask, n) for mask in range(1 << n)))
