"""Reference and finite domain for deterministic finite automaton minimization.

Two states of an n-state automaton accept the same words exactly when they
agree on every word of length at most n (Moore's bound is n - 2; n is used for
margin). The reference therefore gives each state the tuple of its answers on
all words of length 0..n, in length then lexicographic order, and builds the
minimal automaton by breadth-first search over these answer tuples from state
0; no partition refinement or work list.
"""
from itertools import product


def _accepts(transitions, accepting, state, word):
    for symbol in word:
        state = transitions[state][symbol]
    return accepting[state]


def reference(transitions, accepting):
    if type(transitions) is not tuple or type(accepting) is not tuple or len(transitions) == 0:
        return ('reject', 'invalid-input')
    n = len(transitions)
    if len(accepting) != n or not all(flag is True or flag is False for flag in accepting):
        return ('reject', 'invalid-input')
    for row in transitions:
        if type(row) is not tuple or len(row) == 0 or len(row) != len(transitions[0]):
            return ('reject', 'invalid-input')
        if any(type(t) is not int or t < 0 or t >= n for t in row):
            return ('reject', 'invalid-input')
    k = len(transitions[0])
    words = [word for length in range(n + 1) for word in product(range(k), repeat=length)]

    def answers(state):
        return tuple(_accepts(transitions, accepting, state, word) for word in words)

    found, order, table = {answers(0): 0}, [0], []
    for state in order:
        row = []
        for symbol in range(k):
            target = transitions[state][symbol]
            key = answers(target)
            if key not in found:
                found[key] = len(order)
                order.append(target)
            row.append(found[key])
        table.append(tuple(row))
    return ('ok', (tuple(table), tuple(accepting[state] for state in order)))


def cases():
    """Every automaton with 1..3 states over 1 or 2 symbols, every transition
    table and every accepting set (6132); every automaton with 4 states over 1
    symbol (4096); seven malformed inputs."""
    for symbols, sizes in ((1, (1, 2, 3, 4)), (2, (1, 2, 3))):
        for n in sizes:
            for flat in product(range(n), repeat=n * symbols):
                transitions = tuple(flat[s * symbols:(s + 1) * symbols] for s in range(n))
                for accepting in product((False, True), repeat=n):
                    yield (transitions, accepting)
    yield ((), ())
    yield (((0,),), (1,))
    yield (((1,),), (True,))
    yield (((0,), (0, 1)), (True, False))
    yield (((0,), ()), (True, False))
    yield (((0,),), (True, False))
    yield ((('0',),), (True,))
