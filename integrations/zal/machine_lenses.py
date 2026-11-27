"""Checked source-bound machine lenses outside the fixed Mealy port layout.

Construction is advisory. Checking regenerates both the source table and view,
then independently audits coverage/restoration. Invocation scratch never escapes.
"""
from collections import deque
from copy import deepcopy
from dataclasses import replace
import json
from pathlib import Path

import behavior
import behavior2
import finite_machine as M
import finite_program as P
import model_work
import symmetry2
from finite_evidence import card,list_card,read_bytes,read_json,sha
from zal_notation import builtin,sharing
from zal_notation.core import canonical,digest,keys,loads,name,need

PROFILE='zal/lens-machine/1'
IDS=frozenset({'automorphism-group','execution-tree'})
_FILES=(Path(__file__),Path(M.__file__),Path(P.__file__),Path(symmetry2.__file__),
        Path(__file__).with_name('finite_evidence.py'),Path(__file__).parent/'zal_notation/core.py')
_ROOT=Path(__file__).resolve().parents[2]


def _source_hashes():
    return {p.resolve().relative_to(_ROOT).as_posix():sha(read_bytes(p)) for p in _FILES}


_LOADED=_source_hashes()


def identity():
    need(_source_hashes()==_LOADED,'machine lens source changed; restart before checking')
    return digest({'sources':_LOADED,'machine_table':M.identity()})


def is_source(value):
    return type(value) is dict and type(value.get('semantics')) is dict and value['semantics'].get('profile')==PROFILE


def make_source(path,syntax='symbolic'):
    source=M.read_source(path,syntax)
    return context(source)


def context(source):
    grammar,_,_=builtin.get_builtin('zal-folds')
    model=builtin.model(grammar,builtin.term('Atom',name='ZAL machine '+source.model.name))
    return sharing.make_context(grammar,model,
        semantics={'profile':PROFILE,'description':'Tool-interpreted finite ZAL machine source; an Atom is only its label.',
                   'parameters':{'path':source.path,'sha256':source.version,'syntax':source.syntax,
                                 'source_lines':source.raw.decode('ascii').splitlines(keepends=True)}},
        assumptions=['Only ZAL profiles 1 and 2; complete declared source table from the interpreter.',
                     'Finite checked on the declared domain; source pins and checker identity must match.'],
        observation={'id':'full-machine-step','description':'Class, reason, complete successor configuration and input letter.',
                     'keeps':['class','reason','configuration','letter'],'omits':[]})


def source_of(value):
    sharing.validate_context(value)
    need(is_source(value),'machine lens source profile required')
    parameters=value['semantics']['parameters']
    keys(parameters,{'path','sha256','syntax','source_lines'},where='machine source')
    source=M.read_source(parameters['path'],parameters['syntax'])
    need(source.version==parameters['sha256'],'machine source digest mismatch; actual '+source.version)
    need(canonical(value)==canonical(context(source)),'machine source context differs from its verified statement')
    return source


def parameters(lens_id,value):
    need(lens_id in IDS,'unsupported machine lens')
    if lens_id=='execution-tree':
        keys(value,{'depth'},{'claim_depth'},'execution-tree parameters')
        depth=value['depth'];claim=value.get('claim_depth',depth)
        # D is the existing finite-FSM trace bound; no hidden unfolding default.
        need(type(depth) is int and 0<=depth<=behavior2.MAX_TRACE,'depth outside finite-FSM trace profile')
        need(type(claim) is int and 0<=claim<=depth,'claim exceeds bounded lens depth')
        return {'depth':depth,'claim_depth':claim}
    keys(value,set(),{'generators'},'automorphism parameters')
    if 'generators' in value:
        rows=value['generators'];need(type(rows) is list,'generator list required')
        need(len(rows)<=symmetry2.MAX_GENERATORS,'generator count exceeds symmetry profile')
        for row in rows:
            keys(row,{'id','swap'},where='symmetry generator');name(row['id'])
            need(type(row['swap']) is str,'generator swap declaration required')
    return deepcopy(value)


def cell(table,configuration,letter):
    step=table.rows[configuration][letter]
    return {'configuration':configuration,'letter':letter,'successor':step.successor,'outcome':json.loads(step.outcome)}


def model_with_generators(source,params):
    model=source.model if isinstance(source.model,behavior2.Machine) else behavior2.lift_profile1(source.model)
    if 'generators' in params:
        declarations=symmetry2.parse_declarations([(r['id'],r['swap']) for r in params['generators']])
        model=replace(model,symmetries=declarations)
    return model


def symmetry_view(source,table,params,work):
    model=model_with_generators(source,params)
    symmetry2.check_obligations(model,work)
    permutations=tuple(symmetry2.rename(declaration) for _,declaration in model.symmetries)
    configs={v:i for i,v in enumerate(table.configurations)};letters={v:i for i,v in enumerate(table.letters)}
    configuration_actions=[];letter_actions=[]
    for permutation in permutations:
        ci=[];li=[]
        for text in table.configurations:
            work.charge();value=json.loads(text)
            state,variables=symmetry2.configuration(model,permutation,value['state'],value['variables'])
            ci.append(configs[M.configuration({'state':state,'variables':variables})])
        for text in table.letters:
            work.charge();value=json.loads(text)
            transformed={'event':permutation.get(value['event'],value['event']),
                         'context':symmetry2.mapped_values(permutation,value['context'])}
            li.append(letters[canonical(transformed)])
        need(len(set(ci))==len(ci) and len(set(li))==len(li),'symmetry action is not bijective')
        configuration_actions.append(tuple(ci));letter_actions.append(tuple(li))
    orbit_map={};representatives=[];transports={}
    for start in range(len(table.configurations)):
        if start in orbit_map:continue
        representatives.append(start);orbit_map[start]=start;transports[start]=();queue=deque([start])
        while queue:
            here=queue.popleft()
            for gi,action in enumerate(configuration_actions):
                work.charge();there=action[here]
                if there not in orbit_map:
                    orbit_map[there]=start;transports[there]=(*transports[here],gi);queue.append(there)
    rows=[cell(table,rep,letter) for rep in representatives for letter in range(len(table.letters))]
    return {'representatives':representatives,'orbit_map':[orbit_map[i] for i in range(len(table.configurations))],
            'transports':[list(transports[i]) for i in range(len(table.configurations))],
            'configuration_actions':[list(a) for a in configuration_actions],'letter_actions':[list(a) for a in letter_actions],
            'representative_rows':rows,'configurations':len(table.configurations),'orbits':len(representatives),
            'reduction':len(representatives)<len(table.configurations),
            'scope':'generated configuration orbits; no minimal-orbit claim'}


def execution_view(source,table,params,work):
    depth=params['depth'];branching=len(table.letters)
    expected=sum(branching**k for k in range(depth+1))
    # Every non-root path is at least one visit. This closed-form preflight
    # refuses incomplete work as Unknown before allocating an exponential tree.
    if expected>work.limit-work.used:raise P.BudgetStop('tree-construction-exceeds-remaining-work')
    work.charge();nodes=[{'trace':[],'configuration':table.initial,'parent':None,'letter':None,'outcome':None}]
    index=0
    while index<len(nodes):
        node=nodes[index]
        if len(node['trace'])<depth:
            for letter,step in enumerate(table.rows[node['configuration']]):
                work.charge();nodes.append({'trace':[*node['trace'],letter],'configuration':step.successor,
                                           'parent':index,'letter':letter,'outcome':json.loads(step.outcome)})
        index+=1
    interior={node['configuration'] for node in nodes if len(node['trace'])<depth}
    frontier=sorted({node['configuration'] for node in nodes if len(node['trace'])==depth}-interior)
    retained=[]
    for ci in frontier:
        for letter in range(len(table.letters)):
            work.charge();retained.append(cell(table,ci,letter))
    return {'depth':depth,'nodes':nodes,'frontier_configurations':frontier,'frontier_rows':retained,
            'expected_paths':expected,'branching':branching,
            'scope':'all input prefixes through depth D; frontier continuation rows retained for restoration'}


@model_work.bounded
def apply(source,lens_id,params=None,*,budget_work,_work=None):
    params=parameters(lens_id,{} if params is None else params)
    machine=source_of(source);work=P.Work(budget_work) if _work is None else _work
    table=M.table(machine,work)
    payload=(symmetry_view(machine,table,params,work) if lens_id=='automorphism-group'
             else execution_view(machine,table,params,work))
    result={'schema':'zal/machine-lens-application/1','status':'candidate','lens_id':lens_id,'parameters':params,
            'source_context_digest':digest(source),'source_sha256':machine.version,'checker_identity':identity(),
            'payload':payload,'authority':'none'}
    M.unchanged(machine);canonical(result)
    return result


def restore_symmetry(table,view,work):
    representatives=set(view['representatives']);base={}
    for row in view['representative_rows']:
        work.charge();key=(row['configuration'],row['letter'])
        need(key not in base and row['configuration'] in representatives,'duplicate or nonrepresentative row')
        base[key]=row
    restored=[]
    for ci,word in enumerate(view['transports']):
        rep=view['orbit_map'][ci]
        for letter in range(len(table.letters)):
            work.charge();original_letter=letter
            # Generators are involutions. Undo the transport in reverse order.
            for gi in reversed(word):original_letter=view['letter_actions'][gi][original_letter]
            row=deepcopy(base[rep,original_letter]);successor=row['successor']
            for gi in word:successor=view['configuration_actions'][gi][successor]
            # Outcome records include the state/variables. Transport them using
            # the independently enumerated successor configuration, preserving
            # class and reason, which symmetry obligations require invariant.
            outcome=deepcopy(row['outcome']);configuration=json.loads(table.configurations[successor])
            outcome['state']=configuration['state']
            if 'variables' in outcome:outcome['variables']=configuration['variables']
            restored.append({'configuration':ci,'letter':letter,'successor':successor,'outcome':outcome})
    return restored


def audit_symmetry(source,table,params,view,work):
    model=model_with_generators(source,params)
    symmetry2.check_obligations(model,work)
    permutations=[symmetry2.rename(declaration) for _,declaration in model.symmetries]
    config_index={c:i for i,c in enumerate(table.configurations)};letter_index={l:i for i,l in enumerate(table.letters)}
    actual_actions=[];actual_letters=[]
    for permutation in permutations:
        action=[];letters=[]
        for ci,text in enumerate(table.configurations):
            work.charge();cfg=json.loads(text)
            state,values=symmetry2.configuration(model,permutation,cfg['state'],cfg['variables'])
            action.append(config_index[M.configuration({'state':state,'variables':values})])
        for text in table.letters:
            work.charge();letter=json.loads(text)
            letters.append(letter_index[canonical({'event':permutation.get(letter['event'],letter['event']),
                                                   'context':symmetry2.mapped_values(permutation,letter['context'])})])
        actual_actions.append(action);actual_letters.append(letters)
    need(canonical(view['configuration_actions'])==canonical(actual_actions) and canonical(view['letter_actions'])==canonical(actual_letters),
         'generator action tables differ from source declarations')
    # Union-find audits orbit coverage independently of the constructor's BFS.
    parents=list(range(len(table.configurations)))
    def root(i):
        while parents[i]!=i:i=parents[i]
        return i
    for action in actual_actions:
        for i,j in enumerate(action):
            work.charge();x,y=root(i),root(j);parents[max(x,y)]=min(x,y)
    orbit_map=[root(i) for i in range(len(parents))];representatives=sorted(set(orbit_map))
    need(canonical(view['orbit_map'])==canonical(orbit_map) and canonical(view['representatives'])==canonical(representatives),'orbit partition differs from generated equivalence')
    need(type(view['configurations']) is int and view['configurations']==len(parents) and
         type(view['orbits']) is int and view['orbits']==len(representatives),'orbit coverage counts differ')
    need(type(view['reduction']) is bool and view['reduction']==(len(representatives)<len(parents)),'trivial group cannot claim a reduction')
    need(type(view['transports']) is list and len(view['transports'])==len(parents),'transport coverage differs')
    for i,word in enumerate(view['transports']):
        need(type(word) is list,'transport must be a generator word');at=orbit_map[i]
        for gi in word:
            work.charge();need(type(gi) is int and 0<=gi<len(actual_actions),'transport names an unknown generator');at=actual_actions[gi][at]
        need(at==i,'transport does not reach its declared configuration')


def restore_tree(table,view,work):
    depth=view['depth'];nodes=view['nodes'];branching=len(table.letters)
    expected=sum(branching**k for k in range(depth+1))
    need(type(view['branching']) is int and view['branching']==branching,'tree branching count differs from interpreter alphabet')
    need(type(view['expected_paths']) is int and view['expected_paths']==expected and len(nodes)==expected,'execution-tree path count mismatch')
    need(nodes and canonical(nodes[0])==canonical({'trace':[],'configuration':table.initial,'parent':None,'letter':None,'outcome':None}),'tree genesis differs')
    traces=set();cells={}
    for index,node in enumerate(nodes):
        work.charge();trace=node['trace'];need(type(trace) is list and len(trace)<=depth,'tree path exceeds semantic depth')
        need(all(type(i) is int and 0<=i<branching for i in trace),'tree letter outside alphabet')
        key=tuple(trace);need(key not in traces,'duplicate execution-tree path');traces.add(key)
        # Independent interpreter replay from genesis, rather than trusting its
        # parent pointer or the constructor's claimed configuration/outcome.
        ci=table.initial;last=None
        for letter in trace:
            work.charge();step=table.rows[ci][letter];last=json.loads(step.outcome);ci=step.successor
        need(type(node['configuration']) is int and ci==node['configuration'] and canonical(last)==canonical(node['outcome']),'tree path differs from interpreter replay')
        if trace:
            parent=node['parent'];letter=node['letter']
            need(type(parent) is int and 0<=parent<index and type(letter) is int and letter==trace[-1], 'invalid tree parent/letter')
            prior=nodes[parent];need(prior['trace']==trace[:-1],'tree parent prefix differs')
            row={'configuration':prior['configuration'],'letter':letter,'successor':ci,'outcome':last}
            at=(row['configuration'],letter)
            need(at not in cells or canonical(cells[at])==canonical(row),'folded tree has conflicting rows')
            cells[at]=row
    reached={node['configuration'] for node in nodes}
    interior={node['configuration'] for node in nodes if len(node['trace'])<depth}
    frontier=sorted(reached-interior)
    need(view['frontier_configurations']==frontier,'frontier configuration set differs')
    retained=set()
    for row in view['frontier_rows']:
        work.charge();key=(row['configuration'],row['letter'])
        need(row['configuration'] in frontier and key not in retained and key not in cells,'duplicate or nonfrontier continuation')
        retained.add(key);cells[key]=row
    expected_keys={(ci,li) for ci in reached for li in range(branching)}
    need(set(cells)==expected_keys,'restored tree omits reached configuration rows')
    return [cells[key] for key in sorted(cells)]


@model_work.bounded
def check(source,application,*,budget_work,_work=None):
    work=P.Work(budget_work) if _work is None else _work
    machine=source_of(source);status='Unknown';failures=[];completed=False;restored=[];unresolved=[]
    try:
        canonical(application)
        keys(application,{'schema','status','lens_id','parameters','source_context_digest','source_sha256','checker_identity','payload','authority'},where='machine lens application')
        application=loads(canonical(application))  # owned snapshot, including frontier rows
        need(application['schema']=='zal/machine-lens-application/1','unsupported machine lens application')
        need(application['source_context_digest']==digest(source) and application['source_sha256']==machine.version,'stale machine lens application')
        need(application['checker_identity']==identity(),'machine lens checker changed')
        expected=apply(source,application['lens_id'],application['parameters'],budget_work=budget_work,_work=work)
        need(canonical(expected)==canonical(application),'machine lens payload differs from regeneration')
        table=M.table(machine,work)
        if application['lens_id']=='automorphism-group':
            audit_symmetry(machine,table,application['parameters'],application['payload'],work)
            restored=restore_symmetry(table,application['payload'],work)
        else:restored=restore_tree(table,application['payload'],work)
        for row in restored:
            work.charge();need(canonical(row)==canonical(cell(table,row['configuration'],row['letter'])),'restoration differs from full interpreted table')
        if application['lens_id']=='automorphism-group':
            need(len(restored)==len(table.configurations)*len(table.letters),'symmetry restoration omits a source row')
        completed=True;status='Found'
    except model_work.Exhausted:
        raise
    except P.BudgetStop as error:unresolved=[str(error)]
    except (ValueError,KeyError,TypeError,IndexError) as error:
        status='Refuted';failures=[{'obligation':'lens','reason':str(error)}]
    problem=machine.problem(identity())
    evidence=card(problem=problem,candidate=application,answer=status,unresolved=unresolved,
                  semantics={'semantic_bound':application.get('parameters') if type(application) is dict else None,'timeout_means':'unknown',
                             'fault_means':'lens claim fails','undefined_means':'refused or refuted with named reason'},
                  obligations={'required':['source-pin','regeneration','coverage','restoration'],'total_transfer':'not-claimed',
                               'scope':'finite checked on the declared domain; execution paths only through declared D'},
                  evidence={'membership':{'candidate_sha256':digest(application)},'coverage':{'completed':completed,'work':work.used,'budget_work':budget_work,
                                                                                           'restored_rows':len(restored) if completed else 0},'witnesses':failures})
    M.unchanged(machine);identity()
    return {'schema':'zal/machine-lens-check/1','status':{'Found':'checked','Refuted':'refuted','Unknown':'incomplete'}[status],
            'candidate_sha256':digest(application),'failures':failures,'work':work.used,'budget':budget_work,
            'restored_table':restored if completed else [],'evidence_card':evidence,'authority':'none'}


def restore(source,application,*,budget_work,_work=None):
    result=check(source,application,budget_work=budget_work,_work=_work)
    need(result['status']=='checked','restoration requires a complete checked lens: '+str(result.get('failures')))
    return {**result,'source_context':deepcopy(source)}


def verify(source,application,receipt):
    try:return canonical(check(source,application,budget_work=receipt['budget']))==canonical(receipt)
    except (ValueError,KeyError,TypeError):return False


@model_work.bounded
def run_model(action,path,lens_id=None,params=None,application=None,*,budget_work):
    source=make_source(path);work=P.Work(budget_work)
    if action=='apply':return apply(source,lens_id,params,budget_work=budget_work,_work=work)
    if application is None:application=apply(source,lens_id,params,budget_work=budget_work,_work=work)
    if action=='restore':return restore(source,application,budget_work=budget_work,_work=work)
    return check(source,application,budget_work=budget_work,_work=work)


@model_work.bounded
def candidates(source,path,*,budget_work):
    machine=source_of(source);raw=read_bytes(path);manifest=read_json(path)
    keys(manifest,{'schema','candidates'},{'id'},'machine lens candidate scope')
    need(manifest['schema']=='zal/machine-lens-candidates/1' and type(manifest['candidates']) is list
         and bool(manifest['candidates']),'nonempty machine lens scope required')
    work=P.Work(budget_work);seen=set();replies=[]
    for entry in manifest['candidates']:
        keys(entry,{'id','budget_work'},{'lens_id','parameters','application'},'machine lens candidate')
        name(entry['id']);need(entry['id'] not in seen,'duplicate candidate identity');seen.add(entry['id']);P.Work(entry['budget_work'])
        need(('application' in entry and not {'lens_id','parameters'}&entry.keys()) or
             ('application' not in entry and {'lens_id','parameters'}<=entry.keys()),'candidate needs application or lens_id/parameters')
    for entry in manifest['candidates']:
        remaining=work.limit-work.used;allowance=min(remaining,entry['budget_work']);child=P.Allowance(work,allowance,work.used)
        try:
            if remaining==0:raise P.BudgetStop('shared-verification-budget-exhausted')
            application=entry.get('application')
            if application is None:application=apply(source,entry['lens_id'],entry['parameters'],budget_work=allowance,_work=child)
            result=check(source,application,budget_work=allowance,_work=child)
            result['status']={'checked':'Found','refuted':'Refuted','incomplete':'Unknown'}[result['status']]
        except model_work.Exhausted:
            raise
        except (ValueError,KeyError,TypeError,IndexError,P.BudgetStop) as error:
            evidence=card(problem=machine.problem(identity()),candidate=entry,answer='Unknown',unresolved=[str(error)],
                          evidence={'coverage':{'completed':False,'work':child.used,'budget_work':allowance}})
            result={'status':'NotEvaluated' if remaining==0 else 'Unknown','refusal':str(error),
                    'candidate_sha256':digest(entry),'evidence_card':evidence,'authority':'none'}
        replies.append({'id':entry['id'],'result':result})
    need(read_bytes(path)==raw,'machine lens scope changed during checking');M.unchanged(machine)
    evidence,selected=list_card(machine.problem(identity()),manifest,replies,work.used,budget_work,
                               {'required':['source-pin','regeneration','coverage','restoration'],'total_transfer':'not-claimed',
                                'scope':'finite checked on the declared domain; no minimum-orbit or global claim'})
    return {'schema':'zal/machine-lens-candidates-result/1','status':evidence['result']['answer'],
            'candidates':replies,'selected_candidate':selected,'evidence_card':evidence,'authority':'none'}
