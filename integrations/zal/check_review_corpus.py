"""Historical review defect corpus. Caller holds the heavy lane; no network."""
import argparse
import copy
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import traceback
from unittest.mock import patch

import refund_recovery as recovery
import review_workspace as workspace
import results as r
from test_review_workspace import build_snapshots


INVALID = dict(result='unknown', attempt_status='invalid or stale evidence',
               reason='search incomplete', obligation='results.binding')
EMISSION = dict(accepted=False, obligation='adapter.emission',
                attempt_status='candidate-rejected', reason='certificate rejected')


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def answer(value):
    value = value.wire() if isinstance(value, r.Record) else value
    return dict(**{k: value[k] for k in ('result', 'attempt_status', 'reason')},
                obligation=value['obligations'][0]['name'])


def staged(ws, change):
    host = ws.Host('mechanical corpus principal', r.digest(change.wire()['before']['context']),
                   110, 110, frozenset())
    grant = ws.grant(principal=host.principal, base_revision=host.base_revision,
        classes=change.wire()['consequences']['classes'], effects=change.wire()['consequences']['effects'],
        issued_at=100, lifetime=20, revocation_id='corpus-mechanical-grant')
    approval = ws.host_review(change, grant, host, response='approved', review_id='mechanical-not-human')
    value = ws.stage(change, grant, approval, host).wire()
    return {k: value[k] for k in ('status', 'obligation')}


def run(snapshots, out, packet, *, rec=recovery, ws=workspace):
    """Re-express each retained attack without obsolete probe assertions/paths.

    The original scripts and all evidence stay intact. Each row names its exact
    attack source and public invocation. Historical failures are observations,
    never a substitute for the registered required result.
    """
    rows = []
    layout = (False,) * len(ws.CARDS)
    base, good, negative = [snapshots[k] for k in ('base-D', 'candidate-D', 'candidate-N')]
    s = good.wire(); a = r.Record.of(s['adapter']); v = r.Record.of(s['validation'])
    change = ws.review_change(base, good, good, negative)

    def record(name, origin, invocation, expected, function):
        try:
            observed = function()
        except Exception as error:
            observed = dict(escaped_exception=type(error).__name__, detail=str(error))
        row = dict(id='CORPUS-'+name, origin=origin, invocation=invocation,
                   expected=expected, observed=observed, matched=r.encode(expected)==r.encode(observed))
        rows.append(row)

    def display(snap, c=None):
        return answer(ws.cards(snap, expanded=layout, change=c).wire()['result'])

    def child_mutation(name, mutation, expected=INVALID, origin='build-review-1-probes/probe_boundaries.py'):
        children = copy.deepcopy(s['children']); mutation(children[0])
        record(name, origin, 'refund_recovery.close_parent', expected,
               lambda: answer(rec.close_parent(a, v, children)))
        return children

    def change_mutation(name, c, shown=good, origin='build-review-3-probes/new_probes.py'):
        record(name+'-cards', origin, 'review_workspace.cards', INVALID, lambda: display(shown, c))
        record(name+'-stage', origin, 'review_workspace.stage',
               dict(status='refused', obligation='admission.evidence'), lambda: staged(ws, c))

    forged = snapshots['safety-N'].wire(); forged['context']['formula'] = rec.FORMULA
    forged = r.Record.of(forged)
    record('context-cards', 'build-review-1-probes/probe_boundaries.py', 'review_workspace.cards',
           INVALID, lambda: display(forged))
    c = ws.review_change(negative, forged, negative)
    record('context-stage', 'build-review-1-probes/probe_boundaries.py', 'review_workspace.stage',
           dict(status='refused', obligation='admission.evidence'), lambda: staged(ws, c))
    for field in ('bytes', 'digest', 'report'):
        def mutate(child, field=field):
            if field == 'bytes': child['legacy_receipt'] = '{}\n'
            elif field == 'digest': child['legacy_sha256'] = r.digest(b'{}\n')
            else: child['report']['model_revision'] = 'another revision'
        child_mutation('receipt-'+field, mutate)
    for label, name, mutate in (
        ('cached-answer', 'candidate-N', lambda d: d['answer'].update(result='holds')),
        ('erased-premise', 'candidate-D', lambda d: d['answer']['scope']['assumptions'].remove(
            'public amount before action; isolated recovery case'))):
        data = snapshots[name].wire(); mutate(data); forged = r.Record.of(data)
        record(label, 'build-review-2-probes/probe_new_boundaries.py', 'review_workspace.cards',
               INVALID, lambda forged=forged: display(forged))
    child_mutation('boolean-report', lambda c: c['report']['packet']['certificate']['winning'].__setitem__(0,False),
                   origin='build-review-2-probes/probe_new_boundaries.py')
    for label in ('stale-subject', 'missing-strategy'):
        children = copy.deepcopy(s['children']); report = children[0]['report']
        if label == 'stale-subject': report['model_revision'] = 'another revision'
        else: report['packet']['certificate']['strategy'] = []
        raw = r.encode(report)
        children[0].update(legacy_receipt=raw.decode('ascii'), legacy_sha256=r.digest(raw))
        expected = dict(result='unknown', attempt_status='invalid or stale evidence' if label=='stale-subject' else 'candidate-rejected',
            reason='search incomplete' if label=='stale-subject' else 'certificate rejected',
            obligation='observation_game.verify' if label=='stale-subject' else 'arena_check.safety')
        for route in ('parent','case'):
            record(label+'-'+route, 'build-review-1-probes/probe_boundaries.py',
                'refund_recovery.'+('close_parent' if route=='parent' else 'normalize_case'), expected,
                lambda route=route: answer(rec.close_parent(a,v,children) if route=='parent' else rec.normalize_case(a,v,0,raw)))
    for label, raw, report in (('invalid-json', b'{\n', None), ('array', b'[]\n', []), ('null', b'null\n', None),
                             ('nested', (packet/'reviews/build-review-3-probes/nested-json.receipt').read_bytes(), None),
                             ('deep-nested', (packet/'reviews/build-review-3-probes/decoder-recursion.receipt').read_bytes(), None)):
        children=copy.deepcopy(s['children']); children[0].update(legacy_receipt=raw.decode('ascii'),legacy_sha256=r.digest(raw),report=report)
        for route in ('parent','case'):
            record(label+'-'+route, 'build-review-2-probes/probe_new_boundaries.py' if label in ('invalid-json','array','null') else 'build-review-3-probes/followup_probes.py',
                'refund_recovery.'+('close_parent' if route=='parent' else 'normalize_case'), INVALID,
                lambda route=route: answer(rec.close_parent(a,v,children) if route=='parent' else rec.normalize_case(a,v,0,raw)))
    # Source copies preserve the actual semantic plants, including regenerated bindings.
    for label, filename, receiver in (('terminal','refund_recovery_terminal_mutant.py','D'),
                                      ('lead-successor','lead_successor_mutant.py','N')):
        module=load('corpus_'+label.replace('-','_'),packet/'reviews/build-review-1-probes'/filename)
        q=rec.question(receiver=receiver); candidate=module.produce(s['adapter']['source'],s['adapter']['binding'],q)
        record(label,'LEAD-CHECK.md' if label=='lead-successor' else 'build-review-1-probes/probe_boundaries.py',
            'refund_recovery.validate',dict(accepted=False,obligation='adapter.successors',attempt_status='candidate-rejected',reason='certificate rejected'),
            lambda: {k:rec.validate(s['adapter']['source'],s['adapter']['binding'],q,candidate).wire()[k] for k in EMISSION})
    for label, review, filename in (('shared-lowering',1,'app_effects_plan_mutant.py'),('witness',2,'app_effects_witness_mutant.py')):
        module=load('corpus_'+label.replace('-','_'),packet/f'reviews/build-review-{review}-probes'/filename)
        q=rec.question(receiver='D')
        with patch.object(rec,'app_effects',module):
            candidate=rec.produce(s['adapter']['source'],s['adapter']['binding'],q)
            record(label+'-shared',f'build-review-{review}-probes/probe_'+('reference' if review==1 else 'new_boundaries')+'.py',
                'refund_recovery.validate (fault active)',EMISSION,
                lambda: {k:rec.validate(s['adapter']['source'],s['adapter']['binding'],q,candidate).wire()[k] for k in EMISSION})
        record(label+'-restored',f'build-review-{review}-probes/'+filename,'refund_recovery.validate (producer restored)',EMISSION,
            lambda: {k:rec.validate(s['adapter']['source'],s['adapter']['binding'],q,candidate).wire()[k] for k in EMISSION})
    forged=change.wire()
    forged['consequences']['old_claim']['result']['result']='holds'
    forged['consequences']['old_reasked']['result']='refuted'
    forged['consequences']['changes']['effects']['receiver_contrast']['result']='holds'
    change_mutation('cached-comparison',r.Record.of(forged))
    record('unrelated-change','build-review-3-probes/new_probes.py','review_workspace.cards',INVALID,
           lambda: display(negative,change))
    # Execute the exact one-statement producer plant against this version, then
    # restore the ordinary consumer before display/admission.
    text=Path(ws.__file__).read_text(); needle='    added = [effect for effect in new_effects if effect not in old_effects]'
    if text.count(needle)!=1: raise AssertionError('effect plant no longer has an exact application')
    mutant_path=out/'effect_omission_mutant.py'; mutant_path.write_text(text.replace(needle,'    added = []'))
    module=load('corpus_effect_omission',mutant_path); module.recovery=rec
    change_mutation('effect-omission',module.review_change(base,good,good,negative))
    c=ws.review_change(base,good,good,snapshots['perfect-N'])
    change_mutation('perfect-contrast',c,origin='build-review-3-probes/contrast_probe.py')
    for label, mutate in (('child-amount-boolean',lambda c:c.update(amount=True)),
                          ('child-amount-missing',lambda c:c.pop('amount'))):
        children=child_mutation(label,mutate,origin='build-review-3-probes/new_probes.py')
        record(label+'-snapshot','build-review-3-probes/new_probes.py','review_workspace.snapshot',INVALID,
               lambda: answer(ws.snapshot(a,v,children).wire()['answer']))
        forged=good.wire(); forged['children']=children; forged=r.Record.of(forged)
        record(label+'-cards','build-review-3-probes/followup_probes.py','review_workspace.cards',INVALID,
               lambda: display(forged))
        modified=change.wire(); modified['after']=forged.wire()
        record(label+'-stage','build-review-3-probes/followup_probes.py','review_workspace.stage',
               dict(status='refused',obligation='admission.evidence'),lambda:staged(ws,r.Record.of(modified)))
    for label in ('adapter-count-boolean','plan-id-collision'):
        candidate=a.wire()
        if label=='adapter-count-boolean': candidate['cases'][0]['counts']['unknown1']=True
        else:
            plan=json.loads(candidate['provenance']['zal-effect-plan.json'])
            plan['channels']['payment']['id']=plan['channels']['audit']['id']
            plan['channels']['payment']['payload'][0]['field']=plan['channels']['audit']['payload'][0]['field']
            candidate['provenance']['zal-effect-plan.json']=json.dumps(plan,indent=2)+'\n'
            mapping=json.loads(candidate['provenance']['zal-source-map.json'])
            mapping['effect_plan_sha256']=r.digest(candidate['provenance']['zal-effect-plan.json'].encode())
            candidate['provenance']['zal-source-map.json']=json.dumps(mapping,indent=2)+'\n'
        candidate=r.Record.of(candidate); q=r.Record.of(s['adapter']['question'])
        record(label,'build-review-3-probes/new_probes.py','refund_recovery.validate',
            {**EMISSION,'obligation':'adapter.step_count' if label=='adapter-count-boolean' else 'adapter.emission'},
            lambda: {k:rec.validate(s['adapter']['source'],s['adapter']['binding'],q,candidate).wire()[k] for k in EMISSION})
    def compact_cards():
        data=ws.cards(good,expanded=layout,change=change).wire()
        def heavy(value):
            if type(value) is dict:
                return bool(set(value) & {'old_ordered_plan','zal-original.zal','compilation','winning','source_tuple'}) or any(heavy(v) for v in value.values())
            return type(value) is list and any(heavy(v) for v in value)
        return dict(full_evidence_hidden=not heavy([card['summary'] for card in data['cards']]))
    record('collapsed-evidence','build-review-1-probes/probe_boundaries.py; REVIEW-BUILD-1.md BR-5',
           'review_workspace.cards',dict(full_evidence_hidden=True),compact_cards)
    (out/'corpus-results.json').write_bytes(r.encode(rows))
    return rows


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--packet',required=True,type=Path)
    parser.add_argument('--out',required=True,type=Path)
    parser.add_argument('--historical',action='store_true')
    args=parser.parse_args(); args.out.mkdir()
    snapshots=build_snapshots(args.out/'scenarios')
    rec,ws=recovery,workspace
    if args.historical:
        modules=[]
        for name in ('refund_recovery','review_workspace'):
            path=args.out/(name+'_a463db07.py')
            path.write_bytes(subprocess.check_output(['git','-C',str(recovery.ROOT),'show','a463db07:integrations/zal/'+name+'.py']))
            modules.append(load('original_'+name,path))
        rec,ws=modules; rec.ROOT=recovery.ROOT; ws.recovery=rec
        snapshots={name:ws.snapshot(r.Record.of(s.wire()['adapter']),
            rec.validate(s.wire()['adapter']['source'],s.wire()['adapter']['binding'],r.Record.of(s.wire()['adapter']['question']),r.Record.of(s.wire()['adapter'])),
            s.wire()['children']) for name,s in snapshots.items()}
    rows=run(snapshots,args.out,args.packet,rec=rec,ws=ws)
    if args.historical:
        inventory={str(p.relative_to(args.packet)):r.digest(p.read_bytes()) for review in (1,2,3)
            for p in sorted((args.packet/f'reviews/build-review-{review}-probes').rglob('*')) if p.is_file()}
        corpus=dict(schema='zal/review-regression-corpus/1',date='2026-11-06',original_revision='a463db07',
            historical_command='python3 -B repo/integrations/zal/check_review_corpus.py --historical --packet packet --out FRESH_DIRECTORY',
            scope='Original recovery/workspace modules from git; unchanged parser/game/result semantics and fresh model receipts. Historical observations are scoped to the named invocations.',
            retained_reproducers=inventory,registration_exceptions=[],
            controls=[{**{k:row[k] for k in ('id','origin','invocation','expected')},'original_outcome':row['observed']} for row in rows])
        (args.packet/'REGRESSION-CORPUS.json').write_text(json.dumps(corpus,indent=2)+'\n')
    for row in rows:
        if not row['matched']: print(r.encode(row).decode(),end='')
    print(f"Corpus: {sum(row['matched'] for row in rows)}/{len(rows)} matched registration")
    return 0 if args.historical or all(row['matched'] for row in rows) else 1


if __name__=='__main__':
    raise SystemExit(main())
