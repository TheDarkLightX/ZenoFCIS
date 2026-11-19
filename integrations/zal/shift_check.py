"""Tool-native finite shift checking: C1, nonvacuity and C2.

Exact means existence equivalence with sound decoding; it does not assert
surjectivity onto every source answer. No search or cost optimum is claimed.
"""
from copy import deepcopy
from collections import deque
import json
from pathlib import Path

import adt
import finite_program as program
import problem_card
import table_export
import shift_repair
import shift_witness
import shift_fibres
import shift_reasons
import shift_cases
import shift_verdict as verdict
from finite_evidence import card, read_bytes, read_json, sha
from workflow import checker_identity
from zal_notation.core import MAX_BYTES, canonical, digest, keys, loads, name, need

PROFILE = 'zal/shift-card/1'
STRENGTH = {'exact': frozenset({'C1', 'C2'}), 'sound-for-yes': frozenset({'C1'}),
            'sound-for-no': frozenset({'C2'})}
OBLIGATIONS = frozenset({'C1', 'C2', 'nonvacuity'})
_FILES = [Path(__file__), Path(program.__file__), Path(problem_card.__file__), Path(adt.__file__),
          Path(shift_witness.__file__), Path(shift_repair.__file__), Path(shift_fibres.__file__),
          Path(shift_reasons.__file__), Path(__file__).with_name('shift_reason_spec.py'),
          Path(__file__).with_name('shift_reason_check.py'), Path(__file__).with_name('shift_reason_store.py'),
          Path(shift_cases.__file__), Path(verdict.__file__), Path(__file__).with_name('shift_literal.py')]
_LOADED = {p.name: sha(read_bytes(p)) for p in _FILES}
# Historical first-mode identity component, retained for archived baseline QA.
# The machine-row-allowance revision now binds the actual checker source in
# every mode; old evidence must be regenerated. No decision field is projected.
FIRST_CHECKER_SOURCE_SHA256 = 'e4a9c232adbb312ba52a97077a40c9f1115c2785e1f38513924d65bf65fcbdf1'
# Exact source pair for the semantics-preserving string-bound naming refactor.
# Other core bytes do not receive this compatibility projection.
FIRST_JSON_CORE_SOURCE_SHA256 = '8caf8ab1f5381d7d93d32b6a39732f19d297ac1b070cc5d55ad13fa6cb230bfe'
NAMED_BOUND_CORE_SOURCE_SHA256 = 'dd24731e4d44964d53faf17919870f66f3c67f398fc83d954dfbba4c0d5ace28'


def identity(*, witness_mode='first'):
    need({p.name: sha(read_bytes(p)) for p in _FILES} == _LOADED,
         'shift checker source changed; restart before checking')
    sources = _LOADED
    if witness_mode == 'first':
        sources = {key: value for key, value in _LOADED.items()
                   if key not in {'shift_witness.py', 'shift_repair.py', 'shift_fibres.py', 'shift_reasons.py',
                                  'shift_reason_spec.py', 'shift_reason_check.py', 'shift_reason_store.py',
                                  'shift_cases.py'}}
    generator = table_export.identity()  # Always check the actual loaded closure.
    if witness_mode == 'first' and table_export._LOADED['core.py'] == NAMED_BOUND_CORE_SOURCE_SHA256:
        generator_sources = {**table_export._LOADED, 'core.py': FIRST_JSON_CORE_SOURCE_SHA256}
        generator = digest({'generator': generator_sources, 'interpreter': checker_identity()})
    return digest({'sources': sources, 'table_generator': generator, 'interpreter': checker_identity()})


# Every admitted profile-1/2 machine has at most this many input tuples. Each
# tuple produces exactly one decision row. This is a parser theorem/precondition,
# not a measured memory claim; problem cards retain reasoning.MAX_CASES.
MAX_FINITE_STATE_MACHINE_ROWS = table_export.behavior2.MAX_TUPLES
# Compatibility for Python callers of the previous bound name.
MAX_MACHINE_ROWS = MAX_FINITE_STATE_MACHINE_ROWS


def cases_option(case_split):
    """The case split as a keyword only when given, so every other call keeps its earlier shape."""
    return {} if case_split is None else {'case_split': case_split}


def admit_machine_row_allowance(allowance):
    need(type(allowance) is int and 0 < allowance <= MAX_FINITE_STATE_MACHINE_ROWS,
         'positive machine row allowance within parser MAX_TUPLES required')
    return allowance


def _finite_state_machine_relation(reference, problem, snapshots, work, allowance):
    """Interpret the owned machine directly, without the smaller exchange-table profile.

    Raw decisions and predicates still come from the existing interpreter and
    finite-expression evaluator. Scratch lists belong only to this invocation;
    the retained relation and cache metadata are transitively immutable.
    """
    model = parse_machine(reference, snapshots[0][1])
    predicate = None
    if 'accepting_output' in reference:
        specification = reference['accepting_output']
        keys(specification, {'program', 'semantic_bound'}, where='accepting-output predicate')
        predicate = program.compile_program(specification['program'], {'x', 'y'})
        predicate_steps = program.bound(specification['semantic_bound'])
    # Scan the declared domain before filtering: otherwise a reachable state
    # that violates an invariant could disappear and make a vacuous pass.
    # Rows and reachability edges are exclusive invocation scratch.
    raw_rows, configurations, successors = [], {}, {}
    def configuration(state, values):
        return canonical({'state': state, 'variables': values})
    for given, outcome in table_export.decision_rows(model, maximum=MAX_FINITE_STATE_MACHINE_ROWS, work=work):
        need(len(raw_rows) < allowance, 'machine exceeds caller row allowance')
        key = configuration(given['state'], given.get('variables', {}))
        if key not in configurations:
            # One charge per configuration and per invariant predicate visited.
            work.charge()
            for _ in model.invariants: work.charge()
            configurations[key] = table_export.behavior2.configuration_invariant_failure(
                model, given['state'], given.get('variables', {}))
        if 'fault' not in outcome:
            destination = configuration(outcome['state'], outcome.get('variables', {}))
            successors.setdefault(key, []).append(destination)
        raw_rows.append((given, outcome, key))
    initial = configuration(model.initial, model.initial_values() if isinstance(model, table_export.behavior2.FiniteStateMachine) else {})
    reachable, queue = {initial}, deque([initial])
    while queue:
        key = queue.popleft()
        work.charge()
        need(configurations[key] is None, 'reachable-invariants: ' + str(configurations[key]) +
             '; admissible states would omit a reachable configuration')
        for destination in successors.get(key, ()):
            work.charge()
            if destination not in reachable:
                reachable.add(destination); queue.append(destination)
    inputs, universe, answers = [], {}, []
    preservation_failure = None
    for given, outcome, key in raw_rows:
        # Profile 1's own checker checks every raw Accept successor. Profiles
        # 2/3 check preservation from admissible pre-states. Retain each target
        # checker's invariant precondition without narrowing the source domain.
        if ('fault' not in outcome and outcome['class'] == 'Accept' and
                (isinstance(model, table_export.behavior.FiniteStateMachine) or configurations[key] is None)):
            destination = configuration(outcome['state'], outcome.get('variables', {}))
            if configurations[destination] is not None:
                preservation_failure = preservation_failure or configurations[destination]
        if configurations[key] is not None:
            continue
        work.charge()
        need('fault' not in outcome, 'model decision fault; endpoint is not a total decision problem')
        x, y = canonical(given), canonical(outcome)
        inputs.append(x); universe.setdefault(y, None)
        accepted = True
        if predicate is not None:
            try:
                accepted, _ = program.evaluate(predicate, {'x': given, 'y': outcome}, predicate_steps, work)
            except program.Fault as error:
                raise ValueError('accepting-output predicate fault: ' + str(error)) from error
            need(type(accepted) is bool, 'accepting-output predicate must return Boolean')
        answers.append((y,) if accepted else ())
    need(all(read_bytes(p) == raw for p, raw in snapshots), 'statement changed during interpretation')
    problem = deepcopy(problem)
    # Admissibility is chosen here, rather than by the raw table generator.
    # Pin this checker as well as its interpreter/generator dependency closure.
    problem.update(domains={'inputs': len(inputs), 'outputs': len(universe),
                            'declared_configurations': len(configurations),
                            'admissible_configurations': sum(v is None for v in configurations.values()),
                            'reachable_configurations': len(reachable)},
                   assumptions=['admissible states: every declared invariant holds',
                                'every input at every admissible state, including unreachable states; reachable invariants checked'],
                   semantics_version=identity())
    problem['statement'].setdefault('syntax', 'symbolic')
    problem['invariant_checks'] = {'reachable_invariants': 'pass-with-scope',
                                   'preservation_failure': preservation_failure}
    return problem_card.Relation(tuple(inputs), tuple(universe), tuple(answers)), problem


def admit_reference(reference):
    """Endpoint header rules, shared by live and frozen-card admission."""
    keys(reference, {'kind', 'path', 'sha256'}, {'syntax', 'model_source', 'accepting_output', 'form'}, 'shift statement')
    need(type(reference['path']) is str, 'statement path required')
    need(reference['kind'] in {'problem-card', 'zal-model', 'zal-export'},
         'unsupported statement kind; arbitrary contracts need the native Authority, not supplied tables')
    if reference['kind'] == 'zal-model':
        need(type(reference.get('form', 'finite-state-machine')) is str and
             reference.get('form', 'finite-state-machine') == 'finite-state-machine',
             'unsupported zal-model form; expected finite-state-machine')
    else:
        need('form' not in reference, 'form is only supported for zal-model endpoints')
    if reference['kind'] == 'problem-card':
        need('accepting_output' not in reference, 'problem-card defines its own answer predicate')


def parse_machine(reference, raw):
    return table_export.behavior2.parse_any(raw.decode('ascii'), reference.get('syntax', 'symbolic'))


def verify_statement(reference, base):
    """Admission reads and pins bytes only; no verification work is spent here.

    The identity and snapshots are invocation-owned. No mutable admission handle
    supplies a verdict: interpretation still checks the exact admitted sources.
    """
    admit_reference(reference)
    kind = reference['kind']
    path = Path(base) / reference['path']
    need(not any(p.is_symlink() for p in (path, *path.parents)), 'ordinary source file required: ' + str(path))
    snapshots = []
    if kind == 'zal-export':
        need(path.is_dir(), 'export directory required: ' + str(path))
        need('model_source' in reference, 'ZAL export needs its model source')
        model_path = Path(base) / reference['model_source']
        raw = read_bytes(model_path)
        # Parsing verifies the declared ZAL header without enumerating outcomes.
        parse_machine(reference, raw)
        snapshots.append((model_path, raw))
        sources = {'model': sha(raw)}
        for filename in table_export.EXPORT_FILES:
            artifact = path / filename
            data = read_bytes(artifact)
            snapshots.append((artifact, data))
            sources[filename] = sha(data)
        captured = dict(snapshots)
        need(loads(captured[path / 'v2/policy.json'].decode()).get('schema') == 'zeno-fcis/template-declarative-policy/2',
             'export policy schema header mismatch')
        need(captured[path / 'project.zeno'].startswith(b'zeno 1;'), 'export project schema header mismatch')
        actual = digest(sources)
    else:
        raw = read_bytes(path)
        snapshots.append((path, raw))
        actual = sha(raw)
        if kind == 'problem-card':
            document = loads(raw.decode('utf-8'))
            need(type(document) is dict and document.get('schema') == problem_card.PROFILE,
                 'problem-card schema header mismatch')
        else:
            parse_machine(reference, raw)
    need(actual == reference['sha256'], 'statement source digest mismatch: ' + str(path) + '; expected ' + str(reference['sha256']) + '; actual ' + actual)
    # The declared locator and verified content identify the endpoint. A
    # relative locator remains valid when the card and its inputs move together.
    statement_ref = {**deepcopy(reference), 'sha256': actual}
    if kind == 'zal-model':
        statement_ref.setdefault('form', 'finite-state-machine')
    problem = {'id': document['id'] if kind == 'problem-card' else reference['path'],
               'version_sha256': actual, 'statement': statement_ref, 'domains': {},
               'assumptions': document.get('assumptions', []) if kind == 'problem-card' else [],
               'semantics_version': identity()}
    return problem, tuple(snapshots)


def verify_endpoints(document, base):
    verified = {}
    for endpoint in ('source', 'target'):
        try:
            verified[endpoint] = verify_statement(document[endpoint], base)
        except (ValueError, OSError) as error:
            raise ValueError(endpoint + ': ' + str(error)) from error
    return verified


def _interpret_statement(reference, base, work, verified=None, machine_row_allowance=None):
    problem, snapshots = verified if verified is not None else verify_statement(reference, base)
    path = Path(base) / reference['path']
    kind = reference['kind']
    work.charge()
    if kind == 'problem-card':
        document = loads(snapshots[0][1].decode('utf-8'))
        relation = problem_card.interpret(problem_card.admit(document), work)
        need(not relation.faults, 'problem predicate fault: ' + (relation.faults[0] if relation.faults else ''))
        need(all(read_bytes(p) == raw for p, raw in snapshots), 'statement changed during interpretation')
        problem = deepcopy(problem)
        problem['domains'] = {'instances': len(relation.inputs), 'answer_universe': len(relation.universe)}
        return relation, problem
    if kind == 'zal-model':
        allowance = machine_row_allowance if machine_row_allowance is not None else min(
            table_export.MAX_CASES, table_export.MAX_RELATION_ENTRIES)
        return _finite_state_machine_relation(reference, problem, snapshots, work, allowance)
    table = table_export.generate(path, syntax=reference.get('syntax', 'symbolic'), _work=work,
                                  **({'model_source': Path(base) / reference['model_source']} if kind == 'zal-export' else {}))
    need(table['origin']['source_sha256'] == problem['version_sha256'], 'model changed during interpretation')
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
    interpreted = table_export.evidence(table)['problem']
    # Table generation opens resolved paths. Shift receipts identify the
    # endpoint by the card's verified locators, independent of its directory.
    interpreted.update(id=problem['id'], statement=deepcopy(problem['statement']))
    need(all(read_bytes(p) == raw for p, raw in snapshots), 'statement changed during interpretation')
    return problem_card.Relation(inputs, universe, tuple(answers)), interpreted


def statement(reference, base, work, verified=None, cache=None, machine_row_allowance=None):
    if machine_row_allowance is not None:
        admit_machine_row_allowance(machine_row_allowance)
    verified = verify_statement(reference, base) if verified is None else verified
    problem, snapshots = verified
    key = (reference['kind'], problem['version_sha256'], problem['semantics_version'],
           reference.get('syntax', 'symbolic'), canonical(reference.get('accepting_output')), machine_row_allowance)
    if cache is not None and key in cache:
        work.charge()  # one admitted table lookup, not repeated interpretation
        relation, metadata = cache[key]
        fresh = deepcopy(problem)
        for field in ('domains', 'assumptions', 'semantics_version', 'invariant_checks'):
            if field not in loads(metadata):
                continue
            fresh[field] = loads(metadata)[field]
        return relation, fresh
    relation, interpreted = _interpret_statement(reference, base, work, verified, machine_row_allowance)
    if cache is not None:
        # Relation is transitively immutable; metadata is canonical immutable text.
        # Only completed tables enter this invocation-owned cache.
        cache[key] = (relation, canonical(interpreted))
    return relation, interpreted


def admit_candidate(document):
    """Shared candidate grammar, independent of verdict and reason production."""
    canonical(document)
    keys(document, {'schema', 'source', 'target', 'encoder', 'required', 'strength', 'semantic_bound'},
         {'decoder', 'id'}, where='shift card')
    need(document['schema'] == PROFILE, 'unsupported shift card schema')
    if 'id' in document:
        name(document['id'], 'shift identity')
    for endpoint in ('source', 'target'):
        admit_reference(document[endpoint])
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
    return required, steps, encoder, decoder, interface


def check(document, *, base='.', budget_work, witness_mode=None, witness_seed=None, witnesses=None,
          machine_row_allowance=None, case_split=None, _verified=None, _work=None, _cache=None, _report=None,
          _twin=None):
    return interpret_card(document, base=base, budget_work=budget_work, witness_mode=witness_mode,
                          witness_seed=witness_seed, witnesses=witnesses, machine_row_allowance=machine_row_allowance,
                          case_split=case_split, _verified=_verified, _work=_work, _cache=_cache, _report=_report,
                          _twin=_twin)


def interpret_card(document, *, base='.', budget_work, witness_mode=None, witness_seed=None, witnesses=None,
          machine_row_allowance=None, case_split=None, _verified=None, _work=None, _cache=None, _report=None,
          _twin=None):
    if machine_row_allowance is not None:
        admit_machine_row_allowance(machine_row_allowance)
    # None means not given: shift_witness.resolve applies the default mode and the default repair K.
    witness_mode, witnesses = shift_witness.resolve(witness_mode, witnesses)
    configuration = shift_witness.policy(witness_mode, witness_seed, witnesses, **cases_option(case_split))
    feedback = (None if witness_mode == 'first' else shift_repair.Repair(configuration) if witness_mode == 'repair'
                else shift_reasons.Feedback(configuration) if witness_mode == 'reasons'
                else shift_cases.Cases(configuration) if witness_mode == 'cases'
                else shift_witness.Feedback(configuration))
    required, steps, encoder, decoder, interface = admit_candidate(document)
    checked = {'encoder': {'attempted_inputs': 0}, 'obligations': sorted(required),
               'decoder': {'declared': decoder is not None,
                           'status': 'pending' if decoder is not None else 'no decoder was declared',
                           'attempted_answers': 0}}
    work = _work if _work is not None else program.Work(budget_work)
    if witness_mode == 'cases':
        feedback.bind(work)                        # read at each input, never charged by the case report
    cache = {} if _cache is None else _cache
    rows, failures, unresolved = [], {}, []
    claim_cases = dict.fromkeys(required, 0)
    verified = verify_endpoints(document, base) if _verified is None else _verified
    if witness_mode == 'fibres':
        shift_fibres.admit(document, verified)
    source_problem = deepcopy(verified['source'][0])
    target_problem = deepcopy(verified['target'][0])
    source = target = None
    completed_rows = 0  # completed verification rows, separate from a visited prefix

    def fail(obligation, **witness):
        failures.setdefault(obligation, {'obligation': obligation, **witness})
        if feedback is not None:
            feedback.record(obligation, len(rows), {'obligation': obligation, **witness})

    try:
        try:
            source, source_problem = statement(document['source'], base, work, verified['source'], cache, machine_row_allowance)
        except ValueError as error:
            if document['source']['kind'] == 'zal-model':
                raise ValueError('source: ' + str(error)) from error
            raise
        try:
            target, target_problem = statement(document['target'], base, work, verified['target'], cache, machine_row_allowance)
        except ValueError as error:
            if document['target']['kind'] == 'zal-model':
                raise ValueError('target: ' + str(error)) from error
            raise
        preservation_failure = target_problem.get('invariant_checks', {}).get('preservation_failure')
        need(preservation_failure is None, 'target: invariant-preservation: ' + str(preservation_failure))
        targets = {x: row for x, row in zip(target.inputs, target.answers)}
        for x_text, p in zip(source.inputs, source.answers):
            work.charge()
            x = json.loads(x_text)
            row = {'input': x, 'source_answers': [json.loads(y) for y in p], 'decodings': []}
            rows.append(row)
            if feedback is not None:
                feedback.visit()
            try:
                checked['encoder']['attempted_inputs'] += 1
                encoded, used = program.evaluate(encoder, {'x': x}, steps, work)
                row.update(encoded=encoded, encoder_steps=used)
                if canonical(encoded) not in targets:
                    if document['target']['kind'] == 'zal-model':
                        fail('encoder', input=x, encoded=encoded,
                             reason='encoder-output-outside-admissible-target-domain')
                        row['encoder_fault'] = 'encoder-output-outside-admissible-target-domain'
                        completed_rows += 1
                        continue
                    raise program.Fault('encoder-output-outside-target-domain')
            except program.Fault as error:
                fail('encoder', input=x, reason=str(error))
                row['encoder_fault'] = str(error)
                completed_rows += 1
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
            completed_rows += 1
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
    status = verdict.concrete(failures, unresolved)
    # The repair report keeps the first-mode witnesses. Its own work goes to a separate reporting meter of the
    # caller's allowance (a listed candidate's share of the list's one reporting allowance), before the evidence
    # is assembled, so the verification figures below cannot include it.
    repair_report = None
    reason_report = None
    if witness_mode == 'reasons':
        reported_failures = list(failures.values())
        reporting_meter = _report if _report is not None else program.Work(budget_work)
        reason_report = feedback.report(
            document=document, verified=verified, source=source, target=target, rows=rows,
            decoder=decoder, interface=interface, steps=steps, required=required,
            failures=reported_failures, completed=completed, status=status,
            meter=reporting_meter)
        import shift_reason_check
        admission_start = reporting_meter.used
        reason_report = shift_reason_check.admit_feedback(reason_report, reporting_meter)
        feedback.work += reporting_meter.used - admission_start
    elif witness_mode == 'repair':
        reported_failures = list(failures.values())
        repair_report = feedback.report(rows=rows, source=source, target=target, decoder=decoder,
                                        interface=interface, steps=steps, required=required, completed=completed,
                                        status=status,
                                        meter=_report if _report is not None else program.Work(budget_work))
    else:
        reported_failures = list(failures.values()) if feedback is None else feedback.finish(completed)
    scope = ('finite checked on the declared domain; exact is existence equivalence with sound decoding, not answer '
             'surjectivity' if status == 'Found' else
             'declared domain only; see the verdict, coverage and witnesses for the checked scope')
    evidence = card(problem=source_problem, candidate=document, answer=status, unresolved=unresolved,
                    semantics={'semantic_bound': document['semantic_bound'], 'timeout_means': 'unknown',
                               'fault_means': 'bounded candidate fails on the named input', 'undefined_means': 'candidate fails',
                               **({'machine_row_allowance': machine_row_allowance} if machine_row_allowance is not None else {})},
                    obligations={'target_relation': target_problem,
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
                              'witnesses': reported_failures})
    if status == 'Refuted' and not reported_failures:
        # An incomplete random sample is withheld. Retain the first actual counterexample separately.
        evidence['evidence']['counterexample'] = next(iter(failures.values()))
    def packed(rows, failures, evidence):
        return {'schema': 'zal/shift-check-result/1', 'status': status, 'authority': 'none',
                **({'id': document['id']} if 'id' in document else {}),
                'candidate_sha256': digest(document), 'checked_parts': checked, 'rows': rows, 'failures': failures,
                'evidence_card': evidence}

    first_result = None
    if witness_mode in shift_witness.FALLBACK:
        # First mode's own result of this same run, built before any feedback is added: the last resort of the
        # exchange rule at the end.
        first_evidence = deepcopy(evidence)
        first_evidence['evidence']['witnesses'] = list(failures.values())
        first_result = packed(rows, list(failures.values()), first_evidence)
    if feedback is not None:
        evidence['evidence']['witness_policy'] = {
            **configuration, 'implementation_sha256': identity(witness_mode=witness_mode)}
        evidence['evidence']['coverage'].update(witness_work=feedback.work, total_work=work.used + feedback.work)
        if witness_mode in shift_witness.LISTING | {'repair', 'fibres', 'reasons', 'cases'}:
            applicable = required | {'encoder'} | ({'decoder'} if decoder is not None else set())
            # An interrupted run cannot certify a full-domain count. Its
            # retained witnesses are still the smallest established failures.
            evidence['evidence']['failure_counts'] = (
                {o: feedback.counts.get(o, 0) for o in sorted(applicable)} if completed else None)
        if witness_mode == 'repair':
            shift_repair.attach(evidence['evidence'], repair_report, configuration,
                                len(source.inputs) if source else 0)
        if witness_mode == 'reasons':
            shift_reasons.attach(evidence['evidence'], reason_report, len(source.inputs) if source else 0)
        if witness_mode == 'first-k-last':
            last = feedback.last_witnesses(completed)
            evidence['evidence']['last_witnesses'] = last
            evidence['evidence']['witness_output'] = {
                'entry_bound': len(applicable) * (min(witnesses, len(source.inputs) if source else 0) + 1),
                'entries': len(reported_failures) + len(last or []),
                'canonical_bytes': (shift_witness.serialized_bytes(reported_failures)
                                    + shift_witness.serialized_bytes(last or [])),
                'exchange_byte_bound': MAX_BYTES}
        if witness_mode in {'first-k', 'fibres'}:
            witness_entry_bound = len(applicable) * min(witnesses if witness_mode == 'first-k' else 1,
                                                       len(source.inputs) if source else 0)
            evidence['evidence']['witness_output'] = {
                'entry_bound': witness_entry_bound, 'entries': len(reported_failures),
                'canonical_bytes': len(canonical(reported_failures).encode('utf-8')),
                'exchange_byte_bound': MAX_BYTES}
        if witness_mode == 'cases':
            report = feedback.report(rows=rows, completed=completed, applicable=applicable,
                                     decoder_declared=decoder is not None, total_work=work.used,
                                     budget_work=budget_work)
            evidence['evidence']['case_report'] = report
            evidence['evidence']['case_output'] = shift_cases.output(report, len(feedback.split['cases']), applicable)
        if witness_mode == 'fibres':
            report = shift_fibres.report(source, target, rows, completed_rows, decoder, interface, steps, feedback)
            evidence['evidence']['fibre_report'] = report
            evidence['evidence']['fibre_output'] = shift_fibres.output(report, source, target)
        evidence['evidence']['coverage'].update(witness_work=feedback.work, total_work=work.used + feedback.work)
        # Per-input rows contain the entire failure set. Opt-in modes expose
        # only the selected feedback, never that legacy diagnostic trace.
        rows = []
    need(all(read_bytes(p) == raw for _, snapshots in verified.values() for p, raw in snapshots),
         'statement changed during checking')
    identity()  # no receipt can bind a checker changed during the invocation
    result = packed(rows, reported_failures, evidence)
    if first_result is not None:
        if _twin is not None:
            _twin.append(first_result)             # a candidate list applies the exchange rule once, to the whole list
        else:
            rich_result = result
            result = (shift_reasons.exchange(result, first_result) if witness_mode == 'reasons'
                      else shift_repair.exchangeable(result, first_result, evidence['evidence']))
            if result is first_result:
                cause = rejected_frame(rich_result)
                if cause is None:
                    return rich_result
                record_overflow(result, configuration, cause)
    if witness_mode == 'fibres':
        shift_fibres.bounded(result)
    if witness_mode == 'cases':
        shift_cases.bounded(result)
    return result


def rejected_frame(packet):
    """Record the actual transport refusal for the last rich packet before fallback."""
    try:
        shift_repair.exchange_text(packet)
    except ValueError as error:
        return {'exchange_refusal':str(error), 'framed_bytes':shift_witness.serialized_bytes(packet)
                + len(shift_repair.FRAMING.encode()), 'exchange_byte_bound':MAX_BYTES}
    return None


def record_overflow(result, configuration, cause):
    detail = result['evidence_card']['evidence']
    detail['witness_policy'] = {**configuration, 'implementation_sha256': identity(witness_mode=configuration['mode'])}
    if 'rows' in result:
        result['rows'] = []
    detail['witness_fallback'] = {'mode':'first', 'reason':'report-exceeds-exchange-bound', **cause}



def check_path(path, *, budget_work, witness_mode=None, witness_seed=None, witnesses=None, machine_row_allowance=None,
               case_split=None, _proposal=False):
    path = Path(path)
    raw = read_bytes(path)
    options = dict(budget_work=budget_work, machine_row_allowance=machine_row_allowance, witness_mode=witness_mode,
                   witness_seed=witness_seed, witnesses=witnesses, **cases_option(case_split))
    document = loads(raw.decode())
    if _proposal:
        result = check(document, base=path.parent, **options)
        try:
            verdict.bind(result, digest(document), **options)
        except (ValueError, TypeError, KeyError) as error:
            raise verdict.DeliveryMismatch(str(error)) from error
    else:
        result = verdict.execute(document, digest(document), path.parent, options)
    need(read_bytes(path) == raw, 'shift card changed during checking')
    return result


def _replay_options(evidence, witness_mode, witness_seed, witnesses, case_split=None):
    # A mode that is given is checked against the evidence, with the same defaults as a check (a repair K that is
    # not given is the default K). With no mode given, the policy recorded in the evidence is replayed, so evidence
    # recorded under any earlier default still replays; a seed or K that is given must still agree with the record.
    if witness_mode is not None:
        witness_mode, witnesses = shift_witness.resolve(witness_mode, witnesses)
        requested = shift_witness.policy(witness_mode, witness_seed, witnesses, **cases_option(case_split))
    need(type(evidence) is dict and evidence.get('schema') == 'zal/evidence-card/1',
         'shift evidence card required for replay')
    detail = evidence.get('evidence')
    need(type(detail) is dict, 'shift evidence detail required for replay')
    # A missing policy is the evidence format's historical first mode, not the current default.
    recorded = detail.get('witness_policy', {'mode': 'first'})
    need(type(recorded) is dict and type(recorded.get('mode')) is str, 'invalid replay witness-mode')
    if witness_mode is None:
        requested = shift_witness.policy(recorded['mode'],
                                         recorded.get('seed') if witness_seed is None else witness_seed,
                                         recorded.get('witnesses') if witnesses is None else witnesses,
                                         **cases_option(recorded.get('case_split') if case_split is None else case_split))
    need(recorded['mode'] == requested['mode'],
         'witness-mode mismatch: requested ' + requested['mode'] + '; evidence ' + recorded['mode'])
    for field, label in (('seed', 'witness-seed'), ('witnesses', 'witnesses')):
        if field in requested:
            need(type(recorded.get(field)) is int and recorded[field] == requested[field], label + ' mismatch')
    if 'case_split' in requested:
        need(canonical(recorded.get('case_split')) == canonical(requested['case_split']), 'case split mismatch')
    configuration = shift_witness.policy(recorded['mode'], recorded.get('seed'), recorded.get('witnesses'),
                                         **cases_option(recorded.get('case_split')))
    need({k: v for k, v in recorded.items() if k != 'implementation_sha256'} == configuration,
         'witness-policy mismatch')
    # Reproduce the recorded policy only after checking the caller's request.
    options = {'witness_mode': configuration['mode'], 'witness_seed': configuration.get('seed'),
               'witnesses': configuration.get('witnesses')}
    if 'case_split' in configuration:
        options['case_split'] = configuration['case_split']
    return options


def _replay_machine_allowance(evidence, allowance):
    if allowance is not None:
        admit_machine_row_allowance(allowance)
    semantics = evidence.get('execution_semantics', {})
    need(type(semantics) is dict, 'replay execution semantics must be an object')
    recorded = semantics.get('machine_row_allowance')
    need(allowance is None or allowance == recorded, 'machine row allowance replay mismatch')
    if recorded is not None:
        admit_machine_row_allowance(recorded)
    return recorded


def replay(document, evidence, *, base='.', budget_work, witness_mode=None, witness_seed=None, witnesses=None, machine_row_allowance=None,
           case_split=None):
    options = _replay_options(evidence, witness_mode, witness_seed, witnesses, case_split)
    options.update(budget_work=budget_work, machine_row_allowance=_replay_machine_allowance(evidence, machine_row_allowance))
    result = verdict.execute(document, digest(document), base, options)
    need(canonical(result['evidence_card']) == canonical(evidence), 'shift evidence replay mismatch')
    return result


def replay_path(path, evidence_path, *, budget_work, candidate_scope=False,
                witness_mode=None, witness_seed=None, witnesses=None, machine_row_allowance=None, case_split=None,
                _proposal=False):
    raw = read_bytes(evidence_path)
    evidence = loads(raw.decode('utf-8'))
    options = _replay_options(evidence, witness_mode, witness_seed, witnesses, case_split)
    check_function = candidates if candidate_scope else check_path
    if _proposal:
        need(not candidate_scope, 'proposal replay needs one whole card')
        options['_proposal'] = True
    result = check_function(path, budget_work=budget_work,
                            machine_row_allowance=_replay_machine_allowance(evidence, machine_row_allowance), **options)
    need(canonical(result['evidence_card']) == canonical(evidence), 'shift evidence replay mismatch')
    need(read_bytes(evidence_path) == raw, 'shift evidence changed during replay')
    return result


def candidates(path, *, budget_work, witness_mode=None, witness_seed=None, witnesses=None, machine_row_allowance=None,
               case_split=None):
    if machine_row_allowance is not None:
        admit_machine_row_allowance(machine_row_allowance)
    # None means not given: shift_witness.resolve applies the default mode and the default repair K.
    witness_mode, witnesses = shift_witness.resolve(witness_mode, witnesses)
    configuration = shift_witness.policy(witness_mode, witness_seed, witnesses, **cases_option(case_split))
    path = Path(path)
    manifest_bytes = read_bytes(path)
    manifest = loads(manifest_bytes.decode())
    keys(manifest, {'schema', 'candidates'}, {'id'}, where='shift candidate scope')
    if 'id' in manifest:
        name(manifest['id'], 'candidate scope identity')
    need(manifest['schema'] == 'zal/shift-candidates/1' and type(manifest['candidates']) is list
         and bool(manifest['candidates']), 'nonempty candidate scope required')
    invocation_work = program.Work(budget_work)
    # One reporting meter for the whole list, of the list's own allowance; only the repair report draws on it.
    invocation_report = program.Work(budget_work) if witness_mode in {'repair', 'reasons'} else None
    # First mode's own reply for each candidate, for the exchange rule at the end.
    twins = [] if witness_mode in shift_witness.FALLBACK else None
    cache = {}
    seen, replies, admitted = set(), [], []
    for entry in manifest['candidates']:
        keys(entry, {'id', 'path', 'budget_work'}, where='shift candidate')
        name(entry['id'])
        need(entry['id'] not in seen, 'duplicate candidate identity')
        seen.add(entry['id'])
        program.Work(entry['budget_work'])
        candidate_path = path.parent / entry['path']
        try:
            raw = read_bytes(candidate_path)
            document = loads(raw.decode('utf-8'))
            verified = verify_endpoints(document, candidate_path.parent)
        except (ValueError, OSError, KeyError) as error:
            raise ValueError(str(candidate_path) + ': ' + str(error)) from error
        admitted.append((entry, candidate_path, raw, document, verified))
    versions = {(v['source'][0]['statement']['kind'], v['source'][0]['version_sha256'],
                 canonical(v['source'][0]['statement'].get('accepting_output'))) for _, _, _, _, v in admitted}
    need(len(versions) == 1, 'candidate comparison needs the same source problem kind and version')
    scope = verdict.ConcreteList(manifest_bytes, {e['id']: digest(doc) for e, _, _, doc, _ in admitted},
                                 dict(budget_work=budget_work, machine_row_allowance=machine_row_allowance,
                                      witness_mode=witness_mode, witness_seed=witness_seed, witnesses=witnesses,
                                      **cases_option(case_split)))
    for entry, candidate_path, raw, document, verified in admitted:
        remaining = invocation_work.limit - invocation_work.used
        allowance = min(remaining, entry['budget_work'])
        candidate_work = program.Allowance(invocation_work, allowance, invocation_work.used)
        twin = [] if twins is not None else None
        if remaining == 0:
            evidence = card(problem=verified['source'][0], candidate=document, answer='Unknown',
                            unresolved=['shared-verification-budget-exhausted'],
                            evidence={'coverage': {'completed': False, 'work': 0, 'budget_work': 0}})
            reply = {'status': 'NotEvaluated', 'candidate_sha256': digest(document),
                     'evidence_card': evidence, 'authority': 'none'}
        else:
            report_meter = None if invocation_report is None else program.Allowance(
                invocation_report, min(invocation_report.limit - invocation_report.used, entry['budget_work']),
                invocation_report.used)
            try:
                options = dict(budget_work=allowance, machine_row_allowance=machine_row_allowance,
                               witness_mode=witness_mode, witness_seed=witness_seed, witnesses=witnesses,
                               **cases_option(case_split))
                reply = scope.run(entry['id'], document, candidate_path.parent, options, _verified=verified, _work=candidate_work,
                                      _cache=cache, _report=report_meter, _twin=twin)
            except (ValueError, OSError, KeyError, TypeError) as error:
                if isinstance(error, (shift_fibres.ReportRefusal, verdict.DeliveryMismatch)):
                    raise
                # Endpoint/scope admission already succeeded. Candidate refusal
                # retains measured work and cannot erase another's membership.
                refusal = str(error)
                evidence = card(problem=verified['source'][0], candidate=document, answer='Unknown',
                                unresolved=['candidate-refused:' + refusal],
                                evidence={'coverage': {'completed': False, 'work': candidate_work.used,
                                                       'budget_work': allowance}})
                reply = {'status': 'Unknown', 'refusal': refusal, 'candidate_sha256': digest(document),
                         'evidence_card': evidence, 'authority': 'none'}
        need(read_bytes(candidate_path) == raw, 'candidate changed during checking: ' + str(candidate_path))
        reply = scope.member(entry['id'], reply)
        if twins is not None:
            # A candidate that was not evaluated or was refused has the same reply in first mode.
            twins.append({'id': entry['id'], 'result': twin[0] if twin else deepcopy(reply)})
        if witness_mode != 'first':
            detail = reply['evidence_card']['evidence']
            detail.setdefault('witness_policy', {
                **configuration, 'implementation_sha256': identity(witness_mode=witness_mode)})
            detail['coverage'].setdefault('witness_work', 0)
            detail['coverage']['total_work'] = detail['coverage']['work'] + detail['coverage']['witness_work']
            if witness_mode == 'reasons':
                detail.setdefault('reason_report', {'completed': False, 'reason':
                                  'candidate-not-evaluated' if reply['status'] == 'NotEvaluated' else 'candidate-refused'})
            if witness_mode == 'fibres':
                detail.setdefault('fibre_report', shift_fibres.unavailable(
                    'candidate-not-evaluated' if reply['status'] == 'NotEvaluated' else 'candidate-refused'))
            if witness_mode == 'cases':
                detail.setdefault('case_report', shift_cases.unavailable(
                    'candidate-not-evaluated' if reply['status'] == 'NotEvaluated' else 'candidate-refused'))
        replies.append({'id': entry['id'], 'result': reply})
    def assemble(replies, mode):
        found = next((r for r in replies if r['result']['status'] == 'Found'), None)
        unknown = [r['id'] for r in replies if r['result']['status'] in {'Unknown', 'NotEvaluated'}]
        status = scope.verdict(replies)
        witnesses, exclusions = [], []
        for reply in replies:
            result = reply['result']
            tagged = [{'candidate': reply['id'], 'candidate_sha256': result['candidate_sha256'], **w}
                      for w in verdict.counterexamples(result['evidence_card'])]
            witnesses.extend(tagged)
            if result['status'] == 'Refuted':
                exclusions.append({'candidate': reply['id'], 'candidate_sha256': result['candidate_sha256'],
                                   'problem_version_sha256': result['evidence_card']['problem']['version_sha256'],
                                   'witnesses': tagged})
        coverage = {'candidates': len(replies),
                    'completed': all(r['result']['evidence_card']['evidence']['coverage']['completed'] for r in replies),
                    'work': invocation_work.used, 'budget_work': budget_work}
        evidence = card(problem=admitted[0][4]['source'][0], candidate=manifest, answer=status,
                        unresolved=['candidate:' + n for n in unknown],
                        optimality='unresolved' if unknown else 'not-claimed',
                        semantics={'semantic_bound': 'per-candidate; see candidates', 'timeout_means': 'unknown',
                                   'fault_means': 'candidate fails at the named input', 'undefined_means': 'candidate fails'},
                        obligations={'required': 'per-candidate; see candidates',
                                     'total_transfer': bool(found and found['result']['evidence_card']['shift_obligations']['total_transfer']),
                                     'target_relation': [{'candidate': e['id'], **v['target'][0]} for e, _, _, _, v in admitted],
                                     'scope': ('a listed candidate is finite checked on the declared domain'
                                               if found else 'declared domain; listed candidates only')},
                        evidence={'membership': {'found': [r['id'] for r in replies if r['result']['status'] == 'Found']},
                                  'exclusions': exclusions, 'coverage': coverage, 'witnesses': witnesses})
        if machine_row_allowance is not None:
            evidence['execution_semantics']['machine_row_allowance'] = machine_row_allowance
        evidence['candidate_scope']['admission'] = 'the listed candidates only; no cost ranking'
        evidence['candidate_scope']['members'] = [
            {'id': entry['id'], 'sha256': sha(raw)} for entry, _, raw, _, _ in admitted]
        if mode != 'first':
            evidence['evidence']['witness_policy'] = {
                **configuration, 'implementation_sha256': identity(witness_mode=mode)}
            coverage.update(witness_work=sum(r['result']['evidence_card']['evidence']['coverage'].get('witness_work', 0)
                                            for r in replies))
            coverage['total_work'] = coverage['work'] + coverage['witness_work']
            evidence['evidence']['coverage'] = coverage
            if mode == 'fibres':
                evidence['evidence']['fibre_reports'] = [
                    {'candidate': r['id'], 'report': deepcopy(r['result']['evidence_card']['evidence']['fibre_report'])}
                    for r in replies]
        return {'schema': 'zal/shift-candidates-result/1', 'status': status,
                **({'id': manifest['id']} if 'id' in manifest else {}),
                'selected_candidate': found['id'] if found else None, 'candidates': replies,
                'evidence_card': evidence, 'authority': 'none'}

    result = assemble(replies, witness_mode)
    # The exchange rule for a list, the same as for one card: the richest result that can be exchanged. Reports
    # that fit one by one can be too large together; then every report is replaced by its named notice. If the
    # list still cannot be exchanged, first mode's own list result of the same run is returned.
    if twins is not None and not shift_repair.fits(result):
        for reply in replies:
            detail = reply['result']['evidence_card']['evidence']
            if detail.get('repair', {}).get('completed'):
                shift_repair.withhold(detail, shift_repair.LIST_OVERSIZE)
            if detail.get('reason_report', {}).get('completed'):
                shift_reasons.withhold(detail, 'list-exceeds-exchange-bound')
        cause = rejected_frame(result)
        if cause is not None:
            result = assemble(twins, 'first')
            for child in result['candidates']:
                record_overflow(child['result'],configuration,cause)
            record_overflow(result,configuration,cause)
    if witness_mode == 'fibres':
        shift_fibres.bounded(result)
    if witness_mode == 'cases':
        shift_cases.bounded(result)
    need(read_bytes(path) == manifest_bytes, 'candidate manifest changed during checking')
    for _, member, raw, _, verified in admitted:
        need(read_bytes(member) == raw, 'candidate changed during checking: ' + str(member))
        need(all(read_bytes(p) == data for _, snapshots in verified.values() for p, data in snapshots),
             'statement changed during checking')
    return result


def add_command(sub):
    parser = sub.add_parser('shift-check', help='Finite C1, nonvacuity and C2 shift judge')
    parser.add_argument('card', nargs='?', type=Path)
    parser.add_argument('--candidates', type=Path)
    parser.add_argument('--budget-work', type=int, required=True)
    parser.add_argument('--out', type=Path, required=True)
    parser.add_argument('--machine-row-allowance', type=int,
                        help='Explicit zal-model row allowance, positive and at most parser MAX_TUPLES; omitted keeps the exchange-table cap')
    parser.add_argument('--replay', type=Path,
                        help='Recompute and match an evidence card. Without --witness-mode the policy recorded in the '
                             'card is replayed; a different mode, seed or K is refused by name')
    # default=None means not given; shift_check.check and candidates resolve it (shift_witness.resolve).
    parser.add_argument('--witness-mode', choices=shift_witness.MODES, default=None,
                        help=f'Witness feedback; default {shift_witness.DEFAULT_MODE} with K '
                             f'{shift_witness.DEFAULT_REPAIR_WITNESSES} (2.8). first retains diagnostic rows; '
                             'source identities are versioned. fibres and first-k-last are opt-in')
    parser.add_argument('--witness-seed', type=int, help='Required integer seed for random witnesses')
    parser.add_argument('--cases', type=Path,
                        help='Case split (zal/shift-case-split/1) for witness-mode cases: per-case exact failure '
                             'counts, first witnesses and verification work')
    parser.add_argument('--witnesses', type=int,
                        help=f'Positive K for first-k, first-k-last or repair entries; repair without K takes '
                             f'{shift_witness.DEFAULT_REPAIR_WITNESSES}')


def main(options):
    import sys
    from factory import write_new
    try:
        need((options.card is None) != (options.candidates is None), 'give one shift card or --candidates')
        kwargs = {'budget_work': options.budget_work, 'witness_mode': options.witness_mode,
                  'witness_seed': options.witness_seed, 'witnesses': options.witnesses,
                  'machine_row_allowance': options.machine_row_allowance}
        if getattr(options, 'cases', None) is not None:
            kwargs['case_split'] = read_json(options.cases)
        if options.replay is not None:
            result = replay_path(options.card or options.candidates, options.replay,
                                 candidate_scope=options.candidates is not None, **kwargs)
        else:
            result = (check_path(options.card, **kwargs) if options.card else candidates(options.candidates, **kwargs))
        # Each file is checked framed, as the bounded reader will read it (shift_repair.exchange_text).
        write_new({'result.json': shift_repair.exchange_text(result),
                   'evidence.json': shift_repair.exchange_text(result['evidence_card'])}, options.out, exact_utf8=True)
        print(json.dumps(result))
        return {'Found': 0, 'Refuted': 1, 'Unknown': 2}[result['status']]
    except (ValueError, OSError, KeyError, TypeError) as error:
        print(json.dumps({'status': 'refused', 'reason': str(error), 'authority': 'none'}), file=sys.stderr)
        return 2
