"""Per-case decoder search over declared piece grammars (`shift_family.py search`); the shift judge decides.

The search space and its evaluation are kept apart, as in algebraic dynamic programming:
- the space is a decoder skeleton with one hole per case of a declared case split, or with slot holes, one hole per
  (case, slot), and one piece grammar per slot (leaves, guards, form rules, a size bound with its reason); pieces
  may read per-case constants, substituted per hole when the cards are built;
- the judge (`shift_family.check_path`, witness mode `cases`) judges max over slots of the slot's grammar count
  combined cards, card i putting piece i of each slot's grammar in every (case, slot), at every development and
  held-out binding; its per-case report gives, for each case, the exact failing-input count of each obligation, the
  first witness, the case's verification work, a digest of the decoder's outputs on that case and, for declared
  output fields, the failing inputs whose decoded answer differs at each field;
- the evaluation folds those verdicts under four algebras: exists (Boolean), count (counting), smallest (tropical
  min-plus over node size) and, with one slot, the Pareto set over (size, verification work at the largest judged
  value).

Exactness rests on factorisation: the decoder's output at an input depends only on the pieces of that input's case
(and, with slots, the output at a slot's field depends only on that slot's piece), and every obligation is decided
for one input at a time. The search checks this syntactically before any judge call (`check_skeleton`,
`check_obligations`) and refuses otherwise; slot attribution also needs one source answer per input, which the
judge's own report decides, and C1. It blocks every fold on an Unknown or unresolved piece, treats a case with no
correct piece as "none in this grammar", refuses a budget that could bind on any card of the product (measured from
the judge's own per-case work), and replays one whole card per distinct function through the unchanged family judge
before any Found is reported. Per-case refutations are written as checker-decided negatives scoped to the case, the
slot and the binding.

Nothing here decides an obligation. Every count, witness and work figure is the judge's.
"""
from copy import deepcopy
import math
import itertools
import json
from pathlib import Path
import time

import finite_program as program
import shift_cases
import shift_check as judge
import shift_family
import shift_verdict as kernel
import shift_family_card as cards
from finite_evidence import read_bytes, sha
from zal_notation.core import MAX_BYTES, canonical, digest, keys, loads, name, need

REQUEST = 'zal/shift-search-request/2'
# Round 1's request schema: it had no replay_budget_work, so replays used budget_work at values it never judged.
PREVIOUS_REQUEST = 'zal/shift-search-request/1'
# Joint encoder lookup tables and decoder grammar (shift_joint.py); the same command dispatches on the schema.
JOINT_REQUEST = 'zal/shift-joint-search-request/1'
RESULT = 'zal/shift-search-result/2'
REFUTATION = 'zal/shift-search-refutation/2'
PIECES = 'zal/shift-search-pieces/2'
PLAN = 'zal/shift-search-plan/1'
HOLE = 'hole'
CASE_CONSTANT = 'case-const'
EXIT = {'Found': 0, 'Refuted': 1, 'Unknown': 2}
# The obligations that shift_check.check decides for one source input at a time: C1 and the decoder fault for each
# (input, target answer) pair, C2 and nonvacuity for each input (shift_check.check, the per-input loop). An
# obligation outside this set (for example one that relates two inputs) would make per-case factorisation unsound,
# so a request that requires one is refused. The encoder and decoder failure sites are per input as well.
PER_INPUT_OBLIGATIONS = frozenset({'C1', 'C2', 'nonvacuity'})
# Failure sites the judge decides without evaluating the decoder (shift_check.check: the encoder runs first, and C2
# and nonvacuity fail only on an empty target answer set, before any decoding). A failing input of a case on one of
# these fails in every card of the product, whatever pieces fill that case.
DECODER_INDEPENDENT = ('encoder', 'C2', 'nonvacuity')
INDEPENDENT = 'decoder-independent'
DEPENDENT = 'decoder-dependent'
# The declared form rules this enumerator knows. Each removes syntactic duplicates only.
FORM_RULES = frozenset({'distinct-branches', 'no-repeated-enclosing-guard'})
# Operations whose evaluation visits each term at most once (no quantifier, range or graph search), so the node
# count of an expression bounds its steps (finite_program.evaluate charges one step per visited term).
LOOP_FREE = frozenset({'const', 'var', 'param', 'get', 'record', 'list', 'if', 'let', 'and', 'or', 'not',
                       'eq', 'ne', 'lt', 'le', 'gt', 'ge', 'add', 'sub', 'mul', 'div', 'mod', CASE_CONSTANT})
# Replays use the least positive first-k listing: verification work and verdicts do not depend on the witness mode
# or K (SHIFT_WITNESSES.md), and a Found card lists nothing.
REPLAY_WITNESSES = 1
NOT_REPLAYED = 'same function at the judged values; not replayed'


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
    refuse(all(slot in slots for _, slot, _ in found),
           'every hole names a declared slot' if slots != (None,) else
           'a hole is ["hole", CASE] when the decoder declares no slots')
    labels = [(case, slot) for case, slot, _ in found]
    refuse(sorted(labels, key=lambda t: canonical(list(t))) ==
           sorted(((c, s) for c in cases for s in slots), key=lambda t: canonical(list(t)))
           and len(set(labels)) == len(labels),
           'the skeleton needs exactly one hole per declared case' + (' and slot' if slots != (None,) else '') +
           ' and no other hole')
    expressions, field_of = {}, {}
    for slot in slots:
        paths = [p for _, s, p in found if s == slot]
        common = []
        for step in zip(*paths):
            if len(set(step)) != 1:
                break
            common.append(step[0])
        if len(paths) > 1:
            common = common[:min(len(p) for p in paths)]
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
            refuse(term[0] == 'if', 'every branch of the dispatch must be a case hole or a further conditional'
                   + ('' if slots != (None,) else '; for a record-valued case, declare slots and put one hole per '
                      '(case, slot) at each slot field, ["hole", CASE, SLOT]'))
            guard, then, other = term[1], term[2], term[3]
            refuse(not holes(guard), 'a hole may not sit in a guard')
            refuse(free_variables(guard) <= {'x'} | x_only,
                   'a dispatch guard may read only x and let-names bound to expressions over x')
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
    refuse(len({canonical(e) for e in expressions.values()}) == 1, 'every slot dispatch must derive the same case '
                                                                    'expression')
    expression = expressions[slots[0]]
    if slots != (None,):
        refuse(all(field_of[s] for s in slots), "a slot's dispatch must sit at an output record field, reached from "
                                                 'the root through let bodies and record fields only')
        texts = [canonical(field_of[s]) for s in slots]
        refuse(len(set(texts)) == len(texts), 'slot fields must be distinct')
        refuse(all(i == j or field_of[a][:len(field_of[b])] != field_of[b]
                   for i, a in enumerate(slots) for j, b in enumerate(slots)), 'no slot field may contain another')
    split = {'schema': shift_cases.PROFILE, 'cases': list(cases),
             'program': {'schema': program.PROFILE, 'expression': expression},
             'semantic_bound': {'steps': cards.expression_nodes({'expression': expression}),
                                'reason': 'Derived from the skeleton dispatch. Loop-free: every term is visited at '
                                          'most once, so the node count bounds the steps.'}}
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
        refuse(obligation in PER_INPUT_OBLIGATIONS, 'obligation is not decided per input: ' + obligation +
               '; per-case factorisation would be unsound')
    return set(required) | judge.STRENGTH[strength]


# --- the piece grammar -------------------------------------------------------------------------------------------

def admit_base_programs(document, parameters, base):
    program.compile_program(cards.bind_program(document['encoder'], parameters), {'x'})
    program.bound(document['semantic_bound'])
    for side in ('source', 'target'):
        endpoint = document[side]
        if 'accepting_output' in endpoint:
            cards.accepting(endpoint, parameters if endpoint['kind'] == cards.TEMPLATE_KIND else {})
        elif endpoint['kind'] == 'zal-model':
            need(not (check_obligations(document) & {'C2', 'nonvacuity'}),
                 side + ': functional existence claim requires an accepting-output predicate')
        if endpoint['kind'] == 'problem-card':
            _, snapshots = judge.verify_statement(endpoint, base)
            judge.problem_card.admit(loads(snapshots[0][1].decode()))


def compile_term(term, parameters, variables):
    return program.compile_program(
        cards.bind_program({'schema': program.PROFILE, 'expression': term}, parameters), variables)


def admit_grammar(grammar, allowance, parameters, contexts):
    keys(grammar, {'leaves', 'guards', 'rules', 'size_bound'}, where='piece grammar')
    refuse(type(grammar['leaves']) is list and bool(grammar['leaves']), 'grammar needs leaves')
    refuse(type(grammar['guards']) is list, 'grammar guards must be a list')
    texts = set()
    for item in grammar['leaves'] + grammar['guards']:
        keys(item, {'text', 'expression'}, where='grammar item')
        refuse(type(item['text']) is str and bool(item['text']) and item['text'] not in texts,
               'grammar item texts must be distinct and nonempty')
        texts.add(item['text'])
        refuse(not holes(item['expression']), 'a grammar item may not hold a hole')
        refuse(operations(item['expression']) <= LOOP_FREE, 'grammar items must be loop-free: ' + item['text'])
        term = item['expression']
        missing = free_variables(term)
        for allowed, constants in contexts:
            refuse(not (missing - allowed), 'grammar item ' + item['text'] + ' reads a name not bound at its holes: ' +
                   ', '.join(sorted(missing - allowed)))
            refuse(constants_of(term) <= constants.keys(),
                   'a grammar item reads an undeclared per-case constant: ' + item['text'])
            compile_term(substitute(term, constants), parameters, allowed)
    refuse(type(grammar['rules']) is list and set(grammar['rules']) <= FORM_RULES
           and len(set(grammar['rules'])) == len(grammar['rules']), 'unknown or duplicate form rule')
    bound = grammar['size_bound']
    keys(bound, {'nodes', 'reason'}, where='size bound')
    refuse(type(bound['nodes']) is int and bound['nodes'] > 0, 'positive size bound required')
    refuse(type(bound['reason']) is str and bool(bound['reason'].strip()), 'the size bound needs its reason')
    return enumerate_pieces(grammar, allowance)


def enumerate_pieces(grammar, allowance):
    """Every term `leaf | if guard then term else term` of at most the size bound, under the declared form rules,
    ordered by (size, text). Refuses, while enumerating, once more than `allowance` pieces exist."""
    rules = set(grammar['rules'])
    bound = grammar['size_bound']['nodes']
    leaves = [(item['text'], item['expression']) for item in grammar['leaves']]
    guards = [(item['text'], item['expression']) for item in grammar['guards']]
    guard_size = {text: nodes(expression) for text, expression in guards}

    def text(term):
        return term if type(term) is str else '(if ' + term[1] + ' ' + text(term[2]) + ' ' + text(term[3]) + ')'

    def admissible(term, enclosing=frozenset()):
        if type(term) is str:
            return True
        _, guard, then, other = term
        if 'distinct-branches' in rules and then == other:
            return False
        if 'no-repeated-enclosing-guard' in rules and guard in enclosing:
            return False
        inner = enclosing | {guard}
        return admissible(then, inner) and admissible(other, inner)

    leaf_expression = dict(leaves)
    guard_expression = dict(guards)

    def expression(term):
        if type(term) is str:
            return deepcopy(leaf_expression[term])
        return ['if', deepcopy(guard_expression[term[1]]), expression(term[2]), expression(term[3])]

    by_size, count = {}, 0
    for leaf, value in leaves:
        size = nodes(value)
        if size <= bound:
            by_size.setdefault(size, []).append(leaf)
            count += 1
    refuse(count <= allowance, 'grammar exceeds the card allowance')
    for total in range(1, bound + 1):
        for guard, _ in guards:
            rest = total - 1 - guard_size[guard]
            for left in range(1, rest):
                for then, other in itertools.product(by_size.get(left, []), by_size.get(rest - left, [])):
                    term = ('if', guard, then, other)
                    if admissible(term):
                        by_size.setdefault(total, []).append(term)
                        count += 1
                        refuse(count <= allowance, 'grammar exceeds the card allowance (more than ' +
                               str(allowance) + ' pieces; `search --plan` reports the count)')
    terms = sorted({t for size in by_size for t in by_size[size]}, key=lambda t: (nodes(expression(t)), text(t), canonical(expression(t)), json.dumps(t)))
    refuse(bool(terms), 'the grammar admits no piece within its size bound (' + str(bound) + ' nodes); nothing to '
                        'judge')
    width = max(3, len(str(len(terms) - 1)))
    return [{'id': 't' + str(i).zfill(width), 'text': text(t), 'size': nodes(expression(t)),
             'expression': expression(t)} for i, t in enumerate(terms)]


# --- admission ---------------------------------------------------------------------------------------------------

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
        refuse(type(table) is dict and set(table) == set(cases),
               'case constant ' + constant + ' needs one value for every declared case and no other')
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


def slot_label(slot):
    """The slot's name in results; the one-slot form has no name."""
    return slot


def factor_text(case, slot):
    return case if slot is None else case + '/' + slot


def admit(path):
    path = Path(path)
    raw = read_bytes(path)
    request = loads(raw.decode('utf-8'))
    refuse(type(request) is dict and request.get('schema') in {REQUEST, PREVIOUS_REQUEST},
           'unsupported search request schema')
    refuse(request['schema'] == REQUEST, 'request schema ' + PREVIOUS_REQUEST + ' has no replay_budget_work, so its '
           'replays would use budget_work at values the search never judged; give ' + REQUEST + ' with '
           'replay_budget_work {value, reason} (docs/zal/SHIFT_SEARCH.md)')
    keys(request, {'schema', 'id', 'base', 'decoder', 'grammar', 'values', 'budget_work', 'replay_budget_work',
                   'machine_row_allowance', 'card_allowance', 'replay_allowance'},
         {'case_constants', 'dead_case_stop', 'enumeration_allowance'}, where='shift search request')
    name(request['id'], 'search identity')
    keys(request['base'], {'path', 'sha256'}, where='base family card')
    base_path = path.parent / request['base']['path']
    base_raw = read_bytes(base_path)
    refuse(sha(base_raw) == request['base']['sha256'], 'base family card digest mismatch')
    base = loads(base_raw.decode('utf-8'))
    refuse(type(base) is dict and 'decoder' not in base, 'the base family card must declare no decoder')
    required = check_obligations(base)                 # before any admission that could accept other obligations
    document, source = cards.admit(base, base_path.parent)
    parameters = dict(source.parameters)
    admit_base_programs(document, parameters, base_path.parent)
    refuse(len(source.parameters) == 1, 'search needs a family with exactly one parameter (the cost binding is its '
                                        'largest judged value)')
    decoder = request['decoder']
    keys(decoder, {'interface', 'skeleton', 'cases'}, {'slots'}, where='search decoder')
    refuse(decoder['interface'] in {"g: D x Y' -> Y", "g: Y' -> Y"}, 'unsupported decoder interface')
    refuse(decoder['interface'] == "g: D x Y' -> Y", 'the case split reads x, so the decoder must read x')
    cases = decoder['cases']
    refuse(type(cases) is list and bool(cases) and all(type(c) is str and c for c in cases)
           and len(set(cases)) == len(cases), 'cases must be distinct nonempty strings')
    if 'slots' in decoder:
        slots = decoder['slots']
        refuse(type(slots) is list and bool(slots) and all(type(s) is str and s for s in slots)
               and len(set(slots)) == len(slots), 'slots must be distinct nonempty strings')
        slots = tuple(slots)
        # Slot attribution compares each field of the decoded answer with the source answer, which is sound only
        # when every decoded answer must equal it (C1) and is decided per input (SHIFT_SEARCH.md, the proof).
        refuse('C1' in required, 'slot holes need C1 (strength exact or sound-for-yes): a slot is judged by '
                                 'comparing its field of the decoded answer with the source answer')
        refuse(operations(decoder['skeleton']) <= LOOP_FREE | {HOLE}, 'the slot skeleton must be loop-free')
    else:
        slots = (None,)
    refuse(not constants_of(decoder['skeleton']), 'the skeleton may not read a per-case constant; pieces do')
    split, field_of = check_skeleton(decoder['skeleton'], cases, slots)
    constants = (admit_case_constants(request['case_constants'], cases) if 'case_constants' in request else
                 {k: {} for k in cases})
    bound = scopes(decoder['skeleton'])
    plain = fill(decoder['skeleton'], {hole: ['const', None] for hole in bound})
    free_variables(plain)  # Retain the named malformed-variable diagnostic of the search surface.
    compile_term(plain, parameters, {'x', 'z'})
    shift_cases.admit(shift_family.bind_case_split(split, parameters))
    card_allowance = named_value(request['card_allowance'], 'card allowance')
    grammar = request['grammar']
    slot_grammars = {slot: grammar for slot in slots}
    if slots != (None,):
        refuse(type(grammar) is dict, 'piece grammar must be an object')
        if 'slots' in grammar:
            keys(grammar, {'slots'}, where='slot grammars')
            refuse(type(grammar['slots']) is dict and set(grammar['slots']) == set(slots),
                   'slot grammars need one grammar for every declared slot and no other')
            slot_grammars = grammar['slots']
    pieces = {slot: admit_grammar(slot_grammars[slot], card_allowance, parameters,
                                  [({'x', 'z'} | bound[k, slot], constants[k]) for k in cases])
              for slot in slots}
    files, snapshots = snapshot_values(path, request['values'], source)
    skeleton_nodes = nodes(decoder['skeleton'])
    largest = skeleton_nodes + len(cases) * sum(max(p['size'] for p in pieces[s]) for s in slots)
    bound = base['semantic_bound']['steps']
    if slots != (None,):
        # With slots one evaluation visits a piece of every slot, so a step bound below the largest decoder could
        # fault only in combination; the node count bounds the steps of loop-free terms.
        refuse(bound >= largest, 'with slot holes the base semantic bound (' + str(bound) + ' steps) must cover the '
               'largest decoder of the grammars (' + str(largest) + ' nodes)')
    dead_stop = admit_dead_case_stop(request['dead_case_stop']) if 'dead_case_stop' in request else False

    if 'enumeration_allowance' in request:
        named_value(request['enumeration_allowance'], 'enumeration allowance')
    judge.admit_machine_row_allowance(named_value(request['machine_row_allowance'], 'machine row allowance'))

    if slots == (None,):
        longest = '-'.join(pieces[None][-1]['id'] for _ in cases)
    else:
        probes = max(map(len,pieces.values()))
        designs = min(named_value(request['replay_allowance'], 'replay allowance'),
                      math.prod(len(pieces[s]) for _ in cases for s in slots))
        longest = max(('card'+str(probes-1),'replay'+str(designs-1)),key=len)
    name(request['id']+'-'+longest, 'generated family identity')
    return {'path': path, 'raw': raw, 'request': request, 'base_path': base_path, 'base_raw': base_raw,
            'document': document, 'source': source, 'split': split, 'slots': slots, 'field_of': field_of,
            'pieces': pieces, 'files': files, 'snapshots': snapshots, 'required': required, 'constants': constants,
            'skeleton_nodes': skeleton_nodes, 'largest_decoder_nodes': largest, 'dead_case_stop': dead_stop,
            'budget_work': named_value(request['budget_work'], 'budget work'),
            'replay_budget_work': named_value(request['replay_budget_work'], 'replay budget work'),
            'machine_row_allowance': named_value(request['machine_row_allowance'], 'machine row allowance'),
            'card_allowance': card_allowance,
            'replay_allowance': named_value(request['replay_allowance'], 'replay allowance')}


def snapshot_values(path, values, source):
    """Admit the three value files and take one snapshot of each for the whole search: every card and replay is
    judged on these bytes, and every packet is checked against them (a file edited between cards would otherwise
    change what is judged). Replays must cover every judged held-out value."""
    keys(values, {'development', 'held_out', 'replay_held_out'}, where='search values')
    files = {role: Path(path).parent / values[role] for role in values}
    snapshots = shift_family.read_value_snapshots(files, source)
    development, held, replay_held = (snapshots[role].bindings for role in ('development', 'held_out', 'replay_held_out'))
    # A Found and its work agreement are claimed at each judged value.
    missing = [b for b in held if b not in replay_held]
    refuse(not missing, 'replay values must cover every judged value: held-out binding(s) ' + ', '.join(missing) +
           ' not in replay_held_out')
    refuse(not set(development).intersection(held + replay_held), 'development and held-out parameter bindings overlap')
    return files, snapshots


def joint(path):
    """True when the request names the joint encoder-decoder schema (shift_joint.py), dispatched before admission."""
    try:
        value = loads(read_bytes(Path(path)).decode('utf-8'))
    except (ValueError, OSError, UnicodeDecodeError):
        return False                                   # admit() refuses it by name
    return type(value) is dict and value.get('schema') == JOINT_REQUEST


def factors(admitted):
    return [(k, s) for k in admitted['split']['cases'] for s in admitted['slots']]


def card_document(admitted, chosen, label):
    """The whole family card of one decoder: the base card with the skeleton filled by the chosen pieces, each with
    its case's constants substituted."""
    document = loads(admitted['base_raw'].decode('utf-8'))
    for side in ('source', 'target'):
        document[side]['path'] = str((admitted['base_path'].parent / document[side]['path']).absolute())
    expression = fill(admitted['request']['decoder']['skeleton'],
                      {f: piece['expression'] for f, piece in chosen.items()}, admitted['constants'])
    document['id'] = admitted['request']['id'] + '-' + (label or '-'.join(chosen[f]['id'] for f in factors(admitted)))
    document['decoder'] = {'interface': admitted['request']['decoder']['interface'],
                           'program': {'schema': program.PROFILE, 'expression': expression}}
    return document


def card(admitted, chosen, card_dir, label=None):
    document = card_document(admitted, chosen, label)
    data = (canonical(document) + '\n').encode('utf-8')
    card_dir.mkdir(parents=True, exist_ok=True)
    target = card_dir / (document['id'] + '.json')
    need(not target.exists(), 'search card exists already: ' + str(target))
    target.write_bytes(data)
    need(cards.expression_nodes(document['decoder']['program'])
         == nodes(admitted['request']['decoder']['skeleton']) + sum(p['size'] for p in chosen.values()),
         'decoder size is not the skeleton plus the pieces')
    return target, sha(data)


# --- the evaluation algebras (pure; no judge calls) --------------------------------------------------------------

def piece_verdict(case, instances):
    """'wrong' if the judge found a failing input of this case at some binding; 'correct' if every instance was
    judged to completion with a completed case report and this case has no failing input; else 'unresolved'."""
    return factor_verdict(case, None, instances)[0]


def factor_verdict(case, field, instances, *, attributed=False):
    """(verdict, cause) of the piece that filled (case, slot) on one card, from the judge's per-case report.

    - wrong by a decoder-independent obligation: a failing input of the case on encoder, C2 or nonvacuity, or, with
      declared fields and one source answer per input, a decoded answer that differs from the source answer at no
      slot field; every card of the product fails there, whatever pieces fill the case;
    - wrong: with slot attribution (`attributed`), a failing input of the case whose decoded answer differs at this
      slot's field; otherwise any failing input of the case;
    - correct: every instance completed with a completed case report and no such failing input, and (attributed)
      no decoder fault that hides the fields;
    - otherwise unresolved."""
    resolved, independent, dependent = True, None, None
    for instance in instances:
        report = instance.get('case_report')
        if report is None or not report.get('cases'):
            resolved = False
            continue
        entry = next((e for e in report['cases'] if e['case'] == case), None)
        need(entry is not None, 'native case labels omit ' + str(case))
        bindings = instance.get('bindings')
        for obligation in DECODER_INDEPENDENT:
            failure = entry['failures'].get(obligation)
            if failure is not None and failure['first'] is not None and independent is None:
                independent = {'kind': INDEPENDENT, 'obligation': obligation, 'bindings': bindings,
                               'witness': failure['first']}
        fields = entry.get('fields')
        single = fields is not None and fields['source_answers_not_one'] == 0
        required = (instance.get('obligations') or {}).get('required', ())
        if 'C1' in required and single and fields['outside']['first'] is not None and independent is None:
            independent = {'kind': INDEPENDENT, 'obligation': 'C1', 'field': 'outside every slot',
                           'bindings': bindings, 'witness': fields['outside']['first']}
        if attributed:
            if not single:
                resolved = False
            else:
                hit = fields['differs'][canonical(field)]
                if hit['first'] is not None and dependent is None:
                    dependent = {'kind': DEPENDENT, 'obligation': 'C1', 'field': field, 'bindings': bindings,
                                 'witness': hit['first']}
                elif fields['unattributed']['first'] is not None:
                    resolved = False
        else:
            failed = [(o, v) for o, v in sorted(entry['failures'].items()) if v['first'] is not None]
            if failed and dependent is None:
                dependent = {'kind': DEPENDENT, 'obligation': failed[0][0], 'bindings': bindings,
                             'witness': failed[0][1]['first']}
        if instance['verdict'] == 'Unknown' or not report['completed'] or instance.get('unresolved_obligations'):
            # A global unresolved obligation (vacuous:C2 on a completed enumeration) holds for every card at that
            # binding, so no decoder of the product is Found there, whatever its local failures.
            resolved = False
    if independent is not None or dependent is not None:
        return 'wrong', independent or dependent
    return ('correct' if resolved else 'unresolved'), None


def dominates(a, b):
    return a[0] <= b[0] and a[1] <= b[1] and (a[0] < b[0] or a[1] < b[1])


def front(points):
    """Non-dominated items of [(point, payload)]; ties kept."""
    return [(point, item) for point, item in points if not any(dominates(other, point) for other, _ in points)]


def folds(correct, size, work, skeleton, shared, pareto=True):
    """exists, syntactic count, smallest (tropical) and Pareto (size, work) over the product of correct pieces.

    correct[f]: correct piece ids of factor f (a case, or a (case, slot)); size[f][p]; work[f][p]: piece p's
    verification work on factor f at the cost binding; shared: the work outside every case at that binding. Pareto
    is computed per factor and combined by Minkowski sum, which is exact because size and work are both sums over
    the factors; with slots work is not a sum over slots (the judge reports it per case), so pareto=False.
    """
    order = list(correct)
    exists = all(correct[f] for f in order)
    count = 1
    for f in order:
        count *= len(correct[f])
    if not exists:
        return {'exists': False, 'syntactic_count': 0, 'smallest': None, 'pareto': []}
    minima = {f: min(size[f][p] for p in correct[f]) for f in order}
    argmin = [[p for p in correct[f] if size[f][p] == minima[f]] for f in order]
    smallest = {'size': skeleton + sum(minima.values()),
                'decoders': [list(d) for d in itertools.product(*argmin)]}
    if not pareto:
        return {'exists': True, 'syntactic_count': count, 'smallest': smallest, 'pareto': None}
    fronts = [front([((size[f][p], work[f][p]), p) for p in correct[f]]) for f in order]
    combined = {}
    for choice in itertools.product(*fronts):
        point = (skeleton + sum(pt[0] for pt, _ in choice), shared + sum(pt[1] for pt, _ in choice))
        combined.setdefault(point, []).append([p for _, p in choice])
    kept = front([(point, None) for point in combined])
    pareto = [{'size': point[0], 'work': point[1], 'decoders': combined[point]} for point, _ in sorted(kept)]
    return {'exists': True, 'syntactic_count': count, 'smallest': smallest, 'pareto': pareto}


def distinct_functions(correct, digests):
    """Product over the factors of the number of distinct output digests (at every judged binding) among correct
    pieces: the number of distinct decoder functions on the judged domain."""
    total = 1
    per_factor = {}
    for f, ids in correct.items():
        per_factor[f] = len({digests[f][p] for p in ids})
        total *= per_factor[f]
    return total, per_factor


def budget_need(shared, work, cases):
    """Per binding: the largest verification work of any card of the whole product (every piece in every case)."""
    return {binding: shared[binding] + sum(max(work[binding][k].values()) for k in cases) for binding in shared}


def function_groups(decoders, keys_of):
    """Chosen decoders grouped by their vector of per-factor output digests at the judged bindings, in order; the
    first decoder of each group represents it."""
    groups = {}
    for decoder in decoders:
        groups.setdefault(keys_of(decoder), []).append(decoder)
    return list(groups.values())


# --- the plan (no judge calls) -----------------------------------------------------------------------------------

def declared_rows(model):
    """The declared input tuples of a finite state machine instance: one decision row each (behavior2 admission,
    the same product the parser bounds by MAX_TUPLES)."""
    configurations = len(model.states)
    for item in getattr(model, 'variables', ()):
        configurations *= item.high - item.low + 1
    tuples = configurations * len(model.events) * 2 ** len(model.facts)
    for item in getattr(model, 'inputs', ()):
        tuples *= item.high - item.low + 1
    return tuples


def endpoint_rows(admitted, bindings_list):
    """Count declared rows using the same pinned endpoint forms as the family judge."""
    document, base = admitted['document'], admitted['base_path'].parent
    target = document['target']
    target_template = None
    concrete_rows = 0  # problem-card targets do not consume a machine-row allowance
    if target['kind'] == cards.TEMPLATE_KIND:
        target_template = cards.template(target, base)
    elif target['kind'] == 'zal-model':
        _, snapshots = judge.verify_statement(target, base)
        concrete_rows = declared_rows(judge.parse_machine(target, snapshots[0][1]))
    return {
        canonical(bindings): max(
            declared_rows(cards.bound_bindings(admitted['source'], bindings)),
            declared_rows(cards.bound_bindings(target_template, bindings)) if target_template else concrete_rows)
        for bindings in bindings_list
    }


def plan_path(path):
    """Admit the request, enumerate each slot's grammar and derive the case split; judge nothing."""
    if joint(path):
        import shift_joint
        return shift_joint.plan_path(path)
    admitted = admit(path)
    request, pieces, slots = admitted['request'], admitted['pieces'], admitted['slots']
    count = {slot_label(s) if s is not None else '': len(pieces[s]) for s in slots}
    values = {role: snapshot.values() for role, snapshot in admitted['snapshots'].items()}
    document = admitted['document']
    rows = endpoint_rows(admitted, (b for bindings_list in values.values() for b in bindings_list))
    encoder_nodes = cards.expression_nodes(document['encoder'])
    smallest_possible = admitted['skeleton_nodes'] + len(admitted['split']['cases']) * sum(
        min(p['size'] for p in pieces[s]) for s in slots)
    needed_rows = max(rows.values())
    needed_bound = max(encoder_nodes, admitted['largest_decoder_nodes'])
    return {
        'schema': PLAN, 'status': 'planned', 'authority': 'none', 'judged': 'nothing',
        'request': {'path': str(admitted['path'].absolute()), 'sha256': sha(admitted['raw'])},
        'case_split': admitted['split'],
        'cases': admitted['split']['cases'], 'slots': [s for s in slots if s is not None],
        'slot_fields': {s: admitted['field_of'][s] for s in slots if s is not None},
        'attribution': 'per slot field' if slots != (None,) else 'per case',
        'pieces': count,
        'by_size': {(s or ''): {str(z): sum(1 for p in pieces[s] if p['size'] == z)
                                for z in sorted({p['size'] for p in pieces[s]})} for s in slots},
        'cards': max(len(pieces[s]) for s in slots),
        'cards_reason': 'card i puts piece i of each slot grammar in every (case, slot): max over slots of the '
                        'grammar count',
        'skeleton_nodes': admitted['skeleton_nodes'],
        'smallest_possible_decoder_nodes': smallest_possible,
        'largest_decoder_nodes': admitted['largest_decoder_nodes'],
        'allowances': {
            'card_allowance': {'needed': max(len(pieces[s]) for s in slots),
                               'declared': admitted['card_allowance']},
            'semantic_bound': {'needed': needed_bound, 'declared': document['semantic_bound']['steps'],
                               'reason': 'the larger of the encoder and the largest decoder node count; loop-free '
                                         'terms take at most one step per node'},
            'machine_row_allowance': {'needed': needed_rows, 'declared': admitted['machine_row_allowance'],
                                      'per_binding': rows,
                                      'reason': 'the larger declared input-tuple count of the machine endpoints '
                                                'at each listed value (one decision row per tuple)'},
            'replay_allowance': {'needed_at_least': 1, 'declared': admitted['replay_allowance'],
                                 'reason': 'one replay per distinct function among the chosen decoders, known only '
                                           'after judging; with C1 required and one source answer per input every '
                                           'correct decoder computes the source answer at the judged values, so one'},
            'budget_work': {'needed': None, 'declared': admitted['budget_work'],
                            'reason': 'not known before judging: the search measures every product card from the '
                                      "judge's per-case work and blocks a budget that could bind"},
            'replay_budget_work': {'needed': None, 'declared': admitted['replay_budget_work'],
                                   'reason': 'not known before the replays: a replay stopped by it is Unknown, '
                                             'never Found'}},
        'dead_case_stop': admitted['dead_case_stop'],
        'values': {role: [b for b in v] for role, v in values.items()},
    }


# --- the search --------------------------------------------------------------------------------------------------

def search_path(path, *, out, _judge=None):
    if joint(path):
        import shift_joint
        return shift_joint.search_path(path, out=out, _judge=_judge)
    started = time.monotonic()
    admitted, verifier = kernel.prepare_search(admit, path)
    out = shift_family.new_destination(out)
    request, split, pieces, slots = admitted['request'], admitted['split'], admitted['pieces'], admitted['slots']
    cases = split['cases']
    order = factors(admitted)
    budget = admitted['budget_work']
    allowance = admitted['machine_row_allowance']
    attributed = slots != (None,)
    field_of = admitted['field_of']
    out.mkdir(parents=True)
    snapshots = admitted['snapshots']
    published = {}
    files = shift_family.stage_values(out, snapshots)
    dev_snapshot, held_snapshot, replay_snapshot = (snapshots[role] for role in
                                                     ('development', 'held_out', 'replay_held_out'))
    confirmation = shift_family.RefutationReplays(
        dev_snapshot.bindings + held_snapshot.bindings, admitted['replay_budget_work'], request['replay_budget_work']['reason'],
        allowance)
    (out / 'pieces.json').write_text(cards.exchange_text({
        'schema': PIECES, 'slots': [{'slot': s, 'pieces': pieces[s]} for s in slots],
        'case_constants': admitted['constants']}), encoding='utf-8')
    (out / 'case-split.json').write_text(cards.exchange_text(split), encoding='utf-8')
    by_id = {s: {p['id']: p for p in pieces[s]} for s in slots}
    position = {s: {p['id']: i for i, p in enumerate(pieces[s])} for s in slots}
    total_cards = max(len(pieces[s]) for s in slots)
    records = []
    judge_seconds = 0.0
    verdicts = {f: {} for f in order}
    causes = {f: {} for f in order}
    dead = {}
    stopped = None
    refused = None
    for index in range(total_cards):
        # Card i puts piece i of each slot's grammar in every (case, slot); a slot with fewer pieces repeats its
        # first piece, whose own verdict was decided on card 0.
        chosen = {(k, s): pieces[s][index] if index < len(pieces[s]) else pieces[s][0] for k, s in order}
        label = None if not attributed else 'card' + str(index).zfill(len(str(total_cards - 1)))
        target, card_sha = card(admitted, chosen, out / 'cards', label)
        t0 = time.monotonic()
        result = shift_family.checked_family(
            _judge, target, card_sha, development=files['development'], held_out=files['held_out'],
            published=published, snapshots=(dev_snapshot, held_snapshot), budget_work=budget, machine_row_allowance=allowance,
            out=out / 'runs' / str(index), witness_mode='cases', case_split=split)
        judge_seconds += time.monotonic() - t0
        instances = result['development'] + result['held_out']
        records.append({'index': index, 'chosen': {f: chosen[f]['id'] for f in order}, 'card': str(target),
                        'card_sha256': card_sha, 'status': result['status'], 'instances': instances})
        if attributed:
            for instance in instances:
                for entry in (instance.get('case_report') or {}).get('cases') or []:
                    fields = entry.get('fields')
                    if fields is not None and fields['source_answers_not_one']:
                        refused = refused or {
                            'reason': 'slot attribution needs a source relation with one answer per input; the '
                                      'judge reported ' + str(fields['source_answers_not_one']) + ' input(s) of '
                                      'case ' + entry['case'] + ' with no or several source answers at ' +
                                      canonical(instance['bindings']),
                            'card': str(target), 'bindings': instance['bindings']}
            if refused:
                break
        for k, s in order:
            if index >= len(pieces[s]):
                continue
            verdict, cause = factor_verdict(k, field_of[s] if attributed else None, instances, attributed=attributed)
            piece = pieces[s][index]['id']
            verdicts[(k, s)][piece] = verdict
            causes[(k, s)][piece] = cause
            if cause is not None and cause['kind'] == INDEPENDENT and k not in dead:
                dead[k] = {**cause, 'card': index, 'card_path': str(target), 'card_sha256': card_sha,
                           'piece': piece, 'slot': s}
        if admitted['dead_case_stop'] and dead:
            stopped = index
            break
    judged_seconds = judge_seconds
    judged_cards = len(records)
    bindings = list(dev_snapshot.bindings + held_snapshot.bindings)
    parameter = next(iter(loads(bindings[0])))
    development = dev_snapshot.bindings
    cost_binding = max(bindings, key=lambda b: loads(b)[parameter])
    # Pieces never judged because the search stopped: wrong on a dead case by the obligation that killed it (every
    # card of the product fails there), not judged on a live case.
    for k, s in order:
        for piece in pieces[s]:
            if piece['id'] in verdicts[(k, s)]:
                continue
            if k in dead:
                verdicts[(k, s)][piece['id']] = 'wrong'
                causes[(k, s)][piece['id']] = {'kind': INDEPENDENT, 'inferred': True, 'decided_by': {
                    key: dead[k][key] for key in ('card', 'card_path', 'card_sha256', 'obligation', 'bindings',
                                                  'witness')}}
            else:
                verdicts[(k, s)][piece['id']] = 'not-judged'
    development_correct = {f: [] for f in order}
    work = {b: {k: {} for k in cases} for b in bindings}
    digests = {f: {} for f in order}
    shared = {b: set() for b in bindings}
    for record in records:
        for k, s in order:
            piece = record['chosen'][(k, s)]
            if record['index'] >= len(pieces[s]):
                continue
            development_instances = [i for i in record['instances'] if canonical(i['bindings']) in development]
            if factor_verdict(k, field_of[s] if attributed else None, development_instances,
                              attributed=attributed)[0] == 'correct':
                development_correct[(k, s)].append(piece)
            digests[(k, s)][piece] = tuple(digest_of(i, k, field_of[s] if attributed else None)
                                           for i in record['instances'])
        for instance in record['instances']:
            report = instance.get('case_report') or {}
            binding = canonical(instance['bindings'])
            if report.get('completed'):
                shared[binding].add(report['shared_work'])
                for entry in report['cases']:
                    work[binding][entry['case']][record['index']] = entry['work']
    correct = {f: [p for p in verdicts[f] if verdicts[f][p] == 'correct'] for f in order}
    unresolved = {f: [p for p in verdicts[f] if verdicts[f][p] == 'unresolved'] for f in order}
    not_judged = {f: [p for p in verdicts[f] if verdicts[f][p] == 'not-judged'] for f in order}
    blocked, not_blocking = [], []
    budget_stops = [
        {'card': r['index'], 'bindings': i['bindings']}
        for r in records for i in r['instances']
        if 'verification-budget-exhausted' in (i.get('unresolved_obligations') or [])
    ]
    if budget_stops:
        blocked.append('budget-stopped')
    if refused:
        blocked.append('source-not-one-answer-per-input')
    if any(unresolved.values()):
        (not_blocking if dead else blocked).append('unresolved-pieces')
    global_unresolved = sorted({o + ' at ' + canonical(i['bindings']) for r in records for i in r['instances']
                                for o in (i.get('unresolved_obligations') or []) if o.startswith('vacuous:')})
    if global_unresolved:
        (not_blocking if dead else blocked).append('judge-unresolved: ' + '; '.join(global_unresolved))
    if any(len(values) > 1 for values in shared.values()):
        blocked.append('shared-work-differs-between-cards')
    need_by_binding = None
    combined_work = {b: max((i['work'] for r in records for i in r['instances']
                             if canonical(i['bindings']) == b and i['work'] is not None), default=None)
                     for b in bindings}
    budget_check = None
    unmeasured = sorted({b for b in bindings for k in cases for r in records if r['index'] not in work[b][k]})
    if unmeasured and not dead:
        # A card stopped by the budget leaves its pieces' work unmeasured at that binding, so no bound over the
        # product can be certified there, even when those pieces are wrong elsewhere.
        blocked.append('budget-not-measured-for-every-piece: ' + ', '.join(unmeasured))
    if not blocked and not dead:
        shared_one = {b: next(iter(v)) for b, v in shared.items()}
        if attributed:
            # The judge reports work per case, not per slot. With every piece visited once per decoding (each slot
            # dispatch sits at one record field) and one work unit per visited term, a case's work on a card is a
            # fixed part plus one part per slot, each at most that case's largest work on any judged card; so every
            # product card's case work is at most (number of slots) x that largest work.
            need_by_binding = {b: shared_one[b] + sum(len(slots) * max(work[b][k].values()) for k in cases)
                               for b in bindings}
            rule = ('upper bound: shared work plus, per case, the number of slots times the largest work of that '
                    'case on any judged card (work is reported per case, not per slot)')
        else:
            need_by_binding = {b: shared_one[b] + sum(max(work[b][k].values()) for k in cases) for b in bindings}
            rule = 'exact: shared work plus, per case, the largest work of any piece on that case'
        budget_check = {'values': sorted(loads(b)[parameter] for b in bindings), 'rule': rule}
        if any(n > budget for n in need_by_binding.values()):
            blocked.append('budget-could-bind')
    elif dead:
        not_blocking.append('budget-could-bind: not checked; the folds are decided by a dead case')
    size = {f: {p['id']: p['size'] for p in pieces[f[1]]} for f in order}
    skeleton = admitted['skeleton_nodes']
    evaluation = None
    replays, not_replayed = [], []
    chosen_set = []
    replay_seconds = 0.0
    if not blocked:
        if dead:
            evaluation = {'exists': False, 'syntactic_count': 0, 'smallest': None, 'pareto': [] if not attributed
                          else None}
        else:
            shared_cost = next(iter(shared[cost_binding]))
            case_work = {f: {p: work[cost_binding][f[0]][position[f[1]][p]] for p in correct[f]}
                         for f in order} if not attributed else None
            evaluation = folds(correct, size, case_work, skeleton, shared_cost, pareto=not attributed)
        evaluation['syntactic_count_unit'] = 'labelled grammar choices'
        if dead or not evaluation['exists']:
            evaluation['decoder_expression_count'] = 0
            evaluation['distinct_function_count'] = 0
            evaluation['distinct_functions_per_factor'] = None
        else:
            distinct, per_factor = distinct_functions(correct, digests)
            evaluation['distinct_function_count'] = distinct
            expressions = 1
            for k, s in order:
                expressions *= len({digest(substitute(by_id[s][p]['expression'], admitted['constants'][k]))
                                    for p in correct[(k, s)]})
            evaluation['decoder_expression_count'] = expressions
            evaluation['distinct_functions_per_factor'] = [{'case': k, 'slot': s, 'count': per_factor[(k, s)]}
                                                           for k, s in order]
        if evaluation['exists']:
            seen = set()
            for decoder in evaluation['smallest']['decoders'] + [d for point in (evaluation['pareto'] or [])
                                                                  for d in point['decoders']]:
                if tuple(decoder) not in seen:
                    seen.add(tuple(decoder)); chosen_set.append(decoder)
            groups = function_groups(chosen_set, lambda d: tuple(digests[f][p] for f, p in zip(order, d)))
            if len(groups) > admitted['replay_allowance']:
                blocked.append('replay-allowance-below-distinct-functions')
    if not blocked and chosen_set:
        replay_budget = admitted['replay_budget_work']
        for number, group in enumerate(groups):
            decoder = group[0]
            selection = {f: by_id[f[1]][p] for f, p in zip(order, decoder)}
            target, card_sha = card(admitted, selection, out / 'replay-cards',
                                    None if not attributed else 'replay' + str(number))
            t0 = time.monotonic()
            result = shift_family.checked_family(
                _judge, target, card_sha, development=files['development'], held_out=files['replay_held_out'],
                published=published, snapshots=(dev_snapshot, replay_snapshot), budget_work=replay_budget, machine_row_allowance=allowance,
                out=out / 'replays' / str(number), witness_mode='first-k', witnesses=REPLAY_WITNESSES)
            replay_seconds += time.monotonic() - t0
            judged = {}
            for instance in result['development'] + result['held_out']:
                binding = canonical(instance['bindings'])
                predicted = None
                if binding in work and binding in shared and not attributed:
                    predicted = next(iter(shared[binding])) + sum(
                        work[binding][k][position[s][p]] for (k, s), p in zip(order, decoder))
                judged[binding] = {'verdict': instance['verdict'], 'work': instance['work'], 'predicted': predicted,
                                   'judged_in_search': binding in work}
            # Found needs a Found replay at every judged binding (and, with one hole per case, work equal to the
            # factorised prediction there); replay-only bindings need a Found replay.
            agrees = result['status'] == 'Found' and all(b in judged for b in bindings) and all(
                v['verdict'] == 'Found' and (attributed or not v['judged_in_search'] or v['predicted'] == v['work'])
                for v in judged.values())
            replays.append({'decoder': decoder, 'pieces': texts(order, decoder, by_id),
                            'nodes': skeleton + sum(size[f][p] for f, p in zip(order, decoder)),
                            'card': str(target), 'card_sha256': card_sha, 'status': result['status'],
                            'scope': result['scope'], 'bindings': judged, 'agrees': agrees,
                            'represents': len(group)})
            for other in group[1:]:
                not_replayed.append({'decoder': other, 'pieces': texts(order, other, by_id),
                                     'status': NOT_REPLAYED, 'same_function_as': decoder})
        if not all(r['agrees'] for r in replays):
            blocked.append('replay-disagrees')
    # Per-case refutations: checker-decided negatives scoped to the case, the slot and the binding.
    refutations = []
    for record in records:
        for instance in record['instances']:
            report = instance.get('case_report') or {}
            for entry in report.get('cases') or []:
                failed = {o: v for o, v in entry['failures'].items() if v['first'] is not None}
                if not failed:
                    continue
                for s in slots:
                    if record['index'] >= len(pieces[s]):
                        continue
                    piece = by_id[s][record['chosen'][(entry['case'], s)]]
                    verdict, cause = factor_verdict(entry['case'], field_of[s] if attributed else None, [instance],
                                                    attributed=attributed)
                    if verdict != 'wrong':
                        continue
                    refutations.append({
                        'schema': REFUTATION, 'kind': 'counterexample', 'decided_by': 'shift_check witness-mode cases',
                        'scope': {'case': entry['case'], 'slot': s, 'bindings': instance['bindings'],
                                  'request_sha256': sha(admitted['raw']), 'base_sha256': request['base']['sha256'],
                                  'skeleton_sha256': digest(request['decoder']['skeleton']),
                                  'case_split_sha256': digest(split),
                                  'case_constants_sha256': digest(admitted['constants'])},
                        'piece': {'id': piece['id'], 'text': piece['text'], 'sha256': digest(piece['expression'])},
                        'cause': cause,
                        'card': {'path': record['card'], 'sha256': record['card_sha256']},
                        'evidence': str(out / 'runs' / str(record['index']) / instance['artifacts'] / 'evidence.json'),
                        'complete_counts': report.get('completed', False),
                        'failures': failed,
                        **({'fields': entry['fields']} if attributed and 'fields' in entry else {}),
                        'statement': 'piece ' + piece['id'] + ' is wrong on case ' + entry['case'] +
                                     ('' if s is None else ' in slot ' + s) + ' at ' +
                                     canonical(instance['bindings']) + ': ' + (
                                         'the judge found a failing input of this case' if not attributed else
                                         'the judge found a failing input of this case whose decoded answer differs '
                                         'at this slot field' if cause['kind'] == DEPENDENT else
                                         'the judge found a failing input of this case on an obligation that does '
                                         'not depend on the decoder')})
    refutation = None
    if not blocked and not evaluation['exists']:
        if dead:
            case, cause = next(iter(dead.items()))
            decisive = [r for r in refutations
                        if r['scope']['case'] == case and r['scope']['slot'] == cause['slot']
                        and r['cause']['bindings'] == cause['bindings'] and r['cause']['kind'] == INDEPENDENT
                        and r['card']['path'] == cause['card_path']][:1]  # one independent failure rules out every piece
        else:
            case, slot = next(f for f in order if not correct[f])
            # An empty factor rules out the product only when every piece of the factor has a witness.
            by_piece = {}
            for r in refutations:
                if r['scope']['case'] == case and r['scope']['slot'] == slot:
                    by_piece.setdefault(r['piece']['id'], r)
            decisive = list(by_piece.values()) if by_piece.keys() == by_id[slot].keys() else []
        if not decisive or not confirm_refutation(
                decisive, confirmation=confirmation, split=split, attributed=attributed, field_of=field_of):
            blocked.append(confirmation.blocked)
        else:
            first = decisive[0]
            refutation = {'case': first['scope']['case'], 'slot': first['scope']['slot'],
                          'bindings': first['scope']['bindings'], 'obligation': first['cause']['obligation'],
                          'witness': first['cause']['witness'], 'evidence': first['evidence'],
                          'confirmed_witnesses': len(decisive), **confirmation.receipt_pins(first['evidence'])}
    with (out / 'refutations.jsonl').open('w', encoding='utf-8') as stream:
        for row in refutations:
            line = canonical(row)
            need(len(line.encode('utf-8')) + 1 <= MAX_BYTES, 'refutation exceeds the exchange bound')
            stream.write(line + '\n')
    status, kernel_cost, problem = ('Unknown', kernel.Replay().costs(), None) if blocked else verifier.decide(
        out, replays, enumerate_all=refutation is not None)
    if verifier.enumeration is not None:
        refutation = verifier.enumeration['witnesses'][0] if status == 'Refuted' else None
    if problem:
        blocked.append(problem)
        refutation = None
    if blocked:
        status, answer = 'Unknown', 'blocked: ' + ', '.join(blocked)
        # No fold is a claim unless every check passed: a blocked packet publishes none.
        evaluation = None
        if refused:
            answer = 'refused: ' + refused['reason']
    elif refutation is not None:
        if dead:
            answer = 'none in this grammar: case(s) ' + ', '.join(k for k in cases if k in dead) + \
                     ' dead by an obligation that does not depend on the decoder (' + '; '.join(
                         k + ': ' + describe(dead[k], parameter) for k in cases if k in dead) + ')'
        else:
            answer = 'none in this grammar: no correct piece for ' + ', '.join(
                factor_text(k, s) for k, s in order if not correct[(k, s)])
    else:
        answer = 'found and replayed'
    values = sorted({loads(b)[parameter] for b in bindings})
    replay_values = sorted({loads(b)[parameter] for r in replays for b in r['bindings']})
    replay_only = sorted({loads(b)[parameter] for r in replays for b, v in r['bindings'].items()
                          if not v['judged_in_search']})

    def factor_entry(k, s):
        f = (k, s)
        return {'correct': [{'id': p, 'text': by_id[s][p]['text'], 'size': by_id[s][p]['size']} for p in correct[f]],
                'correct_count': len(correct[f]),
                'correct_on_development': len(development_correct[f]),
                'wrong_count': sum(1 for v in verdicts[f].values() if v == 'wrong'),
                'wrong_by_decoder_independent_obligation': sum(
                    1 for p, v in verdicts[f].items() if v == 'wrong' and causes[f][p]['kind'] == INDEPENDENT),
                'inferred_wrong': sum(1 for p in verdicts[f] if (causes[f].get(p) or {}).get('inferred')),
                'unresolved': unresolved[f], 'not_judged': len(not_judged[f])}

    per_case = {}
    for k in cases:
        killed = dead.get(k)
        dead_entry = None if killed is None else {
            'status': 'wrong by a decoder-independent obligation', 'obligation': killed['obligation'],
            **({'field': killed['field']} if 'field' in killed else {}),
            'bindings': killed['bindings'], 'witness': killed['witness'], 'card': killed['card'],
            'card_path': killed['card_path'], 'card_sha256': killed['card_sha256']}
        if attributed:
            per_case[k] = {'dead': dead_entry, 'slots': {s: factor_entry(k, s) for s in slots}}
        else:
            per_case[k] = {**factor_entry(k, None), 'dead': dead_entry}
    if evaluation is not None and evaluation.get('smallest'):
        evaluation['smallest']['pieces'] = [texts(order, d, by_id) for d in evaluation['smallest']['decoders']]
    result = {
        'schema': RESULT, 'status': status, 'answer': answer, 'authority': 'none', 'blocked': blocked,
        'not_blocking': not_blocking,
        'frontier': {'budget_stops': budget_stops, 'combined_cards_visited': judged_cards,
                     'combined_cards_planned': total_cards},
        **({'refusal': refused} if refused else {}),
        'request': {'path': str(admitted['path'].absolute()), 'sha256': sha(admitted['raw'])},
        'value_sets': {role: {'path': str(admitted['files'][role].absolute()), 'snapshot': str(files[role]),
                              'sha256': snapshot.sha256, 'bindings': snapshot.values()}
                       for role, snapshot in snapshots.items()},
        'case_split': split,
        'slots': [s for s in slots if s is not None],
        'factors': [[k, s] for k, s in order],
        'case_constants': admitted['constants'] if 'case_constants' in request else None,
        'grammar': {s or '': {'size_bound': (request['grammar']['slots'][s]['size_bound']
                                             if attributed and 'slots' in request['grammar']
                                             else request['grammar']['size_bound']),
                              'pieces': len(pieces[s]),
                              'by_size': {str(z): sum(1 for p in pieces[s] if p['size'] == z)
                                          for z in sorted({p['size'] for p in pieces[s]})},
                              'pieces_sha256': digest(pieces[s])} for s in slots},
        'skeleton_nodes': skeleton,
        'judge_calls': {'combined_cards': judged_cards, 'cards_in_full_run': total_cards,
                        'combined_instances': sum(len(r['instances']) for r in records),
                        'replay_cards': len(replays),
                        'replay_instances': sum(len(r['bindings']) for r in replays), **confirmation.calls(),
                        'confirmed_witnesses': sum(row.get('replay_confirmed', False) for row in refutations)},
        'dead_case_stop': {'enabled': admitted['dead_case_stop'], 'stopped_after_card': stopped,
                           'reason': request['dead_case_stop']['reason'] if 'dead_case_stop' in request else None},
        'kernel_replay': kernel_cost,
        'enumeration': verifier.enumeration,
        'seconds': {'judging': round(judged_seconds, 3), 'replays': round(replay_seconds, 3),
                    'total': round(time.monotonic() - started, 3)},
        'per_case': per_case,
        'cost_binding': loads(cost_binding),
        'budget': {
            'confirmation': confirmation.allowance(),
            'judged': {'budget_work': budget, 'values': values, 'largest_product_work': need_by_binding,
                       'largest_combined_work': combined_work,
                       # null when the check did not run (blocked earlier, unmeasured work or a dead case)
                       'could_bind': ('budget-could-bind' in blocked) if budget_check is not None else None,
                       'check': budget_check},
            'replay': {'replay_budget_work': admitted['replay_budget_work'], 'values': replay_values,
                       'values_never_judged_in_search': replay_only,
                       'check': 'each replay is its own judge run under replay_budget_work: a replay the budget '
                                'stops is Unknown, never Found; no product-wide bound is claimed at values the '
                                'search did not judge'}},
        'evaluation': evaluation,
        'replays': replays,
        'not_replayed': not_replayed,
        'replay_counts': {'chosen': len(chosen_set), 'replayed': len(replays), 'not_replayed': len(not_replayed)},
        'refutations': {'path': str(out / 'refutations.jsonl'), 'records': len(refutations)},
        'refutation': refutation,
        'scope': ('replayed decoders finite checked at ' + parameter + ' in {' + ', '.join(map(str, replay_values))
                  + '}; decoders listed as not replayed compute the same function at ' + parameter + ' in {' +
                  ', '.join(map(str, values)) + '} only; folds over this grammar at ' + parameter + ' in {' +
                  ', '.join(map(str, values)) + '}'
                  if status == 'Found' else 'declared ' + parameter + ' in {' + ', '.join(map(str, values)) +
                  '}; grammar refuted by replay-confirmed witnesses' if status == 'Refuted' else
                  'declared ' + parameter + ' in {' + ', '.join(map(str, values)) + '}; search unresolved'),
    }
    need(read_bytes(admitted['path']) == admitted['raw'], 'search request changed during the search')
    need(read_bytes(admitted['base_path']) == admitted['base_raw'], 'base card changed during the search')
    shift_family.check_value_sources(admitted['files'], snapshots)
    shift_family.check_value_sources(files, snapshots)
    confirmation.check_files()
    shift_family.check_family_sources(published)
    verifier.ledger.check_files()
    (out / 'result.json').write_text(cards.exchange_text(result), encoding='utf-8')
    return result


def confirm_refutation(rows, *, confirmation, split, attributed, field_of):
    """Recompute the concrete receipts and re-identify the decisive case witnesses."""
    for row in rows:
        binding = row['scope']['bindings']
        evidence = confirmation.replay(row['card']['path'], row['card']['sha256'], binding,
                                       row['evidence'], case_split=split)
        if evidence is None:
            return False
        case, slot = row['scope']['case'], row['scope']['slot']
        _, cause = factor_verdict(case, field_of[slot] if attributed else None, [{
            'bindings': binding, 'verdict': 'Refuted', 'obligations': evidence['shift_obligations'],
            'case_report': evidence['evidence']['case_report'],
        }], attributed=attributed)
        if canonical(cause) != canonical(row['cause']):
            return False
        row['replay_confirmed'] = True
    return True


def digest_of(instance, case, field):
    """The judge's digest of the decoder's outputs on this case (or, with slots, at this slot's field)."""
    report = instance.get('case_report') or {}
    entry = next((e for e in report.get('cases') or [] if e['case'] == case), None)
    if entry is None:
        return None
    if field is None:
        return entry['decoded_sha256']
    fields = entry.get('fields')
    return None if fields is None else fields['decoded_sha256'][canonical(field)]


def texts(order, decoder, by_id):
    return [{'case': k, **({'slot': s} if s is not None else {}), 'id': p, 'text': by_id[s][p]['text']}
            for (k, s), p in zip(order, decoder)]


def describe(dead, parameter):
    where = ('' if 'field' not in dead else ' (' + dead['field'] + ')')
    return dead['obligation'] + where + ' at ' + parameter + '=' + str(dead['bindings'][parameter]) + ', card ' + \
        str(dead['card'])
