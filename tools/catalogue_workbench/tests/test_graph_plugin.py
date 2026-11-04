"""Finite evidence and adversarial contract tests for graph compositions."""
import itertools
import random
import unittest
from dataclasses import FrozenInstanceError, replace
from core.plugins import graph_reachability as g
from core.strict import Refusal


def positive_plans():
    return [p for p in g.plans() if not any(op.endswith('_control') for op in p)]


class GraphPluginTests(unittest.TestCase):
    def test_grammar_enumerates_real_type_paths(self):
        paths = g.plans()
        self.assertEqual(len(paths), 5)
        self.assertEqual(len(set(paths)), 5)
        for path in paths:
            typ = 'graph_queries'
            for name in path:
                op = g.OP_BY_ID[name]
                self.assertEqual(typ, op.input_type)
                typ = op.output_type
            self.assertEqual(typ, 'reachability_answers')
        self.assertTrue(any('graph_warshall_bitsets' in p for p in paths))
        self.assertTrue(any('graph_topological_bitsets' in p for p in paths))

    def test_exhaustive_declared_domain_all_compositions(self):
        count = 0
        graph_keys = set()
        for case in g.cases():
            count += 1
            graph_keys.add((case['n'], tuple(map(tuple, case['edges']))))
            expected = g.reference(case)
            for path in positive_plans():
                self.assertEqual(g.evaluate(path, case), expected, (path, case))
        self.assertEqual(count, g.DOMAIN['case_count'])
        self.assertEqual(len(graph_keys), g.DOMAIN['graph_count'])

    def test_independent_floyd_oracle_on_generated_multigraphs(self):
        rng = random.Random(731)
        for n in (1, 2, 5, 13, 33):
            for _ in range(5):
                edges = [[rng.randrange(n), rng.randrange(n)] for _ in range(4 * n)]
                # Self loops, parallel edges, and disconnected vertices allowed.
                edges += edges[:4]
                reach = [[u == v for v in range(n)] for u in range(n)]
                for u, v in edges:
                    reach[u][v] = True
                for k in range(n):
                    for u in range(n):
                        for v in range(n):
                            reach[u][v] = reach[u][v] or (reach[u][k] and reach[k][v])
                queries = [[rng.randrange(n), rng.randrange(n)] for _ in range(40)]
                queries += queries[:5]
                rng.shuffle(queries)
                case = {'n': n, 'edges': edges, 'queries': queries}
                expected = [reach[u][v] for u, v in queries]
                self.assertEqual(g.reference(case), expected)
                for path in positive_plans():
                    self.assertEqual(g.evaluate(path, case), expected)

    def test_strict_invalid_inputs_and_incompatible_paths(self):
        valid = {'n': 2, 'edges': [[0, 1]], 'queries': [[1, 0]]}
        bad = [None, {}, dict(valid, unknown=1), dict(valid, n=True), dict(valid, n=-1),
               dict(valid, n=513), dict(valid, n=2.0), dict(valid, edges=((0, 1),)),
               dict(valid, queries=[(0, 1)]), dict(valid, edges=[[False, 1]]),
               dict(valid, edges=[[0, 2]]), dict(valid, queries=[[0, -1]]),
               dict(valid, queries=[[0, 1, 0]]), dict(valid, queries=[[0, 1.0]])]
        for case in bad:
            with self.assertRaises(Refusal, msg=str(case)):
                g.evaluate(g.plans()[0], case)
        for path in ((), ('graph_index_lookup',), ('unknown',), ('graph_adjacency',), 'graph_adjacency', [None]):
            with self.assertRaises(Refusal):
                g.evaluate(path, valid)

    def test_query_order_duplicates_and_self_paths(self):
        case = {'n': 4, 'edges': [[2, 0], [0, 2], [2, 1]],
                'queries': [[2, 1], [1, 2], [3, 3], [0, 1], [2, 1], [3, 0]]}
        for path in positive_plans():
            self.assertEqual(g.evaluate(path, case), [True, False, True, True, True, False])

    def test_immutable_states_no_input_mutation(self):
        case = {'n': 3, 'edges': [[0, 2], [2, 0]], 'queries': [[2, 0]]}
        m = g.Meter()
        raw = g._validate(case, m, g.DEFAULT_LIMITS)
        graph = g._adjacency(raw, m)
        quotient = g._condense(graph, m)
        case['edges'][0][0] = 1
        self.assertEqual(graph.adjacency[0], (2,))
        self.assertEqual(quotient.original_to_component, (0, 1, 0))
        with self.assertRaises(FrozenInstanceError):
            quotient.query_count = 5

    def test_canonical_partition_independent_of_edge_order(self):
        edges = [[0, 3], [3, 0], [1, 2], [2, 1], [3, 2]]
        maps = []
        for candidate in (edges, list(reversed(edges)), edges + edges):
            m = g.Meter()
            graph = g._adjacency(g._validate({'n': 4, 'edges': candidate, 'queries': []}, m, g.DEFAULT_LIMITS), m)
            maps.append(g._condense(graph, m).original_to_component)
        self.assertEqual(maps, [(0, 1, 1, 0)] * 3)

    def test_topological_premise_rejects_cycle_and_missing_mapping(self):
        cycle = g.Graph(((1,), (0,)), (), 0, (0, 1))
        with self.assertRaises(Refusal):
            g._topological(cycle, g.Meter())
        with self.assertRaises(Refusal):
            g._topological(replace(cycle, adjacency=((), ()), original_to_component=None), g.Meter())

    def test_negative_control_in_enumerated_grammar_refuted(self):
        controls = [p for p in g.plans() if any(op.endswith('_control') for op in p)]
        self.assertEqual(len(controls), 1)
        case = {'n': 2, 'edges': [[0, 1]], 'queries': [[0, 1]]}
        self.assertEqual(g.evaluate(controls[0], case), [False])
        self.assertEqual(g.reference(case), [True])

    def test_negative_control_wrong_quotient_refuted(self):
        case = {'n': 2, 'edges': [], 'queries': [[0, 1]]}
        # Unsoundly identify disconnected vertices: quotient now says reachable.
        wrong = g.Graph(((),), ((0, 0, 0),), 1, (0, 0))
        actual = g._restore(g._bfs(wrong, g.Meter()), g.Meter())
        self.assertEqual(actual, [True])
        self.assertNotEqual(actual, g.reference(case))

    def test_negative_control_original_vertex_identity_refuted(self):
        case = {'n': 3, 'edges': [[0, 1], [1, 0]], 'queries': [[1, 0]]}
        m = g.Meter()
        graph = g._adjacency(g._validate(case, m, g.DEFAULT_LIMITS), m)
        quotient = g._condense(graph, m)
        # Both stale endpoint numbers are in bounds, so a bounds check is insufficient.
        wrong = replace(quotient, queries=graph.queries)
        actual = g._restore(g._bfs(wrong, m), m)
        self.assertEqual(actual, [False])
        self.assertNotEqual(actual, g.reference(case))

    def test_negative_control_missing_query_map_refused(self):
        with self.assertRaises(Refusal):
            g._restore(g.Answers(((0, True),), 2), g.Meter())
        with self.assertRaises(Refusal):
            g._restore(g.Answers(((0, True), (0, False)), 2), g.Meter())
        with self.assertRaises(Refusal):
            g._restore(g.Answers(((0, 1),), 1), g.Meter())

    def test_projection_reorders_actual_labels(self):
        self.assertEqual(g._restore(g.Answers(((2, True), (0, False), (1, True)), 3), g.Meter()), [False, True, True])

    def test_counts_separate_public_validation_and_work(self):
        case = {'n': 3, 'edges': [[0, 1], [1, 2]], 'queries': [[0, 2], [2, 0]]}
        for path in positive_plans():
            answers, counts = g.evaluate_with_counts(path, case)
            self.assertEqual(answers, [True, False])
            self.assertEqual(set(counts), {'validation', 'preprocessing', 'queries'})
            self.assertEqual(counts['validation']['edges'], 2)
            self.assertEqual(counts['validation']['queries'], 2)
            self.assertEqual(counts['queries']['answer_projections'], 2)
            self.assertGreaterEqual(counts['validation']['intermediate_checks'], 4)
            self.assertTrue(all(type(v) is int and v >= 0 for d in counts.values() for v in d.values()))

    def test_empty_and_maximum_vertex_bound(self):
        for n in (0, 512):
            case = {'n': n, 'edges': [], 'queries': []}
            for path in positive_plans():
                self.assertEqual(g.evaluate(path, case), [])

if __name__ == '__main__':
    unittest.main()
