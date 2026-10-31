"""Known batch lower-bound strategies. Public entry always validates both tuples."""
from dataclasses import dataclass

STRATEGIES = ('binary','finger-binary','cursor','gallop','scan4-gallop')
@dataclass(frozen=True)
class Result:
    status: str
    positions: tuple
    comparisons: int
    validation_comparisons: int
    per_query: tuple
    reason: str = ''

def validate(values, queries):
    if type(values) is not tuple or type(queries) is not tuple:
        return 'invalid-shape', 0
    if any(type(x) is not int for x in values + queries):
        return 'invalid-shape', 0
    count = 0
    for seq, reason in ((values,'array-not-sorted'),(queries,'queries-not-sorted')):
        for i in range(1,len(seq)):
            count += 1
            if seq[i-1] > seq[i]:
                return reason, count
    return '', count

def batch(values, queries, strategy='gallop'):
    if type(strategy) is not str or strategy not in STRATEGIES:
        return Result('reject',(),0,0,(),'invalid-strategy')
    reason, validation = validate(values, queries)
    if reason:
        return Result('reject',(),0,validation,(),reason)
    positions, counts = [], []
    n, finger = len(values), 0
    for key in queries:
        comparisons = 0
        def less(i):
            nonlocal comparisons
            comparisons += 1
            return values[i] < key
        def binary(lo, hi):
            while lo < hi:
                mid = (lo + hi)//2
                if less(mid): lo = mid+1
                else: hi = mid
            return lo
        def gallop(start):
            if start == n or not less(start):
                return start
            last, step = start, 1
            hi = min(n,start+step)
            while hi < n and less(hi):
                last = hi
                step *= 2
                hi = min(n,start+step)
            return binary(last+1,hi)
        if strategy == 'binary':
            finger = binary(0,n)
        elif strategy == 'finger-binary':
            finger = binary(finger,n)
        elif strategy == 'cursor':
            while finger < n and less(finger): finger += 1
        elif strategy == 'gallop':
            finger = gallop(finger)
        else:
            used = 0
            while finger < n and used < 4:
                used += 1
                if not less(finger): break
                finger += 1
            else:
                if finger < n: finger = gallop(finger)
        positions.append(finger)
        counts.append(comparisons)
    return Result('ok',tuple(positions),sum(counts),validation,tuple(counts))

def wrong_upper(values, queries):
    return tuple(sum(x <= q for x in values) for q in queries)

def wrong_reuse_unsorted(values, queries):
    finger, out = 0, []
    for q in queries:
        while finger < len(values) and values[finger] < q: finger += 1
        out.append(finger)
    return tuple(out)

def wrong_skip_equal(values, queries):
    finger, out = 0, []
    for q in queries:
        while finger < len(values) and values[finger] < q: finger += 1
        out.append(finger)
        if finger < len(values): finger += 1
    return tuple(out)
