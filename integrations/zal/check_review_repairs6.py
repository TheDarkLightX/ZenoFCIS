"""Round 6 provenance and numeric-boundary controls. Caller holds heavy.lock."""
import copy
import json
from unittest.mock import patch

import refund_recovery as recovery
import review_workspace as workspace
import results as r
from check_review_corpus import EMISSION, load, staged
from check_review_repairs4 import row, validation


def run(snapshots, change, out, packet):
    rows=[];s=snapshots['candidate-D'].wire();a=r.Record.of(s['adapter']);v=r.Record.of(s['validation'])
    q=r.Record.of(s['adapter']['question'])
    mutant=load('round6_canonical_binding_plant',packet/'reviews/build-review-5-probes/app_effects_canonical_binding_mutant.py')
    with patch.object(recovery,'app_effects',mutant):
        planted=recovery.produce(s['adapter']['source'],s['adapter']['binding'],q)
        rows.append(row('B61-canonical-plant-active',EMISSION,lambda:validation(planted)))
    for label in ('restored','lower-disabled'):
        with patch.object(recovery.app_effects,'lower',side_effect=AssertionError('validator called lower')):
            rows.append(row('B61-canonical-plant-'+label,EMISSION,lambda:validation(planted)))
    (out/'canonical-plant.json').write_bytes(planted.raw)
    for label,value in (('missing',None),('false-digest','0'*64),('wrong-type',True),('null',None),('object',{})):
        data=a.wire();mapping=json.loads(data['provenance']['zal-source-map.json'])
        if label=='missing':del mapping['canonical_binding_sha256']
        else:mapping['canonical_binding_sha256']=value
        data['provenance']['zal-source-map.json']=json.dumps(mapping,indent=2)+'\n';candidate=r.Record.of(data)
        rows.append(row('B61-canonical-'+label,EMISSION,lambda candidate=candidate:validation(candidate)))
    for name in ('D','N'):
        candidate=r.Record.of(snapshots['candidate-'+name].wire()['adapter'])
        with patch.object(recovery.app_effects,'lower',side_effect=AssertionError('validator called lower')):
            rows.append(row('B61-genuine-'+name,dict(accepted=True,obligation='adapter.validate',attempt_status=None,reason=None),
                            lambda candidate=candidate:validation(candidate)))
    planted_validation=recovery.validate(s['adapter']['source'],s['adapter']['binding'],q,planted)
    bad=workspace.snapshot(planted,planted_validation,s['children'])
    c=workspace.review_change(snapshots['base-D'],bad,snapshots['candidate-D'],snapshots['candidate-N'])
    rows.append(row('B61-plant-parent-and-stage',dict(result='unknown',attempt='unresolved dependency',reason='search incomplete',
        obligation='adapter.emission',current=False,stage=dict(status='refused',obligation='admission.evidence')),
        lambda:dict(result=bad.wire()['answer']['result'],attempt=bad.wire()['answer']['attempt_status'],
                    reason=bad.wire()['answer']['reason'],obligation=bad.wire()['answer']['obligations'][0]['name'],
                    current=workspace.current(bad),stage=staged(workspace,c))))
    # The existing B22 noncanonical and B23 alternate-witness positives remain
    # mandatory core controls. Their exact outcomes are never rebound here.
    negative_values=(('huge',10**309),('huge-negative',-(10**309)),('negative',-1),
                     ('true',True),('false',False),('text','not a number'))
    paths=(('solver_seconds',),('accounting','observed','solver_seconds'),
           ('accounting','wall_seconds'),('accounting','cpu_seconds'),
           ('accounting','search_work','compiler'),('accounting','search_work','solver'),
           ('accounting','observed','max_states'),('accounting','observed','max_edges'))
    # Source snapshots deliberately omit settled accounting. Use real retained
    # measurements, with their search/observed fields, for these metadata controls.
    case_dir=out/'numeric-case'
    children=recovery.check_children(a,case_dir,limits=recovery.LEGACY_LIMITS.wire(),seconds=recovery.SOLVER_SECONDS)
    for path in paths:
        values=negative_values+((('fractional',0.5),) if path[-1] not in ('solver_seconds','wall_seconds','cpu_seconds') else ())
        for label,value in values:
            edited=copy.deepcopy(children);node=edited[0]
            for part in path[:-1]:node=node[part]
            node[path[-1]]=value
            def observe(edited=edited):
                parent=recovery.close_parent(a,v,edited).wire()
                case=recovery.normalize_case(a,v,0,edited[0]['legacy_receipt'].encode('ascii'),
                    accounting=edited[0].get('accounting'),solver_seconds=edited[0]['solver_seconds']).wire()
                snap=workspace.snapshot(a,v,edited)
                saved=snap.wire();forged=snapshots['candidate-D'].wire();forged['children']=edited
                stale=r.Record.of(forged)
                cards=workspace.cards(snap,expanded=(True,)*len(workspace.CARDS)).wire()
                stale_cards=workspace.cards(stale,expanded=(True,)*len(workspace.CARDS)).wire()
                contrast=workspace.review_change(snapshots['base-D'],snap,snapshots['candidate-D'],snapshots['candidate-N'])
                return dict(parent={k:parent[k] for k in ('result','attempt_status','reason')},
                    obligation=parent['obligations'][0]['name'],case={k:case[k] for k in ('result','attempt_status','reason')},
                    case_obligation=case['obligations'][0]['name'],snapshot=saved['answer']['result'],
                    current=workspace.current(snap),stale_current=workspace.current(stale),
                    cards=cards['result']['result'],stale_cards=stale_cards['result']['result'],
                    receipt_preserved=saved['children'][0]['legacy_receipt']==children[0]['legacy_receipt'] and
                        parent['legacy_receipts'][0]['sha256']==children[0]['legacy_sha256'],
                    failure_cards=len(cards['cards'])==len(workspace.CARDS) and all(
                        card['summary']['result']=='unknown' and card['details'] is None for card in cards['cards']) and
                        'invalid or stale evidence' in cards['text'],stage=staged(workspace,contrast))
            expected=dict(parent=dict(result='unknown',attempt_status='invalid or stale evidence',reason='search incomplete'),
                obligation='results.binding',case=dict(result='unknown',attempt_status='invalid or stale evidence',reason='search incomplete'),
                case_obligation='results.binding',snapshot='unknown',current=False,stale_current=False,cards='unknown',stale_cards='unknown',
                receipt_preserved=True,failure_cards=True,stage=dict(status='refused',obligation='admission.evidence'))
            rows.append(row('B62-'+'-'.join(path)+'-'+label,expected,observe))
    for label,value in (('zero',0),('finite',0.5),('route-maximum',recovery.SOLVER_SECONDS)):
        edited=copy.deepcopy(children);edited[0]['solver_seconds']=value
        def observe(edited=edited):
            snap=workspace.snapshot(a,v,edited)
            c=workspace.review_change(snapshots['base-D'],snap,snapshots['candidate-D'],snapshots['candidate-N'])
            return dict(result=snap.wire()['answer']['result'],current=workspace.current(snap),stage=staged(workspace,c))
        rows.append(row('B62-legal-'+label,dict(result='holds',current=True,stage=dict(status='staged',obligation='admission.stage')),observe))
    (out/'repair6-results.json').write_bytes(r.encode(rows))
    return rows
