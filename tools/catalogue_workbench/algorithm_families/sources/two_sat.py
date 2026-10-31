"""2-satisfiability by strongly connected components of the implication graph
(Aspvall, Plass and Tarjan 1979; components by Kosaraju's two-pass search),
followed by self-reduction to the lexicographically smallest satisfying
assignment: each variable in turn is fixed to False when that keeps the formula
satisfiable, else to True.

(variables, clauses): variables is an int n >= 0; each clause is a pair (a, b)
of nonzero ints with |a|, |b| <= n, where k means variable k is true and -k means
it is false. Result: ('ok', assignment) with assignment a tuple of n bools for
variables 1..n, the smallest satisfying one with False < True;
('unsatisfiable', None) if none exists. ('reject', 'invalid-input') otherwise.
"""


def _valid(variables, clauses):
    if type(variables) is not int or variables < 0 or type(clauses) is not tuple:
        return False
    return all(type(clause) is tuple and len(clause) == 2 and all(
        type(literal) is int and literal != 0 and abs(literal) <= variables for literal in clause)
        for clause in clauses)


def _node(literal):
    return 2 * (abs(literal) - 1) + (literal < 0)


def _satisfiable(variables, clauses, both_implications=True):
    size = 2 * variables
    graph = [[] for _ in range(size)]
    reverse = [[] for _ in range(size)]
    for a, b in clauses:
        implications = ((-a, b), (-b, a)) if both_implications else ((-a, b),)
        for x, y in implications:  # (a or b) means: not a implies b, not b implies a
            graph[_node(x)].append(_node(y))
            reverse[_node(y)].append(_node(x))
    order, seen = [], [False] * size
    for root in range(size):
        if seen[root]:
            continue
        seen[root] = True
        stack = [(root, 0)]
        while stack:
            vertex, index = stack[-1]
            if index < len(graph[vertex]):
                stack[-1] = (vertex, index + 1)
                following = graph[vertex][index]
                if not seen[following]:
                    seen[following] = True
                    stack.append((following, 0))
            else:
                stack.pop()
                order.append(vertex)
    component = [None] * size
    for root in reversed(order):
        if component[root] is not None:
            continue
        component[root] = root
        stack = [root]
        while stack:
            vertex = stack.pop()
            for previous in reverse[vertex]:
                if component[previous] is None:
                    component[previous] = root
                    stack.append(previous)
    return all(component[2 * k] != component[2 * k + 1] for k in range(variables))


def _smallest(variables, clauses, satisfiable, first_try):
    if not satisfiable(variables, clauses):
        return ('unsatisfiable', None)
    fixed, assignment = list(clauses), []
    for variable in range(1, variables + 1):
        preferred = -variable if first_try is False else variable
        if satisfiable(variables, fixed + [(preferred, preferred)]):
            fixed.append((preferred, preferred))
            assignment.append(first_try)
        else:
            fixed.append((-preferred, -preferred))
            assignment.append(not first_try)
    return ('ok', tuple(assignment))


def satisfying_assignment(variables, clauses):
    if not _valid(variables, clauses):
        return ('reject', 'invalid-input')
    return _smallest(variables, clauses, _satisfiable, False)


# Deliberately wrong variants; check() must refute each on the finite domain.

def _satisfiable_one_direction(variables, clauses):
    return _satisfiable(variables, clauses, both_implications=False)


def mutant_missing_contrapositive(variables, clauses):
    if not _valid(variables, clauses):
        return ('reject', 'invalid-input')
    return _smallest(variables, clauses, _satisfiable_one_direction, False)


def mutant_prefers_true(variables, clauses):
    if not _valid(variables, clauses):
        return ('reject', 'invalid-input')
    return _smallest(variables, clauses, _satisfiable, True)
