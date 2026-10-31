"""Heapsort on a private list copy (Williams 1964; bottom-up heap construction
as in Floyd 1964). The input tuple is never modified.

values: tuple of int. Result: ('ok', the same multiset in nondecreasing order)
or ('reject', 'invalid-input').
"""


def _valid(values):
    return type(values) is tuple and all(type(value) is int for value in values)


def _sift_down(heap, root, end):
    """Restore max-heap order for the subtree at root inside heap[:end]."""
    while True:
        child = 2 * root + 1
        if child >= end:
            return
        if child + 1 < end and heap[child + 1] > heap[child]:
            child += 1
        if heap[root] >= heap[child]:
            return
        heap[root], heap[child] = heap[child], heap[root]
        root = child


def heapsort(values):
    if not _valid(values):
        return ('reject', 'invalid-input')
    heap = list(values)
    for root in range(len(heap) // 2 - 1, -1, -1):
        _sift_down(heap, root, len(heap))
    for end in range(len(heap) - 1, 0, -1):
        heap[0], heap[end] = heap[end], heap[0]
        _sift_down(heap, 0, end)
    return ('ok', tuple(heap))


# Deliberately wrong variants; check() must refute each on the finite domain.

def _sift_down_left_child_only(heap, root, end):
    while True:
        child = 2 * root + 1
        if child >= end:
            return
        if heap[root] >= heap[child]:  # the right child is never considered
            return
        heap[root], heap[child] = heap[child], heap[root]
        root = child


def mutant_left_child_only(values):
    if not _valid(values):
        return ('reject', 'invalid-input')
    heap = list(values)
    for root in range(len(heap) // 2 - 1, -1, -1):
        _sift_down_left_child_only(heap, root, len(heap))
    for end in range(len(heap) - 1, 0, -1):
        heap[0], heap[end] = heap[end], heap[0]
        _sift_down_left_child_only(heap, 0, end)
    return ('ok', tuple(heap))


def mutant_heapify_skips_last_parent(values):
    if not _valid(values):
        return ('reject', 'invalid-input')
    heap = list(values)
    for root in range(len(heap) // 2 - 2, -1, -1):  # starts one parent too late
        _sift_down(heap, root, len(heap))
    for end in range(len(heap) - 1, 0, -1):
        heap[0], heap[end] = heap[end], heap[0]
        _sift_down(heap, 0, end)
    return ('ok', tuple(heap))


def mutant_extraction_stops_early(values):
    if not _valid(values):
        return ('reject', 'invalid-input')
    heap = list(values)
    for root in range(len(heap) // 2 - 1, -1, -1):
        _sift_down(heap, root, len(heap))
    for end in range(len(heap) - 1, 1, -1):  # never extracts into position 1
        heap[0], heap[end] = heap[end], heap[0]
        _sift_down(heap, 0, end)
    return ('ok', tuple(heap))
