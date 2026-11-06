"""Fifth appended replay section: recursive envelope differential and result matrix.

Caller holds the heavy lane. Sizes are measured inventories, never search caps.
Historical validators are loaded from Git exactly as in check_review_corpus.
"""
import argparse
import copy
import gzip
from contextlib import ExitStack
import json
import re
from pathlib import Path
import subprocess
import time
from unittest.mock import patch

import behavior
import observation_game as game
import observations
import refund_recovery as recovery
import review_workspace as workspace
import results as r
from check_review_corpus import load, staged
from check_review_repairs4 import row, plan_adapter
from test_review_workspace import build_snapshots, retry_change

KINDS=('delete','other-type','same-type')


def fields(value, path=()):
    """Every dictionary field, including dictionaries in every list position."""
    if type(value) is dict:
        for key in sorted(value):
            yield path+(key,), value[key]
            yield from fields(value[key],path+(key,))
    elif type(value) is list:
        for index,item in enumerate(value):
            yield from fields(item,path+(index,))


# Boundary representatives are semantic input classes, not search limits.
# 10**309 is beyond finite binary64; both Boolean values are distinct JSON types.
BOUNDARIES=(('huge',10**309),('huge-negative',-(10**309)),('negative',-1),
            ('fractional',0.5),('true',True),('false',False),('non-number','not a number'))
JSON_PATH='@json'


def numeric_boundary(value, path, envelope):
    """Named route bounds, shared metadata magnitude, or exact source value.

    Other numeric leaves assert an exact source/certificate identity; their
    baseline value is the semantic boundary, not an invented operational cap.
    Real/exponent literals are decoded exactly as at the public Python/JSON API.
    Above binary64 they become nonfinite; adjacent huge reals may round together.
    """
    if len(path)>=3 and path[-3]=='ranks' and path[-1]==1 and 'certificate' in path:
        # arena_check.safety: witness ranks need not be solver-minimal. Their
        # declared inclusive upper bound is len(owners), with edge-decrease
        # obligations checked independently. Nodes use knowledge states for a
        # partial-observation packet and concrete states otherwise.
        index=path.index('certificate');packet=envelope
        for part in path[:index]:
            packet=json.loads(packet) if part==JSON_PATH else packet[part]
        knowledge=packet['knowledge']
        return len(knowledge['nodes'] if knowledge is not None else packet['game']['nodes'])
    if len(path) > 1 and path[-2] == 'limits' and path[-1] in recovery.LEGACY_LIMITS.wire():
        return recovery.LEGACY_LIMITS.wire()[path[-1]]
    if path[-1] == 'solver_seconds' and 'observed' not in path:
        return recovery.SOLVER_SECONDS
    if 'accounting' in path:
        return int(r.MAX_FINITE_REAL)
    return value


def range_values(limit):
    for label, value in (('limit', limit), ('past', limit + 1)):
        yield label+'-integer', value
        for form, suffix in (('real', '.0'), ('exponent', 'e0')):
            yield label+'-'+form, dict(json_number=str(value)+suffix)
    yield 'overflow-integer', 10**309
    yield 'overflow-negative-integer', -(10**309)
    yield 'overflow-exponent', dict(json_number='1e309')
    yield 'overflow-negative-exponent', dict(json_number='-1e309')


def boundary_wire(value, *, indent=None):
    """Test transport of valid JSON real tokens, never bare Infinity/NaN.

    This encoder is only a hostile-input transport. Canonical result encoding
    stays strict. Quoted strings (especially receipt bytes) are untouched.
    """
    raw=json.dumps(value, sort_keys=True, ensure_ascii=True, indent=indent,
                   separators=(',', ':') if indent is None else None)
    raw=re.sub(r'("(?:\\.|[^"\\])*")|(-?Infinity|NaN)',
        lambda match: match[1] if match[1] is not None else
        {'Infinity':'1e309','-Infinity':'-1e309','NaN':'1e309'}[match[2]], raw)
    return (raw+'\n').encode('ascii')


def deep_fields(value,path=()):
    """Include numeric list positions and retained, serialized JSON artifacts."""
    if type(value) is dict:
        for key in sorted(value):
            child=value[key];nested=path+(key,)
            yield nested,child
            yield from deep_fields(child,nested)
    elif type(value) is list:
        for index,child in enumerate(value):
            nested=path+(index,)
            yield nested,child
            yield from deep_fields(child,nested)
    elif type(value) is str and path and type(path[-1]) is str and (
        path[-1].endswith('.json') or path[-1]=='legacy_receipt'):
        try: decoded=json.loads(value)
        except ValueError:return
        yield from deep_fields(decoded,path+(JSON_PATH,))


def mutation_inventory(name,value):
    # The protected inventory remains the exact prefix, in its original order.
    entries=[('DIFF',path,item,kind,None) for path,item in fields(value) for kind in KINDS]
    entries += [('EMBED',path,item,kind,None) for path,item in deep_fields(value)
                if JSON_PATH in path and type(path[-1]) is str for kind in KINDS]
    entries += [('BOUNDARY',path,item,'boundary-'+label,replacement)
                for path,item in deep_fields(value) if type(item) in (int,float)
                for label,replacement in BOUNDARIES]
    entries += [('RANGE',path,item,'range-'+label,replacement)
                for path,item in deep_fields(value) if type(item) in (int,float)
                for label,replacement in range_values(numeric_boundary(item,path,value))]
    # Declared accounting aggregate: compiler + solver work. Each component is
    # independently legal at the integer exact-limit and one-past-sum boundary.
    entries += [('AGGREGATE',path,item,'aggregate-'+label,replacement)
                for path,item in deep_fields(value) if path[-1]=='search_work' and type(item) is dict
                for label,replacement in aggregate_values()]
    return entries


def aggregate_values():
    maximum=int(r.MAX_FINITE_REAL)
    for label,total in (('limit',maximum),('past',maximum+1)):
        for form in ('integer','real','exponent'):
            compiler=total-1
            if form!='integer':compiler=dict(json_number=str(compiler)+('.0' if form=='real' else 'e0'))
            yield label+'-'+form,dict(compiler=compiler,solver=1)
    for label,literal in (('overflow','1e309'),('overflow-negative','-1e309')):
        yield label,dict(compiler=dict(json_number=literal),solver=1)


def mutation_id(name,prefix,path,kind):
    return prefix+'-'+name+'/'+path_name(path)+'/'+kind


def path_name(path):
    return '/'.join(str(p) for p in path)


def mutate(value,path,kind,replacement):
    # Envelopes contain JSON data only. Decoding canonical bytes gives a fresh
    # owned tree without deepcopy's per-object dispatch across the large change.
    if kind.startswith(('range-','aggregate-')):
        def decode(item):
            if type(item) is dict:
                return json.loads(item['json_number']) if set(item)=={'json_number'} else {k:decode(v) for k,v in item.items()}
            return item
        replacement=decode(replacement)
    if JSON_PATH in path:
        tree=json.loads(value) if type(value) is bytes else json.loads(r.encode(value))
        def edit(node,parts):
            part=parts[0]
            if part==JSON_PATH:
                inner=edit(json.loads(node),parts[1:])
                return (boundary_wire(inner,indent=2).decode('ascii') if kind.startswith(('range-','aggregate-')) else json.dumps(inner,indent=2)+'\n')
            if len(parts)==1:
                if kind=='delete':node.pop(part,None) if type(node) is dict else node.pop(part)
                else:node[part]=copy.deepcopy(replacement)
            else:node[part]=edit(node[part],parts[1:])
            return node
        return edit(tree,path)
    value=json.loads(value) if type(value) is bytes else json.loads(r.encode(value)); parent=value
    try:
        for part in path[:-1]: parent=parent[part]
        if kind=='delete': parent.pop(path[-1],None)
        else: parent[path[-1]]=copy.deepcopy(replacement)
    except (KeyError,TypeError,IndexError):
        # New schema fields have no historical parent. The historical envelope
        # stays as it was; this is recorded separately in the row.
        pass
    return value


def pools(snapshots, packet, extra=()):
    by_key={}; by_type={}
    fixtures=[snap.wire() for snap in snapshots.values()]+list(extra)
    manifest=json.loads((packet/'CONTROL-MANIFEST.json').read_text())
    fixtures += [json.loads((packet/entry['fixture_file']).read_text()) for entry in manifest['controls']]
    expanded=[]
    for fixture in fixtures:
        expanded.append(fixture)
        for path,value in fields(fixture):
            if type(path[-1]) is str and path[-1].endswith('.json') and type(value) is str:
                try: expanded.append(json.loads(value))
                except ValueError: pass
    for fixture in expanded:
        for path,value in fields(fixture):
            by_key.setdefault((path[-1],type(value)),{})[r.encode(value)]=value
            by_type.setdefault(type(value),{})[r.encode(value)]=value
    def ordered(items): return sorted(items.values(),key=lambda v:(len(r.encode(v)),r.encode(v)))
    return {k:ordered(v) for k,v in by_key.items()},{k:ordered(v) for k,v in by_type.items()}


def alternative(path,value,kind,pool):
    by_key,by_type=pool
    choices=(by_key.get((path[-1],type(value)),[])+by_type[type(value)] if kind=='same-type' else
             [v for t,values in by_type.items() if t is not type(value) for v in values])
    found=next((v for v in choices if r.encode(v)!=r.encode(value)),None)
    available=any(r.encode(v)!=r.encode(value) for v in choices)
    # JSON null is a singleton type; an identity control honestly records that
    # no different same-type value exists. Other singleton fixture types likewise.
    return (found if available else value),available


def repair_adapter_hashes(a):
    if type(a) is not dict: return
    files=a.get('provenance')
    if type(files) is dict:
        try:
            mapping=json.loads(files['zal-source-map.json'])
            paths=dict(source='zal-original.zal',binding='zal-app-binding.json',project='project.zeno',
                policy='v2/policy.json',reference='tests/zal-authority-examples.txt',ui='ui.json',effect_plan='zal-effect-plan.json')
            for key,path in paths.items():
                if key+'_sha256' in mapping and type(files.get(path)) is str:
                    mapping[key+'_sha256']=r.digest(files[path].encode())
            files['zal-source-map.json']=json.dumps(mapping,indent=2)+'\n'
        except (ValueError,KeyError,TypeError): pass
    coverage=a.get('coverage')
    if type(coverage) is dict:
        if 'source_domain' in coverage and 'table' in a: coverage['source_domain']=r.digest(a['table'])
        if 'eligible_starts' in coverage and type(a.get('cases')) is list:
            try: coverage['eligible_starts']=[r.digest(c['source_tuple']) for c in a['cases']]
            except (KeyError,TypeError): pass


def repair_child_hashes(child,target):
    if type(child) is not dict: return
    try:
        # A report mutation changes the actual receipt too. A literal-byte
        # mutation is decoded when possible; malformed bytes remain malformed.
        if 'report' in target and 'report' in child and 'legacy_receipt' in child:
            child['legacy_receipt']=r.encode(child['report']).decode('ascii')
        elif 'legacy_receipt' in target and type(child.get('legacy_receipt')) is str:
            try: child['report']=observations.decode(child['legacy_receipt'].encode('ascii'))
            except (ValueError,TypeError): pass
        if 'legacy_sha256' in child and type(child.get('legacy_receipt')) is str:
            child['legacy_sha256']=r.digest(child['legacy_receipt'].encode('ascii'))
    except (ValueError,TypeError,UnicodeError): pass


def repair_snapshot_hashes(s,rec,target):
    if type(s) is not dict or type(s.get('adapter')) is not dict: return
    a=s['adapter'];repair_adapter_hashes(a)
    children=s.get('children')
    if type(children) is list:
        for index,child in enumerate(children):
            repair_child_hashes(child,target[target.index(index)+1:] if index in target else ())
    validation=s.get('validation')
    if type(validation) is dict:
        if 'candidate_sha256' in validation:validation['candidate_sha256']=r.digest(a)
        if 'question_sha256' in validation and 'question' in a:validation['question_sha256']=r.digest(a['question'])
    try:
        reports=[c['report'] for c in children]
        if not all(type(report) is dict for report in reports): reports=[]
        answer=s.get('answer')
        if type(answer) is dict and 'bindings' in answer:
            answer['bindings']=rec.bindings(r.Record.of(a),reports)
        if type(answer) is dict and type(answer.get('legacy_receipts')) is list:
            answer['legacy_receipts']=[dict(sha256=r.digest(c['legacy_receipt'].encode('ascii')),
                bytes=len(c['legacy_receipt'].encode('ascii'))) for c in children]
    except (ValueError,KeyError,TypeError,AttributeError,UnicodeError):pass


def repair_change_hashes(c,rec,target):
    if type(c) is not dict:return
    for key in ('before','after','old_reasked','receiver_contrast'):
        repair_snapshot_hashes(c.get(key),rec,target[1:] if target and target[0]==key else ())
    try:
        before,after=r.digest(c['before']),r.digest(c['after'])
        audit=c.get('audit')
        if type(audit) is dict:
            if 'previous_snapshot' in audit:audit['previous_snapshot']=before
            if 'candidate_snapshot' in audit:audit['candidate_snapshot']=after
        consequence=c.get('consequences')
        if type(consequence) is dict:
            for key,val in (('before_sha256',before),('after_sha256',after)):
                if key in consequence:consequence[key]=val
            inv=consequence.get('invalidation')
            if type(inv) is dict:
                if 'retained_before' in inv:inv['retained_before']=before
                if 'retained_after' in inv:inv['retained_after']=after
            for key,snapkey in (('new_claim','after'),('old_reasked','old_reasked')):
                if type(consequence.get(key)) is dict and 'bindings' in consequence[key]:
                    consequence[key]['bindings']=c[snapkey]['answer']['bindings']
            contrast=consequence.get('changes',{}).get('effects',{}).get('receiver_contrast')
            if type(contrast) is dict and 'bindings' in contrast:
                contrast['bindings']=c['receiver_contrast']['answer']['bindings']
    except (ValueError,KeyError,TypeError):pass


def historical(out,snapshots):
    modules=[]
    for name in ('refund_recovery','review_workspace'):
        path=out/(name+'_a463db07.py')
        path.write_bytes(subprocess.check_output(['git','-C',str(recovery.ROOT),'show','a463db07:integrations/zal/'+name+'.py']))
        modules.append(load('sweep_original_'+name,path))
    rec,ws=modules;rec.ROOT=recovery.ROOT;ws.recovery=rec
    original={}
    for name,snap in snapshots.items():
        s=snap.wire();a=r.Record.of(s['adapter'])
        v=rec.validate(s['adapter']['source'],s['adapter']['binding'],r.Record.of(s['adapter']['question']),a)
        original[name]=ws.snapshot(a,v,s['children'])
    return rec,ws,original


def envelopes(snapshots,ws,accounting=None):
    good=snapshots['candidate-D'].wire()
    child=copy.deepcopy(good['children'][0])
    if accounting is not None: child['accounting']=accounting
    return dict(plan=json.loads(good['adapter']['provenance']['zal-effect-plan.json']),snapshot=good,
        change=ws.review_change(snapshots['base-D'],snapshots['candidate-D'],snapshots['candidate-D'],snapshots['candidate-N']).wire(),
        child=child,report=good['children'][0]['report'])


def stage_fixture(ws,baseline):
    """Only the two genuine baseline approval inputs; no mutant is retained."""
    base=baseline.wire()
    host=ws.Host('mechanical sweep principal',r.digest(base['before']['context']),110,110,frozenset())
    grant=ws.grant(principal=host.principal,base_revision=host.base_revision,
        classes=sorted(ws.CHANGE_CLASSES),effects=base['consequences']['effects'],
        issued_at=100,lifetime=20,revocation_id='mechanical-sweep-grant')
    approval=ws.host_review(baseline,grant,host,response='approved',review_id='mechanical-not-human')
    return host,grant,approval


def stage_mutant(ws,c,baseline,prepared=None):
    """Invoke admission even when the mutant removes its context or cache.

    Host/grant come from the genuine fixture. Only derived approval identities
    are rebound; malformed input cannot be rejected by a fixture helper first.
    """
    host,grant,baseline_approval=prepared or stage_fixture(ws,baseline)
    approval=baseline_approval.wire()
    approval['binding']['change_sha256']=c.sha256
    value=c.wire()
    for key,field in (('before','base_meaning'),('after','candidate_meaning')):
        try:approval['binding'][field]=r.digest(value[key]['context'])
        except (KeyError,TypeError):pass
    result=ws.stage(c,grant,r.Record.of(approval),host).wire()
    return dict(accepted=result['status']=='staged',**{k:result[k] for k in ('status','obligation')})


def consume(envelope,value,rec,ws,baseline,target,baseline_change,prepared_stage=None, numeric=False):
    try:
        if envelope=='change':
            try:repair_change_hashes(value,rec,target)
            except ValueError:
                if not numeric:raise
            return stage_mutant(ws,r.Record(boundary_wire(value)) if numeric else r.Record.of(value),baseline_change,prepared_stage)
        good=baseline['candidate-D'].wire();a=r.Record.of(good['adapter']);v=r.Record.of(good['validation'])
        if envelope=='plan':
            if type(value) is dict and 'source_sha256' in value:value['source_sha256']=r.digest(good['adapter']['source'].encode())
            if numeric:
                data=a.wire();data['provenance']['zal-effect-plan.json']=boundary_wire(value,indent=2).decode('ascii')
                repair_adapter_hashes(data);candidate=r.Record(boundary_wire(data))
            else:candidate=plan_adapter(a,value)
            d=candidate.wire();ans=rec.validate(d['source'],d['binding'],r.Record.of(d['question']),candidate).wire()
            return dict(accepted=ans['accepted'],obligation=ans['obligation'])
        if envelope=='snapshot':
            try:repair_snapshot_hashes(value,rec,target)
            except ValueError:
                if not numeric:raise
            return dict(accepted=ws.current(r.Record(boundary_wire(value)) if numeric else r.Record.of(value)))
        children=copy.deepcopy(good['children'])
        if envelope=='report':
            children[0]['report']=value
            children[0]['legacy_receipt']=(boundary_wire(value) if numeric else r.encode(value)).decode('ascii')
            repair_child_hashes(children[0],('report',))
        else:
            children[0]=value;repair_child_hashes(children[0],target)
        ans=rec.close_parent(a,v,children).wire()
        return dict(accepted=ans['result'] in ('holds','refuted','holds-vacuously'),
                    result=ans['result'],attempt=ans['attempt_status'])
    except Exception as error:
        return dict(accepted=False,exception=type(error).__name__,detail=str(error))


def differential(snapshots,out,packet,selected=None,mutant_range=None):
    started=time.perf_counter();rows=[]
    original_rec,original_ws,original=historical(out,snapshots)
    case=snapshots['candidate-D'].wire()['adapter']['cases'][0]
    model=behavior.parse(case['model']);profile=game.parse_profile(case['profile'],model)
    _,accounting=recovery.measured_check(model,profile,limits=recovery.LEGACY_LIMITS.wire(),seconds=recovery.SOLVER_SECONDS)
    (out/'child-accounting-fixture.json').write_bytes(r.encode(accounting))
    now,old=envelopes(snapshots,workspace,accounting),envelopes(original,original_ws,accounting)
    now_change,old_change=r.Record.of(now['change']),r.Record.of(old['change'])
    pool=pools(snapshots,packet,(now,))
    counts={};accepted=[];regressions=[];exceptions=[];singletons=[]
    # Identities are measured once on a frozen source tree. Only exact baseline
    # validator calls are memoized; each different candidate invokes the checker.
    with ExitStack() as stack:
        # Historical lowering is deterministic on these exact source/binding
        # bytes. Cache only those reference calls, never a submitted mutant.
        # Return fresh mappings and replay ordinary lowering after the sweep.
        lower=recovery.app_effects.lower;references={};reference_hits=0
        for snap in snapshots.values():
            a=snap.wire()['adapter'];key=(a['source'],a['binding'])
            if key not in references:references[key]=r.Record.of(lower(*key))
        def reference(source,binding):
            nonlocal reference_hits
            if type(source) is str and type(binding) is str and (source,binding) in references:
                reference_hits+=1
                return references[(source,binding)].wire()
            return lower(source,binding)
        stack.enter_context(patch.object(recovery.app_effects,'lower',new=reference))
        identities=recovery.identities();checker_ids=observations.identities()
        stack.enter_context(patch.object(observations,'identities',new=lambda:checker_ids))
        real_digest=r.digest
        fixed=[(value,real_digest(value)) for value in (*identities,checker_ids)]
        def cached_digest(value):
            return next((digest for obj,digest in fixed if value is obj),None) or real_digest(value)
        stack.enter_context(patch.object(r,'digest',new=cached_digest))
        for rec,baseline in ((recovery,snapshots),(original_rec,original)):
            stack.enter_context(patch.object(rec,'identities',new=lambda:identities))
            validate=rec.validate;cache={}
            for snap in baseline.values():
                a=r.Record.of(snap.wire()['adapter']);d=a.wire();q=r.Record.of(d['question'])
                cache[(d['source'],d['binding'],q.raw,a.raw)]=validate(d['source'],d['binding'],q,a)
            def cached(source,binding,q,candidate,validate=validate,cache=cache):
                key=(source,binding,q.raw,candidate.raw)
                return cache[key] if key in cache else validate(source,binding,q,candidate)
            stack.enter_context(patch.object(rec,'validate',new=cached))
            # Replay is deterministic on this frozen source. Retain only exact
            # known baseline calls, with complete immutable argument bytes.
            # Different inputs always execute the original checker. Returning a
            # Record is immutable; mapping outputs are decoded into fresh values.
            close_parent=rec.close_parent;closures={}
            bind=rec.bindings;bound_values={}
            for snap in baseline.values():
                s=snap.wire();a=r.Record.of(s['adapter']);v=r.Record.of(s['validation'])
                closures[(a.raw,v.raw,r.encode(s['children']))]=close_parent(a,v,s['children'])
                reports=[c['report'] for c in s['children']]
                bound_values[(a.raw,r.encode(reports))]=r.Record.of(bind(a,reports))
                bound_values[(a.raw,r.encode([]))]=r.Record.of(bind(a,[]))
            def close_cached(a,v,children,close_parent=close_parent,closures=closures):
                try:key=(a.raw,v.raw if v is not None else None,r.encode(children))
                except ValueError:return close_parent(a,v,children)
                return closures[key] if key in closures else close_parent(a,v,children)
            def bound_cached(a,reports,bind=bind,bound_values=bound_values):
                key=(a.raw,r.encode(reports))
                return bound_values[key].wire() if key in bound_values else bind(a,reports)
            stack.enter_context(patch.object(rec,'close_parent',new=close_cached))
            stack.enter_context(patch.object(rec,'bindings',new=bound_cached))
        for ws,baseline in ((workspace,snapshots),(original_ws,original)):
            comparison_args=tuple(baseline[key] for key in ('base-D','candidate-D','candidate-D','candidate-N'))
            comparison_key=tuple(value.raw for value in comparison_args)
            for function_name in ('consequences','review_change'):
                function=getattr(ws,function_name)
                baseline_result=function(*comparison_args)
                def comparison_cached(before,after,reasked,contrast=None,function=function,
                                      key=comparison_key,value=baseline_result):
                    actual=tuple(item.raw if item is not None else None for item in (before,after,reasked,contrast))
                    return value if actual==key else function(before,after,reasked,contrast)
                stack.enter_context(patch.object(ws,function_name,new=comparison_cached))
            if hasattr(ws,'checked_snapshot'):
                checked=ws.checked_snapshot;checked_baselines={}
                for snap in baseline.values():
                    value,failure=checked(snap)
                    assert failure is None
                    checked_baselines[snap.raw]=r.Record.of(value)
                def checked_cached(snap,checked=checked,known=checked_baselines):
                    return (known[snap.raw].wire(),None) if snap.raw in known else checked(snap)
                stack.enter_context(patch.object(ws,'checked_snapshot',new=checked_cached))
            current=ws.current;current_baselines={s.raw:current(s) for s in baseline.values()}
            def current_cached(snap,current=current,known=current_baselines):
                return known[snap.raw] if snap.raw in known else current(snap)
            stack.enter_context(patch.object(ws,'current',new=current_cached))
        now_stage,old_stage=stage_fixture(workspace,now_change),stage_fixture(original_ws,old_change)
        for name in selected or now:
            for rec,ws,base,value,change in ((recovery,workspace,snapshots,now[name],now_change),(original_rec,original_ws,original,old[name],old_change)):
                baseline_result=consume(name,copy.deepcopy(value),rec,ws,base,(),change)
                assert baseline_result['accepted'], ('invalid baseline',name,rec.__name__,baseline_result)
            stream=(out/('differential-'+name+'.jsonl')).open('x',buffering=1)
            inventory=mutation_inventory(name,now[name]);counts[name]=dict(fields=len(list(fields(now[name]))),mutation_kinds=len(KINDS),mutants=len(inventory),boundary_mutants=sum(e[0]=='BOUNDARY' for e in inventory),embedded_mutants=sum(e[0]=='EMBED' for e in inventory),numeric_mutants=sum(e[0]=='RANGE' for e in inventory),aggregate_mutants=sum(e[0]=='AGGREGATE' for e in inventory))
            now_raw,old_raw=r.encode(now[name]),r.encode(old[name])
            start,stop=mutant_range or (0,counts[name]['mutants'])
            assert 0<=start<stop<=counts[name]['mutants'], 'invalid mutant range'
            print('Sweep '+name+': '+str(counts[name]),flush=True)
            for index,(prefix,path,value,kind,boundary) in enumerate(inventory):
                if not start<=index<stop:continue
                numeric=prefix in ('RANGE','AGGREGATE')
                replacement,available=((boundary,True) if prefix in ('BOUNDARY','RANGE','AGGREGATE') else (None,True) if kind=='delete' else alternative(path,value,kind,pool))
                label=name+'/'+path_name(path)+'/'+kind
                identity=mutation_id(name,prefix,path,kind)
                expected=dict(no_unregistered_acceptance=True,**({'typed_outcome':True} if numeric else {}))
                current=consume(name,mutate(now_raw,path,kind,replacement),recovery,workspace,snapshots,path,now_change,now_stage,numeric=numeric)
                historical_value=consume(name,mutate(old_raw,path,kind,replacement),original_rec,original_ws,original,path,old_change,old_stage,numeric=numeric)
                regression=not historical_value['accepted'] and current['accepted']
                # No blanket exception is permitted. Every exception must
                # identify this exact mutant and cite the registration.
                exception=None
                typed=not numeric or 'exception' not in current
                if regression or not typed:regressions.append(label)
                if current['accepted'] and historical_value['accepted']:accepted.append(label)
                if kind=='same-type' and not available:singletons.append(label)
                rows.append(dict(id=identity,expected=expected,inventory_index=index,inventory_kind=prefix,
                    observed=dict(no_unregistered_acceptance=not regression or exception is not None,**({'typed_outcome':typed} if numeric else {})),
                    matched=(not regression or exception is not None) and typed,field=path_name(path),envelope=name,mutation=kind,
                    replacement=replacement if kind!='delete' else None,same_type_alternative_available=available,
                    original=historical_value,current=current,registration_exception=exception))
                stream.write(r.encode(rows[-1]).decode())
            stream.close()
            (out/('differential-'+name+'.json')).write_bytes(r.encode([x for x in rows if x['envelope']==name]))
            print('Sweep '+name+' complete',flush=True)
        assert all(real_digest(obj)==digest for obj,digest in fixed), 'identity input changed during sweep'
        for key,value in references.items():
            assert r.Record.of(lower(*key))==value, 'historical reference output changed'
    assert r.encode(recovery.identities())==r.encode(identities), 'source changed during sweep'
    summary=dict(counts=counts,mutants=len(rows),mutant_range=mutant_range,defects=regressions,exceptions=exceptions,both_accept=accepted,
        original_reference_cache_hits=reference_hits,identical_reference_outputs_rechecked=True,
        singleton_same_type_controls=singletons,wall_seconds=time.perf_counter()-started,
        scope='Every recursive dictionary field in the five concrete envelopes; each list position retained. Hash-only targets are regenerated identity controls. Original alternatives come from registered scenario fixtures; null is a singleton type. Embedded JSON fields are also mutated. Every numeric leaf, including list positions and embedded JSON, receives the protected seven representatives plus exact source/route/metadata limits and one past, as integers and decoded JSON reals/exponents, and both overflow signs. Declared search-work aggregates receive exact-limit/one-past and overflow cases. Real tokens use ordinary JSON binary64 decoding; adjacent huge real literals can round to the same finite value. New numeric cases additionally require a typed product outcome.',
        historical_revision='a463db07',historical_scope='Original recovery/workspace modules from Git as in the corpus; unchanged parser, game and shared results dependencies; both baseline identities regenerated.')
    (out/'differential-summary.json').write_bytes(r.encode(summary))
    return rows,summary


def _result_matrix(snapshots,out,packet):
    rows=[];good=snapshots['candidate-D'];s=good.wire()
    a,v=r.Record.of(s['adapter']),r.Record.of(s['validation'])
    zero_children=recovery.check_children(a,out/'matrix-zero-work',
        limits={**recovery.LEGACY_LIMITS.wire(),'max_work':0},seconds=recovery.SOLVER_SECONDS)
    from test_refund_recovery import inputs as registered_inputs
    source=(packet/'fixtures/F-empty-model.zal').read_text()
    _, empty_binding=registered_inputs(True)
    empty=recovery.produce(source,empty_binding,r.Record.of(s['adapter']['question']))
    empty_v=recovery.validate(source,empty_binding,r.Record.of(s['adapter']['question']),empty)
    variants={}
    def add(name,snap,result,attempt=None,reason=None,obligations=()):
        variants[name]=dict(snapshot=snap,result=result,attempt=attempt,reason=reason,
                            obligations=list(obligations),settled=result in ('holds','holds-vacuously','refuted'))
    def altered_children(mutate,base=s['children']):
        children=copy.deepcopy(base)
        for child in children:
            mutate(child)
            child['legacy_receipt']=r.encode(child['report']).decode('ascii')
            child['legacy_sha256']=r.digest(child['legacy_receipt'].encode())
        return children
    verify=game.verify
    def checker(model,profile,report):
        if report.get('matrix_checker_failure'):
            raise RuntimeError('controlled matrix checker failure')
        return verify(model,profile,report)
    with patch.object(game,'verify',new=checker):
        add('holds',good,'holds')
        add('holds-vacuously',workspace.snapshot(empty,empty_v,[]),'holds-vacuously')
        add('refuted',snapshots['candidate-N'],'refuted')
        rejected=altered_children(lambda c:c['report']['packet']['certificate'].update(strategy=[]))
        add('unknown-candidate-rejected',workspace.snapshot(a,v,rejected),'unknown','candidate-rejected',
            'certificate rejected',('arena_check.safety',))
        failed=altered_children(lambda c:c['report'].update(matrix_checker_failure=True))
        add('unknown-checker-failure',workspace.snapshot(a,v,failed),'unknown','process or checker failure',
            'search incomplete',('observation_game.verify',))
        stale=altered_children(lambda c:c['report'].update(model_revision='stale matrix subject'))
        add('unknown-stale-evidence',workspace.snapshot(a,v,stale),'unknown','invalid or stale evidence',
            'search incomplete',('observation_game.verify',))
        missing=copy.deepcopy(zero_children)
        for child in missing: child.pop('accounting')
        add('unknown-missing-obligation',workspace.snapshot(a,v,missing),'unknown','missing obligation',
            'search incomplete',('results.budget_record',))
        add('unknown-unresolved-dependency',workspace.snapshot(a,None,s['children']),'unknown','unresolved dependency',
            'search incomplete',('adapter.validate',))
        add('unknown-budget',workspace.snapshot(a,v,zero_children),'unknown','budget','budget',('results.budget_record',))
        incomplete=altered_children(lambda c:c['report'].update(stop='search incomplete'),zero_children)
        add('unknown-search-incomplete',workspace.snapshot(a,v,incomplete),'unknown','search incomplete',
            'search incomplete',('observation_game.verify',))
        for name,request,reason in (
            ('unsupported-outside',dict(question='unrestricted eventual delivery',retries='unrestricted',horizon=None),'outside every admitted cell'),
            ('unsupported-unimplemented',dict(question='unimplemented matrix request'),'not implemented')):
            add(name,workspace.snapshot(a,v,s['children'],request=request),'unsupported',reason=reason)
        (out/'matrix-expectations.json').write_bytes(r.encode({name:{k:v for k,v in value.items() if k!='snapshot'}
                                                             for name,value in variants.items()}))
        with ExitStack() as checked_calls:
            validate=recovery.validate;close_parent=recovery.close_parent
            validations={};closures={}
            for item in variants.values():
                ss=item['snapshot'].wire();aa=r.Record.of(ss['adapter']);qq=r.Record.of(ss['adapter']['question'])
                vv=r.Record.of(ss['validation']) if ss['validation'] is not None else None
                validations[(ss['adapter']['source'],ss['adapter']['binding'],qq.raw,aa.raw)]=validate(ss['adapter']['source'],ss['adapter']['binding'],qq,aa)
                actual=close_parent(aa,vv,ss['children'])
                # Unsupported answers have a separately replayed request route;
                # parent closure remains the finite source answer in that case.
                if item['result']!='unsupported': assert actual==r.Record.of(ss['answer'])
                closures[(aa.raw,vv.raw if vv is not None else None,r.encode(ss['children']))]=actual
            def cached_validate(source,binding,q,a):
                key=(source,binding,q.raw,a.raw)
                return validations[key] if key in validations else validate(source,binding,q,a)
            def cached_close(a,v,children):
                key=(a.raw,v.raw if v is not None else None,r.encode(children))
                return closures[key] if key in closures else close_parent(a,v,children)
            checked_calls.enter_context(patch.object(recovery,'validate',new=cached_validate))
            checked_calls.enter_context(patch.object(recovery,'close_parent',new=cached_close))
            for old_name,old in variants.items():
                for new_name,new in variants.items():
                    before,after=old['snapshot'],new['snapshot'];b,n=before.wire(),after.wire()
                    retained=('formula','observer','shell','receiver','completion','bound','theory')
                    same_question=all(r.encode(b['adapter']['question'][k])==r.encode(n['adapter']['question'][k]) for k in retained)
                    reasked=new if same_question and b.get('request')==n.get('request') else old
                    if b['adapter']['source']!=n['adapter']['source']:reasked=new
                    domain_equal=(r.encode([row['input'] for row in b['adapter']['table']])==r.encode([row['input'] for row in n['adapter']['table']]) and
                        r.encode([c['source_tuple']['input'] for c in b['adapter']['cases']])==r.encode([c['source_tuple']['input'] for c in n['adapter']['cases']]))
                    available=domain_equal and (same_question or reasked is old)
                    stage=old['settled'] and new['settled'] and reasked['settled'] and available
                    expected=dict(result=new['result'],attempt=new['attempt'],reason=new['reason'],
                        old=old['result'],reasked=reasked['result'] if available else 'unknown',scope=True,premises=True,
                        open_obligations=new['obligations'],previous_obligations=old['obligations'],
                        details=True,vacuous=new['result']=='holds-vacuously',
                        stage=dict(status='staged' if stage else 'refused',
                                   obligation='admission.stage' if stage else 'admission.evidence'))
                    # This literal expected cell is saved before the display/stage invocation.
                    name='MATRIX-'+old_name+'-to-'+new_name
                    (out/(name+'-expected.json')).write_bytes(r.encode(expected))
                    def observe(before=before,after=after,reasked=reasked,name=name):
                        change=workspace.review_change(before,after,reasked['snapshot'])
                        (out/(name+'-change.json')).write_bytes(change.raw)
                        d=workspace.cards(after,expanded=(False,)*len(workspace.CARDS),change=change).wire()
                        full=workspace.cards(after,expanded=(True,)*len(workspace.CARDS),change=change).wire()
                        (out/(name+'-cards.json')).write_bytes(r.encode(d))
                        (out/(name+'-expanded.json')).write_bytes(r.encode(full))
                        question,evidence=d['cards'][0]['summary'],d['cards'][3]['summary']
                        return dict(result=d['result']['result'],attempt=d['result']['attempt_status'],reason=d['result']['reason'],
                            old=question['old_claim']['result']['result'],reasked=question['old_reasked']['result'],
                            scope=bool(question['scenario']['description']) and question['scenario']['bound']==recovery.HORIZON,
                            premises=question['critical_assumptions']==after.wire()['answer']['scope']['assumptions'],
                            open_obligations=[o['name'] for o in evidence['open_obligations']],
                            previous_obligations=[o['name'] for o in evidence['previous']['open_obligations']],
                            details=all(card.get('details_ref') for card in d['cards']) and all(card['details'] is not None for card in full['cards']),
                            vacuous=question['vacuous'],stage=staged(workspace,change))
                    rows.append(row(name,expected,observe))
                    if not rows[-1]['matched']:print('Matrix failure: '+name,flush=True)
    summary=dict(kinds=len(variants),cells=len(rows),matched=sum(e['matched'] for e in rows),
        coverage='Full Cartesian product of the three settled results, all seven unknown attempt statuses and both unsupported reasons reachable through request_route. Every cell saves its expectation before running cards and staging.',
        checker_failure='Controlled exception in the real game.verify invocation for marked fixture receipts; all other checker calls remain ordinary.',
        not_received=['unsupported trap-bearing game, owner-dependent fairness and unrealizable fairness belong to future routes; this workspace has no such route'])
    (out/'matrix-results.json').write_bytes(r.encode(rows))
    (out/'matrix-summary.json').write_bytes(r.encode(summary))
    return rows,summary


def result_matrix(snapshots,out,packet):
    identity_function=recovery.identities;identities=identity_function();checker_ids=observations.identities()
    digest=r.digest;fixed=[(v,digest(v)) for v in (*identities,checker_ids)]
    def fixed_digest(value):
        return next((h for obj,h in fixed if value is obj),None) or digest(value)
    with ExitStack() as stack:
        stack.enter_context(patch.object(recovery,'identities',new=lambda:identities))
        stack.enter_context(patch.object(observations,'identities',new=lambda:checker_ids))
        stack.enter_context(patch.object(r,'digest',new=fixed_digest))
        rows,summary=_result_matrix(snapshots,out,packet)
        assert all(digest(obj)==h for obj,h in fixed)
    assert r.encode(identity_function())==r.encode(identities), 'matrix source changed'
    return rows,summary


def finish_replay(root,packet):
    summary=json.loads((root/'evidence/summary.json').read_text())
    required=('gates','repair_gates','repair_round_2_gates','repair_round_3_gates','repair_round_4_gates','repair_round_5_gates','repair_round_6_gates','repair_round_8_gates','repair_round_9_gates')
    assert all(all(summary[key].values()) for key in required)
    rows=[];counts={};both=[];defects=[];exceptions=[];singletons=[]
    for envelope in ('plan','snapshot','change','child','report'):
        directory=root/('sweeps-'+envelope)
        rows+=json.loads((directory/('differential-'+envelope+'.json')).read_text())
        info=json.loads((directory/'differential-summary.json').read_text())
        counts.update(info['counts']);both+=info['both_accept'];defects+=info['defects']
        exceptions+=info['exceptions'];singletons+=info['singleton_same_type_controls']
    matrix=json.loads((root/'sweeps-matrix/matrix-results.json').read_text())
    matrix_summary=json.loads((root/'sweeps-matrix/matrix-summary.json').read_text())
    manifest=json.loads((packet/'CONTROL-MANIFEST.json').read_text())
    section=next(s for s in manifest['appended_sections'] if s['finding']=='round 4 systematic sweeps')
    legacy=[e for e in rows if e['id'].startswith('DIFF-')]+matrix
    assert r.encode([{k:e[k] for k in ('id','expected')} for e in legacy])==r.encode(section['controls'])
    extended=[e for e in rows if e['id'].startswith(('EMBED-','BOUNDARY-'))]
    extension=next(s for s in manifest['appended_sections'] if s['finding']=='round 6 extended sweeps')
    assert r.encode([{k:e[k] for k in ('id','expected')} for e in extended])==r.encode(extension['controls'])
    numeric=[e for e in rows if e['id'].startswith(('RANGE-','AGGREGATE-'))]
    numeric_section=next(s for s in manifest['appended_sections'] if s['finding']=='round 8 numeric sweeps')
    assert r.encode([{k:e[k] for k in ('id','expected')} for e in numeric])==r.encode(numeric_section['controls'])
    assert all(e['matched'] for e in rows+matrix)
    assert not defects and not exceptions
    triage_file=packet/numeric_section['triage_file']
    with gzip.open(triage_file,'rt') as stream:triage=json.load(stream)
    assert not triage['unresolved_defects']
    assert triage['cohorts']['round-5 historical']['mutants']==1725
    triaged=[member['id'] for group in triage['groups'] if group['cohort']==numeric_section['triage_cohort'] for member in group['members']]
    expected_triage=[e['id'] for e in rows if e['current']['accepted'] and e['original']['accepted']]
    assert len(triaged)==len(set(triaged)) and sorted(triaged)==sorted(expected_triage)
    for path,digest in triage['replay_inputs'].items():
        assert r.digest((packet.parent/path).read_bytes())==digest
    summary.update(sweeps_status='complete',differential_controls=len(rows),differential_matched=len(rows),
        differential_counts=counts,differential_defects=defects,differential_exceptions=exceptions,
        differential_both_accept=len(both),differential_singleton_controls=len(singletons),
        matrix_controls=len(matrix),matrix_matched=sum(e['matched'] for e in matrix),matrix_kinds=matrix_summary['kinds'])
    (root/'evidence/summary.json').write_bytes(r.encode(summary))
    (root/'evidence/differential-accepted.json').write_bytes(r.encode(both))
    (root/'evidence/differential-summary.json').write_bytes(r.encode(dict(counts=counts,mutants=len(rows),
        defects=defects,exceptions=exceptions,both_accept=both,singleton_same_type_controls=singletons)))
    # The seven completed validator phases; the final aggregation has its own finish.cost.
    costs=[dict(item.split('=',1) for item in (root/(phase+'.cost')).read_text().split())
           for phase in ('core','plan','snapshot','change','child','report','matrix')]
    assert len(costs)==7 and all(c['exit']=='0' for c in costs)
    cost=dict(exit=0,wall=sum(float(c['wall']) for c in costs),user=sum(float(c['user']) for c in costs),
              system=sum(float(c['system']) for c in costs),peak_rss_kib=max(int(c['peak_rss_kib']) for c in costs))
    (root/'replay.cost').write_text(' '.join(k+'='+str(v) for k,v in cost.items())+'\n')
    final=f"Differential sweep: {len(rows)}/{len(rows)} matched; defects 0; exceptions 0; both accept {len(both)}\nResult matrix: {sum(e['matched'] for e in matrix)}/{len(matrix)} matched\nAll five replay sections complete\n"
    (root/'evidence/expected-output.txt').write_text((root/'replay.log').read_text()+final)
    print(final,end='')
    return 0


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--packet',required=True,type=Path)
    parser.add_argument('--out',type=Path)
    parser.add_argument('--envelope',action='append',choices=('plan','snapshot','change','child','report'))
    parser.add_argument('--matrix-only',action='store_true')
    parser.add_argument('--append-manifest',action='store_true')
    parser.add_argument('--mutant-range',type=int,nargs=2,metavar=('START','STOP'),
        help='Explicit half-open inventory batch; final replay still requires the entire registered inventory')
    parser.add_argument('--finish-replay',type=Path)
    args=parser.parse_args()
    if args.finish_replay:return finish_replay(args.finish_replay,args.packet)
    if args.out is None:parser.error('--out is required')
    if args.mutant_range and (args.matrix_only or not args.envelope or len(args.envelope)!=1):
        parser.error('--mutant-range requires exactly one differential envelope')
    args.out.mkdir()
    snapshots=build_snapshots(args.out/'scenarios')
    if args.matrix_only:
        rows,summary=result_matrix(snapshots,args.out,args.packet)
    else:
        rows,summary=differential(snapshots,args.out,args.packet,args.envelope,args.mutant_range)
    if args.append_manifest:
        assert args.matrix_only, 'register the full differential inventory with the matrix'
        manifest=json.loads((args.packet/'CONTROL-MANIFEST.json').read_text())
        assert not any(x['finding']=='round 4 systematic sweeps' for x in manifest['appended_sections'])
        # The complete field inventory defines expectations without running or
        # learning an acceptance outcome from the differential campaign.
        accounting=json.loads((args.out/'scenarios/candidate-D/amount-1/accounting.json').read_text())
        inventory=envelopes(snapshots,workspace,accounting)
        controls=[dict(id='DIFF-'+name+'/'+path_name(path)+'/'+kind,expected=dict(no_unregistered_acceptance=True))
            for name,value in inventory.items() for path,_ in fields(value) for kind in KINDS]
        controls += [{k:e[k] for k in ('id','expected')} for e in rows]
        manifest['appended_sections'].append(dict(date='2026-11-06',finding='round 4 systematic sweeps',
            replay_section=5,purpose='All recursive fields times three mutation kinds, and the complete display/admission result-transition matrix',
            controls=controls,registration_exceptions=[]))
        (args.packet/'CONTROL-MANIFEST.json').write_text(json.dumps(manifest,indent=2)+'\n')
    print(json.dumps({k:v for k,v in summary.items() if k not in ('both_accept','singleton_same_type_controls','defects')}),flush=True)
    return 0 if all(x['matched'] for x in rows) else 1


if __name__=='__main__':raise SystemExit(main())
