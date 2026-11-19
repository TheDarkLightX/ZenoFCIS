"""Whole-composition value of a replayed finite shift, under declared costs.

Certified costs count this evaluator's term/search-state visits. Estimated
costs are serial child-process wall timings, never an optimality certificate.
Programs are inert finite expressions, checked before any timing is admitted.
"""
from copy import deepcopy
from fractions import Fraction
import json
from pathlib import Path
import platform
import subprocess
import sys
import time

import finite_program as P
import shift_check as S
from finite_evidence import card, read_bytes, read_json, sha
from zal_notation.core import canonical, digest, keys, name, need
from zal_notation.reasoning import MAX_RELATION_ENTRIES

PROFILE = 'zal/shift-value/1'
# Sample variance divides by n-1; it is undefined for fewer than two repeats.
MIN_REPEATS_FOR_SAMPLE_VARIANCE = 2
_FILES = (Path(__file__),)
_LOADED = {p.name: sha(read_bytes(p)) for p in _FILES}


def identity():
    need({p.name: sha(read_bytes(p)) for p in _FILES} == _LOADED, 'value checker changed; restart before checking')
    return digest({'sources': _LOADED, 'shift_checker': S.identity()})


def ratio(value):
    keys(value, {'numerator', 'denominator'}, where='rational')
    need(type(value['numerator']) is int and type(value['denominator']) is int and value['denominator'] > 0,
         'integer numerator and positive integer denominator required')
    return Fraction(value['numerator'], value['denominator'])


def rational(value):
    value = Fraction(value)
    return {'numerator': value.numerator, 'denominator': value.denominator}


def weighted(values, weights):
    need(len(values) == len(weights), 'one cost per weight required')
    return sum((Fraction(v) * w for v, w in zip(values, weights)), Fraction())


def workload(document, inputs):
    keys(document, {'weights'}, where='finite workload')
    need(type(document['weights']) is list, 'finite workload weights required')
    given = {}
    for row in document['weights']:
        keys(row, {'input', 'weight'}, where='workload row')
        key = canonical(row['input'])
        need(key not in given, 'duplicate workload input')
        weight = ratio(row['weight'])
        need(weight >= 0, 'negative workload weight')
        given[key] = weight
    need(set(given) == set(inputs), 'workload must name every declared source input exactly once')
    weights = [given[x] for x in inputs]
    need(sum(weights) == 1, 'workload weights must sum exactly to one')
    return weights


def program_spec(value, variables, *, solver=False):
    keys(value, {'name', 'program', 'semantic_bound'} | ({'scope'} if solver else set()), where='costed program')
    name(value['name'], 'program name')
    if solver: need(value['scope'] == 'declared-target-domain', 'target solver must cover the declared target domain')
    return P.compile_program(value['program'], variables), P.bound(value['semantic_bound'])


def admit(document):
    canonical(document)
    keys(document, {'schema', 'id', 'shift', 'preprocess', 'target_solver', 'incumbent', 'amortisation', 'workload', 'metric'}, where='value card')
    need(document['schema'] == PROFILE, 'unsupported value card')
    name(document['id'])
    keys(document['shift'], {'path', 'sha256'}, where='shift source')
    need(type(document['shift']['path']) is str, 'shift path required')
    amortisation = document['amortisation']
    keys(amortisation, {'queries', 'reason'}, where='amortisation')
    need(type(amortisation['queries']) is int and amortisation['queries'] > 0, 'positive reuse query count required')
    need(type(amortisation['reason']) is str and amortisation['reason'].strip(), 'amortisation needs a stated reason')
    metric = document['metric']
    need(type(metric) is dict and metric.get('kind') in {'certified', 'estimated'}, 'cost kind required')
    if metric['kind'] == 'certified':
        keys(metric, {'kind', 'aggregate'}, where='certified metric')
        need(metric['aggregate'] in {'expected', 'worst-case'}, 'certified aggregate must be expected or worst-case')
    else:
        keys(metric, {'kind', 'aggregate', 'repeats', 'warmup', 'time_limit_seconds', 'selection_used'}, where='estimated metric')
        need(metric['aggregate'] == 'mean', 'estimated metric uses the repeat mean')
        need(type(metric['repeats']) is int and metric['repeats'] >= MIN_REPEATS_FOR_SAMPLE_VARIANCE, 'sample variance needs at least two repeats')
        need(type(metric['warmup']) is int and metric['warmup'] >= 0, 'nonnegative warmup count required')
        need(type(metric['time_limit_seconds']) is int and metric['time_limit_seconds'] > 0, 'positive caller time allowance required')
        need(type(metric['selection_used']) is bool, 'state whether evaluation data influenced selection')
    preprocess = program_spec(document['preprocess'], set())
    solver = program_spec(document['target_solver'], {'x', 'p'}, solver=True)
    incumbent = program_spec(document['incumbent'], {'x'})
    return preprocess, solver, incumbent


def compiled_job(document, shift):
    prep, solver, incumbent = admit(document)
    steps = P.bound(shift['semantic_bound'])
    encoder = (P.compile_program(shift['encoder'], {'x'}), steps)
    interface = shift['decoder']['interface']
    need(interface in {"g: D x Y' -> Y", "g: Y' -> Y"}, 'decoder interface')
    decoder = (P.compile_program(shift['decoder']['program'], {'x', 'z'} if interface == "g: D x Y' -> Y" else {'z'}), steps)
    return prep, solver, incumbent, encoder, decoder, interface


def execute(spec, env, work): return P.evaluate(spec[0], env, spec[1], work)


def composition(compiled, x, preprocessed, work):
    _, solver, _, encoder, decoder, interface = compiled
    encoded, encode_steps = execute(encoder, {'x': x}, work)
    z, solver_steps = execute(solver, {'x': encoded, 'p': preprocessed}, work)
    env = {'x': x, 'z': z} if interface == "g: D x Y' -> Y" else {'z': z}
    y, decode_steps = execute(decoder, env, work)
    return y, {'encode': encode_steps, 'target_solver': solver_steps, 'decode': decode_steps}


def whole_cost(components):
    return components['encode'] + components['target_solver'] + components['decode']


def result_card(document, shift_result, status, *, costs=None, evidence=None, unresolved=(), failures=(), work_used=None):
    result = deepcopy(shift_result['evidence_card'])
    result['candidate_scope'].update(scope_sha256=digest(document), admission='this composition and the declared reuse/workload only')
    result['execution_semantics']['value_checker'] = identity()
    result['cost'] = deepcopy(costs) if costs is not None else {'kind': 'none', 'metric': document['metric'], 'units': None,
                               'workload': document['workload'], 'solver_or_oracle': document['target_solver']['name']}
    result['evidence']['measurement'] = deepcopy(evidence or {})
    result['evidence']['witnesses'] += deepcopy(list(failures))
    coverage = result['evidence']['coverage']
    coverage['shift_work'] = coverage['work']
    coverage['work'] = coverage['work'] if work_used is None else work_used
    measured = (evidence or {}).get('measured')
    # A timed-out child cannot return its meter. Preserve the known lower bound
    # and say it is incomplete; never turn a stop into zero total work.
    coverage['work_exact'] = measured is None or type(measured.get('work')) is int
    if measured and type(measured.get('work')) is int:
        coverage['work'] += measured['work']
    result['result'].update(answer=status, validity='valid' if status == 'Found' else 'invalid' if status == 'Refuted' else 'unknown',
                             optimality='not-claimed', unresolved_obligations=list(unresolved))
    return {'schema': 'zal/shift-value-result/1', 'status': status, 'shift_status': shift_result['status'],
            'score': costs.get('composition') if costs else None, 'failures': deepcopy(list(failures)),
            'evidence_card': result, 'authority': 'none'}


def measure_job(job):
    """Internal child entry: inert checked-program snapshots only, no plugins."""
    document, shift = job['document'], job['shift']
    compiled = compiled_job(document, shift)
    work = P.Work(job['budget_work'])
    metric = document['metric']
    samples = []
    try:
        for repeat in range(metric['warmup'] + metric['repeats']):
            start = time.perf_counter_ns()
            prep, _ = execute(compiled[0], {}, work)
            build_ns = time.perf_counter_ns() - start
            rows = []
            for x in job['inputs']:
                start = time.perf_counter_ns()
                output, _ = composition(compiled, x, prep, work)
                elapsed = time.perf_counter_ns() - start
                start = time.perf_counter_ns()
                baseline, _ = execute(compiled[2], {'x': x}, work)
                baseline_ns = time.perf_counter_ns() - start
                # Transport-integrity assertion on the frozen checked values;
                # correctness was decided over complete relations before timing.
                key = canonical(x)
                need(canonical(output) == job['outputs'][key] and canonical(baseline) == job['baseline_outputs'][key], 'measurement output differs from checked program')
                rows.append({'input': x, 'composition_ns': elapsed, 'incumbent_ns': baseline_ns})
            if repeat >= metric['warmup']: samples.append({'construction_ns': build_ns, 'rows': rows})
    except P.BudgetStop:
        return {'status': 'Unknown', 'reason': 'measurement-budget-exhausted', 'work': work.used}
    except P.Fault as error:
        return {'status': 'Refuted', 'reason': str(error), 'work': work.used}
    return {'status': 'Found', 'samples': samples, 'work': work.used,
            'environment': {'python': sys.version, 'platform': platform.platform(), 'machine': platform.machine(),
                            'timer': 'perf_counter_ns', 'resolution_seconds': str(time.get_clock_info('perf_counter').resolution),
                            'process': 'fresh serial child; startup and checking excluded'}}


def measurement(job, seconds):
    try:
        done = subprocess.run([sys.executable, '-B', str(Path(__file__).resolve()), '--measure-worker'],
                              input=canonical(job), text=True, capture_output=True, timeout=seconds)
    except subprocess.TimeoutExpired:
        return {'status': 'Unknown', 'reason': 'measurement-time-allowance-exhausted'}
    need(done.returncode == 0, 'measurement worker refused: ' + done.stderr)
    from zal_notation.core import loads
    result = loads(done.stdout)
    need(result.get('status') in {'Found', 'Unknown', 'Refuted'}, 'measurement worker result')
    return result


def statistics(values):
    mean = sum(values, Fraction()) / len(values)
    variance = sum(((v - mean) ** 2 for v in values), Fraction()) / (len(values) - 1)
    return {'mean': rational(mean), 'sample_variance': rational(variance),
            'observed_min': rational(min(values)), 'observed_max': rational(max(values)),
            'uncertainty': 'observed repeat variation only; no population confidence or independence claim'}


def check(document, *, base='.', budget_work):
    compiled_specs = admit(document)
    del compiled_specs  # admission checks all branches before any checker call
    P.Work(budget_work)
    shift_path = Path(base) / document['shift']['path']
    shift_raw = read_bytes(shift_path)
    need(sha(shift_raw) == document['shift']['sha256'], 'shift source digest mismatch')
    shift = json.loads(shift_raw)
    # First mode, named: value checking must not follow the judge's 2.8 default (repair).
    checked = S.verdict.whole(shift_raw, shift_path.parent, dict(budget_work=budget_work,witness_mode='first'))
    need(read_bytes(shift_path) == shift_raw, 'shift changed during value checking')
    if checked['status'] != 'Found':
        return result_card(document, checked, checked['status'], unresolved=['passing-shift-required'], failures=checked['failures'])
    need(checked['evidence_card']['shift_obligations']['total_transfer'] is True, 'value requires C1 and nonvacuity, not a partial or sound-for-no shift')
    # One caller allowance covers validation and measurement, not a fresh B per phase.
    spent = checked['evidence_card']['evidence']['coverage']['work']
    work = P.Work(budget_work)
    work.used = spent
    compiled = compiled_job(document, shift)
    failures, rows, outputs, baseline_outputs = [], [], {}, {}
    stage, x = 'preprocess', None
    try:
        source, _ = S.statement(shift['source'], shift_path.parent, work)
        target, _ = S.statement(shift['target'], shift_path.parent, work)
        weights = workload(document['workload'], source.inputs)
        prep, construction = execute(compiled[0], {}, work)
        stage = 'target-solver'
        # Check the named solver on its entire declared target domain, including
        # target inputs outside the encoder's image.
        for t, answers in zip(target.inputs, target.answers):
            x = json.loads(t)
            value, _ = execute(compiled[1], {'x': x, 'p': prep}, work)
            if canonical(value) not in answers:
                failures.append({'stage': stage, 'input': x, 'output': value, 'reason': 'target-solver-answer-invalid'})
        for x_text, answers in zip(source.inputs, source.answers):
            x = json.loads(x_text)
            stage = 'incumbent'
            baseline, incumbent_steps = execute(compiled[2], {'x': x}, work)
            if canonical(baseline) not in answers:
                failures.append({'stage': stage, 'input': x, 'output': baseline, 'reason': 'incumbent-answer-invalid'})
            stage = 'composition'
            y, components = composition(compiled, x, prep, work)
            if canonical(y) not in answers:
                failures.append({'stage': stage, 'input': x, 'output': y, 'reason': 'composition-answer-invalid'})
            rows.append({'input': x, **components, 'total': whole_cost(components), 'incumbent': incumbent_steps})
            outputs[x_text], baseline_outputs[x_text] = canonical(y), canonical(baseline)
    except P.BudgetStop:
        return result_card(document, checked, 'Refuted' if failures else 'Unknown', unresolved=['value-verification-budget'], failures=failures, work_used=work.used)
    except P.Fault as error:
        failures.append({'stage': stage, 'input': x, 'reason': str(error)})
    if failures: return result_card(document, checked, 'Refuted', failures=failures, work_used=work.used)
    count = document['amortisation']['queries']
    metric = document['metric']
    model = {'kind': metric['kind'], 'metric': deepcopy(metric), 'workload': document['workload'],
             'solver_or_oracle': document['target_solver']['name'], 'incumbent': document['incumbent']['name'],
             'amortisation': document['amortisation'],
             'composition_formula': 'construction / reuse_queries + encode + target_solver + decode',
             'excluded': ['parsing', 'compilation', 'correctness verification', 'child process startup'],
             'claim': 'value in this stated execution model and workload only'}
    exact = {'construction': construction, 'rows': rows, 'units': 'finite-expression term/search-state visits',
             'checker_identity': identity(), 'verification_work_used': work.used}
    if metric['kind'] == 'certified':
        aggregate = (lambda values: weighted(values, weights)) if metric['aggregate'] == 'expected' else max
        shifted = Fraction(construction, count) + aggregate([row['total'] for row in rows])
        incumbent = aggregate([row['incumbent'] for row in rows])
        model.update(units=exact['units'], composition=rational(shifted), incumbent_cost=rational(incumbent),
                     saving=rational(incumbent - shifted))
        return result_card(document, checked, 'Found', costs=model, evidence={'certified_counts': exact, 'measured': None}, work_used=work.used)
    # Imported relation-entry allowance bounds the repeat/input observation grid.
    # It is a transport-size guard, not an arbitrary search truncation.
    need(metric['repeats'] * len(source.inputs) <= MAX_RELATION_ENTRIES, 'measurement observation grid exceeds finite evidence allowance')
    job = {'document': document, 'shift': shift, 'inputs': [json.loads(t) for t in source.inputs],
           'outputs': outputs, 'baseline_outputs': baseline_outputs, 'budget_work': budget_work - work.used}
    measured = measurement(job, metric['time_limit_seconds'])
    if measured['status'] != 'Found':
        return result_card(document, checked, measured['status'], evidence={'certified_counts': exact, 'measured': measured},
                           unresolved=['measurement'] if measured['status'] == 'Unknown' else [],
                           failures=[] if measured['status'] == 'Unknown' else [{'stage': 'measurement', 'reason': measured['reason']}], work_used=work.used)
    shifted, baseline = [], []
    for sample in measured['samples']:
        shifted.append(Fraction(sample['construction_ns'], count) + weighted([r['composition_ns'] for r in sample['rows']], weights))
        baseline.append(weighted([r['incumbent_ns'] for r in sample['rows']], weights))
    stats, base_stats = statistics(shifted), statistics(baseline)
    model.update(units='nanoseconds', composition=stats['mean'], incumbent_cost=base_stats['mean'],
                 saving=rational(ratio(base_stats['mean']) - ratio(stats['mean'])),
                 estimator='mean of complete finite-workload weighted repeat timings',
                 uncertainty=stats, selection_used=metric['selection_used'],
                 failure_policy='semantic failures excluded before timing; stopped runs return Unknown without partial samples')
    return result_card(document, checked, 'Found', costs=model,
                       evidence={'certified_counts': exact, 'measured': measured, 'incumbent_statistics': base_stats}, work_used=work.used)


def check_path(path, *, budget_work):
    path = Path(path)
    raw = read_bytes(path)
    result = check(read_json(path), base=path.parent, budget_work=budget_work)
    need(read_bytes(path) == raw, 'value card changed during checking')
    return result


def candidates(path, *, budget_work):
    path = Path(path)
    document = read_json(path)
    keys(document, {'schema', 'candidates'}, where='value candidates')
    need(document['schema'] == 'zal/value-candidates/1' and type(document['candidates']) is list and document['candidates'], 'nonempty value candidate scope required')
    seen, results = set(), []
    for entry in document['candidates']:
        keys(entry, {'id', 'path', 'budget_work'}, where='value candidate')
        name(entry['id']); need(entry['id'] not in seen, 'duplicate candidate id'); seen.add(entry['id'])
        P.Work(entry['budget_work'])
        result = check_path(path.parent / entry['path'], budget_work=min(budget_work, entry['budget_work']))
        results.append({'id': entry['id'], 'result': result})
    versions = {r['result']['evidence_card']['problem']['version_sha256'] for r in results}
    need(len(versions) == 1, 'value comparison requires the same source problem version')
    found = [r for r in results if r['result']['status'] == 'Found']
    signatures = {canonical({k: r['result']['evidence_card']['cost'][k] for k in ('kind', 'units', 'workload', 'amortisation', 'metric')}) for r in found}
    need(len(signatures) <= 1, 'cost comparison requires the same metric, workload and amortisation')
    selected = min(found, key=lambda r: ratio(r['result']['score'])) if found else None
    unknown = [r['id'] for r in results if r['result']['status'] == 'Unknown']
    evidence = deepcopy((selected or results[0])['result']['evidence_card'])
    status = 'Found' if selected else 'Unknown' if unknown else 'Refuted'
    evidence['candidate_scope'].update(scope_sha256=digest(document), admission='only the listed candidates evaluated under this workload')
    evidence['result'].update(answer=status, validity='valid' if selected else 'unknown' if unknown else 'invalid',
                             optimality='unresolved' if unknown else 'not-claimed', unresolved_obligations=['candidate:' + x for x in unknown])
    if selected:
        evidence['cost']['comparison'] = 'lowest ' + ('estimated' if evidence['cost']['kind'] == 'estimated' else 'declared-model') + ' cost among evaluated candidates only'
    return {'schema': 'zal/value-candidates-result/1', 'status': status, 'selected_candidate': selected['id'] if selected else None,
            'candidates': results, 'evidence_card': evidence, 'authority': 'none'}


def add_command(sub):
    p = sub.add_parser('shift-value', help='Check whole-composition value under an explicit finite workload')
    p.add_argument('card', type=Path, nargs='?')
    p.add_argument('--candidates', type=Path)
    p.add_argument('--budget-work', type=int, required=True)
    p.add_argument('--out', type=Path, required=True)


def main(options):
    from factory import write_new
    try:
        need((options.card is None) != (options.candidates is None), 'give a value card or --candidates')
        result = check_path(options.card, budget_work=options.budget_work) if options.card else candidates(options.candidates, budget_work=options.budget_work)
        write_new({'result.json': canonical(result) + '\n', 'evidence.json': canonical(result['evidence_card']) + '\n'}, options.out, exact_utf8=True)
        print(json.dumps(result))
        return {'Found': 0, 'Refuted': 1, 'Unknown': 2}[result['status']]
    except (ValueError, OSError, TypeError, KeyError) as error:
        print(json.dumps({'status': 'refused', 'reason': str(error), 'authority': 'none'}), file=sys.stderr)
        return 2


if __name__ == '__main__':
    need(sys.argv[1:] == ['--measure-worker'], 'use run.py shift-value')
    from zal_notation.core import MAX_BYTES, loads
    source = sys.stdin.read(MAX_BYTES + 1)
    need(len(source.encode('utf-8')) <= MAX_BYTES, 'measurement input exceeds exchange allowance')
    print(canonical(measure_job(loads(source))))
