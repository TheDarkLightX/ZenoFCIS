"""Round 3 exact regression controls. Caller holds the shared heavy lane."""
import argparse
import copy
from itertools import product
import json
from pathlib import Path
import traceback
from unittest.mock import patch

import results as r
import refund_recovery as recovery
import review_workspace as workspace
from check_review_corpus import INVALID, EMISSION, answer, load, staged
from test_review_workspace import build_snapshots, retry_change, admission_fixture


def row(name, expected, observed):
    return dict(id=name, expected=expected, observed=observed,
                matched=r.encode(expected)==r.encode(observed))


def controls_b31(snapshots, change, out, packet):
    rows=[]; good=snapshots['candidate-D']
    for label in ('old-answer','reasked-answer','contrast-answer','snapshot-answer','missing-reasked','audit'):
        data=change.wire()
        if label=='old-answer': data['consequences']['old_claim']['result']['result']='holds'
        elif label=='reasked-answer': data['consequences']['old_reasked']['result']='refuted'
        elif label=='contrast-answer': data['consequences']['changes']['effects']['receiver_contrast']['result']='holds'
        elif label=='snapshot-answer': data['before']['answer']['result']='holds'
        elif label=='missing-reasked': data.pop('old_reasked')
        else: data['audit']['candidate_snapshot']='unrelated'
        c=r.Record.of(data)
        displays=[workspace.cards(good,expanded=flags,change=c).wire()
                  for flags in product((False,True),repeat=len(workspace.CARDS))]
        expected=dict(all_layouts_invalid=True, stage=dict(status='refused',obligation='admission.evidence'))
        observed=dict(all_layouts_invalid=all(answer(d['result'])==INVALID and
            d['cards'][3]['summary']['freshness']!='current' and d['semantic_input'] is None for d in displays),
            stage=staged(workspace,c))
        rows.append(row('B31-'+label,expected,observed))
        (out/('B31-'+label+'.json')).write_bytes(r.encode(dict(change=c.wire(),cards=displays[0])))
    display=workspace.cards(snapshots['candidate-N'],expanded=(False,)*len(workspace.CARDS),change=change).wire()
    rows.append(row('B31-wrong-displayed-candidate',INVALID,answer(display['result'])))
    text=Path(workspace.__file__).read_text(); needle='    added = [effect for effect in new_effects if effect not in old_effects]'
    if text.count(needle)!=1: raise AssertionError('effect omission plant has no exact application')
    path=out/'effect_omission_mutant.py'; path.write_text(text.replace(needle,'    added = []'))
    mutant=load('round3_effect_omission',path)
    c=mutant.review_change(snapshots['base-D'],good,good,snapshots['candidate-N'])
    displays=[workspace.cards(good,expanded=flags,change=c).wire()
              for flags in product((False,True),repeat=len(workspace.CARDS))]
    rows.append(row('B31-effect-omission',dict(all_layouts_invalid=True,stage=dict(status='refused',obligation='admission.evidence')),
        dict(all_layouts_invalid=all(answer(d['result'])==INVALID for d in displays),stage=staged(workspace,c))))
    for name,c in (('retry',change),('weakened-goal',workspace.review_change(snapshots['candidate-N'],snapshots['safety-N'],snapshots['candidate-N']))):
        snap=r.Record.of(c.wire()['after'])
        display=workspace.cards(snap,expanded=(False,)*len(workspace.CARDS),change=c).wire()
        rows.append(row('B31-'+name+'-positive',dict(result='holds',freshness='current',stage=dict(status='staged',obligation='admission.stage')),
            dict(result=display['result']['result'],freshness=display['cards'][3]['summary']['freshness'],stage=staged(workspace,c))))
    host,grant,approval=admission_fixture(change)
    for label in ('missing-before','missing-after','missing-contrast','before-array','after-null','change-array'):
        data=change.wire()
        if label=='missing-before': data.pop('before')
        elif label=='missing-after': data.pop('after')
        elif label=='missing-contrast': data.pop('receiver_contrast')
        elif label=='before-array': data['before']=[]
        elif label=='after-null': data['after']=None
        else: data=[]
        c=r.Record.of(data)
        display=workspace.cards(good,expanded=(False,)*len(workspace.CARDS),change=c).wire()
        stage=workspace.stage(c,grant,approval,host).wire()
        rows.append(row('B31-envelope-'+label,dict(cards=INVALID,stage=dict(status='refused',obligation='admission.evidence')),
            dict(cards=answer(display['result']),stage={k:stage[k] for k in ('status','obligation')})))
    return rows


def controls_b32(snapshots, change, out, packet):
    rows=[]; good=snapshots['candidate-D']; negative=snapshots['candidate-N']
    for label,contrast in (('observer',snapshots['perfect-N']),('formula',snapshots['safety-N']),
                           ('actions',snapshots['base-N']),('same-receiver',good)):
        c=workspace.review_change(snapshots['base-D'],good,good,contrast)
        display=workspace.cards(good,expanded=(False,)*len(workspace.CARDS),change=c).wire()
        rows.append(row('B32-'+label,dict(cards=INVALID,stage=dict(status='refused',obligation='admission.evidence')),
            dict(cards=answer(display['result']),stage=staged(workspace,c))))
        (out/('B32-'+label+'.json')).write_bytes(r.encode(dict(change=c.wire(),cards=display)))
    # Direct correspondence checks isolate each registered field. Invalid bound
    # requests remain outside this fixed route; they cannot gain a contrast.
    for field in ('source','binding','source-domain','input-domain','bound','theory'):
        data=negative.wire(); a=data['adapter']
        if field in ('source','binding'): a[field]+='\n'
        elif field=='source-domain': a['coverage']['source_domain']='changed domain'
        elif field=='input-domain': a['table'].pop()
        elif field=='bound': a['question']['bound']+=1
        else: a['question']['theory']='other theory'
        rows.append(row('B32-correspondence-'+field,dict(available=False),
            dict(available=workspace.receiver_correspondence(good,r.Record.of(data)))))
    for name,expected in (('candidate-N','refuted'),('perfect-N','holds')):
        snap=snapshots[name]
        display=workspace.cards(snap,expanded=(False,)*len(workspace.CARDS)).wire()
        summary=display['cards'][0]['summary']
        rows.append(row('B32-separate-'+name,dict(result=expected,current=True,own_observer=True,own_premises=True,no_contrast=True),
            dict(result=display['result']['result'],current=workspace.current(snap),
                own_observer=summary['scenario']['observer']==snap.wire()['adapter']['question']['observer'],
                own_premises=all(str(p) in display['text'] for p in snap.wire()['answer']['scope']['assumptions'] if type(p) is str),
                no_contrast=display['cards'][2]['summary']['consequences'] is None)))
    display=workspace.cards(good,expanded=(False,)*len(workspace.CARDS),change=change).wire()
    summary=display['cards'][2]['summary']['consequences']['receiver_contrast']
    rows.append(row('B32-matching-contrast-positive',dict(result='refuted',same_question=True,premises_visible=True,
        stage=dict(status='staged',obligation='admission.stage')),dict(result=summary['result'],
            same_question=r.encode(summary['question'])==r.encode(negative.wire()['adapter']['question']),
            premises_visible=summary['critical_assumptions']==negative.wire()['answer']['scope']['assumptions'] and
                all(str(p) in display['text'] for p in summary['critical_assumptions'] if type(p) is str),stage=staged(workspace,change))))
    return rows


def controls_b33(snapshots, change, out, packet):
    rows=[]; good=snapshots['candidate-D']; s=good.wire()
    a,v=r.Record.of(s['adapter']),r.Record.of(s['validation'])
    mutations=[('amount-boolean',lambda c:c.update(amount=True)),('amount-float',lambda c:c.update(amount=1.0)),
        ('amount-string',lambda c:c.update(amount='1')),('amount-missing',lambda c:c.pop('amount')),
        ('replayed-integer',lambda c:c.update(replayed=1)),('replayed-missing',lambda c:c.pop('replayed')),
        ('seconds-boolean',lambda c:c.update(solver_seconds=True)),('seconds-missing',lambda c:c.pop('solver_seconds')),
        ('extra-field',lambda c:c.update(unregistered='metadata')),('accounting-array',lambda c:c.update(accounting=[])),
        ('accounting-count-boolean',lambda c:c.update(accounting=dict(search_work=dict(compiler=True,solver=0),
            observed=dict(max_states=0,max_edges=0,solver_seconds=0))))]
    for label,mutate in mutations:
        children=copy.deepcopy(s['children']); mutate(children[0])
        snap=workspace.snapshot(a,v,children); value=snap.wire()['answer']
        display=workspace.cards(snap,expanded=(True,)*len(workspace.CARDS)).wire()
        c=workspace.review_change(snapshots['base-D'],snap,good,snapshots['candidate-N'])
        expected=dict(answer=INVALID,current=False,receipt_preserved=True,payload_unestablished=True,
            display_invalid=True,stage=dict(status='refused',obligation='admission.evidence'))
        observed=dict(answer=answer(value),current=workspace.current(snap),
            receipt_preserved=value['legacy_receipts'][0]==good.wire()['answer']['legacy_receipts'][0] and
                display['result']['legacy_receipts'][0]==value['legacy_receipts'][0],
            payload_unestablished=value['payload'] is None and value['evidence']==[],
            display_invalid=answer(display['result'])==INVALID and display['cards'][3]['details'] is None,
            stage=staged(workspace,c))
        rows.append(row('B33-'+label,expected,observed))
        (out/('B33-'+label+'.json')).write_bytes(r.encode(dict(snapshot=snap.wire(),display=display)))
    for label,children in (('out-of-order',list(reversed(s['children']))),
                           ('duplicate-case',[s['children'][0],s['children'][0],s['children'][2]]),
                           ('extra-case',s['children']+[s['children'][0]])):
        rows.append(row('B33-'+label,INVALID,answer(recovery.close_parent(a,v,children))))
    for field,obligation,mutate in (
        ('counts','adapter.step_count',lambda d:d['cases'][0]['counts'].update(unknown1=True)),
        ('identity','adapter.identity',lambda d:d['cases'][0]['identity'].update(ordinal=False)),
        ('step-count','adapter.step_count',lambda d:d['cases'][0]['step_count'].update(original_event=True)),
        ('payment','adapter.emission',lambda d:d['cases'][0]['payment'].update(ordinal=False)),
        ('table','adapter.emission',lambda d:d['table'][0]['input'][1].update(paid=False))):
        data=a.wire(); mutate(data); candidate=r.Record.of(data)
        validation=recovery.validate(data['source'],data['binding'],r.Record.of(data['question']),candidate).wire()
        expected={**EMISSION,'obligation':obligation}
        rows.append(row('B33-adapter-'+field,expected,{k:validation[k] for k in expected}))
    value=good.wire()['answer']; cases=s['adapter']['cases']
    display=workspace.cards(good,expanded=(True,)*len(workspace.CARDS)).wire()
    rows.append(row('B33-source-labels-positive',dict(result='holds',payload_from_source=True,evidence_from_source=True,current=True,
        stage=dict(status='staged',obligation='admission.stage')),dict(result=value['result'],
            payload_from_source=r.encode([p['amount'] for p in value['payload']['value']])==r.encode([c['amount'] for c in cases]),
            evidence_from_source=[n['obligation'] for n in value['evidence'][1:]]==[
                'observation_game.verify.amount-'+str(c['amount']) for c in cases],current=workspace.current(good),stage=staged(workspace,change))))
    return rows


def controls_b34(snapshots, change, out, packet):
    rows=[]; a=snapshots['candidate-D'].wire()['adapter']; q=r.Record.of(a['question'])
    for label in ('both-collide','channel-collision','field-collision','channels-swapped','fields-swapped',
                  'payload-type-alias','extra-field','missing-field'):
        data=copy.deepcopy(a); plan=json.loads(data['provenance']['zal-effect-plan.json'])
        payment,audit=plan['channels']['payment'],plan['channels']['audit']
        if label in ('both-collide','channel-collision'): payment['id']=audit['id']
        if label in ('both-collide','field-collision'): payment['payload'][0]['field']=audit['payload'][0]['field']
        elif label=='channels-swapped': payment['id'],audit['id']=audit['id'],payment['id']
        elif label=='fields-swapped': payment['payload'][0]['field'],audit['payload'][0]['field']=audit['payload'][0]['field'],payment['payload'][0]['field']
        elif label=='payload-type-alias': audit['payload'][0]['low']=False
        elif label=='extra-field': payment['payload'][0]['unregistered']='field'
        elif label=='missing-field': payment['payload'][0].pop('field')
        data['provenance']['zal-effect-plan.json']=json.dumps(plan,indent=2)+'\n'
        mapping=json.loads(data['provenance']['zal-source-map.json'])
        mapping['effect_plan_sha256']=r.digest(data['provenance']['zal-effect-plan.json'].encode())
        data['provenance']['zal-source-map.json']=json.dumps(mapping,indent=2)+'\n'
        candidate=r.Record.of(data)
        with patch.object(recovery.app_effects,'lower',side_effect=AssertionError('validator called lower')):
            validation=recovery.validate(data['source'],data['binding'],q,candidate).wire()
        rows.append(row('B34-'+label,EMISSION,{k:validation[k] for k in EMISSION}))
        (out/('B34-'+label+'.json')).write_bytes(candidate.raw)
    # A valid non-first witness is accepted after independent complete input
    # decoding. Regenerate its byte hash without using the submitted source map
    # or authority table as the semantic reference.
    for label in ('genuine','alternate-witness'):
        data=copy.deepcopy(a)
        if label=='alternate-witness':
            plan=json.loads(data['provenance']['zal-effect-plan.json'])
            model,_,_,_,_,_=recovery.app_effects.parse(data['source'])
            domain=recovery.witness_domain(model,json.loads(data['binding']),data['table'])
            witness=plan['rules'][0]['witness']
            encoded,source_row=next((key,value) for key,value in reversed(list(domain.items()))
                if value['result']['rule']==plan['rules'][0]['rule'] and value['emitted'] and
                ' '.join(map(str,key))!=witness['input'])
            witness.update(input=' '.join(map(str,encoded)),deliveries=source_row['emitted'])
            data['provenance']['zal-effect-plan.json']=json.dumps(plan,indent=2)+'\n'
            mapping=json.loads(data['provenance']['zal-source-map.json'])
            mapping['effect_plan_sha256']=r.digest(data['provenance']['zal-effect-plan.json'].encode())
            mapping['states']={};mapping['events']={}
            data['provenance']['zal-source-map.json']=json.dumps(mapping,indent=2)+'\n'
        with patch.object(recovery.app_effects,'lower',side_effect=AssertionError('validator called lower')):
            validation=recovery.validate(data['source'],data['binding'],q,r.Record.of(data)).wire()
        rows.append(row('B34-'+label+'-positive',dict(accepted=True,obligation='adapter.validate'),
            {k:validation[k] for k in ('accepted','obligation')}))
        (out/('B34-'+label+'-positive.json')).write_bytes(r.encode(data))
    return rows


GROUPS={'B3-1':controls_b31,'B3-2':controls_b32,'B3-3':controls_b33,'B3-4':controls_b34}


def run(snapshots, change, out, packet, groups=None):
    rows=[]
    for name in groups or GROUPS:
        try: rows+=GROUPS[name](snapshots,change,out,packet)
        except Exception: rows.append(dict(id=name,matched=False,error=traceback.format_exc()))
    (out/'repair3-results.json').write_bytes(r.encode(rows))
    return rows


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--packet',required=True,type=Path)
    parser.add_argument('--out',required=True,type=Path)
    parser.add_argument('--group',action='append',choices=GROUPS)
    parser.add_argument('--append-manifest',action='store_true')
    args=parser.parse_args(); args.out.mkdir()
    snapshots=build_snapshots(args.out/'scenarios')
    rows=run(snapshots,retry_change(snapshots),args.out,args.packet,args.group)
    if args.append_manifest:
        if any('expected' not in item for item in rows): raise AssertionError('incomplete control inventory')
        manifest=json.loads((args.packet/'CONTROL-MANIFEST.json').read_text())
        for group in args.group or GROUPS:
            if any(s['finding']==group for s in manifest['appended_sections']): raise AssertionError('section already registered')
            manifest['appended_sections'].append(dict(date='2026-11-06',finding=group,purpose='Round 3 exact boundary regression controls',
                controls=[{k:entry[k] for k in ('id','expected')} for entry in rows if entry['id'].startswith(group.replace('-','')+'-')]))
        (args.packet/'CONTROL-MANIFEST.json').write_text(json.dumps(manifest,indent=2)+'\n')
    for entry in rows:
        if not entry['matched']: print(r.encode(entry).decode(),end='')
    print(f"Round 3: {sum(entry['matched'] for entry in rows)}/{len(rows)} matched")
    return 0 if all(entry['matched'] for entry in rows) else 1


if __name__=='__main__': raise SystemExit(main())
