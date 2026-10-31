"""Pure thresholded unit-cost Levenshtein proposals, no global mutable state."""
from dataclasses import dataclass

@dataclass(frozen=True)
class Work:
    validation_items: int = 0
    affix_comparisons: int = 0
    initialization_visits: int = 0
    scanned_cells: int = 0
    eligible_cells: int = 0
    evaluated_cells: int = 0
    pruned_states: int = 0
    rows: int = 0
    peak_states: int = 0

VARIANTS = ('band', 'trim_band', 'corridor', 'active')

def valid(a,b,k):
    return type(a) is tuple and type(b) is tuple and type(k) is int and all(type(x) is int for x in a) and all(type(x) is int for x in b)

def distance(a,b,k,variant='active'):
    return audited(a,b,k,variant)[0]

def audited(a,b,k,variant='active'):
    # Shape errors precede negative thresholds, before any sequence equality.
    if not valid(a,b,k):
        return ('reject','invalid-shape'), Work()
    if k < 0:
        return ('reject','negative-threshold'), Work(validation_items=len(a)+len(b))
    if type(variant) is not str or variant not in VARIANTS:
        return ('reject','invalid-variant'), Work(validation_items=len(a)+len(b))
    validation = len(a)+len(b)
    affix=initial=scan=eligible_count=evals=pruned=rows=peak=0
    def finish(result):
        return result, Work(validation,affix,initial,scan,eligible_count,evals,pruned,rows,peak)
    if abs(len(a)-len(b)) > k:
        return finish(('above_threshold',))
    if variant != 'band':
        start=0
        while start < min(len(a),len(b)):
            affix += 1
            if a[start] != b[start]: break
            start += 1
        end_a,end_b=len(a),len(b)
        while end_a > start and end_b > start:
            affix += 1
            if a[end_a-1] != b[end_b-1]: break
            end_a-=1; end_b-=1
        a,b=a[start:end_a],b[start:end_b]
    if len(a) < len(b): a,b=b,a
    m,n=len(a),len(b)
    if n == 0:
        return finish(('distance',m) if m<=k else ('above_threshold',))
    inf=k+1
    # No user-supplied bound controls allocation: row states are bounded by n+1.
    prev={}
    two_ended=variant in ('corridor','active')
    active=variant=='active'
    slack=(k-(m-n))//2
    def eligible(i,j):
        return not two_ended or abs(i-j)+abs((m-i)-(n-j)) <= k
    for j in range(min(n,k)+1):
        initial += 1
        if eligible(0,j): prev[j]=j
    peak=len(prev)
    for i in range(1,m+1):
        current={}
        low=max(0,i-(m-n)-slack) if two_ended else max(0,i-k)
        high=min(n,i+slack) if two_ended else min(n,i+k)
        for j in range(low,high+1):
            scan += 1
            if not eligible(i,j): continue
            eligible_count += 1
            if j==0:
                value=i
            else:
                deletion=prev.get(j,inf)
                insertion=current.get(j-1,inf)
                diagonal=prev.get(j-1,inf)
                if active and deletion==insertion==diagonal==inf:
                    continue
                evals += 1
                value=min(deletion+1,insertion+1,diagonal+(a[i-1]!=b[j-1]),inf)
            if active and value+abs((m-i)-(n-j))>k:
                pruned += 1
            else:
                current[j]=value
        rows+=1
        peak=max(peak,len(prev)+len(current))
        if not current or min(current.values())>k:
            return finish(('above_threshold',))
        prev=current
    result=prev.get(n,inf)
    return finish(('distance',result) if result<=k else ('above_threshold',))

def mutant(a,b,k,mode):
    if mode=='strict_threshold':
        result=distance(a,b,k)
        return ('above_threshold',) if result==('distance',k) else result
    if mode=='hamming_only':
        if len(a)!=len(b): return ('above_threshold',)
        d=sum(x!=y for x,y in zip(a,b))
        return ('distance',d) if d<=k else ('above_threshold',)
    if mode=='diagonal_only':
        d=sum(x!=y for x,y in zip(a,b))+abs(len(a)-len(b))
        return ('distance',d) if d<=k else ('above_threshold',)
    raise ValueError('unknown-mutant')
