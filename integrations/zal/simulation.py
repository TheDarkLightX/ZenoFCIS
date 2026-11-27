"""Finite trace simulation with changed letters, silent steps and finite macros.

Both machines are interpreted from source. Product phases remember incomplete
macros; proposed tables never supply transitions. No liveness/fairness claim.
"""
from collections import deque
from copy import deepcopy
import json
from pathlib import Path

import behavior2
import finite_machine as M
import finite_program as P
import model_work
from finite_evidence import card,list_card,read_bytes,read_json,sha
from workflow import checker_identity
from zal_notation.core import canonical,digest,keys,loads,name,need

PROFILE='zal/simulation-map/1'
OBLIGATIONS=frozenset({'C1','C2','nonvacuity'})
_FILES=(Path(__file__),Path(M.__file__),Path(P.__file__),Path(__file__).with_name('finite_evidence.py'),
        Path(__file__).parent/'zal_notation/core.py')
_ROOT=Path(__file__).resolve().parents[2]


def _source_hashes():
    return {p.resolve().relative_to(_ROOT).as_posix():sha(read_bytes(p)) for p in _FILES}


_LOADED=_source_hashes()


def identity():
    need(_source_hashes()==_LOADED,'simulation checker changed; restart before checking')
    return digest({'sources':_LOADED,'interpreter':checker_identity(),'machine_adapter':M.identity()})


def trace_bound(value):
    keys(value,{'steps','reason'},where='trace semantic bound')
    # Existing finite-FSM trace profile defines the longest named macro/tau run.
    need(type(value['steps']) is int and 0<=value['steps']<=behavior2.MAX_TRACE,'trace bound outside finite-FSM trace profile')
    need(type(value['reason']) is str and bool(value['reason'].strip()),'trace bound needs a reason')
    return value['steps']


def admit(document):
    document=loads(canonical(document))
    keys(document,{'schema','state_map','letters','macros','observe','semantic_bounds','required'},
         {'id','abstract_sha256','concrete_sha256'},'simulation map')
    need(document['schema']==PROFILE,'unsupported simulation map schema')
    if 'id' in document:name(document['id'])
    required=document['required']
    need(type(required) is list and bool(required) and all(type(o) is str and o in OBLIGATIONS for o in required)
         and len(set(required))==len(required),'nonempty distinct simulation obligations required')
    observe=document['observe']
    need(type(observe) is list and bool(observe) and all(type(o) is str and o in {'class','reason'} for o in observe)
         and len(set(observe))==len(observe),'observe supports distinct class/reason fields only; effects need an effects interpreter')
    keys(document['semantic_bounds'],{'macro','tau'},where='simulation semantic bounds')
    bounds={k:trace_bound(v) for k,v in document['semantic_bounds'].items()}
    state_map=document['state_map']
    expression=None
    if type(state_map) is dict:
        keys(state_map,{'program','semantic_bound'},where='state map expression')
        expression=(P.compile_program(state_map['program'],{'c'}),P.bound(state_map['semantic_bound']))
    else:need(type(state_map) is list,'state map must be a table or bounded expression')
    need(type(document['letters']) is list and type(document['macros']) is list,'letters and macros must be lists')
    return document,frozenset(required),bounds,expression


@model_work.bounded
def check(abstract,concrete,document,*,budget_work,_work=None):
    document,required,bounds,expression=admit(document)
    abstract=M.read_source(abstract) if not isinstance(abstract,M.Source) else abstract
    concrete=M.read_source(concrete) if not isinstance(concrete,M.Source) else concrete
    for label,source in (('abstract',abstract),('concrete',concrete)):
        if label+'_sha256' in document:
            need(document[label+'_sha256']==source.version,label+' digest mismatch; actual '+source.version)
    version=identity();problem=abstract.problem(version);target=concrete.problem(version)
    work=P.Work(budget_work) if _work is None else _work
    failures={};claims=dict.fromkeys(required,0);visited=[];completed=False;unresolved=[];projection_fault=False
    a=c=None;product_parents={};product_edges={};mapping={};reached=();letters={};macros={};cl={}

    def fail(obligation,**witness):
        nonlocal projection_fault
        if witness.get('reason')=='macro-out-of-order':projection_fault=True
        failures.setdefault(obligation,{'obligation':obligation,**witness})

    def observed(step):
        outcome=json.loads(step.outcome)
        return canonical({field:outcome[field] for field in document['observe']})

    def product_trace(node):
        result=[]
        while product_parents.get(node) is not None:
            node,letter=product_parents[node];result.append(json.loads(c.letters[letter]))
        return list(reversed(result))

    try:
        a=M.table(abstract,work);c=M.table(concrete,work)
        ai={v:i for i,v in enumerate(a.configurations)};al={v:i for i,v in enumerate(a.letters)};cl={v:i for i,v in enumerate(c.letters)}
        reached,parents=M.reachable(c,work)
        problem['domains']={'configurations':len(a.configurations),'letters':len(a.letters)}
        target['domains']={'configurations':len(c.configurations),'letters':len(c.letters)}
        if expression is None:need(len(document['state_map'])<=len(c.configurations),'state map has excess rows')
        for index in reached:
            work.charge();value=None
            try:
                if expression is not None:
                    value,_=P.evaluate(expression[0],{'c':json.loads(c.configurations[index])},expression[1],work)
                elif index<len(document['state_map']):value=document['state_map'][index]
                image=M.configuration(value)
                if image not in ai:raise P.Fault('state-map-output-outside-abstract-domain')
                mapping[index]=ai[image]
            except (P.Fault,ValueError,TypeError) as error:
                fail('state-map',configuration=json.loads(c.configurations[index]),trace=M.trace(c,parents,index),reason=str(error))
        if mapping.get(c.initial)!=a.initial:fail('genesis',trace=[],reason='genesis-does-not-map-to-genesis')
        letters={}
        for entry in document['letters']:
            keys(entry,{'concrete','image'},where='letter map')
            text=canonical(entry['concrete']);need(text in cl and cl[text] not in letters,'unknown or duplicate concrete letter')
            image=entry['image']
            if image=='tau':value=('tau',)
            elif type(image) is dict and 'macro' in image:
                keys(image,{'macro','position'},where='macro letter')
                name(image['macro']);need(type(image['position']) is int and image['position']>=0,'nonnegative macro position required')
                value=('macro',image['macro'],image['position'])
            else:
                need(canonical(image) in al,'abstract letter outside declared alphabet')
                value=('letter',al[canonical(image)])
            letters[cl[text]]=value
        need(set(letters)==set(range(len(c.letters))),'letter map must cover the entire concrete alphabet')
        macros={}
        for entry in document['macros']:
            keys(entry,{'id','abstract','sequences'},where='macro')
            name(entry['id']);need(entry['id'] not in macros,'duplicate macro identity')
            need(canonical(entry['abstract']) in al,'macro abstract letter outside alphabet')
            seqs=entry['sequences'];need(type(seqs) is list and bool(seqs),'macro needs concrete sequences')
            encoded=[]
            for seq in seqs:
                need(type(seq) is list and bool(seq) and all(canonical(letter) in cl for letter in seq),'nonempty macro sequence over concrete letters required')
                sequence=tuple(cl[canonical(letter)] for letter in seq)
                need(sequence not in encoded,'duplicate macro sequence')
                for pos,letter in enumerate(sequence):
                    need(letters[letter]==('macro',entry['id'],pos),'macro sequence differs from letter positions')
                if len(sequence)>bounds['macro']:fail('semantic-bound',macro=entry['id'],reason='semantic-bound-exceeded',length=len(sequence),bound=bounds['macro'])
                encoded.append(sequence)
            need(not any(x!=y and y[:len(x)]==x for x in encoded for y in encoded),'macro sequences must be prefix free')
            macros[entry['id']]=(al[canonical(entry['abstract'])],tuple(encoded))
        need(all(value[1] in macros for value in letters.values() if value[0]=='macro'),'macro letter names an undeclared macro')
        start=(c.initial,None);product_parents={start:None};queue=deque([start]);tau_edges={}
        while queue:
            node=queue.popleft();ci,phase=node;visited.append(node);edges=[];silent=[]
            image=mapping.get(ci)
            for letter,step in enumerate(c.rows[ci]):
                work.charge();kind=letters[letter];next_phase=phase;visible=None;valid=True
                if kind[0]=='letter':
                    visible=kind[1]
                elif kind[0]=='tau':
                    if not step.accepted:continue
                    if mapping.get(step.successor)!=image:
                        valid=False
                        if 'C1' in required:fail('C1',trace=product_trace(node)+[json.loads(c.letters[letter])],reason='tau-changes-abstract-image')
                else:
                    macro_id,pos=kind[1:];abstract_letter,sequences=macros[macro_id]
                    if phase is None:
                        choices=tuple(i for i,seq in enumerate(sequences) if seq[0]==letter) if pos==0 else ()
                    elif phase[0]==macro_id and phase[2]==pos:
                        choices=tuple(i for i in phase[1] if sequences[i][pos]==letter)
                    else:choices=()
                    if not choices:
                        if step.accepted:fail('C1' if 'C1' in required else 'projection',trace=product_trace(node)+[json.loads(c.letters[letter])],reason='macro-out-of-order')
                        continue
                    final=all(len(sequences[i])==pos+1 for i in choices)
                    if final:
                        visible=abstract_letter;next_phase=None
                    else:
                        if not step.accepted:continue
                        next_phase=(macro_id,choices,pos+1)
                        if mapping.get(step.successor)!=image:
                            valid=False
                            if 'C1' in required:fail('C1',trace=product_trace(node)+[json.loads(c.letters[letter])],reason='macro-prefix-changes-abstract-image')
                if visible is not None:
                    expected=a.rows[image][visible] if image is not None else None
                    valid=(expected is not None and observed(step)==observed(expected)
                           and mapping.get(step.successor)==expected.successor)
                    if not valid and 'C1' in required:
                        fail('C1',trace=product_trace(node)+[json.loads(c.letters[letter])],abstract_letter=json.loads(a.letters[visible]),reason='outcome-or-successor-mismatch')
                if 'C1' in required:claims['C1']+=1
                destination=(step.successor,next_phase)
                edges.append((destination,letter,visible,valid,step.accepted))
                if kind[0]=='tau':silent.append((destination,letter))
                if destination not in product_parents:
                    product_parents[destination]=(node,letter);queue.append(destination)
            product_edges[node]=edges;tau_edges[node]=silent
        # Iterative DFS: detect every reachable silent cycle and compute longest
        # acyclic tau suffixes without relying on Python recursion depth.
        color={};longest={};choice={}
        for root in visited:
            if root in color:continue
            stack=[(root,0)];color[root]=1
            while stack:
                work.charge();node,index=stack[-1];edges=tau_edges[node]
                if index<len(edges):
                    destination,letter=edges[index];stack[-1]=(node,index+1)
                    if color.get(destination)==1:
                        fail('divergence',trace=product_trace(node)+[json.loads(c.letters[letter])],reason='divergence')
                    elif destination not in color:
                        color[destination]=1;stack.append((destination,0))
                else:
                    best=max(((longest.get(d,0)+1,d,l) for d,l in edges if color.get(d)==2),default=(0,None,None),key=lambda v:v[0])
                    longest[node]=best[0];choice[node]=best[1:];color[node]=2;stack.pop()
                    if best[0]>bounds['tau']:
                        suffix=[];at=node
                        for _ in range(bounds['tau']+1):
                            at,letter=choice[at];suffix.append(json.loads(c.letters[letter]))
                        fail('semantic-bound',trace=product_trace(node)+suffix,reason='semantic-bound-exceeded',bound=bounds['tau'])
        for node in visited:
            ci,phase=node;image=mapping.get(ci)
            if image is None:continue
            enabled=[i for i,step in enumerate(a.rows[image]) if step.accepted]
            if 'nonvacuity' in required:
                claims['nonvacuity']+=int(bool(enabled))
                if enabled and not any(s.accepted for s in c.rows[ci]):
                    fail('nonvacuity',trace=product_trace(node),configuration=json.loads(c.configurations[ci]),reason='concrete-deadlock')
            if 'C2' in required:
                claims['C2']+=len(enabled);closure={node};todo=deque([node]);realised=set()
                while todo:
                    here=todo.popleft()
                    for destination,letter,visible,valid,accepted in product_edges[here]:
                        work.charge()
                        if not valid:continue
                        if visible is None:
                            if accepted and destination not in closure:closure.add(destination);todo.append(destination)
                        elif accepted:realised.add(visible)
                for letter in enabled:
                    if letter not in realised:fail('C2',trace=product_trace(node),configuration=json.loads(c.configurations[ci]),abstract_letter=json.loads(a.letters[letter]),reason='enabled-abstract-letter-not-realised')
        completed=True
    except model_work.Exhausted:
        raise
    except P.BudgetStop:
        unresolved=['verification-budget-exhausted']
    if completed:
        unresolved.extend('vacuous:'+o for o in sorted(required) if not claims[o])
    if projection_fault:
        unresolved.extend('projection-fault-blocks:'+o for o in sorted(required) if o not in failures)
    status='Refuted' if failures else 'Unknown' if unresolved else 'Found'
    # Witnesses carry the abstract image of the concrete trace prefix. Failed
    # macro parsing is named rather than inventing a completed abstract step.
    if a is not None and c is not None:
        for witness in failures.values():
            if 'trace' not in witness:continue
            abstract_trace=[];images=[json.loads(a.configurations[a.initial])]
            abstract_index=a.initial;concrete_index=c.initial;prefix=[];owner=None
            for position,letter_value in enumerate(witness['trace']):
                letter_index=cl[canonical(letter_value)];role=letters.get(letter_index)
                step=c.rows[concrete_index][letter_index];concrete_index=step.successor
                visible=None
                if role is None:
                    witness['projection_undefined_at']=position;break
                if role[0]=='letter':visible=role[1]
                elif role[0]=='macro':
                    macro_id,offset=role[1:]
                    if (owner is None and offset!=0) or (owner is not None and (owner!=macro_id or offset!=len(prefix))):
                        if step.accepted:witness['projection_undefined_at']=position;break
                        continue
                    if owner is None:owner=macro_id
                    candidate_prefix=tuple([*prefix,letter_index])
                    abstract_letter,sequences=macros[macro_id]
                    choices=[seq for seq in sequences if seq[:len(candidate_prefix)]==candidate_prefix]
                    if not choices:
                        if step.accepted:witness['projection_undefined_at']=position;break
                        continue
                    if all(len(seq)==len(candidate_prefix) for seq in choices):
                        visible=abstract_letter;owner=None;prefix=[]
                    elif step.accepted:prefix=list(candidate_prefix)
                if visible is not None:
                    abstract_trace.append(json.loads(a.letters[visible]))
                    abstract_index=a.rows[abstract_index][visible].successor
                    images.append(json.loads(a.configurations[abstract_index]))
            witness['abstract_trace']=abstract_trace;witness['abstract_image']=images
            witness['concrete_final_configuration']=json.loads(c.configurations[concrete_index])
            mapped=mapping.get(concrete_index)
            witness['mapped_final_configuration']=json.loads(a.configurations[mapped]) if mapped is not None else None
    evidence=card(problem=problem,candidate=document,answer=status,unresolved=unresolved,
                  semantics={'semantic_bound':document['semantic_bounds'],'timeout_means':'unknown',
                             'fault_means':'bounded map fails','undefined_means':'missing reached image fails'},
                  obligations={'target_relation':target,'required':sorted(required),'observe':document['observe'],
                               'total_transfer':status=='Found' and {'C1','nonvacuity'}<=required,
                               'scope':'finite checked on the declared domain; reachable concrete histories; no fairness or further liveness claim'},
                  evidence={'membership':{'candidate_sha256':digest(document)},
                            'coverage':{'completed':completed,'work':work.used,'budget_work':budget_work,
                                        'reached_configurations':len(reached),'product_configurations':len(visited)},
                            'witnesses':list(failures.values())})
    M.unchanged(abstract);M.unchanged(concrete);identity()
    return {'schema':'zal/simulation-result/1','status':status,'candidate_sha256':digest(document),
            'reached':[json.loads(c.configurations[i]) for i in reached] if c else [],
            'claims':{o:{'cases':claims[o],'status':'failed' if o in failures else 'blocked' if projection_fault else 'incomplete' if not completed else 'checked' if claims[o] else 'vacuous'} for o in sorted(required)},
            'failures':list(failures.values()),'evidence_card':evidence,'authority':'none'}


def check_path(abstract,concrete,path,*,budget_work):
    raw=read_bytes(path);result=check(abstract,concrete,read_json(path),budget_work=budget_work)
    need(read_bytes(path)==raw,'simulation map changed during checking')
    return result


@model_work.bounded
def candidates(abstract,concrete,path,*,budget_work):
    abstract=M.read_source(abstract);concrete=M.read_source(concrete)
    raw=read_bytes(path);manifest=read_json(path)
    keys(manifest,{'schema','candidates'},{'id'},'simulation candidate scope')
    need(manifest['schema']=='zal/simulation-candidates/1' and type(manifest['candidates']) is list
         and bool(manifest['candidates']),'nonempty simulation candidate scope required')
    work=P.Work(budget_work);seen=set();admitted=[];replies=[]
    for entry in manifest['candidates']:
        keys(entry,{'id','path','budget_work'},where='simulation candidate')
        name(entry['id']);need(entry['id'] not in seen,'duplicate candidate identity');seen.add(entry['id'])
        P.Work(entry['budget_work']);p=Path(path).parent/entry['path'];data=read_bytes(p)
        admitted.append((entry,p,data,read_json(p)))
    for entry,p,data,document in admitted:
        remaining=work.limit-work.used;allowance=min(remaining,entry['budget_work'])
        child=P.Allowance(work,allowance,work.used)
        try:
            if remaining==0:raise P.BudgetStop('shared-verification-budget-exhausted')
            result=check(abstract,concrete,document,budget_work=allowance,_work=child)
        except model_work.Exhausted:
            raise
        except (ValueError,OSError,TypeError,KeyError,P.BudgetStop) as error:
            evidence=card(problem=abstract.problem(identity()),candidate=document,answer='Unknown',unresolved=[str(error)],
                          evidence={'coverage':{'completed':False,'work':child.used,'budget_work':allowance}})
            result={'status':'NotEvaluated' if remaining==0 else 'Unknown','refusal':str(error),
                    'candidate_sha256':digest(document),'evidence_card':evidence,'authority':'none'}
        need(read_bytes(p)==data,'candidate map changed during checking')
        replies.append({'id':entry['id'],'result':result})
    need(read_bytes(path)==raw,'simulation scope changed during checking')
    M.unchanged(abstract);M.unchanged(concrete)
    evidence,selected=list_card(abstract.problem(identity()),manifest,replies,work.used,budget_work,
                               {'required':'per-candidate','target_relation':concrete.problem(identity()),
                                'total_transfer':'per-candidate','scope':'finite checked on the declared domain'})
    return {'schema':'zal/simulation-candidates-result/1','status':evidence['result']['answer'],
            'selected_candidate':selected,'candidates':replies,'evidence_card':evidence,'authority':'none'}


def add_command(sub):
    parser=sub.add_parser('simulate-check',help='Finite trace simulation across changed alphabets')
    parser.add_argument('abstract',type=Path);parser.add_argument('concrete',type=Path)
    choice=parser.add_mutually_exclusive_group(required=True)
    choice.add_argument('--map',dest='mapping',type=Path)
    choice.add_argument('--candidates',type=Path)
    parser.add_argument('--budget-work',type=int,required=True);parser.add_argument('--out',type=Path,required=True)


def main(options):
    import sys
    from factory import write_new
    try:
        result=(check_path(options.abstract,options.concrete,options.mapping,budget_work=options.budget_work) if options.mapping
                else candidates(options.abstract,options.concrete,options.candidates,budget_work=options.budget_work))
        write_new({'result.json':canonical(result)+'\n','evidence.json':canonical(result['evidence_card'])+'\n'},options.out,exact_utf8=True)
        print(json.dumps(result));return {'Found':0,'Refuted':1,'Unknown':2}[result['status']]
    except (ValueError,OSError,TypeError,KeyError) as error:
        print(json.dumps({'status':'refused','reason':str(error),'authority':'none'}),file=sys.stderr);return 2
