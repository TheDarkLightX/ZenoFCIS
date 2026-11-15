"""Independent brute-force oracle for the declared quality assurance fixtures.

No production checker, parser, type enumerator or evaluator imports. This is
not a command surface or an authority for proposed shifts.
"""
import itertools
import json
import re


class BoundExceeded(Exception):
    pass


def values(declaration):
    if declaration == 'bool':
        return [False, True]
    matched = re.fullmatch(r'int (-?\d+)\.\.=(-?\d+)', declaration)
    if not matched:
        raise ValueError('oracle fixture type unsupported')
    return list(range(int(matched[1]), int(matched[2]) + 1))


def trail(mask, n):
    pairs = list(itertools.combinations(range(n), 2))
    edges = [p for i, p in enumerate(pairs) if mask >> i & 1]
    # Dynamic programming over all edge subsets and possible endpoints.
    reached = {(0, vertex) for vertex in range(n)}
    for _ in edges:
        reached = {(used | (1 << i), b if last == a else a)
                   for used, last in reached for i, (a, b) in enumerate(edges)
                   if not (used >> i & 1) and last in (a, b)}
    return not edges or bool(reached)


def canonical(value):
    return json.dumps(value,sort_keys=True,separators=(',',':'),ensure_ascii=False)


def graph(op, mask, n, tick):
    edges=[]
    for i,pair in enumerate(itertools.combinations(range(n),2)):
        tick()
        if mask >> i & 1:edges.append(pair)
    if op=='even-or-two-odd':
        return sum(sum(v in edge for edge in edges)%2 for v in range(n)) in (0,2)
    if not edges:return True
    if op=='edge-connected':
        reached={edges[0][0]}
        while True:
            old=set(reached)
            for a,b in edges:
                tick()
                if a in reached or b in reached:reached.update((a,b))
            if old==reached:return all(a in reached and b in reached for a,b in edges)
    # Charge the specified ordered search traversal. Separately check the answer
    # by edge-subset dynamic programming, which shares no production code.
    def walk(v,remaining):
        tick()
        if not remaining:return True
        for i,(a,b) in enumerate(remaining):
            tick()
            if v in (a,b) and walk(b if v==a else a,remaining[:i]+remaining[i+1:]):return True
        return False
    measured=any(walk(v,tuple(edges)) for v in range(n))
    if measured!=trail(mask,n):raise ValueError('oracle graph algorithms disagree')
    return measured


def expression(term, env, bound):
    remaining = [bound]
    def tick():
        remaining[0] -= 1
        if remaining[0] < 0:
            raise BoundExceeded()
    def ev(t):
        tick()
        op = t[0]
        if op == 'const': return t[1]
        if op == 'var': return env[t[1]]
        if op == 'if': return ev(t[2] if ev(t[1]) else t[3])
        if op == 'not': return not ev(t[1])
        if op in ('and','or'):
            values=[ev(v) for v in t[1:]]
            return all(values) if op=='and' else any(values)
        a, b = ev(t[1]), ev(t[2])
        if op == 'eq': return canonical(a) == canonical(b)
        if op == 'ne': return canonical(a) != canonical(b)
        if op == 'add': return a + b
        if op == 'sub':return a-b
        if op == 'mul':return a*b
        if op == 'lt':return a<b
        if op == 'le':return a<=b
        if op == 'gt':return a>b
        if op == 'ge':return a>=b
        if op in ('trail-exists','even-or-two-odd','edge-connected'):return graph(op,a,b,tick)
        raise ValueError('oracle fixture expression unsupported: ' + op)
    return ev(term)


def answers(problem, x):
    return [y for y in values(problem['types'][problem['answer_type']])
            if expression(problem['predicate']['expression'], {'x': x, 'y': y}, problem['semantic_bound']['steps'])]


def check(source, target, shift):
    required = set(shift['required']) | {'exact': {'C1', 'C2'}, 'sound-for-yes': {'C1'}, 'sound-for-no': {'C2'}}[shift['strength']]
    failures = set()
    for x in values(source['types'][source['instance_type']]):
        try:
            u = expression(shift['encoder']['expression'], {'x': x}, shift['semantic_bound']['steps'])
        except BoundExceeded:
            failures.add('encoder'); continue
        if canonical(u) not in {canonical(v) for v in values(target['types'][target['instance_type']])}:
            failures.add('encoder'); continue
        p, q = answers(source, x), answers(target, u)
        if 'nonvacuity' in required and not q: failures.add('nonvacuity')
        if 'C2' in required and p and not q: failures.add('C2')
        if 'decoder' in shift:
            for z in q:
                try:
                    y = expression(shift['decoder']['program']['expression'], {'x': x, 'z': z}, shift['semantic_bound']['steps'])
                    if canonical(y) not in {canonical(v) for v in values(source['types'][source['answer_type']])}: failures.add('decoder')
                    elif 'C1' in required and canonical(y) not in {canonical(v) for v in p}: failures.add('C1')
                except BoundExceeded:
                    failures.add('decoder')
    return failures
