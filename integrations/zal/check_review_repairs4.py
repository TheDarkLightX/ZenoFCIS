"""Round 4 controls; caller holds the shared heavy lane. No network."""
import argparse
import copy
import json
from pathlib import Path
import traceback
from unittest.mock import patch

import results as r
import refund_recovery as recovery
import review_workspace as workspace
from check_review_corpus import EMISSION, load, staged
from test_review_workspace import build_snapshots, retry_change


def row(name, expected, function):
    # The expectation exists before the invocation, including in the matrix.
    try:
        observed = function()
    except Exception:
        observed = dict(error=traceback.format_exc())
    return dict(id=name, expected=expected, observed=observed,
                matched=r.encode(expected) == r.encode(observed))


def plan_adapter(adapter, plan):
    a = adapter.wire()
    a['provenance']['zal-effect-plan.json'] = json.dumps(plan, indent=2)+'\n'
    mapping = json.loads(a['provenance']['zal-source-map.json'])
    mapping['effect_plan_sha256'] = r.digest(a['provenance']['zal-effect-plan.json'].encode())
    a['provenance']['zal-source-map.json'] = json.dumps(mapping, indent=2)+'\n'
    return r.Record.of(a)


def validation(candidate):
    a = candidate.wire()
    value = recovery.validate(a['source'], a['binding'], r.Record.of(a['question']), candidate).wire()
    return {k: value[k] for k in EMISSION}


def controls_b41(snapshots, change, out, packet):
    rows=[]; a=r.Record.of(snapshots['candidate-D'].wire()['adapter'])
    mutant=load('round4_erased_premises', packet/'reviews/build-review-4-probes/app_effects_assumptions_mutant.py')
    data=a.wire(); q=r.Record.of(data['question'])
    with patch.object(recovery, 'app_effects', mutant):
        planted=recovery.produce(data['source'], data['binding'], q)
        rows.append(row('B41-erased-premise-active', EMISSION, lambda: validation(planted)))
    rows.append(row('B41-erased-premise-restored', EMISSION, lambda: validation(planted)))
    plan=json.loads(data['provenance']['zal-effect-plan.json'])
    plan['assumptions'][1]='receiver applies again'
    substituted=plan_adapter(a,plan)
    rows.append(row('B41-premise-substitution', EMISSION, lambda: validation(substituted)))
    for receiver in ('D','N'):
        candidate=r.Record.of(snapshots['candidate-'+receiver].wire()['adapter'])
        with patch.object(recovery.app_effects,'lower',side_effect=AssertionError('validator called lower')):
            rows.append(row('B41-genuine-'+receiver, dict(accepted=True,obligation='adapter.validate',attempt_status=None,reason=None),
                            lambda: validation(candidate)))
    (out/'erased-premise-adapter.json').write_bytes(planted.raw)
    return rows


def controls_b42(snapshots, change, out, packet):
    rows=[]; base,good,negative=[snapshots[k] for k in ('base-D','candidate-D','candidate-N')]
    for label in ('explicit-null','missing-argument','matching'):
        expected=dict(result='holds', premises_visible=True, old_visible=True,
            comparison_obligations=[] if label=='matching' else ['comparison.receiver_contrast'],
            stage=dict(status='staged' if label=='matching' else 'refused',
                       obligation='admission.stage' if label=='matching' else 'admission.evidence'))
        def observe(label=label):
            c=(workspace.review_change(base,good,good) if label=='missing-argument' else
               workspace.review_change(base,good,good,negative if label=='matching' else None))
            display=workspace.cards(good,expanded=(False,)*len(workspace.CARDS),change=c).wire()
            (out/('B42-'+label+'.json')).write_bytes(r.encode(dict(change=c.wire(),cards=display)))
            return dict(result=display['result']['result'],
                premises_visible=display['cards'][0]['summary']['critical_assumptions']==good.wire()['answer']['scope']['assumptions'],
                old_visible=display['cards'][0]['summary']['old_claim']['result']['result']=='refuted',
                comparison_obligations=[o['name'] for o in display['cards'][3]['summary']['comparison_obligations']],
                stage=staged(workspace,c))
        rows.append(row('B42-'+label,expected,observe))
    c=workspace.review_change(negative,snapshots['safety-N'],negative,None)
    rows.append(row('B42-null-other-review',dict(display='holds',open=[],stage=dict(status='staged',obligation='admission.stage')),
        lambda:dict(display=workspace.cards(snapshots['safety-N'],expanded=(False,)*len(workspace.CARDS),change=c).wire()['result']['result'],
            open=c.wire()['consequences']['open_obligations'],stage=staged(workspace,c))))
    return rows


def controls_b43(snapshots, change, out, packet):
    good=snapshots['candidate-D']; s=good.wire()
    a,v=r.Record.of(s['adapter']),r.Record.of(s['validation'])
    children=recovery.check_children(a,out/'zero-work',limits={**recovery.LEGACY_LIMITS.wire(),'max_work':0},seconds=recovery.SOLVER_SECONDS)
    budget=workspace.snapshot(a,v,children)
    opened=workspace.snapshot(a,None,s['children'])
    rows=[]
    for label,snap,attempt,obligation in (
        ('zero-work',budget,'budget','results.budget_record'),
        ('open-correspondence',opened,'unresolved dependency','adapter.validate')):
        c=workspace.review_change(good,snap,snap,snapshots['candidate-N'])
        expected=dict(result='unknown',attempt=attempt,reason=r.reason_for(attempt),old='holds',reasked='unknown',
            scope_visible=True,premises_visible=True,open_obligations=[obligation],budget_visible=label=='zero-work',
            measured_work=1 if label=='zero-work' else None,details_preserved=True,
            stage=dict(status='refused',obligation='admission.evidence'))
        def observe(snap=snap,c=c):
            d=workspace.cards(snap,expanded=(False,)*len(workspace.CARDS),change=c).wire()
            full=workspace.cards(snap,expanded=(True,)*len(workspace.CARDS),change=c).wire()
            q,e=d['cards'][0]['summary'],d['cards'][3]['summary']
            (out/('B43-'+label+'.json')).write_bytes(r.encode(dict(snapshot=snap.wire(),change=c.wire(),cards=d,expanded=full)))
            return dict(result=d['result']['result'],attempt=d['result']['attempt_status'],reason=d['result']['reason'],
                old=q['old_claim']['result']['result'],reasked=q['old_reasked']['result'],
                scope_visible=q['scenario']['bound']==recovery.HORIZON,
                premises_visible=q['critical_assumptions']==snap.wire()['answer']['scope']['assumptions'],
                open_obligations=[o['name'] for o in e['open_obligations']],budget_visible='max_work' in d['text'],
                measured_work=e['budget']['observed'] if e['budget'] else None,
                details_preserved=all(x.get('details_ref') for x in d['cards']) and
                    all(x['details'] is not None for x in full['cards']) and
                    full['cards'][3]['details']['receipts']!=[],stage=staged(workspace,c))
        rows.append(row('B43-'+label,expected,observe))
    return rows


def controls_provenance(snapshots,change,out,packet):
    rows=[];base=snapshots['candidate-D'].wire()['adapter']
    paths=('project.zeno','v2/policy.json','ui.json','tests/decision-examples.txt',
           'tests/zal-authority-examples.txt','tests/zal_correspondence.rs')
    mapping_keys={'project.zeno':'project_sha256','v2/policy.json':'policy_sha256',
                  'ui.json':'ui_sha256','tests/zal-authority-examples.txt':'reference_sha256'}
    for path in paths:
        for kind in ('delete','other-type','same-type'):
            def observe(path=path,kind=kind):
                data=copy.deepcopy(base);files=data['provenance']
                if kind=='delete':files.pop(path)
                else:files[path]=[] if kind=='other-type' else 'D'
                mapping=json.loads(files['zal-source-map.json'])
                if path in mapping_keys and type(files.get(path)) is str:
                    mapping[mapping_keys[path]]=r.digest(files[path].encode())
                files['zal-source-map.json']=json.dumps(mapping,indent=2)+'\n'
                with patch.object(recovery.app_effects,'lower',side_effect=AssertionError('validator called lower')):
                    return validation(r.Record.of(data))
            rows.append(row('B4P-'+path+'-'+kind,EMISSION,observe))
    return rows


def controls_domains(snapshots,change,out,packet):
    from test_refund_recovery import inputs
    from check_review_corpus import INVALID,answer
    source,binding=inputs(True);q=recovery.question(receiver='D')
    a=recovery.produce(source,binding,q);v=recovery.validate(source,binding,q,a)
    empty=workspace.snapshot(a,v,[]);good=snapshots['candidate-D']
    c=workspace.review_change(good,empty,empty)
    def domain_observe():
        d=workspace.cards(empty,expanded=(False,)*len(workspace.CARDS),change=c).wire()
        consequence=c.wire()['consequences']
        return dict(primary=d['result']['result'],reasked=d['cards'][0]['summary']['old_reasked'],
            obligations=[x['name'] for x in consequence['open_obligations']],available=consequence['correspondence']['available'],
            stage=staged(workspace,c))
    rows=[row('B4D-eligible-domain',dict(primary='holds-vacuously',
        reasked=dict(result='unknown',attempt_status='unresolved dependency',reason='search incomplete'),
        obligations=['comparison.correspondence'],available=False,
        stage=dict(status='refused',obligation='admission.evidence')),domain_observe)]
    ss=good.wire();unsupported=workspace.snapshot(r.Record.of(ss['adapter']),r.Record.of(ss['validation']),ss['children'],
        request=dict(question='unrestricted eventual delivery',retries='unrestricted',horizon=None))
    for kind in ('null','array','missing'):
        def observe(kind=kind):
            data=unsupported.wire()
            if kind=='missing':data.pop('request')
            else:data['request']=None if kind=='null' else []
            snap=r.Record.of(data);cc=workspace.review_change(good,snap,good)
            return dict(cards=answer(workspace.cards(snap,expanded=(True,)*len(workspace.CARDS)).wire()['result']),stage=staged(workspace,cc))
        rows.append(row('B4D-request-'+kind,dict(cards=INVALID,stage=dict(status='refused',obligation='admission.evidence')),observe))
    return rows


def controls_binding(snapshots,change,out,packet):
    import hashlib
    base=snapshots['candidate-D'].wire()['adapter'];rows=[]
    for label in ('duplicate-observation','invalid-ui-title','genuine'):
        def observe(label=label):
            a=copy.deepcopy(base);binding=json.loads(a['binding'])
            if label=='duplicate-observation':binding['observations'].append(copy.deepcopy(binding['observations'][0]))
            elif label=='invalid-ui-title':binding['ui']['title']=0
            if label!='genuine':
                a['binding']=json.dumps(binding,sort_keys=True,indent=2)+'\n';files=a['provenance'];files['zal-app-binding.json']=a['binding']
                mapping=json.loads(files['zal-source-map.json']);mapping['binding_sha256']=r.digest(a['binding'].encode())
                mapping['canonical_binding_sha256']=hashlib.sha256(json.dumps(binding,ensure_ascii=True,sort_keys=True,separators=(',',':')).encode()).hexdigest()
                if label=='invalid-ui-title':
                    ui=json.loads(files['ui.json']);ui['title']=0;files['ui.json']=json.dumps(ui,sort_keys=True,indent=2)+'\n';mapping['ui_sha256']=r.digest(files['ui.json'].encode())
                files['zal-source-map.json']=json.dumps(mapping,sort_keys=True,indent=2)+'\n'
            with patch.object(recovery.app_effects,'lower',side_effect=AssertionError('validator called lower')):
                return validation(r.Record.of(a))
        expected=EMISSION if label!='genuine' else dict(accepted=True,obligation='adapter.validate',attempt_status=None,reason=None)
        rows.append(row('B4B-'+label,expected,observe))
    return rows


GROUPS={'B4-1':controls_b41,'B4-2':controls_b42,'B4-3':controls_b43,'B4-P':controls_provenance,'B4-D':controls_domains,'B4-B':controls_binding}


def run(snapshots, change, out, packet, groups=None):
    rows=[]
    for name in groups or GROUPS:
        rows += GROUPS[name](snapshots, change, out, packet)
    (out/'repair4-results.json').write_bytes(r.encode(rows))
    return rows


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--packet', required=True, type=Path)
    parser.add_argument('--out', required=True, type=Path)
    parser.add_argument('--group', action='append', choices=GROUPS)
    parser.add_argument('--append-manifest', action='store_true')
    args=parser.parse_args(); args.out.mkdir()
    snapshots=build_snapshots(args.out/'scenarios')
    rows=run(snapshots,retry_change(snapshots),args.out,args.packet,args.group)
    if args.append_manifest:
        manifest=json.loads((args.packet/'CONTROL-MANIFEST.json').read_text())
        for group in args.group or GROUPS:
            if any(s['finding']==group for s in manifest['appended_sections']): raise AssertionError('already registered')
            manifest['appended_sections'].append(dict(date='2026-11-06',finding=group,purpose='Round 4 boundary regression controls',
                controls=[{k:e[k] for k in ('id','expected')} for e in rows if e['id'].startswith(group.replace('-','')+'-')]))
        (args.packet/'CONTROL-MANIFEST.json').write_text(json.dumps(manifest,indent=2)+'\n')
    for entry in rows:
        if not entry['matched']: print(r.encode(entry).decode(),end='')
    print(f"Round 4: {sum(e['matched'] for e in rows)}/{len(rows)} matched")
    return 0 if all(e['matched'] for e in rows) else 1


if __name__=='__main__': raise SystemExit(main())
