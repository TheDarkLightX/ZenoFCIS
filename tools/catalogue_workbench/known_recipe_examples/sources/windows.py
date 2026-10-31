"""Exact-integer sliding extrema with earliest-index ties; owned invocation scratch."""
from collections import deque


def window_extrema(values, width):
    if type(values) is not tuple or type(width) is not int:
        return ('reject', 'invalid-shape')
    if any(type(value) is not int for value in values):
        return ('reject', 'invalid-shape')
    if not 1 <= width <= len(values):
        return ('reject', 'invalid-window')
    return _run(values, width, 'correct', False)[0]


def _run(values, width, mode, audit):
    """Internal prevalidated core. Mutable deques/lists never escape this call."""
    low, high, output, snapshots = deque(), deque(), [], []
    pushes = pops = comparisons = 0
    for index, value in enumerate(values):
        left = max(0, index - width + 1)
        for queue in (low, high):
            while queue and queue[0] < (left - 1 if mode == 'late-expiry' else left):
                queue.popleft()
                pops += 1
        while low:
            comparisons += 1
            remove = values[low[-1]] >= value if mode == 'newest-tie' else values[low[-1]] > value
            if not remove:
                break
            low.pop()
            pops += 1
        while high:
            comparisons += 1
            remove = values[high[-1]] <= value if mode == 'newest-tie' else values[high[-1]] < value
            if mode == 'reverse-maximum':
                remove = values[high[-1]] > value
            if not remove:
                break
            high.pop()
            pops += 1
        low.append(index)
        high.append(index)
        pushes += 2
        if index + 1 >= width:
            output.append((values[low[0]], low[0], values[high[0]], high[0]))
        if audit:
            snapshots.append((index, tuple(low), tuple(high)))
    return ('ok', tuple(output)), (pushes, pops, comparisons), tuple(snapshots)


def audited(values, width):
    checked = window_extrema(values, width)
    if checked[0] != 'ok':
        return checked, (), ()
    return _run(values, width, 'correct', True)


def mutant(values, width, mode):
    if mode not in ('late-expiry', 'newest-tie', 'reverse-maximum'):
        raise ValueError('unknown mutant')
    return _run(values, width, mode, False)[0]
