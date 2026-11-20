"""Literal shift grammar semantics used by the verifier. Inputs are the registered JSON and native endpoints."""

from copy import deepcopy
from itertools import product
from math import prod

from finite_program import PROFILE
from zal_notation.core import canonical, need


def expand(term, replacement):
    op, *args = term
    value = replacement(term)
    if value is not None:
        return deepcopy(value)
    if op in ('var', 'const', 'param', 'case-const'):
        return deepcopy(term)
    if op == 'record':
        return [op, {k: expand(v, replacement) for k, v in args[0].items()}]
    if op in ('all', 'any', 'let', 'sum'):
        return [op, args[0], *[expand(v, replacement) for v in args[1:]]]
    return [op, *[expand(v, replacement) for v in args]]


def size(term):
    if term[0] in ('const', 'param', 'var', 'case-const'):
        return 1
    children = (
        term[1].values()
        if term[0] == 'record'
        else term[2:]
        if term[0] in ('let', 'sum', 'any', 'all')
        else term[1:]
    )
    return 1 + sum(map(size, children))


def numbered(prefix, items):
    # Published t/g names use at least three digits; the width grows with the grammar.
    width = max(3, len(str(len(items) - 1)))
    return {prefix + str(i).zfill(width): v for i, v in enumerate(items)}


def pieces(grammar, allowance):
    # Generate derivations in increasing node count. Keep the labels as well as their
    # expressions: distinct labelled leaves can denote the same program.
    bound = grammar['size_bound']['nodes']
    levels = {}
    count = 0

    def insert(n, text, expression, guards, derivation):
        nonlocal count
        count += 1
        need(count <= allowance, 'piece grammar exceeds the card allowance')
        levels.setdefault(n, []).append((text, expression, guards, derivation))

    for leaf in grammar['leaves']:
        n = size(leaf['expression'])
        if n <= bound:
            insert(n, leaf['text'], leaf['expression'], frozenset(), leaf['text'])
    for n in range(1, bound + 1):
        for guard in grammar['guards']:
            label = guard['text']
            rest = n - 1 - size(guard['expression'])
            for i in range(1, rest):
                for a, b in product(levels.get(i, ()), levels.get(rest - i, ())):
                    if 'distinct-branches' in grammar['rules'] and a[3] == b[3]:
                        continue
                    used = a[2] | b[2]
                    if 'no-repeated-enclosing-guard' in grammar['rules'] and label in used:
                        continue
                    insert(
                        n,
                        f'(if {label} {a[0]} {b[0]})',
                        ['if', guard['expression'], a[1], b[1]],
                        used | {label},
                        ['if', label, a[3], b[3]],
                    )
    return numbered(
        't',
        [
            (v[0], v[1])
            for n in sorted(levels)
            for v in sorted(levels[n], key=lambda v: (v[0], canonical(v[1]), canonical(v[3])))
        ],
    )


class Grammar:
    def __init__(self, request, document, base, source, judged, read):
        import shift_family_card as cards
        import shift_request_syntax as syntax

        self.request = r = request
        self.base = base
        self.document = deepcopy(document)
        for side in ('source', 'target'):
            ref = self.document[side]
            ref['path'] = str((self.base.parent / ref['path']).absolute())
        d = self.decoder = r['decoder']
        self.axes = []
        parameters = dict(source.parameters)
        required = syntax.check_obligations(self.document)
        syntax.admit_base_programs(self.document, parameters, self.base.parent, read)
        if 'encoder_axes' in r:
            need({'C1', 'nonvacuity'} <= required, 'joint search needs C1 and nonvacuity')
            need(
                r['replay_selection'] in ('smallest-and-pareto', 'all-survivors'),
                'replay_selection must be smallest-and-pareto or all-survivors',
            )
            need(
                r.get('probe_packing', 'whole-decoder') in ('whole-decoder', 'branches'),
                'unsupported probe packing',
            )
            models = [cards.bound_bindings(source, b) for b in judged]
            self.axes = syntax.admit_axes(r['encoder_axes'], self.document['encoder'], models)
            ids = syntax.admit_menus(d, parameters)
            menus = d['menus']
            unique = {}
            for pick in product(*(menus[k] for k in ids)):
                choices = dict(zip(ids, pick))
                expr = expand(
                    d['skeleton'], lambda t: choices[t[1]]['expression'] if t[0] == 'shared' else None
                )
                unique.setdefault(canonical(expr), ({k: v['text'] for k, v in choices.items()}, expr))
                need(
                    len(unique) <= r['fold_allowance']['value'], 'literal decoder count exceeds fold allowance'
                )
            self.decoders = numbered('g', list(unique.values()))
            self.count = len(unique) * prod(len(a['image']) ** len(a['keys']) for a in self.axes)
        else:
            need(len(parameters) == 1, 'fixed search needs exactly one parameter')
            if 'dead_case_stop' in r:
                syntax.admit_dead_case_stop(r['dead_case_stop'])
            _, _, constants, scope, slots, grammars = syntax.fixed_syntax(r, required, parameters)
            self.factors = list(product(d['cases'], slots))
            self.pieces = {}
            for slot in slots:
                contexts = [({'x', 'z'} | scope[case, slot], constants[case]) for case in d['cases']]
                syntax.check_piece_syntax(grammars[slot], parameters, contexts)
                self.pieces[slot] = pieces(grammars[slot], r['card_allowance']['value'])
                need(self.pieces[slot], 'empty piece grammar: size bound admits no piece')
            syntax.admit_fixed_family_id(r, {slot: list(items) for slot, items in self.pieces.items()})
            self.count = prod(len(self.pieces[s]) for _, s in self.factors)

    def selections(self):
        if self.axes:
            # This product is entered only after checking the cardinality against the caller's bound.
            spaces = [product(a['image'], repeat=len(a['keys'])) for a in self.axes]
            for decoder, *tables in product(self.decoders, *spaces):
                yield decoder, tables
        else:
            yield from product(*(self.pieces[s] for _, s in self.factors))

    def compile(self, selection, label):
        doc = deepcopy(self.document)
        if self.axes:
            g, tables = selection
            choices, expr = self.decoders[g]
            fields = doc['encoder']['expression'][1]['variables'][1]
            maps = {}
            for a, values in zip(self.axes, tables, strict=True):
                lookup = ['get', ['get', ['var', 'x'], ['const', 'variables']], ['const', a['from']]]
                tree = ['const', 'no-table-entry']
                pairs = list(zip(a['keys'], values, strict=True))
                for k, v in reversed(pairs):
                    need(type(v) is int and v in a['image'], 'selected encoder outside grammar')
                    tree = ['if', ['eq', lookup, ['const', k]], ['const', v], tree]
                fields[a['to']] = tree
                maps[a['from']] = {str(k): v for k, v in pairs}
            description = {
                'decoder': g,
                'choices': choices,
                'axes': list(maps),
                'tables': maps,
                'size': size(doc['encoder']['expression']) + size(expr),
            }
        else:
            chosen = {f: self.pieces[f[1]][p] for f, p in zip(self.factors, selection, strict=True)}
            constants = self.request.get('case_constants', {})

            def hole(t):
                if t[0] == 'hole':
                    key = t[1], t[2] if len(t) == 3 else None
                    return expand(
                        chosen[key][1],
                        lambda u: ['const', constants[u[1]][t[1]]] if u[0] == 'case-const' else None,
                    )

            expr = expand(self.decoder['skeleton'], hole)
            description = [
                {'case': k, **({'slot': s} if s is not None else {}), 'id': p, 'text': chosen[k, s][0]}
                for (k, s), p in zip(self.factors, selection)
            ]
            if 'slots' not in self.decoder and label is None:
                label = '-'.join(selection)
        doc['id'] = self.request['id'] + '-' + label
        doc['decoder'] = {
            'interface': self.decoder['interface'],
            'program': {'schema': PROFILE, 'expression': expr},
        }
        return doc, description
