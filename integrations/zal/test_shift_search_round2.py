"""`shift_family.py search`, round 2 (2.8): slot holes, per-case constants, a plan mode, dead cases that no piece can
repair, one replay per distinct function, a separate replay budget, and readable results.

Each feature is checked against an independent decision: whole cards judged by the unchanged family judge, the
judge's complete first-k listing compared field by field in this file, or the frozen full runs of the case-split
pilot (phase D, every piece judged on every case). These tests were committed, and recorded failing, before the
implementation.
"""
from contextlib import redirect_stderr, redirect_stdout
from copy import deepcopy
import io
import json
from pathlib import Path
import random
import tempfile
import unittest
from unittest.mock import patch

import shift_cases
import shift_check as judge
import shift_family
import shift_family_card as cards
import shift_witness
from shift_search_qa import observations
from finite_evidence import read_json, sha
from test_shift_witness import ROOT, capture_cli, shipped_shifts
from zal_notation.core import canonical

HERE = Path(__file__).resolve().parent
COUNTER = HERE / 'examples/shift-search/counter'
PAIR = HERE / 'examples/shift-search/pair'
WITHDRAWAL = HERE / 'examples/shift-search/withdrawal-pause'
PILOT = HERE / 'test-data/shift-search-pilot'
PILOT_DEAD = ('retry-guard', 'wallet-guard', 'seats-single-held', 'seats-single-sold')
# The killing obligation of each dead split, from the pilot's phase C (REPORT.md part 3, "Why each guard and single
# split died"): the encoder at N = 4; C1 on a field copied from the target answer at P = 4; the encoder at P = 5.
PILOT_KILLS = {'retry-guard': {'0': ('encoder', 4)}, 'wallet-guard': {'1': ('C1', 4)},
               'seats-single-held': {k: ('encoder', 5) for k in '012'},
               'seats-single-sold': {k: ('encoder', 5) for k in '012'}}
GOLDEN = HERE / 'test-data/shift-adoption-r9-feedback-bytes.json'
PREVIOUS_GOLDEN = HERE / 'test-data/shift-adoption-r8-feedback-bytes.json'
PREVIOUS_BUDGET_GOLDEN = HERE / 'test-data/shift-domain-budget-5-feedback-bytes.json'
ROUND_SIX_BUDGET_GOLDEN = HERE / 'test-data/shift-domain-budget-6-feedback-bytes.json'
ROUND_SEVEN_BUDGET_GOLDEN = HERE / 'test-data/shift-domain-budget-7-feedback-bytes.json'
ROUND_EIGHT_BUDGET_GOLDEN = HERE / 'test-data/shift-domain-budget-8-feedback-bytes.json'
ROUND_NINE_BUDGET_GOLDEN = HERE / 'test-data/shift-domain-budget-9-feedback-bytes.json'
ROUND_TEN_BUDGET_GOLDEN = HERE / 'test-data/shift-domain-budget-10-feedback-bytes.json'
ROUND_ELEVEN_BUDGET_GOLDEN = HERE / 'test-data/shift-domain-budget-11-feedback-bytes.json'
ROUND_FOURTEEN_BUDGET_GOLDEN = HERE / 'test-data/shift-domain-budget-14-feedback-bytes.json'
BUDGET_GOLDEN = HERE / 'test-data/shift-domain-budget-15-feedback-bytes.json'
# One case holding every input: the split every card admits (test_shift_cases.ONE).
ONE = {'schema': 'zal/shift-case-split/1', 'cases': ['all'],
       'program': {'schema': 'zal/finite-expression/1', 'expression': ['const', 'all']},
       'semantic_bound': {'steps': 1, 'reason': 'One constant term.'}}
# Machine rows at the parser maximum: first-k with this K lists every failing input (SHIFT_WITNESSES.md).
from test_domain_caps import OLD_TUPLES

COMPLETE_K = OLD_TUPLES
# The pair fixture's correct pieces per (case, slot), from its semantics: event left adds one to a below C and
# leaves b; event right leaves a and adds one to b below C. The target is the source and the encoder the identity,
# so the target's own value (za, zb) is correct everywhere; x's value is correct where the event leaves the slot.
PAIR_CORRECT = {('left', 'a'): ['za'], ('left', 'b'): ['xb', 'zb'], ('right', 'a'): ['xa', 'za'],
                ('right', 'b'): ['zb']}
# Pair cards: card i puts piece i of each slot grammar in every (case, slot), so max(5, 3), not 5 x 3 or 15.
PAIR_CARDS = 5
# The withdrawal family at the parser maximum C = 21 (720(C+1) <= 16384, SHIFT_FAMILIES.md): the shipped
# admissible pause-class card's first-mode result there exceeds the exchange limit (measured 2026-11-17: refused).
EXCHANGE_C = 21
PAUSE_CLASS = HERE / 'examples/shift-families/admissible/pause-class.json'
WITHDRAWAL_BUDGET = 1907282
ROW_ALLOWANCE = 15840


def run(argv):
    stdout, stderr = io.StringIO(), io.StringIO()
    with redirect_stdout(stdout), redirect_stderr(stderr):
        try:
            code = shift_family.main(argv)
        except SystemExit as stop:
            return stop.code, {'reason': stderr.getvalue()}
    text = stdout.getvalue() or stderr.getvalue()
    return code, json.loads(text) if text else {}


def search(request, out):
    code, result = run(['search', str(request), '--out', str(out)])
    return code, observations(out,result)


def variant(root, source, change, base_change=None, values_from=None):
    """A copy of a request folder with the request (and optionally the base card) changed; paths stay valid."""
    root = Path(root)
    root.mkdir(parents=True, exist_ok=True)
    for path in source.iterdir():
        if path.is_file():
            (root / path.name).write_bytes(path.read_bytes())
    base = read_json(root / 'base.json')
    for side in ('source', 'target'):
        base[side]['path'] = str((source / base[side]['path']).resolve())
    if base_change is not None:
        base_change(base)
    (root / 'base.json').write_text(json.dumps(base))
    request = read_json(root / 'request.json')
    request['base']['sha256'] = sha((root / 'base.json').read_bytes())
    request['values'] = {role: str((source / file).resolve()) for role, file in request['values'].items()}
    change(request)
    (root / 'request.json').write_text(json.dumps(request))
    return root / 'request.json'


def small_counter(r):
    """The counter fixture at S = 3: the six leaves and no guarded piece (a guarded piece needs 6 nodes)."""
    r['grammar']['size_bound'] = {'nodes': 3, 'reason': 'QA: leaves only.'}
    r['card_allowance'] = {'value': 6, 'reason': 'QA: six leaves.'}


def pieces_of(result, case, slot=None):
    entry = result['per_case'][case] if slot is None else result['per_case'][case]['slots'][slot]
    return sorted(p['text'] for p in entry['correct'])


class FieldReportTests(unittest.TestCase):
    """Witness mode cases with declared output fields: per case, the failing inputs per field."""

    def test_differing_paths_is_empty_exactly_when_the_canonical_forms_agree(self):
        rng = random.Random(20261117)

        def value(depth=0):
            kind = rng.randrange(6 if depth < 3 else 4)
            return ([None, True, False, 0, 1, 'a'][rng.randrange(6)] if kind < 3 else
                    rng.randrange(-2, 3) if kind == 3 else
                    [value(depth + 1) for _ in range(rng.randrange(3))] if kind == 4 else
                    {k: value(depth + 1) for k in rng.sample('abcd', rng.randrange(4))})
        for _ in range(4000):
            source = value()
            decoded = deepcopy(source) if rng.random() < 0.3 else value()
            paths = shift_cases.differing_paths(source, decoded, shift_cases.program.Work(10 ** 6))
            self.assertEqual(paths == [], canonical(source) == canonical(decoded), (source, decoded))

    def test_fields_must_be_disjoint_paths(self):
        for fields, reason in (([], 'nonempty list of paths'), ([['a'], ['a']], 'must not contain one another'),
                               ([['a'], ['a', 'b']], 'must not contain one another'),
                               ([['a', '']], 'nonempty list of nonempty strings')):
            with self.subTest(fields=fields), self.assertRaisesRegex(ValueError, reason):
                shift_cases.admit(dict(ONE, fields=fields))
        shift_cases.admit(dict(ONE, fields=[['variables', 'a'], ['variables', 'b']]))

    def test_split_without_fields_reports_exactly_as_before(self):
        import shift_search
        admitted = shift_search.admit(COUNTER / 'request.json')
        split = {k: v for k, v in admitted['split'].items() if k != 'fields'}
        with tempfile.TemporaryDirectory() as tmp:
            path, _ = shift_search.card(admitted, {f: admitted['pieces'][None][0] for f in shift_search.factors(
                admitted)}, Path(tmp))
            concrete = Path(tmp) / 'C2'
            cards.instantiate(read_json(path), {'C': 2}, base=path.parent, out=concrete)
            result = judge.check_path(concrete / 'card.json', budget_work=10 ** 6, witness_mode='cases',
                                      case_split=shift_family.bind_case_split(split, {'C': 2}))
            for entry in result['evidence_card']['evidence']['case_report']['cases']:
                self.assertNotIn('fields', entry)

    def test_field_counts_equal_an_independent_attribution_of_the_complete_listing(self):
        import shift_search
        admitted = shift_search.admit(PAIR / 'request.json')
        pieces = admitted['pieces']
        # Card 3: slot a holds za (correct everywhere), slot b repeats its first piece 0 (wrong where b > 0).
        chosen = {(k, s): pieces[s][3] if s == 'a' else pieces[s][0] for k, s in shift_search.factors(admitted)}
        fields = {s: admitted['field_of'][s] for s in admitted['slots']}
        with tempfile.TemporaryDirectory() as tmp:
            path, _ = shift_search.card(admitted, chosen, Path(tmp))
            for c in (1, 3):
                concrete = Path(tmp) / ('C' + str(c))
                cards.instantiate(read_json(path), {'C': c}, base=path.parent, out=concrete)
                options = {'budget_work': 10 ** 6, 'machine_row_allowance': 98}
                listing = judge.check_path(concrete / 'card.json', witness_mode='first-k', witnesses=COMPLETE_K,
                                           **options)
                result = judge.check_path(concrete / 'card.json', witness_mode='cases',
                                          case_split=shift_family.bind_case_split(admitted['split'], {'C': c}),
                                          **options)
                expected = {k: {s: set() for s in fields} for k in ('left', 'right')}
                outside = {k: set() for k in ('left', 'right')}
                for witness in listing['evidence_card']['evidence']['witnesses']:
                    if witness['obligation'] not in {'C1', 'decoder'}:
                        continue
                    # This card's decoder, computed here: the target answer with a = z.a (za) and b = 0. The source
                    # answer is the target answer: the encoder is the identity and the target is the source.
                    x, source = witness['input'], witness['target_answer']
                    decoded = deepcopy(source)
                    decoded['variables']['b'] = 0
                    case = 'left' if x['event'] == 'left' else 'right'
                    for s, field in fields.items():
                        if decoded['variables'][field[1]] != source['variables'][field[1]]:
                            expected[case][s].add(canonical(x))
                    if {k: v for k, v in decoded.items() if k != 'variables'} != \
                            {k: v for k, v in source.items() if k != 'variables'}:
                        outside[case].add(canonical(x))
                report = {e['case']: e for e in result['evidence_card']['evidence']['case_report']['cases']}
                for case in expected:
                    entry = report[case]['fields']
                    self.assertEqual(entry['source_answers_not_one'], 0)
                    for s, field in fields.items():
                        self.assertEqual(entry['differs'][canonical(field)]['count'], len(expected[case][s]),
                                         (c, case, s))
                    self.assertEqual(entry['outside']['count'], len(outside[case]))
                    self.assertEqual(entry['unattributed']['count'], 0)
                self.assertGreater(sum(len(v['b']) for v in expected.values()), 0)
                self.assertEqual(sum(len(v['a']) for v in expected.values()), 0)


class SlotSearchTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.out = Path(cls.tmp.name) / 'out'
        cls.code, cls.result = search(PAIR / 'request.json', cls.out)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_found_with_one_card_per_piece_of_the_largest_slot_grammar(self):
        self.assertEqual(self.code, 0, self.result)
        self.assertEqual(self.result['status'], 'Found')
        self.assertEqual(self.result['judge_calls']['combined_cards'], PAIR_CARDS)
        for (case, slot), expected in PAIR_CORRECT.items():
            self.assertEqual(pieces_of(self.result, case, slot), sorted(expected), (case, slot))
        evaluation = self.result['evaluation']
        self.assertEqual(evaluation['syntactic_count'], 4)
        self.assertEqual(evaluation['distinct_function_count'], 1)
        self.assertEqual(evaluation['smallest']['size'], self.result['skeleton_nodes'] + 4)
        self.assertIsNone(evaluation['pareto'])

    def test_every_slot_verdict_agrees_with_a_whole_card_judged_alone(self):
        # Soundness control: each piece in one (case, slot), the target's own value in every other; the unchanged
        # family judge decides the whole card.
        import shift_search
        admitted = shift_search.admit(PAIR / 'request.json')
        by_text = {s: {p['text']: p for p in admitted['pieces'][s]} for s in admitted['slots']}
        good = {'a': by_text['a']['za'], 'b': by_text['b']['zb']}
        with tempfile.TemporaryDirectory() as tmp:
            for (case, slot), expected in PAIR_CORRECT.items():
                for text, piece in by_text[slot].items():
                    with self.subTest(case=case, slot=slot, piece=text):
                        chosen = {f: good[f[1]] for f in shift_search.factors(admitted)}
                        chosen[(case, slot)] = piece
                        label = 'control-' + case + '-' + slot + '-' + piece['id']
                        path, _ = shift_search.card(admitted, chosen, Path(tmp), label)
                        result = shift_family.check_path(
                            path, development=PAIR / 'development.json', held_out=PAIR / 'held-out.json',
                            budget_work=admitted['budget_work'], machine_row_allowance=98,
                            out=Path(tmp) / label, witness_mode='first-k', witnesses=1)
                        self.assertEqual(result['status'], 'Found' if text in expected else 'Refuted')

    def test_slot_refutations_name_the_slot_and_its_field(self):
        rows = [json.loads(line) for line in (self.out / 'refutations.jsonl').read_text().splitlines()]
        self.assertTrue(rows)
        for row in rows:
            self.assertEqual(row['schema'], 'zal/shift-search-refutation/2')
            self.assertIn(row['scope']['slot'], ('a', 'b'))
            self.assertNotIn(row['piece']['text'], PAIR_CORRECT[(row['scope']['case'], row['scope']['slot'])])
            if row['cause']['kind'] == 'decoder-dependent':
                self.assertEqual(row['cause']['field'], ['variables', row['scope']['slot']])

    def test_results_give_piece_texts_next_to_ids(self):
        for decoder in self.result['evaluation']['smallest']['pieces']:
            self.assertEqual([(p['case'], p['slot']) for p in decoder],
                             [('left', 'a'), ('left', 'b'), ('right', 'a'), ('right', 'b')])
            for p in decoder:
                self.assertIn(p['text'], PAIR_CORRECT[(p['case'], p['slot'])])
        entry = self.result['per_case']['left']['slots']['a']['correct'][0]
        self.assertEqual(set(entry), {'id', 'text', 'size'})


class SlotRefusalTests(unittest.TestCase):
    def test_a_source_with_other_than_one_answer_per_input_is_refused_by_name(self):
        def accept_only(base):
            base['source']['accepting_output'] = {
                'program': {'schema': 'zal/finite-expression/1',
                            'expression': ['eq', ['get', ['var', 'y'], ['const', 'class']], ['const', 'Accept']]},
                'semantic_bound': {'steps': 5, 'reason': 'Loop-free: 5 terms.'}}
        with tempfile.TemporaryDirectory() as tmp:
            request = variant(Path(tmp) / 'r', PAIR, lambda r: None, accept_only)
            code, result = search(request, Path(tmp) / 'out')
            self.assertEqual(code, 2, result)
            self.assertEqual(result['status'], 'Unknown')
            self.assertIn('source-not-one-answer-per-input', result['proposal']['blocked'])
            self.assertIn('one answer per input', result['proposal']['refusal']['reason'])
            self.assertIsNone(result['evaluation'])
            self.assertEqual(result['judge_calls']['combined_cards'], 1)

    def test_slots_need_c1(self):
        def sound_for_no(base):
            base['strength'] = 'sound-for-no'
        with tempfile.TemporaryDirectory() as tmp:
            code, reply = search(variant(Path(tmp) / 'r', PAIR, lambda r: None, sound_for_no), Path(tmp) / 'out')
            self.assertEqual(code, 2)
            self.assertIn('slot holes need C1', reply['reason'])
            self.assertFalse((Path(tmp) / 'out').exists())

    def test_the_semantic_bound_must_cover_the_largest_slot_decoder(self):
        def short(base):
            base['semantic_bound']['steps'] -= 1
        with tempfile.TemporaryDirectory() as tmp:
            code, reply = search(variant(Path(tmp) / 'r', PAIR, lambda r: None, short), Path(tmp) / 'out')
            self.assertEqual(code, 2)
            self.assertIn('must cover the largest decoder', reply['reason'])

    def test_a_slot_dispatch_that_is_not_an_output_field_is_refused(self):
        def in_a_let(r):
            body = r['decoder']['skeleton'][3][3][3][3]
            fields = body[1]['variables'][1]
            r['decoder']['skeleton'][3][3][3][3] = ['let', 'v', fields['a'], body]
            fields['a'] = ['var', 'v']
        with tempfile.TemporaryDirectory() as tmp:
            code, reply = search(variant(Path(tmp) / 'r', PAIR, in_a_let), Path(tmp) / 'out')
            self.assertEqual(code, 2)
            self.assertIn('must sit at an output record field', reply['reason'])

    def test_a_piece_that_reads_a_name_unbound_at_its_holes_is_refused(self):
        # Found in the first use: a grammar converted from a skeleton let r0 that the skeleton no longer binds.
        def unbound(r):
            r['grammar']['leaves'].append({'text': 'r', 'expression': ['var', 'r0']})
            r['card_allowance']['value'] = 100
        with tempfile.TemporaryDirectory() as tmp:
            code, reply = search(variant(Path(tmp) / 'r', COUNTER, unbound), Path(tmp) / 'out')
            self.assertEqual(code, 2)
            self.assertIn('reads a name not bound at its holes: r0', reply['reason'])
            self.assertFalse((Path(tmp) / 'out').exists())

    def test_one_slot_form_refusal_suggests_slots_for_a_record_valued_case(self):
        def constant_branch(r):
            d = r['decoder']['skeleton'][3][3][1]['variables'][1]['count']
            d[3] = ['if', ['eq', ['var', 'n'], ['const', 1]], ['hole', 'more'], ['const', 0]]
        with tempfile.TemporaryDirectory() as tmp:
            code, reply = search(variant(Path(tmp) / 'r', COUNTER, constant_branch), Path(tmp) / 'out')
            self.assertEqual(code, 2)
            self.assertIn('declare slots', reply['reason'])


class OutsideFieldTests(unittest.TestCase):
    def test_a_slot_is_never_correct_where_a_field_outside_the_slots_differs(self):
        # The skeleton's class is the constant Accept: it differs from the source answer at every rejected input,
        # whatever fills the slots. Each case has rejected inputs (a = C on left, b = C on right).
        def accept_class(r):
            r['decoder']['skeleton'][3][3][3][3][1]['class'] = ['const', 'Accept']
        with tempfile.TemporaryDirectory() as tmp:
            code, result = search(variant(Path(tmp) / 'r', PAIR, accept_class), Path(tmp) / 'out')
            self.assertEqual((code,result['status']), (2,'Unknown'))
            self.assertIn('kernel-enumeration-work-not-registered',result['blocked'])
            for case in ('left', 'right'):
                entry = result['per_case'][case]
                self.assertIsNotNone(entry['dead'])
                self.assertEqual(entry['dead']['obligation'], 'C1')
                self.assertEqual(entry['dead']['field'], 'outside every slot')
                for slot in ('a', 'b'):
                    self.assertEqual(entry['slots'][slot]['correct_count'], 0, (case, slot))
                    self.assertEqual(entry['slots'][slot]['wrong_by_decoder_independent_obligation'],
                                     result['grammar'][slot]['pieces'])


class CaseConstantTests(unittest.TestCase):
    def test_a_case_constant_is_substituted_with_its_own_case_value(self):
        def constant(r):
            small_counter(r)
            r['case_constants'] = {'one': {'zero': 1, 'more': 0},
                                   'reason': 'QA: the output on case zero (1), and 0 on case more.'}
            r['grammar']['leaves'].append({'text': 'k', 'expression': ['case-const', 'one']})
            r['card_allowance']['value'] = 7
        with tempfile.TemporaryDirectory() as tmp:
            code, result = search(variant(Path(tmp) / 'r', COUNTER, constant), Path(tmp) / 'out')
            self.assertEqual(code, 0, result)
            self.assertIn('k', pieces_of(result, 'zero'))
            self.assertNotIn('k', pieces_of(result, 'more'))
            piece = next(i for i,p in enumerate(read_json(Path(tmp)/'out/pieces.json')['slots'][0]['pieces']) if p['text']=='k')
            piece_id=read_json(Path(tmp)/'out/pieces.json')['slots'][0]['pieces'][piece]['id']
            card = Path(tmp)/'out/cards'/(piece_id+'-'+piece_id+'.json')
            self.assertIn(['const', 1], read_json(card)['decoder']['program']['expression'][3][3][1]['variables'][1]
                          ['count'][2:3])

    def test_case_constants_need_every_case_and_a_reason(self):
        for constants, reason in (({'one': {'zero': 1}, 'reason': 'QA'}, 'every declared case'),
                                  ({'one': {'zero': 1, 'more': 0}}, 'needs its reason')):
            def change(r, constants=constants):
                r['case_constants'] = constants
            with self.subTest(reason=reason), tempfile.TemporaryDirectory() as tmp:
                code, reply = search(variant(Path(tmp) / 'r', COUNTER, change), Path(tmp) / 'out')
                self.assertEqual(code, 2)
                self.assertIn(reason, reply['reason'])


class DeadCaseTests(unittest.TestCase):
    def test_a_case_with_only_decoder_dependent_failures_is_never_dead(self):
        def stop(r):
            small_counter(r)
            r['dead_case_stop'] = {'enabled': True, 'reason': 'QA'}
        with tempfile.TemporaryDirectory() as tmp:
            code, result = search(variant(Path(tmp) / 'r', COUNTER, stop), Path(tmp) / 'out')
            self.assertEqual(code, 0, result)
            self.assertEqual(result['status'], 'Found')
            self.assertIsNone(result['dead_case_stop']['stopped_after_card'])
            self.assertEqual(result['judge_calls']['combined_cards'], 6)
            for entry in result['per_case'].values():
                self.assertIsNone(entry['dead'])
                self.assertEqual(entry['wrong_by_decoder_independent_obligation'], 0)

    def test_inferred_verdicts_equal_the_full_runs_on_the_pilot_dead_splits(self):
        frozen = read_json(PILOT / 'full-runs.json')['runs']
        with tempfile.TemporaryDirectory() as tmp:
            for name in PILOT_DEAD:
                with self.subTest(split=name):
                    code, result = search(PILOT / name / 'request.json', Path(tmp) / name)
                    full = frozen[name]
                    self.assertEqual((code,result['status']), (2,'Unknown'))
                    self.assertEqual(result['enumeration']['designs_checked'],0)
                    self.assertIn('kernel-enumeration-work-not-registered',result['blocked'])
                    self.assertEqual(result['judge_calls']['combined_cards'], 1)
                    dead = {k for k, v in result['per_case'].items() if v['dead']}
                    self.assertEqual(dead, {k for k, ids in full['correct'].items() if not ids})
                    for case, (obligation, value) in PILOT_KILLS[name].items():
                        entry = result['per_case'][case]
                        self.assertEqual(entry['dead']['obligation'], obligation)
                        parameter = next(iter(entry['dead']['bindings']))
                        self.assertEqual(entry['dead']['bindings'][parameter], value)
                        # Every piece wrong on a dead case, as in the full run, most of them inferred.
                        self.assertEqual(entry['wrong_count'], full['wrong_count'][case])
                        self.assertEqual(entry['wrong_count'], full['pieces'])
                        self.assertEqual(entry['inferred_wrong'], full['pieces'] - 1)
                    pieces = json.loads((Path(tmp) / name / 'pieces.json').read_text())['slots'][0]['pieces']
                    for case, entry in result['per_case'].items():
                        if entry['dead']:
                            continue
                        # On a live case only card 0 was judged; its verdict is the full run's.
                        self.assertEqual(entry['not_judged'], full['pieces'] - 1)
                        self.assertEqual(entry['correct_count'] == 1, pieces[0]['id'] in full['correct'][case])

    def test_without_the_option_every_card_is_judged_and_the_killing_obligation_is_named(self):
        def full(r):
            r['dead_case_stop']['enabled'] = False
        with tempfile.TemporaryDirectory() as tmp:
            request = PILOT / 'retry-guard'
            code, result = search(variant(Path(tmp) / 'r', request, full), Path(tmp) / 'out')
            frozen = read_json(PILOT / 'full-runs.json')['runs']['retry-guard']
            self.assertEqual((code,result['status']), (2,'Unknown'))
            self.assertIn('kernel-enumeration-work-not-registered',result['blocked'])
            self.assertEqual(result['kernel_replay']['instances'],0)
            self.assertEqual(result['judge_calls']['combined_cards'], frozen['cards'])
            self.assertEqual({k: sorted(p['id'] for p in v['correct']) for k, v in result['per_case'].items()},
                             {k: sorted(v) for k, v in frozen['correct'].items()})
            self.assertEqual(result['per_case']['0']['dead']['obligation'], 'encoder')
            self.assertEqual(result['per_case']['0']['inferred_wrong'], 0)
            self.assertIn('kernel-enumeration-work-not-registered', result['answer'])


class ReplayTests(unittest.TestCase):
    def test_one_replay_per_distinct_function_and_the_others_are_never_found(self):
        with tempfile.TemporaryDirectory() as tmp:
            code, result = search(variant(Path(tmp) / 'r', COUNTER, small_counter), Path(tmp) / 'out')
            self.assertEqual(code, 0, result)
            chosen = result['evaluation']['smallest']['decoders']
            self.assertEqual(len(chosen), 2)                   # 1 or m on case zero, m on case more
            self.assertEqual(result['replay_counts'], {'chosen': 2, 'replayed': 1, 'not_replayed': 1})
            self.assertEqual(len(result['replays']), 1)
            self.assertEqual(result['replays'][0]['status'], 'Found')
            other = result['not_replayed'][0]
            self.assertEqual(other['status'], 'same function at the judged values; not replayed')
            self.assertNotIn(other['decoder'], [r['decoder'] for r in result['replays']])
            self.assertEqual(result['scope'], result['replays'][0]['scope'])
            self.assertIn('finite checked at C in {1, 2, 3, 4, 6}', result['scope'])

    def test_replays_run_under_the_replay_budget(self):
        def tight(r):
            small_counter(r)
            r['replay_budget_work'] = {'value': 50, 'reason': 'QA: below every replay instance work.'}
        with tempfile.TemporaryDirectory() as tmp:
            code, result = search(variant(Path(tmp) / 'r', COUNTER, tight), Path(tmp) / 'out')
            self.assertEqual((code, result.get('status')), (2, 'Unknown'), result)
            self.assertTrue(any(r['verdict']=='Unknown' for r in result['replays'][0]['bindings'].values()))
            self.assertEqual(result['replays'][0]['status'], 'Unknown')
            self.assertEqual(result['budget']['replay']['replay_budget_work'], 50)
            self.assertEqual(result['budget']['judged']['budget_work'], 391)
            self.assertEqual(result['budget']['replay']['values_never_judged_in_search'], [6])
            self.assertEqual(result['budget']['judged']['values'], [1, 2, 3, 4])

    def test_a_round_one_request_is_refused_with_the_reason(self):
        with tempfile.TemporaryDirectory() as tmp:
            def old(r):
                r['schema'] = 'zal/shift-search-request/1'
                del r['replay_budget_work']
            code, reply = search(variant(Path(tmp) / 'r', COUNTER, old), Path(tmp) / 'out')
            self.assertEqual(code, 2)
            self.assertIn('replay_budget_work', reply['reason'])


class PlanTests(unittest.TestCase):
    def test_plan_reports_counts_and_allowances_and_judges_nothing(self):
        with patch.object(shift_family, 'check_path', side_effect=AssertionError('plan judged a card')), \
                patch.object(judge, 'check', side_effect=AssertionError('plan judged a card')):
            code, plan = run(['search', str(PAIR / 'request.json'), '--plan'])
        self.assertEqual(code, 0, plan)
        self.assertEqual(plan['judged'], 'nothing')
        self.assertEqual(plan['pieces'], {'a': 5, 'b': 3})
        self.assertEqual(plan['cards'], PAIR_CARDS)
        self.assertEqual(plan['allowances']['card_allowance']['needed'], PAIR_CARDS)
        self.assertEqual(plan['skeleton_nodes'], 47)
        self.assertEqual(plan['smallest_possible_decoder_nodes'], 47 + 4)
        self.assertEqual(plan['largest_decoder_nodes'], 47 + 2 * (3 + 1))
        self.assertEqual(plan['allowances']['machine_row_allowance']['needed'], 2 * 7 ** 2)
        self.assertEqual(plan['case_split']['fields'], [['variables', 'a'], ['variables', 'b']])

    def test_plan_gives_the_count_a_too_small_card_allowance_hides(self):
        import shift_search
        with tempfile.TemporaryDirectory() as tmp:
            def generous(r):
                r['card_allowance']['value'] = 10 ** 6
            plan = shift_search.plan_path(variant(Path(tmp) / 'r', WITHDRAWAL, generous))
            self.assertEqual(plan['cards'], 126)
            self.assertEqual(plan['pieces'], {'': 126})


class FirstModeRefusalTests(unittest.TestCase):
    def test_first_mode_over_the_exchange_limit_names_the_mode_and_the_alternative(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            for role, value in (('development', 1), ('held-out', EXCHANGE_C)):
                (tmp / (role + '.json')).write_text(json.dumps(
                    {'schema': 'zal/shift-family-values/1', 'id': role, 'reason': 'QA', 'values': [{'C': value}]}))
            code, reply = run(['check', str(PAUSE_CLASS), '--development', str(tmp / 'development.json'),
                               '--held-out', str(tmp / 'held-out.json'), '--budget-work', str(WITHDRAWAL_BUDGET),
                               '--machine-row-allowance', str(ROW_ALLOWANCE), '--witness-mode', 'first',
                               '--out', str(tmp / 'out')])
            self.assertEqual(code, 2)
            self.assertIn('witness-mode first', reply['reason'])
            self.assertIn('--witness-mode first-k --witnesses 1', reply['reason'])
            self.assertIn('serialized data budget exceeded', reply['reason'])


class IdentityMappingTests(unittest.TestCase):
    """Current first, cases and repair receipts are pinned independently of the archived receipts."""

    def test_shipped_cards_match_current_feedback_golden(self):
        historical = read_json(GOLDEN)
        golden = read_json(BUDGET_GOLDEN)
        self.assertEqual(judge.identity(witness_mode='cases'), judge.identity(witness_mode='repair'))
        self.assertEqual(historical['previous_golden_sha256'], sha(PREVIOUS_GOLDEN.read_bytes()))
        self.assertEqual(golden['previous_golden_sha256'], sha(GOLDEN.read_bytes()))
        self.assertEqual(golden['previous_default_golden_sha256'], sha(PREVIOUS_BUDGET_GOLDEN.read_bytes()))
        self.assertEqual(golden['previous_round_six_golden_sha256'], sha(ROUND_SIX_BUDGET_GOLDEN.read_bytes()))
        self.assertEqual(golden['previous_round_seven_golden_sha256'], sha(ROUND_SEVEN_BUDGET_GOLDEN.read_bytes()))
        self.assertEqual(golden['previous_round_eight_golden_sha256'], sha(ROUND_EIGHT_BUDGET_GOLDEN.read_bytes()))
        self.assertEqual(golden['previous_round_nine_golden_sha256'], sha(ROUND_NINE_BUDGET_GOLDEN.read_bytes()))
        self.assertEqual(golden['previous_round_ten_golden_sha256'], sha(ROUND_TEN_BUDGET_GOLDEN.read_bytes()))
        self.assertEqual(golden['previous_round_eleven_golden_sha256'], sha(ROUND_ELEVEN_BUDGET_GOLDEN.read_bytes()))
        self.assertEqual(golden['previous_round_fourteen_golden_sha256'], sha(ROUND_FOURTEEN_BUDGET_GOLDEN.read_bytes()))
        self.assertEqual(golden['cases'].keys(), historical['cases'].keys())
        with tempfile.TemporaryDirectory() as tmp:
            split = Path(tmp) / 'one.json'
            split.write_text(json.dumps(ONE))
            seen = 0
            for path, schema in shipped_shifts():
                for mode, extra in (('repair', ('--witness-mode', 'repair')),
                                    ('cases', ('--witness-mode', 'cases', '--cases', str(split)))):
                    with self.subTest(path=path, mode=mode):
                        code, outputs = capture_cli(path, schema, extra)
                        projected = {field: sha(raw.replace(str(ROOT).encode(), b'<REPO>')
                                                .replace(str(split).encode(), b'<SPLIT>'))
                                     for field, raw in outputs.items()}
                        self.assertEqual({'exit': code, 'sha256': projected},
                                         golden['cases'][str(path.relative_to(ROOT)) + ' ' + mode])
                        seen += 1
            self.assertEqual(seen, len(golden['cases']))

    def test_first_mode_family_matches_current_golden_where_the_result_fits(self):
        golden = read_json(BUDGET_GOLDEN)['family_first']
        historical = read_json(GOLDEN)['family_first']
        for key in ('development', 'held_out', 'exit'):
            self.assertEqual(golden[key], historical[key])
        self.assertEqual(golden['files'].keys(), historical['files'].keys())
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            out = tmp / 'out'
            code, _ = run(['check', str(PAUSE_CLASS), '--development', str(HERE / golden['development']),
                           '--held-out', str(HERE / golden['held_out']), '--budget-work', str(WITHDRAWAL_BUDGET),
                           '--machine-row-allowance', str(ROW_ALLOWANCE), '--witness-mode', 'first',
                           '--out', str(out)])
            self.assertEqual(code, golden['exit'])
            files = {str(p.relative_to(out)): sha(p.read_bytes().replace(str(ROOT).encode(), b'<REPO>')
                                                  .replace(str(out).encode(), b'<OUT>'))
                     for p in sorted(out.rglob('*')) if p.is_file()}
            self.assertEqual(files, golden['files'])


if __name__ == '__main__':
    unittest.main()
