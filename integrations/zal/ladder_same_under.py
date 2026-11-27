"""Exhaustively enumerate a declared finite ladder signature, not proposer tables.

Carrier sizes and integer function values are explicit parts of the claim.
Model construction, AST evaluation and interpretation bodies consume caller B;
per-expression b exhaustion is a semantic fault, never a search result.
"""
from dataclasses import dataclass
import itertools
import json
from pathlib import Path

import ladder as L
from finite_evidence import card, read_bytes, sha
from finite_program import Work, BudgetStop, Fault, bound, INTEGER_MIN, INTEGER_MAX
from zal_notation.core import keys, need, digest, loads

SCHEMA = 'zal/finite-interpretation/1'
_FILES = ('ladder_same_under.py', 'ladder.py', 'ladder_en.json', 'input_schema.py', 'finite_program.py',
          'finite_evidence.py', 'zal_notation/core.py', 'zal_notation/reasoning.py')
_LOADED = {name: sha(read_bytes(Path(__file__).parent/name)) for name in _FILES}


def identity():
    need({name: sha(read_bytes(Path(__file__).parent/name)) for name in _FILES} == _LOADED, 'same-under: checker changed; restart')
    return digest(_LOADED)


def power(base, exponent, cap):
    """Capped integer arithmetic avoids constructing a count already above B."""
    result = 1
    while exponent:
        if exponent & 1:
            result *= base
            if result > cap: return cap + 1
        exponent >>= 1
        if exponent: base = min(base * base, cap + 1)
    return result


@dataclass(frozen=True)
class Interpretation:
    a: L.Context
    b: L.Context
    left: tuple
    right: tuple
    domain_map: tuple
    definitions: tuple
    premises: tuple
    integer_values: tuple
    formula_steps: int
    source_digest: str


def prepare(a_data, b_data, document):
    keys(document, {'schema', 'domain_map', 'integer_values', 'definitions', 'premises', 'b'}, where='finite interpretation')
    need(document['schema'] == SCHEMA, 'same-under: interpretation schema')
    a, b = L.Context.from_data(a_data), L.Context.from_data(b_data)
    need(all(c.data['theory'] not in {L.TEMPORAL_THEORY, L.REFUND_THEORY} for c in (a,b)), 'same-under: temporal and recovery theories need their own model semantics')
    mapping = document['domain_map']
    need(type(mapping) is dict and set(mapping) == set(b.data['domains']) and
         set(mapping.values()) == set(a.data['domains']) and len(mapping) == len(set(mapping.values())),
         'same-under: a bijection of declared domains is required')
    for target, source in mapping.items():
        need(bool(a.domain(source).get('integer')) == bool(b.domain(target).get('integer')), 'same-under: domain arithmetic kind differs')
    values = document['integer_values']
    need(type(values) is list and values and all(type(x) is int and INTEGER_MIN <= x <= INTEGER_MAX for x in values)
         and values == sorted(set(values)), 'same-under: distinct sorted finite i128 function values required')
    definitions = document['definitions']
    need(type(definitions) is dict and set(definitions) == set(b.data['symbols']), 'same-under: define every primitive B symbol exactly once')
    compiled = []
    for name, symbol in b.data['symbols'].items():
        entry = definitions[name]
        keys(entry, {'params', 'body', 'b'}, where='interpreted symbol')
        params = entry['params']
        need(type(params) is list and len(params) == symbol['arity'] and len(set(params)) == len(params)
             and all(type(p) is str for p in params), 'same-under: distinct symbol parameters required')
        env = {p: mapping[domain] for p, domain in zip(params, symbol['args'], strict=True)}
        body = L.expand(L.syntax(entry['body']), a)
        need(L.validate(body, a, env) == ('bool' if symbol['kind'] == 'predicate' else 'int'), 'same-under: interpretation result type')
        compiled.append((name, tuple(params), body, bound(entry['b'])))
    need(type(document['premises']) is list, 'same-under: premises must be explicit formulas')
    premises = tuple(L.expand(L.parse(text, 'typed', a), a) for text in document['premises'])
    return Interpretation(a, b, L.expand(L.parse(a.data['formula'], 'typed', a), a),
        L.expand(L.parse(b.data['formula'], 'typed', b), b), tuple(sorted(mapping.items())), tuple(sorted(compiled)),
        premises, tuple(values), bound(document['b']), digest({'a': a_data, 'b': b_data, 'interpretation': document}))


def plans(spec, maximum, budget):
    """Closed count: sum over sizes of product |codomain| ** |argument tuples|."""
    domains = tuple(sorted(spec.a.data['domains']))
    need(type(maximum) is int and maximum > 0, 'same-under: positive caller max-domain required')
    if maximum > budget or power(maximum, len(domains), budget) > budget:
        raise BudgetStop('model-count-preflight exceeds budget-work')
    result, total, minimum_work = [], 0, 0
    for sizes in itertools.product(range(1, maximum + 1), repeat=len(domains)):
        shape = dict(zip(domains, sizes, strict=True)); descriptors, count, cells = [], 1, 0
        for name, symbol in sorted(spec.a.data['symbols'].items()):
            rows = 1
            for arg in symbol['args']:
                rows *= shape[arg]
                if rows > budget: raise BudgetStop('table-size-preflight exceeds budget-work')
            alphabet = (False, True) if symbol['kind'] == 'predicate' else spec.integer_values
            variants = (False, True) if symbol.get('state') else (False,)
            for primed in variants:
                count *= power(len(alphabet), rows, budget)
                if count > budget: raise BudgetStop('model-count-preflight exceeds budget-work')
                descriptors.append((name + ("'" if primed else ''), tuple(symbol['args']), alphabet))
                cells += rows
        total += count
        minimum_work += count * (cells + 1)
        if total > budget or minimum_work > budget: raise BudgetStop('model-construction-preflight exceeds budget-work')
        result.append((tuple(shape.items()), tuple(descriptors), count))
    return tuple(result), total


def models(spec, plan, work):
    shape, descriptors, _ = plan
    domains = {name: tuple(range(size)) if spec.a.domain(name).get('integer') else tuple(name + ':' + str(i) for i in range(size)) for name, size in shape}
    cells = [(name, args, alphabet) for name, signature, alphabet in descriptors
             for args in itertools.product(*(domains[d] for d in signature))]
    for values in itertools.product(*(cell[2] for cell in cells)):
        work.charge()
        tables = {name: {} for name, _, _ in descriptors}
        for (name, args, _), value in zip(cells, values, strict=True):
            work.charge(); tables[name][args] = value
        yield domains, tables


def model_json(domains, tables):
    return {'domains': {name: list(values) for name, values in domains.items()},
            'symbols': {name: {'rows': [[list(args), value] for args, value in table.items()]} for name, table in tables.items()}}


def evaluate(node, spec, domains, tables, work, *, side='a', env=None, steps=None):
    """Eager finite arithmetic and logic; every visited constructor consumes work."""
    used = 0
    limit = spec.formula_steps if steps is None else steps
    mapping = dict(spec.domain_map)
    definitions = {name: (params, body, count) for name, params, body, count in spec.definitions}
    def ev(n, values):
        nonlocal used
        work.charge(); used += 1
        if used > limit: raise Fault('semantic-evaluation-bound')
        tag = n[0]
        if tag == 'int': return integer(n[1])
        if tag == 'var': return values[n[1]]
        if tag in L.BIND:
            domain = mapping[n[2]] if side == 'b' else n[2]
            answers = [ev(n[3], {**values, n[1]: x}) for x in domains[domain]]
            return all(answers) if tag == 'forall' else any(answers) if tag == 'exists' else sum(answers) == 1 if tag == 'exists1' else integer(sum(answers))
        if tag == 'call':
            args = tuple(ev(arg, values) for arg in n[3])
            if side == 'b':
                params, body, count = definitions[n[1]]
                if n[2]: body = L.prime(body, spec.a)
                answer, inner = evaluate(body, spec, domains, tables, work, env=dict(zip(params, args, strict=True)), steps=count)
                used += inner
                if used > limit: raise Fault('semantic-evaluation-bound')
                return answer
            key = n[1] + ("'" if n[2] else '')
            if args not in tables[key]: raise Fault('function-argument-outside-declared-carrier')
            return tables[key][args]
        cs = [ev(c, values) for c in L.children(n)]
        a, b = cs[0], cs[1] if len(cs) > 1 else None
        if tag == 'not': return not a
        if tag == 'and': return a and b
        if tag == 'or': return a or b
        if tag == '=>': return not a or b
        if tag == '<=>': return a == b
        if tag == '=': return a == b
        if tag == '!=': return a != b
        if tag == '<': return a < b
        if tag == '<=': return a <= b
        if tag == '>': return a > b
        if tag == '>=': return a >= b
        if tag == '+': return integer(a + b)
        if tag == '-': return integer(a - b)
        if tag == '*': return integer(a * b)
        if tag in {'floor', 'ceil'}:
            if b <= 0: raise Fault('positive-divisor-required')
            return integer(a // b if tag == 'floor' else -(-a // b))
        raise Fault('unsupported-finite-constructor:' + tag)
    def integer(value):
        if not INTEGER_MIN <= value <= INTEGER_MAX: raise Fault('i128-overflow')
        return value
    return ev(node, {} if env is None else env), used


def check(a_data, b_data, interpretation, maximum, budget):
    spec = prepare(a_data, b_data, interpretation)
    work = Work(budget)
    expected, seen, admitted, witnesses = None, 0, 0, []
    answer, comparison, unresolved = 'Unknown', 'unknown', []
    try:
        layout, expected = plans(spec, maximum, budget)
        identities = set()
        for plan in layout:
            for domains, tables in models(spec, plan, work):
                shown = model_json(domains, tables)
                key = digest(shown)
                need(key not in identities, 'same-under: repeated model; coverage refused')
                identities.add(key); seen += 1
                try:
                    premise = [evaluate(p, spec, domains, tables, work)[0] for p in spec.premises]
                    if not all(premise): continue
                    admitted += 1
                    left = evaluate(spec.left, spec, domains, tables, work)[0]
                    right = evaluate(spec.right, spec, domains, tables, work, side='b')[0]
                    if left != right:
                        witnesses.append({'model': shown, 'a': left, 'b': right})
                        answer, comparison = 'Refuted', 'counterexample-model'
                        break
                except Fault as error:
                    witnesses.append({'model': shown, 'fault': str(error)})
                    answer, comparison = 'Refuted', 'semantic-fault'
                    break
            if answer == 'Refuted': break
        if answer != 'Refuted':
            need(seen == expected, 'same-under: closed-form model count mismatch; coverage refused')
            if admitted:
                answer, comparison = 'Found', 'same-on-models-up-to-' + str(maximum)
            else:
                comparison = 'vacuous'; unresolved = ['premises have no model in the declared finite class']
    except BudgetStop as error:
        unresolved = [str(error)]
    identity()
    result = card(problem={'interpretation_sha256': spec.source_digest, 'max_domain': maximum,
                          'integer_function_values': list(spec.integer_values),
                          'carrier_scope': 'nonempty labeled carriers of each size 1..N; integer domains are initial segments 0..n-1',
                          'premises': interpretation['premises'], 'theories': [a_data['theory'], b_data['theory']]},
        candidate={'a': a_data, 'b': b_data, 'interpretation': interpretation},
        semantics={'profile': 'zal/finite-ladder-evaluation/1', 'arithmetic': 'checked i128', 'logic': 'eager',
                   'semantic_bound': interpretation['b'], 'symbol_bounds': {n: entry['b'] for n, entry in interpretation['definitions'].items()},
                   'timeout_means': 'unknown', 'fault_means': 'refutation of declared evaluation bound or definedness'},
        evidence={'membership': {'checker': identity()}, 'coverage': {'closed_form_models': expected, 'visited_models': seen,
                  'premise_models': admitted, 'work': work.used, 'budget_work': budget}, 'witnesses': witnesses},
        answer=answer, unresolved=unresolved)
    result['comparison'] = comparison
    return result


def cli(args):
    try:
        result = check(*(loads(read_bytes(p).decode('utf-8')) for p in (args.a, args.b, args.interpretation)), args.max_domain, args.budget_work)
        print(json.dumps(result, indent=2))
        return {'Found': 0, 'Refuted': 1, 'Unknown': 2}[result['result']['answer']]
    except (ValueError, KeyError, TypeError, AttributeError, RecursionError, OSError) as error:
        print(json.dumps({'status':'refused','reason':'same-under: ' + str(error),'authority':'none'}))
        return 2
