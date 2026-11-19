"""Literal shift grammar semantics used by the verifier. Inputs are the registered JSON and native endpoints."""

from copy import deepcopy
from itertools import product
from math import prod
from pathlib import Path

from finite_evidence import read_bytes, sha
from finite_program import PROFILE
from zal_notation.core import canonical, loads, need


# Round-five literal census at 83b89502: one native pass over 16 designs at two values
# used 32 executions per grammar. Larger exhaustive jobs require a caller's reasoned allowance.
DEFAULT_ENUMERATION_DESIGNS = 16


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
        need(count <= allowance, 'literal piece count exceeds card allowance')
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
    def __init__(self, admitted):
        import shift_family_card as cards

        self.request = r = loads(admitted['raw'].decode())
        self.base = (admitted['path'].parent / r['base']['path']).absolute()
        raw = admitted['base_raw']
        need(sha(raw) == r['base']['sha256'], 'literal base family digest mismatch')
        self.document = loads(raw.decode())
        for side in ('source', 'target'):
            ref = self.document[side]
            ref['path'] = str((self.base.parent / ref['path']).absolute())
        d = self.decoder = r['decoder']
        self.axes = []
        if 'encoder_axes' in r:
            source = cards.template(self.document['source'], self.base.parent)
            models = [
                cards.bound_bindings(source, b)
                for role in ('development', 'held_out')
                for b in admitted['snapshots'][role].values()
            ]
            for axis in r['encoder_axes']:
                keys = sorted(
                    {
                        key
                        for m in models
                        for var in m.variables
                        if var.name == axis['from']
                        for key in range(var.low, var.high + 1)
                    }
                )
                self.axes.append(dict(axis, keys=keys))
            menus = d['menus']
            ids = sorted(menus)
            unique = {}
            for pick in product(*(menus[k] for k in ids)):
                choices = dict(zip(ids, pick))
                expr = expand(d['skeleton'], lambda t: choices[t[1]]['expression'] if t[0] == 'shared' else None)
                unique.setdefault(canonical(expr), ({k: v['text'] for k, v in choices.items()}, expr))
                need(len(unique) <= r['fold_allowance']['value'], 'literal decoder count exceeds fold allowance')
            self.decoders = numbered('g', list(unique.values()))
            self.count = len(unique) * prod(len(a['image']) ** len(a['keys']) for a in self.axes)
        else:
            slots = d.get('slots', [None])
            self.factors = list(product(d['cases'], slots))
            self.pieces = {
                s: pieces(r['grammar'].get('slots', {}).get(s, r['grammar']), r['card_allowance']['value'])
                for s in slots
            }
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

    def selected(self, row, index):
        if self.axes:
            d = row['design']
            tables = [[d['tables'][a['from']][str(k)] for k in a['keys']] for a in self.axes]
            doc, description = self.compile((d['decoder'], tables), 'design' + str(index))
            need(canonical(d) == canonical(description), 'selected design differs from literal grammar')
        else:
            label = 'replay' + str(index) if 'slots' in self.decoder else None
            doc, description = self.compile(row['decoder'], label)
            need(
                canonical(row['pieces']) == canonical(description)
                and type(row['nodes']) is int
                and row['nodes'] == size(doc['decoder']['program']['expression']),
                'selected piece names or size differ from literal grammar',
            )
        return doc
