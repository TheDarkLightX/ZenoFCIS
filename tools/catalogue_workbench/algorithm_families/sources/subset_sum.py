"""Subset sum by a dynamic program over reachable sums (Bellman-style dynamic
programming; Kleinberg and Tardos, Algorithm Design, 6.4), with sets of sums held
as integer bitsets, followed by a greedy reconstruction of the lexicographically
smallest index tuple.

(values, target): tuple of nonnegative ints and a nonnegative int.
Result: ('ok', indices) where indices is the lexicographically smallest strictly
increasing tuple of positions whose values sum to target (Python tuple order, in
which a proper prefix comes first); ('no-subset', None) if none exists.
Refusals: ('reject', 'invalid-input') for malformed arguments, then
('reject', 'negative-number') if target or some value is negative.
"""


def _refusal(values, target):
    if type(values) is not tuple or type(target) is not int or any(type(v) is not int for v in values):
        return ('reject', 'invalid-input')
    if target < 0 or any(v < 0 for v in values):
        return ('reject', 'negative-number')
    return None


def _reachable(values, target):
    """Bit s of sums[i] is set when some subset of values[i:] sums to s <= target."""
    mask = (1 << (target + 1)) - 1
    sums = [0] * (len(values) + 1)
    sums[len(values)] = 1
    for i in range(len(values) - 1, -1, -1):
        sums[i] = (sums[i + 1] | (sums[i + 1] << values[i])) & mask
    return sums


def subset_sum(values, target):
    refusal = _refusal(values, target)
    if refusal:
        return refusal
    sums = _reachable(values, target)
    if not sums[0] >> target & 1:
        return ('no-subset', None)
    chosen, remaining = [], target
    for i in range(len(values)):
        if remaining == 0:
            break  # stopping is smaller than any extension
        if values[i] <= remaining and sums[i + 1] >> (remaining - values[i]) & 1:
            chosen.append(i)  # taking i is feasible and smaller than any later choice
            remaining -= values[i]
    return ('ok', tuple(chosen))


# Deliberately wrong variants; check() must refute each on the finite domain.

def mutant_takes_without_lookahead(values, target):
    refusal = _refusal(values, target)
    if refusal:
        return refusal
    sums = _reachable(values, target)
    if not sums[0] >> target & 1:
        return ('no-subset', None)
    chosen, remaining = [], target
    for i in range(len(values)):
        if remaining == 0:
            break
        if values[i] <= remaining:  # no check that the rest can still be completed
            chosen.append(i)
            remaining -= values[i]
    return ('ok', tuple(chosen))


def mutant_continues_after_target(values, target):
    refusal = _refusal(values, target)
    if refusal:
        return refusal
    sums = _reachable(values, target)
    if not sums[0] >> target & 1:
        return ('no-subset', None)
    chosen, remaining = [], target
    for i in range(len(values)):  # keeps taking zero values after the target is met
        if values[i] <= remaining and sums[i + 1] >> (remaining - values[i]) & 1:
            chosen.append(i)
            remaining -= values[i]
    return ('ok', tuple(chosen))


def mutant_table_skips_last_value(values, target):
    refusal = _refusal(values, target)
    if refusal:
        return refusal
    mask = (1 << (target + 1)) - 1
    sums = [0] * (len(values) + 1)
    sums[len(values)] = 1
    if values:
        sums[len(values) - 1] = 1  # the last value is never added
    for i in range(len(values) - 2, -1, -1):
        sums[i] = (sums[i + 1] | (sums[i + 1] << values[i])) & mask
    if not sums[0] >> target & 1:
        return ('no-subset', None)
    chosen, remaining = [], target
    for i in range(len(values)):
        if remaining == 0:
            break
        if values[i] <= remaining and sums[i + 1] >> (remaining - values[i]) & 1:
            chosen.append(i)
            remaining -= values[i]
    return ('ok', tuple(chosen))
