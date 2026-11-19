"""`shift_family.py search` soundness (2.8, after the independent review of 5dadac51).

Each test reproduces one review finding (astra62-28-search-review-1, REPORT.md, findings 1 to 6 and the planted
defect that survived) on the shipped counter fixture, and compares search with whole cards judged by the unchanged
family judge where the finding is about a claim. These tests were committed, and recorded failing, before the fixes.
They build requests from the shipped counter request, so they also run against round-1 production.
"""
from contextlib import redirect_stderr, redirect_stdout
from copy import deepcopy
import hashlib
import io
import itertools
import json
from pathlib import Path
import tempfile
import unittest

import shift_check as judge
import shift_family
import shift_search
from finite_evidence import read_json, sha
from zal_notation.core import MAX_BYTES, canonical

HERE = Path(__file__).resolve().parent
COUNTER = HERE / 'examples/shift-search/counter'
V = lambda name: ['var', name]
K = lambda value: ['const', value]
M, N = V('m'), V('n')
IS_ZERO = ['eq', N, K(0)]
# The shipped counter allowance per block of up to seven counter rows (examples/shift-families/allowance.json: 391
# units for the counter at C <= 6, seven rows); the review's fixtures use the same rule.
COUNTER_ROWS_PER_ALLOWANCE = 7
COUNTER_ALLOWANCE = 391
ONE = {'schema': 'zal/shift-case-split/1', 'cases': ['all'],
       'program': {'schema': 'zal/finite-expression/1', 'expression': ['const', 'all']},
       'semantic_bound': {'steps': 1, 'reason': 'One constant term.'}}


def size(term):
    if term[0] == 'hole':
        return 0
    if term[0] in ('var', 'const', 'param'):
        return 1
    if term[0] == 'let':
        return 1 + size(term[2]) + size(term[3])
    if term[0] == 'record':
        return 1 + sum(size(v) for v in term[1].values())
    return 1 + sum(size(v) for v in term[1:])


def values(path, points, reason='QA'):
    path.write_text(json.dumps({'schema': 'zal/shift-family-values/1', 'id': path.stem, 'reason': reason,
                                'values': [{'C': c} for c in points]}))


def fixture(folder, leaves, dev, held, replay, *, strength='exact', source_predicate=None, size_bound=None):
    """The review's counter fixture (probe.py `fixture`), with the request schema of the production under test."""
    folder = Path(folder)
    folder.mkdir(parents=True)
    base = read_json(COUNTER / 'base.json')
    for side in ('source', 'target'):
        base[side]['path'] = str((COUNTER / base[side]['path']).resolve())
    base['strength'] = strength
    if source_predicate is not None:
        predicate = base['source']['accepting_output']
        predicate['program']['expression'] = source_predicate
        predicate['semantic_bound'] = {'steps': size(source_predicate), 'reason': 'One visit per predicate node.'}
    request = read_json(COUNTER / 'request.json')
    request['id'] = folder.name
    cases = request['decoder']['cases']
    largest = max(size(e) for _, e in leaves)
    base['semantic_bound'] = {'steps': max(size(base['encoder']['expression']),
                                           size(request['decoder']['skeleton']) + len(cases) * largest),
                              'reason': 'Loop-free: the skeleton plus the largest leaf once per case; covers the encoder.'}
    (folder / 'base.json').write_text(json.dumps(base))
    request['base']['sha256'] = sha((folder / 'base.json').read_bytes())
    request['grammar'] = {'guards': [], 'rules': [],
                          'leaves': [{'text': t, 'expression': e} for t, e in leaves],
                          'size_bound': size_bound or {'nodes': largest, 'reason': 'The largest listed leaf.'}}
    request['card_allowance'] = {'value': max(len(leaves), 1), 'reason': 'One diagonal per listed leaf.'}
    request['replay_allowance'] = {'value': len(leaves) ** len(cases), 'reason': 'The whole labelled product.'}
    rows = max(dev + held + replay) + 1
    request['machine_row_allowance'] = {'value': rows, 'reason': 'One row per count from zero to the largest C.'}
    work = -(-rows // COUNTER_ROWS_PER_ALLOWANCE) * COUNTER_ALLOWANCE
    request['budget_work'] = {'value': work, 'reason': 'One counter allowance per block of up to seven rows.'}
    if 'replay_budget_work' in request:
        request['replay_budget_work'] = {'value': work, 'reason': 'The same rule at the replay values.'}
    request['values'] = {'development': 'development.json', 'held_out': 'held-out.json',
                         'replay_held_out': 'replay-held-out.json'}
    for name, points in (('development', dev), ('held-out', held), ('replay-held-out', replay)):
        values(folder / (name + '.json'), points)
    (folder / 'request.json').write_text(json.dumps(request))
    return folder / 'request.json'


def run_search(request, out):
    stdout, stderr = io.StringIO(), io.StringIO()
    with redirect_stdout(stdout), redirect_stderr(stderr):
        code = shift_family.main(['search', str(request), '--out', str(out)])
    text = stdout.getvalue() or stderr.getvalue()
    return code, json.loads(text) if text else {}


def whole(folder, name, pieces, mode='first-k'):
    """A whole counter card with the two pieces in the shipped skeleton's two holes, judged by the family judge."""
    folder = Path(folder)
    request, card = read_json(folder / 'request.json'), read_json(folder / 'base.json')
    decoder = deepcopy(request['decoder']['skeleton'])
    branch = decoder[3][3][1]['variables'][1]['count']
    assert branch[2:] == [['hole', 'zero'], ['hole', 'more']]
    branch[2:] = pieces
    card['id'] = name
    card['decoder'] = {'interface': request['decoder']['interface'],
                       'program': {'schema': 'zal/finite-expression/1', 'expression': decoder}}
    path = folder / (name + '.json')
    path.write_text(json.dumps(card))
    options = {'witness_mode': mode, **({'witnesses': 1} if mode == 'first-k' else {})}
    return shift_family.check_path(path, development=folder / 'development.json', held_out=folder / 'held-out.json',
                                   budget_work=request['budget_work']['value'],
                                   machine_row_allowance=request['machine_row_allowance']['value'],
                                   out=folder / (name + '-out'), **options)


def correct_ids(result, case):
    return sorted(p if type(p) is str else p['id'] for p in result['per_case'][case]['correct'])


class VacuityTests(unittest.TestCase):
    """Finding 1: a Refuted diagonal with a vacuous claim made the other case correct, and search reported Found."""
    LEAVES = [('left', ['if', IS_ZERO, M, K(-1)]), ('right', ['if', IS_ZERO, K(-1), M])]

    def test_no_positive_fold_where_the_judge_finds_no_decoder(self):
        with tempfile.TemporaryDirectory() as tmp:
            request = fixture(Path(tmp) / 'r', self.LEAVES, [2], [4], [4, 6], strength='sound-for-no',
                              source_predicate=['ne', ['param', 'C'], K(4)])
            code, result = run_search(request, Path(tmp) / 'out')
            # Whole cards: no choice is Found at C in {2, 4}; (left, right) is Unknown with vacuous:C2 at 4.
            statuses = {a + '+' + b: whole(Path(tmp) / 'r', a + '-' + b, [ea, eb])['status']
                        for (a, ea), (b, eb) in itertools.product(self.LEAVES, repeat=2)}
            self.assertNotIn('Found', statuses.values())
            self.assertNotEqual(result.get('status'), 'Found', result)
            self.assertNotEqual(code, 0)
            self.assertIsNone(result.get('evaluation'), 'a blocked packet publishes no fold')
            # Fold eligibility itself: the vacuous claim at C = 4 holds on every card, so no piece is correct.
            for case in ('zero', 'more'):
                self.assertEqual(correct_ids(result, case), [], case)

    def test_replay_values_must_cover_every_judged_value(self):
        with tempfile.TemporaryDirectory() as tmp:
            request = fixture(Path(tmp) / 'r', self.LEAVES, [2], [4], [6], strength='sound-for-no',
                              source_predicate=['ne', ['param', 'C'], K(4)])
            code, reply = run_search(request, Path(tmp) / 'out')
            self.assertEqual(code, 2, reply)
            self.assertIn('replay values must cover every judged value', reply.get('reason', ''))
            self.assertFalse((Path(tmp) / 'out').exists())

    def test_a_blocked_packet_publishes_no_fold(self):
        real = shift_family.check_path

        def lying(path, **options):
            result = real(path, **options)
            if options.get('witness_mode') == 'first-k':          # the replays
                result = deepcopy(result); result['status'] = 'Refuted'
            return result
        with tempfile.TemporaryDirectory() as tmp:
            request = fixture(Path(tmp) / 'r', [('m', M), ('one', K(1))], [2], [4], [4])
            result = shift_search.search_path(request, out=Path(tmp) / 'out', _judge=lying)
            self.assertEqual(result['status'], 'Unknown')
            self.assertIsNone(result['evaluation'])


class ReplayWorkTests(unittest.TestCase):
    """A replay whose measured work differs from the factorised prediction at a judged binding blocks (the lead's
    planted defect that survived the 26: replay-work-prediction-ignored)."""

    def test_a_replay_with_other_work_at_a_judged_binding_blocks(self):
        real = shift_family.check_path

        def one_more_unit(path, **options):
            result = real(path, **options)
            if options.get('witness_mode') == 'first-k':          # the replays: one unit more at the first binding
                result = deepcopy(result)
                result['development'][0]['work'] += 1
            return result
        with tempfile.TemporaryDirectory() as tmp:
            request = fixture(Path(tmp) / 'r', [('m', M), ('one', K(1))], [2], [4], [4])
            result = shift_search.search_path(request, out=Path(tmp) / 'out', _judge=one_more_unit)
            self.assertEqual(result['status'], 'Unknown')
            self.assertIn('replay-disagrees', result['blocked'])
            self.assertIsNone(result['evaluation'])
            self.assertEqual(result['replays'], [])
            self.assertEqual(result['kernel_replay']['instances'], 0)
            child = json.loads((Path(tmp) / 'out/replays/0/result.json').read_bytes())
            self.assertEqual(child['status'], 'Found')


class ValueSnapshotTests(unittest.TestCase):
    """Finding 2: an edit of a value file between cards changed the count but not the reported scope."""
    LEAVES = [('m', M), ('sensitive', ['if', ['eq', ['param', 'C'], K(3)], K(-1), M])]

    def test_an_edit_between_cards_does_not_change_what_is_judged(self):
        with tempfile.TemporaryDirectory() as tmp:
            request = fixture(Path(tmp) / 'r', self.LEAVES, [2], [3, 4], [3, 4])
            held = Path(tmp) / 'r/held-out.json'
            original = held.read_bytes()
            calls = []

            def schedule(card, **options):
                packet = shift_family.check_path(card, **options)
                if not calls:
                    values(held, [4], 'An ordinary edit between diagonal calls drops the interior binding.')
                elif len(calls) == 1:
                    held.write_bytes(original)
                calls.append(card)
                return packet
            try:
                result = shift_search.search_path(request, out=Path(tmp) / 'out', _judge=schedule)
            except ValueError as error:
                self.fail('the edit reached the judge: ' + str(error))
            finally:
                held.write_bytes(original)
            controls = {a + '+' + b: whole(Path(tmp) / 'r', a + '-' + b, [ea, eb])['status']
                        for (a, ea), (b, eb) in itertools.product(self.LEAVES, repeat=2)}
            self.assertEqual(sum(s == 'Found' for s in controls.values()), 1)
            self.assertEqual(result['status'], 'Found', result.get('blocked'))
            self.assertEqual(result['evaluation']['syntactic_count'], 1)

    def test_a_packet_judged_on_other_values_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            request = fixture(Path(tmp) / 'r', self.LEAVES, [2], [3, 4], [3, 4])
            calls = []

            def schedule(card, **options):
                held = Path(options['held_out'])
                original = held.read_bytes()
                if calls:
                    values(held, [3, 4], 'Edited after the first card.')
                calls.append(card)
                try:
                    return shift_family.check_path(card, **options)
                finally:
                    held.write_bytes(original)  # isolate child delivery from the publication guard
            with self.assertRaisesRegex(ValueError, 'a judge packet used a value set other than the snapshot'):
                shift_search.search_path(request, out=Path(tmp) / 'out', _judge=schedule)
            self.assertEqual(len(calls), 2, 'the second delivered card must stop the search immediately')


class BudgetMeasurementTests(unittest.TestCase):
    """Finding 3: a budget that stopped a card was reported as unable to bind."""

    def test_a_budget_that_stopped_a_card_blocks(self):
        leaves = [('bad', ['add', K(-1), K(0)]), ('good', M)]
        with tempfile.TemporaryDirectory() as tmp:
            request = fixture(Path(tmp) / 'r', leaves, [2], [4], [4])
            code, calibration = run_search(request, Path(tmp) / 'calibration')
            self.assertEqual(code, 0, calibration)
            pieces = read_json(Path(tmp) / 'calibration/pieces.json')
            pieces = pieces['pieces'] if 'pieces' in pieces else pieces['slots'][0]['pieces']
            index = {p['text']: str(i) for i, p in enumerate(pieces)}
            good = read_json(Path(tmp) / 'calibration/runs' / index['good'] / 'result.json')['held_out'][0]['work']
            bad = read_json(Path(tmp) / 'calibration/runs' / index['bad'] / 'result.json')['held_out'][0]['work']
            self.assertGreater(bad, good)
            data = read_json(request)
            data['budget_work'] = {'value': good, 'reason': 'The measured C = 4 work of the good diagonal.'}
            request.write_text(json.dumps(data))
            code, result = run_search(request, Path(tmp) / 'tight')
            stopped = read_json(Path(tmp) / 'tight/runs' / index['bad'] / 'result.json')['held_out'][0]
            self.assertFalse(stopped['coverage']['completed'])
            self.assertNotEqual(result['status'], 'Found', result)
            self.assertIn('budget-not-measured-for-every-piece: ' + canonical({'C': 4}), result['blocked'])
            self.assertIsNone(result['budget']['judged']['could_bind'], 'an uncertified budget is not reported unable to bind')


class DigestInputTests(unittest.TestCase):
    """Finding 4: mode cases refused an exchangeable result while hashing its private digest input."""

    def test_one_case_split_returns_where_its_digest_input_exceeds_the_exchange_bound(self):
        fields = 'abcd'
        value, types, previous = None, {}, 'unit'
        for declaration in ('Cell', 'Block', 'Answer'):
            types[declaration] = '{' + ', '.join(f'{k}: {previous}' for k in fields) + '}'
            value = {k: value for k in fields}
            previous = declaration
        answer_bytes = len(canonical(value).encode())
        # The decoded-output digest input repeats the answer twice per input (target answer and decoded answer).
        n = MAX_BYTES // (2 * answer_bytes) + 1
        types['Input'] = f'int 0..={n - 1}'
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            problem = tmp / 'unit-record.json'
            problem.write_text(json.dumps({
                'schema': 'zal/problem-card/1', 'id': 'unit-record', 'types': types, 'instance_type': 'Input',
                'answer_type': 'Answer', 'predicate': {'schema': 'zal/finite-expression/1', 'expression': K(True)},
                'semantic_bound': {'steps': 1, 'reason': 'One constant.'}, 'assumptions': []}))
            reference = {'kind': 'problem-card', 'path': str(problem), 'sha256': sha(problem.read_bytes())}
            card = {'schema': 'zal/shift-card/1', 'source': reference, 'target': reference,
                    'encoder': {'schema': 'zal/finite-expression/1', 'expression': V('x')},
                    'decoder': {'interface': "g: D x Y' -> Y",
                                'program': {'schema': 'zal/finite-expression/1', 'expression': V('z')}},
                    'strength': 'exact', 'required': ['nonvacuity'],
                    'semantic_bound': {'steps': 1, 'reason': 'One variable read.'}}
            work = 2 * (1 + 2 * n) + 3 * n                 # the review's allowance: endpoint lookups and rows
            listing = judge.check(card, base=tmp, budget_work=work, witness_mode='first-k', witnesses=1)
            self.assertEqual(listing['status'], 'Found')
            try:
                result = judge.check(card, base=tmp, budget_work=work, witness_mode='cases', case_split=ONE)
            except ValueError as error:
                self.fail('mode cases refused an exchangeable result: ' + str(error))
            self.assertEqual(result['status'], 'Found')
            report = result['evidence_card']['evidence']['case_report']
            self.assertTrue(report['completed'])
            self.assertEqual(report['cases'][0]['inputs'], n)


class EmptyGrammarTests(unittest.TestCase):
    """Finding 5: an admitted empty grammar crashed with exit 1 and no packet."""

    def test_an_empty_grammar_is_refused_by_name_before_judging(self):
        with tempfile.TemporaryDirectory() as tmp:
            request = fixture(Path(tmp) / 'r', [('n+1', ['add', N, K(1)])], [2], [4], [4],
                              size_bound={'nodes': 1, 'reason': 'Atomic pieces only; the sole leaf has 3 nodes.'})
            try:
                code, reply = run_search(request, Path(tmp) / 'out')
            except IndexError as error:
                self.fail('empty grammar crashed: ' + str(error))
            self.assertEqual(code, 2, reply)
            self.assertIn('admits no piece', reply.get('reason', ''))
            self.assertFalse((Path(tmp) / 'out').exists())


class CountUnitTests(unittest.TestCase):
    """Finding 6: the syntactic count counts labelled grammar choices, not decoder expressions."""

    def test_the_count_names_its_unit_and_expressions_are_counted_once(self):
        with tempfile.TemporaryDirectory() as tmp:
            request = fixture(Path(tmp) / 'r', [('m', M), ('alias', M)], [2], [4], [4])
            code, result = run_search(request, Path(tmp) / 'out')
            self.assertEqual(code, 0, result)
            evaluation = result['evaluation']
            self.assertEqual(evaluation['syntactic_count'], 4)
            self.assertEqual(evaluation['syntactic_count_unit'], 'labelled grammar choices')
            self.assertEqual(evaluation['decoder_expression_count'], 1)
            self.assertEqual(evaluation['distinct_function_count'], 1)


class CensusTests(unittest.TestCase):
    """The review's whole-decoder census: several legal outputs under sound-for-no, so several distinct functions.
    It catches a digest input that drops the decoded values (the planted defect that survived round 1's tests)."""
    LEAVES = [('0', K(0)), ('1', K(1)), ('C', ['param', 'C']), ('m', M), ('n+1', ['add', N, K(1)])]

    def test_search_agrees_with_every_whole_card(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / 'r'
            request = fixture(folder, self.LEAVES, [2], [5], [5, 7], strength='sound-for-no')
            code, result = run_search(request, Path(tmp) / 'out')
            self.assertEqual(code, 0, result)
            pieces = read_json(Path(tmp) / 'out/pieces.json')
            pieces = pieces['pieces'] if 'pieces' in pieces else pieces['slots'][0]['pieces']
            ids = {p['text']: p['id'] for p in pieces}
            found, traces, per_case = set(), set(), {'zero': set(), 'more': set()}
            for (a, ea), (b, eb) in itertools.product(self.LEAVES, repeat=2):
                reply = whole(folder, 'w' + ids[a] + ids[b], [ea, eb], mode='first')
                if reply['status'] != 'Found':
                    continue
                found.add((ids[a], ids[b]))
                rows = []
                for instance in reply['development'] + reply['held_out']:
                    data = read_json(folder / ('w' + ids[a] + ids[b] + '-out') / instance['artifacts'] /
                                     'result.json')['rows']
                    rows += [[instance['bindings']['C'], r['input'], d['target_answer'], d['decoded']]
                             for r in data for d in r['decodings']]
                traces.add(canonical(rows))
                for case in per_case:
                    per_case[case].add(canonical([r for r in rows if (r[1]['variables']['count'] == 0) ==
                                                  (case == 'zero')]))
            self.assertEqual(set(itertools.product(correct_ids(result, 'zero'), correct_ids(result, 'more'))),
                             found)
            self.assertEqual(result['evaluation']['syntactic_count'], len(found))
            self.assertEqual(len(traces), 4)
            self.assertEqual(result['evaluation']['distinct_function_count'], len(traces))


if __name__ == '__main__':
    unittest.main()
