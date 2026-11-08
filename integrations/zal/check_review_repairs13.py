"""Build review 8 regressions. Caller holds heavy.lock; no historical check changes."""
import copy
import hashlib
import io
import json
import sys
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

from finite_resources import LEGACY, parser_policy
import arena_check
from arena_spec import load as arena_load, parse as arena_parse
import behavior
import observation_game as game
import observations
import refund_recovery as recovery
import review_workspace as workspace
import results as r
from check_review_repairs4 import row
from knowledge import Budget, solve
from omega import solve as solve_omega
from test_refund_recovery import inputs


def refused(call, message):
    try:
        call()
    except ValueError as error:
        return str(error) == message
    return False


def packet(mode='perfect', kind='safety', marks=()):
    value = dict(schema='zeno-fcis/arena/2', observation=mode, roots=[0],
        objective={"kind": kind, 'priorities' if kind == 'parity' else 'states': list(marks)},
        nodes=[dict(owner=1, observation='x', edges=[['hold', 0]])])
    arena = arena_parse(value, policy=LEGACY)
    # This is the review's exact one-node certificate and partial knowledge graph.
    if kind == 'safety':
        cert = dict(kind='safety', winning=[0], strategy=[], ranks=[], counterstrategy=[])
        knowledge = (dict(nodes=[dict(belief=[0], action=None)], roots=[0], owners=[1],
                          bad=[False], edges=[[['x', 0]]]) if mode == 'partial' else None)
        return dict(schema='zeno-fcis/arena-certificate/2', game=value, knowledge=knowledge, certificate=cert), arena
    submitted = solve_omega(arena, Budget())
    submitted['schema'] = 'zeno-fcis/arena-certificate/2'
    return submitted, arena


def checker_cases(out):
    rows = []
    cases = [('perfect', *packet()), ('partial', *packet('partial'))]
    for kind, marks in (('reachability', [0]), ('reachability', []), ('buchi', [0]),
                        ('buchi', []), ('co-buchi', [0]), ('co-buchi', []), ('parity', [0]), ('parity', [1])):
        cases.append((kind + '-' + str(marks), *packet(kind=kind, marks=marks)))
    for label, submitted, arena in cases:
        ordinary = arena_check.check(submitted, arena, policy=LEGACY)
        work = ordinary['checker_work']
        def pair(submitted=submitted, arena=arena, work=work, ordinary=ordinary):
            exact = arena_check.check(submitted, arena, policy=replace(LEGACY, max_work=work))
            try:
                arena_check.check(submitted, arena, policy=replace(LEGACY, max_work=work - 1))
            except arena_check.CheckerLimit as error:
                short = error.record == dict(limit_name='max_work', allowance=work-1, observed=work,
                    unit='work charges', coverage='certificate admission or semantic checking incomplete',
                    measurement='independent checker invocation; structural item visits and elapsed monotonic seconds')
            else:
                short = False
            return dict(exact=exact == ordinary, short=short)
        rows.append(row('B811-tight-' + label, dict(exact=True, short=True), pair))
        for name in ('max_work', 'checker_seconds'):
            def zero(submitted=submitted, arena=arena, name=name):
                try:
                    arena_check.check(submitted, arena, policy=replace(LEGACY, **{name: 0}))
                except arena_check.CheckerLimit as error:
                    b = error.record
                    return dict(typed=True, named=b['limit_name'] == name, allowance=b['allowance'],
                                observed=b['observed'] >= 0, incomplete=bool(b['coverage']))
                return dict(typed=False)
            rows.append(row('B811-zero-' + label + '-' + name,
                dict(typed=True, named=True, allowance=0, observed=True, incomplete=True), zero))
    # Whole-invocation clock: admission consumes the time, before safety/omega.
    for label, submitted, arena in cases:
        def admission_time(submitted=submitted, arena=arena):
            with patch.object(arena_check.time, 'monotonic', side_effect=[10, 10, 12]):
                try:
                    arena_check.check(submitted, arena, policy=replace(LEGACY, checker_seconds=1))
                except arena_check.CheckerLimit as error:
                    return error.record['limit_name'] == 'checker_seconds' and error.record['observed'] == 2
            return False
        rows.append(row('B811-admission-clock-' + label, True, admission_time))
        def completion_time(submitted=submitted, arena=arena):
            with patch.object(arena_check.time, 'monotonic', return_value=0) as clock:
                arena_check.check(submitted, arena, policy=replace(LEGACY, checker_seconds=1))
                ticks = clock.call_count
            with patch.object(arena_check.time, 'monotonic', side_effect=[0] * (ticks-1) + [2]):
                try:
                    arena_check.check(submitted, arena, policy=replace(LEGACY, checker_seconds=1))
                except arena_check.CheckerLimit as error:
                    return error.record['limit_name'] == 'checker_seconds' and error.record['observed'] == 2
            return False
        rows.append(row('B811-completion-clock-' + label, True, completion_time))
        def same_owner(submitted=submitted, arena=arena):
            from contextlib import ExitStack
            seen = []
            def wrapped(function):
                def invoke(*args, **kwargs):
                    seen.append(kwargs['budget'])
                    return function(*args, **kwargs)
                return invoke
            with ExitStack() as stack:
                for name in ('parse', 'knowledge_graph', 'safety', 'omega'):
                    stack.enter_context(patch.object(arena_check, name, side_effect=wrapped(getattr(arena_check, name))))
                arena_check.check(submitted, arena, policy=LEGACY)
            return len(seen) == (3 if arena.partial else 2) and len({id(b) for b in seen}) == 1 and seen[0] is not None
        rows.append(row('B811-single-owner-' + label, True, same_owner))
    # Semantic negatives stay distinct from typed resource exhaustion.
    for label, submitted, arena in cases:
        broken = copy.deepcopy(submitted); broken['certificate']['winning'] = [1]
        def malformed(broken=broken, arena=arena):
            try:
                arena_check.check(broken, arena, policy=LEGACY)
            except arena_check.CheckerLimit:
                return False
            except ValueError:
                return True
            return False
        rows.append(row('B811-malformed-' + label, True, malformed))
    return rows


def refund_case(out, *, policy, mode, label, expected, limit=None):
    source, binding = inputs()
    q = recovery.question(receiver='D', observation=mode)
    adapter = recovery.produce(source, binding, q, resource_policy=policy)
    validation = recovery.validate(source, binding, q, adapter)
    children = recovery.check_children(adapter, out / label, limits=policy.search_limits(), seconds=policy.solver_seconds)
    snapshot = workspace.snapshot(adapter, validation, children)
    answer = snapshot.wire()['answer']
    cards = [workspace.cards(snapshot, expanded=(v,) * len(workspace.CARDS)).wire()['result'] for v in (False, True)]
    good = validation.wire()['accepted'] and answer['result'] == expected
    if limit is not None:
        good = good and answer['attempt_status'] == answer['reason'] == 'budget'
        good = good and answer['budget']['limit_name'] == limit and answer['budget']['allowance'] == getattr(policy, limit)
        good = good and not answer['budget']['complete'] and bool(answer['budget']['incomplete_coverage'])
        good = good and all(c['report']['status'] == 'UNKNOWN' and not c['replayed'] for c in children)
        good = good and all(c['result'] == 'unknown' and c['attempt_status'] == c['reason'] == 'budget' and
                            c['budget'] == answer['budget'] for c in cards)
    else:
        good = good and all(c['replayed'] for c in children) and workspace.current(snapshot)
        good = good and all(c['result'] == expected for c in cards)
    (out / (label + '-snapshot.json')).write_bytes(snapshot.raw)
    return good


def route_cases(out):
    rows = []
    for mode in ('partial', 'perfect'):
        rows.append(row('B811-refund-zero-seconds-' + mode, True,
            lambda mode=mode: refund_case(out, policy=replace(LEGACY, checker_seconds=0), mode=mode,
                label='zero-' + mode, expected='unknown', limit='checker_seconds')))
        source, binding = inputs()
        a = recovery.produce(source, binding, recovery.question(receiver='D', observation=mode), resource_policy=LEGACY)
        case = a.wire()['cases'][0]
        model = behavior.parse(case['model'], parser_policy=parser_policy(LEGACY))
        profile = game.parse_profile(case['profile'], model)
        report = game.check_with_policy(model, profile, policy=LEGACY)
        work = report['verdict']['checker_work']
        for delta, expected, limit in ((0, 'holds', None), (-1, 'unknown', 'max_work')):
            label = 'tight-' + mode + '-' + str(delta)
            rows.append(row('B811-refund-' + label, True,
                lambda mode=mode, work=work, delta=delta, expected=expected, limit=limit, label=label:
                    refund_case(out, policy=replace(LEGACY, max_work=work+delta), mode=mode,
                                label=label, expected=expected, limit=limit)))
        # Malformed certificate normalization is still certificate rejected.
        broken = copy.deepcopy(report); broken['packet']['certificate']['winning'] = [999]
        failure = recovery.replay_case(case, broken)
        rows.append(row('B811-refund-rejection-' + mode, dict(attempt='candidate-rejected', budget=None),
            lambda failure=failure: dict(attempt=failure.attempt, budget=failure.budget)))
    for maximum in (4096, 1 << 40, sys.maxsize - 1):
        rows.append(row('B812-refund-' + str(maximum), True,
            lambda maximum=maximum: refund_case(out, policy=replace(LEGACY, max_source_bytes=maximum),
                mode='partial', label='read-' + str(maximum), expected='holds')))
    return rows


def reader_cases(out):
    rows = []
    tiny = out / 'tiny.json'; tiny.write_bytes(b'{}\n')
    arena_file = out / 'arena.json'
    arena_file.write_text(json.dumps(packet()[0]['game']))
    assert len(arena_file.read_bytes()) == 187  # Review's exact valid input.
    for maximum in (4096, 1 << 40, sys.maxsize - 1):
        rows.append(row('B812-tiny-' + str(maximum), b'{}\n'.hex(), lambda maximum=maximum: observations.read(tiny, maximum).hex()))
        rows.append(row('B812-arena-' + str(maximum), True,
            lambda maximum=maximum: arena_load(arena_file, policy=LEGACY, max_bytes=maximum) == packet()[1]))
    for name, path, load in (('input', tiny, observations.read), ('arena', arena_file,
        lambda path, maximum: arena_load(path, policy=LEGACY, max_bytes=maximum))):
        size = len(path.read_bytes())
        rows.append(row('B812-boundary-' + name, dict(exact=True, short=True),
            lambda path=path, load=load, size=size, name=name: dict(exact=bool(load(path, size)),
                short=refused(lambda: load(path, size-1), 'input byte bound' if name == 'input' else 'arena byte bound'))))
        def io_failure(path=path, load=load):
            with patch.object(Path, 'open', side_effect=OSError('review read failure')):
                try:
                    load(path, 4096)
                except OSError as error:
                    return str(error) == 'review read failure'
            return False
        rows.append(row('B812-io-' + name, True, io_failure))
    # Inspect the actual request sizes independently of actual file length.
    class ObservedIO(io.BytesIO):
        def readinto(self, buffer):
            assert len(buffer) <= io.DEFAULT_BUFFER_SIZE
            return super().readinto(buffer)
    for maximum in (4096, 1 << 40, sys.maxsize - 1):
        def bounded_requests(maximum=maximum):
            from resource_policy import read_bounded
            return read_bounded(ObservedIO(b'x' * 20000), maximum, 'over') == b'x' * 20000 if maximum > 20000 else refused(
                lambda: read_bounded(ObservedIO(b'x' * 20000), maximum, 'over'), 'over')
        rows.append(row('B812-buffer-' + str(maximum), True, bounded_requests))
    return rows


def writer_cases(out):
    rows = []
    # Isolate each artifact, including the encoded binding. These are writer
    # admission controls; the complete independent replay positive is below.
    for artifact in ('model.zal', 'profile.json', 'binding.json', 'result.json'):
        model_bytes = b'x' * 8000 if artifact == 'model.zal' else b'x'
        profile_bytes = b'x' * 8000 if artifact == 'profile.json' else b'{}'
        report = {'padding': 'x' * 8000} if artifact == 'result.json' else {}
        policy = LEGACY
        # Measure the actual encoder and bind the caller allowance to that file.
        probe = out / ('writer-measure-' + artifact)
        observations.write_bundle(probe, 'game', model_bytes, profile_bytes, report, {},
                                  policy.search_limits(), resource_policy=policy)
        maximum = len((probe / artifact).read_bytes())
        if artifact == 'binding.json':
            # Policy digits are in binding.json too; find its actual fixed size.
            while True:
                policy = replace(policy, max_source_bytes=maximum)
                probe = out / ('writer-measure-binding-' + str(maximum))
                # Encoding measurement under a roomy allowance, before admission.
                with patch.object(observations, 'encode', wraps=observations.encode) as encoder:
                    try:
                        observations.write_bundle(probe, 'game', model_bytes, profile_bytes, report, {},
                                                  policy.search_limits(), resource_policy=policy)
                    except ValueError as error:
                        assert str(error) == 'input byte bound'
                    actual = len(observations.encode(encoder.call_args_list[-1].args[0]))
                if actual == maximum:
                    break
                maximum = actual
        for delta in (0, 1):
            directory = out / ('writer-' + artifact + '-' + str(delta))
            policy = replace(LEGACY, **{('max_artifact_bytes' if artifact == 'result.json' else 'max_source_bytes'): maximum-delta})
            def observe(directory=directory, policy=policy, model_bytes=model_bytes, profile_bytes=profile_bytes,
                        report=report, artifact=artifact, maximum=maximum):
                try:
                    observations.write_bundle(directory, 'game', model_bytes, profile_bytes,
                                              report, {}, policy.search_limits(), resource_policy=policy)
                except ValueError as error:
                    return dict(accepted=False, fresh=not directory.exists(),
                                named=str(error) == ('result byte bound' if artifact == 'result.json' else 'input byte bound'))
                return dict(accepted=True, fresh=False, named=len((directory / artifact).read_bytes()) == maximum)
            rows.append(row('B813-writer-' + artifact + '-' + str(delta),
                dict(accepted=not bool(delta), fresh=bool(delta), named=True), observe))
    # Review's isolated binding-only and profile-only pairs, using actual encoders.
    source, binding = inputs()
    adapter = recovery.produce(source, binding, recovery.question(receiver='D'), resource_policy=LEGACY)
    case = adapter.wire()['cases'][0]
    for label, maximum, long_label, accepted in (('binding-only-over', 2200, False, False),
        ('profile-only-over', 3000, True, False), ('valid-positive', 5000, True, True)):
        def real_pair(label=label, maximum=maximum, long_label=long_label):
            policy = replace(LEGACY, max_source_bytes=maximum, max_label_chars=8192)
            model = behavior.parse(case['model'], parser_policy=parser_policy(policy))
            pd = copy.deepcopy(case['profile']); pd['resource_policy'] = policy.wire()
            if long_label: pd['states'][0]['observation'] = 'x' * 1500
            profile = game.parse_profile(pd, model)
            report = game.check_with_policy(model, profile, policy=policy)
            directory = out / label
            try:
                observations.write_bundle(directory, 'game', case['model'].encode(), observations.encode(profile.wire()),
                    report, observations.identities(resource_policy=policy), policy.search_limits(), resource_policy=policy)
            except ValueError as error:
                return dict(accepted=False, correct=not directory.exists() and str(error) == 'input byte bound')
            replay = observations.verify(directory, directory/'model.zal', directory/'profile.json', resource_policy=policy)
            return dict(accepted=True, correct=replay['status'] == 'CHECKED')
        rows.append(row('B813-' + label, dict(accepted=accepted, correct=True), real_pair))
    return rows


def source_cases(out):
    rows = []
    root = out / 'sources'; root.mkdir()
    path = root / 'probe.py'; raw = b'#' + b'x' * (1024 * 1024); path.write_bytes(raw)
    def modern():
        with patch.object(observations, 'ROOT', root), patch.object(observations, 'SOURCES', ('probe.py',)):
            return observations.identities(resource_policy=LEGACY) == {'probe.py': hashlib.sha256(raw).hexdigest()}
    rows.append(row('B814-unbounded-source-hash', True, modern))
    def legacy():
        with patch.object(observations, 'ROOT', root), patch.object(observations, 'SOURCES', ('probe.py',)):
            return refused(observations.identities, 'input byte bound')
    rows.append(row('B814-legacy-source-admission', True, legacy))
    before = observations.identities(resource_policy=LEGACY)
    rows.append(row('B814-exact-current-hashes', True, lambda: before == observations.identities()))
    path.write_bytes(raw + b'\n')
    def drift():
        with patch.object(observations, 'ROOT', root), patch.object(observations, 'SOURCES', ('probe.py',)):
            return observations.identities(resource_policy=LEGACY)['probe.py'] != hashlib.sha256(raw).hexdigest()
    rows.append(row('B814-drift', True, drift))
    path.unlink()  # Own unreferenced padding scratch; no evidence refers to this file.
    path.symlink_to('missing.py')
    def symlink():
        with patch.object(observations, 'ROOT', root), patch.object(observations, 'SOURCES', ('probe.py',)):
            return refused(lambda: observations.identities(resource_policy=LEGACY), 'regular input file required')
    rows.append(row('B814-regular-files-only', True, symlink))
    path.unlink()
    return rows


def replay_exhaustion_cases(out):
    from check_review_sweeps import stage_fixture
    rows = []
    for mode in ('partial', 'perfect'):
        saved = r.Record((out / ('tight-' + mode + '-0-snapshot.json')).read_bytes())
        s = saved.wire(); adapter = r.Record.of(s['adapter']); validation = r.Record.of(s['validation'])
        comparison = workspace.review_change(saved, saved, saved)
        host, grant, approval = stage_fixture(workspace, comparison)
        def observe(saved=saved, s=s, adapter=adapter, validation=validation, comparison=comparison,
                    host=host, grant=grant, approval=approval):
            def exhausted(self, count=1):
                raise arena_check.CheckerLimit('checker_seconds', self.policy.checker_seconds,
                                               self.policy.checker_seconds + 1)
            with patch.object(arena_check.CheckerBudget, 'charge', exhausted):
                parent = recovery.close_parent(adapter, validation, s['children']).wire()
                single = recovery.normalize_case(adapter, validation, 0, s['children'][0]['legacy_receipt'].encode('ascii')).wire()
                _, failure = workspace.checked_snapshot(saved)
                _, change_failure = workspace.checked_change(comparison)
                cards = [workspace.cards(saved, expanded=(v,) * len(workspace.CARDS)).wire() for v in (False, True)]
                stage = workspace.stage(comparison, grant, approval, host).wire()
                forged = copy.deepcopy(s); forged['answer']['bindings']['checkers']['sha256'] = '0' * 64
                _, stale = workspace.checked_snapshot(r.Record.of(forged))
            values = [parent, single, failure.wire(), change_failure.wire(), *[c['result'] for c in cards]]
            return dict(typed=all(v['result'] == 'unknown' and v['attempt_status'] == v['reason'] == 'budget' and
                                v['budget']['limit_name'] == 'checker_seconds' and v['budget']['allowance'] == 30 and
                                v['budget']['observed'] == 31 and v['budget']['complete'] is False and
                                v['budget']['incomplete_coverage'] for v in values),
                visible=all(c['cards'][0]['summary']['budget'] == c['result']['budget'] and 'checker_seconds' in c['text'] for c in cards),
                stage=stage['status'] == 'refused' and stage['obligation'] == 'admission.evidence',
                stale_identity=stale.wire()['attempt_status'] == 'invalid or stale evidence',
                saved_bytes=saved.raw == r.encode(s))
        rows.append(row('B811-current-replay-budget-' + mode,
                        dict(typed=True, visible=True, stage=True, stale_identity=True, saved_bytes=True), observe))
    return rows


def run(out):
    out.mkdir(parents=True, exist_ok=False)
    rows = checker_cases(out) + reader_cases(out) + writer_cases(out) + route_cases(out) + source_cases(out) + replay_exhaustion_cases(out)
    (out / 'repair13-results.json').write_bytes(r.encode(rows))
    return rows


if __name__ == '__main__':
    rows = run(Path(sys.argv[1]))
    print(json.dumps(dict(controls=len(rows), matched=sum(x['matched'] for x in rows),
                         failures=[x for x in rows if not x['matched']]), indent=2))
    raise SystemExit(0 if all(x['matched'] for x in rows) else 1)
