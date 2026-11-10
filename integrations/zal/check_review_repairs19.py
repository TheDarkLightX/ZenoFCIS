"""Solver-level build-review-11 controls; caller holds the shared heavy lane.

Expectations are declared independently of outcomes. Knowledge stops are isolated
from compilation by compiling under the registered full policy before calling solve.
"""
import copy
import json
import sys
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

from finite_resources import LEGACY
import behavior
import observation_game as game
import refund_recovery as recovery
import results as r
from check_review_repairs4 import row
from check_review_repairs15 import generated
from test_refund_recovery import inputs

# Outside definition: review 11's four arithmetic allowances; test inputs only.
REVIEW_ALLOWANCES = (0.001, 0.05, 30, 30.5)
# Review 11 measured 20,000 clock starts per allowance. This is arithmetic
# coverage, not a product cap. The start scale covers the reported rounding gap.
CLOCK_STARTS = range(20000)


def definitions():
    controls = []
    for kind in ('state', 'edge'):
        for shape, attempt in (('exhausted', 'budget'), ('not-exhausted', 'invalid or stale evidence'),
                               ('without-work', 'invalid or stale evidence')):
            controls.append(dict(id='B11-knowledge-' + kind + '-' + shape,
                                 expected=dict(attempt=attempt, limit='max_' + ('states' if kind == 'state' else 'edges')
                                               if attempt == 'budget' else None)))
    controls += [dict(id='B11-clock-' + str(seconds), expected=dict(exact=True, stop='solver time bound'))
                 for seconds in REVIEW_ALLOWANCES]
    return controls


def run(out):
    out.mkdir(parents=True, exist_ok=False)
    wanted = {entry['id']: entry['expected'] for entry in definitions()}
    source, binding = inputs()
    a, _, _ = generated(source, binding, recovery.question(receiver='D'), LEGACY, out, 'ordinary')
    base_case = a.wire()['cases'][0]
    model = behavior.parse(base_case['model'])
    full_profile = game.parse_profile(base_case['profile'], model)
    compiled = game.compile_game(model, full_profile, **LEGACY.search_limits())
    rows = []
    records = []
    for kind in ('state', 'edge'):
        limit = 'max_states' if kind == 'state' else 'max_edges'
        # Structural test values: parser's declared state count; one edge, the
        # smallest positive edge allowance that construction can exceed.
        allowance = len(model.states) if kind == 'state' else 1
        policy = replace(LEGACY, **{limit: allowance})
        case = copy.deepcopy(base_case)
        case['profile']['resource_policy'] = policy.wire()
        profile = game.parse_profile(case['profile'], model)
        budget = game.Budget(policy.max_states, policy.max_edges, policy.max_work, policy.solver_seconds)
        observed = dict(max_states=0, max_edges=0, solver_seconds=0)
        def trace(frame, event, arg):
            if frame.f_code.co_filename == game.solve.__code__.co_filename and frame.f_code.co_name == 'construct':
                observed['max_states'] = max(observed['max_states'], len(frame.f_locals.get('nodes', [])))
                observed['max_edges'] = max(observed['max_edges'], frame.f_locals.get('edge_count', 0))
            return trace
        assert sys.gettrace() is None
        try:
            sys.settrace(trace)
            packet = game.solve(compiled['arena'], budget)
        finally:
            sys.settrace(None)
        stop = 'knowledge ' + kind + ' bound'
        assert packet['stop'] == stop and 'work' in packet
        report = dict(game._header(model, profile, policy.search_limits()), **packet)
        accounting = dict(search_work=dict(compiler=0, solver=budget.work), observed=observed)
        records.append(dict(kind=kind, case=case, report=report, accounting=accounting,
                            scope='Solver-level: compilation deliberately uses the full policy; no full-pipeline reach claim'))
        for shape in ('exhausted', 'not-exhausted', 'without-work'):
            submitted = copy.deepcopy(report); usage = copy.deepcopy(accounting)
            if shape == 'not-exhausted': usage['observed'][limit] = allowance - 1 if kind == 'state' else allowance
            if shape == 'without-work': submitted.pop('work')
            def query():
                failure = recovery.replay_case(case, submitted, accounting=usage, solver_seconds=policy.solver_seconds)
                return dict(attempt=failure.attempt, limit=failure.budget['limit_name'] if failure.budget else None)
            name = 'B11-knowledge-' + kind + '-' + shape
            rows.append(row(name, wanted[name], query))
    for seconds in REVIEW_ALLOWANCES:
        def arithmetic(seconds=seconds):
            policy = replace(LEGACY, solver_seconds=seconds)
            case = copy.deepcopy(base_case); case['profile']['resource_policy'] = policy.wire()
            profile = game.parse_profile(case['profile'], model)
            # Real measured_check trace and real solve/charge at an unchanged
            # clock reading exactly equal to Budget.end, for every start.
            for start in CLOCK_STARTS:
                clock = [float(start)]
                def checked(model, profile, *, policy):
                    budget = game.Budget(policy.max_states, policy.max_edges, policy.max_work, seconds)
                    clock[0] = budget.end
                    return game.solve(compiled['arena'], budget)
                with patch.object(game, 'check_with_policy', checked), patch.object(recovery.time, 'monotonic', lambda: clock[0]):
                    report, usage = recovery.measured_check(model, profile, limits=policy.search_limits(), seconds=seconds)
                if report.get('stop') != 'solver time bound' or usage['observed']['solver_seconds'] != seconds:
                    return dict(exact=False, stop=report.get('stop'))
            return dict(exact=True, stop='solver time bound')
        name = 'B11-clock-' + str(seconds)
        rows.append(row(name, wanted[name], arithmetic))
    (out/'solver-records.json').write_bytes(r.encode(records))
    (out/'repair19-results.json').write_bytes(r.encode(rows))
    return rows


if __name__ == '__main__':
    rows = run(Path(sys.argv[1]))
    print(json.dumps(dict(controls=len(rows), matched=sum(x['matched'] for x in rows),
                         failures=[x for x in rows if not x['matched']]), indent=2))
    raise SystemExit(0 if all(x['matched'] for x in rows) else 1)
