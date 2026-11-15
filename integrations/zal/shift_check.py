"""Tool-native finite shift checking: C1, nonvacuity and C2.

Exact means existence equivalence with sound decoding; it does not assert
surjectivity onto every source answer. No search or cost optimum is claimed.
"""
from copy import deepcopy
import json
from pathlib import Path

import adt
import finite_program as program
import problem_card
import table_export
from finite_evidence import card, read_bytes, read_json, sha
from workflow import checker_identity
from zal_notation.core import canonical, digest, keys, name, need

PROFILE = 'zal/shift-card/1'
STRENGTH = {'exact': frozenset({'C1', 'C2'}), 'sound-for-yes': frozenset({'C1'}),
            'sound-for-no': frozenset({'C2'})}
OBLIGATIONS = frozenset({'C1', 'C2', 'nonvacuity'})
_FILES = [Path(__file__), Path(program.__file__), Path(problem_card.__file__), Path(adt.__file__)]
_LOADED = {p.name: sha(read_bytes(p)) for p in _FILES}


def identity():
    need({p.name: sha(read_bytes(p)) for p in _FILES} == _LOADED,
         'shift checker source changed; restart before checking')
    return digest({'sources': _LOADED, 'table_generator': table_export.identity(), 'interpreter': checker_identity()})


def statement(reference, base, work):
    keys(reference, {'kind', 'path', 'sha256'}, {'syntax', 'model_source', 'accepting_output'}, 'shift statement')
    need(type(reference['path']) is str, 'statement path required')
    path = (Path(base) / reference['path']).resolve()
    kind = reference['kind']
    need(kind in {'problem-card', 'zal-model', 'zal-export'},
         'unsupported statement kind; arbitrary contracts need the native Authority, not supplied tables')
    work.charge()
    if kind == 'zal-export':
        need('model_source' in reference, 'ZAL export needs its model source')
        table = table_export.generate(path, syntax=reference.get('syntax', 'symbolic'),
                                      model_source=(Path(base) / reference['model_source']).resolve())
        actual = table['origin']['source_sha256']
    else:
        raw = read_bytes(path)
        actual = sha(raw)
        need(actual == reference['sha256'], 'statement source digest mismatch: ' + str(path))
        if kind == 'problem-card':
            document = read_json(path)
            admitted = problem_card.admit(document)
            relation = problem_card.interpret(admitted, work)
            need(not relation.faults, 'problem predicate fault: ' + (relation.faults[0] if relation.faults else ''))
            need(read_bytes(path) == raw, 'statement changed during interpretation')
            return relation, {'id': document['id'], 'version_sha256': actual,
                              'statement': {'kind': kind, 'path': str(path), 'sha256': actual},
                              'domains': {'instances': len(relation.inputs), 'answer_universe': len(relation.universe)},
                              'assumptions': document['assumptions'], 'semantics_version': identity()}
        table = table_export.generate(path, syntax=reference.get('syntax', 'symbolic'))
        need(table['origin']['source_sha256'] == actual, 'model changed during interpretation')
    need(actual == reference['sha256'], 'statement source digest mismatch: ' + str(path))
    inputs = tuple(canonical(x) for x in table['inputs'])
    universe = tuple(canonical(y) for y in table['outputs'])
    predicate = None
    if 'accepting_output' in reference:
        specification = reference['accepting_output']
        keys(specification, {'program', 'semantic_bound'}, where='accepting-output predicate')
        predicate = program.compile_program(specification['program'], {'x', 'y'})
        predicate_steps = program.bound(specification['semantic_bound'])
    answers = []
    for x, row in zip(table['inputs'], table['rows']):
        work.charge()
        need(all('fault' not in table['outputs'][index] for index in row), 'model decision fault; endpoint is not a total decision problem')
        accepted = []
        for index in row:
            if predicate is not None:
                try:
                    result, _ = program.evaluate(predicate, {'x': x, 'y': table['outputs'][index]}, predicate_steps, work)
                except program.Fault as error:
                    raise ValueError('accepting-output predicate fault: ' + str(error)) from error
                need(type(result) is bool, 'accepting-output predicate must return Boolean')
                if not result:
                    continue
            accepted.append(universe[index])
        answers.append(tuple(accepted))
    problem = table_export.evidence(table)['problem']
    if predicate is not None:
        problem['statement']['accepting_output'] = deepcopy(reference['accepting_output'])
    return problem_card.Relation(inputs, universe, tuple(answers)), problem


def check(document, *, base='.', budget_work):
    canonical(document)
    keys(document, {'schema', 'source', 'target', 'encoder', 'required', 'strength', 'semantic_bound'},
         {'decoder'}, where='shift card')
    need(document['schema'] == PROFILE, 'unsupported shift card schema')
    for endpoint in ('source', 'target'):
        keys(document[endpoint], {'kind', 'path', 'sha256'}, {'syntax', 'model_source', 'accepting_output'}, endpoint)
    need(type(document['strength']) is str and document['strength'] in STRENGTH, 'unknown shift strength')
    required = document['required']
    need(type(required) is list and all(type(o) is str and o in OBLIGATIONS for o in required)
         and len(set(required)) == len(required), 'unknown or duplicate shift obligation')
    required = frozenset(required) | STRENGTH[document['strength']]
    if required & {'C2', 'nonvacuity'}:
        for endpoint in ('source', 'target'):
            reference = document[endpoint]
            need(reference['kind'] not in {'zal-model', 'zal-export'} or 'accepting_output' in reference,
                 endpoint + ': functional existence claim requires an accepting-output predicate')
    steps = program.bound(document['semantic_bound'])
    encoder = program.compile_program(document['encoder'], {'x'})
    decoder = interface = None
    need('C1' not in required or 'decoder' in document, 'C1 requires a decoder')
    if 'decoder' in document:
        keys(document['decoder'], {'interface', 'program'}, where='decoder')
        interface = document['decoder']['interface']
        need(interface in {"g: D x Y' -> Y", "g: Y' -> Y"}, 'unsupported decoder interface')
        decoder = program.compile_program(document['decoder']['program'], {'x', 'z'} if interface == "g: D x Y' -> Y" else {'z'})
    checked = {'encoder': {'attempted_inputs': 0}, 'obligations': sorted(required),
               'decoder': {'declared': decoder is not None,
                           'status': 'pending' if decoder is not None else 'no decoder was declared',
                           'attempted_answers': 0}}
    work = program.Work(budget_work)
    rows, failures, unresolved = [], {}, []
    claim_cases = dict.fromkeys(required, 0)
    source_problem = {'id': document['source'].get('path'), 'version_sha256': document['source'].get('sha256'),
                      'statement': deepcopy(document['source']), 'domains': {}, 'assumptions': [],
                      'semantics_version': identity()}
    target_problem, source, target = None, None, None

    def fail(obligation, **witness):
        failures.setdefault(obligation, {'obligation': obligation, **witness})

    try:
        source, source_problem = statement(document['source'], base, work)
        target, target_problem = statement(document['target'], base, work)
        targets = {x: row for x, row in zip(target.inputs, target.answers)}
        for x_text, p in zip(source.inputs, source.answers):
            work.charge()
            x = json.loads(x_text)
            row = {'input': x, 'source_answers': [json.loads(y) for y in p], 'decodings': []}
            rows.append(row)
            try:
                checked['encoder']['attempted_inputs'] += 1
                encoded, used = program.evaluate(encoder, {'x': x}, steps, work)
                row.update(encoded=encoded, encoder_steps=used)
                if canonical(encoded) not in targets:
                    raise program.Fault('encoder-output-outside-target-domain')
            except program.Fault as error:
                fail('encoder', input=x, reason=str(error))
                row['encoder_fault'] = str(error)
                continue
            q = targets[canonical(encoded)]
            row['target_answers'] = [json.loads(z) for z in q]
            for obligation, cases in (('C1', len(q)), ('C2', int(bool(p))), ('nonvacuity', 1)):
                if obligation in required:
                    claim_cases[obligation] += cases
            if 'nonvacuity' in required and not q:
                fail('nonvacuity', input=x, encoded=encoded, reason='empty-target-answer-set')
            if 'C2' in required and p and not q:
                fail('C2', input=x, encoded=encoded, reason='source-answer-exists-but-target-empty')
            if decoder is not None:
                for z_text in q:
                    z = json.loads(z_text)
                    environment = {'z': z, **({'x': x} if interface == "g: D x Y' -> Y" else {})}
                    try:
                        checked['decoder']['attempted_answers'] += 1
                        decoded, used = program.evaluate(decoder, environment, steps, work)
                        row['decodings'].append({'target_answer': z, 'decoded': decoded, 'steps': used})
                        if canonical(decoded) not in source.universe:
                            raise program.Fault('decoder-output-outside-source-universe')
                        if 'C1' in required and canonical(decoded) not in p:
                            fail('C1', input=x, target_answer=z, decoded=decoded, reason='decoded-answer-not-in-source')
                    except program.Fault as error:
                        row['decodings'].append({'target_answer': z, 'fault': str(error)})
                        fail('decoder', input=x, target_answer=z, reason=str(error))
    except program.BudgetStop:
        unresolved = ['verification-budget-exhausted', *sorted(required - failures.keys())]
    completed = not unresolved
    checked['claims'] = {o: {'cases': count, 'status': 'failed' if o in failures else
                             'incomplete' if not completed else 'checked' if count else 'vacuous'}
                         for o, count in sorted(claim_cases.items())}
    if completed:
        unresolved.extend('vacuous:' + o for o, count in sorted(claim_cases.items()) if not count)
    if decoder is not None:
        checked['decoder']['status'] = ('failed' if 'decoder' in failures else 'incomplete' if unresolved
                                         else 'checked' if checked['decoder']['attempted_answers'] else 'vacuous')
    status = 'Refuted' if failures else 'Unknown' if unresolved else 'Found'
    scope = 'finite checked on the declared domain; exact is existence equivalence with sound decoding, not answer surjectivity'
    evidence = card(problem=source_problem, candidate=document, answer=status, unresolved=unresolved,
                    semantics={'semantic_bound': document['semantic_bound'], 'timeout_means': 'unknown',
                               'fault_means': 'bounded candidate fails on the named input', 'undefined_means': 'candidate fails'},
                    obligations={'target_relation': target_problem or deepcopy(document['target']),
                                 'answer_universe': [json.loads(y) for y in target.universe] if target else 'not-enumerated',
                                 'encoder': {'sha256': digest(document['encoder'])},
                                 'decoder': ({'declared': True, 'sha256': digest(document['decoder']), 'interface': interface}
                                             if decoder is not None else {'declared': False}),
                                 'checked_parts': checked,
                                 'required': sorted(required), 'strength': document['strength'],
                                 'total_transfer': status == 'Found' and {'C1', 'nonvacuity'} <= required,
                                 'scope': scope},
                    evidence={'membership': {'candidate_sha256': digest(document)},
                              'coverage': {'source_inputs': len(source.inputs) if source else None,
                                           'completed': completed, 'visited_inputs': len(rows),
                                           'work': work.used, 'budget_work': budget_work},
                              'witnesses': list(failures.values())})
    identity()  # no receipt can bind a checker changed during the invocation
    return {'schema': 'zal/shift-check-result/1', 'status': status, 'authority': 'none',
            'candidate_sha256': digest(document), 'checked_parts': checked, 'rows': rows, 'failures': list(failures.values()),
            'evidence_card': evidence}


def check_path(path, *, budget_work):
    path = Path(path).resolve()
    raw = read_bytes(path)
    result = check(read_json(path), base=path.parent, budget_work=budget_work)
    need(read_bytes(path) == raw, 'shift card changed during checking')
    return result


def candidates(path, *, budget_work):
    path = Path(path).resolve()
    manifest = read_json(path)
    keys(manifest, {'schema', 'candidates'}, where='shift candidate scope')
    need(manifest['schema'] == 'zal/shift-candidates/1' and type(manifest['candidates']) is list
         and bool(manifest['candidates']), 'nonempty candidate scope required')
    program.Work(budget_work)
    seen, replies = set(), []
    for entry in manifest['candidates']:
        keys(entry, {'id', 'path', 'budget_work'}, where='shift candidate')
        name(entry['id'])
        need(entry['id'] not in seen, 'duplicate candidate identity')
        seen.add(entry['id'])
        program.Work(entry['budget_work'])
        reply = check_path(path.parent / entry['path'], budget_work=min(budget_work, entry['budget_work']))
        replies.append({'id': entry['id'], 'result': reply})
    versions = {r['result']['evidence_card']['problem']['version_sha256'] for r in replies}
    need(len(versions) == 1, 'candidate comparison needs the same source problem version')
    found = next((r for r in replies if r['result']['status'] == 'Found'), None)
    unknown = [r['id'] for r in replies if r['result']['status'] == 'Unknown']
    selected = found or replies[0]
    evidence = deepcopy(selected['result']['evidence_card'])
    evidence['candidate_scope']['scope_sha256'] = digest(manifest)
    evidence['candidate_scope']['admission'] = 'the listed candidates only; no cost ranking'
    evidence['result'].update(answer='Found' if found else 'Unknown' if unknown else 'Refuted',
                              validity='valid' if found else 'unknown' if unknown else 'invalid',
                              optimality='unresolved' if unknown else 'not-claimed',
                              unresolved_obligations=['candidate:' + n for n in unknown])
    evidence['evidence']['membership'] = {'found': [r['id'] for r in replies if r['result']['status'] == 'Found']}
    return {'schema': 'zal/shift-candidates-result/1', 'status': evidence['result']['answer'],
            'selected_candidate': found['id'] if found else None, 'candidates': replies,
            'evidence_card': evidence, 'authority': 'none'}


def add_command(sub):
    parser = sub.add_parser('shift-check', help='Finite C1, nonvacuity and C2 shift judge')
    parser.add_argument('card', nargs='?', type=Path)
    parser.add_argument('--candidates', type=Path)
    parser.add_argument('--budget-work', type=int, required=True)
    parser.add_argument('--out', type=Path, required=True)


def main(options):
    import sys
    from factory import write_new
    try:
        need((options.card is None) != (options.candidates is None), 'give one shift card or --candidates')
        result = (check_path(options.card, budget_work=options.budget_work) if options.card else
                  candidates(options.candidates, budget_work=options.budget_work))
        write_new({'result.json': canonical(result) + '\n',
                   'evidence.json': canonical(result['evidence_card']) + '\n'}, options.out, exact_utf8=True)
        print(json.dumps(result))
        return {'Found': 0, 'Refuted': 1, 'Unknown': 2}[result['status']]
    except (ValueError, OSError, KeyError, TypeError) as error:
        print(json.dumps({'status': 'refused', 'reason': str(error), 'authority': 'none'}), file=sys.stderr)
        return 2
