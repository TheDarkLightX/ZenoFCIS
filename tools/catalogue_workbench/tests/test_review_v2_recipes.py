"""Independent review: live fixed recipes, not proof or synthesis admission."""
import hashlib
import dataclasses
import itertools
import json
import math
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import types
import unittest
from unittest.mock import patch

import known_recipe_examples as examples
from known_recipe_examples._registry import RECIPES
from known_recipe_examples._pins import PINS


def subsequences(a):
    return {tuple(a[i] for i in range(len(a)) if bits >> i & 1)
            for bits in range(1 << len(a))}


def edit(a, b):
    # Exhaustive recursive specification, deliberately not banded/rolling DP.
    if not a or not b:
        return len(a) + len(b)
    return min(edit(a[1:], b) + 1, edit(a, b[1:]) + 1,
               edit(a[1:], b[1:]) + (a[0] != b[0]))


def closure(n, edges):
    r = [[i == j for j in range(n)] for i in range(n)]
    for u, v, *_ in edges:
        r[u][v] = True
    changed = True
    while changed:
        changed = False
        for i, j, k in itertools.product(range(n), repeat=3):
            if r[i][k] and r[k][j] and not r[i][j]:
                r[i][j] = True
                changed = True
    return r


def simple_distances(n, edges, start):
    # Enumerate all simple paths, independent of queue/heap/relaxation code.
    distances = [None] * n
    distances[start] = 0
    adjacency = {i: [] for i in range(n)}
    for edge in edges:
        u, v = edge[:2]
        adjacency[u].append((v, edge[2] if len(edge) == 3 else 1))
    def visit(u, seen, cost):
        for v, w in adjacency[u]:
            if v not in seen:
                value = cost + w
                if distances[v] is None or value < distances[v]:
                    distances[v] = value
                visit(v, seen | {v}, value)
    visit(start, {start}, 0)
    return tuple(distances)


def oracle(module, function, args):
    """No candidate, catalogue expected field, or saved result is read here."""
    if function == 'lower_bound':
        a, q = args
        return ('ok', sum(x < q for x in a))
    if function == 'upper_bound':
        a, q = args
        return ('ok', sum(x <= q for x in a))
    if function == 'equal_range':
        a, q = args
        return ('ok', sum(x < q for x in a), sum(x <= q for x in a), a.count(q), q in a)
    if function == 'stable_merge_sort':
        return ('ok', tuple(sorted(args[0], key=lambda row: row[0])))
    if function == 'prefix_range_sum':
        a, lo, hi = args
        return ('ok', sum(a[lo:hi]))
    if function == 'maximum_subarray':
        a, = args
        return ('ok', max(sum(a[i:j]) for i in range(len(a)+1) for j in range(i, len(a)+1)))
    if function in ('bfs', 'dijkstra', 'shortest_distances'):
        result = ('ok', simple_distances(*args))
        return result + ('',) if function == 'shortest_distances' else result
    if function == 'topo':
        n, edges = args
        return ('ok', min(p for p in itertools.permutations(range(n))
                          if all(p.index(u) < p.index(v) for u,v in edges)))
    if function == 'kruskal':
        n, edges = args
        original = closure(n, tuple(edges) + tuple((v,u,w) for u,v,w in edges))
        partitions = {tuple(i for i in range(n) if original[v][i]) for v in range(n)}
        forests = []
        for subset in itertools.combinations(edges, n-len(partitions)):
            reach = closure(n, tuple(subset) + tuple((v,u,w) for u,v,w in subset))
            if reach == original:
                ordered = tuple(sorted(subset, key=lambda e: (e[2],e[0],e[1])))
                forests.append((sum(e[2] for e in ordered), tuple((w,u,v) for u,v,w in ordered), ordered))
        return ('ok', min(forests)[2])
    if function == 'lcs':
        return ('ok', max(map(len, subsequences(args[0]) & subsequences(args[1]))))
    if function in ('edit_distance', 'distance'):
        d = edit(args[0], args[1])
        if function == 'distance':
            return ('distance', d) if d <= args[2] else ('above_threshold', None)
        return ('ok', d)
    if function == 'knapsack':
        items, capacity = args
        subsets = (tuple(items[i] for i in range(len(items)) if bits >> i & 1)
                   for bits in range(1 << len(items)))
        return ('ok', max(sum(v for w,v in ss) for ss in subsets if sum(w for w,v in ss) <= capacity))
    if function == 'interval_schedule':
        intervals, = args
        priority = sorted(range(len(intervals)), key=lambda i: (intervals[i][1], intervals[i][0], i))
        possible = []
        for bits in range(1 << len(intervals)):
            selected = tuple(i for i in priority if bits >> i & 1)
            if all(intervals[i][1] <= intervals[j][0] for i,j in zip(selected,selected[1:])):
                possible.append(selected)
        best = min(possible, key=lambda p: (-len(p), tuple(priority.index(i) for i in p)))
        return ('ok', best)
    if function == 'power':
        return ('ok', math.prod([args[0]] * args[1]))
    if function == 'gcd':
        return ('ok', max(d for d in range(1, min(map(abs,args))+1) if all(x % d == 0 for x in args)))
    if function == 'integer_sqrt':
        return ('ok', max(i for i in range(args[0]+1) if i*i <= args[0]))
    if function == 'window_extrema':
        a, k = args
        rows = []
        for start in range(len(a)-k+1):
            indices = range(start,start+k)
            lo = min(indices, key=lambda i: (a[i],i))
            hi = min(indices, key=lambda i: (-a[i],i))
            rows.append((a[lo],lo,a[hi],hi))
        return ('ok', tuple(rows))
    if function == 'batch':
        a, qs = args
        return ('ok', tuple(sum(x < q for x in a) for q in qs))
    if function == 'scc':
        n, edges = args
        r = closure(n, edges)
        components = tuple(sorted({tuple(j for j in range(n) if r[i][j] and r[j][i]) for i in range(n)}))
        mapping = tuple(next(k for k,c in enumerate(components) if i in c) for i in range(n))
        quotient = tuple(sorted({(mapping[u],mapping[v]) for u,v in edges if mapping[u] != mapping[v]}))
        return ('ok', components, mapping, quotient)
    if function == 'build':
        old, = args
        new = old[:1] + (5,) + old[2:]
        return ('ok',sum(old),sum(new),sum(old[1:3]),sum(new[1:3]),sum(old))
    raise ValueError((module,function))


class IndependentRecipeReview(unittest.TestCase):
    def test_all24_independent_semantics_and_output_bound(self):
        self.assertEqual(len(RECIPES),24)
        for identifier,module,function,args,_expected,_projection,_reason in RECIPES:
            with self.subTest(identifier=identifier):
                expected = json.loads(json.dumps(oracle(module,function,args)))
                result = examples.run_example(identifier)
                # JSON serialization is type-sensitive (unlike True == 1).
                self.assertEqual(json.dumps(result['output']),json.dumps(expected))
                self.assertEqual(json.dumps(result['reference']),json.dumps(expected))
                self.assertEqual(result['status'],'example-agreement')
                self.assertIs(result['executed'],True)
                self.assertEqual(result['authority'],'none')
                self.assertLess(len(json.dumps(result).encode()),32768)

    def test_each_run_actually_invokes_its_registered_candidate(self):
        class Invoked(Exception):
            pass
        real_load = examples._load
        for identifier,module,function,*_ in RECIPES:
            def traced_load(verified, module=module, function=function):
                loaded = real_load(verified)
                def signal(*args):
                    raise Invoked()
                setattr(loaded[module],function,signal)
                return loaded
            with self.subTest(identifier=identifier), patch.object(examples,'_load',traced_load):
                with self.assertRaises(Invoked):
                    examples.run_example(identifier)

    def test_each_fixture_detects_live_wrong_results(self):
        real_load = examples._load
        for identifier,module,function,args,_expected,projection,_reason in RECIPES:
            def wrong_load(verified, module=module, function=function, projection=projection):
                loaded = real_load(verified)
                original = getattr(loaded[module], function)
                if projection == 'persistent':
                    query = loaded[module].query
                    loaded[module].query = lambda *a: query(*a) + 1
                else:
                    def wrong(*a):
                        raw = original(*a)
                        if dataclasses.is_dataclass(raw):
                            return dataclasses.replace(raw, status='review-injected-wrong')
                        return ('review-injected-wrong',) + raw[1:]
                    setattr(loaded[module], function, wrong)
                return loaded
            with self.subTest(identifier=identifier), patch.object(examples,'_load',wrong_load):
                result = examples.run_example(identifier)
                self.assertIs(result['executed'],True)
                self.assertIs(result['equal'],False)
                self.assertEqual(result['status'],'example-mismatch')
                self.assertEqual(json.dumps(result['reference']),json.dumps(oracle(module,function,args)))

    def test_every_source_pin_refuses_before_any_import(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)/'known_recipe_examples'
            shutil.copytree(examples._ROOT,root,ignore=shutil.ignore_patterns('__pycache__'))
            for name,pin in PINS.items():
                candidate = next(row for row in RECIPES if name in examples._dependencies(row[1]))
                target = root/pin['path']
                saved = target.read_bytes()
                try:
                    target.write_bytes(saved+b'\nraise RuntimeError("forged reviewed source")\n')
                    with patch.object(examples,'_ROOT',root), patch.object(examples,'_load') as load:
                        result = examples.run_example(candidate[0])
                        self.assertEqual(result['status'],'source_changed')
                        self.assertIs(result['executed'],False)
                        load.assert_not_called()
                finally:
                    target.write_bytes(saved)

    def test_common_namespace_collision_is_ignored_and_not_overwritten(self):
        hostile = types.ModuleType('common')
        hostile.integer_tuple = lambda *args: False
        with patch.dict(sys.modules, {'common':hostile, 'candidate':hostile}):
            before_path = list(sys.path)
            for row in examples.inventory():
                self.assertTrue(examples.run_example(row['id'])['equal'])
            self.assertIs(sys.modules['common'],hostile)
            self.assertIs(sys.modules['candidate'],hostile)
            self.assertEqual(sys.path,before_path)
            self.assertFalse(any(k.startswith('known_recipe_examples.reviewed.') for k in sys.modules))

    def test_exact_id_rejection_before_loading(self):
        class Alias(str):
            pass
        for bad in (True, 1, None, [], {}, Alias('algo.bfs.v1'), '../sources/graphs.py',
                    'https://example.org/source.py', 'algo.bfs.v1\x00', 'algo.bfs.v1 ', ''):
            with patch.object(examples,'_load') as load:
                with self.assertRaises(ValueError):
                    examples.run_example(bad)
                load.assert_not_called()

    def test_15_fixed_source_pins_and_no_fixture_resource_channels(self):
        provenance = json.loads((examples._ROOT/'provenance.json').read_text())
        self.assertEqual(provenance['sources'],PINS)
        self.assertEqual(len(PINS),15)
        for name,pin in PINS.items():
            self.assertEqual(Path(pin['path']).parts,('sources',name+'.py'))
            self.assertEqual(hashlib.sha256((examples._ROOT/pin['path']).read_bytes()).hexdigest(),pin['sha256'])
        def leaves(value):
            if type(value) is tuple:
                self.assertLessEqual(len(value),6)
                for item in value:
                    leaves(item)
            else:
                self.assertIs(type(value),int)
                self.assertLessEqual(abs(value),84)
        for _id,_module,_function,args,*_ in RECIPES:
            leaves(args)

    def test_postimport_adapter_identity_edits_refuse_normal_and_optimized(self):
        for optimization in ([],['-O']):
            for filename in ('__init__.py','_registry.py','_pins.py'):
                with self.subTest(optimization=optimization,filename=filename), tempfile.TemporaryDirectory() as directory:
                    shutil.copytree(examples._ROOT,Path(directory)/'known_recipe_examples',ignore=shutil.ignore_patterns('__pycache__'))
                    script = "import sys\nsys.path.insert(0,sys.argv[1])\nfrom pathlib import Path\nimport known_recipe_examples as x\nif not x.run_example('algo.lower-bound.v1')['equal']: raise SystemExit(10)\np=Path(sys.argv[1])/'known_recipe_examples'/sys.argv[2]\np.write_bytes(p.read_bytes()+b'\\n# post-import identity drift\\n')\nx._load=lambda _: (_ for _ in ()).throw(RuntimeError('LOADER MUST NOT RUN'))\nr=x.run_example('algo.lower-bound.v1')\nif r['status']!='source_changed' or r['executed'] or r['equal']: raise SystemExit(11)\nif any(row['executable'] for row in x.inventory()): raise SystemExit(12)\nprint('adapter-identity-refusal-ok')\n"
                    run=subprocess.run([sys.executable,*optimization,'-I','-B','-c',script,directory,filename],cwd=directory,capture_output=True,text=True,timeout=10)
                    self.assertEqual(run.returncode,0,run.stderr)
                    self.assertEqual(run.stdout.strip(),'adapter-identity-refusal-ok')

    def test_isolated_relocation_and_forged_source_normal_and_optimized(self):
        for optimization in ([],['-O']):
            with tempfile.TemporaryDirectory() as directory:
                package=Path(directory)/'known_recipe_examples'
                shutil.copytree(examples._ROOT,package,ignore=shutil.ignore_patterns('__pycache__'))
                script='''import sys,json
sys.path.insert(0,sys.argv[1])
import known_recipe_examples as x
rows=x.inventory()
if len(rows)!=24 or not all(x.run_example(r['id'])['equal'] for r in rows): raise SystemExit(10)
from pathlib import Path
p=Path(sys.argv[1])/'known_recipe_examples/sources/common.py'
p.write_bytes(p.read_bytes()+b'\\nraise RuntimeError("MUST NOT EXECUTE")\\n')
x._load=lambda _: (_ for _ in ()).throw(RuntimeError('LOADER MUST NOT RUN'))
r=x.run_example('algo.lower-bound.v1')
if r['status']!='source_changed' or r['executed']: raise SystemExit(11)
print('isolated-live-and-refusal-ok')
'''
                run=subprocess.run([sys.executable,*optimization,'-I','-B','-c',script,directory],cwd=directory,capture_output=True,text=True,timeout=10)
                self.assertEqual(run.returncode,0,run.stderr)
                self.assertEqual(run.stdout.strip(),'isolated-live-and-refusal-ok')


if __name__ == '__main__':
    unittest.main()
