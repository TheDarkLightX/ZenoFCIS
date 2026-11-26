"""Explicit finite-fsm/2 app-effects/1 adapter and inert effect-plan review.

Integer payloads and symbolic sends are the initial executable subset. The
interpreter uses the original pre-state; policy emission never supplies its
reference deliveries. No plan or successful check grants human acceptance.
"""
from __future__ import annotations
import argparse
import hashlib
import json
from pathlib import Path
import re
import sys
import app_profile
import behavior2 as b
import model_work
import factory
import json_numbers
from finite_resources import LEGACY, parser_policy, SCHEMA_ID_STOP

SOURCE_BUDGET_REFUSAL = 'source must fit caller ASCII source budget'

def need(ok, message):
    if not ok: raise b.Refusal('app-effects: '+message)

def sha(text): return hashlib.sha256(text.encode()).hexdigest()
def dump(value): return json.dumps(value,sort_keys=True,indent=2)+'\n'
def json_value(text):
    return json.loads(text,object_pairs_hook=app_profile._pairs,**json_numbers.hooks(json_numbers.raising(b.Refusal,'app-effects: ')))

@model_work.bounded
def parse(source, *, resource_policy=None):
    allowance = parser_policy(resource_policy)
    need(isinstance(source,str) and source.isascii() and len(source)<=allowance.source_bytes,SOURCE_BUDGET_REFUSAL)
    base, channels, raw_sends, requirements = [], {}, {}, []
    marker = 0
    for line in source.splitlines():
        text = line.strip()
        if not text or text.startswith('#'):
            base.append(line);continue
        if text == 'effects 1;': marker += 1; continue
        if text.startswith('channel '):
            match = re.fullmatch(r'channel ([a-z][a-z0-9_]*) to "([ -~]+)" carries (.+);',text)
            need(match,'unsupported channel declaration')
            name,destination,fields = match.groups()
            need(name not in channels and '"' not in destination and '\\' not in destination,'duplicate channel or nonliteral destination')
            payload=[]
            for field in fields.split(','):
                item = re.fullmatch(r'\s*([a-z][a-z0-9_]*) in (-?[0-9]+)\.\.=(-?[0-9]+)\s*',field)
                need(item,'only bounded integer payload fields are admitted')
                label,low,high=item.groups();low,high=int(low),int(high)
                need(-b.MAX_LITERAL<=low<=high<=b.MAX_LITERAL,'payload range exceeds finite profile')
                need(label not in [p[0] for p in payload],'duplicate payload field')
                payload.append((label,low,high))
            channels[name]={'destination':destination,'fields':tuple(payload)}
            continue
        if text.startswith('require delivery '):
            match = re.fullmatch(r'require delivery ([a-z][a-z0-9_]*): sends\(([a-z][a-z0-9_]*)\) (==|!=|<=|>=|<|>) ([0-9]+);',text)
            need(match,'delivery requirements need a send count compared with a constant')
            name,channel,op,count=match.groups();requirements.append((name,channel,op,int(count)));continue
        if ', send ' in text:
            head,*sends=text.removesuffix(';').split(', send ')
            rule=re.match(r'rule ([a-z][a-z0-9_]*):',head)
            need(rule and text.endswith(';') and rule[1] not in raw_sends,'send must belong to one explicit rule')
            raw_sends[rule[1]]=sends
            base.append(head+';')
        else: base.append(line)
    need(marker==1 and channels,'one effects 1 declaration and at least one channel required')
    base='\n'.join(base)+'\n';model=b.parse(base, parser_policy=allowance)
    need(model.profile==b.PROFILE,'native effect app supports finite-fsm/2 only')
    rules={r.id:r for r in model.rules};sends={}
    for name,items in raw_sends.items():
        need(name in rules and rules[name].target is not None,'sends on rejects are forbidden')
        sends[name]=[]
        for item in items:
            match=re.fullmatch(r'([a-z][a-z0-9_]*)\((.*)\) key ([0-9]+)',item)
            need(match,'unsupported send expression')
            channel,fields,key=match.groups();key=int(key)
            need(channel in channels and key<2**127,'unknown channel or idempotency ordinal outside policy/2 nonnegative i128 JSON integers')
            terms={}
            for field in fields.split(','):
                name_value=field.split('=',1);need(len(name_value)==2,'payload assignment required')
                field_name,value=(s.strip() for s in name_value)
                need(field_name not in terms,'duplicate payload assignment')
                # Guard scope excludes post-state reads, even when the rule updates that variable.
                formula=b.parse_formula(f'{value} == 0',model.declarations,'guard')
                terms[field_name]=formula.args[1]
            need(set(terms)=={f[0] for f in channels[channel]['fields']},'payload fields differ from the declaration')
            sends[name].append((channel,terms,key))
    need({s[0] for items in sends.values() for s in items}==set(channels),'unused channel')
    need(len({r[0] for r in requirements})==len(requirements),'duplicate send requirement')
    for _,channel,_,count in requirements:
        need(channel in channels and count<=b.MAX_LITERAL,'unknown requirement channel or constant outside finite profile')
    canonical={'base':model.revision,'channels':channels,'sends':{n:[(c,{f:t.data() for f,t in terms.items()},k) for c,terms,k in rows] for n,rows in sends.items()},'requirements':requirements}
    return model,base,channels,sends,requirements,sha(dump(canonical))

def interpret(model,channels,sends,row):
    state,values,event,context=row
    result=model.decide(state,values,event,context)
    step=b._Step(state,dict(values),event,dict(context))
    deliveries=[]
    for ordinal,(channel,terms,key) in enumerate(sends.get(result['rule'],())):
        payload={name:b.value_of(terms[name],step) for name,_,_ in channels[channel]['fields']}
        need(all(low<=payload[name]<=high for name,low,high in channels[channel]['fields']),'payload outside declared range')
        deliveries.append({'ordinal':ordinal,'channel':channel,'destination':channels[channel]['destination'],'payload':payload,'key':key})
    return result,deliveries

def parse_binding(model,channels,sends,revision,binding_text):
    """Trusted binding admission, separately available without any code generator.

    Reuses app-binding/1's existing byte/text limits and complete parser. Those
    are format definitions, not new limits or defaults for another profile.
    """
    need(isinstance(binding_text,str) and len(binding_text)<=app_profile.MAX_BINDING_BYTES,'binding exceeds app profile byte budget')
    need(len(binding_text.encode('utf-8'))<=app_profile.MAX_BINDING_BYTES,'binding exceeds app profile byte budget')
    binding=json_value(binding_text)
    app_profile._object(binding,{'format','model_revision','observations','ui'},'binding')
    need(binding.get('model_revision')==revision,'effect model revision differs')
    need(isinstance(binding['ui'],dict),'ui must be an object')
    labels=binding['ui'].get('channels')
    app_profile._keyed(labels,channels,'ui.channels')
    for name,channel in channels.items():
        entry=app_profile._object(labels[name],{'label','fields'},'channel '+name)
        app_profile._text(entry['label'],'channel label')
        app_profile._keyed(entry['fields'],[f[0] for f in channel['fields']],'payload labels')
        for field,_,_ in channel['fields']:app_profile._label_unit(entry['fields'][field],'payload '+field)
    base_binding=json_value(binding_text)
    base_binding['model_revision']=model.revision
    del base_binding['ui']['channels']
    app_profile._parse_binding(model,dump(base_binding))
    for rule in model.rules:
        if sends.get(rule.id):need(binding['ui']['events'][rule.event]['consequential'] is True,'a sending event must be consequential')
    return binding


@model_work.bounded
def lower(source,binding_text, *, resource_policy=None):
    model,base,channels,sends,requirements,revision=parse(source, resource_policy=resource_policy)
    need(isinstance(binding_text,str) and len(binding_text)<=app_profile.MAX_BINDING_BYTES,'binding exceeds app profile byte budget')
    need(len(binding_text.encode('utf-8'))<=app_profile.MAX_BINDING_BYTES,'binding exceeds app profile byte budget')
    binding=json_value(binding_text)
    app_profile._object(binding,{'format','model_revision','observations','ui'},'binding')
    need(binding.get('model_revision')==revision,'effect model revision differs')
    need(isinstance(binding['ui'],dict),'ui must be an object')
    labels=binding['ui'].get('channels')
    app_profile._keyed(labels,channels,'ui.channels')
    for name,channel in channels.items():
        entry=app_profile._object(labels[name],{'label','fields'},'channel '+name)
        app_profile._text(entry['label'],'channel label')
        app_profile._keyed(entry['fields'],[f[0] for f in channel['fields']],'payload labels')
        for f,_,_ in channel['fields']: app_profile._label_unit(entry['fields'][f],'payload '+f)
    base_binding=json_value(binding_text);base_binding['model_revision']=model.revision;del base_binding['ui']['channels']
    files=app_profile.lower(base,dump(base_binding), resource_policy=resource_policy)
    # app_profile.lower has now admitted ui.events: one {label, consequential} object per model event.
    for rule in model.rules:
        if sends.get(rule.id): need(binding['ui']['events'][rule.event]['consequential'] is True,'a sending event must be consequential')
    mapping=json_value(files['zal-source-map.json']);policy=json_value(files['v2/policy.json'])
    ids={name:600+i for i,name in enumerate(sorted(channels))}
    # Each payload has distinct schema/field IDs; derive them from the declarations.
    payload_ids={name:700+i for i,name in enumerate(sorted(channels))}
    fields={};types={};next_id=1000
    declarations=['type 599 destination EffectDestination;']
    policy['leaf_bindings']['599']=['Text',1,max(len(c['destination']) for c in channels.values())]
    for name in sorted(channels):
        fields[name]={};declarations.append(f'type {payload_ids[name]} payload Payload_{name};')
        for f,low,high in channels[name]['fields']:
            # A field and its integer type need distinct global IDs.
            types[(name,f)]=next_id;fields[name][f]=next_id+1;next_id+=2
            declarations += [f'type {types[(name,f)]} int Value_{name}_{f} in {low}..={high};',f'field {fields[name][f]} {payload_ids[name]} {f} {types[(name,f)]};']
        declarations.append(f'channel {ids[name]} {name} destination 599 payload {payload_ids[name]};')
    need(next_id<=SCHEMA_ID_STOP and len(channels)<=100,'effect declarations exceed disjoint u16 schema ID allocation: channels 600..699, payloads 700..799')
    term,_=factory.profile2_expressions(model,_paths={n:v['path'] for n,v in mapping['bindings'].items()},_event_path='command.101.119')
    for case in policy['cases']:
        case['outbox']=[{'ordinal':i,'channel':ids[channel],'destination':channels[channel]['destination'],
            'payload':{str(fields[channel][f]):term(t,('pre','pre')) for f,t in terms.items()},'idempotency_ordinal':key}
            for i,(channel,terms,key) in enumerate(sends.get(case['rule'],()))]
    project=files['project.zeno'].replace('component 400 control {','\n'.join(declarations)+'\ncomponent 400 control {')
    steps = LEGACY.component_steps if resource_policy is None else resource_policy.component_steps
    project=project.replace(f'  budget steps {steps};', ''.join(f'  outbox outbox.{n};\n' for n in ids.values())+f'  budget steps {steps};')
    factory.check_declaration_ids(project)
    maximum=max(map(len,sends.values()))
    policy['delivery_laws']={}
    for i,(name,channel,op,count) in enumerate(requirements,800):
        need(i<991,'delivery requirement IDs must precede structural law 991')
        project+=f'law {i} delivery_{name} on any = outbox.{payload_ids[channel]} {op} {count};\n'
        policy['law_kinds'][str(i)]='AssetConservation'
        policy['delivery_laws'][str(i)]={'max_deliveries':maximum,'observations':{f'outbox.{payload_ids[channel]}':{'channel':ids[channel]}}}
    domain=[row for row in model.inputs_domain() if all(b.holds(f,b._Step(row[0],row[1],None,{})) for _,f in model.invariants)]
    original=files['tests/zal-authority-examples.txt'].splitlines();need(len(original)==len(domain),'reference domain mismatch')
    table=[];destinations=[];witness={};never=set((s,e) for s in model.states for e in model.events)
    comparisons={'==':lambda a,c:a==c,'!=':lambda a,c:a!=c,'<=':lambda a,c:a<=c,'>=':lambda a,c:a>=c,'<':lambda a,c:a<c,'>':lambda a,c:a>c}
    for line,row in zip(original,domain):
        result,deliveries=interpret(model,channels,sends,row)
        for name,channel,op,count in requirements:
            need(comparisons[op](sum(d['channel']==channel for d in deliveries),count),'send requirement fails: '+name)
        text='; '.join(f"{ids[d['channel']]}@{d['ordinal']}:{d['key']} "+' '.join(str(d['payload'][f]) for f,_,_ in channels[d['channel']]['fields']) for d in deliveries) or '-'
        table.append(line.rsplit('|',1)[0]+'| '+text);destinations.append([d['destination'] for d in deliveries])
        if deliveries: witness.setdefault(result['rule'],{'input':line.split('|')[0].strip(),'deliveries':deliveries});never.discard((row[0],row[2]))
    # Persistent decision examples retain the original deterministic path with exact effects.
    by_input={line.split('|')[0].strip():line for line in table}
    files['tests/decision-examples.txt']='\n'.join(by_input[line.split('|')[0].strip()] for line in files['tests/decision-examples.txt'].splitlines())+'\n'
    files['tests/zal-authority-examples.txt']='\n'.join(table)+'\n'
    test=factory.correspondence_test(table,[mapping['states'][model.initial],*[v.initial for v in model.variables]])
    destination_rust='&['+','.join('&['+','.join(json.dumps(d) for d in row)+']' for row in destinations)+']'
    test=test.replace('    for row in &rows {',f'    let destinations: &[&[&str]] = {destination_rust};\n    for (index, row) in rows.iter().enumerate() {{')
    test=test.replace('        let checked = application::check(&authority, row);','''        let raw = application::wire(&descriptor, &row.inputs).unwrap();
        let evaluation = authority.evaluate(zeno_fcis_synthesis::finite::v2_composition::Raw {state:&raw[0],command:&raw[1],context:&raw[2]});
        let candidate = evaluation.result().unwrap();
        let actual: Vec<_> = candidate.outbox().iter().map(|d|d.destination).collect();
        let expected: Vec<_> = destinations[index].iter().map(|d|zeno_fcis_synthesis::finite::v2_composition::Atom::Text(d.as_bytes())).collect();
        assert_eq!(actual,expected,"ZAL delivery destination differs");
        let checked = application::check(&authority, row);''')
    files['tests/zal_correspondence.rs']=test
    plan={'format':'zal/effect-plan/1','revision':revision,'source_sha256':sha(source),'channels':{n:{**channels[n],**labels[n],'id':ids[n], 'payload':[{**labels[n]['fields'][f],'name':f,'field':fields[n][f],'low':lo,'high':hi} for f,lo,hi in channels[n]['fields']]} for n in channels},
        'rules':[{'rule':r.id,'state':r.source,'event':r.event,'guard':r.guard.render(True),'sends':[{'channel':c,'ordinal':i,'key':k,'payload':{f:t.render(True) for f,t in terms.items()}} for i,(c,terms,k) in enumerate(sends[r.id])],'witness':witness.get(r.id)} for r in model.rules if r.id in sends],
        'never_sends':sorted(never),'tuples':len(table),'authority':'none','assumptions':['host authenticates context','receiver deduplicates original delivery IDs','send success is not external settlement']}
    ui=json_value(files['ui.json']);ui['deliveryLabels']={str(ids[n]):{'label':labels[n]['label'],'payload':{str(fields[n][f]):labels[n]['fields'][f] for f,_,_ in channels[n]['fields']}} for n in channels};files['ui.json']=dump(ui)
    files.update({'project.zeno':project,'v2/policy.json':dump(policy),'zal-effect-plan.json':dump(plan),'zal-original.zal':source,'zal-app-binding.json':binding_text})
    mapping.update(revision=revision,effects='zal/app-effects/1',effect_plan_sha256=sha(files['zal-effect-plan.json']),scope='class, reason, successor and exact ordered deliveries including destinations; finite correspondence only')
    for key,path in [('source','zal-original.zal'),('binding','zal-app-binding.json'),('project','project.zeno'),('policy','v2/policy.json'),('reference','tests/zal-authority-examples.txt'),('ui','ui.json')]:mapping[key+'_sha256']=sha(files[path])
    mapping['canonical_binding_sha256']=sha(json.dumps(binding,ensure_ascii=True,sort_keys=True,separators=(',',':')))
    files['zal-source-map.json']=dump(mapping)
    return files

@model_work.bounded
def lower_files(source_path,binding_path):
    def read(path,limit,overflow='input exceeds existing profile byte budget'):
        with Path(path).open('rb') as stream: data=stream.read(limit+1)
        need(len(data)<=limit,overflow)
        try:
            return data.decode('utf-8')
        except UnicodeDecodeError:
            raise b.Refusal('app-effects: invalid UTF-8') from None
    source_limit = parser_policy(None).source_bytes
    source = (read(source_path, source_limit) if source_limit == b.MAX_SOURCE
              else read(source_path, source_limit, SOURCE_BUDGET_REFUSAL))
    return lower(source,read(binding_path,app_profile.MAX_BINDING_BYTES))

def add_options(parser, *, budget_dest="budget_work"):
    parser.add_argument('--source', type=Path, required=True)
    parser.add_argument('--binding', type=Path, required=True)
    parser.add_argument('--out', type=Path)
    parser.add_argument('--plan', action='store_true')
    model_work.add_argument(parser, dest=budget_dest)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    add_options(parser)
    args = parser.parse_args(argv)
    return model_work.command(lambda: execute(args), args.budget_work)


def execute(args):
    try:
        files=lower_files(args.source,args.binding)
        if args.plan: print(files['zal-effect-plan.json'],end='')
        else:
            need(args.out is not None,'--out required');factory.write_new(files,args.out,exact_utf8=True)
        return 0
    except (OSError, ValueError) as error:
        print(json.dumps({"status": "refused", "reason": str(error), "authority": "none"}), file=sys.stderr)
        return 2

if __name__=='__main__': raise SystemExit(main())
