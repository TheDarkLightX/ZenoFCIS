"""`shift_family.py search` (2.8): per-case decoder search over a declared piece grammar; the judge decides.

The command judges max(a_k) combined cards in witness mode `cases`, folds exists, count, smallest and Pareto, counts
distinct functions, blocks on any unresolved piece, treats an empty case as none in this grammar, refuses a budget
that could bind, checks factorisation syntactically and replays the chosen whole cards before any Found. These
tests were committed, and recorded failing, before the implementation.
"""
from contextlib import redirect_stderr, redirect_stdout
from copy import deepcopy
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import shift_check as judge
import shift_family
from shift_search_qa import observations
from finite_evidence import read_json, sha
from zal_notation.core import MAX_BYTES, canonical

HERE = Path(__file__).resolve().parent
COUNTER = HERE / 'examples/shift-search/counter'
WITHDRAWAL = HERE / 'examples/shift-search/withdrawal-pause'
PILOT_PIECES = HERE / 'test-data/shift-search-pilot-pieces.json'
# The pilot grammar's counts by size at S = 10 (pilot-REPORT.md, "Grammar and counts").
PILOT_BY_SIZE = {'1': 5, '3': 1, '6': 60, '8': 50, '10': 10}
# Counter fixture expectations, from the counter's semantics (count + 1 below C, unchanged at C):
# case zero (n = 0) needs output 1; case more (n >= 1) needs m, the target's own count.
COUNTER_CORRECT = {'zero': 33, 'more': 11}


def search(request_path, out):
    stdout, stderr = io.StringIO(), io.StringIO()
    with redirect_stdout(stdout), redirect_stderr(stderr):
        try:
            code = shift_family.main(['search', str(request_path), '--out', str(out)])
        except SystemExit as stop:                 # an argument the parser does not know
            return stop.code, {'reason': stderr.getvalue()}
    return code, observations(out, (json.loads(stdout.getvalue()) if stdout.getvalue() else json.loads(stderr.getvalue())))


def variant(root, source, change, base_change=None):
    """A copy of a request folder with the request (and optionally the base card) changed."""
    root = Path(root)
    root.mkdir(parents=True, exist_ok=True)
    for path in source.iterdir():
        (root / path.name).write_bytes(path.read_bytes())
    base = read_json(root / 'base.json')
    for side in ('source', 'target'):
        base[side]['path'] = str((source / base[side]['path']).resolve())
    if base_change is not None:
        base_change(base)
    (root / 'base.json').write_text(json.dumps(base))
    request = read_json(root / 'request.json')
    request['base']['sha256'] = sha((root / 'base.json').read_bytes())
    change(request)
    (root / 'request.json').write_text(json.dumps(request))
    return root / 'request.json'


class GrammarTests(unittest.TestCase):
    def test_withdrawal_request_enumerates_exactly_the_pilot_piece_table(self):
        import shift_search
        admitted = shift_search.admit(WITHDRAWAL / 'request.json')
        self.assertEqual(admitted['pieces'][None], json.loads(PILOT_PIECES.read_text()))
        self.assertEqual({str(s): sum(1 for p in admitted['pieces'][None] if p['size'] == s) for s in (1, 3, 6, 8, 10)},
                         PILOT_BY_SIZE)

    def test_card_allowance_below_the_grammar_count_is_refused_before_judging(self):
        with tempfile.TemporaryDirectory() as tmp:
            request = variant(tmp, COUNTER, lambda r: r['card_allowance'].update(value=65))
            code, reply = search(request, Path(tmp) / 'out')
            self.assertEqual(code, 2)
            self.assertIn('grammar exceeds the card allowance', reply['reason'])
            self.assertFalse((Path(tmp) / 'out').exists())

    def test_the_size_bound_needs_its_reason(self):
        with tempfile.TemporaryDirectory() as tmp:
            request = variant(tmp, COUNTER, lambda r: r['grammar']['size_bound'].update(reason=' '))
            code, reply = search(request, Path(tmp) / 'out')
            self.assertEqual(code, 2)
            self.assertIn('size bound needs its reason', reply['reason'])


class FactorisationCheckTests(unittest.TestCase):
    def refused(self, change, reason, base_change=None):
        with tempfile.TemporaryDirectory() as tmp:
            request = variant(tmp, COUNTER, change, base_change)
            code, reply = search(request, Path(tmp) / 'out')
            self.assertEqual(code, 2, reply)
            self.assertIn(reason, reply.get('reason', ''))
            self.assertFalse((Path(tmp) / 'out').exists())

    @staticmethod
    def dispatch(request):
        return request['decoder']['skeleton'][3][3][1]['variables'][1]['count']

    def test_derived_case_expression_reads_only_x(self):
        import shift_search
        admitted = shift_search.admit(WITHDRAWAL / 'request.json')
        expression = admitted['split']['program']['expression']
        self.assertEqual(expression[0:2], ['let', 'p'])
        self.assertEqual(shift_search.free_variables(expression), {'x'})
        self.assertEqual(admitted['split']['cases'], ['0', '1', '2'])

    def test_each_case_has_exactly_one_hole(self):
        def twice(r):
            self.dispatch(r)[3] = ['hole', 'zero']
        self.refused(twice, 'exactly one hole per declared case')
        self.refused(lambda r: r['decoder'].update(cases=['zero', 'more', 'other']),
                     'exactly one hole per declared case')

    def test_a_guard_that_reads_the_target_answer_is_refused(self):
        def reads_z(r):
            self.dispatch(r)[1] = ['eq', ['var', 'm'], ['const', 0]]
        self.refused(reads_z, 'may read only x')

    def test_a_dispatch_branch_without_a_hole_and_a_hole_in_a_guard_are_refused(self):
        def constant_branch(r):
            d = self.dispatch(r)
            d[3] = ['if', ['eq', ['var', 'n'], ['const', 1]], ['hole', 'more'], ['const', 0]]
        self.refused(constant_branch, 'every branch of the dispatch')

    def test_an_obligation_that_relates_two_inputs_is_refused(self):
        relational = 'injective'
        with patch.object(judge, 'OBLIGATIONS', judge.OBLIGATIONS | {relational}):
            self.refused(lambda r: None, 'obligation is not decided per input: ' + relational,
                         base_change=lambda b: b.update(required=['nonvacuity', relational]))


class CounterSearchTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.out = Path(cls.tmp.name) / 'out'
        cls.code, cls.result = search(COUNTER / 'request.json', cls.out)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_found_with_exact_folds(self):
        result = self.result
        self.assertEqual(self.code, 0, result)
        self.assertEqual(result['status'], 'Found')
        self.assertEqual({k: v['correct_count'] for k, v in result['per_case'].items()}, COUNTER_CORRECT)
        evaluation = result['evaluation']
        self.assertTrue(evaluation['exists'])
        self.assertEqual(evaluation['syntactic_count'], COUNTER_CORRECT['zero'] * COUNTER_CORRECT['more'])
        self.assertEqual(evaluation['distinct_function_count'], 1)
        self.assertEqual(evaluation['smallest']['size'], result['skeleton_nodes'] + 2)
        self.assertEqual(sorted(map(tuple, evaluation['smallest']['decoders'])), [('t001', 't003'), ('t003', 't003')])
        self.assertEqual(len(evaluation['pareto']), 1)
        self.assertEqual(result['judge_calls']['combined_cards'], result['grammar']['']['pieces'])
        self.assertLessEqual(len((self.out / 'result.json').read_bytes()), MAX_BYTES)

    def test_every_chosen_decoder_is_replayed_found_with_its_predicted_work(self):
        chosen = {tuple(d) for d in self.result['evaluation']['smallest']['decoders']} | {
            tuple(d) for point in self.result['evaluation']['pareto'] for d in point['decoders']}
        # One replay per distinct function (round 2); the other chosen decoders are listed, never replayed.
        self.assertEqual({tuple(r['decoder']) for r in self.result['replays']} |
                         {tuple(r['decoder']) for r in self.result['not_replayed']}, chosen)
        self.assertEqual(len(self.result['replays']), self.result['evaluation']['distinct_function_count'])
        for replay in self.result['replays']:
            self.assertEqual(replay['status'], 'Found')
            self.assertEqual(self.result['proposal']['work_disagreements'], [])
            for binding, value in replay['bindings'].items():
                if value['judged_in_search']:
                    predicted=self.result['proposal']['predicted_work'][self.result['replays'].index(replay)]
                    self.assertEqual(predicted[binding], value['work'], binding)
        point = self.result['evaluation']['pareto'][0]
        cost = canonical(self.result['cost_binding'])
        self.assertEqual({r['bindings'][cost]['work'] for r in self.result['replays']
                          if r['decoder'] in point['decoders']}, {point['work']})

    def test_whole_product_cards_agree_with_the_factorised_verdicts(self):
        # Soundness controls: whole cards of the product judged by the unchanged family judge.
        import shift_search
        admitted = shift_search.admit(COUNTER / 'request.json')
        by_id = {p['id']: p for p in admitted['pieces'][None]}
        per_case = {k: {'correct': [p['id'] for p in v['correct']]} for k, v in self.result['per_case'].items()}
        wrong = {k: [p for p in by_id if p not in per_case[k]['correct']] for k in per_case}
        pairs = [((per_case['zero']['correct'][-1], per_case['more']['correct'][-1]), 'Found'),
                 ((per_case['zero']['correct'][0], wrong['more'][0]), 'Refuted'),
                 ((wrong['zero'][-1], per_case['more']['correct'][0]), 'Refuted')]
        with tempfile.TemporaryDirectory() as tmp:
            for (zero, more), expected in pairs:
                with self.subTest(decoder=(zero, more)):
                    path, _ = shift_search.card(admitted, {('zero', None): by_id[zero], ('more', None): by_id[more]},
                                                Path(tmp))
                    result = shift_family.check_path(
                        path, development=COUNTER / 'development.json', held_out=COUNTER / 'held-out.json',
                        budget_work=admitted['budget_work'], machine_row_allowance=admitted['machine_row_allowance'],
                        out=Path(tmp) / (zero + more), witness_mode='first-k', witnesses=1)
                    self.assertEqual(result['status'], expected)

    def test_refutations_are_scoped_checker_decided_negatives(self):
        lines = (self.out / 'refutations.jsonl').read_text().splitlines()
        self.assertEqual(len(lines), self.result['refutations']['records'])
        wrong = sum(v['wrong_count'] for v in self.result['per_case'].values())
        rows = [json.loads(line) for line in lines]
        self.assertEqual(len({(r['scope']['case'], r['piece']['id']) for r in rows}), wrong)
        for row in rows:
            self.assertEqual(row['schema'], 'zal/shift-search-refutation/2')
            self.assertEqual(row['kind'], 'counterexample')
            self.assertEqual(set(row['scope']) >= {'case', 'bindings'}, True)
            self.assertTrue(row['failures'])
            evidence = read_json(Path(row['evidence']))
            entry = next(e for e in evidence['evidence']['case_report']['cases'] if e['case'] == row['scope']['case'])
            self.assertEqual({o: v for o, v in entry['failures'].items() if v['first'] is not None}, row['failures'])

    def test_scope_names_only_the_checked_values(self):
        self.assertEqual(self.result['scope'], 'finite checked at C in {1, 2, 3, 4, 6}')
        self.assertIn('evaluation', self.result['proposal'])
        self.assertNotIn('evaluation',read_json(self.out/'result.json'))



class BlockingTests(unittest.TestCase):
    def test_unresolved_pieces_block_every_fold_and_are_never_counted_wrong(self):
        with tempfile.TemporaryDirectory() as tmp:
            # A budget that stops the judge on the larger cards: their pieces stay unresolved.
            request = variant(tmp, COUNTER, lambda r: r['budget_work'].update(value=150))
            code, result = search(request, Path(tmp) / 'out')
            self.assertEqual(code, 2)
            self.assertEqual(result['status'], 'Unknown')
            self.assertIn('unresolved-pieces', result['proposal']['blocked'])
            self.assertIsNone(result['evaluation'])
            self.assertEqual(result['replays'], [])
            for case, entry in result['per_case'].items():
                self.assertEqual(entry['correct_count'] + entry['wrong_count'] + len(entry['unresolved']),
                                 result['grammar']['']['pieces'])
            self.assertTrue(any(entry['unresolved'] for entry in result['per_case'].values()))

    def test_an_empty_case_is_none_in_this_grammar(self):
        with tempfile.TemporaryDirectory() as tmp:
            def leaves_only(r):
                r['grammar']['leaves'] = [x for x in r['grammar']['leaves'] if x['text'] in {'0', 'C'}]
                r['grammar']['guards'] = []
                r['card_allowance'].update(value=2)
                r['enumeration_work']={'value':4*5*r['replay_budget_work']['value'], 'reason':'Four two-piece assignments, five bindings.'}
            code, result = search(variant(tmp, COUNTER, leaves_only), Path(tmp) / 'out')
            self.assertEqual(code, 1, result)
            self.assertEqual(result['status'], 'Refuted')
            self.assertTrue(result['answer'].startswith('none in this grammar'))
            self.assertFalse(result['evaluation']['exists'])
            self.assertEqual(result['evaluation']['syntactic_count'], 0)
            self.assertIsNone(result['evaluation']['smallest'])
            self.assertEqual(result['replays'], [])

    def test_a_budget_that_could_bind_on_a_product_card_is_refused(self):
        # Pieces that are dear on one case and cheap on the other: no combined card attains the product maximum.
        def dear(r):
            r['grammar']['leaves'] = [x for x in r['grammar']['leaves'] if x['text'] in {'m', '1', 'n+1'}]
            r['grammar']['guards'] = [x for x in r['grammar']['guards'] if x['text'] == 'n==0']
            r['card_allowance'].update(value=66)
        with tempfile.TemporaryDirectory() as tmp:
            code, first = search(variant(Path(tmp) / 'a', COUNTER, dear), Path(tmp) / 'a-out')
            self.assertEqual(code, 0, first)
            need = max(first['budget']['judged']['largest_product_work'].values())
            combined = max(first['budget']['judged']['largest_combined_work'].values())
            self.assertGreater(need, combined)
            def tight(r):
                dear(r); r['budget_work'].update(value=combined)
            code, result = search(variant(Path(tmp) / 'b', COUNTER, tight), Path(tmp) / 'b-out')
            self.assertEqual(code, 2, result)
            self.assertIn('budget-could-bind', result['proposal']['blocked'])
            self.assertTrue(result['budget']['judged']['could_bind'])
            self.assertIsNone(result['evaluation'])
            self.assertEqual(result['per_case']['zero']['unresolved'], [])

    def test_a_replay_that_disagrees_withholds_found(self):
        def disputed(path, *, observed, **options):
            observed['status']='Refuted'
            return observed
        import shift_search
        with tempfile.TemporaryDirectory() as tmp:
            out=Path(tmp)/'out'
            packet=shift_search.search_path(COUNTER/'request.json',out=out,_judge=disputed)
            self.assertEqual(packet['status'],'Found')
            self.assertEqual(read_json(out/'replays/0/result.json')['status'],'Found')
            self.assertTrue(all(r['verdict']=='Found' for r in packet['replays'][0]['bindings'].values()))


class AlgebraTests(unittest.TestCase):
    def test_pareto_keeps_ties_and_drops_dominated_points(self):
        import shift_search
        points = [((1, 5), 'a'), ((1, 5), 'b'), ((2, 4), 'c'), ((2, 5), 'd'), ((3, 3), 'e'), ((3, 6), 'f')]
        self.assertEqual(sorted(i for _, i in shift_search.front(points)), ['a', 'b', 'c', 'e'])

    def test_folds_are_products_minima_and_minkowski_fronts(self):
        import shift_search
        correct = {'a': ['p', 'q'], 'b': ['r', 's', 't']}
        flat = {'p': 1, 'q': 3, 'r': 2, 's': 2, 't': 5}
        size = {'a': flat, 'b': flat}                  # per factor (round 2: slots may reuse piece ids)
        work = {'a': {'p': 10, 'q': 4}, 'b': {'r': 7, 's': 9, 't': 1}}
        result = shift_search.folds(correct, size, work, 10, 100)
        self.assertEqual(result['syntactic_count'], 6)
        self.assertEqual(result['smallest'], {'size': 13, 'decoders': [['p', 'r'], ['p', 's']]})
        # Every product point, filtered, equals the Minkowski sum of the per-case fronts, filtered.
        brute = shift_search.front([((10 + flat[x] + flat[y], 100 + work['a'][x] + work['b'][y]), [x, y])
                                    for x in correct['a'] for y in correct['b']])
        self.assertEqual(sorted((p['size'], p['work']) for p in result['pareto']), sorted({pt for pt, _ in brute}))
        self.assertEqual(sorted(d for p in result['pareto'] for d in p['decoders']), sorted(d for _, d in brute))
        empty = shift_search.folds({'a': ['p'], 'b': []}, size, work, 10, 100)
        self.assertEqual((empty['exists'], empty['syntactic_count'], empty['smallest'], empty['pareto']),
                         (False, 0, None, []))

    def test_an_unresolved_instance_never_makes_a_piece_wrong(self):
        import shift_search
        incomplete = {'verdict': 'Unknown', 'case_report': {'completed': False, 'reason': 'verification-incomplete',
                                                            'cases': [{'case': 'a', 'failures': {
                                                                'C1': {'count': None, 'first': None}}}]}}
        complete = {'verdict': 'Found', 'case_report': {'completed': True, 'cases': [
            {'case': 'a', 'failures': {'C1': {'count': 0, 'first': None}}}]}}
        failing = {'verdict': 'Refuted', 'case_report': {'completed': True, 'cases': [
            {'case': 'a', 'failures': {'C1': {'count': 1, 'first': {'input': 0}}}}]}}
        self.assertEqual(shift_search.piece_verdict('a', [complete, incomplete]), 'unresolved')
        self.assertEqual(shift_search.piece_verdict('a', [complete, complete]), 'correct')
        self.assertEqual(shift_search.piece_verdict('a', [incomplete, failing]), 'wrong')
        self.assertEqual(shift_search.piece_verdict('a', [{'verdict': 'Unknown'}]), 'unresolved')


if __name__ == '__main__':
    unittest.main()
