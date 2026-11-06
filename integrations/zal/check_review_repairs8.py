"""Round 8 direct numeric construction/consumption controls; caller holds lock."""
import copy
from dataclasses import replace
import json

import refund_recovery as recovery
import review_workspace as workspace
import results as r
from check_review_corpus import staged
from check_review_repairs4 import row
from check_review_sweeps import aggregate_values, boundary_wire, mutate, range_values, stage_fixture, repair_adapter_hashes, stage_mutant


INVALID=dict(result='unknown',attempt_status='invalid or stale evidence',reason='search incomplete',obligation='results.binding')
BUDGET=dict(result='unknown',attempt_status='budget',reason='budget',obligation='results.budget_record')


def brief(value):
    value=value.wire() if isinstance(value,r.Record) else value
    return {key:value[key] for key in ('result','attempt_status','reason')} | dict(obligation=value['obligations'][0]['name'])


def provenance_controls(snapshots,change):
    rows=[];s=snapshots['candidate-D'].wire()
    for label,literal,tag in (('positive','1e309','+infinity'),('negative','-1e309','-infinity')):
        edited=copy.deepcopy(s);a=edited['adapter']
        plan=json.loads(a['provenance']['zal-effect-plan.json'])
        plan['channels']['audit']['id']=json.loads(literal)
        a['provenance']['zal-effect-plan.json']=boundary_wire(plan,indent=2).decode('ascii')
        repair_adapter_hashes(a)
        raw=r.Record.of(edited)
        def observe(raw=raw,tag=tag):
            data=raw.wire();adapter=r.Record.of(data['adapter']);aa=adapter.wire()
            validation=recovery.validate(aa['source'],aa['binding'],r.Record.of(aa['question']),adapter)
            constructed=workspace.snapshot(adapter,validation,data['children'])
            _,failure=workspace.checked_snapshot(raw)
            cards=workspace.cards(raw,expanded=(True,)*len(workspace.CARDS)).wire()
            built_cards=workspace.cards(constructed,expanded=(True,)*len(workspace.CARDS)).wire()
            c=change.wire();c['after']=data
            return dict(saved=brief(failure),cards=brief(cards['result']),current=workspace.current(raw),
                constructed=brief(constructed.wire()['answer']),constructed_cards=brief(built_cards['result']),
                scope_tag=failure.wire()['scope']['original_effect_plan_provenance']['channels']['audit']['id'],
                original_plan_retained=constructed.wire()['adapter']['provenance']['zal-effect-plan.json']==aa['provenance']['zal-effect-plan.json'],
                receipt_preserved=constructed.wire()['children'][0]['legacy_receipt']==s['children'][0]['legacy_receipt'],
                stage={k:stage_mutant(workspace,r.Record.of(c),change)[k] for k in ('status','obligation')})
        unresolved=dict(result='unknown',attempt_status='unresolved dependency',reason='search incomplete',obligation='adapter.validate')
        rows.append(row('B81-provenance-exponent-'+label,dict(saved=INVALID,cards=INVALID,current=False,
            constructed=unresolved,constructed_cards=unresolved,scope_tag=dict(schema='zal/rejected-number/1',value=tag),
            original_plan_retained=True,receipt_preserved=True,stage=dict(status='refused',obligation='admission.evidence')),observe))
    return rows


def routing_controls(snapshots,change):
    rows=[];s=snapshots['candidate-D'].wire();a=r.Record.of(s['adapter']);v=r.Record.of(s['validation'])
    for label,literal,tag in (('positive','1e309','+infinity'),('negative','-1e309','-infinity')):
        for field in ('child','request'):
            children=copy.deepcopy(s['children'])
            if field=='child':
                children[0]['solver_seconds']=json.loads(literal)
                request=dict(question='unrestricted eventual delivery',retries='unrestricted',horizon=None)
                reason='outside every admitted cell'
            else:
                request=dict(question='refund instruction recovery',horizon=json.loads(literal))
                reason='not implemented'
            def observe(children=children,request=request,field=field):
                snap=workspace.snapshot(a,v,children,request=request);saved=snap.wire()
                cards=workspace.cards(snap,expanded=(True,)*len(workspace.CARDS)).wire()
                c=workspace.review_change(snapshots['base-D'],snap,snapshots['candidate-D'],snapshots['candidate-N'])
                return dict(snapshot={k:saved['answer'][k] for k in ('result','attempt_status','reason')},
                    cards={k:cards['result'][k] for k in ('result','attempt_status','reason')},
                    retained_tag=saved['children'][0]['solver_seconds'] if field=='child' else saved['request']['horizon'],
                    current=workspace.current(snap),serializable=r.encode(saved)==snap.raw,
                    receipt_preserved=saved['children'][0]['legacy_receipt']==s['children'][0]['legacy_receipt'],
                    stage=staged(workspace,c))
            unsupported=dict(result='unsupported',attempt_status=None,reason=reason)
            rows.append(row('B81-routing-'+field+'-exponent-'+label,dict(snapshot=unsupported,cards=unsupported,
                retained_tag=dict(schema='zal/rejected-number/1',value=tag),current=False,serializable=True,
                receipt_preserved=True,stage=dict(status='refused',obligation='admission.evidence')),observe))
    return rows


def run(snapshots, change, out, packet):
    rows=[];s=snapshots['candidate-D'].wire();a=r.Record.of(s['adapter']);v=r.Record.of(s['validation'])
    children=recovery.check_children(a,out/'zero-work',limits={**recovery.LEGACY_LIMITS.wire(),'max_work':0},seconds=recovery.SOLVER_SECONDS)
    paths=(('solver_seconds',),('accounting','observed','solver_seconds'),
           ('accounting','wall_seconds'),('accounting','cpu_seconds'),
           ('accounting','search_work','compiler'),('accounting','search_work','solver'),
           ('accounting','observed','max_states'),('accounting','observed','max_edges'))
    for path in paths:
        for label,literal in (('positive','1e309'),('negative','-1e309'),('finite-range-refusal','1e308')):
            edited=copy.deepcopy(children);node=edited[0]
            for key in path[:-1]:node=node[key]
            node[path[-1]]=json.loads(literal)
            def observe(edited=edited):
                parent=recovery.close_parent(a,v,edited)
                single=recovery.normalize_case(a,v,0,edited[0]['legacy_receipt'].encode('ascii'),
                    accounting=edited[0]['accounting'],solver_seconds=edited[0]['solver_seconds'])
                snap=workspace.snapshot(a,v,edited);saved=snap.wire()
                raw=copy.deepcopy(s);raw['children']=edited
                hostile=r.Record(boundary_wire(raw))
                cards=workspace.cards(snap,expanded=(True,)*len(workspace.CARDS)).wire()
                raw_cards=workspace.cards(hostile,expanded=(False,)*len(workspace.CARDS)).wire()
                contrast=workspace.review_change(snapshots['base-D'],snap,snapshots['candidate-D'],snapshots['candidate-N'])
                return dict(parent=brief(parent),single=brief(single),snapshot=brief(saved['answer']),
                    cards=brief(cards['result']),saved_cards=brief(raw_cards['result']),
                    serializable=r.encode(saved)==snap.raw,current=workspace.current(snap),saved_current=workspace.current(hostile),
                    receipt_preserved=saved['children'][0]['legacy_receipt']==children[0]['legacy_receipt'] and
                        parent.wire()['legacy_receipts'][0]['sha256']==children[0]['legacy_sha256'],
                    stage=staged(workspace,contrast))
            # Finite 1e308 is legal timing metadata, but invalid for integer counts
            # and for the route's solver allowance. Exponent refusals cover all.
            if label=='finite-range-refusal' and path[-1] in ('wall_seconds','cpu_seconds'):
                continue
            if label=='finite-range-refusal' and path==('accounting','observed','solver_seconds'):
                continue
            expected=dict(parent=INVALID,single=INVALID,snapshot=INVALID,cards=INVALID,saved_cards=INVALID,
                serializable=True,current=False,saved_current=False,receipt_preserved=True,
                stage=dict(status='refused',obligation='admission.evidence'))
            rows.append(row('B81-'+'-'.join(path)+'-'+label,expected,observe))
    for label,replacement in aggregate_values():
        edited=copy.deepcopy(children)
        edited[0]=mutate(edited[0],('accounting','search_work'),'aggregate-'+label,replacement)
        expected_result=BUDGET if label=='limit-integer' else INVALID
        def observe(edited=edited):
            parent=recovery.close_parent(a,v,edited)
            single=recovery.normalize_case(a,v,0,edited[0]['legacy_receipt'].encode('ascii'),
                accounting=edited[0]['accounting'],solver_seconds=edited[0]['solver_seconds'])
            snap=workspace.snapshot(a,v,edited)
            contrast=workspace.review_change(snapshots['base-D'],snap,snapshots['candidate-D'],snapshots['candidate-N'])
            return dict(parent=brief(parent),single=brief(single),snapshot=brief(snap.wire()['answer']),
                cards=brief(workspace.cards(snap,expanded=(True,)*len(workspace.CARDS)).wire()['result']),
                receipt_preserved=parent.wire()['legacy_receipts'][0]['sha256']==children[0]['legacy_sha256'],
                stage=staged(workspace,contrast))
        rows.append(row('B82-search-work-'+label,dict(parent=expected_result,single=expected_result,snapshot=expected_result,
            cards=expected_result,receipt_preserved=True,stage=dict(status='refused',obligation='admission.evidence')),observe))
    # Second declared aggregate: grant expiry = issuance + lifetime. Its existing
    # admission guard already checks the sum. Exercise exact integer/real forms
    # and overflow on the actual staging path, with a matching bound approval.
    host,grant,approval=stage_fixture(workspace,change)
    maximum=int(r.MAX_FINITE_REAL)
    for label,replacement in aggregate_values():
        values=mutate({},('work',),'aggregate-'+label,replacement)['work']
        g=grant.wire();g.update(issued_at=values['compiler'],lifetime=values['solver'])
        active=r.Record(boundary_wire(g));h=replace(host,now=g['issued_at'],previous_clock=g['issued_at'])
        ap=approval.wire();ap['binding']=workspace.approval_binding(change,active,h.principal)
        ap['recorded_at']=h.now
        approved=r.Record(boundary_wire(ap))
        expected=dict(status='staged',obligation='admission.stage') if label.startswith('limit-') else dict(status='refused',obligation='admission.lifetime_or_clock')
        # Binary64 rounds (max-1)+1 and (max)+1 to max. The real representation
        # has a finite admitted decoded expiry; exact integers distinguish them.
        if label in ('limit-real','limit-exponent','past-real','past-exponent'):
            expected=dict(status='refused',obligation='admission.expired')
        rows.append(row('B82-grant-expiry-'+label,expected,
            lambda active=active,approved=approved,h=h:{k:workspace.stage(change,active,approved,h).wire()[k] for k in ('status','obligation')}))
    for label,value in (('zero',0),('fraction',0.5),('limit',recovery.SOLVER_SECONDS)):
        edited=copy.deepcopy(s['children']);edited[0]['solver_seconds']=value
        rows.append(row('B81-legal-'+label,dict(result='holds',current=True),
            lambda edited=edited:dict(result=workspace.snapshot(a,v,edited).wire()['answer']['result'],
                                     current=workspace.current(workspace.snapshot(a,v,edited)))))
    rows+=provenance_controls(snapshots,change)
    rows+=routing_controls(snapshots,change)
    (out/'repair8-results.json').write_bytes(r.encode(rows))
    return rows
