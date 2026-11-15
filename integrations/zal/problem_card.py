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
    form: str = 'witness-search'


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
    form = document.get('form', 'witness-search')
    need(form in {'witness-search', 'decision'}, 'unsupported problem form')
    body = 'decision' if form == 'decision' else 'predicate'
    keys(document, {'schema', 'id', 'types', 'instance_type', 'answer_type', body, 'semantic_bound', 'assumptions'},
         {'form'}, where='problem card')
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
    # Each (x, y) is one predicate decision in the relation table. Capping the
    # product by MAX_CASES bounds the complete answer-universe check, rather
    # than just its number of input rows. Never truncate Y to fit that cap.
    need(all(type(c) is int and c > 0 for c in counts) and counts[0] * counts[1] <= MAX_CASES,
         'problem D x Y exceeds finite relation case allowance')
    domains = [tuple(canonical(wire_value(types, t, value)) for value in types.values(t, MAX_CASES))
               for t in (input_type, answer_type)]
    need([len(d) for d in domains] == counts and all(len(set(d)) == len(d) for d in domains),
         'finite type enumeration count or encoding mismatch')
    if form == 'decision':
        need(set(domains[1]) == {'false', 'true'}, 'decision form requires the Boolean answer universe {false,true}')
    return Problem(canonical(document), *domains,
                   compile_program(document[body], {'x'} if form == 'decision' else {'x', 'y'}),
                   bound(document['semantic_bound']), form)


def interpret(problem, work):
    answers, faults = [], []
    for x in problem.inputs:
        row = []
        for y in problem.universe:
            work.charge()
            try:
                environment = {'x': json.loads(x)}
                if problem.form == 'witness-search':
                    environment['y'] = json.loads(y)
                result, _ = evaluate(problem.predicate, environment, problem.steps, work)
                if type(result) is not bool:
                    raise Fault('problem-predicate-must-return-Boolean')
                matches = (result == json.loads(y)) if problem.form == 'decision' else result
                if matches:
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
    return assessed_relation(problem, relation, work.used)


def assessed_relation(problem, relation, work_used):
    faulted = {canonical(json.loads(f)['input']) for f in relation.faults}
    empty = [json.loads(x) for x, row in zip(relation.inputs, relation.answers) if not row and x not in faulted]
    status = 'Refuted' if relation.faults or empty else 'Found'
    return {'schema': 'zal/problem-check/1', 'status': status, 'authority': 'none',
            'instances': len(relation.inputs), 'answer_universe': len(relation.universe),
            'interpretation_defined': not relation.faults, 'pointwise_realizable': not empty and not relation.faults,
            'no_answer': empty, 'no_answer_count': len(empty),
            'faults': [json.loads(f) for f in relation.faults], 'work': work_used,
            'evidence_card': problem_evidence(problem, relation, status, work_used)}


def problem_evidence(problem, relation, status, work):
    document = json.loads(problem.statement)
    faulted = {canonical(json.loads(f)['input']) for f in relation.faults} if relation else set()
    return card(problem={'id': document['id'], 'version_sha256': digest(document),
                         'statement': {'kind': 'problem-card', 'sha256': digest(document)},
                         'domains': {'instances': len(problem.inputs), 'answers': len(problem.universe)},
                         'assumptions': document['assumptions'], 'semantics_version': identity()},
                candidate=document, answer=status,
                semantics={'semantic_bound': document['semantic_bound'], 'timeout_means': 'unknown',
                           'fault_means': 'invalid predicate on the named pair', 'undefined_means': 'invalid predicate'},
                unresolved=['enumeration'] if status == 'Unknown' else [],
                evidence={'coverage': {'pairs': len(problem.inputs) * len(problem.universe) if relation else None,
                                       'work': work, 'completed': relation is not None},
                          'witnesses': ([json.loads(f) for f in relation.faults] +
                                        [{'input': json.loads(x), 'reason': 'no-answer'} for x, row in zip(relation.inputs, relation.answers) if not row and x not in faulted]) if relation else []})


# The source identity is independent of the shift adapter, avoiding a circular
# claim that a problem statement gets its meaning from a proposed reduction.
from pathlib import Path
import finite_program as _program
import finite_evidence as _evidence
from finite_evidence import read_bytes, read_json, sha
_FILES = (Path(__file__), Path(_program.__file__), Path(_evidence.__file__), Path(adt.__file__),
          Path(__file__).parent / 'zal_notation/core.py', Path(__file__).parent / 'zal_notation/reasoning.py')
_LOADED = {p.name: sha(read_bytes(p)) for p in _FILES}


def identity():
    from workflow import checker_identity
    need({p.name: sha(read_bytes(p)) for p in _FILES} == _LOADED, 'problem interpreter source changed; restart before checking')
    return digest({'sources': _LOADED, 'environment': checker_identity()})


def generate(path, *, budget_work, with_evidence=False):
    """Full relation, with tagged no-answer and fault observations for transport.

A no-answer observation is never a mathematical answer. Shift checking uses
interpret() directly, preserving the empty set instead of this transport tag.
"""
    from zal_notation.reasoning import validate_table
    path = Path(path)
    raw = read_bytes(path)
    path = path.absolute()
    problem = admit(read_json(path))
    work = Work(budget_work)
    from finite_program import BudgetStop
    try:
        relation = interpret(problem, work)
    except BudgetStop as error:
        error.problem, error.work_used = problem, work.used
        error.source_path, error.source_raw = path, raw
        raise
    outputs, indices, rows = [], {}, []
    for x, answers in zip(relation.inputs, relation.answers):
        observations = [{'kind': 'answer', 'value': json.loads(y)} for y in answers]
        observations += [{'kind': 'fault', 'value': json.loads(f)} for f in relation.faults if canonical(json.loads(f)['input']) == x]
        if not observations: observations = [{'kind': 'no-answer'}]
        row = []
        for output in observations:
            key = canonical(output)
            if key not in indices:
                indices[key] = len(outputs)
                outputs.append(output)
            row.append(indices[key])
        rows.append(row)
    inputs = [json.loads(x) for x in relation.inputs]
    table = {'schema': 'zal.finite-table/1', 'id': 'generated-problem', 'version': 1,
             'inputs': inputs, 'outputs': outputs, 'rows': rows,
             'origin': {'generator': 'zal.problem-table/1', 'source': {'kind': 'problem-card', 'path': str(path)},
                        'source_sha256': sha(raw), 'checker_identity': identity(), 'profile': PROFILE,
                        'domain_digest': digest(inputs), 'row_count': len(inputs),
                        'answer_universe_digest': digest([json.loads(y) for y in relation.universe]),
                        'verification_work': work.used,
                        'scope': 'complete declared D x Y; tagged no-answer/fault observations are not valid answers'}}
    validate_table(table)
    need(read_bytes(path) == raw, 'problem source changed during interpretation')
    if with_evidence:
        result = assessed_relation(problem, relation, work.used)
        bind_file(result, path, raw)
        return table, result
    return table


def bind_file(result, path, raw):
    """File verdicts name the verified raw version, not only normalized JSON."""
    result['source_sha256'] = sha(raw)
    problem = result['evidence_card']['problem']
    problem['version_sha256'] = sha(raw)
    problem['statement'] = {'kind': 'problem-card', 'path': str(Path(path).absolute()), 'sha256': sha(raw)}


def check_path(path, *, budget_work):
    raw = read_bytes(path)
    result = assessment(read_json(path), budget_work=budget_work)
    need(read_bytes(path) == raw, 'problem source changed during interpretation')
    bind_file(result, path, raw)
    return result


def add_command(sub):
    commands = sub.add_parser('problem', help='Interpret a finite problem statement, including its entire answer universe').add_subparsers(dest='action', required=True)
    for action in ('check', 'table'):
        p = commands.add_parser(action)
        p.add_argument('source', type=Path)
        p.add_argument('--budget-work', type=int, required=True)
        p.add_argument('--out', type=Path, required=action == 'table')


def main(options):
    import sys
    from finite_program import BudgetStop
    from finite_evidence import write_json
    try:
        if options.action == 'check':
            result = check_path(options.source, budget_work=options.budget_work)
            if options.out: write_json(options.out, result)
        else:
            table, result = generate(options.source, budget_work=options.budget_work, with_evidence=True)
            write_json(options.out, table)
            result['table'] = str(options.out)
        print(json.dumps(result))
        return {'Found': 0, 'Refuted': 1, 'Unknown': 2}[result['status']]
    except BudgetStop as error:
        result = {'status': 'Unknown', 'reason': 'verification-budget-exhausted', 'authority': 'none',
                  'evidence_card': problem_evidence(error.problem, None, 'Unknown', error.work_used)}
        bind_file(result, error.source_path, error.source_raw)
        print(json.dumps(result))
        return 2
    except (ValueError, OSError, UnicodeError) as error:
        print(json.dumps({'status': 'refused', 'reason': str(error), 'authority': 'none'}), file=sys.stderr)
        return 2
