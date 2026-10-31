"""Bounded compositional batch lower-bound demonstration; known algorithms, not novelty.

The finite checker, not operator descriptions, decides end-to-end correctness.
Costs are deterministic operation vectors, never measured time.
"""
from dataclasses import dataclass
from itertools import combinations_with_replacement, product
from collections import deque
from ..strict import Refusal

GOAL = 'batch-lower-bounds'
DOMAIN = {'values': [-1, 0, 1], 'array_max_length': 3, 'query_max_length': 3,
          'sorted_arrays': True, 'arbitrary_query_order': True, 'case_count': 800}
MAX_ITEMS = 16384
MAX_INTEGER = (1 << 63) - 1

@dataclass(frozen=True)
class Operator:
    id: str
    input_type: str
    output_type: str
    requires: tuple[str, ...]
    ensures: tuple[str, ...]

OPERATORS = (
    Operator('batch_direct_binary', 'batch', 'ranks', ('ascending array',), ('one lower bound per input query in original order',)),
    Operator('batch_attach_positions', 'batch', 'indexed_queries', (), ('every query retains its unique original position',)),
    Operator('batch_stable_sort', 'indexed_queries', 'ordered_queries', (), ('ascending query keys; positions remain attached',)),
    Operator('batch_require_order', 'indexed_queries', 'ordered_queries', ('query keys already nondecreasing',), ('ascending query keys; positions remain attached',)),
    Operator('batch_cursor', 'ordered_queries', 'ranked_queries', ('nondecreasing queries',), ('lower bounds attached to original positions',)),
    Operator('batch_gallop', 'ordered_queries', 'ranked_queries', ('nondecreasing queries',), ('lower bounds attached to original positions',)),
    Operator('batch_finger_binary', 'ordered_queries', 'ranked_queries', ('nondecreasing queries',), ('lower bounds attached to original positions',)),
    Operator('batch_scatter', 'ranked_queries', 'ranks', ('positions form a permutation of query positions',), ('ranks restored to original query order',)),
    Operator('batch_drop_positions_control', 'ranked_queries', 'ranks', (), ('NEGATIVE CONTROL: discards permutation',)),
    Operator('batch_collapse_duplicates_control', 'ranked_queries', 'ranks', (), ('NEGATIVE CONTROL: emits once per distinct key without expansion',)),
)
OP_BY_ID = {op.id: op for op in OPERATORS}
LIBRARY = [
    {'id': 'batch-independent-lower-bound', 'family': 'binary search', 'status': 'executable-known-technique',
     'operators': ['batch_direct_binary']},
    {'id': 'batch-offline-reorder-search-scatter', 'family': 'offline query processing', 'status': 'executable-known-composition',
     'operators': ['batch_attach_positions', 'batch_stable_sort', 'batch_cursor', 'batch_gallop', 'batch_finger_binary', 'batch_scatter']},
    {'id': 'batch-ordered-query-search', 'family': 'monotone batched search', 'status': 'executable-conditional-known-composition',
     'operators': ['batch_require_order', 'batch_cursor', 'batch_gallop', 'batch_finger_binary']},
]


def cases():
    for n in range(4):
        for values in combinations_with_replacement((-1, 0, 1), n):
            for m in range(4):
                for queries in product((-1, 0, 1), repeat=m):
                    yield {'values': list(values), 'queries': list(queries)}


def _counts():
    return dict(validation_items=0, validation_comparisons=0, sort_comparisons=0,
                sort_moves=0, search_comparisons=0, search_index_steps=0,
                mapping_writes=0, scatter_writes=0,
                intermediate_validation_visits=0, intermediate_validation_checks=0)


def _validate(case, costs):
    if type(case) is not dict or set(case) != {'values', 'queries'}:
        raise Refusal('batch case must contain exactly values and queries')
    for field in ('values', 'queries'):
        seq = case[field]
        if type(seq) is not list or len(seq) > MAX_ITEMS:
            raise Refusal('batch sequences must be bounded JSON lists')
        for x in seq:
            costs['validation_items'] += 1
            if type(x) is not int or not -MAX_INTEGER - 1 <= x <= MAX_INTEGER:
                raise Refusal('batch elements must be signed 64-bit exact integers')
    values = case['values']
    for i in range(1, len(values)):
        costs['validation_comparisons'] += 1
        if values[i - 1] > values[i]:
            raise Refusal('batch array must be nondecreasing')


def reference(case):
    # Deliberately independent: count qualifying entries, no binary or cursor helper.
    _validate(case, _counts())
    return [sum(1 for value in case['values'] if value < query) for query in case['queries']]


def _binary(values, query, lo, hi, costs):
    while lo < hi:
        mid = (lo + hi) // 2
        costs['search_comparisons'] += 1
        costs['search_index_steps'] += 1
        if values[mid] < query:
            lo = mid + 1
        else:
            hi = mid
    return lo


def _merge_sort(items, costs):
    if len(items) <= 1:
        return items[:]
    middle = len(items) // 2
    left, right = _merge_sort(items[:middle], costs), _merge_sort(items[middle:], costs)
    out = []
    i = j = 0
    while i < len(left) and j < len(right):
        costs['sort_comparisons'] += 1
        if left[i][0] <= right[j][0]:
            out.append(left[i]); i += 1
        else:
            out.append(right[j]); j += 1
        costs['sort_moves'] += 1
    out.extend(left[i:]); out.extend(right[j:])
    costs['sort_moves'] += len(left) - i + len(right) - j
    return out


def _search(values, items, method, costs):
    result = []
    finger = 0
    for query, position in items:
        if method == 'batch_cursor':
            while finger < len(values):
                costs['search_comparisons'] += 1
                if values[finger] >= query:
                    break
                finger += 1
                costs['search_index_steps'] += 1
        elif method == 'batch_finger_binary':
            finger = _binary(values, query, finger, len(values), costs)
        else:
            # Probe exponentially from the previous lower bound. The first
            # failed probe is a known upper bound and is excluded from binary.
            start = finger
            low = start
            step = 1
            hi = len(values)
            while finger < len(values):
                costs['search_comparisons'] += 1
                if values[finger] >= query:
                    hi = finger
                    break
                low = finger + 1
                finger = min(len(values), start + step)
                step *= 2
                costs['search_index_steps'] += 1
                if finger == len(values):
                    break
            if hi == start:
                finger = start
            else:
                finger = _binary(values, query, low, hi, costs)
        result.append((query, position, finger))
        costs['mapping_writes'] += 1
    return result


def plans():
    queue = deque([((), 'batch')])
    found = []
    while queue:
        steps, state_type = queue.popleft()
        if state_type == 'ranks':
            found.append(steps)
            continue
        for operator in OPERATORS:
            if operator.input_type == state_type:
                queue.append((steps + (operator.id,), operator.output_type))
    return sorted(found, key=lambda p: (len(p), p))


def evaluate_with_counts(steps, case):
    if type(steps) not in (list, tuple) or not steps or len(steps) > 4:
        raise Refusal('batch plan must have one to four operators')
    costs = _counts()
    _validate(case, costs)
    values, queries = case['values'], case['queries']
    state = None
    kind = 'batch'
    for name in steps:
        if type(name) is not str or name not in OP_BY_ID:
            raise Refusal('unknown batch operator')
        op = OP_BY_ID[name]
        if kind != op.input_type:
            raise Refusal('batch operator type mismatch')
        if name == 'batch_direct_binary':
            state = [_binary(values, q, 0, len(values), costs) for q in queries]
            costs['scatter_writes'] += len(queries)
        elif name == 'batch_attach_positions':
            state = list(zip(queries, range(len(queries))))
            costs['mapping_writes'] += len(queries)
        elif name == 'batch_stable_sort':
            state = _merge_sort(state, costs)
        elif name == 'batch_require_order':
            for i in range(1, len(state)):
                costs['validation_comparisons'] += 1
                costs['intermediate_validation_visits'] += 1
                costs['intermediate_validation_checks'] += 1
                if state[i - 1][0] > state[i][0]:
                    raise Refusal('batch ordered route requires nondecreasing queries')
        elif name in ('batch_cursor', 'batch_gallop', 'batch_finger_binary'):
            state = _search(values, state, name, costs)
        elif name == 'batch_scatter':
            output = [None] * len(queries)
            for _, position, rank in state:
                costs['intermediate_validation_visits'] += 1
                # Four predicates on successful paths: exact type, lower bound,
                # upper bound, and unoccupied destination. Refused paths return
                # no cost certificate. These are validation checks, not key comparisons.
                costs['intermediate_validation_checks'] += 4
                if type(position) is not int or not 0 <= position < len(output) or output[position] is not None:
                    raise Refusal('batch scatter requires a complete permutation')
                output[position] = rank
                costs['scatter_writes'] += 1
            for item in output:
                costs['intermediate_validation_visits'] += 1
                costs['intermediate_validation_checks'] += 1
                if item is None:
                    raise Refusal('batch scatter missing original position')
            state = output
        elif name == 'batch_drop_positions_control':
            state = [rank for _, _, rank in state]
            costs['scatter_writes'] += len(state)
        else:
            state = [rank for i, (q, _, rank) in enumerate(state) if i == 0 or state[i - 1][0] != q]
            costs['scatter_writes'] += len(state)
        kind = op.output_type
    if kind != 'ranks':
        raise Refusal('batch plan is incomplete')
    return state, costs


def evaluate(steps, case):
    return evaluate_with_counts(steps, case)[0]


def workloads():
    """Frozen deterministic shapes; no adaptive labels or runtime timing."""
    n = 4096
    values = list(range(0, n * 2, 2))
    return [
        {'id': 'dense-ordered', 'values': values, 'queries': list(range(n * 2))},
        {'id': 'dense-reversed', 'values': values, 'queries': list(reversed(range(n * 2)))},
        {'id': 'sparse-permuted', 'values': values, 'queries': [((i * 19) % 32) * 257 for i in range(32)]},
        {'id': 'duplicate-heavy', 'values': values, 'queries': [((i * 17) % 4) * 1024 for i in range(4096)]},
        {'id': 'skewed-tail', 'values': values, 'queries': [8000 + ((i * 37) % 192) for i in range(1024)]},
        {'id': 'out-of-range-mixed', 'values': values, 'queries': [(-3 if i % 2 else 10000) for i in range(2048)]},
    ]
