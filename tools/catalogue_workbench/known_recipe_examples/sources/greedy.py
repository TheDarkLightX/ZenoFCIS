"""Half-open, unit-value interval scheduling with an exhaustive subset oracle."""
from itertools import combinations, product
from common import ok, reject


def _error(intervals):
    if type(intervals) is not tuple or any(type(x) is not tuple or len(x) != 2
            or not all(type(y) is int for y in x) for x in intervals):
        return 'invalid-shape'
    if any(start >= end for start, end in intervals):
        return 'invalid-interval'
    return None


def interval_schedule(intervals):
    error = _error(intervals)
    if error:
        return reject(error)
    order = sorted(range(len(intervals)), key=lambda i: (intervals[i][1], intervals[i][0], i))
    chosen, end = [], None
    for i in order:
        if end is None or intervals[i][0] >= end:
            chosen.append(i)
            end = intervals[i][1]
    return ok(tuple(chosen))


def interval_schedule_oracle(intervals):
    error = _error(intervals)
    if error:
        return reject(error)
    order = tuple(sorted(range(len(intervals)), key=lambda i: (intervals[i][1], intervals[i][0], i)))
    best, best_ranks = (), ()
    for size in range(len(intervals) + 1):
        for ranks in combinations(range(len(order)), size):
            chosen = tuple(order[r] for r in ranks)
            if any(intervals[chosen[j]][1] > intervals[chosen[j + 1]][0]
                   for j in range(len(chosen) - 1)):
                continue
            if size > len(best) or (size == len(best) and ranks < best_ranks):
                best, best_ranks = chosen, ranks
    return ok(best)


def interval_schedule_mutant(intervals):
    error = _error(intervals)
    if error:
        return reject(error)
    # Wrong shortest-duration-first rule, then select non-overlapping jobs.
    chosen = []
    for i in sorted(range(len(intervals)), key=lambda i: (intervals[i][1] - intervals[i][0], i)):
        if all(intervals[i][1] <= intervals[j][0] or intervals[j][1] <= intervals[i][0]
               for j in chosen):
            chosen.append(i)
    return ok(tuple(sorted(chosen, key=lambda i: (intervals[i][1], intervals[i][0], i))))


def interval_schedule_cases():
    values = tuple(combinations(range(4), 2))
    for n in range(5):
        for intervals in product(values, repeat=n):
            yield (intervals,)


FAMILIES = {'interval-scheduling': dict(candidate=interval_schedule,
    oracle=interval_schedule_oracle, cases=interval_schedule_cases,
    expected_count=sum(6**n for n in range(5)),
    negative_cases=((((0, 3), (2, 4), (3, 6)),),),
    mutant=interval_schedule_mutant,
    additional_cases=((((-10**100, 0), (0, 10**100), (-1, 1)),),
                      (((0, 1), (0, 1), (1, 2)),)))}

FAMILIES['interval-scheduling']['invalid_cases'] = (
    (([],), ('reject','invalid-shape')),
    ((((0, 0),),), ('reject','invalid-interval')),
    ((((1, 0),),), ('reject','invalid-interval')),
    ((((False, 1),),), ('reject','invalid-shape')),
)
