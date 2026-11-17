"""Per-case decoder search over a declared piece grammar (`shift_family.py search`); the shift judge decides.

The search space and its evaluation are kept apart, as in algebraic dynamic programming:
- the space is a decoder skeleton with one hole per case of a declared case split, and one piece grammar (leaves,
  guards, form rules, a size bound with its reason) that fills every hole;
- the judge (`shift_family.check_path`, witness mode `cases`) judges max(a_k) combined cards, card i putting piece i
  in every hole, at every development and held-out binding; its per-case report gives, for each case, the exact
  failing-input count of each obligation, the first witness, the case's verification work and a digest of the
  decoder's outputs on that case;
- the evaluation folds those verdicts under four algebras: exists (Boolean), count (counting), smallest (tropical
  min-plus over node size) and the Pareto set over (size, verification work at the largest judged value).

Exactness rests on factorisation: the decoder's output at an input depends only on the piece of that input's case,
and every obligation is decided for one input at a time. The search checks this syntactically before any judge call
(`check_skeleton`, `check_obligations`) and refuses otherwise. It blocks every fold on an Unknown or unresolved
piece, treats a case with no correct piece as "none in this grammar", refuses a budget that could bind on any card
of the product (measured from the judge's own per-case work), and replays the chosen whole cards through the
unchanged family judge before any Found is reported. Per-case refutations are written as checker-decided negatives
scoped to the case and the binding.

Nothing here decides an obligation. Every count, witness and work figure is the judge's.
"""
from copy import deepcopy
import itertools
import json
import os
from pathlib import Path
import time

import finite_program as program
import shift_cases
import shift_check as judge
import shift_family
import shift_family_card as cards
from finite_evidence import read_bytes, sha
from zal_notation.core import MAX_BYTES, canonical, digest, keys, loads, name, need

REQUEST = 'zal/shift-search-request/1'
RESULT = 'zal/shift-search-result/1'
REFUTATION = 'zal/shift-search-refutation/1'
HOLE = 'hole'
EXIT = {'Found': 0, 'Refuted': 1, 'Unknown': 2}
# The obligations that shift_check.check decides for one source input at a time: C1 and the decoder fault for each
# (input, target answer) pair, C2 and nonvacuity for each input (shift_check.check, the per-input loop). An
# obligation outside this set (for example one that relates two inputs) would make per-case factorisation unsound,
# so a request that requires one is refused. The encoder and decoder failure sites are per input as well.
PER_INPUT_OBLIGATIONS = frozenset({'C1', 'C2', 'nonvacuity'})
# The declared form rules this enumerator knows. Each removes syntactic duplicates only.
FORM_RULES = frozenset({'distinct-branches', 'no-repeated-enclosing-guard'})
# Operations whose evaluation visits each term at most once (no quantifier, range or graph search), so the node
# count of an expression bounds its steps (finite_program.evaluate charges one step per visited term).
LOOP_FREE = frozenset({'const', 'var', 'param', 'get', 'record', 'list', 'if', 'let', 'and', 'or', 'not',
                       'eq', 'ne', 'lt', 'le', 'gt', 'ge', 'add', 'sub', 'mul', 'div', 'mod'})
# Replays use the least positive first-k listing: verification work and verdicts do not depend on the witness mode
# or K (SHIFT_WITNESSES.md), and a Found card lists nothing.
REPLAY_WITNESSES = 1


class Refusal(ValueError):
    """The request cannot be searched exactly; nothing was judged."""


def refuse(condition, message):
    if not condition:
        raise Refusal('shift search: ' + message)


# --- expressions -------------------------------------------------------------------------------------------------

def children(term):
    """(index, child) pairs of an expression term, in evaluation order of their positions."""
    op, args = term[0], term[1:]
    if op in {'const', 'var', 'param', HOLE}:
        return []
    if op == 'record':
        return [(key, value) for key, value in sorted(args[0].items())]
    if op in {'all', 'any', 'sum', 'let'}:
        return [(2, args[1]), (3, args[2])]
    return [(i + 1, value) for i, value in enumerate(args)]


def free_variables(term, bound=frozenset()):
    op = term[0]
    if op == 'var':
        return set() if term[1] in bound else {term[1]}
    if op in {'all', 'any', 'sum', 'let'}:
        return free_variables(term[2], bound) | free_variables(term[3], bound | {term[1]})
    out = set()
    for _, child in children(term):
        out |= free_variables(child, bound)
    return out


def operations(term):
    out = {term[0]}
    for _, child in children(term):
        out |= operations(child)
    return out


def nodes(term):
    """AST node count with holes counted as zero (shift_family_card.expression_nodes for hole-free terms)."""
    if term[0] == HOLE:
        return 0
    if term[0] in {'const', 'var', 'param'}:
        return 1
    return 1 + sum(nodes(child) for _, child in children(term))


def holes(term, path=()):
    if term[0] == HOLE:
        return [(term[1], path)]
    out = []
    for index, child in children(term):
        out.extend(holes(child, path + (index,)))
    return out


def at(term, path):
    for index in path:
        term = dict(children(term))[index]
    return term


def fill(term, pieces):
    """Replace every hole by its case's piece expression."""
    if term[0] == HOLE:
        return deepcopy(pieces[term[1]])
    op, args = term[0], term[1:]
    if op in {'const', 'var', 'param'}:
        return deepcopy(term)
    if op == 'record':
        return [op, {key: fill(value, pieces) for key, value in args[0].items()}]
    if op in {'all', 'any', 'sum', 'let'}:
        return [op, args[0], fill(args[1], pieces), fill(args[2], pieces)]
    return [op, *[fill(value, pieces) for value in args]]


# --- the syntactic factorisation checks --------------------------------------------------------------------------

def check_skeleton(skeleton, cases):
    """Check that each hole is reached only by inputs of its own case, and derive the case expression over x.

    Rules (all syntactic):
    - each declared case has exactly one hole, and there is no other hole;
    - the smallest subterm holding every hole (the dispatch) is a tree of conditionals whose branches are holes or
      further dispatch conditionals, and whose guards hold no hole;
    - every guard reads only x and let-names, bound on the way to the dispatch, whose values read only x (and earlier
      such names); quantifier-bound names are not readable by guards;
    - guards and those let values are loop-free, so the derived case expression's node count bounds its steps.
    Then, at any input x, every evaluation of the dispatch selects the same hole, the one of x's case; a piece can
    therefore affect the decoder's output only on the inputs of its own case.
    """
    found = holes(skeleton)
    labels = [h for h, _ in found]
    refuse(all(type(h) is str for h in labels), 'hole names must be strings')
    refuse(sorted(labels) == sorted(cases) and len(set(labels)) == len(labels),
           'the skeleton needs exactly one hole per declared case and no other hole')
    paths = [p for _, p in found]
    common = []
    for step in zip(*paths):
        if len(set(step)) != 1:
            break
        common.append(step[0])
    if len(paths) > 1:
        common = common[:min(len(p) for p in paths)]
    common = tuple(common)
    # The way to the dispatch: collect let-names in scope and whether their values read only x.
    x_only, term, lets = set(), skeleton, []
    for index in common:
        if term[0] == 'let' and index == 3:
            value = term[2]
            if free_variables(value) <= {'x'} | x_only and operations(value) <= LOOP_FREE:
                x_only.add(term[1])
                lets.append((term[1], value))
        term = dict(children(term))[index]
    dispatch = term

    def derive(term):
        if term[0] == HOLE:
            return ['const', term[1]]
        refuse(term[0] == 'if', 'every branch of the dispatch must be a case hole or a further conditional')
        guard, then, other = term[1], term[2], term[3]
        refuse(not holes(guard), 'a hole may not sit in a guard')
        refuse(free_variables(guard) <= {'x'} | x_only,
               'a dispatch guard may read only x and let-names bound to expressions over x')
        refuse(operations(guard) <= LOOP_FREE, 'a dispatch guard must be loop-free')
        return ['if', deepcopy(guard), derive(then), derive(other)]

    expression = derive(dispatch)
    used = free_variables(expression)
    for let_name, value in reversed(lets):
        if let_name in used:
            expression = ['let', let_name, deepcopy(value), expression]
            used = free_variables(expression)
    refuse(used <= {'x'}, 'the derived case expression must read only x')
    return {'schema': shift_cases.PROFILE, 'cases': list(cases),
            'program': {'schema': program.PROFILE, 'expression': expression},
            'semantic_bound': {'steps': cards.expression_nodes({'expression': expression}),
                               'reason': 'Derived from the skeleton dispatch. Loop-free: every term is visited at '
                                         'most once, so the node count bounds the steps.'}}


def check_obligations(card):
    """Every required obligation must be decided for one input at a time (PER_INPUT_OBLIGATIONS)."""
    required = card.get('required')
    refuse(type(required) is list and all(type(o) is str for o in required), 'base card needs a required list')
    strength = card.get('strength')
    refuse(type(strength) is str and strength in judge.STRENGTH, 'unknown shift strength')
    for obligation in sorted(set(required) | judge.STRENGTH[strength]):
        refuse(obligation in PER_INPUT_OBLIGATIONS, 'obligation is not decided per input: ' + obligation +
               '; per-case factorisation would be unsound')


# --- the piece grammar -------------------------------------------------------------------------------------------

def admit_grammar(grammar, allowance):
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
                               str(allowance) + ' pieces)')
    terms = sorted({t for size in by_size for t in by_size[size]}, key=lambda t: (nodes(expression(t)), text(t)))
    width = max(3, len(str(len(terms) - 1)))
    return [{'id': 't' + str(i).zfill(width), 'text': text(t), 'size': nodes(expression(t)),
             'expression': expression(t)} for i, t in enumerate(terms)]


# --- admission ---------------------------------------------------------------------------------------------------

def named_value(value, label):
    keys(value, {'value', 'reason'}, where=label)
    refuse(type(value['value']) is int and value['value'] > 0, label + ' must be a positive integer')
    refuse(type(value['reason']) is str and bool(value['reason'].strip()), label + ' needs its reason')
    return value['value']


def admit(path):
    path = Path(path)
    raw = read_bytes(path)
    request = loads(raw.decode('utf-8'))
    keys(request, {'schema', 'id', 'base', 'decoder', 'grammar', 'values', 'budget_work', 'machine_row_allowance',
                   'card_allowance', 'replay_allowance'}, where='shift search request')
    refuse(request['schema'] == REQUEST, 'unsupported search request schema')
    name(request['id'], 'search identity')
    keys(request['base'], {'path', 'sha256'}, where='base family card')
    base_path = path.parent / request['base']['path']
    base_raw = read_bytes(base_path)
    refuse(sha(base_raw) == request['base']['sha256'], 'base family card digest mismatch')
    base = loads(base_raw.decode('utf-8'))
    refuse(type(base) is dict and 'decoder' not in base, 'the base family card must declare no decoder')
    check_obligations(base)                            # before any admission that could accept other obligations
    document, source = cards.admit(base, base_path.parent)
    refuse(len(source.parameters) == 1, 'search needs a family with exactly one parameter (the cost binding is its '
                                        'largest judged value)')
    decoder = request['decoder']
    keys(decoder, {'interface', 'skeleton', 'cases'}, where='search decoder')
    refuse(decoder['interface'] in {"g: D x Y' -> Y", "g: Y' -> Y"}, 'unsupported decoder interface')
    refuse(decoder['interface'] == "g: D x Y' -> Y", 'the case split reads x, so the decoder must read x')
    cases = decoder['cases']
    refuse(type(cases) is list and bool(cases) and all(type(c) is str and c for c in cases)
           and len(set(cases)) == len(cases), 'cases must be distinct nonempty strings')
    split = check_skeleton(decoder['skeleton'], cases)
    card_allowance = named_value(request['card_allowance'], 'card allowance')
    pieces = admit_grammar(request['grammar'], card_allowance)
    values = request['values']
    keys(values, {'development', 'held_out', 'replay_held_out'}, where='search values')
    files = {role: path.parent / values[role] for role in values}
    return {'path': path, 'raw': raw, 'request': request, 'base_path': base_path, 'base_raw': base_raw,
            'document': document, 'source': source, 'split': split, 'pieces': pieces, 'files': files,
            'budget_work': named_value(request['budget_work'], 'budget work'),
            'machine_row_allowance': named_value(request['machine_row_allowance'], 'machine row allowance'),
            'card_allowance': card_allowance,
            'replay_allowance': named_value(request['replay_allowance'], 'replay allowance')}


def card(admitted, chosen, card_dir):
    """The whole family card of one decoder: the base card with the skeleton filled by the chosen pieces."""
    document = loads(admitted['base_raw'].decode('utf-8'))
    for side in ('source', 'target'):
        document[side]['path'] = str((admitted['base_path'].parent / document[side]['path']).absolute())
    expression = fill(admitted['request']['decoder']['skeleton'],
                      {case: piece['expression'] for case, piece in chosen.items()})
    document['id'] = admitted['request']['id'] + '-' + '-'.join(chosen[c]['id'] for c in admitted['split']['cases'])
    document['decoder'] = {'interface': admitted['request']['decoder']['interface'],
                           'program': {'schema': program.PROFILE, 'expression': expression}}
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
    resolved = True
    for instance in instances:
        report = instance.get('case_report')
        if report is None or not report.get('cases'):
            resolved = False
            continue
        entry = next(e for e in report['cases'] if e['case'] == case)
        if any(o['first'] is not None for o in entry['failures'].values()):
            return 'wrong'
        if instance['verdict'] == 'Unknown' or not report['completed']:
            resolved = False
    return 'correct' if resolved else 'unresolved'


def dominates(a, b):
    return a[0] <= b[0] and a[1] <= b[1] and (a[0] < b[0] or a[1] < b[1])


def front(points):
    """Non-dominated items of [(point, payload)]; ties kept."""
    return [(point, item) for point, item in points if not any(dominates(other, point) for other, _ in points)]


def folds(correct, size, work, skeleton, shared):
    """exists, syntactic count, smallest (tropical) and Pareto (size, work) over the product of correct pieces.

    correct[k]: correct piece ids of case k; size[p]; work[k][p]: piece p's verification work on case k at the cost
    binding; shared: the work outside every case at that binding. Pareto is computed per case and combined by
    Minkowski sum, which is exact because size and work are both sums over the cases.
    """
    cases = list(correct)
    exists = all(correct[k] for k in cases)
    count = 1
    for k in cases:
        count *= len(correct[k])
    if not exists:
        return {'exists': False, 'syntactic_count': 0, 'smallest': None, 'pareto': []}
    minima = {k: min(size[p] for p in correct[k]) for k in cases}
    argmin = [[p for p in correct[k] if size[p] == minima[k]] for k in cases]
    smallest = {'size': skeleton + sum(minima.values()),
                'decoders': [list(d) for d in itertools.product(*argmin)]}
    fronts = [front([((size[p], work[k][p]), p) for p in correct[k]]) for k in cases]
    combined = {}
    for choice in itertools.product(*fronts):
        point = (skeleton + sum(pt[0] for pt, _ in choice), shared + sum(pt[1] for pt, _ in choice))
        combined.setdefault(point, []).append([p for _, p in choice])
    kept = front([(point, None) for point in combined])
    pareto = [{'size': point[0], 'work': point[1], 'decoders': combined[point]} for point, _ in sorted(kept)]
    return {'exists': True, 'syntactic_count': count, 'smallest': smallest, 'pareto': pareto}


def distinct_functions(correct, digests):
    """Product over the cases of the number of distinct output digests (at every judged binding) among correct
    pieces: the number of distinct decoder functions on the judged domain."""
    total = 1
    per_case = {}
    for k, ids in correct.items():
        per_case[k] = len({digests[k][p] for p in ids})
        total *= per_case[k]
    return total, per_case


def budget_need(shared, work, cases):
    """Per binding: the largest verification work of any card of the whole product (every piece in every case)."""
    return {binding: shared[binding] + sum(max(work[binding][k].values()) for k in cases) for binding in shared}


# --- the search --------------------------------------------------------------------------------------------------

def search_path(path, *, out, _judge=None):
    started = time.monotonic()
    admitted = admit(path)
    out = shift_family.new_destination(out)
    request, split, pieces = admitted['request'], admitted['split'], admitted['pieces']
    cases = split['cases']
    files = admitted['files']
    budget = admitted['budget_work']
    allowance = admitted['machine_row_allowance']
    family_check = _judge or shift_family.check_path
    # Value files are admitted by the family judge's own preflight on the first card.
    out.mkdir(parents=True)
    (out / 'pieces.json').write_text(cards.exchange_text({'schema': 'zal/shift-search-pieces/1',
                                                          'pieces': pieces}), encoding='utf-8')
    (out / 'case-split.json').write_text(cards.exchange_text(split), encoding='utf-8')
    by_id = {p['id']: p for p in pieces}
    records = []
    judge_seconds = 0.0
    for index, piece in enumerate(pieces):
        target, card_sha = card(admitted, {c: piece for c in cases}, out / 'cards')
        t0 = time.monotonic()
        result = family_check(target, development=files['development'], held_out=files['held_out'],
                              budget_work=budget, machine_row_allowance=allowance, out=out / 'runs' / str(index),
                              witness_mode='cases', case_split=split)
        judge_seconds += time.monotonic() - t0
        instances = result['development'] + result['held_out']
        records.append({'piece': piece['id'], 'card': str(target), 'card_sha256': card_sha,
                        'status': result['status'], 'instances': instances})
    judged_seconds = judge_seconds
    bindings = [canonical(i['bindings']) for i in records[0]['instances']]
    parameter = next(iter(loads(bindings[0])))
    development = [canonical(b) for b in loads(read_bytes(files['development']).decode('utf-8'))['values']]
    cost_binding = max(bindings, key=lambda b: loads(b)[parameter])
    verdicts = {k: {} for k in cases}
    development_correct = {k: [] for k in cases}
    work = {b: {k: {} for k in cases} for b in bindings}
    digests = {k: {} for k in cases}
    shared = {b: set() for b in bindings}
    for record in records:
        for k in cases:
            verdicts[k][record['piece']] = piece_verdict(k, record['instances'])
            if piece_verdict(k, [i for i in record['instances'] if canonical(i['bindings']) in development]) == \
                    'correct':
                development_correct[k].append(record['piece'])
        for instance in record['instances']:
            report = instance.get('case_report') or {}
            binding = canonical(instance['bindings'])
            if report.get('completed'):
                shared[binding].add(report['shared_work'])
                for entry in report['cases']:
                    work[binding][entry['case']][record['piece']] = entry['work']
        for k in cases:
            digests[k][record['piece']] = tuple(
                next(e for e in (i.get('case_report') or {}).get('cases') or [{'case': k, 'decoded_sha256': None}]
                     if e['case'] == k)['decoded_sha256'] for i in record['instances'])
    correct = {k: [p for p in verdicts[k] if verdicts[k][p] == 'correct'] for k in cases}
    unresolved = {k: [p for p in verdicts[k] if verdicts[k][p] == 'unresolved'] for k in cases}
    blocked = []
    if any(unresolved.values()):
        blocked.append('unresolved-pieces')
    if any(len(values) != 1 for values in shared.values()):
        blocked.append('shared-work-differs-between-cards')
    need_by_binding = None
    combined_work = {b: max((i['work'] for r in records for i in r['instances']
                             if canonical(i['bindings']) == b and i['work'] is not None), default=None)
                     for b in bindings}
    if not blocked:
        shared_one = {b: next(iter(v)) for b, v in shared.items()}
        need_by_binding = budget_need(shared_one, work, cases)
        if any(n > budget for n in need_by_binding.values()):
            blocked.append('budget-could-bind')
    size = {p['id']: p['size'] for p in pieces}
    skeleton = nodes(request['decoder']['skeleton'])
    evaluation = None
    replays = []
    chosen = []
    if not blocked:
        shared_cost = next(iter(shared[cost_binding]))
        evaluation = folds(correct, size, {k: work[cost_binding][k] for k in cases}, skeleton, shared_cost)
        distinct, distinct_per_case = distinct_functions(correct, digests)
        evaluation['distinct_function_count'] = distinct
        evaluation['distinct_functions_per_case'] = distinct_per_case
        if evaluation['exists']:
            seen = set()
            for decoder in evaluation['smallest']['decoders'] + [d for point in evaluation['pareto']
                                                                  for d in point['decoders']]:
                if tuple(decoder) not in seen:
                    seen.add(tuple(decoder)); chosen.append(decoder)
            if len(chosen) > admitted['replay_allowance']:
                blocked.append('replay-allowance-below-chosen-set')
    replay_seconds = 0.0
    if not blocked and chosen:
        for number, decoder in enumerate(chosen):
            selection = {c: by_id[p] for c, p in zip(cases, decoder)}
            target, card_sha = card(admitted, selection, out / 'replay-cards')
            t0 = time.monotonic()
            result = family_check(target, development=files['development'], held_out=files['replay_held_out'],
                                  budget_work=budget, machine_row_allowance=allowance,
                                  out=out / 'replays' / str(number), witness_mode='first-k',
                                  witnesses=REPLAY_WITNESSES)
            replay_seconds += time.monotonic() - t0
            judged = {}
            for instance in result['development'] + result['held_out']:
                binding = canonical(instance['bindings'])
                predicted = None
                if binding in work and binding in shared:
                    predicted = next(iter(shared[binding])) + sum(work[binding][c][p] for c, p in zip(cases, decoder))
                judged[binding] = {'verdict': instance['verdict'], 'work': instance['work'], 'predicted': predicted}
            agrees = result['status'] == 'Found' and all(
                v['verdict'] == 'Found' and (v['predicted'] is None or v['predicted'] == v['work'])
                for v in judged.values())
            replays.append({'decoder': decoder, 'nodes': skeleton + sum(size[p] for p in decoder),
                            'card': str(target), 'card_sha256': card_sha, 'status': result['status'],
                            'scope': result['scope'], 'bindings': judged, 'agrees': agrees})
        if not all(r['agrees'] for r in replays):
            blocked.append('replay-disagrees')
    # Per-case refutations: checker-decided negatives scoped to the case and the binding.
    refutations = []
    for index, record in enumerate(records):
        for instance in record['instances']:
            report = instance.get('case_report') or {}
            for entry in report.get('cases') or []:
                failed = {o: v for o, v in entry['failures'].items() if v['first'] is not None}
                if not failed:
                    continue
                piece = by_id[record['piece']]
                refutations.append({
                    'schema': REFUTATION, 'kind': 'counterexample', 'decided_by': 'shift_check witness-mode cases',
                    'scope': {'case': entry['case'], 'bindings': instance['bindings'],
                              'request_sha256': sha(admitted['raw']), 'base_sha256': request['base']['sha256'],
                              'skeleton_sha256': digest(request['decoder']['skeleton']),
                              'case_split_sha256': digest(split)},
                    'piece': {'id': piece['id'], 'text': piece['text'], 'sha256': digest(piece['expression'])},
                    'card': {'path': record['card'], 'sha256': record['card_sha256']},
                    'evidence': str(out / 'runs' / str(index) / instance['artifacts'] / 'evidence.json'),
                    'complete_counts': report.get('completed', False),
                    'failures': failed,
                    'statement': 'piece ' + piece['id'] + ' is wrong on case ' + entry['case'] + ' at ' +
                                 canonical(instance['bindings']) + ': the judge found a failing input of this case'})
    with (out / 'refutations.jsonl').open('w', encoding='utf-8') as stream:
        for row in refutations:
            line = canonical(row)
            need(len(line.encode('utf-8')) + 1 <= MAX_BYTES, 'refutation exceeds the exchange bound')
            stream.write(line + '\n')
    if blocked:
        status, answer = 'Unknown', 'blocked: ' + ', '.join(blocked)
    elif not evaluation['exists']:
        status, answer = 'Refuted', 'none in this grammar: no correct piece for case(s) ' + ', '.join(
            k for k in cases if not correct[k])
    else:
        status, answer = 'Found', 'found and replayed'
    values = sorted({loads(b)[parameter] for b in bindings})
    replay_values = sorted({loads(b)[parameter] for r in replays for b in r['bindings']})
    result = {
        'schema': RESULT, 'status': status, 'answer': answer, 'authority': 'none', 'blocked': blocked,
        'request': {'path': str(admitted['path'].absolute()), 'sha256': sha(admitted['raw'])},
        'case_split': split,
        'grammar': {'size_bound': request['grammar']['size_bound'], 'pieces': len(pieces),
                    'by_size': {str(s): sum(1 for p in pieces if p['size'] == s)
                                for s in sorted({p['size'] for p in pieces})},
                    'pieces_sha256': digest(pieces), 'a': {k: len(pieces) for k in cases}},
        'skeleton_nodes': skeleton,
        'judge_calls': {'combined_cards': len(records), 'combined_instances': sum(len(r['instances']) for r in records),
                        'replay_cards': len(replays),
                        'replay_instances': sum(len(r['bindings']) for r in replays)},
        'seconds': {'judging': round(judged_seconds, 3), 'replays': round(replay_seconds, 3),
                    'total': round(time.monotonic() - started, 3)},
        'per_case': {k: {'correct': correct[k], 'correct_count': len(correct[k]),
                         'correct_on_development': len(development_correct[k]),
                         'wrong_count': sum(1 for v in verdicts[k].values() if v == 'wrong'),
                         'unresolved': unresolved[k]} for k in cases},
        'cost_binding': loads(cost_binding),
        'budget': {'budget_work': budget, 'largest_product_work': need_by_binding,
                   'largest_combined_work': combined_work, 'could_bind': 'budget-could-bind' in blocked},
        'evaluation': evaluation,
        'replays': replays,
        'refutations': {'path': str(out / 'refutations.jsonl'), 'records': len(refutations)},
        'scope': ('replayed decoders finite checked at ' + parameter + ' in {' + ', '.join(map(str, replay_values))
                  + '}; folds over this grammar at ' + parameter + ' in {' + ', '.join(map(str, values)) + '}'
                  if status == 'Found' else 'no positive claim; folds at ' + parameter + ' in {' +
                  ', '.join(map(str, values)) + '} only'),
    }
    need(read_bytes(admitted['path']) == admitted['raw'], 'search request changed during the search')
    need(read_bytes(admitted['base_path']) == admitted['base_raw'], 'base card changed during the search')
    (out / 'result.json').write_text(cards.exchange_text(result), encoding='utf-8')
    return result
