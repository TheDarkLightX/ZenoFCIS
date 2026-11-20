"""An inert, terminating expression profile for finite problem and shift cards.

This is its own versioned semantics, not the native .zcve evaluator. One step
visits a term or a graph-search state. All integer results fit signed i128.
Only internal, invocation-owned meters and JSON snapshots are mutable.
"""
from dataclasses import dataclass
import itertools
import json

from zal_notation.core import MAX_DEPTH, NotationError, canonical, keys, name, need
from zal_notation.reasoning import MAX_CASES, MAX_RELATION_ENTRIES

PROFILE = 'zal/finite-expression/1'
# A runtime value may contain no more JSON occurrences than the existing finite
# relation profile permits entries. Each value scan can therefore visit at most
# one full relation's entry count before refusing. Count aliases every time,
# so a small final scalar cannot hide unbounded intermediate growth.
MAX_VALUE_NODES = MAX_RELATION_ENTRIES
# Reuse the notation model's nesting profile for expression values.
MAX_VALUE_DEPTH = MAX_DEPTH
# The explicit arithmetic model is signed i128, matching its declared width.
INTEGER_MIN = -(1 << 127)
INTEGER_MAX = (1 << 127) - 1
BINARY = frozenset({'eq', 'ne', 'lt', 'le', 'gt', 'ge', 'add', 'sub', 'mul', 'div', 'mod'})
GRAPH = frozenset({'trail-exists', 'even-or-two-odd', 'edge-connected'})


class BudgetStop(Exception):
    """Verification allowance exhausted; never a semantic refutation."""


class Fault(Exception):
    """A term failed under its declared semantic execution bound."""


@dataclass
class Work:
    """Exclusive invocation scratch, shared explicitly across evaluation calls."""
    limit: int
    used: int = 0

    def __post_init__(self):
        need(type(self.limit) is int and self.limit >= 0, 'nonnegative caller budget-work required')

    def charge(self):
        if self.used >= self.limit:
            raise BudgetStop('verification-budget-exhausted')
        self.used += 1


@dataclass(frozen=True)
class Allowance:
    """A serial candidate's view of the one invocation meter, never a new meter.

    The parent is invocation scratch. Views must not overlap: used is the exact
    difference from the starting position, and charge delegates to the parent.
    """
    parent: Work
    limit: int
    start: int

    @property
    def used(self):
        return self.parent.used - self.start

    def charge(self):
        if self.used >= self.limit:
            raise BudgetStop('candidate-verification-budget-exhausted')
        self.parent.charge()


def bound(value):
    keys(value, {'steps', 'reason'}, where='semantic bound')
    need(type(value['steps']) is int and value['steps'] > 0, 'positive semantic step bound required')
    need(type(value['reason']) is str and bool(value['reason'].strip()), 'semantic bound needs a reason')
    return value['steps']


def compile_program(document, variables):
    """Validate all branches and return a transitively immutable term."""
    canonical(document)
    keys(document, {'schema', 'expression'}, where='finite program')
    need(document['schema'] == PROFILE, 'unsupported program: use zal/finite-expression/1; native bytecode requires its native evaluator')

    def walk(term, names):
        need(type(term) is list and term and type(term[0]) is str, 'expression must be a tagged array')
        op, args = term[0], term[1:]
        if op == 'const':
            need(len(args) == 1, 'const arity')
            def literal(value):
                need(type(value) is not float, 'floating literals are outside this expression profile')
                if type(value) is int:
                    need(INTEGER_MIN <= value <= INTEGER_MAX, 'literal outside signed i128')
                if type(value) is list:
                    for item in value:
                        literal(item)
                if type(value) is dict:
                    for item in value.values():
                        literal(item)
            literal(args[0])
            return (op, canonical(args[0]))
        if op == 'var':
            need(len(args) == 1 and type(args[0]) is str and args[0] in names, 'unknown expression variable')
            return (op, args[0])
        if op == 'record':
            need(len(args) == 1 and type(args[0]) is dict, 'record fields required')
            return (op, tuple((key, walk(value, names)) for key, value in sorted(args[0].items())))
        if op == 'list':
            return (op, tuple(walk(value, names) for value in args))
        if op in {'and', 'or'}:
            return (op, tuple(walk(value, names) for value in args))
        if op in {'all', 'any', 'sum', 'let'}:
            need(len(args) == 3, op + ' arity')
            name(args[0], 'bound variable')
            need(args[0] not in names, 'bound variable shadows an input')
            return (op, args[0], walk(args[1], names), walk(args[2], names | {args[0]}))
        arity = 1 if op == 'not' else 3 if op == 'if' else 2 if op in BINARY | GRAPH | {'get', 'range'} else None
        need(arity is not None and len(args) == arity, 'unknown operation or wrong arity: ' + op)
        return (op, *(walk(value, names) for value in args))

    return walk(document['expression'], frozenset(variables))


def evaluate(program, environment, steps, work):
    """Evaluate an immutable compiled term; return a fresh value and exact steps.

Conditional branches are lazy; binary Boolean operations and quantifiers are
eager. A graph is an integer bit mask of unordered pairs in lexicographic order.
The empty graph has a trail. Isolated vertices do not disconnect its edges.
"""
    need(type(steps) is int and steps > 0, 'positive semantic step bound required')
    env = json.loads(canonical(environment))  # exclusively owned input snapshot
    used = 0

    def tick():
        nonlocal used
        work.charge()
        used += 1
        if used > steps:
            raise Fault('semantic-bound-exceeded')

    def integer(value):
        if type(value) is not int or not INTEGER_MIN <= value <= INTEGER_MAX:
            raise Fault('integer-type-or-range')
        return value

    def boolean(value):
        if type(value) is not bool:
            raise Fault('Boolean-required')
        return value

    def graph(op, mask, vertices):
        integer(mask); integer(vertices)
        if vertices < 0:
            raise Fault('negative-vertex-count')
        pair_count = vertices * (vertices - 1) // 2
        if mask < 0 or mask.bit_length() > pair_count:
            raise Fault('graph-mask-outside-domain')
        # Do not materialize all pairs or all vertices before ticking. Subset
        # domains need not enumerate every graph; b and B bound their work.
        edges, degrees = [], {}
        index = 0
        for a in range(vertices):
            for b in range(a + 1, vertices):
                tick()
                if (mask >> index) & 1:
                    edges.append((a, b))
                    degrees[a] = degrees.get(a, 0) + 1
                    degrees[b] = degrees.get(b, 0) + 1
                index += 1
        if op == 'even-or-two-odd':
            return sum(d % 2 for d in degrees.values()) in (0, 2)
        if not edges:
            return True
        if op == 'edge-connected':
            reached = {edges[0][0]}
            while True:
                before = set(reached)
                for a, b in edges:
                    tick()
                    if a in reached or b in reached:
                        reached.update((a, b))
                if before == reached:
                    return all(a in reached and b in reached for a, b in edges)
        def trail(vertex, remaining):
            tick()
            if not remaining:
                return True
            for index, (a, b) in enumerate(remaining):
                tick()
                if vertex in (a, b) and trail(b if vertex == a else a, remaining[:index] + remaining[index + 1:]):
                    return True
            return False
        return any(trail(vertex, tuple(edges)) for vertex in range(vertices))

    def checked_value(value):
        count = 0
        pending = [(value, 0)]
        while pending:
            item, depth = pending.pop()
            count += 1
            if count > MAX_VALUE_NODES or depth > MAX_VALUE_DEPTH:
                raise Fault('value-size-bound-exceeded')
            if type(item) is list:
                pending.extend((v, depth + 1) for v in item)
            elif type(item) is dict:
                pending.extend((v, depth + 1) for pair in item.items() for v in pair)
        return value

    def ev(term, current):
        return checked_value(run(term, current))

    def run(term, current):
        tick()
        op = term[0]
        if op == 'const':
            return json.loads(term[1])
        if op == 'var':
            if term[1] not in current:
                raise Fault('missing-input')
            return current[term[1]]
        if op == 'record':
            return {key: ev(value, current) for key, value in term[1]}
        if op == 'list':
            return [ev(value, current) for value in term[1]]
        if op == 'let':
            return ev(term[3], {**current, term[1]: ev(term[2], current)})
        if op in {'all', 'any', 'sum'}:
            values = ev(term[2], current)
            if type(values) is not list:
                raise Fault('quantifier-needs-list')
            results = [ev(term[3], {**current, term[1]: value}) for value in values]
            if op == 'sum':
                total = 0
                for value in results:
                    total = integer(total + integer(value))
                return total
            for value in results:
                boolean(value)
            return all(results) if op == 'all' else any(results)
        if op == 'if':
            return ev(term[2] if boolean(ev(term[1], current)) else term[3], current)
        if op in {'and', 'or'}:
            values = [boolean(ev(value, current)) for value in term[1]]
            return all(values) if op == 'and' else any(values)
        a = ev(term[1], current)
        if op == 'not':
            return not boolean(a)
        b = ev(term[2], current)
        if op in {'eq', 'ne'}:
            same = canonical(a) == canonical(b)
            return same if op == 'eq' else not same
        if op == 'get':
            if type(a) is dict and type(b) is str and b in a:
                return a[b]
            if type(a) is list and type(b) is int and 0 <= b < len(a):
                return a[b]
            raise Fault('field-or-index-outside-domain')
        integer(a); integer(b)
        if op in GRAPH:
            return graph(op, a, b)
        if op == 'range':
            # Range materializes one value per index before subsequent term visits.
            # Use the same capacity as one finite input vector.
            if b - a > MAX_CASES:
                raise Fault('range-exceeds-finite-profile')
            return list(range(a, b))
        if op in {'div', 'mod'} and b == 0:
            raise Fault('division-by-zero')
        if op == 'lt':
            return a < b
        if op == 'le':
            return a <= b
        if op == 'gt':
            return a > b
        if op == 'ge':
            return a >= b
        if op == 'add':
            return integer(a + b)
        if op == 'sub':
            return integer(a - b)
        if op == 'mul':
            return integer(a * b)
        if op == 'div':
            return integer(a // b)
        if op == 'mod':
            return integer(a % b)
        raise Fault('unsupported-operation')

    try:
        value = ev(program, env)
        return json.loads(canonical(value)), used
    except NotationError as error:
        raise Fault('value-size-bound-exceeded: ' + str(error)) from error
