"""Independent local arena certificate checks; no solver or graph-builder imports."""
import time
from arena_spec import parse, need
from resource_policy import LEGACY, ResourcePolicy


class CheckerLimit(ValueError):
    """Observed exhaustion of this independent certificate-check invocation."""
    def __init__(self, name, allowance, observed):
        super().__init__('certificate checker ' + name + ' bound')
        self.record = dict(limit_name=name, allowance=allowance, observed=observed,
            unit='seconds' if name == 'checker_seconds' else 'work charges',
            coverage='certificate admission or semantic checking incomplete',
            measurement='independent checker invocation; structural item visits and elapsed monotonic seconds')


class CheckerBudget:
    """One version-2 budget, created before admission and never shared with search.

    Work counts structural item visits (including repeated passes); sort/set and
    equality operations are bracketed by charged visits and clock checkpoints.
    A zero allowance cannot produce even an empty completed certificate check.
    """
    def __init__(self, policy):
        self.policy = policy
        self.work = 0
        self.started = time.monotonic()

    def charge(self, count=1):
        self.work += count
        if self.work > self.policy.max_work:
            raise CheckerLimit('max_work', self.policy.max_work, self.work)
        elapsed = time.monotonic() - self.started
        if elapsed >= self.policy.checker_seconds:
            raise CheckerLimit('checker_seconds', self.policy.checker_seconds, elapsed)

    def each(self, values):
        for value in values:
            self.charge()
            yield value


def visits(values, budget):
    return values if budget is None else budget.each(values)


def mapping(rows, domain, message, *, budget=None):
    need(type(rows) is list, message)
    result = {}
    for row in visits(rows, budget):
        need(type(row) is list and len(row) == 2 and type(row[0]) is int
             and row[0] in domain and row[0] not in result, message)
        result[row[0]] = row[1]
    need(set(visits(result, budget)) == set(visits(domain, budget)), message)
    return result


def knowledge_graph(arena, g, *, policy, budget=None):
    """Check every submitted subset equation and reachability, without subset search."""
    if arena.schema.endswith('/2') and budget is None:
        budget = CheckerBudget(policy)
        budget.charge()
    need(type(g) is dict and set(visits(g, budget)) == {'nodes','roots','owners','bad','edges'}, 'knowledge fields')
    nodes, owners, bad, edges = (g[k] for k in ('nodes','owners','bad','edges'))
    n = len(nodes)
    need(0 < n <= policy.max_states and len(owners) == len(bad) == len(edges) == n, 'knowledge state coverage')
    need(sum(len(row) for row in visits(edges, budget)) <= policy.max_edges, 'knowledge edge bound')
    index = {}; end = time.monotonic() + policy.checker_seconds if budget is None else None; work = 0
    for i, node in visits(enumerate(nodes), budget):
        need(type(node) is dict and set(visits(node, budget)) == {'belief','action'}, 'knowledge reads hidden state')
        B, a = node['belief'], node['action']
        need(type(B) is list, 'belief encoding')
        if budget is None:
            work += len(B)
            need(work <= policy.max_work and time.monotonic() < end, 'knowledge checker bound')
        need(type(B) is list and B and all(type(s) is int and 0 <= s < len(arena.owners) for s in visits(B, budget))
             and B == sorted(set(B)), 'belief encoding')
        need(len({arena.observations[s] for s in visits(B, budget)}) == 1, 'belief observation uniformity')
        need(a is None or type(a) is str and arena.owners[B[0]] == 0
             and a in {x for x, _ in visits(arena.edges[B[0]], budget)}, 'knowledge action')
        key = (tuple(B), a); need(key not in index, 'duplicate belief'); index[key] = i
        need(type(owners[i]) is int and owners[i] == (1 if a is not None else arena.owners[B[0]]), 'belief owner')
        need(type(bad[i]) is bool and bad[i] == any(s in arena.marks for s in visits(B, budget)), 'belief bad predicate')
    def groups(states):
        parts = {}
        for s in visits(states, budget): parts.setdefault(arena.observations[s], set()).add(s)
        result = []
        for obs, B in visits(sorted(parts.items()), budget):
            target = index.get((tuple(sorted(B)), None))
            need(target is not None, 'missing knowledge state')
            result.append([obs, target])
        return result
    need(g['roots'] == [t for _, t in groups(arena.roots)] and all(type(i) is int for i in visits(g['roots'], budget)), 'knowledge roots')
    for i, node in visits(enumerate(nodes), budget):
        B, a = node['belief'], node['action']; expected = []
        if a is None and arena.owners[B[0]] == 0:
            for action, _ in visits(arena.edges[B[0]], budget):
                target = index.get((tuple(B), action)); need(target is not None, 'missing knowledge state')
                expected.append([action, target])
        else:
            targets = set()
            for s in visits(B, budget):
                if budget is None:
                    work += len(arena.edges[s]) + 1
                    need(work <= policy.max_work and time.monotonic() < end, 'knowledge checker bound')
                targets.update(t for action, t in visits(arena.edges[s], budget) if a is None or action == a)
            expected = groups(targets)
        need(edges[i] == expected and all(type(t) is int for _, t in visits(edges[i], budget)), 'knowledge transition coverage')
    seen = set(g['roots']); todo = list(seen)
    for i in visits(todo, budget):
        for _, t in visits(edges[i], budget):
            if t not in seen: seen.add(t); todo.append(t)
    need(len(seen) == n, 'unreachable knowledge state')
    if budget is not None: budget.charge(0)
    return owners, edges, bad, g['roots']


def safety(owners, edges, bad, cert, *, budget=None):
    need(set(visits(cert, budget)) == {'kind','winning','strategy','ranks','counterstrategy'}, 'strategy fields; hidden reads forbidden')
    n = len(owners); W = cert['winning']
    need(type(W) is list and all(type(i) is int and 0 <= i < n for i in visits(W, budget))
         and W == sorted(set(W)), 'winning set encoding')
    W = set(W); L = set(visits(range(n), budget)) - W
    sigma = mapping(cert['strategy'], {i for i in visits(W, budget) if owners[i] == 0}, 'observation strategy coverage', budget=budget)
    ranks = mapping(cert['ranks'], L, 'certificate state coverage', budget=budget)
    need(all(type(r) is int and 0 <= r <= n for r in visits(ranks.values(), budget)), 'rank encoding')
    tau = mapping(cert['counterstrategy'], {i for i in visits(L, budget) if owners[i] == 1 and ranks[i]}, 'counterstrategy coverage', budget=budget)
    for i, row in visits(enumerate(edges), budget):
        if i in W:
            need(not bad[i], 'unsafe winning belief')
            selected = [t for a, t in visits(row, budget) if a == sigma[i]] if owners[i] == 0 else [t for _, t in visits(row, budget)]
            need(selected and all(t in W for t in visits(selected, budget)), 'winning closure')
        else:
            r = ranks[i]
            need((r == 0) == bool(bad[i]), 'rank zero iff bad')
            if not r: continue
            selected = [t for a, t in visits(row, budget) if a == tau[i]] if owners[i] == 1 else [t for _, t in visits(row, budget)]
            need(selected and all(t in ranks and ranks[t] < r for t in visits(selected, budget)), 'losing rank decrease')
    return W


def check(packet, expected=None, *, policy=None):
    need(packet['schema'] in ('zeno-fcis/arena-certificate/1', 'zeno-fcis/arena-certificate/2'), 'arena certificate schema')
    modern = packet['schema'].endswith('/2')
    need(not modern or type(policy) is ResourcePolicy, 'explicit certificate resource policy required')
    policy = policy if modern else LEGACY
    budget = CheckerBudget(policy) if modern else None
    if budget is not None: budget.charge()
    need(set(visits(packet, budget)) == {'schema','game','knowledge','certificate'}, 'certificate packet fields')
    arena = parse(packet['game'], policy=policy, budget=budget)
    need(arena.schema.endswith('/2') == modern, 'arena and certificate versions differ')
    if expected is not None: need(arena == expected, 'arena subject mismatch')
    if arena.partial:
        owners, edges, bad, roots = knowledge_graph(arena, packet['knowledge'], policy=policy, budget=budget)
    else:
        need(packet['knowledge'] is None, 'perfect information knowledge field')
        owners, edges, roots = arena.owners, arena.edges, arena.roots
        bad = [i in arena.marks for i in visits(range(len(owners)), budget)]
    cert = packet['certificate']
    if arena.kind == 'safety':
        need(cert['kind'] == 'safety', 'certificate objective')
        W = safety(owners, edges, bad, cert, budget=budget)
    else:
        W = omega(arena, cert, policy=policy, budget=budget)
    root_mapping = [dict(knowledge_root=i, concrete_roots=list(visits(packet['knowledge']['nodes'][i]['belief'], budget)))
                    for i in visits(roots, budget)] if arena.partial else []
    concrete_winning = {s for row in visits(root_mapping, budget) if row['knowledge_root'] in W
                        for s in visits(row['concrete_roots'], budget)} if arena.partial else W
    winning = [i for i in visits(arena.roots, budget) if i in concrete_winning]
    losing = [i for i in visits(arena.roots, budget) if i not in concrete_winning]
    result = dict(evidence='certified winning strategy' if set(visits(roots, budget)) <= W else 'certified unrealizability',
                objective=arena.kind, winning_roots=list(winning), losing_roots=list(losing),
                winning_concrete_roots=winning, losing_concrete_roots=losing,
                winning_knowledge_roots=[i for i in visits(roots, budget) if i in W] if arena.partial else [],
                losing_knowledge_roots=[i for i in visits(roots, budget) if i not in W] if arena.partial else [],
                root_mapping=root_mapping, states=len(owners),
                scope='sure winning in the declared finite arena; no native execution or runtime authority')
    if budget is not None:
        budget.charge(0)
        result['checker_work'] = budget.work
    return result


def cyclic_components(vertices, edges, *, budget=None):
    """Iterative Kosaraju; returns SCCs with a cycle, including singleton loops."""
    seen=set(); order=[]
    for root in visits(sorted(vertices), budget):
        if root in seen: continue
        seen.add(root); stack=[(root,iter(edges[root]))]
        while stack:
            if budget is not None: budget.charge()
            i,following=stack[-1]
            target=next(following,None)
            if target is None:
                order.append(i); stack.pop()
            elif target in vertices and target not in seen:
                seen.add(target); stack.append((target,iter(edges[target])))
    reverse={i:[] for i in visits(vertices, budget)}
    for i in visits(vertices, budget):
        for t in visits(edges[i], budget):
            if t in vertices: reverse[t].append(i)
    seen=set()
    for root in visits(reversed(order), budget):
        if root in seen: continue
        C={root}; seen.add(root); todo=[root]
        for i in visits(todo, budget):
            for t in visits(reverse[i], budget):
                if t not in seen: seen.add(t); C.add(t); todo.append(t)
        if len(C)>1 or root in edges[root]: yield C


def omega(arena,cert, *, policy=None, budget=None):
    """Check positional witnesses by closure and *all* adverse priority cycles.

    An SCC's largest priority alone is insufficient: it may contain a smaller
    adverse subcycle. Check each priority-induced subgraph separately.
    """
    need(not arena.schema.endswith('/2') or type(policy) is ResourcePolicy, 'explicit omega resource policy required')
    policy = LEGACY if policy is None else policy
    if arena.schema.endswith('/2') and budget is None:
        budget = CheckerBudget(policy)
        budget.charge()
    need(cert['kind']==arena.kind,'certificate objective')
    need(set(visits(cert, budget))==({'kind','winning','strategy','counterstrategy','ranks'} if arena.kind=='reachability'
                     else {'kind','winning','strategy','counterstrategy'}),'omega certificate fields')
    n=len(arena.owners); W=cert['winning']
    need(type(W) is list and all(type(i) is int and 0<=i<n for i in visits(W, budget)) and W==sorted(set(W)), 'winning state coverage')
    W=set(W); regions=[W,set(visits(range(n), budget))-W]
    witnesses=[mapping(cert['strategy'],{i for i in visits(W, budget) if arena.owners[i]==0 and
                         (arena.kind!='reachability' or i not in arena.marks)},'controller strategy coverage', budget=budget),
               mapping(cert['counterstrategy'],{i for i in visits(regions[1], budget) if arena.owners[i]==1},'environment strategy coverage', budget=budget)]
    if arena.kind=='parity': p=arena.marks
    elif arena.kind=='buchi': p=tuple(2 if i in arena.marks else 1 for i in visits(range(n), budget))
    elif arena.kind=='co-buchi': p=tuple(0 if i in arena.marks else 1 for i in visits(range(n), budget))
    else: p=None
    end=time.monotonic()+policy.checker_seconds if budget is None else None; work=0
    for player,R in enumerate(regions):
        selected={}
        for i in visits(R, budget):
            if arena.kind=='reachability' and i in arena.marks and player==0:
                selected[i]=[]; continue
            choice=witnesses[player].get(i)
            row=[t for a,t in visits(arena.edges[i], budget) if arena.owners[i]!=player or a==choice]
            need(row and all(t in R for t in visits(row, budget)),'omega winning closure')
            selected[i]=row
        if arena.kind=='reachability':
            if player==0:
                ranks=mapping(cert['ranks'],R,'reachability rank coverage', budget=budget)
                need(all(type(r) is int and 0<=r<=n for r in visits(ranks.values(), budget)),'reachability rank encoding')
                for i in visits(R, budget):
                    need((ranks[i]==0)==(i in arena.marks),'reachability target rank')
                    need(all(ranks[t]<ranks[i] for t in visits(selected[i], budget)),'reachability rank decrease')
            else: need(not R.intersection(visits(arena.marks, budget)),'avoidance target exclusion')
            continue
        for d in visits(sorted({p[i] for i in visits(R, budget)}), budget):
            if d % 2 == player: continue
            vertices={i for i in visits(R, budget) if p[i]<=d}
            if budget is None:
                work+=len(R)+sum(len(selected[i]) for i in vertices)
                need(work<=policy.max_work and time.monotonic()<end,'omega checker bound')
            for C in cyclic_components(vertices,selected,budget=budget):
                need(not any(p[i]==d for i in visits(C, budget)),'adverse parity cycle')
    if budget is not None: budget.charge(0)
    return W
