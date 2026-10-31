"""Finite, source-bound prefix exclusion; never an unrestricted semantic lemma.

Learning may be expensive. Replay reconstructs the *entire* permitted completion
set and independently executes a decisive in-domain witness for each completion.
"""
from __future__ import annotations
import hashlib
from ..strict import Refusal, canonical, exact_keys, loads

SCHEMA = 'zenofcis-workbench/finite-prefix-exclusion/1'


def _work():
    return dict(candidate_evaluations=0, case_evaluations=0,
                reference_evaluations=0, domain_cases_enumerated=0,
                complete_candidates_checked=0, completion_coverage_enumerated=0,
                witness_reexecutions=0)


def _engine():
    from .. import engine
    return engine


def _inputs(goal):
    engine = _engine()
    provider = engine._provider(goal)
    if provider is not None:
        yield from provider.cases()
    else:
        for values, key in engine.cases():
            yield {'values': list(values), 'key': key}


def _context(goal, depth_bound, work):
    engine = _engine()
    if type(goal) is not str or goal not in engine.GOALS:
        raise Refusal('unknown pruning goal')
    ceiling = 5 if goal == 'graph-reachability' else 4
    depth = ceiling if depth_bound is None else depth_bound
    if type(depth) is not int or not 1 <= depth <= ceiling:
        raise Refusal('depth outside supported closed grammar')
    source = engine.source_identity()
    domain = engine.domains()[goal]
    if type(domain.get('case_count')) is not int or not 0 < domain['case_count'] <= 100000:
        raise Refusal('invalid pruning domain bound')
    digest = hashlib.sha256()
    count = 0
    for case in _inputs(goal):
        count += 1
        work['domain_cases_enumerated'] += 1
        if count > domain['case_count']:
            raise Refusal('domain enumeration exceeds declared bound')
        digest.update(canonical(case) + b'\n')
    if count != domain['case_count']:
        raise Refusal('domain enumeration incomplete')
    all_plans = engine.plans(goal)
    work['completion_coverage_enumerated'] += len(all_plans)
    if any(type(p) is not tuple or not p or len(p) > ceiling for p in all_plans):
        raise Refusal('unexpected closed grammar plan')
    operators = engine._operators()
    used = sorted(operators)  # Bind even currently unused registered forms.
    result = dict(goal=goal, depth_bound=depth, grammar_ceiling=ceiling,
                  domain=domain, domain_cases_sha256=digest.hexdigest(),
                  source_identity=source, plans=[list(p) for p in all_plans if len(p) <= depth],
                  operators=[dict(id=x, input_type=operators[x].input_type,
                                  output_type=operators[x].output_type,
                                  requires=list(operators[x].requires), ensures=list(operators[x].ensures)) for x in used])
    if engine.source_identity() != source:
        raise Refusal('source changed during context construction')
    return loads(canonical(result))


def context(goal, depth_bound=None, *, work=None):
    """Reconstruct binding from current code; caller-supplied bindings not accepted."""
    if work is None:
        work = _work()
    else:
        if type(work) is not dict or work:
            raise Refusal('context work accumulator must initially be an empty dict')
        work.update(_work())
    return _context(goal, depth_bound, work)


def _prefix(prefix):
    if type(prefix) not in (list, tuple) or len(prefix) > 5 or any(type(x) is not str for x in prefix):
        raise Refusal('invalid prefix')
    return list(prefix)


def _matching(ctx, prefix):
    return [p for p in ctx['plans'] if p[:len(prefix)] == prefix]


def _observe(goal, steps, case, work):
    engine = _engine()
    provider = engine._provider(goal)
    # Separate reference execution happens before candidate execution. A refusal
    # in the reference is NOT evidence that a candidate is invalid.
    work['reference_evaluations'] += 1
    expected = (provider.reference(case) if provider else
                engine.reference(goal, case['values'], case['key']))
    canonical(expected)
    work['case_evaluations'] += 1
    try:
        actual = (provider.evaluate(tuple(steps), case) if provider else
                  engine.evaluate(tuple(steps), case['values'], case['key']))
    except Refusal as error:
        return dict(expected=expected, actual=None, outcome='premise-refused', reason=str(error))
    canonical(actual)
    if type(expected) is not type(actual) or canonical(expected) != canonical(actual):
        return dict(expected=expected, actual=actual, outcome='refuted', reason='observation mismatch')
    return None


def learn(goal, prefix, *, depth_bound=None, max_case_checks=None, cancelled=lambda: False):
    """Find exclusion witnesses for ALL completions, or return no certificate.

    max_case_checks caps candidate evaluations (not domain reconstruction). A
    budget cutoff is unknown, never an exclusion. Work includes failed attempts.
    """
    if max_case_checks is not None and (type(max_case_checks) is not int or max_case_checks < 0):
        raise Refusal('invalid witness search budget')
    work = _work()
    ctx = _context(goal, depth_bound, work)
    prefix = _prefix(prefix)
    completions = _matching(ctx, prefix)
    if not completions:
        if _engine().source_identity() != ctx['source_identity']:
            raise Refusal('source changed during learning')
        return dict(certificate=None, work=work, reason='no completions; no semantic certificate issued')
    records = []
    for steps in completions:
        work['candidate_evaluations'] += 1
        witness = None
        for index, case in enumerate(_inputs(goal)):
            work['domain_cases_enumerated'] += 1
            if cancelled():
                raise Refusal('pruning learning cancelled')
            if max_case_checks is not None and work['case_evaluations'] >= max_case_checks:
                if _engine().source_identity() != ctx['source_identity']:
                    raise Refusal('source changed during learning')
                return dict(certificate=None, work=work, reason='witness search budget exhausted; unknown')
            observation = _observe(goal, steps, case, work)
            if observation is not None:
                witness = dict(case_index=index, input=case, **observation)
                break
        if witness is None:
            work['complete_candidates_checked'] += 1
            if _engine().source_identity() != ctx['source_identity']:
                raise Refusal('source changed during learning')
            return dict(certificate=None, work=work, reason='a completion satisfies the entire finite domain',
                        qualifying_completion_id='>'.join(steps))
        records.append(dict(steps=steps, witness=witness))
    if _engine().source_identity() != ctx['source_identity']:
        raise Refusal('source changed during learning')
    cert = dict(schema=SCHEMA, context=ctx, prefix=prefix, completions=records)
    # Same bounded strict transport for writer and reader.
    cert = loads(canonical(cert))
    return dict(certificate=cert, work=work, reason='every finite completion excluded by a checked witness')


def replay(certificate, *, goal=None, prefix=None, depth_bound=None):
    """Freshly check coverage and witnesses; returns only checked exclusions.

    Accept bytes through strict duplicate-key/float rejecting JSON decoder, or a
    JSON tree through the same validation. This is source-file binding, not
    attestation against a hostile Python process.
    """
    cert = loads(certificate if type(certificate) is bytes else canonical(certificate))
    exact_keys(cert, ('schema', 'context', 'prefix', 'completions'))
    if cert['schema'] != SCHEMA or type(cert['context']) is not dict:
        raise Refusal('invalid pruning certificate schema')
    supplied = cert['context']
    if type(supplied.get('goal')) is not str or type(supplied.get('depth_bound')) is not int:
        raise Refusal('invalid pruning context')
    if goal is not None and (type(goal) is not str or goal != supplied['goal']):
        raise Refusal('goal binding mismatch')
    if depth_bound is not None and (type(depth_bound) is not int or depth_bound != supplied['depth_bound']):
        raise Refusal('depth binding mismatch')
    supplied_prefix = _prefix(cert['prefix'])
    if prefix is not None and _prefix(prefix) != supplied_prefix:
        raise Refusal('prefix binding mismatch')
    work = _work()
    ctx = _context(supplied['goal'], supplied['depth_bound'], work)
    if canonical(ctx) != canonical(supplied):
        raise Refusal('grammar/source/domain/depth context mismatch')
    expected = _matching(ctx, supplied_prefix)
    records = cert['completions']
    if not expected or type(records) is not list or len(records) != len(expected):
        raise Refusal('completion coverage mismatch')
    for steps, record in zip(expected, records):
        exact_keys(record, ('steps', 'witness'))
        if record['steps'] != steps:
            raise Refusal('completion coverage/order mismatch')
        witness = record['witness']
        exact_keys(witness, ('case_index', 'input', 'expected', 'actual', 'outcome', 'reason'))
        index = witness['case_index']
        if type(index) is not int or not 0 <= index < ctx['domain']['case_count']:
            raise Refusal('invalid witness case ordinal')
        case = None
        for ordinal, candidate_case in enumerate(_inputs(ctx['goal'])):
            work['domain_cases_enumerated'] += 1
            if ordinal == index:
                case = candidate_case
                break
        if case is None or canonical(case) != canonical(witness['input']):
            raise Refusal('witness is not the indexed domain member')
        work['candidate_evaluations'] += 1
        work['witness_reexecutions'] += 1
        observation = _observe(ctx['goal'], steps, case, work)
        if observation is None or canonical(dict(case_index=index, input=case, **observation)) != canonical(witness):
            raise Refusal('witness does not establish the claimed exclusion')
    if _engine().source_identity() != ctx['source_identity']:
        raise Refusal('source changed during replay')
    return dict(excluded_candidate_ids=['>'.join(p) for p in expected], work=work,
                scope='finite completion exclusion under exact source/grammar/depth/domain/goal binding')
