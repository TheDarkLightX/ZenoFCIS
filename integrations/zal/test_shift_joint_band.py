"""Exercise selection and receipts on the stage-4 replay-dominance and padded stay controls."""
from contextlib import redirect_stderr, redirect_stdout
import io
import json
from pathlib import Path
import tempfile
import unittest

import shift_joint
import shift_verdict as kernel
from finite_evidence import sha
from test_shift_joint import STAY, design_key, flat, source_keys, variant
from zal_notation.core import canonical

# Stage 4 measured 418 - 406 units here and the same gap on padded stay.
STAGE4_WORK_GAP = 12
BAND_REASON = 'Stage-4 native work gap at C=2, keeping the boundary ties.'


def dominance_request(directory):
    def change(request):
        p = ['get', ['get', ['var', 'x'], ['const', 'variables']], ['const', 'p']]
        # C=3 is the replay-only binding in the inherited stay fixture.
        fast = ['if', ['lt', ['param', 'C'], ['const', 3]], p, ['const', None]]
        slow = p
        # The guard, literal, comparison, and unused branch add five AST nodes.
        # Three lets add six executed nodes, making slow larger and dearer.
        for binder in ('a', 'b', 'c'):
            slow = ['let', binder, ['const', 0], slow]
        menus = [{'text': label, 'expression': expression}
                 for label, expression in [('fast', fast), ('fast-alias', fast), ('slow', slow)]]
        request['id'] = 'replay-dominance'
        request['decoder']['menus'] = {'d': menus}
        request['encoder_axes'][0]['image'] = [0]
        request['fold_allowance'] = dict(value=len(menus), reason='One slice per raw decoder menu entry at most.')
        request['card_allowance'] = dict(value=len({canonical(m['expression']) for m in menus}),
                                         reason='One probe per distinct decoder and the only uniform image.')
        request['replay_selection'] = 'smallest-and-pareto'

    return variant(directory, STAY, 'positive.json', change)


def band_centre_request(directory):
    """Padded stay whose smallest decoder is not its cheapest one at the cost binding."""
    p = ['get', ['get', ['var', 'x'], ['const', 'variables']], ['const', 'p']]
    # Three lets: six executed nodes around p, 11 nodes in all.
    dear_small = p
    for binder in ('a', 'b', 'c'):
        dear_small = ['let', binder, ['const', 0], dear_small]
    # A true guard executes two nodes around p; its five-node branch never runs, 12 nodes in all.
    unused = ['let', 'u', ['const', 0], ['let', 'v', ['const', 0], ['const', 0]]]
    cheap_big = ['if', ['const', True], p, unused]
    # The padded allowance with the largest decoder grown from 24 to 28 nodes.
    reason = ('At the largest listed binding {"C": 2}: source endpoint 64; target endpoint 64; loop-free rows '
              'D_source(1+encoder+largest decoder) = 9*(1+44+28) = 657; verification total 785.')

    def change(request):
        request['id'] = 'band-centre'
        request['decoder']['menus'] = {'d': [{'text': 'dear small', 'expression': dear_small},
                                             {'text': 'cheap big', 'expression': cheap_big}]}
        for key in ('budget_work', 'replay_budget_work'):
            request[key] = dict(value=785, reason=reason)

    return variant(directory, STAY / 'padded', 'request.json', change)


class CostBandTests(unittest.TestCase):
    def invoke(self, request, out, delta=None, reason=None):
        argv = ['search', str(request), '--out', str(out)]
        if delta is not None:
            argv += ['--cost-band', str(delta)]
        if reason is not None:
            argv += ['--band-reason', reason]
        stdout, stderr = io.StringIO(), io.StringIO()
        with redirect_stdout(stdout), redirect_stderr(stderr):
            try:
                code = shift_joint.main(argv)
            except SystemExit as stop:
                code = stop.code
        return code, json.loads(stdout.getvalue()) if stdout.getvalue() else {'reason': stderr.getvalue()}

    def assert_exact_receipts(self, replay, expected, directory, budget):
        self.assertEqual(replay['status'], 'Found')
        self.assertEqual(sha(Path(replay['card']).read_bytes()), replay['card_sha256'])
        receipts = replay['receipts']
        self.assertEqual({canonical(r['bindings']) for r in receipts}, set(expected))
        self.assertEqual(len(receipts), len(expected))
        self.assertEqual(set(replay['bindings']), set(expected))
        for index, receipt in enumerate(receipts):
            evidence = Path(receipt['evidence'])
            concrete = evidence.with_name('card.json')
            self.assertEqual(sha(evidence.read_bytes()), receipt['evidence_sha256'])
            self.assertEqual(sha(concrete.read_bytes()), receipt['concrete_sha256'])
            out = directory / str(index)
            replayed = kernel.concrete_path(concrete, {'budget_work': budget}, out=out, evidence_path=evidence)
            self.assertEqual(replayed['status'], 'Found')
            self.assertEqual((out / 'evidence.json').read_bytes(), evidence.read_bytes())
            binding = canonical(receipt['bindings'])
            self.assertEqual(receipt['verdict'], expected[binding])
            self.assertEqual(replay['bindings'][binding]['verdict'], expected[binding])

    def test_standard_selection_misses_the_only_complete_replay(self):
        with tempfile.TemporaryDirectory() as scratch:
            root = Path(scratch)
            path = dominance_request(root / 'input')
            truth, _ = flat(path, root / 'literal', replay=True)
            j, r = [canonical({'C': n}) for n in (1, 2)], canonical({'C': 3})
            self.assertEqual(len(truth), 2)
            fast, slow = truth.values()
            self.assertEqual([fast['verdicts'][b] for b in j], ['Found', 'Found'])
            self.assertEqual([slow['verdicts'][b] for b in j], ['Found', 'Found'])
            self.assertEqual((fast['verdicts'][r], slow['verdicts'][r]), ('Refuted', 'Found'))
            self.assertLess(fast['size'], slow['size'])
            self.assertEqual(slow['work'][j[-1]] - fast['work'][j[-1]], STAGE4_WORK_GAP)
            code, standard = self.invoke(path, root / 'standard')
            self.assertEqual((code, standard.get('status')), (2, 'Unknown'))
            self.assertEqual([row['status'] for row in standard['replays']], ['Refuted'])

    def test_inclusive_band_recovers_dominated_card_with_exact_replays(self):
        with tempfile.TemporaryDirectory() as scratch:
            root = Path(scratch)
            path = dominance_request(root / 'input')
            code, result = self.invoke(path, root / 'band', STAGE4_WORK_GAP, BAND_REASON)
            self.assertEqual((code, result.get('status')), (0, 'Found'), result.get('reason'))
            proposal = json.loads((root / 'band' / 'proposal.json').read_bytes())
            self.assertEqual(proposal['cost_band']['reason'], BAND_REASON)
            self.assertEqual(proposal['cost_band']['delta'], STAGE4_WORK_GAP)
            fast, slow = result['replays']
            self.assertEqual([design_key(r['design'])[0] for r in (fast, slow)], [('fast',), ('slow',)])
            self.assertEqual(fast['status'], 'Refuted')
            self.assertEqual(fast['bindings'][canonical({'C': 3})]['verdict'], 'Refuted')
            self.assertTrue(fast['receipts'][-1]['witnesses'])
            self.assert_exact_receipts(slow, {canonical(b): 'Found' for b in result['J'] + result['R']},
                                       root / 'receipt-audit', result['checked_allowances']['replay_budget_work']['value'])

    def test_failed_replay_at_a_claimed_binding_never_establishes_found(self):
        with tempfile.TemporaryDirectory() as scratch:
            root = Path(scratch)
            path = dominance_request(root / 'input')
            code, result = self.invoke(path, root / 'tight', STAGE4_WORK_GAP - 1, BAND_REASON)
            self.assertEqual((code, result.get('status')), (2, 'Unknown'), result.get('reason'))
            self.assertEqual([(design_key(r['design'])[0], r['status']) for r in result['replays']],
                             [(('fast',), 'Refuted')])
            self.assertNotIn('finite checked', result['scope'])

    def test_padded_band_preserves_all_boundary_ties_in_grammar_order(self):
        with tempfile.TemporaryDirectory() as scratch:
            root = Path(scratch)
            fixture = STAY / 'padded'
            request = fixture / 'request.json'
            standard = variant(root / 'standard-input', fixture, 'request.json',
                               lambda r: r.update(replay_selection='smallest-and-pareto'))
            truth, _ = flat(request, root / 'literal', replay=True)
            self.assertEqual(len(truth), 16)
            self.assertTrue(all(set(row['verdicts'].values()) == {'Found'} for row in truth.values()))
            cost = canonical({'C': 2})
            least = min(row['work'][cost] for row in truth.values())
            code, result = self.invoke(standard, root / 'standard')
            self.assertEqual((code, len(result.get('replays', []))), (0, 8))
            for delta, count in ((0, 8), (STAGE4_WORK_GAP - 1, 8), (STAGE4_WORK_GAP, 16)):
                with self.subTest(delta=delta):
                    code, result = self.invoke(request, root / f'band-{delta}', delta, BAND_REASON)
                    self.assertEqual((code, result.get('status')), (0, 'Found'), result.get('reason'))
                    expected = [key for key, row in truth.items() if row['work'][cost] <= least + delta]
                    self.assertEqual(len(expected), count)
                    self.assertEqual([design_key(row['design']) for row in result['replays']], expected)
                    for key, replay in zip(expected, result['replays'], strict=True):
                        actual = {b: p['verdict'] for b, p in replay['bindings'].items()}
                        self.assertEqual(actual, truth[key]['verdicts'])
                        self.assertEqual(replay['bindings'][cost]['work'], truth[key]['work'][cost])
                        self.assertEqual({canonical(r['bindings']) for r in replay['receipts']}, set(actual))

    def test_band_never_uses_unverified_probe_rows(self):
        def forge(_path, *, observed, **_options):
            # The forged row remains internally balanced but has no native work receipt.
            instance = observed['held_out'][0]
            instance['case_report']['cases'][0]['work'] += 1
            instance['coverage']['work'] += 1
            instance['work'] += 1
            return observed

        with tempfile.TemporaryDirectory() as scratch:
            root = Path(scratch)
            path = dominance_request(root / 'input')
            out = root / 'out'
            result = shift_joint.search_path(path, out=out, cost_band=STAGE4_WORK_GAP,
                                             band_reason=BAND_REASON, _judge=forge)
            proposal = json.loads((out / 'proposal.json').read_bytes())
            self.assertIn('unverified-probe-observation', proposal['blocked'])
            self.assertEqual((result['status'], result['replays']), ('Unknown', []))

    def test_band_requires_explicit_nonnegative_width_and_nonblank_reason(self):
        with tempfile.TemporaryDirectory() as scratch:
            root = Path(scratch)
            path = dominance_request(root / 'input')
            for delta, reason in ((None, BAND_REASON), (0, None), (-1, BAND_REASON), (0, '  ')):
                with self.subTest(delta=delta, reason=reason):
                    out = root / 'refused'
                    code, result = self.invoke(path, out, delta, reason)
                    self.assertEqual(code, 2)
                    self.assertFalse(out.exists())
                    self.assertIn('cost band', result['reason'])

    def test_all_survivors_band_over_the_replay_allowance_blocks_before_replay(self):
        with tempfile.TemporaryDirectory() as scratch:
            root = Path(scratch)
            # The padded band at the stage-4 width has 16 members; an allowance of 15 must block it, never cut it.
            request = variant(root / 'input', STAY / 'padded', 'request.json', lambda r: r.update(
                replay_allowance=dict(value=15, reason='One below the 16-member band at the stage-4 width.')))
            code, result = self.invoke(request, root / 'out', STAGE4_WORK_GAP, BAND_REASON)
            self.assertEqual((code, result.get('status')), (2, 'Unknown'), result.get('reason'))
            self.assertEqual(result['replays'], [])
            proposal = json.loads((root / 'out' / 'proposal.json').read_bytes())
            self.assertIn('replay-allowance-below-selected-designs: at least 16 selected, allowance 15',
                          proposal['blocked'])

    def test_band_is_centred_on_the_least_survivor_work_not_the_smallest_design(self):
        with tempfile.TemporaryDirectory() as scratch:
            root = Path(scratch)
            request = band_centre_request(root / 'input')
            truth, _ = flat(request, root / 'literal', replay=True)
            cost = canonical({'C': 2})
            least = min(row['work'][cost] for row in truth.values())
            smallest = min(row['size'] for row in truth.values())
            # The fixture's premise: every smallest design costs more than the least work.
            self.assertTrue(all(row['work'][cost] > least for row in truth.values() if row['size'] == smallest))
            code, result = self.invoke(request, root / 'band', 0, 'Exact least-work ties only.')
            self.assertEqual((code, result.get('status')), (0, 'Found'), result.get('reason'))
            proposal = json.loads((root / 'band' / 'proposal.json').read_bytes())
            self.assertEqual(proposal['cost_band']['minimum_work'], least)
            expected = [key for key, row in truth.items() if row['work'][cost] == least]
            self.assertEqual(len(expected), 8)
            self.assertEqual([design_key(row['design']) for row in result['replays']], expected)
            for key, replay in zip(expected, result['replays'], strict=True):
                self.assertEqual(replay['bindings'][cost]['work'], least)
                self.assertEqual({b: v['verdict'] for b, v in replay['bindings'].items()}, truth[key]['verdicts'])
