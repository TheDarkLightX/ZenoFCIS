"""Exhaustive, observer-preserving symmetry checks for finite ZAL profile 2.

Policy consists only of owned tuples. All maps, tables and search queues below
belong to one check invocation; none are retained on the decision machine.
"""

from collections import Counter, deque
import re

import behavior2 as b
import model_work


def refuse(name, obligation, detail):
    raise b.Refusal(f"Symmetry {name}: {obligation}: {detail}")


# Default from the legacy machine profile and limit for the v1 lens
# parameter format. Machine admission can supply a positive override.
MAX_GENERATORS = 4
DECLARATION_KINDS = frozenset({"names", "values", "inputs"})


def value_prefix(body, english=False):
    return re.fullmatch(rf"values of ({b.NAME}) (.+)" if english else rf"values ({b.NAME}) (.+)", body)


def pairs_of(body, token, english=False, owner="declarations"):
    pattern = rf"({token}) with ({token})" if english else rf"\(({token}) ({token})\)"
    parts = body.split(" and ") if english else re.findall(r"\([^()]*\)", body)
    if not parts or (not english and " ".join(parts) != body):
        refuse(owner, "declaration", "expected disjoint swap pairs")
    pairs = []
    for part in parts:
        match = re.fullmatch(pattern, part)
        if not match: refuse(owner, "declaration", "invalid swap pair")
        pairs.append(match.groups())
    return pairs


def parse_declarations(items, english=False):
    declarations = []
    for name, body in items:
        values = value_prefix(body, english)
        if values:
            try:
                pairs = tuple(sorted(tuple(sorted(map(int, pair))) for pair in pairs_of(values[2], r"-?[0-9]+", english, name)))
            except ValueError:
                refuse(name, 'declaration', 'integer value cannot be represented by the parser')
            declaration = ('values', values[1], pairs)
        elif body.startswith('inputs '):
            pairs = tuple(sorted(tuple(sorted(pair)) for pair in pairs_of(body[len('inputs '):], b.NAME, english, name)))
            declaration = ('inputs', pairs)
        else:
            declaration = tuple(sorted(tuple(sorted(pair)) for pair in pairs_of(body, b.NAME, english, name)))
        declarations.append((name, declaration))
    return tuple(sorted(declarations))


def parts(declaration):
    if type(declaration) is tuple and declaration and type(declaration[0]) is str:
        if declaration[0] == 'values' and len(declaration) == 3 and type(declaration[1]) is str:
            return 'values', declaration[1], declaration[2]
        if declaration[0] == 'inputs' and len(declaration) == 2:
            return 'inputs', None, declaration[1]
        refuse('declarations', 'declaration', 'invalid extended generator')
    return 'names', None, declaration


def render_declaration(name, declaration, english=False, value_text=str):
    kind, variable, pairs = parts(declaration)
    prefix = ('values of ' if english else 'values ') + variable + ' ' if kind == 'values' else 'inputs ' if kind == 'inputs' else ''
    shown = [(value_text(a), value_text(c)) for a, c in pairs]
    body = prefix + (' and '.join(f'{a} with {c}' for a, c in shown) if english else ' '.join(f'({a} {c})' for a, c in shown))
    return f'Symmetry {name}: swapping {body} changes nothing.' if english else f'symmetry {name}: swap {body};'


def validate_declarations(model, *, max_generators=None):
    items = model.symmetries
    maximum = MAX_GENERATORS if max_generators is None else max_generators
    if type(items) is not tuple:
        refuse("declarations", "declaration", "symmetries must be owned tuples")
    seen = set()
    variables = {v.name: (v.low, v.high, v.initial) for v in model.variables}
    inputs = {i.name: (i.low, i.high) for i in model.inputs}
    kinds = [set(variables), set(model.states), set(model.events)]
    object_ids = {r.id for r in model.rules}
    object_ids.update(n for collection in (model.invariants, model.requirements, model.fairness, model.properties) for n, _ in collection)
    object_ids.update(n for n, *_ in model.games)
    object_ids.update(n for n, _ in model.players)
    for item in items:
        if type(item) is not tuple or len(item) != 2 or type(item[0]) is not str:
            refuse("declarations", "declaration", "expected (ID, owned declaration) tuples")
        name, declaration = item
        if not re.fullmatch(b.NAME, name) or name in b.RESERVED or name in seen or name in object_ids:
            refuse(name, "declaration", "distinct statement ID required")
        seen.add(name)
        if len(seen) > maximum:
            refuse(name, "finiteness", f"at most {maximum} symmetry generators")
        kind, variable, pairs = parts(declaration)
        if type(pairs) is not tuple or not pairs:
            refuse(name, "declaration", "nonempty owned pairs required")
        if kind == 'values' and variable not in variables and variable not in inputs:
            refuse(name, 'declaration', 'value map requires a declared variable or input')
        used = set()
        for pair in pairs:
            expected = int if kind == 'values' else str
            if type(pair) is not tuple or len(pair) != 2 or any(type(x) is not expected for x in pair):
                refuse(name, 'declaration', 'pairs must have owned values of the declared kind')
            a, c = pair
            if a == c or used & set(pair) or tuple(sorted(pair)) != pair:
                refuse(name, 'declaration', 'pairs must be disjoint, distinct and canonically sorted')
            if kind == 'values':
                low, high = (variables[variable] if variable in variables else inputs[variable])[:2]
                if not (low <= a <= high and low <= c <= high):
                    refuse(name, 'declaration', 'value swap outside the declared range')
            elif kind == 'inputs':
                if a not in inputs or c not in inputs or inputs[a] != inputs[c]:
                    refuse(name, 'declaration', 'swapped inputs need the same declared range')
            else:
                if not any(set(pair) <= group for group in kinds):
                    refuse(name, 'declaration', 'pairs must be disjoint declared names of the same kind')
                if any(sum(n in group for group in kinds) != 1 for n in pair) or set(pair) & (set(model.facts) | set(inputs)):
                    refuse(name, 'declaration', 'swapped names have ambiguous declaration kinds')
                if a in variables and variables[a] != variables[c]:
                    refuse(name, 'declaration', 'swapped variables need the same range and initial value')
            used.update(pair)
        if tuple(sorted(pairs)) != pairs:
            refuse(name, 'declaration', 'pairs must be canonically sorted')
    if tuple(sorted(items)) != items:
        refuse('declarations', 'declaration', 'statements must be canonically sorted')


def rename(declaration):
    kind, variable, pairs = parts(declaration)
    if kind == 'values':
        return {(variable, a): c for pair in pairs for a, c in (pair, pair[::-1])}
    return {a: c for pair in pairs for a, c in (pair, pair[::-1])}


def value_image(permutation, name, value):
    return permutation.get((name, value), value)


def mapped_values(permutation, values):
    return {permutation.get(n, n): value_image(permutation, n, value) for n, value in values.items()}


def configuration(model, permutation, state, values):
    return (permutation.get(state, state),
            mapped_values(permutation, values))


def transformed_step(model, step, permutation):
    state, values = configuration(model, permutation, step.state, step.values)
    result = model.outcome(state, values, permutation.get(step.event, step.event), mapped_values(permutation, step.context))
    return result


def _effect(model, rule, state, values, event, context, permutation):
    """Complete enabled-rule outcome, including the first arithmetic refusal."""
    if rule.target is None:
        return ["Reject", rule.reason, permutation.get(state, state),
                sorted(mapped_values(permutation, values).items())]
    probe = b._Step(state, values, event, context)
    post = dict(values)
    for update in rule.updates:
        operand = b.value_of(update.term, probe)
        before = values[update.variable]
        after = operand if update.op == "=" else before + operand if update.op == "+=" else before - operand
        low, high = model._ranges[update.variable]
        if not low <= after <= high:
            return ["trap", permutation.get(update.variable, update.variable), after]
        post[update.variable] = after
    return ["Accept", None, permutation.get(rule.target, rule.target),
            sorted(mapped_values(permutation, post).items())]


def _observe(model, result, state, values, event, context, permutation):
    if result[0] == "overlap":
        rows = [(_effect(model, rule, state, values, event, context, permutation), rule.id)
                for rule in result[1]]
        return "overlap", sorted(rows, key=lambda row: b.canonical(row))
    if result[0] == "trap":
        _, rule, variable, value = result
        return "trap", [(["trap", permutation.get(variable, variable), value], rule.id)]
    step = result[1]
    return "step", [(["Accept" if step.accepted else "Reject", step.reason,
                       permutation.get(step.post_state, step.post_state),
                       sorted(mapped_values(permutation, step.post_values).items())], step.rule)]


def _claims(model):
    for collection in (model.invariants, model.requirements, model.fairness, model.properties):
        yield from collection
    for name, _, objective, payload in model.games:
        yield from ((name, formula) for formula in b._game_formulas(objective, payload))


def _step_predicates(formula):
    # Equality of the complete non-temporal labels at every position preserves
    # all the supported temporal constructors, including bounded next/until.
    if not b._temporal(formula):
        yield formula
    else:
        for arg in formula.args:
            if isinstance(arg, b.Expr):
                yield from _step_predicates(arg)


def check_automorphism(model, name, permutation, work=None):
    initial = model.initial, model.initial_values()
    if configuration(model, permutation, *initial) != initial:
        refuse(name, "automorphism", "initial configuration is moved")
    normal = {rule.id: [] for rule in model.rules}
    normal["default"] = []
    transported = {rule: [] for rule in normal}
    for state, values, event, context in model.inputs_domain():
        if work is not None: work.charge()
        other_state, other_values = configuration(model, permutation, state, values)
        other_event = permutation.get(event, event)
        other_context = mapped_values(permutation, context)
        left = _observe(model, model.outcome(state, values, event, context),
                        state, values, event, context, permutation)
        right = _observe(model, model.outcome(other_state, other_values, other_event, other_context),
                         other_state, other_values, other_event, other_context, {})
        if left[0] != right[0] or [row[0] for row in left[1]] != [row[0] for row in right[1]]:
            refuse(name, "automorphism", f"outcome changes at {state}, {values}, {event}, {context}")
        key = (other_state, tuple(other_values[v.name] for v in model.variables),
               other_event, tuple(sorted(other_context.items())))
        for effect, rule in left[1]:
            transported[rule].append((key, b.canonical(effect)))
        for effect, rule in right[1]:
            normal[rule].append((key, b.canonical(effect)))
    # Match whole enabledness/outcome tables, never independently zip an
    # overlap's sorted IDs. Equal signature classes admit a bijection; since
    # this generator is involutive, matching sorted IDs between paired classes
    # gives an involutive rule renaming as well. Unobserved rules have empty
    # signatures. The explicit default label must remain fixed.
    signatures = lambda table: Counter(tuple(sorted(rows)) for rule, rows in table.items() if rule != "default")
    if (signatures(normal) != signatures(transported)
            or sorted(normal["default"]) != sorted(transported["default"])):
        refuse(name, "automorphism", "rule outcomes have no consistent bijective renaming")


def check_claims(model, name, permutation, work=None):
    for claim, formula in _claims(model):
        for predicate in _step_predicates(formula):
            for state, values, event, context in model.inputs_domain():
                if work is not None: work.charge()
                result = model.outcome(state, values, event, context)
                if result[0] != "step":
                    continue
                other = transformed_step(model, result[1], permutation)
                if other[0] != "step" or b.holds(predicate, result[1]) != b.holds(predicate, other[1]):
                    refuse(name, "claim-invariance", f"{claim}: the property observes a swapped name")
        # State claims apply even at configurations where every step traps.
        if any(claim == n for n, _ in model.invariants) or any(claim == n for n, *_ in model.games):
            for state, values in model.configurations():
                if work is not None: work.charge()
                other_state, other_values = configuration(model, permutation, state, values)
                if b.holds(formula, b._Step(state, values, None, {})) != b.holds(
                        formula, b._Step(other_state, other_values, None, {})):
                    refuse(name, "claim-invariance", f"{claim}: the property observes a swapped name")


def check_players(model, name, permutation, work=None):
    for player, states in model.players:
        if work is not None: work.charge()
        if {permutation.get(state, state) for state in states} != set(states):
            refuse(name, "players", f"the states of player {player} are moved to another player")
    # Fresh numeric inputs move bijectively within equal domains. All choices
    # still belong to the opponent; Boolean facts and their ownership stay fixed.


def check_obligations(model, work=None):
    with model_work.using():
        return _check_obligations(model, work)


def _check_obligations(model, work):
    for name, pairs in model.symmetries:
        permutation = rename(pairs)
        check_automorphism(model, name, permutation, work)
        check_claims(model, name, permutation, work)
        check_players(model, name, permutation, work)


def canonical_representative(orbit):
    return min(orbit)


class OrbitGraph(b._Graph):
    """Invocation-owned graph with concrete domain auditing and orbit reachability.

    Configuration ordinals retain the existing canonical state/value order.
    Edges retain the representative's event and complete context choice; only
    successor ordinals are quotiented. This preserves event/context correlation.
    """

    def __init__(self, model):
        super().__init__(model)
        self.full = b._Graph(model)
        self.permutations = tuple(rename(pairs) for _, pairs in model.symmetries)
        self.representatives = {}
        self.members = {}
        for start in model_work.items(range(len(self.configs))):
            if start in self.representatives:
                continue
            orbit = self._orbit(start)
            representative = canonical_representative(orbit)
            self.members[representative] = tuple(sorted(orbit))
            for ci in orbit:
                self.representatives[ci] = representative
        self.weights = {ci: len(members) for ci, members in self.members.items()}

    def _orbit(self, start):
        orbit = {start}
        queue = deque([start])
        while queue:
            ci = queue.popleft()
            for permutation in model_work.items(self.permutations):
                state, values = configuration(self.model, permutation, self.configs[ci][0], self.value_dicts[ci])
                target = self.index[(state, tuple(values[n] for n in self.names))]
                if target not in orbit:
                    orbit.add(target)
                    queue.append(target)
        return orbit

    def explore(self, steps):
        self.full.explore(steps)
        rows = [[] for _ in self.configs]
        for ci in self.members:
            for original in model_work.items(steps[ci]):
                # Never mutate the concrete table shared with the temporal view.
                step = b._Step(original.state, dict(original.values), original.event, dict(original.context))
                step.accepted, step.rule, step.reason = original.accepted, original.rule, original.reason
                step.post_state, step.post_values = original.post_state, dict(original.post_values)
                step.pre, step.post = ci, self.representatives[original.post]
                rows[ci].append(step)
        super().explore(rows)

    def trace_to(self, ci):
        # The full graph is already retained for temporal checking. Its path
        # reaches the actual representative with consistent concrete identities.
        return self.full.trace_to(ci)


def check(model, checker_identity, no_symmetry=False):
    check_obligations(model)
    graph = OrbitGraph(model)
    selected = graph.full if no_symmetry else graph
    result = b._check(model, checker_identity, selected)
    result["symmetry"] = {"generators": len(model.symmetries), "configurations": len(graph.configs),
                          "orbits": len(graph.members)}
    if result["status"] in {"pass-with-scope", "unsupported"}:
        # Reports keep concrete counts and concrete reachability diagnostics.
        full = graph.full
        result["reachable_configurations"] = len(full.order)
        result["reachable_states"] = sorted({full.configs[ci][0] for ci in full.order})
        result["unreachable_rules"] = sorted({r.id for r in model.rules}
                                             - {step.rule for step in full.reachable_steps()})
    return result
