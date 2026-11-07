"""Independent registered refund artifact check, without any lowering oracle.

The native wire IDs and qualification-test syntax are the versioned profile-2 /
app-effects format definitions. This checks retained declarations and fixtures;
it does not execute Rust or qualify a receiver.
"""
import json
from pathlib import Path
import results as r
from finite_resources import LEGACY, component_allowance

# Outside format definitions: factory profile-2 and app-effects/1 allocation.
STATE_ROOT, COMMAND_ROOT, CONTEXT_ROOT = 100, 101, 102
CONTROL_FIELD, ACTION_FIELD, VARIABLE_FIRST = 110, 119, 170
VARIABLE_TYPE_FIRST, INPUT_TYPE_FIRST, REASON_FIRST = 107, 111, 200
DESTINATION_TYPE = 599
# Frozen legacy fixture value; new policies pass their native allowance explicitly.
COMPONENT_STEPS = LEGACY.component_steps
FILES = frozenset(('project.zeno','v2/policy.json','ui.json','tests/decision-examples.txt',
    'tests/zal-authority-examples.txt','tests/zal_correspondence.rs','zal-source-map.json',
    'zal-original.zal','zal-app-binding.json','zal-effect-plan.json'))


def check(files, model, binding, channels, sends, requirements, reference, decoded, associations,
          *, component_steps=COMPONENT_STEPS):
    component_allowance(component_steps)
    r.require(type(files) is dict and set(files)==FILES and all(type(v) is str for v in files.values()),
              'adapter.emission','retained provenance artifact envelope differs')
    # The admitted business identities have this exact profile. Any extension
    # must add its correspondence, rather than silently omit its laws.
    r.require(not model.invariants and not model.requirements and not model.properties,
              'adapter.emission','native provenance has unhandled source obligations')
    states={name:150+i for i,name in enumerate(model.states)}
    events={name:120+i for i,name in enumerate(model.events)}
    facts={name:160+i for i,name in enumerate(model.facts)}
    inputs={v.name:164+i for i,v in enumerate(model.inputs)}
    variables={v.name:VARIABLE_FIRST+i for i,v in enumerate(model.variables)}
    reasons={name:REASON_FIRST+i for i,name in enumerate(sorted({model.default,*[rule.reason for rule in model.rules if rule.reason]}))}
    roots={entry['name']:'command' if entry['source']=='command' else 'context' for entry in binding['observations']}
    paths={name:f"{roots[name]}.{COMMAND_ROOT if roots[name]=='command' else CONTEXT_ROOT}.{field}"
           for name,field in {**facts,**inputs}.items()}
    observed='context' in roots.values()
    # Check assertions in the retained map against the parsed source and binding,
    # rather than treating retention or the producer as evidence of their truth.
    mapping=json.loads(files['zal-source-map.json'])
    entries={entry['name']:entry for entry in binding['observations']}
    order=['pre.100.110',*[f'pre.100.{field}' for field in variables.values()],'command.101.119']
    positions=sorted({**facts,**inputs}.items(),key=lambda item:item[1])
    order += [paths[name] for name,_ in positions if roots[name]=='command']
    order += [paths[name] for name,_ in positions if roots[name]=='context']
    if not observed:order.append('context.102.159')
    expected=dict(schema='zal/factory-source-map/3',profile='zal/finite-fsm/2',
        revision=binding['model_revision'],effects='zal/app-effects/1',
        authentication='host responsibility; role labels are not authenticated identity',
        correspondence='tested correspondence, not a theorem',
        scope='class, reason, successor and exact ordered deliveries including destinations; finite correspondence only',
        canonical_binding_sha256=r.digest(r.json_text(binding,ensure_ascii=True,sort_keys=True,separators=(',',':')).encode()),
        states=states,events=events,event_field=ACTION_FIELD,variable_fields=variables,
        context_fields={name:field for name,field in facts.items() if roots[name]=='context'},input_fields=inputs,unit_context_field=None if observed else 159,
        bindings={name:dict(root=roots[name],field=field,path=paths[name],kind=entries[name]['kind'],role=entries[name]['role'])
                  for name,field in {**facts,**inputs}.items()},
        input_order=order,reasons=reasons,case_ids=[rule.id for rule in model.rules]+['default'],
        laws={'500':'StateInvariant'},property_laws={},
        reference_domain=dict(admissible_tuples=len(reference),declared_tuples=len(reference),
            excluded="pre-states that break a declared invariant; the contract's genesis and commit laws keep every held state admissible"))
    for key,path in dict(source='zal-original.zal',binding='zal-app-binding.json',project='project.zeno',
        policy='v2/policy.json',reference='tests/zal-authority-examples.txt',ui='ui.json',effect_plan='zal-effect-plan.json').items():
        expected[key+'_sha256']=r.digest(files[path].encode())
    # The lead-authorized B23 fixture omits these two optional lookup maps.
    # Wire interpretation is independently reconstructed in witness_domain.
    if type(mapping) is dict and mapping.get('states')=={} and mapping.get('events')=={}:
        expected.update(states={},events={})
    r.require(r.encode(mapping)==r.encode(expected),'adapter.emission','source map assertions differ from source reconstruction')
    def term(node):
        if node.op=='int':return str(node.args[0]) if node.args[0]>=0 else f'({node.args[0]})'
        if node.op=='input':return paths[node.args[0]]
        if node.op=='var':return f'pre.100.{variables[node.args[0]]}'
        r.require(False,'adapter.emission','unhandled native source term')
    def guard(node):
        if node.op in ('true','false'):return node.op
        if node.op=='fact':return paths[node.args[0]]
        if node.op=='not':return '!('+guard(node.args[0])+')'
        r.require(False,'adapter.emission','unhandled native source guard')
    declarations=['zeno 1;',f'project 1 {model.name};','namespace 2 dialogue;',
        'type 100 state ControlState;','type 101 command Event;','type 102 context Observations;',
        'type 105 data ControlLabel;','type 103 data EventAction;']
    if facts:declarations.append('type 106 bool ContextFact;')
    if not observed:declarations+=['type 104 int UnitContext in 0..=0;','field 159 102 unit 104;']
    declarations += [f'type {VARIABLE_TYPE_FIRST+i} int Variable{i} in {v.low}..={v.high};' for i,v in enumerate(model.variables)]
    declarations += [f'type {INPUT_TYPE_FIRST+i} int Input{i} in {v.low}..={v.high};' for i,v in enumerate(model.inputs)]
    declarations+=['field 110 100 control 105;']
    declarations += [f'field {variables[v.name]} 100 var_{v.name} {VARIABLE_TYPE_FIRST+i};' for i,v in enumerate(model.variables)]
    declarations+=['field 119 101 action 103;']
    declarations += [f"field {field} {COMMAND_ROOT if roots[name]=='command' else CONTEXT_ROOT} observed_{name} 106;" for name,field in facts.items()]
    declarations += [f"field {inputs[v.name]} {COMMAND_ROOT if roots[v.name]=='command' else CONTEXT_ROOT} input_{v.name} {INPUT_TYPE_FIRST+i};" for i,v in enumerate(model.inputs)]
    declarations += [f'variant {field} 105 state_{name} none;' for name,field in states.items()]
    declarations += [f'variant {field} 103 event_{name} none;' for name,field in events.items()]
    declarations += [f'reason {field} refused_{name} precedence {i};' for i,(name,field) in enumerate(reasons.items())]
    declarations+=['type 599 destination EffectDestination;']
    value_id=1000
    for index,name in enumerate(sorted(channels)):
        declarations.append(f'type {700+index} payload Payload_{name};')
        for field,low,high in channels[name]['fields']:
            declarations += [f'type {value_id} int Value_{name}_{field} in {low}..={high};',f'field {value_id+1} {700+index} {field} {value_id};']
            value_id+=2
        declarations.append(f'channel {600+index} {name} destination 599 payload {700+index};')
    declarations+=['component 400 control {','  owns 100;','  reads pre.100;','  writes post.100;','  contexts context.102;']
    declarations += [f"  outbox outbox.{associations[name]['id']};" for name in sorted(channels)]
    declarations += [f'  budget steps {component_steps};','}','merge [400];',
        'law 500 declared_control_domain on commit, genesis = '+' || '.join(f'post.100.110 == {sid}' for sid in states.values())+';']
    laws={};kinds={'500':'StateInvariant'}
    for index,(name,channel,op,count) in enumerate(requirements,800):
        payload=700+sorted(channels).index(channel)
        declarations.append(f'law {index} delivery_{name} on any = outbox.{payload} {op} {count};')
        kinds[str(index)]='AssetConservation'
        laws[str(index)]=dict(max_deliveries=max(map(len,sends.values())),observations={f'outbox.{payload}':dict(channel=associations[channel]['id'])})
    r.require(files['project.zeno']=='\n'.join(declarations)+'\n','adapter.emission','native project declarations differ from registered source semantics')
    cases=[]
    for rule in model.rules:
        post={'110':states[rule.target]} if rule.target else {}
        for update in rule.updates:
            r.require(update.op=='=','adapter.emission','unhandled native source update')
            post[str(variables[update.variable])]=update.term.args[0] if update.term.op=='int' else term(update.term)
        outbox=[]
        for ordinal,(channel,terms,key) in enumerate(sends.get(rule.id,())):
            ids={field['name']:str(field['field']) for field in associations[channel]['payload']}
            outbox.append(dict(ordinal=ordinal,channel=associations[channel]['id'],destination=channels[channel]['destination'],
                payload={ids[field]:term(value) for field,value in terms.items()},idempotency_ordinal=key))
        cases.append(dict(rule=rule.id,when=f'pre.100.110 == {states[rule.source]} && command.101.119 == {events[rule.event]} && ({guard(rule.guard)})',
            **{'class':'Accept' if rule.target else 'Reject'},reason=reasons[rule.reason] if rule.reason else None,post=post,outbox=outbox))
    cases.append(dict(rule='default',when='true',**{'class':'Reject'},reason=reasons[model.default],post={},outbox=[]))
    policy=dict(schema='zeno-fcis/template-declarative-policy/2',template=model.name.replace('_','-'),
        roots=dict(state=STATE_ROOT,command=COMMAND_ROOT,context=CONTEXT_ROOT),
        leaf_bindings={**({'106':['Bool']} if facts else {}),'599':['Text',1,max(len(c['destination']) for c in channels.values())]},
        variables={},cases=cases,genesis={'110':states[model.initial],**{str(variables[v.name]):v.initial for v in model.variables}},law_kinds=kinds,delivery_laws=laws)
    r.require(files['v2/policy.json']==r.json_text(policy,sort_keys=True,indent=2)+'\n','adapter.emission','native policy differs from registered source semantics')
    ui=binding['ui'];labels={'pre.100.110':ui['control'],'command.101.119':ui['action']}
    labels.update({f'pre.100.{field}':ui['variables'][name] for name,field in variables.items()})
    labels.update({paths[item['name']]:{k:item[k] for k in ('label','unit')} for item in binding['observations']})
    if not observed:labels['context.102.159']=dict(label='Unit context',unit='unitless')
    metadata=dict(format='zenoui/metadata/1',title=ui['title'],action='command.101.119',fields=labels,
        variants={**{str(field):ui['states'][name] for name,field in states.items()},**{str(field):ui['events'][name]['label'] for name,field in events.items()}},
        commands={str(field):ui['events'][name] for name,field in events.items()},reasons={str(field):ui['reasons'][name] for name,field in reasons.items()},
        deliveryLabels={str(associations[name]['id']):dict(label=ui['channels'][name]['label'],payload={str(p['field']):ui['channels'][name]['fields'][p['name']] for p in associations[name]['payload']}) for name in channels})
    if 'presentation' in ui:
        # Exact existing zenoui/requirements/2 format, app_profile._grouped_requirements.
        order=sorted({**facts,**inputs}.items(),key=lambda item:item[1])
        metadata.update(format='zenoui/metadata/2',requirements=dict(collapseExpert=True,compact=True,
            contextFields=[paths[name] for name,_ in order if roots[name]=='context']+([] if observed else ['context.102.159']),
            detailFields=[],fixedFields=[],format='zenoui/requirements/2',groupCommands=True,groups=[],maxColumns=2,
            maxExpandedExpertPanels=0,maxVisibleForms=1,primaryFields=[paths[name] for name,_ in order if roots[name]=='command'],projections=[],quoteOverrides={}))
    r.require(files['ui.json']==r.json_text(metadata,sort_keys=True,indent=2)+'\n','adapter.emission','native UI differs from registered binding labels')
    inverse={r.encode(row['input']):wire for wire,row in decoded.items()}
    def line(row):
        wire=inverse[r.encode(row['input'])];d=row['result']
        emitted='; '.join(f"{associations[e['channel']]['id']}@{e['ordinal']}:{e['key']} "+' '.join(str(e['payload'][f]) for f,_,_ in channels[e['channel']]['fields']) for e in row['emitted']) or '-'
        reason=str(reasons[d['reason']]) if d['reason'] else '-'
        return ' '.join(map(str,wire))+f" | {d['class'].lower()} {reason} "+' '.join(map(str,[states[d['state']],*[d['variables'][v.name] for v in model.variables]]))+' | '+emitted
    table=[line(row) for row in reference]
    r.require(files['tests/zal-authority-examples.txt']=='\n'.join(table)+'\n','adapter.emission','native full-domain reference differs from independent tuples')
    by_input={r.encode(row['input']):row for row in reference};journey=[];seen=set();state=model.initial;values=model.initial_values()
    contexts=list(model.contexts())
    while r.encode([state,values]) not in seen:
        seen.add(r.encode([state,values]))
        options=[by_input[r.encode([state,values,event,context])] for event in model.events for context in contexts
                 if by_input[r.encode([state,values,event,context])]['result']['class']=='Accept']
        if not options:break
        selected=options[0];journey.append(line(selected));state,values=selected['result']['state'],selected['result']['variables']
    rejects=[by_input[r.encode([state,values,event,context])] for event in model.events for context in contexts
             if by_input[r.encode([state,values,event,context])]['result']['class']=='Reject']
    if rejects:journey.append(line(rejects[0]))
    r.require(files['tests/decision-examples.txt']=='\n'.join(journey)+'\n','adapter.emission','native decision journey differs from source execution')
    template=Path(__file__).with_name('refund_correspondence_test.txt').read_text()
    destinations='&['+','.join('&['+','.join(r.json_text(e['destination']) for e in row['emitted'])+']' for row in reference)+']'
    initial_json=r.json_text([states[model.initial],*[v.initial for v in model.variables]])
    reference_json=r.json_text('\n'.join(table)+'\n')
    expected=template.replace('@INITIAL@',initial_json).replace('@REFERENCE@',reference_json).replace('@DESTINATIONS@',destinations)
    r.require(files['tests/zal_correspondence.rs']==expected,'adapter.emission','retained native qualification fixture differs from checked source table')
