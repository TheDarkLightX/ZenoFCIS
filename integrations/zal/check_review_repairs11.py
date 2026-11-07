"""Review 7 regressions and explicit version-2 qualification. Caller holds heavy.lock."""
import copy
import json
import inspect
import sys
from dataclasses import replace
from unittest.mock import patch

import app_effects
import behavior
import behavior2
import factory
import observation_game as game
import refund_recovery as recovery
import review_workspace as workspace
import results as r
from finite_resources import LEGACY, ParserPolicy, ResourcePolicy, parser_policy
from arena_spec import parse as arena_parse, load as arena_load
from arena_check import check as certificate_check
from knowledge import Budget, Limit, solve
from check_review_repairs4 import row
from check_review_repairs8 import INVALID, brief
from check_review_sweeps import stage_fixture
from test_refund_recovery import inputs


def refusal(name):
    return dict(status='refused', obligation='admission.' + name)


STAGED = dict(status='staged', obligation='admission.stage')


def stage_brief(change, grant, approval, host, *, required_review=True):
    value = workspace.stage(change, grant, approval, host, required_review=required_review).wire()
    return {key: value[key] for key in ('status', 'obligation')}


def admission_cases(change, out):
    host, grant, approval = stage_fixture(workspace, change)
    rows = []

    def grant_case(name, value, expected, grant_only=None):
        active = r.Record.of(value)
        ap = approval.wire()
        ap['binding'] = workspace.approval_binding(change, active, host.principal)
        reviewed = r.Record.of(ap)
        rows.append(row('B711-' + name, dict(approved=expected, grant_only=grant_only or expected),
            lambda: dict(approved=stage_brief(change, active, reviewed, host),
                         grant_only=stage_brief(change, active, None, host, required_review=False))))

    # Every exact saved-grant case from grant-shape.json, plus its paired list.
    for label, field, value, expected, only in (
        ('schema', 'schema', 'unregistered/grant/999', refusal('grant'), None),
        ('authority', 'execution_authority', 'execute', refusal('grant'), None),
        ('list-revocation', 'revocation_id', [], refusal('grant'), None),
        ('null-coverage', 'covered_changes', None, refusal('grant'), None),
        ('string-exact', 'covered_changes', change.sha256, refusal('grant'), None),
        ('string-prefix', 'covered_changes', 'prefix-' + change.sha256 + '-suffix', refusal('grant'), None),
        ('list-prefix', 'covered_changes', ['prefix-' + change.sha256 + '-suffix'], refusal('grant'), None),
        ('list-exact', 'covered_changes', [change.sha256], STAGED, STAGED),
        ('list-suffix', 'covered_changes', [change.sha256 + '-suffix'], refusal('grant'), None),
        ('empty-coverage', 'covered_changes', [], STAGED, refusal('required_review')),
        ('null-classes', 'classes', None, refusal('grant'), None),
        ('string-classes', 'classes', 'effects', refusal('grant'), None),
        ('unknown-class', 'classes', ['unregistered'], refusal('grant'), None),
        ('null-effects', 'effects', None, refusal('grant'), None),
        ('scalar-effect', 'effects', [1], refusal('grant'), None),
        ('null-issued', 'issued_at', None, refusal('lifetime_or_clock'), None),
        ('bool-lifetime', 'lifetime', True, refusal('lifetime_or_clock'), None),
    ):
        value_g = grant.wire(); value_g[field] = value
        grant_case(label, value_g, expected, only)
    for field in grant.wire():
        value_g = grant.wire(); del value_g[field]
        grant_case('missing-' + field, value_g, refusal('grant'))
    for field in approval.wire():
        value_a = approval.wire(); del value_a[field]
        active = r.Record.of(value_a)
        rows.append(row('B711-missing-approval-' + field, refusal('approval'),
                        lambda active=active: stage_brief(change, grant, active, host)))
    for field, value in (('schema', 'unregistered/approval/999'), ('recorded_at', None),
                         ('review_id', []), ('response', None)):
        value_a = approval.wire(); value_a[field] = value; active = r.Record.of(value_a)
        rows.append(row('B711-approval-' + field, refusal('approval'),
                        lambda active=active: stage_brief(change, grant, active, host)))
    for label, clock in (('future', host.now + 1), ('before-grant', grant.wire()['issued_at'] - 1)):
        value_a = approval.wire(); value_a['recorded_at'] = clock; active = r.Record.of(value_a)
        rows.append(row('B711-approval-clock-' + label, refusal('approval'),
                        lambda active=active: stage_brief(change, grant, active, host)))
    for label, raw in (('empty', b''), ('utf8', b'\xff'), ('array', b'[]'), ('null', b'null')):
        rows.append(row('B711-raw-grant-' + label, refusal('grant'),
                        lambda raw=raw: stage_brief(change, r.Record(raw), approval, host)))
        rows.append(row('B711-raw-approval-' + label, refusal('approval'),
                        lambda raw=raw: stage_brief(change, grant, r.Record(raw), host)))
    rows.append(row('B711-exact-approval-positive', STAGED,
                    lambda: stage_brief(change, grant, approval, host)))
    return rows


def decoding_cases(snapshots, change, out):
    rows = []
    host, grant, approval = stage_fixture(workspace, change)
    for label, raw in (('truncated', change.raw[:-2]), ('trailing', change.raw + b'!'),
                       ('empty', b''), ('invalid-utf8', b'\xff'), ('array', b'[]'), ('null', b'null'),
                       ('recursion', b'[' * 2000 + b']' * 2000)):
        saved = r.Record(raw)
        (out / ('B712-' + label + '.input')).write_bytes(raw)
        ap = approval.wire(); ap['binding']['change_sha256'] = saved.sha256
        approved = r.Record.of(ap)

        def observe(saved=saved, approved=approved, raw=raw):
            _, failure = workspace.checked_change(saved)
            cards = [workspace.cards(snapshots['candidate-D'], expanded=(expanded,) * len(workspace.CARDS),
                                     change=saved).wire() for expanded in (False, True)]
            return dict(checked=brief(failure), cards=[brief(c['result']) for c in cards],
                rendered=all(c['text'] and 'invalid or stale evidence' in c['text'] for c in cards),
                stage=stage_brief(saved, grant, approved, host),
                input_kept=saved.raw == raw and saved.sha256 == r.digest(raw),
                failure_identity=failure.wire()['scope']['saved_change'] == dict(sha256=saved.sha256, bytes=len(raw)),
                card_identities=all(c['cross_links']['change'] == saved.sha256 for c in cards))
        rows.append(row('B712-' + label, dict(checked=INVALID, cards=[INVALID, INVALID], rendered=True,
            stage=refusal('evidence'), input_kept=True, failure_identity=True, card_identities=True), observe))

    def valid():
        comparison, failure = workspace.checked_change(change)
        cards = [workspace.cards(snapshots['candidate-D'], expanded=(expanded,) * len(workspace.CARDS), change=change).wire()
                 for expanded in (False, True)]
        return dict(checked=failure is None and comparison is not None,
                    cards=[c['result']['result'] for c in cards], stage=stage_brief(change, grant, approval, host))
    rows.append(row('B712-valid-positive', dict(checked=True, cards=['holds', 'holds'], stage=STAGED), valid))
    return rows


def policy_cases(out, legacy_snapshots):
    rows = []
    # Explicit regression data: the next integer above each review-7 ceiling.
    policy = replace(LEGACY, max_states=LEGACY.max_states + 1, max_edges=LEGACY.max_edges + 1,
        max_work=LEGACY.max_work + 1, solver_seconds=LEGACY.solver_seconds + 1,
        checker_seconds=LEGACY.checker_seconds + 1, max_response=LEGACY.max_response + 1,
        max_cost=LEGACY.max_cost + 1, max_label_chars=10000,
        max_source_bytes=LEGACY.max_source_bytes * 2, max_artifact_bytes=LEGACY.max_artifact_bytes + 1,
        component_steps=LEGACY.component_steps + 1)
    (out / 'caller-policy.json').write_bytes(r.encode(policy.wire()))
    exact = 10**309
    rows.append(row('B713-exact-counts', dict(integer=True, negative=False, boolean=False, exact_sum=True),
        lambda: dict(integer=r.number(exact, integer=True), negative=r.number(-exact, integer=True),
                     boolean=r.number(True, integer=True), exact_sum=r.number(exact + exact, integer=True))))
    encoded = r.Record.of(dict(schema='zal/refund-invocation/2', work=exact + exact))
    rows.append(row('B713-exact-count-retention', dict(exact=True),
        lambda: dict(exact=encoded.wire()['work'] == exact + exact and r.encode(encoded.wire()) == encoded.raw)))
    rows.append(row('B713-roundtrip-policy', dict(exact=True), lambda: dict(exact=ResourcePolicy.parse(policy.wire()) == policy)))
    rows.append(row('B713-wide-search-budgets', dict(exact=True),
        lambda: dict(exact=Budget(policy.max_states, policy.max_edges, policy.max_work, policy.solver_seconds).maximum == policy.max_work)))
    for field in sorted(policy.wire().keys() - {'schema'}):
        value = policy.wire(); value[field] = True
        def refused(value=value):
            try:
                ResourcePolicy.parse(value)
            except ValueError:
                return dict(refused=True)
            return dict(refused=False)
        rows.append(row('B713-policy-type-' + field, dict(refused=True), refused))

    # Exercise the full registered refund semantics with wider caller allowances.
    source, binding = inputs()
    padded = source.rstrip() + '\n#'
    padded += 'x' * (LEGACY.max_source_bytes + 1 - len(padded))
    snapshots = {}
    for name, receiver, actions, expected in (
        ('base-D', 'D', ('stop',), 'refuted'), ('candidate-D', 'D', ('stop', 'retry'), 'holds'),
        ('candidate-N', 'N', ('stop', 'retry'), 'refuted')):
        q = recovery.question(receiver=receiver, actions=actions)
        adapter = recovery.produce(padded, binding, q, resource_policy=policy)
        with patch.object(app_effects, 'lower', side_effect=AssertionError('producer disabled')):
            validation = recovery.validate(padded, binding, q, adapter)
        children = recovery.check_children(adapter, out / name, limits=policy.search_limits(), seconds=policy.solver_seconds)
        snapshots[name] = workspace.snapshot(adapter, validation, children)
        def observe(adapter=adapter, validation=validation, children=children, name=name):
            return dict(accepted=validation.wire()['accepted'], result=snapshots[name].wire()['answer']['result'],
                steps=f'budget steps {policy.component_steps};' in adapter.wire()['provenance']['project.zeno'],
                profile=all(c['profile']['schema'] == game.SCHEMA_2 and c['profile']['resource_policy'] == policy.wire()
                            for c in adapter.wire()['cases']),
                receipts=all(c['report']['schema'] == 'zal/observation-game-result/2' and
                             c['report']['resource_policy'] == policy.wire() for c in children))
        rows.append(row('B713-wide-refund-' + name, dict(accepted=True, result=expected, steps=True, profile=True, receipts=True), observe))
    change = workspace.review_change(snapshots['base-D'], snapshots['candidate-D'],
                                     snapshots['candidate-D'], snapshots['candidate-N'])
    host, grant, approval = stage_fixture(workspace, change)
    rows.append(row('B713-wide-review', dict(cards=['holds', 'holds'], stage=STAGED),
        lambda: dict(cards=[workspace.cards(snapshots['candidate-D'], expanded=(e,) * len(workspace.CARDS), change=change).wire()['result']['result']
                            for e in (False, True)], stage=stage_brief(change, grant, approval, host))))

    case = snapshots['candidate-D'].wire()['adapter']['cases'][0]
    model = behavior.parse(case['model'], parser_policy=parser_policy(policy))
    profile_data = copy.deepcopy(case['profile'])
    profile_data.update(response_bound=policy.max_response, max_cost=policy.max_cost)
    profile_data['costs'][0]['units'] = policy.max_cost
    profile_data['states'][0]['observation'] = 'x' * (LEGACY.max_label_chars + 1)
    profile = game.parse_profile(profile_data, model)
    def monitored():
        report = game.check_with_policy(model, profile, policy=policy)
        game.verify(model, profile, report)
        return dict(status=report['status'], replay=True)
    rows.append(row('B713-wide-monitors-and-label', dict(status='CHECKED', replay=True), monitored))
    def rejects(call):
        try:
            call()
        except ValueError:
            return dict(refused=True)
        return dict(refused=False)
    # No hidden version-1 budget can fill a missing version-2 policy.
    incomplete = copy.deepcopy(case['profile']); del incomplete['resource_policy']
    rows.append(row('B713-missing-profile-policy', dict(refused=True),
                    lambda: rejects(lambda: game.parse_profile(incomplete, model))))
    small_report = game.check_with_policy(model, game.parse_profile(case['profile'], model), policy=policy)
    small_arena = arena_parse(small_report['packet']['game'], policy=policy)
    rows.append(row('B713-missing-search-budget', dict(refused=True), lambda: rejects(lambda: solve(small_arena))))
    rows.append(row('B713-missing-checker-policy', dict(refused=True),
                    lambda: rejects(lambda: certificate_check(small_report['packet'], small_arena))))
    rows.append(row('B713-checker-exhaustion', dict(refused=True),
                    lambda: rejects(lambda: certificate_check(small_report['packet'], small_arena, policy=replace(policy, max_work=0)))))
    rows.append(row('B713-policy-receipt-binding', dict(refused=True),
                    lambda: rejects(lambda: game.verify(model, game.parse_profile(case['profile'], model),
                        {**small_report, 'resource_policy': replace(policy, checker_seconds=0).wire()}))))
    rows.append(row('B713-legacy-source-budget', dict(refused=True), lambda: rejects(lambda: app_effects.parse(padded))))
    old_profile = copy.deepcopy(case['profile']); old_profile['schema'] = game.SCHEMA; del old_profile['resource_policy']
    rows.append(row('B713-legacy-search-budget', dict(refused=True),
                    lambda: rejects(lambda: game.check(model, game.parse_profile(old_profile, model), **policy.search_limits()))))
    def native_budget():
        adapter = copy.deepcopy(snapshots['candidate-D'].wire()['adapter'])
        files = adapter['provenance']
        files['project.zeno'] = files['project.zeno'].replace(f'budget steps {policy.component_steps};',
                                                          f'budget steps {policy.component_steps + 1};')
        mapping = json.loads(files['zal-source-map.json']); mapping['project_sha256'] = r.digest(files['project.zeno'].encode())
        files['zal-source-map.json'] = json.dumps(mapping, indent=2) + '\n'
        with patch.object(app_effects, 'lower', side_effect=AssertionError('producer disabled')):
            value = recovery.validate(adapter['source'], adapter['binding'], r.Record.of(adapter['question']), r.Record.of(adapter)).wire()
        return dict(accepted=value['accepted'], obligation=value['obligation'])
    rows.append(row('B713-independent-native-budget', dict(accepted=False, obligation='adapter.emission'), native_budget))

    # Independently consume actual certificates above both old graph ceilings.
    def large_states():
        n = policy.max_states
        arena = arena_parse(dict(schema='zeno-fcis/arena/2', observation='partial', roots=[0],
            objective=dict(kind='safety', states=[]), nodes=[dict(owner=1, observation=str(i),
            edges=[['next', min(i + 1, n - 1)]]) for i in range(n)]), policy=policy)
        packet = solve(arena, Budget(policy.max_states, policy.max_edges, policy.max_work, policy.solver_seconds))
        verdict = certificate_check(packet, arena, policy=policy)
        return dict(states=verdict['states'], losing=verdict['losing_concrete_roots'])
    rows.append(row('B713-wide-independent-states', dict(states=policy.max_states, losing=[]), large_states))
    def large_edges():
        arena = arena_parse(dict(schema='zeno-fcis/arena/2', observation='perfect', roots=[0],
            objective=dict(kind='safety', states=[]), nodes=[dict(owner=1, observation='x' * 8193,
            edges=[[str(i), 0] for i in range(policy.max_edges)])]), policy=policy)
        packet = solve(arena, Budget(policy.max_states, policy.max_edges, policy.max_work, policy.solver_seconds))
        verdict = certificate_check(packet, arena, policy=policy)
        return dict(edges=len(packet['game']['nodes'][0]['edges']), losing=verdict['losing_concrete_roots'])
    rows.append(row('B713-wide-independent-edges', dict(edges=policy.max_edges, losing=[]), large_edges))
    # Raising an input allowance must still preserve explicit work exhaustion.
    zero = replace(policy, max_work=0)
    zero_profile = copy.deepcopy(case['profile']); zero_profile['resource_policy'] = zero.wire()
    report, accounting = recovery.measured_check(model, game.parse_profile(zero_profile, model), limits=zero.search_limits(), seconds=zero.solver_seconds)
    accounting['search_work'] = dict(compiler=exact, solver=exact)
    value = recovery.normalize_case(r.Record.of(snapshots['candidate-D'].wire()['adapter']),
        r.Record.of(snapshots['candidate-D'].wire()['validation']), 0, recovery.observations.encode(report),
        accounting=accounting, solver_seconds=zero.solver_seconds).wire()
    rows.append(row('B713-exact-budget-count', dict(result='unknown', attempt='budget', observed=hex(exact + exact)),
        lambda: dict(result=value['result'], attempt=value['attempt_status'], observed=hex(value['budget']['observed']))))
    for version, text in ((1, 'zal 1;\nmachine wide;\nstates a,b,c,d,e,f,g,h,i;\nevents hold;\ncontext none;\ninitial a;\nstep atomic; frame control_only;\ndefault reject disabled unchanged;\n'),
                          (2, 'zal 2;\nmachine wide;\nstates a,b,c,d,e,f,g,h,i;\nevents hold;\ncontext none;\ninitial a;\nstep atomic; frame control_and_variables;\ndefault reject disabled unchanged;\n')):
        parser = behavior.parse if version == 1 else behavior2.parse
        rows.append(row('B713-parser-states-' + str(version), dict(states=9),
                        lambda parser=parser, text=text: dict(states=len(parser(text, parser_policy=parser_policy(policy)).states))))
        # Event variants start at 120 and state variants at 150. Thirty-one
        # events create a real duplicate variant ID, within that namespace.
        wider = text.replace('events hold;', 'events ' + ','.join('e' + str(i) for i in range(31)) + ';')
        rows.append(row('B713-native-id-collision-' + str(version), dict(refused=True),
            lambda parser=parser, wider=wider: rejects(lambda: factory.lower(parser(wider, parser_policy=parser_policy(policy)),
                                                                            component_steps=policy.component_steps))))
    arena_path = out / 'small-arena.json'
    arena_path.write_bytes(r.encode(small_arena.wire()))
    rows.append(row('B713-explicit-arena-byte-policy', dict(missing=True, explicit=True),
        lambda: dict(missing=rejects(lambda: arena_load(arena_path, policy=policy))['refused'],
                     explicit=arena_load(arena_path, policy=policy, max_bytes=policy.max_artifact_bytes) == small_arena)))
    rows.append(row('B713-legacy-signature-compatibility', dict(exact=True),
        lambda: dict(exact={name: inspect.signature(game.check).parameters[name].default for name in
                            ('max_states', 'max_edges', 'max_work')} == LEGACY.search_limits() and
                           inspect.signature(game.check).parameters['seconds'].default == LEGACY.solver_seconds)))
    rows.append(row('B713-byte-format-bound', dict(at_limit=True, beyond=True),
        lambda: dict(at_limit=replace(policy, max_source_bytes=sys.maxsize - 1).max_source_bytes == sys.maxsize - 1,
                     beyond=rejects(lambda: replace(policy, max_source_bytes=sys.maxsize))['refused'])))
    def configuration():
        change = workspace.review_change(legacy_snapshots['candidate-D'], snapshots['candidate-D'],
                                          snapshots['candidate-D'], snapshots['candidate-N']).wire()
        return dict(configuration='configuration' in change['consequences']['classes'],
                    old=change['consequences']['old_claim']['result']['result'],
                    new=change['consequences']['new_claim']['result'])
    rows.append(row('B713-policy-consequences', dict(configuration=True, old='holds', new='holds'), configuration))
    return rows


def run(snapshots, change, out, packet):
    rows = admission_cases(change, out) + decoding_cases(snapshots, change, out) + policy_cases(out, snapshots)
    (out / 'repair11-results.json').write_bytes(r.encode(rows))
    return rows
