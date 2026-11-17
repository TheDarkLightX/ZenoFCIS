"""Finite-state-finite-state-machine template shift proposals, instantiated through the existing parser.

This module prepares statements and ordinary shift cards. It grants no verdict.
The only new expression syntax is ['param', NAME], a constant substitution.
"""
from copy import deepcopy
from pathlib import Path

import behavior2 as B
import finite_program as program
import shift_check as judge
from factory import write_new
from finite_evidence import read_bytes, sha
from zal_notation.core import MAX_BYTES, canonical, keys, loads, name, need

PROFILE = 'zal/shift-family-card/1'
TEMPLATE_KIND = 'zal-template'


def expression(term, bindings):
    """Substitute expression positions only; const payloads remain literal data."""
    need(type(term) is list and term and type(term[0]) is str, 'expression must be a tagged array')
    op, args = term[0], term[1:]
    if op == 'param':
        need(len(args) == 1 and type(args[0]) is str and args[0] in bindings,
             'undeclared parameter: ' + str(args))
        return ['const', bindings[args[0]]]
    if op in {'const', 'var'}:
        return deepcopy(term)
    if op == 'record':
        need(len(args) == 1 and type(args[0]) is dict, 'record fields required')
        return [op, {key: expression(value, bindings) for key, value in args[0].items()}]
    if op in {'all', 'any', 'sum', 'let'}:
        need(len(args) == 3, op + ' arity')
        return [op, args[0], expression(args[1], bindings), expression(args[2], bindings)]
    return [op, *[expression(value, bindings) for value in args]]


def bind_program(document, bindings):
    keys(document, {'schema', 'expression'}, where='family program')
    return {**document, 'expression': expression(document['expression'], bindings)}


def expression_nodes(document):
    """Count AST terms, not bytes or occurrences inside constant payload data."""
    def count(term):
        op, args = term[0], term[1:]
        if op in {'const', 'var', 'param'}: return 1
        if op == 'record': return 1 + sum(count(v) for v in args[0].values())
        if op in {'all', 'any', 'sum', 'let'}: return 1 + count(args[1]) + count(args[2])
        return 1 + sum(count(v) for v in args)
    return count(document['expression'])


def template(reference, base):
    keys(reference, {'kind', 'path', 'sha256', 'accepting_output'}, {'syntax'}, 'family template reference')
    need(reference['kind'] == TEMPLATE_KIND, 'family source must be a finite-state-machine template')
    need(type(reference['path']) is str, 'template path required')
    raw = read_bytes(Path(base)/reference['path'], B.MAX_SOURCE)
    need(sha(raw) == reference['sha256'], 'template source digest mismatch: ' + reference['path'])
    return B.parse_template(raw.decode('ascii'), reference.get('syntax', 'symbolic'))


def admit(document, base):
    # Own every supplied JSON value before preparation, retaining no caller alias.
    document = loads(canonical(document))
    need(type(document) is dict, 'family card must be an object')
    need(document.get('schema') == PROFILE, 'unsupported family card schema')
    keys(document, {'schema', 'source', 'target', 'encoder', 'strength', 'required', 'semantic_bound'},
         {'id', 'decoder'}, 'shift family card')
    if 'id' in document: name(document['id'], 'family identity')
    source = template(document['source'], base)
    need(type(document['target']) is dict, 'family target must be an object')
    if document['target'].get('kind') == TEMPLATE_KIND:
        target = template(document['target'], base)
        need(target.parameters == source.parameters, 'source and target must declare the same parameters and lower bounds')
    else:
        judge.admit_reference(document['target'])
        need(document['target']['kind'] in {'problem-card', 'zal-model'},
             'family concrete target supports problem-card or zal-model statements')
    return document, source


def bound_bindings(source, bindings):
    need(type(bindings) is dict, 'parameter bindings must be an object')
    declared = dict(source.parameters)
    need(not declared.keys()-bindings.keys(), 'missing parameter bindings: ' + str(sorted(declared.keys()-bindings.keys())))
    need(not bindings.keys()-declared.keys(), 'extra parameter bindings: ' + str(sorted(bindings.keys()-declared.keys())))
    for key, low in declared.items():
        need(type(bindings[key]) is int, 'integer binding required: ' + key)
        need(low <= bindings[key] <= B.MAX_LITERAL, 'binding outside parameter range: ' + key)
    try:
        return source.instantiate(bindings)
    except ValueError as error:
        raise ValueError('parameter binding ' + canonical(bindings) + ': ' + str(error)) from error


def accepting(reference, bindings):
    specification = deepcopy(reference['accepting_output'])
    keys(specification, {'program', 'semantic_bound'}, where='accepting-output predicate')
    specification['program'] = bind_program(specification['program'], bindings)
    program.compile_program(specification['program'], {'x', 'y'})
    program.bound(specification['semantic_bound'])
    return specification


def instance_files(document, bindings, *, base):
    document, source = admit(document, base)
    model = bound_bindings(source, bindings)
    card = deepcopy(document); card['schema'] = judge.PROFILE
    files = {}
    for side in ('source', 'target'):
        reference = document[side]
        if reference['kind'] == TEMPLATE_KIND:
            model = model if side == 'source' else bound_bindings(template(reference, base), bindings)
            text = model.render(); path = side + '.zal'
            files[path] = text
            card[side] = {'kind': 'zal-model', 'form': 'finite-state-machine', 'path': path, 'sha256': sha(text.encode('ascii')),
                          'syntax': 'symbolic', 'accepting_output': accepting(reference, bindings)}
        else:
            # Concrete targets are copied byte for byte, without expression substitution.
            judge.verify_statement(reference, base)
            raw = read_bytes(Path(base)/reference['path'])
            path = 'target.json' if reference['kind'] == 'problem-card' else 'target.zal'
            files[path] = raw.decode('utf-8')
            card[side] = {**deepcopy(reference), 'path': path}
    card['encoder'] = bind_program(card['encoder'], bindings)
    if 'decoder' in card:
        card['decoder']['program'] = bind_program(card['decoder']['program'], bindings)
    judge.admit_candidate(card)
    files['card.json'] = exchange_text(card)
    return files, card


def exchange_text(value):
    text = canonical(value) + '\n'
    need(len(text.encode('utf-8')) <= MAX_BYTES, 'family output exceeds framed exchange byte allowance')
    return text


def instantiate(document, bindings, *, base, out):
    out = Path(out).absolute()
    need(not any(p.is_symlink() for p in (out, *out.parents)), 'family output path contains symbolic link')
    need(not out.exists(), 'family output directory must be new: ' + str(out))
    files, card = instance_files(document, bindings, base=base)
    write_new(files, out, exact_utf8=True)
    return deepcopy(card)
