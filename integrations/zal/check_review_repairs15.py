"""Build review 9 regressions. Caller holds a lane; no historical check changes.

Each defect case reuses genuine generated receipts, rehashed where a field is
edited, and is paired with a valid partner that must still be accepted with its
original classification. Both observation routes are exercised.
"""
import copy
import json
import sys
from dataclasses import replace
from pathlib import Path

from finite_resources import LEGACY, parser_policy
import behavior
import observation_game as game
import observations
import refund_recovery as recovery
import review_workspace as workspace
import results as r
from check_review_repairs4 import row
from check_review_repairs8 import BUDGET, INVALID, brief
from check_review_repairs11 import refusal
from check_review_sweeps import stage_fixture
from test_refund_recovery import inputs

# Arbitrary distinct well-formed digest used by the review's stale-subject probes.
FOREIGN_DIGEST = '0' * 64


def rehash(children, edit):
    """Edit decoded reports and regenerate their exact retained bytes and digests."""
    edited = copy.deepcopy(children)
    for child in edited:
        edit(child['report'])
        raw = observations.encode(child['report'])
        child['legacy_receipt'] = raw.decode('ascii'); child['legacy_sha256'] = r.digest(raw)
    return edited


def outcome(value):
    # Settled results name no failing obligation; an unknown names its first open one.
    return brief(value) if value['result'] == 'unknown' else dict(
        result=value['result'], attempt_status=value['attempt_status'], reason=value['reason'])


def budget_brief(value):
    budget = value.get('budget')
    if budget is None:
        return None
    seconds = budget['unit'] == 'seconds'
    return dict(limit=budget['limit_name'], allowance=budget['allowance'],
                observed=('exhausted' if budget['observed'] >= budget['allowance'] else 'short') if seconds
                else budget['observed'], complete=budget['complete'], coverage=bool(budget['incomplete_coverage']))


def routes(adapter, validation, children, positive=None):
    """Parent closure, raw single-case normalization, saved snapshot and both card layouts."""
    first = children[0]
    parent = recovery.close_parent(adapter, validation, children)
    single = recovery.normalize_case(adapter, validation, 0, first['legacy_receipt'].encode('ascii'),
        accounting=first.get('accounting'), solver_seconds=first.get('solver_seconds'))
    saved = workspace.snapshot(adapter, validation, children)
    checked, failure = workspace.checked_snapshot(saved)
    snapshot = failure.wire() if failure is not None else checked['answer']
    cards = [workspace.cards(saved, expanded=(flag,) * len(workspace.CARDS)).wire() for flag in (False, True)]
    values = [parent.wire(), single.wire(), snapshot, *[card['result'] for card in cards]]
    shown = values[0]['attempt_status'] or values[0]['result']
    observed = dict(results=[outcome(v) for v in values], budgets=[budget_brief(v) for v in values],
        current=workspace.current(saved), rendered=all(card['text'] and shown in card['text'] for card in cards),
        receipts=parent.wire()['legacy_receipts'] == [dict(sha256=c['legacy_sha256'],
            bytes=len(c['legacy_receipt'].encode('ascii'))) for c in children] and
            single.wire()['legacy_receipts'] == parent.wire()['legacy_receipts'][:1])
    if positive is not None:
        change = workspace.review_change(positive, saved, positive)
        host, grant, approval = stage_fixture(workspace, change)
        stage = workspace.stage(change, grant, approval, host).wire()
        observed['stage'] = {key: stage[key] for key in ('status', 'obligation')}
    return observed


def expected(outcome, budget=None, *, current=False, stage=True):
    value = dict(results=[outcome] * 5, budgets=[budget] * 5, current=current, rendered=True, receipts=True)
    if stage:
        value['stage'] = refusal('evidence')
    return value


def generated(source, binding, q, policy, out, label):
    adapter = recovery.produce(source, binding, q, resource_policy=policy)
    validation = recovery.validate(source, binding, q, adapter)
    children = recovery.check_children(adapter, out / label, limits=policy.search_limits(), seconds=policy.solver_seconds)
    return adapter, validation, children


def mode_cases(out, mode):
    rows = []
    source, binding = inputs()
    q = recovery.question(receiver='D', observation=mode)
    good, valid, children = generated(source, binding, q, LEGACY, out, 'ordinary-' + mode)
    positive = workspace.snapshot(good, valid, children)
    current_profile = children[0]['report']['profile_revision']
    holds = dict(result='holds', attempt_status=None, reason=None)
    rows.append(row('B91-' + mode + '-ordinary-positive', expected(holds, current=True, stage=False),
                    lambda: routes(good, valid, children)))
    # A genuine zero-checker-seconds invocation under its own policy.
    zero = replace(LEGACY, checker_seconds=0)
    other, other_valid, foreign = generated(source, binding, q, zero, out, 'zero-checker-' + mode)
    checker_stop = dict(limit='checker_seconds', allowance=0, observed='exhausted', complete=False, coverage=True)
    rows.append(row('B91-' + mode + '-zero-checker-partner', expected(BUDGET, checker_stop),
                    lambda: routes(other, other_valid, foreign, positive)))
    for label, edit in (('foreign-policy', lambda report: None),
                        ('foreign-policy-stale-model', lambda report: report.update(model_revision=FOREIGN_DIGEST)),
                        ('foreign-policy-stale-profile', lambda report: report.update(profile_revision=FOREIGN_DIGEST))):
        submitted = rehash(foreign, edit)
        rows.append(row('B91-' + mode + '-' + label, expected(INVALID),
                        lambda submitted=submitted: routes(good, valid, submitted, positive)))
    # The review's isolated stale subjects keep the matching zero-checker policy.
    # Its probe re-read the receipts without accounting; replay stays open.
    reread = [dict(schema='zal/refund-invocation/2', amount=c['amount'], report=c['report'], replayed=False,
                   solver_seconds=zero.solver_seconds, legacy_receipt=c['legacy_receipt'],
                   legacy_sha256=c['legacy_sha256']) for c in foreign]
    rows.append(row('B91-' + mode + '-reread-zero-checker-partner', expected(BUDGET, checker_stop),
                    lambda: routes(other, other_valid, reread, positive)))
    for field in ('model_revision', 'profile_revision'):
        submitted = rehash(reread, lambda report, field=field: report.update({field: FOREIGN_DIGEST}))
        rows.append(row('B91-' + mode + '-stale-' + field, expected(INVALID),
                        lambda submitted=submitted: routes(other, other_valid, submitted, positive)))
    # Smaller reported search work inside the current policy and subject.
    work_zero = replace(LEGACY, max_work=0)
    work_adapter, work_valid, work_children = generated(source, binding, q, work_zero, out, 'zero-work-' + mode)
    work_stop = dict(limit='max_work', allowance=0, observed=1, complete=False, coverage=True)
    rows.append(row('B91-' + mode + '-zero-work-partner', expected(BUDGET, work_stop),
                    lambda: routes(work_adapter, work_valid, work_children, positive)))
    def current_header(report):
        report.update(resource_policy=LEGACY.wire(), profile_revision=current_profile)
    smaller = rehash(work_children, current_header)
    rows.append(row('B91-' + mode + '-smaller-limits', expected(INVALID),
                    lambda: routes(good, valid, smaller, positive)))
    # The same cause for the solver deadline carried in invocation metadata.
    solver_zero = replace(LEGACY, solver_seconds=0)
    solver_adapter, solver_valid, solver_children = generated(source, binding, q, solver_zero, out, 'zero-solver-' + mode)
    solver_stop = dict(limit='solver_seconds', allowance=0, observed='exhausted', complete=False, coverage=True)
    rows.append(row('B91-' + mode + '-zero-solver-partner', expected(BUDGET, solver_stop),
                    lambda: routes(solver_adapter, solver_valid, solver_children, positive)))
    shorter = rehash(solver_children, current_header)
    rows.append(row('B91-' + mode + '-smaller-solver-allowance', expected(INVALID),
                    lambda: routes(good, valid, shorter, positive)))
    # A genuine version-1 zero-work stop is not evidence for a version-2 request.
    legacy_adapter = recovery.produce(source, binding, q)
    legacy_children = recovery.check_children(legacy_adapter, out / ('legacy-zero-work-' + mode),
        limits={**recovery.LEGACY_LIMITS.wire(), 'max_work': 0}, seconds=recovery.SOLVER_SECONDS)
    # Its own version-1 route keeps the registered budget classification.
    rows.append(row('B91-' + mode + '-legacy-zero-work-partner', expected(BUDGET, work_stop, stage=False),
        lambda: routes(legacy_adapter, recovery.validate(source, binding, q, legacy_adapter), legacy_children)))
    rows.append(row('B91-' + mode + '-legacy-receipt-for-modern-case', expected(INVALID),
                    lambda: routes(good, valid, legacy_children, positive)))
    return rows


def exact_count_cases(out):
    """Review 7's exact-count control used a receipt generated under another profile.

    The superseding observation repeats that exact construction; the partner keeps
    its purpose with the matching zero-work case of the same wide caller policy.
    """
    exact = 10**309
    policy = replace(LEGACY, max_states=LEGACY.max_states + 1, max_edges=LEGACY.max_edges + 1,
        max_work=LEGACY.max_work + 1, solver_seconds=LEGACY.solver_seconds + 1,
        checker_seconds=LEGACY.checker_seconds + 1, max_response=LEGACY.max_response + 1,
        max_cost=LEGACY.max_cost + 1, max_label_chars=10000,
        max_source_bytes=LEGACY.max_source_bytes * 2, max_artifact_bytes=LEGACY.max_artifact_bytes + 1,
        component_steps=LEGACY.component_steps + 1)
    source, binding = inputs()
    padded = source.rstrip() + '\n#'
    padded += 'x' * (LEGACY.max_source_bytes + 1 - len(padded))
    q = recovery.question(receiver='D', actions=('stop', 'retry'))
    adapter = recovery.produce(padded, binding, q, resource_policy=policy)
    validation = recovery.validate(padded, binding, q, adapter)
    zero = replace(policy, max_work=0)
    def measured(case):
        model = behavior.parse(case['model'], parser_policy=parser_policy(policy))
        report, accounting = recovery.measured_check(model, game.parse_profile(case['profile'], model),
            limits=zero.search_limits(), seconds=zero.solver_seconds)
        accounting['search_work'] = dict(compiler=exact, solver=exact)
        return report, accounting
    case = copy.deepcopy(adapter.wire()['cases'][0]); case['profile']['resource_policy'] = zero.wire()
    foreign, accounting = measured(case)
    def superseding():
        value = recovery.normalize_case(adapter, validation, 0, observations.encode(foreign),
            accounting=accounting, solver_seconds=zero.solver_seconds).wire()
        return dict(**brief(value), budget=value['budget'])
    rows = [row('B91-supersedes-B713-exact-budget-count', dict(**INVALID, budget=None), superseding)]
    zero_adapter = recovery.produce(padded, binding, q, resource_policy=zero)
    zero_validation = recovery.validate(padded, binding, q, zero_adapter)
    matching, matching_accounting = measured(zero_adapter.wire()['cases'][0])
    def partner():
        value = recovery.normalize_case(zero_adapter, zero_validation, 0, observations.encode(matching),
            accounting=matching_accounting, solver_seconds=zero.solver_seconds).wire()
        return dict(result=value['result'], attempt=value['attempt_status'], observed=hex(value['budget']['observed']))
    rows.append(row('B91-exact-budget-count-partner',
                    dict(result='unknown', attempt='budget', observed=hex(exact + exact)), partner))
    return rows


# The single registered round-11 expectation that encoded B9-1, and its pair.
SUPERSESSION = 'round 15 expectation supersession'
SUPERSEDED = 'B713-exact-budget-count'
SUPERSEDING = ('B91-supersedes-B713-exact-budget-count', 'B91-exact-budget-count-partner')


def supersession_gate(manifest, repairs11, repairs15):
    """Admit exactly one round-11 mismatch, only through both matched superseding rows.

    The registered row and its generator stay unchanged; its failing observation is
    reported. Any other mismatch, or a missing or mismatched superseding row, fails.
    """
    entries = [entry for section in manifest['appended_sections'] if section['finding'] == SUPERSESSION
               for entry in section['superseded']]
    registered = {row['id']: row['expected'] for section in manifest['appended_sections']
                  if section['finding'] == 'round 11 review 7 repairs' for row in section['controls']}
    old = {row['id']: row for row in repairs11}
    new = {row['id']: row for row in repairs15}
    passed = (len(entries) == 1 and entries[0]['id'] == SUPERSEDED and
              entries[0]['superseding_controls'] == list(SUPERSEDING) and SUPERSEDED in registered and
              r.encode(entries[0]['original_expected']) == r.encode(registered[SUPERSEDED]) and
              SUPERSEDED in old and r.encode(old[SUPERSEDED]['expected']) == r.encode(registered[SUPERSEDED]) and
              {row['id'] for row in repairs11 if not row['matched']} == {SUPERSEDED} and
              all(name in new and new[name]['matched'] for name in SUPERSEDING))
    return passed


def supersession_controls(manifest, repairs11, repairs15):
    """The gate and its negative controls: each altered input must fail the gate."""
    mark = lambda rows, name: [dict(row, matched=False) if row['id'] == name else row for row in rows]
    other = next(row['id'] for row in repairs11 if row['id'] != SUPERSEDED)
    negatives = dict(
        partner_dropped=supersession_gate(manifest, repairs11, [x for x in repairs15 if x['id'] != SUPERSEDING[1]]),
        superseding_dropped=supersession_gate(manifest, repairs11, [x for x in repairs15 if x['id'] != SUPERSEDING[0]]),
        partner_mismatched=supersession_gate(manifest, repairs11, mark(repairs15, SUPERSEDING[1])),
        superseding_mismatched=supersession_gate(manifest, repairs11, mark(repairs15, SUPERSEDING[0])),
        second_round11_mismatch=supersession_gate(manifest, mark(repairs11, other), repairs15))
    passed = supersession_gate(manifest, repairs11, repairs15)
    return dict(gate=passed and not any(negatives.values()), negatives=negatives,
                superseded=[SUPERSEDED] if passed else [])


def run(out):
    out.mkdir(parents=True, exist_ok=False)
    rows = mode_cases(out, 'partial') + mode_cases(out, 'perfect') + exact_count_cases(out)
    (out / 'repair15-results.json').write_bytes(r.encode(rows))
    return rows


if __name__ == '__main__':
    rows = run(Path(sys.argv[1]))
    print(json.dumps(dict(controls=len(rows), matched=sum(x['matched'] for x in rows),
                         failures=[x for x in rows if not x['matched']]), indent=2))
    raise SystemExit(0 if all(x['matched'] for x in rows) else 1)
