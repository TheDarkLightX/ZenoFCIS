#!/usr/bin/env python3
"""Write the joint-search fixtures (zal/shift-joint-search-request/1) from their templates; judges nothing.

Run from integrations/zal: python3 -B examples/shift-joint/build_fixtures.py. Every allowance is derived here from the
instantiated models (DESIGN.md, "Cost to run the experiments"), and its arithmetic is written into its reason:
- endpoint bound per endpoint: 1 + 4D + (I + 2)K for D declared rows, K configurations and I invariants
  (registration.json of the admissible shift families);
- loop-free row verification: D_source x (1 + encoder nodes + largest decoder nodes);
- reporting meter of the case report: D_source x (L + 3) for a split of L loop-free nodes (shift_cases.py);
- budget_work is the larger of the verification bound and the reporting bound;
- machine_row_allowance is the largest declared row count of an endpoint at a listed binding.
"""
from copy import deepcopy
import itertools
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))

import behavior2 as B                                   # noqa: E402
import shift_family_card as cards                       # noqa: E402
import shift_search                                     # noqa: E402
from finite_evidence import sha                         # noqa: E402

TRUE = {'program': {'schema': 'zal/finite-expression/1', 'expression': ['const', True]},
        'semantic_bound': {'steps': 1, 'reason': 'One Boolean constant admits every defined decision, including '
                                                 'rejection: one source answer per input.'}}


def get(root, *path):
    term = ['var', root]
    for key in path:
        term = ['get', term, ['const', key]]
    return term


def X(*path):
    return get('x', *path)


def Z(*path):
    return get('z', *path)


def copy_encoder(variables):
    return {'schema': 'zal/finite-expression/1', 'expression': ['record', {
        'state': X('state'), 'event': X('event'), 'context': X('context'),
        'variables': ['record', {v: X('variables', v) for v in variables}]}]}


def answer(variables_term):
    return ['record', {'class': Z('class'), 'reason': Z('reason'), 'state': Z('state'), 'variables': variables_term}]


def dec(v):
    return ['if', ['gt', X('variables', v), ['const', 0]], ['sub', X('variables', v), ['const', 1]], ['const', 0]]


def model(path, bindings):
    return B.parse_template(Path(path).read_text()).instantiate(bindings)


def configurations(m):
    k = len(m.states)
    for item in m.variables:
        k *= item.high - item.low + 1
    return k


def write(path, value):
    path.write_text(json.dumps(value, indent=1, sort_keys=True) + '\n')
    return sha(path.read_bytes())


def values(folder, name, reason, bindings):
    write(folder / (name + '.json'), {'schema': 'zal/shift-family-values/1', 'id': 'joint-' + folder.name + '-' + name,
                                      'reason': reason, 'values': bindings})


def tree_nodes(keys):
    # One `if`, one `eq`, the five-node lookup x.variables.FROM, the key constant and the leaf per key; one tail.
    return 9 * len(keys) + 1


def allowances(source_path, target_path, target_bindings, largest, encoder_nodes, decoder_nodes, split_nodes,
               target_concrete):
    s = model(source_path, largest)
    t = model(target_path, target_bindings) if not target_concrete else B.parse(Path(target_path).read_text())
    d_s, d_t = shift_search.declared_rows(s), shift_search.declared_rows(t)
    k_s, k_t = configurations(s), configurations(t)
    i_s, i_t = len(s.invariants), len(t.invariants)
    endpoint_s = 1 + 4 * d_s + (i_s + 2) * k_s
    endpoint_t = 1 + 4 * d_t + (i_t + 2) * k_t
    rows = d_s * (1 + encoder_nodes + decoder_nodes)
    verification = endpoint_s + endpoint_t + rows
    reporting = d_s * (split_nodes + 3)
    budget = max(verification, reporting)
    reason = ('At the largest listed binding ' + json.dumps(largest, sort_keys=True) + ': source endpoint 1+4D+(I+2)K = '
              '1+4*' + str(d_s) + '+' + str(i_s + 2) + '*' + str(k_s) + ' = ' + str(endpoint_s) + '; target endpoint '
              '1+4*' + str(d_t) + '+' + str(i_t + 2) + '*' + str(k_t) + ' = ' + str(endpoint_t) + '; loop-free rows '
              'D_source(1+encoder+largest decoder) = ' + str(d_s) + '*(1+' + str(encoder_nodes) + '+' +
              str(decoder_nodes) + ') = ' + str(rows) + '; verification total ' + str(verification) + '; reporting '
              'meter D_source(L+3) = ' + str(d_s) + '*(' + str(split_nodes) + '+3) = ' + str(reporting) +
              '; the larger is taken. The search also checks the product bound from measured cell work.')
    return {'budget': {'value': budget, 'reason': reason},
            'rows': {'value': max(d_s, d_t), 'reason': 'The larger declared row count of the two endpoints at '
                     + json.dumps(largest, sort_keys=True) + ': max(' + str(d_s) + ', ' + str(d_t) + ').'}}


def request(folder, *, ident, base, axes, interface, skeleton, menus, cost, alw, cards_needed, replay, selection,
            fold, extra_rows=None, name='request', packing=None):
    value = {
        'schema': 'zal/shift-joint-search-request/1', 'id': ident,
        'base': {'path': 'base.json', 'sha256': base},
        'encoder_axes': axes,
        'decoder': {'interface': interface, 'skeleton': skeleton, 'menus': menus},
        'values': {'development': 'development.json', 'held_out': 'held-out.json',
                   'replay_held_out': 'replay-held-out.json'},
        'cost_binding': cost,
        'budget_work': alw['budget'], 'replay_budget_work': {**alw['budget'], 'reason': alw['budget']['reason'] +
                                                             ' The same bound covers every replay binding.'},
        'machine_row_allowance': extra_rows or alw['rows'],
        'card_allowance': {'value': cards_needed[0], 'reason': cards_needed[1]},
        'fold_allowance': {'value': fold[0], 'reason': fold[1]},
        'replay_allowance': {'value': replay[0], 'reason': replay[1]},
        'replay_selection': selection}
    if packing is not None:
        value['probe_packing'] = packing
    write(folder / (name + '.json'), value)


def base_card(folder, ident, source, target, encoder, steps, steps_reason, target_concrete=True, target_bindings=None):
    card = {'schema': 'zal/shift-family-card/1', 'id': ident,
            'source': {'kind': 'zal-template', 'path': source, 'sha256': sha((folder / source).read_bytes()),
                       'accepting_output': TRUE},
            'target': ({'kind': 'zal-model', 'form': 'finite-state-machine', 'path': target,
                        'sha256': sha((folder / target).read_bytes()), 'accepting_output': TRUE}
                       if target_concrete else
                       {'kind': 'zal-template', 'path': target, 'sha256': sha((folder / target).read_bytes()),
                        'accepting_output': TRUE}),
            'encoder': encoder, 'strength': 'exact', 'required': ['nonvacuity'],
            'semantic_bound': {'steps': steps, 'reason': steps_reason}}
    return write(folder / 'base.json', card)


def node_count(term):
    return cards.expression_nodes({'expression': term})


def fill(term, choice):
    """The skeleton with every ["shared", ID] replaced by the chosen menu expression of ID."""
    if type(term) is list and term and term[0] == 'shared':
        return deepcopy(choice[term[1]])
    if type(term) is list and term and term[0] == 'record':
        return ['record', {k: fill(v, choice) for k, v in term[1].items()}]
    if type(term) is list and term and term[0] in {'const', 'var', 'param'}:
        return deepcopy(term)
    if type(term) is list and term and term[0] in {'let', 'all', 'any', 'sum'}:
        return [term[0], term[1], fill(term[2], choice), fill(term[3], choice)]
    return [term[0], *[fill(v, choice) for v in term[1:]]]


def largest_decoder(skeleton, menus):
    ids = sorted(menus)
    return max(node_count(fill(skeleton, dict(zip(ids, (m['expression'] for m in pick)))))
               for pick in itertools.product(*(menus[i] for i in ids)))


def stay():
    folder = HERE / 'stay'
    keys = [0, 1]
    encoder = copy_encoder(['c', 'p'])
    # The target is frozen at C = 2: the encoder clamps c to 2, so a replay at C = 3 stays inside the target domain.
    # At J (C <= 2) the clamp never applies and c is copied; the decoder copies the source c.
    encoder['expression'][1]['variables'][1]['c'] = ['if', ['gt', X('variables', 'c'), ['const', 2]], ['const', 2],
                                                     X('variables', 'c')]
    encoder_nodes = node_count(encoder['expression']) - node_count(X('variables', 'p')) + tree_nodes(keys)
    variables = ['record', {'p': ['shared', 'd'], 'c': X('variables', 'c')}]
    skeleton = answer(variables)
    menus = {
        'contradiction': {'d': [{'text': 'zero', 'expression': ['const', 0]},
                                {'text': 'one', 'expression': ['const', 1]}]},
        'positive': {'d': [{'text': 'zero', 'expression': ['const', 0]},
                           {'text': 'source p through a guard',
                            'expression': ['if', ['eq', X('variables', 'p'), ['const', 0]], ['const', 0],
                                           ['const', 1]]},
                           {'text': 'source p behind a true guard',
                            'expression': ['if', ['const', True], X('variables', 'p'),
                                           ['add', ['add', ['add', X('variables', 'c'), X('variables', 'c')],
                                                    ['add', X('variables', 'c'), X('variables', 'c')]],
                                            ['const', 0]]]}]},
        'alias': {'d': [{'text': 'copy source p', 'expression': X('variables', 'p')},
                        {'text': 'source p except at c = 3',
                         'expression': ['if', ['eq', X('variables', 'c'), ['const', 3]], ['const', 0],
                                        X('variables', 'p')]}]}}
    largest = max(largest_decoder(skeleton, m) for m in menus.values())
    steps = max(encoder_nodes, largest)
    base = base_card(folder, 'joint-stay-base', 'stay.zal', 'target.zal', encoder, steps,
                     'Loop-free expression trees: the larger of the encoder with its ' + str(len(keys)) + '-key lookup '
                     'tree (' + str(encoder_nodes) + ' nodes) and the largest decoder of the menus (' + str(largest) +
                     ' nodes) bounds every evaluation.')
    values(folder, 'development', 'QA fixture: the lower endpoint.', [{'C': 1}])
    values(folder, 'held-out', 'QA fixture: the target binding, larger than development.', [{'C': 2}])
    values(folder, 'replay-held-out', 'QA fixture: the held-out binding plus C = 3, never judged in the search.',
           [{'C': 2}, {'C': 3}])
    alw = allowances(folder / 'stay.zal', folder / 'target.zal', None, {'C': 3}, encoder_nodes, largest,
                     5, True)
    axes = [{'from': 'p', 'to': 'p', 'image': [0, 1]}]
    for name, menu in menus.items():
        g = len(menu['d'])
        request(folder, ident='joint-stay-' + name, base=base, axes=axes, interface="g: D x Y' -> Y",
                skeleton=skeleton, menus=menu, cost={'C': 2}, alw=alw,
                cards_needed=(g * 2, str(g) + ' decoders x 2 uniform images = ' + str(g * 2) + ' probe cards.'),
                fold=(g, 'One conditioned slice per decoder with one axis: ' + str(g) + '.'),
                replay=(2 ** len(keys) * g, 'Every design of the flat space at most: 2^' + str(len(keys)) + ' tables x ' +
                        str(g) + ' decoders.'),
                selection='all-survivors' if name != 'alias' else 'smallest-and-pareto', name=name)
    return base


def stay_padded():
    folder = HERE / 'stay'
    sub = folder / 'padded'
    # stay-padded.zal is the template; target-padded.zal is its rendering at C = 2 (behavior2 render).
    keys = [0, 1, 2]
    encoder = copy_encoder(['c', 'p'])
    encoder_nodes = node_count(encoder['expression']) - node_count(X('variables', 'p')) + tree_nodes(keys)
    skeleton = answer(['record', {'p': ['shared', 'd'], 'c': X('variables', 'c')}])
    menu = {'d': [{'text': 'copy source p', 'expression': X('variables', 'p')},
                  {'text': 'source p behind a true guard',
                   'expression': ['if', ['const', True], X('variables', 'p'), ['const', 0]]}]}
    largest = largest_decoder(skeleton, menu)
    steps = max(encoder_nodes, largest)
    base = base_card(sub, 'joint-stay-padded-base', 'stay-padded.zal', 'target-padded.zal', encoder, steps,
                     'Loop-free expression trees: the larger of the encoder with its 3-key lookup tree (' +
                     str(encoder_nodes) + ' nodes) and the largest decoder (' + str(largest) + ' nodes).')
    values(sub, 'development', 'QA fixture: the lower endpoint.', [{'C': 1}])
    values(sub, 'held-out', 'QA fixture: the target binding.', [{'C': 2}])
    values(sub, 'replay-held-out', 'QA fixture: the held-out binding only.', [{'C': 2}])
    alw = allowances(sub / 'stay-padded.zal', sub / 'target-padded.zal', None, {'C': 2}, encoder_nodes, largest, 5,
                     True)
    request(sub, ident='joint-stay-padded', base=base, axes=[{'from': 'p', 'to': 'p', 'image': [0, 1]}],
            interface="g: D x Y' -> Y", skeleton=skeleton, menus=menu, cost={'C': 2}, alw=alw,
            cards_needed=(4, '2 decoders x 2 uniform images = 4 probe cards.'),
            fold=(2, 'One conditioned slice per decoder with one axis: 2.'),
            replay=(16, 'Every design of the flat space at most: 2^3 tables x 2 decoders.'),
            selection='all-survivors')


def stay_vacuous():
    """Every probe at C = 1 is vacuous for C2: the source accepting predicate admits a decision only at C = 2, so at
    C = 1 every source answer set is empty (a lead review of D1, 2026-11-18). C1 then fails on every input there."""
    folder = HERE / 'stay'
    sub = folder / 'vacuous'
    sub.mkdir(exist_ok=True)
    keys = [0, 1]
    encoder = copy_encoder(['c', 'p'])
    encoder['expression'][1]['variables'][1]['c'] = ['if', ['gt', X('variables', 'c'), ['const', 2]], ['const', 2],
                                                     X('variables', 'c')]
    encoder_nodes = node_count(encoder['expression']) - node_count(X('variables', 'p')) + tree_nodes(keys)
    skeleton = answer(['record', {'p': ['shared', 'd'], 'c': X('variables', 'c')}])
    menu = {'d': [{'text': 'copy source p', 'expression': X('variables', 'p')}]}
    largest = largest_decoder(skeleton, menu)
    steps = max(encoder_nodes, largest)
    base = base_card(sub, 'joint-stay-vacuous-base', '../stay.zal', '../target.zal', encoder, steps,
                     'Loop-free expression trees: the larger of the encoder with its 2-key lookup tree (' +
                     str(encoder_nodes) + ' nodes) and the decoder (' + str(largest) + ' nodes).')
    card = json.loads((sub / 'base.json').read_text())
    card['source']['accepting_output'] = {
        'program': {'schema': 'zal/finite-expression/1', 'expression': ['eq', ['param', 'C'], ['const', 2]]},
        'semantic_bound': {'steps': 3, 'reason': 'Three loop-free nodes: eq, the bound parameter and a constant.'}}
    base = write(sub / 'base.json', card)
    values(sub, 'development', 'QA fixture: C = 1, where the source predicate admits no decision.', [{'C': 1}])
    values(sub, 'held-out', 'QA fixture: C = 2, where it admits every decision.', [{'C': 2}])
    values(sub, 'replay-held-out', 'QA fixture: the held-out binding only.', [{'C': 2}])
    alw = allowances(folder / 'stay.zal', folder / 'target.zal', None, {'C': 2}, encoder_nodes, largest, 5, True)
    request(sub, ident='joint-stay-vacuous', base=base, axes=[{'from': 'p', 'to': 'p', 'image': [0, 1]}],
            interface="g: D x Y' -> Y", skeleton=skeleton, menus=menu, cost={'C': 2}, alw=alw,
            cards_needed=(2, '1 decoder x 2 uniform images = 2 probe cards.'),
            fold=(1, 'One conditioned slice per decoder with one axis: 1.'),
            replay=(4, 'Every design of the flat space at most: 2^2 tables x 1 decoder.'),
            selection='all-survivors')


def grid():
    folder = HERE / 'grid'
    keys_a, keys_b = [0, 1], [0, 1, 2]
    encoder = copy_encoder(['a', 'b'])
    encoder_nodes = (node_count(encoder['expression']) - 2 * node_count(X('variables', 'a')) + tree_nodes(keys_a) +
                     tree_nodes(keys_b))
    variables = ['if', ['eq', X('event'), ['const', 'drop']],
                 ['record', {'a': ['shared', 'DA'], 'b': ['shared', 'DB']}],
                 ['record', {'a': X('variables', 'a'), 'b': X('variables', 'b')}]]
    skeleton = answer(variables)
    menu = {'DA': [{'text': 'decrement source a if positive', 'expression': dec('a')}],
            'DB': [{'text': 'copy target b', 'expression': Z('variables', 'b')},
                   {'text': 'decrement source b if positive', 'expression': dec('b')}]}
    largest = largest_decoder(skeleton, menu)
    steps = max(encoder_nodes, largest)
    base = base_card(folder, 'joint-grid-base', 'grid.zal', 'target.zal', encoder, steps,
                     'Loop-free expression trees: the larger of the encoder with its two lookup trees (' +
                     str(encoder_nodes) + ' nodes) and the largest decoder (' + str(largest) + ' nodes).')
    values(folder, 'development', 'QA fixture: A = 1, B = 1.', [{'A': 1, 'B': 1}])
    values(folder, 'held-out', 'QA fixture: A = 1, B = 2, the target binding; equal A, different B.',
           [{'A': 1, 'B': 2}])
    values(folder, 'replay-held-out', 'QA fixture: the held-out binding only.', [{'A': 1, 'B': 2}])
    split_nodes = 13  # add(mul(x.variables.FIRST, const), x.variables.SECOND): 1 + (1 + 5 + 1) + 5
    alw = allowances(folder / 'grid.zal', folder / 'target.zal', None, {'A': 1, 'B': 2}, encoder_nodes, largest,
                     split_nodes, True)
    request(folder, ident='joint-grid', base=base,
            axes=[{'from': 'a', 'to': 'a', 'image': [0, 1]}, {'from': 'b', 'to': 'b', 'image': [0, 1, 2]}],
            interface="g: D x Y' -> Y", skeleton=skeleton, menus=menu, cost={'A': 1, 'B': 2}, alw=alw,
            cards_needed=(12, '2 decoders x 2 x 3 uniform image pairs = 12 probe cards.'),
            fold=(8, '2 decoders x 2^2 delay maps u = 8 conditioned slices.'),
            replay=(216, 'Every design of the flat space at most: 2^2 x 3^3 tables x 2 decoders.'),
            selection='all-survivors')


def dual():
    folder = HERE / 'dual'
    keys_a, keys_b = [0, 1, 2, 3], [0, 1, 2, 3]
    encoder = copy_encoder(['backlog', 'delay'])
    encoder_nodes = (node_count(encoder['expression']) - 2 * node_count(X('variables', 'delay')) +
                     tree_nodes(keys_a) + tree_nodes(keys_b))
    variables = ['if', ['eq', X('event'), ['const', 'tick']],
                 ['record', {'delay': ['shared', 'DAt'], 'backlog': ['shared', 'DBt']}],
                 ['if', ['and', ['eq', X('event'), ['const', 'alarm']], X('context', 'siren')],
                  ['record', {'delay': ['shared', 'DAr'], 'backlog': ['shared', 'DBr']}],
                  ['record', {'delay': X('variables', 'delay'), 'backlog': X('variables', 'backlog')}]]]
    skeleton = answer(variables)

    def menu(var, param):
        return [{'text': 'copy source', 'expression': X('variables', var)},
                {'text': 'decrement if positive', 'expression': dec(var)},
                {'text': 'copy target', 'expression': Z('variables', var)},
                {'text': 'reset to parameter ' + param, 'expression': ['param', param]}]
    menus = {'DAt': menu('delay', 'A'), 'DBt': menu('backlog', 'B'), 'DAr': menu('delay', 'A'),
             'DBr': menu('backlog', 'B')}
    largest = largest_decoder(skeleton, menus)
    steps = max(encoder_nodes, largest)
    base = base_card(folder, 'joint-dual-base', 'dual_counter.zal', 'target.zal', encoder, steps,
                     'Loop-free expression trees: the larger of the encoder with its two 4-key lookup trees (' +
                     str(encoder_nodes) + ' nodes) and the largest decoder of the menus (' + str(largest) + ' nodes).')
    values(folder, 'development', 'DESIGN.md: development (A, B) = (2, 3).', [{'A': 2, 'B': 3}])
    values(folder, 'held-out', 'DESIGN.md: held-out (3, 3), also the cost binding.', [{'A': 3, 'B': 3}])
    values(folder, 'replay-held-out', 'DESIGN.md: the held-out binding plus R = {(2, 2)}, replay only.',
           [{'A': 3, 'B': 3}, {'A': 2, 'B': 2}])
    split_nodes = 13  # add(mul(x.variables.FIRST, const), x.variables.SECOND): 1 + (1 + 5 + 1) + 5
    alw = allowances(folder / 'dual_counter.zal', folder / 'target.zal', None, {'A': 3, 'B': 3}, encoder_nodes,
                     largest, split_nodes, True)
    request(folder, ident='joint-dual', base=base,
            axes=[{'from': 'delay', 'to': 'delay', 'image': [0, 1]},
                  {'from': 'backlog', 'to': 'backlog', 'image': [0, 1, 2]}],
            interface="g: D x Y' -> Y", skeleton=skeleton, menus=menus, cost={'A': 3, 'B': 3}, alw=alw,
            cards_needed=(1536, '4^4 = 256 decoders x 2 x 3 uniform image pairs = 1,536 probe cards (DESIGN.md, '
                                'the unpacked whole-g route).'),
            fold=(4096, '256 decoders x 2^4 delay maps u = 4,096 conditioned slices.'),
            replay=(4, 'DESIGN.md predicts four surviving designs and replays all four; a fifth would be a '
                       'prediction miss, so the allowance blocks it by name.'),
            selection='all-survivors')
    request(folder, ident='joint-dual-packed', base=base,
            axes=[{'from': 'delay', 'to': 'delay', 'image': [0, 1]},
                  {'from': 'backlog', 'to': 'backlog', 'image': [0, 1, 2]}],
            interface="g: D x Y' -> Y", skeleton=skeleton, menus=menus, cost={'A': 3, 'B': 3}, alw=alw,
            cards_needed=(96, '16 tick and 16 reset choices, packed: 16 probes per image x 6 uniform image pairs = 96 '
                              'probe cards (DESIGN.md, "How 96 probes cover #73").'),
            fold=(4096, '256 decoders x 2^4 delay maps u = 4,096 conditioned slices.'),
            replay=(4, 'DESIGN.md predicts four surviving designs and replays all four; a fifth would be a '
                       'prediction miss, so the allowance blocks it by name.'),
            selection='all-survivors', name='packed', packing='branches')


def dual_reduced():
    """A reduced dual grammar (two entries per hole) for the packed route's agreement test: the winner's tick choice
    (decrement, decrement) is tick index 3 and its reset choice (parameter, parameter) is reset index 0."""
    folder = HERE / 'dual'
    sub = folder / 'reduced'
    sub.mkdir(exist_ok=True)
    keys_a, keys_b = [0, 1, 2], [0, 1, 2]
    encoder = copy_encoder(['backlog', 'delay'])
    encoder_nodes = (node_count(encoder['expression']) - 2 * node_count(X('variables', 'delay')) +
                     tree_nodes(keys_a) + tree_nodes(keys_b))
    full = json.loads((folder / 'request.json').read_text())
    skeleton = full['decoder']['skeleton']
    menus = {'DAt': [{'text': 'copy target', 'expression': Z('variables', 'delay')},
                     {'text': 'decrement if positive', 'expression': dec('delay')}],
             'DBt': [{'text': 'copy target', 'expression': Z('variables', 'backlog')},
                     {'text': 'decrement if positive', 'expression': dec('backlog')}],
             'DAr': [{'text': 'reset to parameter A', 'expression': ['param', 'A']},
                     {'text': 'copy source', 'expression': X('variables', 'delay')}],
             'DBr': [{'text': 'reset to parameter B', 'expression': ['param', 'B']},
                     {'text': 'copy target', 'expression': Z('variables', 'backlog')}]}
    largest = largest_decoder(skeleton, menus)
    steps = max(encoder_nodes, largest)
    base = base_card(sub, 'joint-dual-reduced-base', '../dual_counter.zal', '../target.zal', encoder, steps,
                     'Loop-free expression trees: the larger of the encoder with its two 3-key lookup trees (' +
                     str(encoder_nodes) + ' nodes) and the largest decoder of the menus (' + str(largest) + ' nodes).')
    values(sub, 'development', 'QA fixture: (A, B) = (1, 2), the target binding.', [{'A': 1, 'B': 2}])
    values(sub, 'held-out', 'QA fixture: (A, B) = (2, 2).', [{'A': 2, 'B': 2}])
    values(sub, 'replay-held-out', 'QA fixture: the held-out binding only.', [{'A': 2, 'B': 2}])
    alw = allowances(sub / '../dual_counter.zal', sub / '../target.zal', None, {'A': 2, 'B': 2}, encoder_nodes,
                     largest, 13, True)
    for name, packing, cards_needed in (('whole', 'whole-decoder', 96), ('packed', 'branches', 24)):
        request(sub, ident='joint-dual-reduced-' + name, base=base,
                axes=[{'from': 'delay', 'to': 'delay', 'image': [0, 1]},
                      {'from': 'backlog', 'to': 'backlog', 'image': [0, 1, 2]}],
                interface="g: D x Y' -> Y", skeleton=skeleton, menus=menus, cost={'A': 2, 'B': 2}, alw=alw,
                cards_needed=(cards_needed, ('2^4 = 16 decoders' if packing == 'whole-decoder' else
                                             '4 tick and 4 reset choices, packed: 4 probes per image') +
                              ' x 6 uniform image pairs = ' + str(cards_needed) + ' probe cards.'),
                fold=(128, '16 decoders x 2^3 delay maps u = 128 conditioned slices.'),
                replay=(16, 'QA fixture: at most 16 selected designs.'),
                selection='all-survivors', name=name, packing=packing)


def withdrawal():
    folder = HERE / 'withdrawal'
    admissible = HERE.parent / 'shift-families' / 'admissible'
    original = json.loads((admissible / 'pause-class.json').read_text())
    decoder = original['decoder']['program']['expression']
    pause_term = decoder[3][3][3][1]['variables'][1]['pause']
    skeleton = deepcopy(decoder)
    skeleton[3][3][3][1]['variables'][1]['pause'] = ['shared', 'pause']
    encoder = original['encoder']
    source = '../../templates/withdrawal-pause.zal'
    target = '../../shift-families/withdrawal/pause-class-target.zal'
    menus = {'d1': {'pause': [{'text': 'original #64 pause decoding', 'expression': pause_term}]},
             'd2': {'pause': [{'text': 'original #64 pause decoding', 'expression': pause_term},
                              {'text': 'mutant: pause decodes to zero', 'expression': ['const', 0]}]}}
    pause_nodes = node_count(encoder['expression'][1]['variables'][1]['pause'])
    largest = max(largest_decoder(skeleton, m) for m in menus.values())
    plans = {'map81': ([{'C': 2}], [{'C': 3}], [{'C': 3}], 'd1', {'C': 3}, list(range(4))),
             'wide': ([{'C': 2}, {'C': 3}], [{'C': c} for c in (4, 5, 6, 8, 21)],
                      [{'C': c} for c in (4, 5, 6, 8, 21)], 'd2', {'C': 21}, list(range(22)))}
    for name, (dev, held, replay_values, menu_name, cost, keys) in plans.items():
        sub = folder / name
        sub.mkdir(parents=True, exist_ok=True)
        encoder_nodes = node_count(encoder['expression']) - pause_nodes + tree_nodes(keys)
        steps = max(encoder_nodes, largest)
        card = deepcopy(original)
        del card['decoder']
        card['id'] = 'joint-withdrawal-' + name + '-base'
        card['source']['path'] = '../' + source
        card['target']['path'] = '../' + target
        card['semantic_bound'] = {'steps': steps, 'reason': 'Loop-free expression trees: the larger of the encoder '
                                  'with its ' + str(len(keys)) + '-key pause lookup tree (' + str(encoder_nodes) +
                                  ' nodes) and the largest decoder of the menu (' + str(largest) + ' nodes).'}
        base = write(sub / 'base.json', card)
        values(sub, 'development', 'DESIGN.md registered predictions: development part of J.', dev)
        values(sub, 'held-out', 'DESIGN.md registered predictions: held-out part of J.', held)
        values(sub, 'replay-held-out', 'Replays cover every judged binding; R is empty.', replay_values)
        alw = allowances(sub / ('../' + source), sub / ('../' + target), None, cost, encoder_nodes, largest, 5,
                         True)
        g = len(menus[menu_name]['pause'])
        request(sub, ident='joint-withdrawal-' + name, base=base,
                axes=[{'from': 'pause', 'to': 'pause', 'image': [0, 1, 2]}], interface="g: D x Y' -> Y",
                skeleton=skeleton, menus=menus[menu_name], cost=cost, alw=alw,
                cards_needed=(3 * g, str(g) + ' decoder(s) x 3 uniform images = ' + str(3 * g) + ' probe cards.'),
                fold=(g, 'One conditioned slice per decoder with one axis: ' + str(g) + '.'),
                replay=(1, 'DESIGN.md predicts exactly one family design; a second is a prediction miss and '
                           'the allowance blocks it by name.'),
                selection='all-survivors')


if __name__ == '__main__':
    stay()
    stay_padded()
    stay_vacuous()
    grid()
    dual()
    dual_reduced()
    withdrawal()
