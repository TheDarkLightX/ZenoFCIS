"""k-th smallest value by quickselect (Hoare 1961, "Find") with a three-way
partition around the middle element of the active window (Dijkstra's Dutch
national flag). Deterministic: no random pivot.

(values, rank): tuple of int and a 0-based int rank. Result: ('ok', the value
at position rank of the nondecreasing arrangement of values).
Refusals: ('reject', 'invalid-input') for malformed arguments, then
('reject', 'rank-out-of-range') unless 0 <= rank < len(values).
"""


def _valid(values, rank):
    return type(values) is tuple and all(type(value) is int for value in values) and type(rank) is int


def _partition(items, low, high, pivot):
    """Rearrange items[low:high] into blocks < pivot, == pivot, > pivot and return
    (lt, gt): items[low:lt] < pivot, items[lt:gt] == pivot, items[gt:high] > pivot."""
    lt, index, gt = low, low, high
    while index < gt:
        if items[index] < pivot:
            items[lt], items[index] = items[index], items[lt]
            lt += 1
            index += 1
        elif items[index] > pivot:
            gt -= 1
            items[gt], items[index] = items[index], items[gt]
        else:
            index += 1
    return lt, gt


def quickselect(values, rank):
    if not _valid(values, rank):
        return ('reject', 'invalid-input')
    if not 0 <= rank < len(values):
        return ('reject', 'rank-out-of-range')
    items, low, high = list(values), 0, len(values)
    while True:
        # The pivot is taken from the window, so the equal block is never empty
        # and every round shrinks the window.
        lt, gt = _partition(items, low, high, items[(low + high) // 2])
        if rank < lt:
            high = lt
        elif rank >= gt:
            low = gt
        else:
            return ('ok', items[rank])


# Deliberately wrong variants; check() must refute each on the finite domain.

def mutant_greater_block_boundary(values, rank):
    if not _valid(values, rank):
        return ('reject', 'invalid-input')
    if not 0 <= rank < len(values):
        return ('reject', 'rank-out-of-range')
    items, low, high = list(values), 0, len(values)
    while True:
        lt, gt = _partition(items, low, high, items[(low + high) // 2])
        if rank < lt:
            high = lt
        elif rank > gt:  # rank == gt wrongly answered from the unsorted greater block
            low = gt
        else:
            return ('ok', items[rank])


def mutant_accepts_rank_equal_to_length(values, rank):
    if not _valid(values, rank):
        return ('reject', 'invalid-input')
    if not 0 <= rank <= len(values):  # off-by-one admission; selecting rank len(values) then raises
        return ('reject', 'rank-out-of-range')
    items, low, high = list(values), 0, len(values)
    while True:
        lt, gt = _partition(items, low, high, items[(low + high) // 2])
        if rank < lt:
            high = lt
        elif rank >= gt:
            low = gt
        else:
            return ('ok', items[rank])


def mutant_clamps_rank_equal_to_length(values, rank):
    if not _valid(values, rank):
        return ('reject', 'invalid-input')
    if not values or not 0 <= rank <= len(values):  # off-by-one admission for a nonempty tuple
        return ('reject', 'rank-out-of-range')
    rank = min(rank, len(values) - 1)  # the admitted rank len(values) is answered as the last position
    items, low, high = list(values), 0, len(values)
    while True:
        lt, gt = _partition(items, low, high, items[(low + high) // 2])
        if rank < lt:
            high = lt
        elif rank >= gt:
            low = gt
        else:
            return ('ok', items[rank])


def _partition_without_greater_block(items, low, high, pivot):
    lt, index = low, low
    while index < high:  # values above the pivot stay mixed with equal ones
        if items[index] < pivot:
            items[lt], items[index] = items[index], items[lt]
            lt += 1
        index += 1
    return lt, high


def mutant_two_way_partition(values, rank):
    if not _valid(values, rank):
        return ('reject', 'invalid-input')
    if not 0 <= rank < len(values):
        return ('reject', 'rank-out-of-range')
    items, low, high = list(values), 0, len(values)
    while True:
        lt, gt = _partition_without_greater_block(items, low, high, items[(low + high) // 2])
        if rank < lt:
            high = lt
        elif rank >= gt:
            low = gt
        else:
            return ('ok', items[rank])
