"""Structural rules for registered search requests. This module never selects or enumerates a candidate."""

from copy import deepcopy
from math import prod

import finite_program as program
import shift_cases
import shift_check as judge
import shift_family_card as cards
from finite_evidence import read_bytes
from zal_notation.core import canonical, keys, loads, name, need

HOLE = 'hole'
CASE_CONSTANT = 'case-const'
PER_INPUT_OBLIGATIONS = frozenset({'C1', 'C2', 'nonvacuity'})
FORM_RULES = frozenset({'distinct-branches', 'no-repeated-enclosing-guard'})
LOOP_FREE = frozenset(
    {
        'const',
        'var',
        'param',
        'get',
        'record',
        'list',
        'if',
        'let',
        'and',
        'or',
        'not',
        'eq',
        'ne',
        'lt',
        'le',
        'gt',
        'ge',
        'add',
        'sub',
        'mul',
        'div',
        'mod',
        CASE_CONSTANT,
    }
)


class Refusal(ValueError):
    """The request cannot be searched exactly; nothing was judged."""


def refuse(condition, message):
    if not condition:
        raise Refusal('shift search: ' + message)


# --- expressions -------------------------------------------------------------------------------------------------


def expression_op(term):
    refuse(type(term) is list and bool(term) and type(term[0]) is str, 'expressions are tagged arrays')
    return term[0]


def children(term):
    """(index, child) pairs of an expression term, in evaluation order of their positions."""
    op, args = expression_op(term), term[1:]
    if op in {'param', CASE_CONSTANT}:
        refuse(len(args) == 1 and type(args[0]) is str, op + ' needs one name')
    if op in {'const', 'var', 'param', HOLE, CASE_CONSTANT}:
        return []
    if op == 'record':
        refuse(len(args) == 1 and type(args[0]) is dict, 'record fields required')
        return [(key, value) for key, value in sorted(args[0].items())]
    if op in {'all', 'any', 'sum', 'let'}:
        refuse(len(args) == 3 and type(args[0]) is str, op + ' needs a binder and two expressions')
        return [(2, args[1]), (3, args[2])]
    if op == 'if':
        refuse(len(args) == 3, 'if needs a guard and two branches')
    return [(i + 1, value) for i, value in enumerate(args)]


def free_variables(term, bound=frozenset()):
    op = expression_op(term)
    if op == 'var':
        refuse(len(term) == 2 and type(term[1]) is str, 'var needs one variable name')
        return set() if term[1] in bound else {term[1]}
    if op in {'all', 'any', 'sum', 'let'}:
        (_, value), (_, body) = children(term)
        return free_variables(value, bound) | free_variables(body, bound | {term[1]})
    out = set()
    for _, child in children(term):
        out |= free_variables(child, bound)
    return out


def operations(term):
    out = {expression_op(term)}
    for _, child in children(term):
        out |= operations(child)
    return out


def nodes(term):
    """AST node count with holes counted as zero (shift_family_card.expression_nodes for hole-free terms); a
    per-case constant counts one, the constant term it becomes."""
    if term[0] == HOLE:
        return 0
    if term[0] in {'const', 'var', 'param', CASE_CONSTANT}:
        return 1
    return 1 + sum(nodes(child) for _, child in children(term))


def hole_key(term):
    """(case, slot) of a hole; the slot is None for the one-slot form ["hole", CASE]."""
    refuse(len(term) in (2, 3), 'a hole is ["hole", CASE] or ["hole", CASE, SLOT]')
    return term[1], (term[2] if len(term) == 3 else None)


def holes(term, path=()):
    if expression_op(term) == HOLE:
        return [(*hole_key(term), path)]
    out = []
    for index, child in children(term):
        out.extend(holes(child, path + (index,)))
    return out


def scopes(term, bound=frozenset()):
    """{(case, slot): names bound at that hole}: let and quantifier names on the way to it."""
    if term[0] == HOLE:
        return {hole_key(term): set(bound)}
    out = {}
    for index, child in children(term):
        inner = bound | {term[1]} if term[0] in {'let', 'all', 'any', 'sum'} and index == 3 else bound
        out.update(scopes(child, inner))
    return out


def constants_of(term):
    parts = children(term)
    if term[0] == CASE_CONSTANT:
        return {term[1]}
    out = set()
    for _, child in parts:
        out |= constants_of(child)
    return out


def substitute(term, constants):
    """Replace every ["case-const", NAME] by the constant of this hole's case."""
    op, args = term[0], term[1:]
    if op == CASE_CONSTANT:
        return ['const', deepcopy(constants[args[0]])]
    if op in {'const', 'var', 'param'}:
        return deepcopy(term)
    if op == 'record':
        return [op, {key: substitute(value, constants) for key, value in args[0].items()}]
    if op in {'all', 'any', 'sum', 'let'}:
        return [op, args[0], substitute(args[1], constants), substitute(args[2], constants)]
    return [op, *[substitute(value, constants) for value in args]]


def fill(term, pieces, constants=None):
    """Replace every hole by its (case, slot) piece expression, with the per-case constants of that hole's case."""
    if term[0] == HOLE:
        case, slot = hole_key(term)
        return substitute(pieces[(case, slot)], (constants or {}).get(case, {}))
    op, args = term[0], term[1:]
    if op in {'const', 'var', 'param'}:
        return deepcopy(term)
    if op == 'record':
        return [op, {key: fill(value, pieces, constants) for key, value in args[0].items()}]
    if op in {'all', 'any', 'sum', 'let'}:
        return [op, args[0], fill(args[1], pieces, constants), fill(args[2], pieces, constants)]
    return [op, *[fill(value, pieces, constants) for value in args]]


# --- the syntactic factorisation checks --------------------------------------------------------------------------


def check_skeleton(skeleton, cases, slots=(None,)):
    """Check that each hole is reached only by inputs of its own case, and derive the case expression over x.

    Rules (all syntactic):
    - each declared (case, slot) has exactly one hole, and there is no other hole; with one slot a hole is
      ["hole", CASE], with declared slots ["hole", CASE, SLOT];
    - for each slot, the smallest subterm holding every hole of that slot (its dispatch) is a tree of conditionals
      whose branches are holes or further dispatch conditionals, and whose guards hold no hole;
    - every guard reads only x and let-names, bound on the way to the dispatch, whose values read only x (and earlier
      such names); quantifier-bound names are not readable by guards;
    - guards and those let values are loop-free, so the derived case expression's node count bounds its steps;
    - with declared slots, every dispatch sits at an output field: the way from the root to it passes only let
      bodies and record fields, those field paths are distinct and none is a prefix of another, and every slot's
      dispatch derives the same case expression.
    Then, at any input x, every evaluation of a dispatch selects the hole of x's case; a piece can therefore affect
    the decoder's output only on the inputs of its own case, and with slots only at its own slot's field.
    Returns the case split for mode `cases` (with `fields` when every dispatch sits at a field) and the field of
    each slot (None when its dispatch is not at an output field).
    """
    found = holes(skeleton)
    refuse(all(type(case) is str for case, _, _ in found), 'hole names must be strings')
    refuse(
        all(slot in slots for _, slot, _ in found),
        'every hole names a declared slot'
        if slots != (None,)
        else 'a hole is ["hole", CASE] when the decoder declares no slots',
    )
    labels = [(case, slot) for case, slot, _ in found]
    refuse(
        sorted(labels, key=lambda t: canonical(list(t)))
        == sorted(((c, s) for c in cases for s in slots), key=lambda t: canonical(list(t)))
        and len(set(labels)) == len(labels),
        'the skeleton needs exactly one hole per declared case'
        + (' and slot' if slots != (None,) else '')
        + ' and no other hole',
    )
    expressions, field_of = {}, {}
    for slot in slots:
        paths = [p for _, s, p in found if s == slot]
        common = []
        for step in zip(*paths):
            if len(set(step)) != 1:
                break
            common.append(step[0])
        if len(paths) > 1:
            common = common[: min(len(p) for p in paths)]
        common = tuple(common)
        # The way to the dispatch: collect let-names in scope and whether their values read only x, and the output
        # field the dispatch sits at (record fields and let bodies only).
        x_only, term, lets, field = set(), skeleton, [], []
        for index in common:
            if term[0] == 'let' and index == 3:
                value = term[2]
                if free_variables(value) <= {'x'} | x_only and operations(value) <= LOOP_FREE - {CASE_CONSTANT}:
                    x_only.add(term[1])
                    lets.append((term[1], value))
            elif term[0] == 'record' and field is not None:
                field.append(index)
            else:
                field = None
            term = dict(children(term))[index]
        dispatch = term

        def derive(term):
            if term[0] == HOLE:
                return ['const', term[1]]
            refuse(
                term[0] == 'if',
                'every branch of the dispatch must be a case hole or a further conditional'
                + (
                    ''
                    if slots != (None,)
                    else '; for a record-valued case, declare slots and put one hole per '
                    '(case, slot) at each slot field, ["hole", CASE, SLOT]'
                ),
            )
            guard, then, other = term[1], term[2], term[3]
            refuse(not holes(guard), 'a hole may not sit in a guard')
            refuse(
                free_variables(guard) <= {'x'} | x_only,
                'a dispatch guard may read only x and let-names bound to expressions over x',
            )
            refuse(operations(guard) <= LOOP_FREE - {CASE_CONSTANT}, 'a dispatch guard must be loop-free')
            return ['if', deepcopy(guard), derive(then), derive(other)]

        expression = derive(dispatch)
        used = free_variables(expression)
        for let_name, value in reversed(lets):
            if let_name in used:
                expression = ['let', let_name, deepcopy(value), expression]
                used = free_variables(expression)
        refuse(used <= {'x'}, 'the derived case expression must read only x')
        expressions[slot] = expression
        field_of[slot] = field
    refuse(
        len({canonical(e) for e in expressions.values()}) == 1,
        'every slot dispatch must derive the same case expression',
    )
    expression = expressions[slots[0]]
    if slots != (None,):
        refuse(
            all(field_of[s] for s in slots),
            "a slot's dispatch must sit at an output record field, reached from "
            'the root through let bodies and record fields only',
        )
        texts = [canonical(field_of[s]) for s in slots]
        refuse(len(set(texts)) == len(texts), 'slot fields must be distinct')
        refuse(
            all(
                i == j or field_of[a][: len(field_of[b])] != field_of[b]
                for i, a in enumerate(slots)
                for j, b in enumerate(slots)
            ),
            'no slot field may contain another',
        )
    split = {
        'schema': shift_cases.PROFILE,
        'cases': list(cases),
        'program': {'schema': program.PROFILE, 'expression': expression},
        'semantic_bound': {
            'steps': cards.expression_nodes({'expression': expression}),
            'reason': 'Derived from the skeleton dispatch. Loop-free: every term is visited at '
            'most once, so the node count bounds the steps.',
        },
    }
    if all(field_of[s] for s in slots):
        split['fields'] = [field_of[s] for s in slots]
    return split, field_of


def check_obligations(card):
    """Every required obligation must be decided for one input at a time (PER_INPUT_OBLIGATIONS)."""
    required = card.get('required')
    refuse(type(required) is list and all(type(o) is str for o in required), 'base card needs a required list')
    refuse(len(set(required)) == len(required), 'duplicate shift obligation')
    strength = card.get('strength')
    refuse(type(strength) is str and strength in judge.STRENGTH, 'unknown shift strength')
    for obligation in sorted(set(required) | judge.STRENGTH[strength]):
        refuse(
            obligation in PER_INPUT_OBLIGATIONS,
            'obligation is not decided per input: ' + obligation + '; per-case factorisation would be unsound',
        )
    return set(required) | judge.STRENGTH[strength]


# --- the piece grammar -------------------------------------------------------------------------------------------


def admit_base_programs(document, parameters, base, read=read_bytes):
    program.compile_program(cards.bind_program(document['encoder'], parameters), {'x'})
    program.bound(document['semantic_bound'])
    for side in ('source', 'target'):
        endpoint = document[side]
        if 'accepting_output' in endpoint:
            cards.accepting(endpoint, parameters if endpoint['kind'] == cards.TEMPLATE_KIND else {})
        elif endpoint['kind'] == 'zal-model':
            need(
                not (check_obligations(document) & {'C2', 'nonvacuity'}),
                side + ': functional existence claim requires an accepting-output predicate',
            )
        if endpoint['kind'] == 'problem-card':
            _, snapshots = judge.verify_statement(endpoint, base, read=read)
            judge.problem_card.admit(loads(snapshots[0][1].decode()))


def compile_term(term, parameters, variables):
    return program.compile_program(
        cards.bind_program({'schema': program.PROFILE, 'expression': term}, parameters), variables
    )


def check_piece_syntax(grammar, parameters, contexts):
    keys(grammar, {'leaves', 'guards', 'rules', 'size_bound'}, where='piece grammar')
    refuse(type(grammar['leaves']) is list and bool(grammar['leaves']), 'grammar needs leaves')
    refuse(type(grammar['guards']) is list, 'grammar guards must be a list')
    texts = set()
    for item in grammar['leaves'] + grammar['guards']:
        keys(item, {'text', 'expression'}, where='grammar item')
        refuse(
            type(item['text']) is str and bool(item['text']) and item['text'] not in texts,
            'grammar item texts must be distinct and nonempty',
        )
        texts.add(item['text'])
        refuse(not holes(item['expression']), 'a grammar item may not hold a hole')
        refuse(operations(item['expression']) <= LOOP_FREE, 'grammar items must be loop-free: ' + item['text'])
        term = item['expression']
        missing = free_variables(term)
        for allowed, constants in contexts:
            refuse(
                not (missing - allowed),
                'grammar item '
                + item['text']
                + ' reads a name not bound at its holes: '
                + ', '.join(sorted(missing - allowed)),
            )
            refuse(
                constants_of(term) <= constants.keys(),
                'a grammar item reads an undeclared per-case constant: ' + item['text'],
            )
            compile_term(substitute(term, constants), parameters, allowed)
    refuse(
        type(grammar['rules']) is list
        and set(grammar['rules']) <= FORM_RULES
        and len(set(grammar['rules'])) == len(grammar['rules']),
        'unknown or duplicate form rule',
    )
    bound = grammar['size_bound']
    keys(bound, {'nodes', 'reason'}, where='size bound')
    refuse(type(bound['nodes']) is int and bound['nodes'] > 0, 'positive size bound required')
    refuse(type(bound['reason']) is str and bool(bound['reason'].strip()), 'the size bound needs its reason')


def named_value(value, label):
    keys(value, {'value', 'reason'}, where=label)
    refuse(type(value['value']) is int and value['value'] > 0, label + ' must be a positive integer')
    refuse(type(value['reason']) is str and bool(value['reason'].strip()), label + ' needs its reason')
    return value['value']


def admit_case_constants(value, cases):
    """{"NAME": {CASE: value for every case}, ..., "reason": TEXT}: one constant per case for each name."""
    refuse(type(value) is dict and 'reason' in value, 'case_constants needs its reason')
    refuse(type(value['reason']) is str and bool(value['reason'].strip()), 'case_constants needs its reason')
    constants = {k: {} for k in cases}
    for constant, table in sorted(value.items()):
        if constant == 'reason':
            continue
        name(constant, 'case constant name')
        refuse(
            type(table) is dict and set(table) == set(cases),
            'case constant ' + constant + ' needs one value for every declared case and no other',
        )
        for case in cases:
            canonical(table[case])
            constants[case][constant] = deepcopy(table[case])
    refuse(any(k != 'reason' for k in value), 'case_constants declares no constant')
    return constants


def admit_dead_case_stop(value):
    keys(value, {'enabled', 'reason'}, where='dead_case_stop')
    refuse(type(value['enabled']) is bool, 'dead_case_stop.enabled must be true or false')
    refuse(type(value['reason']) is str and bool(value['reason'].strip()), 'dead_case_stop needs its reason')
    return value['enabled']


def admit_fixed_family_id(request, piece_ids):
    # Every generated label in a piece list has the same decimal width.
    cases = len(request['decoder']['cases'])
    if 'slots' in request['decoder']:
        counts = [len(ids) for ids in piece_ids.values()]
        designs = min(named_value(request['replay_allowance'], 'replay allowance'), prod(counts) ** cases)
        suffix = max(f'card{max(counts) - 1}', f'replay{designs - 1}', key=len)
    else:
        suffix = '-'.join([piece_ids[None][-1]] * cases)
    name(request['id'] + '-' + suffix, 'generated family identity')


def fixed_syntax(request, required, parameters):
    decoder = request['decoder']
    keys(decoder, {'interface', 'skeleton', 'cases'}, {'slots'}, where='search decoder')
    refuse(decoder['interface'] in {"g: D x Y' -> Y", "g: Y' -> Y"}, 'unsupported decoder interface')
    refuse(decoder['interface'] == "g: D x Y' -> Y", 'the case split reads x, so the decoder must read x')
    cases = decoder['cases']
    refuse(
        type(cases) is list
        and bool(cases)
        and all(type(c) is str and c for c in cases)
        and len(set(cases)) == len(cases),
        'cases must be distinct nonempty strings',
    )
    if 'slots' in decoder:
        slots = decoder['slots']
        refuse(
            type(slots) is list
            and bool(slots)
            and all(type(s) is str and s for s in slots)
            and len(set(slots)) == len(slots),
            'slots must be distinct nonempty strings',
        )
        slots = tuple(slots)
        # Slot attribution compares each field of the decoded answer with the source answer, which is sound only
        # when every decoded answer must equal it (C1) and is decided per input (SHIFT_SEARCH.md, the proof).
        refuse(
            'C1' in required,
            'slot holes need C1 (strength exact or sound-for-yes): a slot is judged by '
            'comparing its field of the decoded answer with the source answer',
        )
        refuse(operations(decoder['skeleton']) <= LOOP_FREE | {HOLE}, 'the slot skeleton must be loop-free')
    else:
        slots = (None,)
    refuse(not constants_of(decoder['skeleton']), 'the skeleton may not read a per-case constant; pieces do')
    split, field_of = check_skeleton(decoder['skeleton'], cases, slots)
    constants = (
        admit_case_constants(request['case_constants'], cases)
        if 'case_constants' in request
        else {k: {} for k in cases}
    )
    bound = scopes(decoder['skeleton'])
    plain = fill(decoder['skeleton'], {hole: ['const', None] for hole in bound})
    free_variables(plain)  # Retain the named malformed-variable diagnostic of the search surface.
    compile_term(plain, parameters, {'x', 'z'})
    shift_cases.admit(dict(split, program=cards.bind_program(split['program'], parameters)))
    grammar = request['grammar']
    slot_grammars = {slot: grammar for slot in slots}
    if slots != (None,):
        refuse(type(grammar) is dict, 'piece grammar must be an object')
        if 'slots' in grammar:
            keys(grammar, {'slots'}, where='slot grammars')
            refuse(
                type(grammar['slots']) is dict and set(grammar['slots']) == set(slots),
                'slot grammars need one grammar for every declared slot and no other',
            )
            slot_grammars = grammar['slots']
    return split, field_of, constants, bound, slots, slot_grammars


SHARED = 'shared'
INTERFACES = {"g: D x Y' -> Y": {'x', 'z'}, "g: Y' -> Y": {'z'}}
# Independent cells need one axis. Conditioning on one full table supports
# a second axis. A third axis would leave two coupled tables in the slice.
AXIS_ARITIES = (1, 2)


def occurrences(term, bound=frozenset()):
    """(ID, names bound there) for every ["shared", ID] in the term."""
    if type(term) is not list or not term or type(term[0]) is not str:
        refuse(False, 'expressions are tagged arrays')
    if term[0] == SHARED:
        refuse(len(term) == 2 and type(term[1]) is str and bool(term[1]), 'a shared hole is ["shared", ID]')
        return [(term[1], bound)]
    if term[0] in {'const', 'var', 'param'}:
        return []
    out = []
    for index, child in children(term):
        inner = bound | {term[1]} if term[0] in {'let', 'all', 'any', 'sum'} and index == 3 else bound
        out.extend(occurrences(child, inner))
    return out


def fill_shared(term, choice):
    """Every ["shared", ID] replaced by the chosen expression of ID."""
    op = term[0]
    if op == SHARED:
        return deepcopy(choice[term[1]])
    if op in {'const', 'var', 'param'}:
        return deepcopy(term)
    if op == 'record':
        return [op, {k: fill_shared(v, choice) for k, v in term[1].items()}]
    if op in {'all', 'any', 'sum', 'let'}:
        return [op, term[1], fill_shared(term[2], choice), fill_shared(term[3], choice)]
    return [op, *[fill_shared(v, choice) for v in term[1:]]]


def parameters_of(term):
    if term[0] == 'param':
        return {term[1]}
    if term[0] in {'const', 'var'}:
        return set()
    out = set()
    for _, child in children(term):
        out |= parameters_of(child)
    return out


def admit_axes(axes, encoder, source_models):
    refuse(type(axes) is list and len(axes) in AXIS_ARITIES, 'joint search admits one or two encoder axes')
    body = encoder.get('expression')
    refuse(
        type(body) is list
        and len(body) == 2
        and body[0] == 'record'
        and type(body[1]) is dict
        and type(body[1].get('variables')) is list
        and len(body[1]['variables']) == 2
        and body[1]['variables'][0] == 'record'
        and type(body[1]['variables'][1]) is dict,
        'the base encoder must be a record whose variables field is a record (the encoder field of each axis)',
    )
    fields = body[1]['variables'][1]
    out = []
    for axis in axes:
        keys(axis, {'from', 'to', 'image'}, where='encoder axis')
        refuse(
            type(axis['from']) is str
            and all(any(v.name == axis['from'] for v in m.variables) for m in source_models),
            'axis from is not a source variable at every judged binding: ' + str(axis['from']),
        )
        refuse(
            type(axis['to']) is str and axis['to'] in fields,
            'axis to must name an encoder field variables.' + str(axis['to']),
        )
        image = axis['image']
        refuse(
            type(image) is list
            and bool(image)
            and all(type(v) is int for v in image)
            and len(set(image)) == len(image),
            'axis image values must be distinct integers',
        )
        ranges = set()
        for m in source_models:
            item = next(v for v in m.variables if v.name == axis['from'])
            ranges |= set(range(item.low, item.high + 1))
        key_list = sorted(ranges)
        refuse(
            key_list == list(range(key_list[0], key_list[-1] + 1)),
            'the declared source values of ' + axis['from'] + ' over J must be one integer interval: the case '
            'expression maps a key to its position by subtraction',
        )
        out.append({'from': axis['from'], 'to': axis['to'], 'image': list(image), 'keys': key_list})
    refuse(
        len({a['to'] for a in out}) == len(out) and len({a['from'] for a in out}) == len(out),
        'encoder axes need distinct source variables and distinct destinations',
    )
    return out


def admit_menus(decoder, parameters):
    keys(decoder, {'interface', 'skeleton', 'menus'}, where='joint decoder')
    refuse(decoder['interface'] in INTERFACES, 'unsupported decoder interface')
    allowed = INTERFACES[decoder['interface']]
    skeleton, menus = decoder['skeleton'], decoder['menus']
    found = occurrences(skeleton)
    ids = sorted({i for i, _ in found})
    refuse(
        type(menus) is dict and set(menus) == set(ids) and bool(ids),
        'every shared hole needs a menu and every menu ID must occur in the skeleton',
    )
    plain = fill_shared(skeleton, {i: ['const', 0] for i in ids})
    refuse(operations(plain) <= LOOP_FREE - {CASE_CONSTANT}, 'the decoder skeleton must be loop-free')
    refuse(
        free_variables(plain) <= allowed, 'the decoder skeleton reads a name outside ' + str(sorted(allowed))
    )
    refuse(parameters_of(plain) <= parameters.keys(), 'the decoder skeleton reads an undeclared parameter')
    compile_term(plain, parameters, allowed)
    for i in ids:
        entries = menus[i]
        refuse(type(entries) is list and bool(entries), 'menu ' + i + ' needs entries')
        scopes = {scope for hole, scope in found if hole == i}
        bound = set.intersection(*map(set, scopes))
        texts = set()
        for entry in entries:
            keys(entry, {'text', 'expression'}, where='menu entry')
            refuse(
                type(entry['text']) is str and bool(entry['text']) and entry['text'] not in texts,
                'menu entry texts must be distinct and nonempty within menu ' + i,
            )
            texts.add(entry['text'])
            refuse(
                not occurrences(entry['expression']),
                'a menu entry may not hold a shared hole: ' + entry['text'],
            )
            refuse(
                operations(entry['expression']) <= LOOP_FREE - {CASE_CONSTANT},
                'menu entries must be loop-free: ' + entry['text'],
            )
            missing = sorted(free_variables(entry['expression']) - allowed - bound)
            refuse(
                not missing,
                'menu entry ' + entry['text'] + ' reads a name not bound at its holes: ' + ', '.join(missing),
            )
            refuse(
                parameters_of(entry['expression']) <= parameters.keys(),
                'menu entry ' + entry['text'] + ' reads an undeclared parameter',
            )
            for scope in scopes:
                compile_term(entry['expression'], parameters, allowed | scope)
    return ids
