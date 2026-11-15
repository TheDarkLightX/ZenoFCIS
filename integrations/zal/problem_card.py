"""Finite problem statements interpreted by ZAL, never supplied answer lists.

The predicate is the problem's test. Its finite expression semantics and its
execution bound belong to the pinned statement, not to a shift proposal.
"""
from dataclasses import dataclass
import json

import adt
from finite_evidence import card
from finite_program import Fault, Work, bound, compile_program, evaluate
from zal_notation.core import canonical, digest, keys, name, need
from zal_notation.reasoning import MAX_CASES

PROFILE = 'zal/problem-card/1'


@dataclass(frozen=True)
class Problem:
    statement: str
    inputs: tuple[str, ...]
    universe: tuple[str, ...]
    predicate: tuple
    steps: int


@dataclass(frozen=True)
class Relation:
    inputs: tuple[str, ...]
    universe: tuple[str, ...]
    answers: tuple[tuple[str, ...], ...]
    faults: tuple[str, ...] = ()


def wire_value(types, ty, value):
    """Expose the existing finite type enumeration as lossless JSON values."""
    target = types.resolve(ty)
    if isinstance(target, adt.Decl):
        if target.form == 'record':
            return {key: wire_value(types, field, item) for (key, field), item in zip(target.body, value)}
        case, payload = value
        payload_type = dict(target.body)[case]
        return {'case': case, 'value': None if payload_type is None else wire_value(types, payload_type, payload)}
    if target.kind == 'unit':
        return None
    if target.kind in {'bytes', 'bytes_max'}:
        return {'hex': value.hex()}
    if target.kind == 'list':
        return [wire_value(types, target.args[0], item) for item in value]
    return value


def admit(document):
    canonical(document)
    keys(document, {'schema', 'id', 'types', 'instance_type', 'answer_type', 'predicate', 'semantic_bound', 'assumptions'},
         where='problem card')
    need(document['schema'] == PROFILE, 'unsupported problem schema')
    name(document['id'], 'problem identity')
    need(type(document['types']) is dict and all(type(k) is str and type(v) is str for k, v in document['types'].items()), 'finite type declarations required')
    need(type(document['instance_type']) is str and type(document['answer_type']) is str, 'finite domain type names required')
    need(type(document['assumptions']) is list and all(type(s) is str for s in document['assumptions']),
         'assumptions must be explicit strings')
    types = adt.Types(tuple(sorted((adt.parse_decl(n, body) for n, body in document['types'].items()), key=lambda d: d.name)))
    input_type = adt.Ty('ref', (document['instance_type'],))
    answer_type = adt.Ty('ref', (document['answer_type'],))
    need(input_type.args[0] in types.by_name and answer_type.args[0] in types.by_name, 'unknown problem domain type')
    counts = [types.cardinality(t) for t in (input_type, answer_type)]
    need(all(type(c) is int and c > 0 for c in counts) and counts[0] * counts[1] <= MAX_CASES,
         'problem D x Y exceeds finite relation case allowance')
    domains = [tuple(canonical(wire_value(types, t, value)) for value in types.values(t, MAX_CASES))
               for t in (input_type, answer_type)]
    need([len(d) for d in domains] == counts and all(len(set(d)) == len(d) for d in domains),
         'finite type enumeration count or encoding mismatch')
    return Problem(canonical(document), *domains, compile_program(document['predicate'], {'x', 'y'}),
                   bound(document['semantic_bound']))


def interpret(problem, work):
    answers, faults = [], []
    for x in problem.inputs:
        row = []
        for y in problem.universe:
            work.charge()
            try:
                result, _ = evaluate(problem.predicate, {'x': json.loads(x), 'y': json.loads(y)}, problem.steps, work)
                if type(result) is not bool:
                    raise Fault('problem-predicate-must-return-Boolean')
                if result:
                    row.append(y)
            except Fault as error:
                faults.append(canonical({'input': json.loads(x), 'answer': json.loads(y), 'reason': str(error)}))
        answers.append(tuple(row))
    return Relation(problem.inputs, problem.universe, tuple(answers), tuple(faults))


def assessment(document, *, budget_work):
    from finite_program import BudgetStop
    problem = admit(document)
    work = Work(budget_work)
    try:
        relation = interpret(problem, work)
    except BudgetStop:
        return {'status': 'Unknown', 'work': work.used, 'authority': 'none',
                'evidence_card': problem_evidence(problem, None, 'Unknown', work.used)}
    empty = [json.loads(x) for x, row in zip(relation.inputs, relation.answers) if not row]
    status = 'Refuted' if relation.faults else 'Found'
    return {'schema': 'zal/problem-check/1', 'status': status, 'authority': 'none',
            'instances': len(relation.inputs), 'answer_universe': len(relation.universe),
            'pointwise_realizable': not empty and not relation.faults, 'no_answer': empty,
            'faults': [json.loads(f) for f in relation.faults], 'work': work.used,
            'evidence_card': problem_evidence(problem, relation, status, work.used)}


def problem_evidence(problem, relation, status, work):
    document = json.loads(problem.statement)
    return card(problem={'id': document['id'], 'version_sha256': digest(document),
                         'statement': {'kind': 'problem-card', 'sha256': digest(document)},
                         'domains': {'instances': len(problem.inputs), 'answers': len(problem.universe)},
                         'assumptions': document['assumptions'], 'semantics_version': PROFILE},
                candidate=document, answer=status,
                semantics={'semantic_bound': document['semantic_bound'], 'timeout_means': 'unknown',
                           'fault_means': 'invalid predicate on the named pair', 'undefined_means': 'invalid predicate'},
                unresolved=['enumeration'] if status == 'Unknown' else [],
                evidence={'coverage': {'pairs': len(problem.inputs) * len(problem.universe) if relation else None,
                                       'work': work},
                          'witnesses': [json.loads(f) for f in relation.faults] if relation else []})
