"""Symmetry obligations and orbit safety search; full-arena certificates decide.

Partial-observation games first construct the full history-belief graph. Only its
safety fixed point is reduced. All maps, orbits and certificates are invocation-
owned; resource charges use the caller's existing solver budget.
"""
from collections import Counter

import behavior2 as B
import symmetry2 as S
from behavior import Refusal, canonical
from knowledge import construct, safety_certificate, Limit


def need(condition, obligation):
    if not condition: raise Refusal('Observation symmetry: ' + obligation)


def profile_obligations(model, profile):
    if not getattr(model, 'symmetries', ()): return
    views, costs = {row.state: row for row in profile.states}, dict(profile.costs)
    for name, declaration in model.symmetries:
        need(S.parts(declaration)[0] == 'names', name + ': state/event generators required by this context-free profile')
        permutation = S.rename(declaration)
        image = lambda value: permutation.get(value, value)
        need(all(costs[event] == costs[image(event)] for event in model.events), name + ': cost obligation')
        need({image(s) for s in profile.bad_states} == set(profile.bad_states), name + ': bad-state obligation')
        need({image(s) for s in profile.service_states} == set(profile.service_states), name + ': service-state obligation')
        observations = {}
        for state, view in views.items():
            other = views[image(state)]
            need(view.owner == other.owner, name + ': owner obligation')
            need({image(e) for e in view.events} == set(other.events), name + ': permitted-event obligation')
            need(observations.setdefault(view.observation, other.observation) == other.observation,
                 name + ': observation-label obligation')
        need(len(set(observations.values())) == len(observations), name + ': observation-label bijection')


def concrete_images(model, compiled, budget):
    arena, metadata = compiled['arena'], compiled['nodes']
    index = {canonical(row): i for i, row in enumerate(metadata)}
    result = []
    for name, declaration in model.symmetries:
        permutation = S.rename(declaration)
        image, labels = [], {}
        for i, row in enumerate(metadata):
            budget.charge()
            mapped = {key: permutation.get(value, value) if key in {'state','event'} else value for key,value in row.items()}
            need(canonical(mapped) in index, name + ': monitored state is not closed')
            target = index[canonical(mapped)]; image.append(target)
            need(arena.owners[i] == arena.owners[target] and (i in arena.marks) == (target in arena.marks),
                 name + ': monitored owner/bad obligation')
            need(labels.setdefault(arena.observations[i], arena.observations[target]) == arena.observations[target],
                 name + ': monitored observation consistency')
        need(sorted(image) == list(range(len(metadata))) and len(set(labels.values())) == len(labels), name + ': monitored permutation')
        need({image[root] for root in arena.roots} == set(arena.roots), name + ': root obligation')
        for i,row in enumerate(arena.edges):
            budget.charge(1 + len(row))
            mapped = Counter((permutation.get(action, action) if metadata[i]['phase'] == 'world' else action, image[target]) for action,target in row)
            need(mapped == Counter(arena.edges[image[i]]), name + ': monitored transition obligation')
        result.append((permutation, tuple(image)))
    return tuple(result)


def solve(model, compiled, budget):
    """Search only the orbit fixed point; lift its ranks to the full graph."""
    arena = compiled['arena']
    try:
        images = concrete_images(model,compiled,budget)
        graph = construct(arena,budget) if arena.partial else {
            'owners':list(arena.owners), 'edges':[[list(edge) for edge in row] for row in arena.edges],
            'roots':list(arena.roots), 'bad':[i in arena.marks for i in range(len(arena.owners))]}
        size = len(graph['owners'])
        need(size <= budget.states and sum(map(len,graph['edges'])) <= budget.edges, 'full graph exceeds caller allowance')
        if arena.partial:
            indices = {(tuple(node['belief']),node['action']):i for i,node in enumerate(graph['nodes'])}
            maps = []
            for permutation,image in images:
                translated = []
                for node in graph['nodes']:
                    budget.charge(1 + len(node['belief']))
                    key = (tuple(sorted(image[i] for i in node['belief'])), permutation.get(node['action'],node['action']))
                    need(key in indices,'history-belief graph is not closed under the generator')
                    translated.append(indices[key])
                need(sorted(translated) == list(range(size)), 'history-belief action is not a permutation')
                maps.append(tuple(translated))
        else: maps = [image for _,image in images]
        parent = list(range(size))
        def root(i):
            while parent[i] != i:
                budget.charge(); parent[i] = parent[parent[i]]; i = parent[i]
            return i
        for permutation in maps:
            for i,j in enumerate(permutation):
                budget.charge(); a,b = root(i),root(j)
                parent[max(a,b)] = min(a,b)
        representatives = sorted({root(i) for i in range(size)})
        positions = {representative:i for i,representative in enumerate(representatives)}
        classes = [positions[root(i)] for i in range(size)]
        owners, bad, edges = [],[],[]
        for representative in representatives:
            budget.charge(1 + len(graph['edges'][representative]))
            owners.append(graph['owners'][representative]); bad.append(graph['bad'][representative])
            targets = sorted({classes[t] for _,t in graph['edges'][representative]})
            edges.append([(str(target),target) for target in targets])
        # This independent local condition is sufficient for the safety quotient;
        # action labels remain on the full belief graph used by the certificate.
        for i,row in enumerate(graph['edges']):
            budget.charge(1 + len(row)); c = classes[i]
            need(graph['owners'][i] == owners[c] and graph['bad'][i] == bad[c] and
                 {classes[t] for _,t in row} == {t for _,t in edges[c]}, 'orbit transition/owner/bad consistency')
        quotient = safety_certificate(owners,edges,bad,budget)
        winning_classes = set(quotient['winning']); ranks_by_class = dict(quotient['ranks'])
        winning = [i for i in range(size) if classes[i] in winning_classes]
        ranks = {i:ranks_by_class[classes[i]] for i in range(size) if classes[i] in ranks_by_class}
        strategies, counters = [],[]
        for i,row in enumerate(graph['edges']):
            budget.charge(1 + len(row))
            if classes[i] in winning_classes and graph['owners'][i] == 0:
                strategies.append([i,next(a for a,t in row if classes[t] in winning_classes)])
            elif i in ranks and ranks[i] and graph['owners'][i] == 1:
                counters.append([i,next(a for a,t in row if t in ranks and ranks[t] < ranks[i])])
        certificate = {'kind':'safety','winning':winning,'strategy':strategies,'ranks':sorted(map(list,ranks.items())), 'counterstrategy':counters}
        packet = {'schema':'zeno-fcis/arena-certificate/2' if arena.schema.endswith('/2') else 'zeno-fcis/arena-certificate/1',
                  'game':arena.wire(),'knowledge':graph if arena.partial else None,'certificate':certificate}
        budget.charge(0)
        summary = {'generators':len(images),'concrete_nodes':len(arena.owners),'full_game_nodes':size,
                   'orbit_nodes':len(representatives),'classes':classes,
                   'search':'safety fixed point on orbits; full history-belief construction retained',
                   'certificate':'checked against the full concrete arena and full knowledge graph', 'optimality':'not-claimed'}
        return packet,summary
    except (Limit,RecursionError) as error:
        return {'status':'UNKNOWN','stop':str(error) or 'recursion bound','work':budget.work},None
