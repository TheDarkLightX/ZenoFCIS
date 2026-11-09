"""Build review 10 controls; caller holds the shared lane. Earlier controls stay exact.

Generated receipts supply partners; each expectation is declared before its query.
Both observation modes traverse parent, raw, saved and both card layouts.
"""
import copy
import json
import sys
from dataclasses import replace
from pathlib import Path

from finite_resources import LEGACY
import behavior
import observations
import refund_recovery as recovery
import review_workspace as workspace
import results as r
from check_review_repairs4 import row
from check_review_repairs8 import BUDGET, INVALID, brief
from check_review_repairs15 import generated, rehash, routes, expected
from test_refund_recovery import inputs

# Test inputs, not product caps: positive charge/edge inputs, source-derived parser states and a positive
# microsecond solver/checker window (measured partners must actually exhaust it).
NONZERO_COUNT = 1
NONZERO_SECONDS = 0.000001


def observe(adapter, validation, children, positive, out, label):
    value = routes(adapter, validation, children, positive)
    # Retain the unabridged usages as well as checking stable exhaustion results.
    (out / (label + '-views.json')).write_bytes(r.encode(value))
    for budget in value['budgets']:
        if budget is not None and budget['limit'] != 'solver_seconds' and budget['limit'] != 'checker_seconds':
            exhausted = (budget['observed'] >= budget['allowance'] if budget['limit'] == 'max_states'
                         else budget['observed'] > budget['allowance'])
            budget['observed'] = 'exhausted' if exhausted else 'short'
    return value


def mode_cases(out, mode):
    rows = []
    source, binding = inputs()
    q = recovery.question(receiver='D', observation=mode)
    good, valid, children = generated(source, binding, q, LEGACY, out, 'ordinary-' + mode)
    positive = workspace.snapshot(good, valid, children)

    def add(label, adapter, validation, submitted, wanted):
        name = 'B10-' + mode + '-' + label
        rows.append(row(name, wanted, lambda: observe(adapter, validation, submitted, positive, out, name)))

    stops = {}
    for label, field, allowance in (('work', 'max_work', NONZERO_COUNT),
                                    ('state', 'max_states', len(behavior.parse(good.wire()['cases'][0]['model']).states)),
                                    ('edge', 'max_edges', NONZERO_COUNT),
                                    ('time', 'solver_seconds', NONZERO_SECONDS),
                                    ('checker', 'checker_seconds', NONZERO_SECONDS)):
        policy = replace(LEGACY, **{field: allowance})
        adapter, validation, stopped = generated(source, binding, q, policy, out, label + '-' + mode)
        stops[label] = (adapter, validation, stopped, policy)
        budget = dict(limit=field, allowance=allowance, observed='exhausted', complete=False, coverage=True)
        add(label + '-nonzero-partner', adapter, validation, stopped, expected(BUDGET, budget))
        # A non-exhausted own-policy record isolates each strict/non-strict boundary.
        edited = copy.deepcopy(stopped)
        for child in edited:
            if label == 'checker':
                continue
            elif field == 'max_work':
                child['accounting']['search_work'] = dict(compiler=0, solver=allowance)
            else:
                child['accounting']['observed'][field] = 0 if field in ('max_states', 'solver_seconds') else allowance
        if label != 'checker':
            add(label + '-not-exhausted', adapter, validation, edited, expected(INVALID))

    # Separate solver-work raising rule: compiler and solver share the allowance,
    # and the receipt's own combined work must also exceed that allowance.
    allowance = children[0]['report']['compilation']['work'] + NONZERO_COUNT
    policy = replace(LEGACY, max_work=allowance)
    adapter, validation, stopped = generated(source, binding, q, policy, out, 'solver-work-' + mode)
    budget = dict(limit='max_work', allowance=allowance, observed='exhausted', complete=False, coverage=True)
    add('solver-work-nonzero-partner', adapter, validation, stopped, expected(BUDGET, budget))
    submitted = rehash(stopped, lambda report: report.update(work=allowance))
    add('solver-work-receipt-not-exhausted', adapter, validation, submitted, expected(INVALID))
    submitted = copy.deepcopy(stopped)
    for child in submitted:
        child['accounting']['search_work'] = dict(compiler=allowance, solver=0)
    add('solver-work-accounting-not-exhausted', adapter, validation, submitted, expected(INVALID))

    def current_header(stopped):
        profiles = iter(c['report']['profile_revision'] for c in children)
        def edit(report):
            report.update(resource_policy=LEGACY.wire(), limits=LEGACY.search_limits(), profile_revision=next(profiles))
        return rehash(stopped, edit)

    # The review's exact two reproductions, each per mode and on both routes.
    for label, field in (('zero-work-relabelled', 'max_work'), ('zero-time-relabelled', 'solver_seconds')):
        policy = replace(LEGACY, **{field: 0})
        _, _, stopped = generated(source, binding, q, policy, out, label + '-' + mode)
        submitted = current_header(stopped)
        for child in submitted:
            child['solver_seconds'] = LEGACY.solver_seconds
        add(label, good, valid, submitted, expected(INVALID))
    # Also use genuine nonzero narrow partners for the same re-labelling cause.
    for label in ('work', 'state', 'edge', 'time'):
        adapter, validation, stopped, policy = stops[label]
        submitted = current_header(stopped)
        for child in submitted:
            child['solver_seconds'] = LEGACY.solver_seconds
        add(label + '-nonzero-relabelled', good, valid, submitted, expected(INVALID))

    # B10-2: the review's three field-rule negatives and genuine own-policy partners.
    adapter, validation, stopped, _ = stops['checker']
    for label, extra in (('checker-plus-work', dict(work=0)), ('checker-plus-packet', dict(packet={}))):
        submitted = rehash(stopped, lambda report, extra=extra: report.update(extra))
        add(label, adapter, validation, submitted, expected(INVALID))
    adapter, validation, stopped, _ = stops['work']
    submitted = rehash(stopped, lambda report: report.update(
        checker_budget=copy.deepcopy(stops['checker'][2][0]['report']['checker_budget'])))
    add('work-plus-checker-budget', adapter, validation, submitted, expected(INVALID))

    # B10-3: absence is a missing obligation, not a process/checker failure.
    adapter, validation, stopped, _ = stops['time']
    child = stopped[0]
    def raw_missing():
        value = recovery.normalize_case(adapter, validation, 0, child['legacy_receipt'].encode('ascii'),
            accounting=child['accounting'], solver_seconds=None).wire()
        return dict(**brief(value), budget=value['budget'])
    missing = dict(result='unknown', attempt_status='missing obligation', reason='search incomplete',
                   obligation='results.budget_record', budget=None)
    rows.append(row('B10-' + mode + '-raw-time-missing-allowance', missing, raw_missing))
    def raw_no_accounting():
        value = recovery.normalize_case(adapter, validation, 0, child['legacy_receipt'].encode('ascii'),
            solver_seconds=child['solver_seconds']).wire()
        return dict(**brief(value), budget=value['budget'])
    rows.append(row('B10-' + mode + '-raw-time-missing-accounting', missing, raw_no_accounting))
    return rows


def run(out):
    out.mkdir(parents=True, exist_ok=False)
    rows = mode_cases(out, 'partial') + mode_cases(out, 'perfect')
    (out / 'repair17-results.json').write_bytes(r.encode(rows))
    return rows


if __name__ == '__main__':
    rows = run(Path(sys.argv[1]))
    print(json.dumps(dict(controls=len(rows), matched=sum(x['matched'] for x in rows),
                         failures=[x for x in rows if not x['matched']]), indent=2))
    raise SystemExit(0 if all(x['matched'] for x in rows) else 1)
