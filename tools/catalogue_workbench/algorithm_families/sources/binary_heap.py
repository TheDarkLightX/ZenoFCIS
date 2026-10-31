"""Priority queue on an array-based binary min-heap (Williams 1964; CLRS ch. 6).
Entries are ordered by (priority, push number), so equal priorities leave in
first-in, first-out order.

operations: tuple of ('push', priority) and ('pop',). Result: ('ok', t) with one
observation per operation: ('pushed', size after the push), ('popped', priority,
push number) or ('empty',). Push numbers count push operations from 0.
('reject', 'invalid-operation') if any operation is malformed; this is checked
before any operation runs.
"""


def _valid(operations):
    if type(operations) is not tuple:
        return False
    for operation in operations:
        if type(operation) is not tuple:
            return False
        if not (operation == ('pop',) or (len(operation) == 2 and operation[0] == 'push'
                                          and type(operation[1]) is int)):
            return False
    return True


def _sift_up(heap, index):
    while index > 0:
        parent = (index - 1) // 2
        if heap[parent] <= heap[index]:
            return
        heap[parent], heap[index] = heap[index], heap[parent]
        index = parent


def _sift_down(heap, index):
    size = len(heap)
    while True:
        child = 2 * index + 1
        if child >= size:
            return
        if child + 1 < size and heap[child + 1] < heap[child]:
            child += 1
        if heap[index] <= heap[child]:
            return
        heap[index], heap[child] = heap[child], heap[index]
        index = child


def _run(operations, sift_up, sift_down):
    heap, observations, pushes = [], [], 0
    for operation in operations:
        if operation[0] == 'push':
            heap.append((operation[1], pushes))
            pushes += 1
            sift_up(heap, len(heap) - 1)
            observations.append(('pushed', len(heap)))
        elif not heap:
            observations.append(('empty',))
        else:
            top = heap[0]
            last = heap.pop()
            if heap:
                heap[0] = last
                sift_down(heap, 0)
            observations.append(('popped',) + top)
    return ('ok', tuple(observations))


def priority_queue(operations):
    if not _valid(operations):
        return ('reject', 'invalid-operation')
    return _run(operations, _sift_up, _sift_down)


# Deliberately wrong variants; check() must refute each on the finite domain.

def _sift_down_left_child_only(heap, index):
    size = len(heap)
    while True:
        child = 2 * index + 1
        if child >= size or heap[index] <= heap[child]:  # right child ignored
            return
        heap[index], heap[child] = heap[child], heap[index]
        index = child


def mutant_ignores_right_child(operations):
    if not _valid(operations):
        return ('reject', 'invalid-operation')
    return _run(operations, _sift_up, _sift_down_left_child_only)


def _sift_up_priority_only(heap, index):
    while index > 0:
        parent = (index - 1) // 2
        if heap[parent][0] <= heap[index][0]:
            return
        heap[parent], heap[index] = heap[index], heap[parent]
        index = parent


def _sift_down_priority_only(heap, index):
    size = len(heap)
    while True:
        child = 2 * index + 1
        if child >= size:
            return
        if child + 1 < size and heap[child + 1][0] < heap[child][0]:
            child += 1
        if heap[index][0] <= heap[child][0]:
            return
        heap[index], heap[child] = heap[child], heap[index]
        index = child


def mutant_ties_ignore_push_order(operations):
    if not _valid(operations):
        return ('reject', 'invalid-operation')
    return _run(operations, _sift_up_priority_only, _sift_down_priority_only)


def mutant_pop_on_empty_fails(operations):
    if not _valid(operations):
        return ('reject', 'invalid-operation')
    heap, observations, pushes = [], [], 0
    for operation in operations:
        if operation[0] == 'push':
            heap.append((operation[1], pushes))
            pushes += 1
            _sift_up(heap, len(heap) - 1)
            observations.append(('pushed', len(heap)))
        else:  # no empty-queue case, so popping an empty queue raises
            top = heap[0]
            last = heap.pop()
            if heap:
                heap[0] = last
                _sift_down(heap, 0)
            observations.append(('popped',) + top)
    return ('ok', tuple(observations))


def mutant_pop_on_empty_unobserved(operations):
    if not _valid(operations):
        return ('reject', 'invalid-operation')
    heap, observations, pushes = [], [], 0
    for operation in operations:
        if operation[0] == 'push':
            heap.append((operation[1], pushes))
            pushes += 1
            _sift_up(heap, len(heap) - 1)
            observations.append(('pushed', len(heap)))
        elif heap:  # a pop on an empty queue is skipped without an ('empty',) observation
            top = heap[0]
            last = heap.pop()
            if heap:
                heap[0] = last
                _sift_down(heap, 0)
            observations.append(('popped',) + top)
    return ('ok', tuple(observations))
