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


def controls_br4(snapshots, change, out, packet):
    s=snapshots['candidate-D'].wire()
    a,v=r.Record.of(s['adapter']),r.Record.of(s['validation'])
    rows=[]
    def pair(label, children, expected):
        parent=recovery.close_parent(a,v,children)
        case=recovery.normalize_case(a,v,0,children[0]['legacy_receipt'].encode('ascii'),
            accounting=children[0].get('accounting'),solver_seconds=children[0].get('solver_seconds'))
        for route, answer in (('parent',parent),('case',case)):
            rows.append(dict(id='BR4-'+label+'-'+route,expected=expected,observed=outcome(answer)))
    children=copy.deepcopy(s['children'])
    children[0]['report']['model_revision']='another revision'
    raw=r.encode(children[0]['report'])
    children[0].update(legacy_receipt=raw.decode('ascii'),legacy_sha256=r.digest(raw))
    pair('stale-subject',children,dict(result='unknown',attempt_status='invalid or stale evidence',
        reason='search incomplete',obligation='observation_game.verify',detail='stale observation subject'))
    children=copy.deepcopy(s['children'])
    children[0]['report']['packet']['certificate']['strategy']=[]
    raw=r.encode(children[0]['report'])
    children[0].update(legacy_receipt=raw.decode('ascii'),legacy_sha256=r.digest(raw))
    pair('missing-strategy',children,dict(result='unknown',attempt_status='candidate-rejected',
        reason='certificate rejected',obligation='arena_check.safety',detail='observation strategy coverage'))
    with patch.object(recovery.game,'verify',side_effect=RuntimeError('checker unavailable')):
        pair('checker-failure',s['children'],dict(result='unknown',attempt_status='process or checker failure',
            reason='search incomplete',obligation='observation_game.verify',detail='checker unavailable'))
    children=recovery.check_children(a,out/'BR4-budget',limits={**recovery.LEGACY_LIMITS.wire(),'max_work':0},
                                     seconds=recovery.SOLVER_SECONDS)
    pair('budget',children,dict(result='unknown',attempt_status='budget',reason='budget',
        obligation='results.budget_record',detail='observation compilation work bound'))
    for answer in (recovery.close_parent(a,v,children),recovery.normalize_case(a,v,0,
        children[0]['legacy_receipt'].encode('ascii'),accounting=children[0]['accounting'],solver_seconds=children[0]['solver_seconds'])):
        b=answer.wire()['budget']
        require(b['limit_name']=='max_work' and b['allowance']==0 and b['observed']==1 and not b['complete'],'budget measurement differs')
    return rows


def controls_br5(snapshots, change, out, packet):
    rows=[]; counts={}
    before=json.loads((packet/'reviews/repair-round-1-before-sizes.json').read_text())
    for label,name,c in [('D','candidate-D',None),('N','candidate-N',None),('Qs','safety-N',None),
                         ('retry-change','candidate-D',change)]:
        snap=snapshots[name]; wanted=None; summaries=None; refs=None
        deterministic=visible=linked=concise=True
        for layout in product((False,True),repeat=len(workspace.CARDS)):
            record=workspace.cards(snap,expanded=layout,change=c)
            data=record.wire()
            identity={k:data[k] for k in ('semantic_input','obligations','result')}
            wanted=identity if wanted is None else wanted
            require(identity==wanted,'layout changed semantics')
            projected=[card['summary'] for card in data['cards']]
            summaries=projected if summaries is None else summaries
            require(projected==summaries,'layout changed summary meaning')
            reference=[card['details_ref'] for card in data['cards']]
            refs=reference if refs is None else refs
            linked &= refs==reference
            deterministic &= record==workspace.cards(snap,expanded=layout,change=c)
            for card in data['cards']:
                if card['expanded']:
                    linked &= r.digest(card['details'])==card['details_ref']['sha256']
            visible &= data['cards'][0]['summary']['critical_assumptions']==snap.wire()['answer']['scope']['assumptions']
            # Field checks exclude heavy evidence from collapsed summary structures.
            def heavy(value):
                if isinstance(value,dict):
                    return bool(set(value)&{'packet','provenance','compilation','old_ordered_plan','new_ordered_plan',
                        'certificates','history','prefixes','bindings'}) or any(heavy(v) for v in value.values())
                return isinstance(value,list) and any(heavy(v) for v in value)
            concise &= not heavy(projected)
        collapsed=workspace.cards(snap,expanded=(False,)*len(workspace.CARDS),change=c)
        text=collapsed.wire()['text']
        for assumption in snap.wire()['answer']['scope']['assumptions']:
            for value in assumption.values() if isinstance(assumption,dict) else [assumption]:
                visible &= str(value) in text
        all_details=workspace.cards(snap,expanded=(True,)*len(workspace.CARDS),change=c).wire()
        evidence=all_details['cards'][3]['details']
        retained=(evidence['certificates']==[child['report'] for child in snap.wire()['children']] and
                  [receipt['bytes'] for receipt in evidence['receipts']]==[child['legacy_receipt'] for child in snap.wire()['children']])
        if c:
            destination=collapsed.wire()['cards'][2]['summary']['consequences']
            retained &= (destination['newly_permitted_effects']==c.wire()['consequences']['effects'] and
                collapsed.wire()['cards'][0]['summary']['old_claim']['result']['result']=='refuted' and
                collapsed.wire()['cards'][0]['summary']['new_outcome']['result']=='holds')
        counts[label]=dict(before=before[label],after=dict(bytes=len(text.encode('utf-8')),lines=len(text.splitlines())))
        (out/('collapsed-'+label+'.json')).write_bytes(collapsed.raw)
        rows.append(dict(id='BR5-'+label,expected=dict(layouts=16,immutable_semantics=True,deterministic=True,
            critical_assumptions_visible=True,summary_fields_only=True,stable_detail_references=True,full_evidence_retained=True),
            observed=dict(layouts=16,immutable_semantics=True,deterministic=deterministic,
                critical_assumptions_visible=visible,summary_fields_only=concise,stable_detail_references=linked,full_evidence_retained=retained)))
    (out/'card-sizes.json').write_bytes(r.encode(counts))
    return rows


GROUPS = {'BR-1': controls_br1, 'BR-2': controls_br2, 'BR-3': controls_br3, 'BR-4': controls_br4, 'BR-5': controls_br5}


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
