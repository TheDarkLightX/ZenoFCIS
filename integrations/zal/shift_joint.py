"""Joint encoder–decoder search (`shift_family.py search`, zal/shift-joint-search-request/1); the judge decides.

A person or model proposes the target, the encoder's lookup axes and a decoder grammar. The search space is:
- one integer table per encoder axis, with one entry per declared source value of the axis's source variable at the
  judged bindings J; the base encoder's target field is replaced by a fixed lazy lookup tree over x.variables[from]
  whose leaves are the entries, so the tree's shape, and with it every evaluation path, never depends on the entries;
- a decoder skeleton whose holes are shared IDs (["shared", ID]); every occurrence of an ID takes the same entry of
  that ID's finite menu, so the decoder grammar G is the product of the menus, deduplicated by emitted AST.

The unchanged judge (`shift_family.check_path`, witness mode `cases`) judges uniform probes: for each decoder g and
image value (or pair) it fills every lookup leaf with that value, with a case split by the source key (or key pair).
Its per-case report gives, for each cell, the exact failing inputs, the first witness of each obligation and the
cell's verification work. Because every obligation is decided for one input at a time, an input of key v on a mixed
table E reads the same leaf E[v] as on the probe that fills every leaf with E[v], gets the same encoding, target
answers, decoding and work. Hence (DESIGN.md, "Native probes and the independence test"):
- one axis: the good tables for g are exactly the product over keys v of A_v(g) = {q | cell v passes on (g, q) at
  every binding of J};
- two axes: for each g and each whole first-axis map u (enumerated in memory), the good second-axis maps are exactly
  the product over b of B_b = {r | cell (a, b) passes on (g, u[a], r) for every a}.

The folds (exists, syntactic count, per-binding counts on active tables, joint and composed function counts,
smallest, Pareto over size and measured work at the cost binding) are computed from those cell verdicts; every
selected design is then replayed as one whole card through the same judge (first-k, K = 1) at development plus all
held-out and replay-only bindings, and must be Found with measured work equal to the predicted sum on J before any
Found is reported. Any unresolved cell, failed premise, budget that could bind, allowance exceeded or replay
disagreement is a named block; a blocked packet publishes no fold.

Nothing here decides an obligation. Every verdict, count, witness and work figure is the judge's.
"""
import argparse
from copy import deepcopy
from functools import lru_cache
import math
import itertools
import json
from pathlib import Path
import sys
import time

import finite_program as program
import shift_cases
import shift_family
import shift_verdict as kernel
import shift_family_card as cards
import shift_search as S
from finite_evidence import read_bytes, sha
from zal_notation.core import MAX_BYTES, canonical, digest, keys, loads, name, need

REQUEST = S.JOINT_REQUEST
RESULT = 'zal/shift-joint-search-result/1'
PLAN = 'zal/shift-joint-search-plan/1'
NEGATIVE = 'zal/shift-joint-negative/1'
SHARED = 'shared'
# The lookup tree's last else: a value no target variable admits, so an input whose key has no table entry (a key
# never declared at J, met at a replay-only binding) is an encoder failure, never a silent mapping. DESIGN.md: "An
# unseen replay key needs a predeclared total tail rule or a new request."
TAIL = 'no-table-entry'
# Nodes per key of the lookup tree: `if`, `eq`, the five-node lookup get(get(var x, const variables), const FROM),
# the key constant and the leaf; plus one tail constant per tree.
TREE_NODES_PER_KEY = 9
TREE_TAIL_NODES = 1
# One or two encoder axes: the arities the registered families need (DESIGN.md, "What the request fixes").
AXIS_ARITIES = (1, 2)
SELECTIONS = ('smallest-and-pareto', 'all-survivors')
# Probe routes: every decoder of G whole (the default), or one probe per branch-local menu index (DESIGN.md, "How 96
# probes cover #73"), admitted only under the packing premises (admit_packing).
PACKINGS = ('whole-decoder', 'branches')
INTERFACES = {"g: D x Y' -> Y": {'x', 'z'}, "g: Y' -> Y": {'z'}}
# Obligations the judge reports per case in addition to the required ones (shift_check: encoder and decoder
# failure sites are always applicable when a decoder is declared).
SITES = ('encoder', 'decoder')
refuse = S.refuse


# --- expressions with shared holes -------------------------------------------------------------------------------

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
    for index, child in S.children(term):
        inner = bound | {term[1]} if term[0] in {'let', 'all', 'any', 'sum'} and index == 3 else bound
        out.extend(occurrences(child, inner))
    return out


def fill(term, choice):
    """Every ["shared", ID] replaced by the chosen expression of ID."""
    op = term[0]
    if op == SHARED:
        return deepcopy(choice[term[1]])
    if op in {'const', 'var', 'param'}:
        return deepcopy(term)
    if op == 'record':
        return [op, {k: fill(v, choice) for k, v in term[1].items()}]
    if op in {'all', 'any', 'sum', 'let'}:
        return [op, term[1], fill(term[2], choice), fill(term[3], choice)]
    return [op, *[fill(v, choice) for v in term[1:]]]


def parameters_of(term):
    if term[0] == 'param':
        return {term[1]}
    if term[0] in {'const', 'var'}:
        return set()
    out = set()
    for _, child in S.children(term):
        out |= parameters_of(child)
    return out


def source_lookup(variable):
    return ['get', ['get', ['var', 'x'], ['const', 'variables']], ['const', variable]]


def lookup_tree(variable, keys_, leaves):
    """Test each key in order; the leaf of the first equal key is the encoded value; an unlisted key reaches TAIL."""
    term = ['const', TAIL]
    for key, leaf in reversed(list(zip(keys_, leaves))):
        term = ['if', ['eq', source_lookup(variable), ['const', key]], ['const', leaf], term]
    return term


def tree_nodes(keys_):
    return TREE_NODES_PER_KEY * len(keys_) + TREE_TAIL_NODES


# --- the pure folds (no judge calls) -------------------------------------------------------------------------------

def product_size(sets):
    total = 1
    for s in sets:
        total *= len(s)
    return total


def one_axis(passes, decoders, keys_, image):
    """{g: [A_v(g) for v in keys]}, A_v(g) = the images q whose cell (v,) passes on (g, (q,))."""
    return {g: [[q for q in image if passes[(g, (v,), (q,))]] for v in keys_] for g in decoders}


def two_axes(passes, decoders, keys_a, keys_b, image_a, image_b):
    """Yield nonempty (g, u, [B_b for b in keys_b]) slices (DESIGN.md, "Two axes"):
    B_b = the images r such that cell (a, b) passes on (g, (u[a], r)) for every key a. The same u[a] serves a row and
    the same r serves a column, so the good second-axis maps for (g, u) are exactly the product of the B_b."""
    for g in decoders:
        for u in itertools.product(image_a, repeat=len(keys_a)):
            columns = []
            for b in keys_b:
                choices = [r for r in image_b
                           if all(passes[(g, (a, b), (u[i], r))] for i, a in enumerate(keys_a))]
                if not choices:
                    break
                columns.append(choices)
            else:
                yield g, u, columns


def union_count(boxes):
    """|union of the boxes|, each box a list of allowed value lists, one per key (DESIGN.md: recurse by key and value,
    keep the boxes compatible with the prefix; an empty box list contributes zero, a nonempty one at the last key
    one; matching subproblems are memoized)."""
    boxes = [tuple(tuple(sorted(set(column))) for column in box) for box in boxes]
    boxes = [box for box in boxes if all(box)]
    if not boxes:
        return 0
    width = len(boxes[0])

    @lru_cache(maxsize=None)
    def count(position, live):
        if not live:
            return 0
        if position == width:
            return 1
        values = sorted({v for k in live for v in boxes[k][position]})
        return sum(count(position + 1, frozenset(k for k in live if v in boxes[k][position])) for v in values)
    return count(0, frozenset(range(len(boxes))))


def dominated(point, points):
    return any(o[0] <= point[0] and o[1] <= point[1] and o != point for o in points)


# --- admission -----------------------------------------------------------------------------------------------------

def binding_key(parameters, bindings):
    """The full parameter tuple in declaration order (DESIGN.md: key every record by the full tuple)."""
    return tuple(bindings[p] for p in parameters)


def admit_axes(axes, encoder, source_models):
    refuse(type(axes) is list and len(axes) in AXIS_ARITIES, 'joint search admits one or two encoder axes')
    body = encoder.get('expression')
    refuse(type(body) is list and len(body) == 2 and body[0] == 'record' and type(body[1]) is dict
           and type(body[1].get('variables')) is list and len(body[1]['variables']) == 2
           and body[1]['variables'][0] == 'record' and type(body[1]['variables'][1]) is dict,
           'the base encoder must be a record whose variables field is a record (the encoder field of each axis)')
    fields = body[1]['variables'][1]
    out = []
    for axis in axes:
        keys(axis, {'from', 'to', 'image'}, where='encoder axis')
        refuse(type(axis['from']) is str and all(any(v.name == axis['from'] for v in m.variables)
                                                 for m in source_models),
               'axis from is not a source variable at every judged binding: ' + str(axis['from']))
        refuse(type(axis['to']) is str and axis['to'] in fields,
               'axis to must name an encoder field variables.' + str(axis['to']))
        image = axis['image']
        refuse(type(image) is list and bool(image) and all(type(v) is int for v in image)
               and len(set(image)) == len(image), 'axis image values must be distinct integers')
        ranges = set()
        for m in source_models:
            item = next(v for v in m.variables if v.name == axis['from'])
            ranges |= set(range(item.low, item.high + 1))
        key_list = sorted(ranges)
        refuse(key_list == list(range(key_list[0], key_list[-1] + 1)),
               'the declared source values of ' + axis['from'] + ' over J must be one integer interval: the case '
               'expression maps a key to its position by subtraction')
        out.append({'from': axis['from'], 'to': axis['to'], 'image': list(image), 'keys': key_list})
    refuse(len({a['to'] for a in out}) == len(out) and len({a['from'] for a in out}) == len(out),
           'encoder axes need distinct source variables and distinct destinations')
    return out


def position(axis):
    """The 0-based position of x's key in the axis's key interval."""
    term = source_lookup(axis['from'])
    return term if axis['keys'][0] == 0 else ['sub', term, ['const', axis['keys'][0]]]


def case_split(axes):
    """One axis: the case is the key. Two axes: the label (a - a0) * |keys_b| + (b - b0), a fixed stride over J."""
    if len(axes) == 1:
        expression, cases = source_lookup(axes[0]['from']), list(axes[0]['keys'])
        cells = [(v,) for v in axes[0]['keys']]
    else:
        width = len(axes[1]['keys'])
        expression = ['add', ['mul', position(axes[0]), ['const', width]], position(axes[1])]
        cells = [(a, b) for a in axes[0]['keys'] for b in axes[1]['keys']]
        cases = [i * width + j for i in range(len(axes[0]['keys'])) for j in range(len(axes[1]['keys']))]
    split = {'schema': shift_cases.PROFILE, 'cases': cases,
             'program': {'schema': program.PROFILE, 'expression': expression},
             'semantic_bound': {'steps': cards.expression_nodes({'expression': expression}),
                                'reason': 'Derived from the encoder axes. Loop-free: every term is visited at most '
                                          'once, so the node count bounds the steps.'}}
    shift_cases.admit(split)
    return split, dict(zip(cases, cells))


def admit_menus(decoder, parameters):
    keys(decoder, {'interface', 'skeleton', 'menus'}, where='joint decoder')
    refuse(decoder['interface'] in INTERFACES, 'unsupported decoder interface')
    allowed = INTERFACES[decoder['interface']]
    skeleton, menus = decoder['skeleton'], decoder['menus']
    found = occurrences(skeleton)
    ids = sorted({i for i, _ in found})
    refuse(type(menus) is dict and set(menus) == set(ids) and bool(ids),
           'every shared hole needs a menu and every menu ID must occur in the skeleton')
    plain = fill(skeleton, {i: ['const', 0] for i in ids})
    refuse(S.operations(plain) <= S.LOOP_FREE - {S.CASE_CONSTANT}, 'the decoder skeleton must be loop-free')
    refuse(S.free_variables(plain) <= allowed, 'the decoder skeleton reads a name outside ' + str(sorted(allowed)))
    refuse(parameters_of(plain) <= parameters.keys(), 'the decoder skeleton reads an undeclared parameter')
    S.compile_term(plain, parameters, allowed)
    for i in ids:
        entries = menus[i]
        refuse(type(entries) is list and bool(entries), 'menu ' + i + ' needs entries')
        scopes = {scope for hole, scope in found if hole == i}
        bound = set.intersection(*map(set, scopes))
        texts = set()
        for entry in entries:
            keys(entry, {'text', 'expression'}, where='menu entry')
            refuse(type(entry['text']) is str and bool(entry['text']) and entry['text'] not in texts,
                   'menu entry texts must be distinct and nonempty within menu ' + i)
            texts.add(entry['text'])
            refuse(not occurrences(entry['expression']), 'a menu entry may not hold a shared hole: ' + entry['text'])
            refuse(S.operations(entry['expression']) <= S.LOOP_FREE - {S.CASE_CONSTANT},
                   'menu entries must be loop-free: ' + entry['text'])
            missing = sorted(S.free_variables(entry['expression']) - allowed - bound)
            refuse(not missing, 'menu entry ' + entry['text'] + ' reads a name not bound at its holes: ' +
                   ', '.join(missing))
            refuse(parameters_of(entry['expression']) <= parameters.keys(),
                   'menu entry ' + entry['text'] + ' reads an undeclared parameter')
            for scope in scopes:
                S.compile_term(entry['expression'], parameters, allowed | scope)
    return ids


def hole_paths(term, path=()):
    if term[0] == SHARED:
        return [(term[1], path)]
    if term[0] in {'const', 'var', 'param'}:
        return []
    out = []
    for index, child in S.children(term):
        out.extend(hole_paths(child, path + (index,)))
    return out


def admit_packing(decoder, ids, decoders, axes, labels, images, card_allowance, bindings):
    """The packed route (DESIGN.md, "How 96 probes cover #73"): one probe per branch-local menu index.

    Pack only when the smallest subterm holding every shared hole is a dispatch: a tree of lazy conditionals whose
    guards hold no hole, read only the source input and its derived let bindings, and are loop-free (checked with
    the skeleton). A completed case report establishes that the split selected one
    branch per decoding; each shared hole occurs exclusively in one branch; and the menus form the admitted decoder
    product (no two choices emit the same decoder). Then only the selected branch can affect an input's result and
    cost, and a whole decoder's cell is the conjunction (and its work the sum) of its branch cells."""
    menus, skeleton = decoder['menus'], decoder['skeleton']
    refuse(len(decoders) == product_size([menus[i] for i in ids]),
           'packing needs the menus to form the admitted decoder product: two menu choices emit the same decoder')
    found = hole_paths(skeleton)
    paths = [p for _, p in found]
    common = []
    for step in zip(*paths):
        if len(set(step)) != 1:
            break
        common.append(step[0])
    term = skeleton
    source_names = INTERFACES[decoder['interface']] & {'x'}
    source_lets = []
    for index in common[:min(len(p) for p in paths)]:
        if term[0] == 'let' and index == 3:
            binder, value = term[1:3]
            if S.free_variables(value) <= source_names:
                source_names.add(binder)
                source_lets.append((binder, value))
            else:
                source_names.discard(binder)
        term = dict(S.children(term))[index]
    leaves = []

    def dispatch_node(t):
        return (t[0] == 'if' and bool(hole_paths(t)) and not hole_paths(t[1])
                and S.free_variables(t[1]) <= source_names)

    def derive(t):
        if dispatch_node(t):
            return ['if', deepcopy(t[1]), derive(t[2]), derive(t[3])]
        leaves.append(t)
        return ['const', len(leaves) - 1]
    refuse(dispatch_node(term), 'packing needs a dispatch: the smallest subterm holding every shared hole must be a '
                                'conditional whose guards hold no hole and read only x (the source input) and '
                                'let bindings derived from it')
    branch_expression = derive(term)
    for binder, value in reversed(source_lets):
        if binder in S.free_variables(branch_expression):
            branch_expression = ['let', binder, deepcopy(value), branch_expression]
    branch_ids = [sorted({i for i, _ in hole_paths(leaf)}) for leaf in leaves]
    for i in ids:
        refuse(sum(1 for b in branch_ids if i in b) == 1,
               'packing needs each shared hole to occur exclusively in its branch: ' + i)
    count = len(leaves)
    choices = [list(itertools.product(*(range(len(menus[i])) for i in b))) for b in branch_ids]
    width = max(len(c) for c in choices)
    check_probe_allowance(width * len(images), card_allowance)
    by_indices = {canonical(g['indices']): g for g in decoders}
    probes, probe_choice, probe_of = [], {}, {}
    for n in range(width):
        indices, picked = {}, []
        for k, b in enumerate(branch_ids):
            choice = choices[k][n] if n < len(choices[k]) else choices[k][0]
            picked.append(choice)
            indices.update(zip(b, choice))
        g = by_indices[canonical(indices)]
        probes.append(g)
        probe_choice[g['id']] = picked
        for k, choice in enumerate(picked):
            probe_of.setdefault((k, choice), g['id'])
    choice_of = {g['id']: [tuple(g['indices'][i] for i in b) for b in branch_ids] for g in decoders}
    cell_index = position(axes[0]) if len(axes) == 1 else [
        'add', ['mul', position(axes[0]), ['const', len(axes[1]['keys'])]], position(axes[1])]
    expression = ['add', ['mul', cell_index, ['const', count]], branch_expression]
    cases = list(range(len(labels) * count))
    split = {'schema': shift_cases.PROFILE, 'cases': cases,
             'program': {'schema': program.PROFILE, 'expression': expression},
             'semantic_bound': {'steps': cards.expression_nodes({'expression': expression}),
                                'reason': 'Derived from the encoder axes and the decoder dispatch. Loop-free: every '
                                          'term is visited at most once, so the node count bounds the steps.'}}
    shift_cases.admit(shift_family.bind_case_split(split, bindings))
    return {'split': split, 'probes': probes, 'branches': count, 'branch_ids': branch_ids,
            'cases': {c: (labels[c // count], c % count) for c in cases},
            'case_of': {(labels[c // count], c % count): c for c in cases},
            'probe_choice': {g: [tuple(c) for c in v] for g, v in probe_choice.items()},
            'probe_of': probe_of, 'choice_of': choice_of}


def enumerate_decoders(skeleton, menus, ids, limit):
    """G: every menu product, filled into the skeleton, deduplicated by emitted AST (first in product order)."""
    seen, out = set(), []
    for pick in itertools.product(*(range(len(menus[i])) for i in ids)):
        expression = fill(skeleton, {i: menus[i][k]['expression'] for i, k in zip(ids, pick)})
        key = digest(expression)
        if key in seen:
            continue
        seen.add(key)
        out.append({'choices': {i: menus[i][k]['text'] for i, k in zip(ids, pick)},
                    'indices': {i: k for i, k in zip(ids, pick)}, 'expression': expression,
                    'nodes': cards.expression_nodes({'expression': expression})})
        refuse(len(out) <= limit, 'the decoder grammar exceeds the fold allowance (G is enumerated in memory; '
                                  '`search --plan` reports the count)')
    width = max(3, len(str(len(out) - 1)))
    for n, g in enumerate(out):
        g['id'] = 'g' + str(n).zfill(width)
    return out


def check_probe_allowance(needed, declared):
    refuse(needed <= declared, f'probe cards exceed the card allowance: {needed} needed, {declared} declared; '
                                'adjust card_allowance.value')


def admit(path):
    path = Path(path)
    raw = read_bytes(path)
    request = loads(raw.decode('utf-8'))
    refuse(type(request) is dict and request.get('schema') == REQUEST, 'unsupported joint search request schema')
    keys(request, {'schema', 'id', 'base', 'encoder_axes', 'decoder', 'values', 'cost_binding', 'budget_work',
                   'replay_budget_work', 'machine_row_allowance', 'card_allowance', 'fold_allowance',
                   'replay_allowance', 'replay_selection'}, {'probe_packing', 'enumeration_allowance'}, where='joint search request')
    name(request['id'], 'search identity')
    keys(request['base'], {'path', 'sha256'}, where='base family card')
    base_path = path.parent / request['base']['path']
    base_raw = read_bytes(base_path)
    refuse(sha(base_raw) == request['base']['sha256'], 'base family card digest mismatch')
    base = loads(base_raw.decode('utf-8'))
    refuse(type(base) is dict and 'decoder' not in base, 'the base family card must declare no decoder')
    required = S.check_obligations(base)          # before any admission that could accept other obligations
    refuse('C1' in required, 'joint search needs C1 (strength exact or sound-for-yes): a passing cell must return '
                             'the source answer, so equal tables decode equally')
    refuse('nonvacuity' in required, 'joint search needs nonvacuity required: every passing input then has a target '
                                     'answer, so no assembly of passing cells is vacuous')
    document, source = cards.admit(base, base_path.parent)
    parameter_bounds = dict(source.parameters)
    parameters = list(parameter_bounds)
    S.admit_base_programs(document, parameter_bounds, base_path.parent)
    refuse(request['replay_selection'] in SELECTIONS, 'replay_selection must be one of ' + ', '.join(SELECTIONS))
    files, snapshots = S.snapshot_values(path, request['values'], source)
    development, held = (snapshots[role].values() for role in shift_family.VALUE_ROLES)
    judged = development + held
    judged_bindings = snapshots['development'].bindings + snapshots['held_out'].bindings
    replay_only = [loads(b) for b in snapshots['replay_held_out'].bindings if b not in judged_bindings]
    cost = request['cost_binding']
    cards.bound_bindings(source, cost)
    refuse(canonical(cost) in judged_bindings,
           'the cost binding must be one of the judged bindings J (development plus held-out)')
    models = [cards.bound_bindings(source, b) for b in judged]
    refuse(S.operations(document['encoder']['expression']) <= S.LOOP_FREE - {S.CASE_CONSTANT},
           'the base encoder must be loop-free')
    axes = admit_axes(request['encoder_axes'], document['encoder'], models)
    split, cells_of = case_split(axes)
    ids = admit_menus(request['decoder'], parameter_bounds)
    card_allowance = S.named_value(request['card_allowance'], 'card allowance')
    fold_allowance = S.named_value(request['fold_allowance'], 'fold allowance')
    images = list(itertools.product(*(a['image'] for a in axes)))
    decoders = enumerate_decoders(request['decoder']['skeleton'], request['decoder']['menus'], ids, fold_allowance)
    mode = request.get('probe_packing', PACKINGS[0])
    refuse(mode in PACKINGS, 'probe_packing must be one of ' + ', '.join(PACKINGS))
    packing = None
    if mode == PACKINGS[0]:
        check_probe_allowance(len(decoders) * len(images), card_allowance)
    else:
        packing = admit_packing(request['decoder'], ids, decoders, axes, split['cases'], images, card_allowance, cost)
    slices = len(decoders) * (1 if len(axes) == 1 else len(axes[0]['image']) ** len(axes[0]['keys']))
    refuse(slices <= fold_allowance, 'conditioned slices (' + str(slices) + ') exceed the fold allowance')
    encoder_nodes = (cards.expression_nodes(document['encoder']) +
                     sum(tree_nodes(a['keys']) - cards.expression_nodes(
                         {'expression': document['encoder']['expression'][1]['variables'][1][a['to']]})
                         for a in axes))
    largest = max(g['nodes'] for g in decoders)
    steps = document['semantic_bound']['steps']
    refuse(steps >= max(encoder_nodes, largest), 'the base semantic bound (' + str(steps) + ' steps) must cover the '
           'encoder with its lookup trees (' + str(encoder_nodes) + ' nodes) and the largest decoder of the grammar ('
           + str(largest) + ' nodes); loop-free terms take at most one step per node')

    if 'enumeration_allowance' in request:
        S.named_value(request['enumeration_allowance'], 'enumeration allowance')
    S.judge.admit_machine_row_allowance(S.named_value(request['machine_row_allowance'], 'machine row allowance'))

    probes = packing['probes'] if packing else decoders
    image_label = '-'.join(max(map(str,axis['image']),key=len) for axis in axes)
    count = len(decoders)*math.prod(len(axis['image'])**len(axis['keys']) for axis in axes)
    listing = min(count,S.named_value(request['replay_allowance'],'replay allowance'))
    longest = max(('probe-'+max((p['id'] for p in probes),key=len)+'-'+image_label,
                   'design'+str(listing-1)),key=len)
    name(request['id']+'-'+longest, 'generated family identity')
    return {'path': path, 'raw': raw, 'request': request, 'base_path': base_path, 'base_raw': base_raw,
            'document': document, 'source': source, 'parameters': parameters, 'required': required,
            'files': files, 'snapshots': snapshots, 'development': development, 'held_out': held,
            'judged': judged, 'replay_only': replay_only, 'cost': cost, 'axes': axes, 'split': split,
            'cells_of': cells_of, 'ids': ids, 'decoders': decoders, 'images': images, 'slices': slices,
            'packing': packing,
            'encoder_nodes': encoder_nodes, 'largest_decoder_nodes': largest,
            'budget_work': S.named_value(request['budget_work'], 'budget work'),
            'replay_budget_work': S.named_value(request['replay_budget_work'], 'replay budget work'),
            'machine_row_allowance': S.named_value(request['machine_row_allowance'], 'machine row allowance'),
            'card_allowance': card_allowance, 'fold_allowance': fold_allowance,
            'replay_allowance': S.named_value(request['replay_allowance'], 'replay allowance')}


# --- cards -----------------------------------------------------------------------------------------------------------

def encoder_with(admitted, tables):
    """The base encoder with each axis's target field replaced by its lookup tree (tables: one leaf list per axis,
    in key order). Probes and replays use the same tree; only the leaves differ."""
    encoder = deepcopy(admitted['document']['encoder'])
    for axis, leaves in zip(admitted['axes'], tables):
        encoder['expression'][1]['variables'][1][axis['to']] = lookup_tree(axis['from'], axis['keys'], leaves)
    return encoder


def card_document(admitted, decoder, tables, label):
    document = loads(admitted['base_raw'].decode('utf-8'))
    for side in ('source', 'target'):
        document[side]['path'] = str((admitted['base_path'].parent / document[side]['path']).absolute())
    document['id'] = admitted['request']['id'] + '-' + label
    document['encoder'] = encoder_with(admitted, tables)
    document['decoder'] = {'interface': admitted['request']['decoder']['interface'],
                           'program': {'schema': program.PROFILE, 'expression': decoder['expression']}}
    return document


def write_card(admitted, decoder, tables, directory, label):
    document = card_document(admitted, decoder, tables, label)
    data = (canonical(document) + '\n').encode('utf-8')
    directory.mkdir(parents=True, exist_ok=True)
    target = directory / (document['id'] + '.json')
    need(not target.exists(), 'search card exists already: ' + str(target))
    target.write_bytes(data)
    need(cards.expression_nodes(document['decoder']['program']) == decoder['nodes'],
         'decoder size is not the enumerated decoder')
    return target, sha(data)


# --- native case extraction -------------------------------------------------------------------------------------------

def extract(instance, labels, applicable):
    """Cell records of one judged instance, with the premises DESIGN.md requires before any cell is read.

    Returns (cells, shared_work, problems, resolved): cells {label: {inputs, failing_inputs, work, failures}}; a
    failure with a first witness is established even on a partial report; a cell passes only on a complete report
    of a completed, unresolved-free run with zero failing inputs."""
    problems = []
    report = instance.get('case_report')
    coverage = instance.get('coverage') or {}
    # A completed run whose only unresolved judgments are vacuous claims (a probe on which every input fails the
    # encoder has no C1, C2 or nonvacuity case) still decides each cell: its failures are established and a cell
    # with no failing input passes. Whether an assembly of passing cells is vacuous is decided per binding by the
    # caller (a clean probe at that binding), never by this probe.
    complete = (report is not None and report.get('completed') is True and coverage.get('completed') is True
                and all(o.startswith('vacuous:') for o in instance.get('unresolved_obligations') or []))
    entries = (report or {}).get('cases') or []
    cells = {}
    if entries:
        if [e['case'] for e in entries] != labels:
            problems.append('case labels differ from the split at ' + canonical(instance['bindings']))
            return {}, None, problems, False
        for e in entries:
            failures = e.get('failures') or {}
            if set(failures) != applicable:
                problems.append('applicable obligations differ at ' + canonical(instance['bindings']))
            cells[e['case']] = {'inputs': e.get('inputs'), 'failing_inputs': e.get('failing_inputs'),
                                'work': e.get('work'),
                                'failures': {o: v for o, v in sorted(failures.items()) if v.get('first') is not None}}
    if complete:
        inputs = sum(c['inputs'] for c in cells.values())
        if not (inputs == coverage.get('visited_inputs') == coverage.get('source_inputs') and inputs > 0):
            problems.append('case inputs do not add up to the visited and source inputs at ' +
                            canonical(instance['bindings']))
        if report['shared_work'] + sum(c['work'] for c in cells.values()) != coverage.get('work'):
            problems.append('shared and case work do not add up to the verification work at ' +
                            canonical(instance['bindings']))
        if any((c['failing_inputs'] == 0) != (not c['failures']) for c in cells.values()):
            problems.append('failing-input counts and witnesses disagree at ' + canonical(instance['bindings']))
    clean = complete and not instance.get('unresolved_obligations')
    return cells, (report or {}).get('shared_work') if complete else None, problems, complete, clean


# --- the search ------------------------------------------------------------------------------------------------------

def table_text(admitted, tables):
    return {axis['from']: {str(k): v for k, v in zip(axis['keys'], leaves)}
            for axis, leaves in zip(admitted['axes'], tables)}


def design_entry(admitted, g, tables, size):
    return {'decoder': g['id'], 'choices': dict(g['choices']), 'axes': [a['from'] for a in admitted['axes']],
            'tables': table_text(admitted, tables), 'size': size}


def search_path(path, *, out, _judge=None):
    started = time.monotonic()
    admitted, verifier = kernel.prepare_search(admit, path)
    out = shift_family.new_destination(out)
    request, axes, decoders, images = admitted['request'], admitted['axes'], admitted['decoders'], admitted['images']
    parameters, split = admitted['parameters'], admitted['split']
    cells_of = admitted['cells_of']
    labels = split['cases']
    packing = admitted['packing']
    # The probes: every decoder of G (whole-decoder route), or one decoder per branch-local index (packed route),
    # judged under the probe split; probe_case maps each probe case label to (cell label, branch index or None).
    if packing is None:
        probe_split, probe_decoders = split, decoders
        probe_case = {c: (c, None) for c in labels}
    else:
        probe_split, probe_decoders = packing['split'], packing['probes']
        probe_case = packing['cases']
    probe_labels = probe_split['cases']
    applicable = set(admitted['required']) | set(SITES)
    out.mkdir(parents=True)
    snapshots = admitted['snapshots']
    published = {}
    files = shift_family.stage_values(out, snapshots)
    dev_snapshot, held_snapshot, replay_snapshot = (snapshots[role] for role in
                                                     ('development', 'held_out', 'replay_held_out'))
    confirmation = shift_family.RefutationReplays(
        dev_snapshot.bindings + held_snapshot.bindings, admitted['replay_budget_work'], request['replay_budget_work']['reason'],
        admitted['machine_row_allowance'])
    (out / 'case-split.json').write_text(cards.exchange_text(probe_split), encoding='utf-8')
    with (out / 'decoders.jsonl').open('w', encoding='utf-8') as stream:
        for g in decoders:
            stream.write(canonical({k: g[k] for k in ('id', 'choices', 'nodes', 'expression')}) + '\n')
    J = [binding_key(parameters, b) for b in admitted['judged']]
    text_of = {binding_key(parameters, b): canonical(b) for b in admitted['judged']}
    cost = binding_key(parameters, admitted['cost'])
    # Probe records: record[(theta, probe, probe case, images)] = (verdict, work or None, inputs or None, failure
    # counts); verdict in {'pass', 'fail', 'unresolved'}.
    record = {}
    shared = {theta: set() for theta in J}
    probe_work = {theta: [] for theta in J}
    clean = {theta: False for theta in J}
    independent = set()
    problems, negatives = [], []
    judge_seconds = 0.0
    calls = 0
    with (out / 'cells.jsonl').open('w', encoding='utf-8') as cells_stream:
        for g in probe_decoders:
            for chosen in images:
                tables = [[q] * len(axis['keys']) for axis, q in zip(axes, chosen)]
                label = 'probe-' + g['id'] + '-' + '-'.join(map(str, chosen))
                card_path, card_sha = write_card(admitted, g, tables, out / 'probes', label)
                t0 = time.monotonic()
                result = shift_family.checked_family(
                    _judge, card_path, card_sha, development=files['development'], held_out=files['held_out'],
                    published=published, snapshots=(dev_snapshot, held_snapshot), budget_work=admitted['budget_work'],
                    machine_row_allowance=admitted['machine_row_allowance'], out=out / 'runs' / label,
                    witness_mode='cases', case_split=probe_split)
                judge_seconds += time.monotonic() - t0
                calls += 1
                if result['witness_options'].get('case_split') != probe_split:
                    problems.append('a probe packet used another case split: ' + label)
                for instance in result['development'] + result['held_out']:
                    theta = binding_key(parameters, instance['bindings'])
                    cells, shared_work, found, complete, is_clean = extract(instance, probe_labels, applicable)
                    problems.extend(found)
                    clean[theta] = clean[theta] or is_clean
                    if complete and shared_work is not None:
                        shared[theta].add(shared_work)
                    if instance['work'] is not None:
                        probe_work[theta].append(instance['work'])
                    for case in probe_labels:
                        cell = cells.get(case)
                        whole, branch = probe_case[case]
                        if cell is not None and cell['failures']:
                            status = 'fail'
                            if set(cell['failures']) <= set(S.DECODER_INDEPENDENT):
                                # Refuted by an obligation the decoder cannot change (encoder, C2, nonvacuity): this
                                # eliminates only this local assignment (decoder, image); another image of the same key
                                # can still pass, so no case is dead across image choices (DESIGN.md).
                                independent.add((theta, whole))
                        elif complete and cell is not None and cell['failing_inputs'] == 0:
                            status = 'pass'
                        else:
                            status = 'unresolved'
                        record[(theta, g['id'], case, chosen)] = (
                            status, cell['work'] if complete and cell is not None else None,
                            cell['inputs'] if complete and cell is not None else None,
                            None if cell is None else (cell['failing_inputs'],
                                                       {o: f['count'] for o, f in cell['failures'].items()}))
                        if cell is not None and cell['failures']:
                            first = sorted(cell['failures'])[0]
                            negatives.append({
                                'schema': NEGATIVE, 'kind': 'counterexample',
                                'decided_by': 'shift_check witness-mode cases',
                                'scope': {'cell': dict(zip([a['from'] for a in axes], cells_of[whole])),
                                          **({'branch': branch} if branch is not None else {}),
                                          'case': case, 'bindings': instance['bindings'],
                                          'request_sha256': sha(admitted['raw']),
                                          'base_sha256': request['base']['sha256'],
                                          'case_split_sha256': digest(probe_split),
                                          'decoder_sha256': digest(g['expression'])},
                                'choice': {'decoder': g['id'], 'decoder_choices': (
                                    g['choices'] if branch is None else
                                    {i: g['choices'][i] for i in packing['branch_ids'][branch]}),
                                    'images': list(chosen)},
                                'obligation': first, 'failing_inputs': cell['failing_inputs'],
                                'failures': cell['failures'],
                                'card': {'path': str(card_path), 'sha256': card_sha},
                                'evidence': str(out / 'runs' / label / instance['artifacts'] / 'evidence.json'),
                                'complete_counts': complete,
                                'statement': 'the encoder entry ' + ', '.join(
                                    a['from'] + '[' + str(k) + '] = ' + str(q)
                                    for a, k, q in zip(axes, cells_of[whole], chosen)) + ' with decoder ' + (
                                    g['id'] if branch is None else 'branch ' + str(branch) + ' choices ' +
                                    canonical({i: g['choices'][i] for i in packing['branch_ids'][branch]})) +
                                    ' fails on the inputs of this cell at ' + canonical(instance['bindings'])})
                    cells_stream.write(canonical({
                        'probe': label, 'decoder': g['id'], 'images': list(chosen), 'bindings': instance['bindings'],
                        'verdict': instance['verdict'], 'work': instance['work'], 'complete': complete,
                        'shared_work': shared_work,
                        'cells': {canonical(c): {'inputs': v['inputs'], 'failing_inputs': v['failing_inputs'],
                                                 'work': v['work'], 'failures': {o: f['count'] for o, f in
                                                                                 v['failures'].items()}}
                                  for c, v in cells.items()}}) + '\n')
    with (out / 'negatives.jsonl').open('w', encoding='utf-8') as stream:
        for row in negatives:
            line = canonical(row)
            need(len(line.encode('utf-8')) + 1 <= MAX_BYTES, 'negative record exceeds the exchange bound')
            stream.write(line + '\n')
    # Whole-decoder cells: verdict[(theta, g, cell label, images)], work, and inputs per (theta, cell label).
    verdict, work, inputs = {}, {}, {}
    for theta in J:
        for case in probe_labels:
            seen = {record[(theta, g['id'], case, chosen)][2] for g in probe_decoders for chosen in images
                    if record[(theta, g['id'], case, chosen)][2] is not None}
            if len(seen) > 1:
                problems.append('inputs of case ' + canonical(case) + ' differ between probes at ' + text_of[theta])
    if packing is None:
        for (theta, g, case, chosen), (status, cell_work_, cell_inputs, _) in record.items():
            verdict[(theta, g, case, chosen)] = status
            if cell_work_ is not None:
                work[(theta, g, case, chosen)] = cell_work_
                inputs.setdefault((theta, case), cell_inputs)
    else:
        # Only the selected branch can affect an input's result and cost: a branch choice judged on several probes
        # (a shorter branch repeats its first choice, a fixed branch is judged on every probe) must give identical
        # records there, or the premise fails.
        for theta in J:
            for chosen in images:
                for case in probe_labels:
                    whole, branch = probe_case[case]
                    by_choice = {}
                    for g in probe_decoders:
                        entry = record[(theta, g['id'], case, chosen)]
                        previous = by_choice.setdefault(packing['probe_choice'][g['id']][branch], entry)
                        if previous != entry:
                            problems.append('packed premise failed: a branch cell differs between probes that '
                                            'judge the same branch choice at ' + text_of[theta])
        for g in decoders:
            for theta in J:
                for chosen in images:
                    for whole in labels:
                        parts = [record[(theta, packing['probe_of'][(branch, packing['choice_of'][g['id']][branch])],
                                         packing['case_of'][(whole, branch)], chosen)]
                                 for branch in range(packing['branches'])]
                        statuses = {p[0] for p in parts}
                        verdict[(theta, g['id'], whole, chosen)] = ('fail' if 'fail' in statuses else
                                                                    'pass' if statuses == {'pass'} else 'unresolved')
                        if all(p[1] is not None for p in parts):
                            work[(theta, g['id'], whole, chosen)] = sum(p[1] for p in parts)
                            inputs.setdefault((theta, whole), sum(p[2] for p in parts))
    with (out / 'whole-cells.jsonl').open('w', encoding='utf-8') as stream:
        for theta in J:
            for g in decoders:
                for chosen in images:
                    for case in labels:
                        key = (theta, g['id'], case, chosen)
                        stream.write(canonical({'bindings': loads(text_of[theta]), 'decoder': g['id'],
                                                'cell': list(cells_of[case]), 'images': list(chosen),
                                                'verdict': verdict[key], 'work': work.get(key)}) + '\n')

    blocked, notices = [], []
    if problems:
        reasons = sorted(set(problems))
        diagnostics = out / 'native-report-checks.jsonl'
        with diagnostics.open('w', encoding='utf-8') as stream:
            for reason in reasons:
                stream.write(canonical(reason) + '\n')
        blocked.append(f'native-report-check-failed: {len(reasons)} reason(s) in {diagnostics.name}')
    unresolved = sorted({text_of[k[0]] for k, v in verdict.items() if v == 'unresolved'})
    if unresolved:
        blocked.append('unresolved-cells: ' + str(sum(1 for v in verdict.values() if v == 'unresolved')) +
                       ' cell verdict(s) at ' + ', '.join(unresolved))
    if any(len(v) > 1 for v in shared.values()):
        blocked.append('shared-work-differs-between-probes')
    # An assembly of passing cells has an input with a target answer (nonvacuity and C1 hold on every passing input,
    # and every binding has a source input), so its C1 and nonvacuity claims are not vacuous. Its C2 claim counts
    # inputs with a source answer, which no encoding changes: one probe at the binding judged with no vacuous claim
    # shows such an input exists. Without one, a passing assembly could be vacuous: block.
    vacuous = sorted(text_of[t] for t in J if not clean[t])
    if vacuous:
        blocked.append('vacuous-at-binding: no probe at ' + ', '.join(vacuous) + ' was judged without a vacuous claim')
    # Inputs per cell and binding (a cell with no input passes vacuously at that binding).
    active = {theta: [sorted({cells_of[c][i] for c in labels if inputs.get((theta, c), 0) > 0})
                      for i in range(len(axes))] for theta in J}
    observed = [sorted({k for theta in J for k in active[theta][i]}) for i in range(len(axes))]
    budget_check = None
    bound = {}
    if not blocked and any((theta, g['id'], c, chosen) not in work for theta in J for g in decoders
                           for chosen in images for c in labels):
        blocked.append('cell-work-not-measured')
    if not blocked:
        for theta in J:
            s = next(iter(shared[theta]))
            bound[theta] = s + sum(max(work[(theta, g['id'], c, chosen)] for g in decoders for chosen in images)
                                   for c in labels)
        budget_check = {'rule': 'per binding: shared work plus, per cell, the largest work of that cell under any '
                                'local choice of any probe (conservative: it covers untested combinations)'}
        if any(bound[theta] > admitted['budget_work'] for theta in J):
            blocked.append('budget-could-bind')

    evaluation, replays, selected, not_replayed = None, [], [], []
    replay_seconds = 0.0
    gid = [g['id'] for g in decoders]
    by_id = {g['id']: g for g in decoders}
    size_of = {g['id']: admitted['encoder_nodes'] + g['nodes'] for g in decoders}

    def passes_at(thetas):
        table = {}
        for g in gid:
            for chosen in images:
                for c in labels:
                    cell = cells_of[c]
                    table[(g, cell, chosen)] = all(verdict[(theta, g, c, chosen)] == 'pass' for theta in thetas)
        return table

    label_of = {v: k for k, v in cells_of.items()}

    def cell_work(theta, g, cell, chosen):
        return work[(theta, g, label_of[cell], chosen)]

    def slices_for(passes, keys_list):
        """[(g, fixed-first-axis tuple or None, [allowed lists for the free keys])]."""
        if len(axes) == 1:
            sets = one_axis(passes, gid, keys_list[0], axes[0]['image'])
            return [(g, None, sets[g]) for g in gid]
        return two_axes(passes, gid, keys_list[0], keys_list[1], axes[0]['image'], axes[1]['image'])

    def designs_of(g, u, columns):
        """Tables (one leaf list per axis, over every key) of one slice."""
        for pick in itertools.product(*columns):
            if len(axes) == 1:
                yield [list(pick)]
            else:
                yield [list(u), list(pick)]

    if not blocked:
        all_keys = [a['keys'] for a in axes]
        passes = passes_at(J)
        slices = slices_for(passes, all_keys)
        counts = [(g, u, columns, product_size(columns)) for g, u, columns in slices]
        syntactic = sum(n for *_, n in counts)
        by_binding = []
        for theta in J:
            local = slices_for(passes_at([theta]), active[theta])
            by_binding.append({'bindings': loads(text_of[theta]),
                               'active_keys': {a['from']: active[theta][i] for i, a in enumerate(axes)},
                               'count': sum(product_size(columns) for *_, columns in local)})
        # Joint functions: the union of the surviving boxes projected onto the keys observed at J.
        boxes = []
        for g, u, columns, n in counts:
            if not n:
                continue
            if len(axes) == 1:
                boxes.append([columns[i] for i, k in enumerate(all_keys[0]) if k in observed[0]])
            else:
                boxes.append([[u[i]] for i, k in enumerate(all_keys[0]) if k in observed[0]] +
                             [columns[j] for j, k in enumerate(all_keys[1]) if k in observed[1]])
        joint_count = union_count(boxes)
        unsound = []
        for theta in J:
            product = 1
            for c in labels:
                if inputs.get((theta, c), 0) > 0:
                    product *= sum(1 for g in gid for chosen in images
                                   if verdict[(theta, g, c, chosen)] == 'pass')
            unsound.append({'bindings': loads(text_of[theta]), 'count': product})
        evaluation = {'exists': syntactic > 0, 'syntactic_count': syntactic,
                      'syntactic_count_unit': 'labelled designs: one decoder of G and one table entry per key',
                      'syntactic_count_by_binding': by_binding, 'joint_function_count': joint_count,
                      'composed_function_count': 1 if syntactic else 0,
                      'split_decoder_unsound_count': unsound,
                      'split_decoder_unsound_reason': "#73's split_decoder_unsound_count on the native cell records: "
                                                      'the product over cells with inputs of the locally passing '
                                                      '(decoder, image) choices; a negative control, never a count '
                                                      'of designs',
                      'decoder_independent_failing_cells': len(independent),
                      'smallest': None, 'pareto': []}
        if len(axes) == 1:
            evaluation['local'] = [{'decoder': g, 'decoder_choices': by_id[g]['choices'],
                                    'allowed': {axes[0]['from']: {str(k): columns[i]
                                                                  for i, k in enumerate(all_keys[0])}},
                                    'count': n} for g, u, columns, n in counts]
        else:
            evaluation['slices'] = [{'decoder': g, 'decoder_choices': by_id[g]['choices'],
                                     'first_axis_map': {str(k): u[i] for i, k in enumerate(all_keys[0])},
                                     'second_axis_allowed': {str(k): columns[j] for j, k in enumerate(all_keys[1])},
                                     'count': n} for g, u, columns, n in counts if n]
        if syntactic:
            live = [(g, u, columns, n) for g, u, columns, n in counts if n]
            least = min(size_of[g] for g, *_ in live)
            smallest_slices = [(g, u, columns) for g, u, columns, n in live if size_of[g] == least]
            s_cost = next(iter(shared[cost]))
            points = []
            for g, u, columns, n in live:
                if len(axes) == 1:
                    costs = [[cell_work(cost, g, (k,), (q,)) for q in columns[i]]
                             for i, k in enumerate(all_keys[0])]
                else:
                    costs = [[sum(cell_work(cost, g, (a, b), (u[i], r)) for i, a in enumerate(all_keys[0]))
                              for r in columns[j]] for j, b in enumerate(all_keys[1])]
                minima = [min(c) for c in costs]
                ties = [[v for v, c in zip(columns[i], costs[i]) if c == minima[i]] for i in range(len(columns))]
                points.append(((size_of[g], s_cost + sum(minima)), (g, u, ties)))
            unique_points = {p for p, _ in points}
            kept = sorted(p for p in unique_points if not dominated(p, unique_points))
            listing = admitted['replay_allowance']
            if request['replay_selection'] == 'all-survivors':
                pool = [(g, u, columns) for g, u, columns, n in live]
            else:
                # A slice is unique by (decoder, fixed first-axis map). Any Pareto ties in a smallest slice
                # already belong to its full product, so the replay pool is a disjoint union of products.
                pool = smallest_slices + [s for q, s in points if q in kept and q[0] != least]
            total = sum(product_size(columns) for _, _, columns in pool)
            if total > listing:
                blocked.append('replay-allowance-below-selected-designs: ' + str(total) + ' selected, allowance ' +
                               str(listing))
            else:
                def listed(slice_list):
                    return [design_entry(admitted, by_id[g], tables, size_of[g])
                            for g, u, columns in slice_list for tables in designs_of(g, u, columns)]

                evaluation['smallest'] = {'size': least,
                                          'count': sum(product_size(c) for _, _, c in smallest_slices),
                                          'designs': listed(smallest_slices)}
                pareto = []
                for p in kept:
                    ties = [s for q, s in points if q == p]
                    pareto.append({'size': p[0], 'work': p[1],
                                   'count': sum(product_size(c) for _, _, c in ties), 'designs': listed(ties)})
                evaluation['pareto'] = pareto
                selected = [(by_id[g], tables) for g, u, columns in pool for tables in designs_of(g, u, columns)]
                if total < syntactic:
                    seen = {canonical([g['id'], tables]) for g, tables in selected}
                    unselected = (design_entry(admitted, by_id[g], tables, size_of[g])
                                  for g, u, columns, _ in live for tables in designs_of(g, u, columns)
                                  if canonical([g, tables]) not in seen)
                    not_replayed = list(itertools.islice(unselected, listing))

    agreeing = []
    if not blocked and selected:
        for number, (g, tables) in enumerate(selected):
            card_path, card_sha = write_card(admitted, g, tables, out / 'replay-cards', 'design' + str(number))
            t0 = time.monotonic()
            result = shift_family.checked_family(
                _judge, card_path, card_sha, development=files['development'], held_out=files['replay_held_out'],
                published=published, snapshots=(dev_snapshot, replay_snapshot), budget_work=admitted['replay_budget_work'],
                machine_row_allowance=admitted['machine_row_allowance'], out=out / 'replays' / str(number),
                witness_mode='first-k', witnesses=S.REPLAY_WITNESSES)
            replay_seconds += time.monotonic() - t0
            judged = {}
            at_j, at_r = True, True
            for instance in result['development'] + result['held_out']:
                theta = binding_key(parameters, instance['bindings'])
                predicted = None
                if theta in J:
                    predicted = next(iter(shared[theta])) + sum(
                        work[(theta, g['id'], c, tuple(tables[i][axes[i]['keys'].index(cells_of[c][i])]
                                                       for i in range(len(axes))))] for c in labels)
                found = instance['verdict'] == 'Found' and (instance.get('coverage') or {}).get('completed') is True
                judged[canonical(instance['bindings'])] = {'verdict': instance['verdict'], 'work': instance['work'],
                                                           'predicted': predicted, 'judged_in_search': theta in J}
                if theta in J:
                    at_j = at_j and found and predicted == instance['work']
                else:
                    at_r = at_r and found
            covered = {binding_key(parameters, loads(b)) for b in judged} >= set(J)
            agrees = at_j and covered
            entry = {'design': design_entry(admitted, g, tables, admitted['encoder_nodes'] + g['nodes']),
                     'card': str(card_path), 'card_sha256': card_sha, 'status': result['status'],
                     'bindings': judged, 'agrees': agrees and at_r, 'agrees_at_J': agrees,
                     'scope': (shift_family.checked_scope(admitted['source'].parameters,
                                                          result['development'] + result['held_out'])
                               if agrees and at_r and result['status'] == 'Found' else
                               'no expanded scope: not Found at every replay binding')}
            replays.append(entry)
            if agrees and at_r:
                agreeing.append(entry)
            elif agrees:
                for binding, row in judged.items():
                    if not row['judged_in_search'] and row['verdict'] != 'Found':
                        notices.append(f"replay-only binding {binding}: {row['verdict']} "
                                       f"for design{number} ({g['id']})")
        if not all(r['agrees_at_J'] for r in replays):
            blocked.append('replay-disagrees')

    refutation = None
    if not blocked and not evaluation['exists']:
        # An empty fold accounts for the grammar. Independently replay one of
        # its concrete uniform probes and match the claimed case witness.
        if negatives:
            negative = negatives[0]
            case, bindings = negative['scope']['case'], negative['scope']['bindings']
            evidence = confirmation.replay(negative['card']['path'], negative['card']['sha256'], bindings,
                                           negative['evidence'], case_split=probe_split)
            obligation = negative['obligation']
            witness = negative['failures'][obligation]['first']
            if evidence is not None and witness is not None:
                report = evidence['evidence'].get('case_report') or {}
                cell = next((e for e in report.get('cases') or [] if e['case'] == case), None)
                if cell is not None and cell['failures'].get(obligation, {}).get('first') == witness:
                    refutation = {'bindings': bindings, 'case': case, 'obligation': obligation, 'witness': witness,
                                  'evidence': negative['evidence'], **confirmation.receipt_pins(negative['evidence'])}
        if refutation is None:
            blocked.append(confirmation.blocked)

    status, kernel_cost, problem = ('Unknown', kernel.Replay().costs(), None)
    confirmed_probe = refutation is not None
    if replays or (not blocked and confirmed_probe):
        status, kernel_cost, problem = verifier.decide(out, replays, enumerate_all=refutation is not None)
    if verifier.enumeration is not None:
        refutation = verifier.enumeration['witnesses'][0] if status == 'Refuted' else None
    proposed_evaluation = evaluation if problem == 'kernel-enumeration-allowance-exceeded' else None
    if problem:
        blocked.append(problem)
        refutation = None
    if blocked:
        status, answer = 'Unknown', 'blocked: ' + ', '.join(blocked)
        evaluation = None
    elif refutation is not None:
        answer = 'none in this grammar: each of '+str(verifier.enumeration['designs_checked'])+' whole designs has a listed counterexample'
    elif agreeing:
        answer = 'found and replayed'
    else:
        status, answer = 'Unknown', 'no selected design is Found at every replay binding'
    values_text = shift_family.checked_scope(admitted['source'].parameters, [{'bindings': b} for b in
                                                                             admitted['judged']])
    values_text = values_text.replace('finite checked at ', '')
    for design in not_replayed:
        # Only an actually replayed card gets its expanded scope; a survivor that was not replayed keeps the folds'.
        design['scope'] = 'survives the folds at ' + values_text + ' only; not replayed'
    scope = ('no positive claim; folds at ' + values_text + ' only' if status != 'Found' else
             'replayed designs (' + str(len(agreeing)) + ') ' + agreeing[0]['scope'] + '; designs not replayed '
             'survive the folds at ' + values_text + ' only; folds over this grammar at ' + values_text)
    if status == 'Found' and len({r['scope'] for r in agreeing}) > 1:
        scope = ('replayed designs, each at its listed scope; designs not replayed survive the folds at ' +
                 values_text + ' only')
    result = {
        'schema': RESULT, 'status': status, 'answer': answer, 'authority': 'none', 'blocked': blocked,
        'notices': notices,
        'request': {'path': str(admitted['path'].absolute()), 'sha256': sha(admitted['raw'])},
        'parameters': parameters,
        'value_sets': {role: {'path': str(admitted['files'][role].absolute()), 'snapshot': str(files[role]),
                              'sha256': snapshot.sha256, 'bindings': snapshot.values()}
                       for role, snapshot in snapshots.items()},
        'J': admitted['judged'], 'R': admitted['replay_only'], 'cost_binding': admitted['cost'],
        'axes': [{**a, 'observed_keys': observed[i]} for i, a in enumerate(axes)],
        'case_split': split,
        'decoders': {'count': len(decoders), 'menus': {i: len(request['decoder']['menus'][i])
                                                       for i in admitted['ids']},
                     'path': str(out / 'decoders.jsonl')},
        'encoder_nodes': admitted['encoder_nodes'],
        'probe_packing': 'whole-decoder' if packing is None else 'branches',
        'judge_calls': {'probe_cards': calls, 'probe_instances': calls * len(J), 'replay_cards': len(replays),
                        'replay_instances': sum(len(r['bindings']) for r in replays), **confirmation.calls(),
                        'confirmed_witnesses': int(confirmed_probe)},
        'kernel_replay': kernel_cost,
        'enumeration': verifier.enumeration,
        'seconds': {'probes': round(judge_seconds, 3), 'replays': round(replay_seconds, 3),
                    'total': round(time.monotonic() - started, 3)},
        'budget': {'confirmation': confirmation.allowance(),
                   'judged': {'budget_work': admitted['budget_work'],
                              'largest_probe_work': {text_of[t]: max(probe_work[t], default=None) for t in J},
                              'product_bound': {text_of[t]: bound.get(t) for t in J},
                              'shared_work': {text_of[t]: sorted(shared[t]) for t in J},
                              'could_bind': ('budget-could-bind' in blocked) if budget_check else None,
                              'check': budget_check},
                   'replay': {'replay_budget_work': admitted['replay_budget_work'],
                              'check': 'each replay is its own judge run under replay_budget_work: a replay the '
                                       'budget stops is Unknown, never Found'}},
        'evaluation': evaluation,
        'proposed_evaluation': proposed_evaluation,
        'designs': {'selection': request['replay_selection'],
                    'selected': [design_entry(admitted, g, t, admitted['encoder_nodes'] + g['nodes'])
                                 for g, t in selected],
                    'not_replayed': not_replayed},
        'replays': replays,
        'refutation': refutation,
        'negatives': {'path': str(out / 'negatives.jsonl'), 'records': len(negatives)},
        'cells': {'path': str(out / 'cells.jsonl')},
        'scope': scope,
    }
    need(read_bytes(admitted['path']) == admitted['raw'], 'search request changed during the search')
    need(read_bytes(admitted['base_path']) == admitted['base_raw'], 'base card changed during the search')
    shift_family.check_value_sources(admitted['files'], snapshots)
    shift_family.check_value_sources(files, snapshots)
    confirmation.check_files()
    shift_family.check_family_sources(published)
    return verifier.publish(out, result)


# --- the plan (no judge calls) ---------------------------------------------------------------------------------------

def plan_path(path):
    admitted = admit(path)
    axes, decoders, images = admitted['axes'], admitted['decoders'], admitted['images']
    every = admitted['judged'] + admitted['replay_only']
    rows = S.endpoint_rows(admitted, every)
    probes = len(decoders if admitted['packing'] is None else admitted['packing']['probes']) * len(images)
    flat = len(decoders)
    for axis in axes:
        flat *= len(axis['image']) ** len(axis['keys'])
    return {
        'schema': PLAN, 'status': 'planned', 'authority': 'none', 'judged': 'nothing',
        'request': {'path': str(admitted['path'].absolute()), 'sha256': sha(admitted['raw'])},
        'parameters': admitted['parameters'], 'J': admitted['judged'], 'R': admitted['replay_only'],
        'cost_binding': admitted['cost'], 'axes': axes, 'case_split': admitted['split'],
        'decoders': len(decoders), 'grammar_choices': product_size([admitted['request']['decoder']['menus'][i]
                                                                   for i in admitted['ids']]),
        'probe_packing': 'whole-decoder' if admitted['packing'] is None else 'branches',
        'probe_cards': probes, 'probe_instances': probes * len(admitted['judged']),
        'fold_slices': admitted['slices'], 'flat_designs': flat,
        'encoder_nodes': admitted['encoder_nodes'], 'largest_decoder_nodes': admitted['largest_decoder_nodes'],
        'allowances': {
            'card_allowance': {'needed': probes, 'declared': admitted['card_allowance'],
                               'reason': 'one probe per decoder of G (or per branch-local index, packed) and uniform '
                                         'image (tuple)'},
            'fold_allowance': {'needed': admitted['slices'], 'declared': admitted['fold_allowance'],
                               'reason': 'one conditioned slice per decoder (one axis), or per decoder and whole '
                                         'first-axis map (two axes)'},
            'semantic_bound': {'needed': max(admitted['encoder_nodes'], admitted['largest_decoder_nodes']),
                               'declared': admitted['document']['semantic_bound']['steps'],
                               'reason': 'the larger of the encoder with its lookup trees and the largest decoder; '
                                         'loop-free terms take at most one step per node'},
            'machine_row_allowance': {'needed': max(rows.values()), 'declared': admitted['machine_row_allowance'],
                                      'per_binding': rows,
                                      'reason': 'the larger declared row count of the endpoints at each binding'},
            'replay_allowance': {'declared': admitted['replay_allowance'],
                                 'reason': 'one replay per selected design, known only after judging'},
            'budget_work': {'declared': admitted['budget_work'],
                            'reason': 'the search measures every product bound from the judge\'s per-cell work and '
                                      'blocks a budget that could bind'},
            'replay_budget_work': {'declared': admitted['replay_budget_work'],
                                   'reason': admitted['request']['replay_budget_work']['reason']}},
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description='Search encoder lookup tables and decoder menus together.')
    shift_family.add_search_parser(parser.add_subparsers(dest='command', required=True),
                                   help='Joint search over a declared target, encoder axes and decoder menus',
                                   schema=REQUEST)
    options = parser.parse_args(argv)
    try:
        result, code = shift_family.search_command(options, plan_path=plan_path, search_path=search_path)
        print(json.dumps(result))
        return code
    except (ValueError, OSError, KeyError, TypeError) as error:
        print(json.dumps({'status': 'refused', 'reason': str(error), 'authority': 'none'}), file=sys.stderr)
        return 2


if __name__ == '__main__':
    sys.exit(main())
