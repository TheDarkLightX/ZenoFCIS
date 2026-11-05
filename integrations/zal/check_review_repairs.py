"""Exact repair-round controls; run with the caller holding the heavy lane."""
import argparse
import copy
import json
import importlib.util
from unittest.mock import patch
from pathlib import Path
from itertools import product
import traceback

import ladder
import observations
import refund_recovery as recovery
import results as r
import review_workspace as workspace
from test_review_workspace import build_snapshots, retry_change, admission_fixture

DATE = '2026-11-05'


def outcome(answer):
    v = answer.wire()
    return {**{key: v[key] for key in ('result', 'attempt_status', 'reason')},
            'obligation': v['obligations'][0]['name'], 'detail': v['obligations'][0]['detail']}


def require(ok, detail):
    if not ok:
        raise AssertionError(detail)


def controls_br1(snapshots, change, out, packet):
    rows = []
    for name in ('candidate-D', 'safety-N'):
        original = snapshots[name]
        # All context fields are bound, including the seven registered fields and formula.
        for field in original.wire()['context']:
            s = original.wire()
            value = s['context'][field]
            if field == 'formula':
                s['context'][field] = (recovery.FORMULA if name == 'safety-N' else
                                      recovery.question(receiver='D', completion=False).wire()['formula'])
            elif isinstance(value, dict):
                s['context'][field]['mutated'] = True
            elif isinstance(value, list):
                s['context'][field].append('mutated')
            elif isinstance(value, int):
                s['context'][field] += 1
            else:
                s['context'][field] += ' mutated'
            forged = r.Record.of(s)
            display = workspace.cards(forged, expanded=(True, False, False, False)).wire()
            c = workspace.review_change(snapshots['candidate-N'], forged, snapshots['candidate-N']) if name == 'safety-N' else workspace.review_change(snapshots['base-D'], forged, original)
            host, grant, approval = admission_fixture(c)
            staged = workspace.stage(c, grant, approval, host).wire()
            actual = dict(current=workspace.current(forged), cards=outcome(r.Record.of(display['result'])),
                          stage={key: staged[key] for key in ('status','obligation')})
            expected = dict(current=False, cards=dict(result='unknown', attempt_status='invalid or stale evidence',
                reason='search incomplete', obligation='results.binding', detail='display context differs from the checked question'),
                stage=dict(status='refused', obligation='admission.evidence'))
            rows.append(dict(id='BR1-'+name+'-'+field, expected=expected, observed=actual))
        c = change if name == 'candidate-D' else workspace.review_change(snapshots['candidate-N'], original, snapshots['candidate-N'])
        host, grant, approval = admission_fixture(c)
        staged = workspace.stage(c, grant, approval, host).wire()
        display = workspace.cards(original, expanded=(False,)*len(workspace.CARDS)).wire()
        actual = dict(current=workspace.current(original), result=display['result']['result'],
                      stage={key: staged[key] for key in ('status','obligation')})
        rows.append(dict(id='BR1-'+name+'-unchanged', expected=dict(current=True, result='holds',
                         stage=dict(status='staged',obligation='admission.stage')), observed=actual))
    return rows


def controls_br2(snapshots, change, out, packet):
    a = r.Record.of(snapshots['candidate-D'].wire()['adapter'])
    v = a.wire(); q = r.Record.of(v['question'])
    path = packet/'reviews/build-review-1-probes/app_effects_plan_mutant.py'
    spec = importlib.util.spec_from_file_location('repair_shared_lower_mutant', path)
    mutant = importlib.util.module_from_spec(spec); spec.loader.exec_module(mutant)
    rows = []
    with patch.object(recovery, 'app_effects', mutant):
        bad = recovery.produce(v['source'], v['binding'], q)
        rejected = recovery.validate(v['source'], v['binding'], q, bad).wire()
    (out/'shared-lowering-adapter.json').write_bytes(bad.raw)
    rows.append(dict(id='BR2-shared-generator-destination', expected=dict(accepted=False,
        obligation='adapter.emission', attempt_status='candidate-rejected', reason='certificate rejected'),
        observed={k:rejected[k] for k in ('accepted','obligation','attempt_status','reason')}))
    with patch.object(recovery.app_effects, 'lower', side_effect=AssertionError('validator called lower')):
        accepted = recovery.validate(v['source'],v['binding'],q,a).wire()
    rows.append(dict(id='BR2-independent-positive',expected=dict(accepted=True,obligation='adapter.validate'),
                     observed={k:accepted[k] for k in ('accepted','obligation')}))
    for field in ('channel','destination','payload','key','order'):
        bad=v.copy(); bad=copy.deepcopy(v)
        plan=json.loads(bad['provenance']['zal-effect-plan.json'])
        if field == 'destination': plan['channels']['payment']['destination']='wrong-desk'
        elif field == 'order': plan['rules'][0]['sends'].reverse()
        elif field == 'payload': plan['rules'][0]['sends'][0]['payload']['amount']='paid'
        elif field == 'channel': plan['rules'][0]['sends'][0]['channel']='audit'
        else: plan['rules'][0]['sends'][0]['key']+=1
        bad['provenance']['zal-effect-plan.json']=json.dumps(plan,indent=2)+'\n'
        mapping=json.loads(bad['provenance']['zal-source-map.json'])
        mapping['effect_plan_sha256']=r.digest(bad['provenance']['zal-effect-plan.json'].encode())
        bad['provenance']['zal-source-map.json']=json.dumps(mapping,indent=2)+'\n'
        rejected=recovery.validate(v['source'],v['binding'],q,r.Record.of(bad)).wire()
        rows.append(dict(id='BR2-plan-'+field,expected=dict(accepted=False,obligation='adapter.emission'),
                         observed={k:rejected[k] for k in ('accepted','obligation')}))
    return rows


def controls_br3(snapshots, change, out, packet):
    s=snapshots['candidate-D'].wire()
    a,v=r.Record.of(s['adapter']),r.Record.of(s['validation'])
    rows=[]
    children=copy.deepcopy(s['children'])
    raw=('  '+json.dumps(children[0]['report'],indent=4,sort_keys=False)+'  \n').encode('ascii')
    children[0]['legacy_receipt']=raw.decode('ascii')
    children[0]['legacy_sha256']=r.digest(raw)
    positive=workspace.snapshot(a,v,children)
    answer=positive.wire()['answer']
    actual=dict(result=answer['result'], current=workspace.current(positive),
        bytes_preserved=positive.wire()['children'][0]['legacy_receipt'].encode('ascii')==raw,
        digest_matches=answer['legacy_receipts'][0]['sha256']==r.digest(raw)==answer['evidence'][1]['receipt_sha256'])
    rows.append(dict(id='BR3-noncanonical-positive',expected=dict(result='holds',current=True,
                          bytes_preserved=True,digest_matches=True),observed=actual))
    (out/'noncanonical-receipt.json').write_bytes(raw)
    for field in ('bytes','digest','report'):
        children=copy.deepcopy(s['children'])
        if field=='bytes': children[0]['legacy_receipt']='{}\n'
        elif field=='digest': children[0]['legacy_sha256']=r.digest(b'{}\n')
        else: children[0]['report']['model_revision']='another revision'
        negative=workspace.snapshot(a,v,children)
        rows.append(dict(id='BR3-substitute-'+field,expected=dict(current=False,result='unknown',
            attempt_status='invalid or stale evidence',reason='search incomplete',obligation='results.binding',
            detail='receipt bytes, digest and report disagree'),
            observed=dict(current=workspace.current(negative),**outcome(r.Record.of(negative.wire()['answer'])))))
    return rows


GROUPS = {'BR-1': controls_br1, 'BR-2': controls_br2, 'BR-3': controls_br3}


def run(snapshots, change, out, packet, groups=None):
    rows = []
    for name in groups or GROUPS:
        try:
            records = GROUPS[name](snapshots, change, out, packet)
            for row in records:
                row['matched'] = row['observed'] == row['expected']
            rows += records
        except Exception:
            rows.append(dict(id=name, matched=False, error=traceback.format_exc()))
    (out/'repair-results.json').write_bytes(r.encode(rows))
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', required=True, type=Path)
    parser.add_argument('--packet', required=True, type=Path)
    parser.add_argument('--group', action='append', choices=GROUPS)
    args = parser.parse_args()
    args.out.mkdir()
    snapshots=build_snapshots(args.out/'scenarios')
    rows=run(snapshots,retry_change(snapshots),args.out,args.packet,args.group)
    failed=[row for row in rows if not row['matched']]
    for row in failed:
        print(json.dumps(row,indent=2))
    print(f"Repair controls: {len(rows)-len(failed)}/{len(rows)} matched")
    return bool(failed)


if __name__ == '__main__':
    raise SystemExit(main())
