"""Reference and finite domain for 2-satisfiability.

The reference tries every assignment in lexicographic order (False before True)
and returns the first that satisfies every clause; no implication graph.
"""
from itertools import combinations_with_replacement, product


def reference(variables, clauses):
    if type(variables) is not int or type(clauses) is not tuple or variables < 0:
        return ('reject', 'invalid-input')
    for clause in clauses:
        if type(clause) is not tuple or len(clause) != 2:
            return ('reject', 'invalid-input')
        for literal in clause:
            if type(literal) is not int or literal == 0 or abs(literal) > variables:
                return ('reject', 'invalid-input')
    for assignment in product((False, True), repeat=variables):
        def true(literal):
            return assignment[abs(literal) - 1] == (literal > 0)
        if all(true(a) or true(b) for a, b in clauses):
            return ('ok', assignment)
    return ('unsatisfiable', None)


def cases():
    """For n in 0..3 variables, every multiset of 0..4 clauses over the
    unordered literal pairs (a, b) with a <= b, listed in sorted order; six
    malformed inputs."""
    for variables in range(4):
        literals = tuple(range(-variables, 0)) + tuple(range(1, variables + 1))
        pairs = tuple(combinations_with_replacement(literals, 2))
        for count in range(5):
            for clauses in combinations_with_replacement(pairs, count):
                yield (variables, clauses)
    yield (-1, ())
    yield (True, ())
    yield (1, ((0, 1),))
    yield (1, ((2, 1),))
    yield (1, ((1,),))
    yield (1, ((1, True),))
