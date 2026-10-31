"""Run the real ZAL/host enumerator and publish a compact source-bound report."""
from __future__ import annotations
from collections import Counter
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from evaluation import run_evaluation as ev
from core import engine
from core.strict import canonical, loads
import zal_adapter


def build_goal(family, goal, results, qualification):
    cases = [c for c in results['results'] if c['case_id'].startswith(family + '/')]
    steps = sorted({tuple(run['steps']) for case in cases for run in case['runs'] if not run['negative_control']})
    fields = sorted({key for case in cases for run in case['runs'] if not run['negative_control'] for key in run.get('costs', {})})
    candidates = [{'id': '>'.join(step), 'steps': list(step),
                   'qualified_in_host_domain': '>'.join(step) in qualification['qualified_candidate_ids']} for step in steps]
    encoded_cases = []
    for case in cases:
        runs = []
        for run in case['runs']:
            if run['negative_control']:
                continue
            encoded = {'candidate': steps.index(tuple(run['steps'])), 'status': run['status']}
            if 'costs' in run:
                # Graph sparsity is normalized by the evaluator against known Meter dimensions.
                if set(run['costs']) != set(fields):
                    raise ValueError('cost schema mismatch; do not guess missing dimensions')
                encoded['cost_vector'] = [run['costs'][field] for field in fields]
            runs.append(encoded)
        encoded_cases.append({'case_id': case['case_id'], 'shape': case['shape'], 'runs': runs,
                              'pareto_candidates': [steps.index(tuple(step)) for step in case['componentwise_pareto']],
                              'input_sha256': case['input_sha256']})
    return {'case_count': len(cases), 'baseline_coverage': results['baseline_coverage'][family],
            'status_counts': dict(Counter(r['status'] for c in cases for r in c['runs'] if not r['negative_control'])),
            'control_status_counts': dict(Counter(r['status'] for c in cases for r in c['runs'] if r['negative_control'])),
            'known_composition_only': True, 'candidates': candidates, 'cost_fields': fields, 'cases': encoded_cases,
            'finite_domain': qualification['contract']['domain'],
            'finite_outcome_counts': dict(Counter(c['outcome'] for c in qualification['candidates'])),
            'qualified_candidate_ids': qualification['qualified_candidate_ids'],
            'selected_candidate_id': qualification['selected_candidate_id'],
            'selection_scope': qualification['selection_scope']}


def main():
    directory = Path(__file__).parent
    results = json.loads((directory / 'RESULTS.json').read_text())
    for relative, expected in results['source_identities'].items():
        if ev.digest(ROOT / relative) != expected:
            raise ValueError('evaluation sources differ from RESULTS.json; rerun exact frozen experiment')
    identity = engine.source_identity()
    examples = {example['id']: example for example in zal_adapter.examples()}
    qualifications = {}
    receipts = {}
    for goal in ('batch-lower-bounds', 'graph-reachability'):
        request = {'example_id': goal, 'zal_source': examples[goal]['zal_source'], 'max_candidates': 32, 'candidate_id': None}
        result = engine.run_request(request)
        if not result['counts']['search_complete']:
            raise ValueError('enumeration was truncated')
        receipt = engine.receipt(request, result)
        replayed = engine.replay(receipt)
        qualifications[goal] = result
        receipts[goal] = {'receipt': receipt, 'replay': replayed}
    if identity != engine.source_identity():
        raise ValueError('checker source changed')
    for goal, data in receipts.items():
        (directory / f'{goal}-finite-receipt.json').write_bytes(canonical(data['receipt']) + b'\n')
    (directory / 'QUALIFICATION.json').write_text(json.dumps({'source_identity': identity, 'goals': qualifications,
        'replay_results': {goal: data['replay'] for goal, data in receipts.items()}}, indent=2, sort_keys=True) + '\n')
    report = {'schema': 'zenofcis-workbench/workload-report/1', 'source_identity': identity,
              'evaluation_source_sha256': {str(p.relative_to(ROOT)): ev.digest(p) for p in [Path(__file__), directory/'run_evaluation.py', directory/'summarize_findings.py', directory/'PLAN.json']},
              'results_sha256': ev.digest(directory/'RESULTS.json'), 'plan_sha256': ev.PLAN_SHA256,
              'goals': {goal: build_goal(family, goal, results, qualifications[goal]) for family, goal in (
                  ('batch', 'batch-lower-bounds'), ('graph', 'graph-reachability'))},
              'scope': ['Known algorithms and compositions; no novelty claim.',
                        'Finite host qualification plus larger independent tests, not arbitrary-size proof.',
                        'No runtime measurements; selected logical counters are not cycles or complete instruction accounting.',
                        'Per-case Pareto includes applicable matching noncontrols; conditional ordered routes are NOT qualified for arbitrary queries.',
                        'Cost vectors align with cost_fields; candidate indices align with candidates.',
                        'Graph Meter omitted dimensions are zero only within its explicitly instrumented dimension schema.',
                        'All controls and witnesses retained in RESULTS.json; no outcome-dependent workload selection.']}
    encoded = canonical(report)
    if len(encoded) > 128 * 1024:
        raise ValueError(f'compact report too large: {len(encoded)}')
    if loads(encoded) != report:
        raise ValueError('strict report transport mismatch')
    (directory / 'workload_summary.json').write_bytes(encoded + b'\n')
    print(json.dumps({'report_bytes': len(encoded), 'qualified': {g: len(r['qualified_candidate_ids']) for g, r in qualifications.items()},
                      'finite_outcomes': {g: dict(Counter(c['outcome'] for c in r['candidates'])) for g, r in qualifications.items()}}))

if __name__ == '__main__':
    main()
