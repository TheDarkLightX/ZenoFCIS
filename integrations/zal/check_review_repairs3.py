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
from test_review_workspace import build_snapshots, retry_change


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
    return rows


GROUPS={'B3-1':controls_b31}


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
