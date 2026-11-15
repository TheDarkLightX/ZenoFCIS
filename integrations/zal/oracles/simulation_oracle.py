"""Independent small-fixture trace oracle. No production imports or parser.

Reference transition systems here are mathematical QA tables, never an input
accepted by the production tool. Silent-cycle checks use transitive closure.
"""
from collections import deque


def check(abstract,concrete,initial_a,initial_c,images,projections,macros,required,L,K):
    bad=set();cases=dict.fromkeys(required,0)
    reachable={initial_c};todo=[initial_c]
    while todo:
        state=todo.pop()
        for accepted,next_state,reason in concrete[state].values():
            if accepted and next_state not in reachable:reachable.add(next_state);todo.append(next_state)
    if any(images.get(c) not in abstract for c in reachable):bad.add('state-map')
    if images.get(initial_c)!=initial_a:bad.add('genesis')
    for _,words in macros.values():
        if any(len(word)>L for word in words):bad.add('semantic-bound')
    start=(initial_c,None);states={start};todo=[start];edges={};taus={}
    while todo:
        c,phase=todo.pop();node=(c,phase);edges[node]=[];taus[node]=[]
        source=images.get(c)
        for letter,(accepted,next_c,reason) in concrete[c].items():
            role=projections[letter];target=None;next_phase=phase;valid=True
            if role=='tau':
                if not accepted:continue
                valid=images.get(next_c)==source
                if not valid and 'C1' in required:bad.add('C1')
            elif type(role) is tuple:
                name,position=role;target_letter,words=macros[name]
                if phase is None:matching=tuple(i for i,w in enumerate(words) if position==0 and w[0]==letter)
                elif phase[0]==name and phase[2]==position:matching=tuple(i for i in phase[1] if words[i][position]==letter)
                else:matching=()
                if not matching:
                    if accepted:bad.add('C1' if 'C1' in required else 'projection')
                    continue
                if all(position+1==len(words[i]) for i in matching):target=target_letter;next_phase=None
                else:
                    if not accepted:continue
                    next_phase=(name,matching,position+1);valid=images.get(next_c)==source
                    if not valid and 'C1' in required:bad.add('C1')
            else:target=role
            if target is not None:
                expected=abstract.get(source,{}).get(target)
                valid=expected is not None and (accepted,images.get(next_c),reason)==expected
                if not valid and 'C1' in required:bad.add('C1')
            if 'C1' in required:cases['C1']+=1
            destination=(next_c,next_phase)
            edges[node].append((destination,target,valid,accepted))
            if role=='tau':taus[node].append(destination)
            if destination not in states:states.add(destination);todo.append(destination)
    # Repeated Boolean relation composition detects tau cycles independently of
    # the production DFS. Walks of length K+1 refute its declared silent bound.
    relation={(s,t) for s in states for t in taus[s]}
    closure=set(relation)
    while True:
        extended=closure|{(s,u) for s,t in closure for v,u in closure if t==v}
        if extended==closure:break
        closure=extended
    if any(s==t for s,t in closure):bad.add('divergence')
    paths={(s,s) for s in states}
    for _ in range(K+1):paths={(s,u) for s,t in paths for v,u in relation if t==v}
    if paths and not any(s==t for s,t in closure):bad.add('semantic-bound')
    for node in states:
        state,phase=node;image=images.get(state)
        if image not in abstract:continue
        enabled={letter for letter,(accepted,_,_) in abstract[image].items() if accepted}
        if 'nonvacuity' in required:
            cases['nonvacuity']+=int(bool(enabled))
            if enabled and not any(outcome[0] for outcome in concrete[state].values()):bad.add('nonvacuity')
        if 'C2' in required:
            cases['C2']+=len(enabled);silent={node}
            while True:
                expanded=silent|{t for s in silent for t,label,valid,accepted in edges[s] if label is None and valid and accepted}
                if expanded==silent:break
                silent=expanded
            realised={label for s in silent for _,label,valid,accepted in edges[s] if label is not None and valid and accepted}
            if enabled-realised:bad.add('C2')
    vacuous={o for o,n in cases.items() if not n}
    return bad,vacuous
