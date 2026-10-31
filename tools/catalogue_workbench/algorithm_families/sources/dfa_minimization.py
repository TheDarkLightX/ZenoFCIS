"""Deterministic finite automaton minimization by Hopcroft's partition
refinement. States unreachable from state 0 are dropped. The reachable states
start in two blocks, accepting and not accepting, and both go on a work list.
Taking a block A from the list, for each symbol the states whose transition on
that symbol enters A split every block they cut; a split block on the list is
replaced there by both halves, otherwise the smaller half is added (Hopcroft;
Knuutila). The final blocks are the classes of states accepting the same words.
They are numbered in breadth-first order from the class of state 0, following
symbols in increasing order, which makes the minimal automaton canonical.

(transitions, accepting): transitions is a tuple of n >= 1 rows, each a tuple
of k >= 1 next states in 0..n-1 (row s, entry c is the state after reading
symbol c in state s); accepting is a tuple of n bools; the start state is 0.
Result: ('ok', (table, final)) for the minimal automaton in that numbering,
with table a tuple of rows and final a tuple of bools. ('reject',
'invalid-input') for malformed input.
"""


def _valid(transitions, accepting):
    if type(transitions) is not tuple or not transitions or type(accepting) is not tuple:
        return False
    n = len(transitions)
    if len(accepting) != n or any(type(flag) is not bool for flag in accepting):
        return False
    if any(type(row) is not tuple or not row or len(row) != len(transitions[0]) for row in transitions):
        return False
    return all(type(t) is int and 0 <= t < n for row in transitions for t in row)


def _reachable(transitions):
    order, seen = [0], {0}
    for state in order:
        for target in transitions[state]:
            if target not in seen:
                seen.add(target)
                order.append(target)
    return sorted(seen)


def _refine(transitions, accepting, states, add_smaller=True):
    symbols = range(len(transitions[0]))
    blocks = [block for block in (frozenset(s for s in states if accepting[s]),
                                  frozenset(s for s in states if not accepting[s])) if block]
    work = list(blocks)
    while work:
        splitter = work.pop()
        for symbol in symbols:
            entering = frozenset(s for s in states if transitions[s][symbol] in splitter)
            refined = []
            for block in blocks:
                inside, outside = block & entering, block - entering
                if not inside or not outside:
                    refined.append(block)
                    continue
                refined.extend((inside, outside))
                if block in work:
                    work.remove(block)
                    work.extend((inside, outside))
                elif add_smaller:
                    work.append(min((inside, outside), key=lambda half: (len(half), min(half))))
            blocks = refined
    return blocks


def _number(transitions, accepting, blocks, order='breadth-first'):
    owner = {s: index for index, block in enumerate(blocks) for s in block}
    queue = [owner[0]]
    for block in queue:
        for target in transitions[min(blocks[block])]:
            if owner[target] not in queue:
                queue.append(owner[target])
    by_smallest_state = sorted(range(len(blocks)), key=lambda block: min(blocks[block]))
    if order == 'smallest-state':
        queue = by_smallest_state
    elif order == 'all-blocks':
        queue = queue + [block for block in by_smallest_state if block not in queue]
    name = {block: index for index, block in enumerate(queue)}
    table = tuple(tuple(name[owner[t]] for t in transitions[min(blocks[block])]) for block in queue)
    final = tuple(accepting[min(blocks[block])] for block in queue)
    return ('ok', (table, final))


def minimize(transitions, accepting):
    if not _valid(transitions, accepting):
        return ('reject', 'invalid-input')
    blocks = _refine(transitions, accepting, _reachable(transitions))
    return _number(transitions, accepting, blocks)


# Deliberately wrong variants; check() must refute each on the finite domain.

def mutant_drops_split_off_work_list(transitions, accepting):
    if not _valid(transitions, accepting):
        return ('reject', 'invalid-input')
    blocks = _refine(transitions, accepting, _reachable(transitions), add_smaller=False)
    return _number(transitions, accepting, blocks)


def mutant_keeps_unreachable_states(transitions, accepting):
    if not _valid(transitions, accepting):
        return ('reject', 'invalid-input')
    blocks = _refine(transitions, accepting, range(len(transitions)))  # no reachability pass
    return _number(transitions, accepting, blocks, order='all-blocks')


def mutant_numbers_by_smallest_state(transitions, accepting):
    if not _valid(transitions, accepting):
        return ('reject', 'invalid-input')
    blocks = _refine(transitions, accepting, _reachable(transitions))
    return _number(transitions, accepting, blocks, order='smallest-state')
