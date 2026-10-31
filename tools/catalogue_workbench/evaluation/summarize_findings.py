"""Deterministic descriptive tables from every retained intended-candidate run."""
import csv
import json
from collections import Counter, defaultdict
from pathlib import Path

HERE = Path(__file__).parent

def span(values):
    lo, hi = min(values), max(values)
    return str(lo) if lo == hi else f'{lo}–{hi}'

def main():
    data = json.loads((HERE/'RESULTS.json').read_text())
    rows = []
    for case in data['results']:
        for run in case['runs']:
            if not run['negative_control']:
                rows.append({'case_id': case['case_id'], 'candidate_id': '>'.join(run['steps']),
                             'status': run['status'], **run.get('costs', {})})
    fields = ['case_id', 'candidate_id', 'status'] + sorted(set().union(*(set(r)-{'case_id','candidate_id','status'} for r in rows)))
    with (HERE/'all_intended_operation_vectors.csv').open('w') as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader(); writer.writerows(rows)
    text = '''# Independent evaluation findings

## Answer to “did it produce strong algorithms?”

**It now executes and finitely qualifies nontrivial compositions of known algorithms.**
This is stronger than a recipe catalogue or a UI selecting one implementation.
It is still a closed typed grammar, not open-ended algorithm invention. It does not
prove arbitrary-size implementation correctness or runtime speed.

The actual pinned ZAL routing plus host checker enumerated **19 batch plans**
(4 equivalent,9 refuted,6 refused) and **5 graph plans** (4 equivalent,1 refuted).
Both exported finite receipts were actually replayed. Qualified batch routes are
independent binary and sort/indexed-position → cursor, finger-binary or gallop →
scatter. Graph routes include repeated BFS, raw bitset closure, SCC condensation
→ DAG BFS, and SCC condensation → topological bitset index → original-query lookup.
The engine returns the qualified set **unranked**, with no selected speed winner.

The independently frozen larger experiment has **72 workloads**:24 batch and48
graph. **All342 applicable intended-candidate executions match the independent
reference exactly**;18 intended ordered-only routes correctly refuse unsorted
query sequences. Across all696 executions, including controls,501 match,141 refute
a control, and54 are inapplicable. Matching controls on some workloads do not turn
them into qualified algorithms. Complete finite and larger outcomes are retained.

## What the workload evidence does—and does not—show

- Dense/skewed ordered batches can drastically reduce **search comparisons**, but
  mapping, validation and sorting remain visible. Finger-binary is an important
  stronger baseline for sparse queries. No universal best batch route emerges.
- SCC condensation can drastically reduce query traversal work on cyclic graphs.
  Index lookup eliminates query edge traversal by paying preprocessing work;
  raw closure is retained as a strong competing index, not hidden behind naive BFS.
- SCC+DAG BFS is dominated in the recorded componentwise vector on13 of48 graph
  cases (including all12 DAG cases). This negative result matters: composition
  adds needless quotient work when the input is already a DAG.
- Direct binary remains on the recorded batch Pareto frontier for all24 cases.
  Repeated BFS, raw closure and SCC+topological index remain on the graph frontier
  for all48 cases because their preprocessing/query operation tradeoffs differ.
  This is not evidence that every frontier candidate is equally fast.
- Low- and high-query graph cases use independently generated graphs; do not infer
  an exact amortization break-even by subtracting their counters.

The following ranges cover **all3 prespecified replications**, not selected wins.
They show selected logical operation dimensions, not summed costs or cycles.
The complete72-case vectors (including smaller sizes and conditional routes) are
in `RESULTS.json` and `all_intended_operation_vectors.csv`.

## Batch n=4096: globally qualified routes only

`sort+...` includes attaching positions, stable query sorting and scattering results.
Ordered-only conditional routes are retained in the full data but excluded here
because they do not qualify for the arbitrary-query host contract.

|Regime|Route|Search comparisons|Sort comparisons|Sort moves|
|---|---|---:|---:|---:|
'''
    groups = defaultdict(list)
    for row in rows:
        parts = row['case_id'].split('/')
        candidate = row['candidate_id']
        if parts[0] == 'batch' and parts[1] == '4096' and row['status'] == 'match' and 'require_order' not in candidate:
            name = 'direct binary' if 'direct_binary' in candidate else 'sort+' + ('finger binary' if 'finger_binary' in candidate else 'cursor' if 'cursor' in candidate else 'gallop')
            groups[(parts[2], name)].append(row)
    for (regime, name), group in sorted(groups.items()):
        text += f'|{regime}|{name}|' + '|'.join(span([r[k] for r in group]) for k in ('search_comparisons','sort_comparisons','sort_moves')) + '|\n'
    text += '''
All n=4096 routes validate4095 array adjacencies and n+q elements. Sort routes also
perform2q mapping writes,q output writes,2q intermediate validation visits and5q
intermediate validation predicates; direct binary does not need these intermediate
maps. These additional dimensions must not disappear behind the comparison table.

## Graph n=129: all four globally qualified routes

Preprocessing edge visits and bitset updates are different operation categories.
A Python big-integer bitset operation is not one fixed-cost machine instruction.

|Regime/query count|Route|Preprocessing edge visits|Preprocessing bitset updates|Query edge visits|Query bitset tests|
|---|---|---:|---:|---:|---:|
'''
    groups = defaultdict(list)
    for row in rows:
        parts = row['case_id'].split('/')
        candidate = row['candidate_id']
        if parts[0] == 'graph' and parts[1] == '129' and row['status'] == 'match':
            name = ('repeated BFS' if 'repeated_bfs' in candidate else 'raw closure' if 'warshall' in candidate else 'SCC+DAG BFS' if 'dag_bfs' in candidate else 'SCC+topological index')
            groups[(parts[2]+'/'+parts[3],name)].append(row)
    for (regime,name), group in sorted(groups.items()):
        text += f'|{regime}|{name}|' + '|'.join(span([r[k] for r in group]) for k in ('preprocessing.edge_visits','preprocessing.bitset_updates','queries.edge_visits','queries.bitset_tests')) + '|\n'
    text += '''
Schema/edge/query validation, vertex visits/initializations, component assignments,
query remapping, bitset tests and answer projections are retained in the full data.
These tables are not a total-cost model. Sparse graph-meter dimensions are explicitly
normalized to zero only for instrumented fields; uninstrumented work is not assumed
zero. Counters may overlap (e.g. ordered validation predicates/comparisons).

## Limits and next evidence gate

No runtime timing was run. No novel technique is claimed. Before any speed study,
review the frozen correctness/counter results, approve the exact balanced timing
plan described in README, and freeze platform, sources and workloads. The useful
next engineering step is contract-aware workload selection over qualified candidates,
not declaring the shortest pipeline fastest. Larger task families require executable
primitives and proof obligations, not just more catalogue metadata.
'''
    (HERE/'FINDINGS.md').write_text(text)

if __name__ == '__main__':
    main()
