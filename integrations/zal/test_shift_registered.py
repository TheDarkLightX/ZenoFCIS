"""Outcome controls for a candidate-only verifier. No source identity goldens."""

from copy import deepcopy
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch

import shift_check as native
import shift_family as family
import shift_joint as joint
import shift_literal as literal
import shift_search as fixed
import shift_value as value
import shift_verdict as kernel
from finite_evidence import read_json, sha
import test_shift_adoption as fixtures
from test_shift_adoption import SHIFTS, HERE
from test_shift_value import value_card


class RegisteredTests(TestCase):
    def setUp(self):
        self.f = fixtures.AdoptionTests()
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)
        self.root = self.f.root

    def request(self, terms, *, replay=(), development=1, held=2, rows=10, work=None, label='registered'):
        original = self.f.counter()
        r = read_json(original)
        r['id'] = label
        r['decoder'].update(cases=['all'], skeleton=['hole', 'all'])
        r['grammar'].update(
            leaves=[dict(text=k, expression=v) for k, v in terms],
            size_bound=dict(nodes=max(literal.size(v) for _, v in terms), reason='Largest test leaf'),
        )
        for key, number in [
            ('card_allowance', len(terms)),
            ('replay_allowance', len(terms)),
            ('machine_row_allowance', rows),
        ]:
            r[key]['value'] = number
        for role, values in [
            ('development', [development]),
            ('held_out', [held]),
            ('replay_held_out', [held, *replay]),
        ]:
            base = read_json(self.root / 'held_out.json')
            r['values'][role] = role + '.json'
            self.f.write(
                role + '.json', dict(base, id=role.replace('_', '-'), values=[{'C': v} for v in values])
            )
        units = len(terms) * (2 + len(replay)) * r['replay_budget_work']['value']
        r['enumeration_work'] = dict(
            value=units if work is None else work, reason='Full product of test replay allowances.'
        )
        return self.f.write(original.name, r)

    def test_01_registered_membership_in_both_directions(self):
        for i, terms in enumerate(([('bad', ['const', 0]), ('good', ['var', 'z'])], [('bad', ['const', 0])])):
            path = self.request(terms)
            with patch.object(fixed, 'admit', side_effect=AssertionError('called proposer')):
                verifier = kernel.prepare_search(path)
            out = self.root / str(i)
            out.mkdir()
            result = verifier.exhaust(out)
            self.assertEqual(result['status'], ('Found', 'Refuted')[i])
            self.assertEqual(result['designs'], len(terms))
            if i:
                with self.assertRaisesRegex(ValueError, 'outside|member'):
                    verifier.candidate(out, ['t001'])

    def test_02_common_problem_and_target_are_from_native_members(self):
        first = read_json(SHIFTS / 'T1.json')
        other = dict(first, source=first['target'])
        other['source'] = dict(other['source'], path=str(SHIFTS / other['source']['path']))
        other['target'] = other['source']
        path = self.f.write('other.json', other)
        manifest = self.f.write(
            'list.json',
            dict(
                schema='zal/shift-candidates/1',
                candidates=[
                    dict(id='one', path=str(SHIFTS / 'T1.json'), budget_work=100),
                    dict(id='two', path=str(path), budget_work=100),
                ],
            ),
        )
        with self.assertRaisesRegex(ValueError, 'same source'):
            native.candidates(manifest, budget_work=200, witness_mode='first')
        m = read_json(manifest)
        m['candidates'].pop()
        self.f.write(manifest.name, m)
        packet = native.candidates(manifest, budget_work=200, witness_mode='first')
        self.assertEqual(
            packet['evidence_card']['shift_obligations']['target_relation'][0]['version_sha256'],
            first['target']['sha256'],
        )

    def test_03_real_fallback_witness_comes_from_same_run(self):
        from test_shift_repair import NearBound, BUDGET

        control = NearBound(self.root, listed=True, inputs=8)
        path = control.materialize(control.padding_for(0))
        first = control.run(path, budget_work=BUDGET, witness_mode='first')
        result = control.run(path, budget_work=BUDGET, witness_mode='first-k-last', witnesses=8)
        # Leave room for the measured marker but too little for eight native witnesses.
        overhead = control.file_bytes(result) - control.file_bytes(first)
        path = control.materialize(control.padding_for(overhead + control.per_character))
        first = control.run(path, budget_work=BUDGET, witness_mode='first')
        out = self.root / 'framed'
        cli = self.f.cli('run.py', 'shift-check', '--candidates', path, '--budget-work', BUDGET,
                         '--witness-mode', 'first-k-last', '--witnesses', 8, '--out', out)
        self.assertEqual(cli.returncode, 1, cli.stderr)
        result = read_json(out / 'result.json')
        marker = result['evidence_card']['evidence']['witness_fallback']
        self.assertGreater(marker['framed_bytes'], native.MAX_BYTES)
        for p in ('witnesses', 'exclusions'):
            self.assertEqual(result['evidence_card']['evidence'][p], first['evidence_card']['evidence'][p])

    def test_04_probe_result_matches_native_phase(self):
        path = self.request([('bad', ['const', 0]), ('good', ['var', 'z'])])
        out = self.root / 'search'
        self.assertEqual(fixed.search_path(path, out=out)['status'], 'Found')
        for card in sorted((out / 'runs').glob('*/result.json')):
            child = read_json(card)
            statuses = []
            for row in child['development'] + child['held_out']:
                receipt = read_json(card.parent / row['artifacts'] / 'evidence.json')
                statuses.append(receipt['result']['answer'])
                self.assertEqual(row['verdict'], statuses[-1])
            self.assertEqual(child['status'], kernel.design(statuses))
            self.assertEqual(child['kernel_replay']['instances'], len(statuses))

    def test_05_scope_value_identity_and_group(self):
        path = self.request([('good', ['var', 'z'])])
        with patch.object(family, 'checked_scope', return_value='finite checked at C in {99}'):
            verifier = kernel.prepare_search(path)
            verifier.candidate(self.root / 'out', ['t000'])
            result = verifier.publish(self.root / 'out')
        self.assertEqual(result['scope'], 'finite checked at C in {1, 2}')
        for role, v in result['value_sets'].items():
            raw = (path.parent / read_json(path)['values'][role]).read_bytes()
            self.assertEqual(
                (v['sha256'], v['id'], v['reason']),
                (sha(raw), read_json(Path(v['path']))['id'], read_json(Path(v['path']))['reason']),
            )
        self.assertNotIn('represents', result['replays'][0])
        self.assertEqual(result['parameters'], ['C'])
        self.assertEqual(result['cost_binding'], {'C': 2})
        self.assertEqual(result['authority'], 'none')
        self.assertEqual(result['request']['sha256'], sha(path.read_bytes()))
        joint_doc = self.f.joint_request()
        joint_doc['cost_binding'] = {'C': 1}
        joint_path = self.f.write('joint-cost.json', joint_doc)
        joint_verifier = kernel.prepare_search(joint_path)
        # The registered cost binding can differ from the greatest judged binding.
        joint_result = joint_verifier.publish(self.root / 'joint-cost')
        self.assertEqual(joint_result['cost_binding'], {'C': 1})

    def test_06_native_result_and_refusal_files_pinned(self):
        path = self.request([('bad', ['const', 0])], rows=2)
        out = self.root / 'out'
        out.mkdir()
        verifier = kernel.prepare_search(path)
        row = verifier.candidate(out, ['t000'])
        self.assertEqual(row['status'], 'Refuted')
        paths = [out / 'replays/0/development/0/result.json', out / 'replays/0/held-out/0/refusal.json']
        for file in paths:
            saved = file.read_bytes()
            file.write_bytes(b'{}\n')
            with self.assertRaisesRegex(ValueError, 'changed'):
                verifier.publish(out)
            file.write_bytes(saved)

    def test_07_candidate_needs_only_registered_inputs(self):
        path = self.request([('good', ['var', 'z'])])
        out = self.root / 'out'
        out.mkdir()
        verifier = kernel.prepare_search(path)
        row = verifier.candidate(out, ['t000'])
        row['status'] = 'Unknown'
        result = verifier.publish(out)
        self.assertEqual((result['status'], result['replays'][0]['status']), ('Found', 'Found'))
        self.assertEqual(result['authority'], 'none')
        self.assertNotIn('predicted', next(iter(result['replays'][0]['bindings'].values())))

    def test_08_try_alias_when_only_replay_separates(self):
        # Equal size and meaning at J. At C=4 only the second expression returns z.
        def term(bad):
            return [
                'if',
                ['eq', ['param', 'C'], ['const', 4]],
                ['const', 0] if bad else ['var', 'z'],
                ['var', 'z'],
            ]

        path = self.request([('a', term(True)), ('b', term(False))], replay=[4])
        out = self.root / 'out'
        request = read_json(path)
        request.pop('enumeration_work')
        self.f.write(path.name, request)
        packet = fixed.search_path(path, out=out)
        self.assertEqual(packet['status'], 'Found')
        self.assertEqual([r['status'] for r in packet['replays']], ['Refuted', 'Found'])
        self.assertIsNone(packet['enumeration'])

    def test_09_binding_order_does_not_drop_counterexample(self):
        for i, (dev, held) in enumerate(((3, 1), (1, 3))):
            path = self.request([('bad', ['const', 0])], development=dev, held=held, rows=2)
            verifier = kernel.prepare_search(path)
            out = self.root / str(i)
            out.mkdir()
            result = verifier.exhaust(out)
            self.assertEqual(result['status'], 'Refuted')
            self.assertEqual(result['witnesses'][0]['bindings'], {'C': 1})
            self.assertEqual(verifier.ledger.instances, 2 - i)
            if i == 0:
                large_first_work = verifier.ledger.work
            else:
                self.assertGreater(large_first_work, verifier.ledger.work)

    def test_10_multibyte_id_works_after_plan(self):
        path = self.request([('good', ['var', 'z'])], label='計' * 90)
        self.assertEqual(fixed.plan_path(path)['status'], 'planned')
        self.f.packet(self.f.cli('shift_family.py', 'search', path, '--out', self.root / 'out'), 'Found', 0)
        doc = self.f.joint_request()
        doc['id'] = '計' * 90
        path = self.f.write('joint.json', doc)
        self.assertEqual(joint.plan_path(path)['status'], 'planned')
        self.f.packet(self.f.cli('shift_joint.py', 'search', path, '--out', self.root / 'joint'), 'Found', 0)

    def test_n1_value_uses_registered_card(self):
        path = self.f.write('bad.json', value_card('T1'))
        with patch.object(value, 'read_json', return_value=value_card('identity'), create=True):
            self.assertEqual(value.check_path(path, budget_work=1000)['status'], 'Refuted')
        m = self.f.write(
            'list.json',
            dict(
                schema='zal/value-candidates/1',
                candidates=[dict(id='bad', path=path.name, sha256='0' * 64, budget_work=1000)],
            ),
        )
        with self.assertRaisesRegex(ValueError, 'digest'):
            value.candidates(m, budget_work=1000)

    def test_n4_no_fallback_for_frame_that_fits(self):
        path = SHIFTS / 'T1.json'
        doc = read_json(path)
        opts = dict(budget_work=100, witness_mode='first-k-last', witnesses=1)
        packet = native.check(doc, base=path.parent, **opts)
        fall = dict(
            mode='first',
            reason='report-exceeds-exchange-bound',
            exchange_refusal='some error',
            framed_bytes=1,
            exchange_byte_bound=native.MAX_BYTES,
        )
        for marker in [fall, dict(fall, framed_bytes=native.MAX_BYTES + 1, extra=True)]:
            packet['evidence_card']['evidence']['witness_fallback'] = marker
            with self.assertRaisesRegex(ValueError, 'fallback'):
                kernel.bind(packet, packet['candidate_sha256'], **opts)

    def test_n8_compare_total_work_to_registration(self):
        for delta in (-1, 0, 1):
            r = self.request([('bad', ['const', 0])], work=2 * 391 + delta)
            out = self.root / str(delta)
            out.mkdir()
            v = kernel.prepare_search(r)
            answer = v.exhaust(out)
            self.assertEqual(answer['required_work'], 782)
            self.assertEqual(answer['status'], 'Unknown' if delta < 0 else 'Refuted')
            self.assertEqual(v.ledger.instances, int(delta >= 0))

    def test_f1_bool_is_not_an_encoder_value(self):
        grammar = kernel.prepare_search(HERE / 'examples/shift-joint/grid/request.json')._grammar
        decoder, tables = next(grammar.selections())
        tables = [list(row) for row in tables]
        tables[0][0] = False
        with self.assertRaisesRegex(ValueError, 'outside grammar'):
            grammar.compile((decoder, tables), 'test')

    def test_f2_equal_printed_terms_have_canonical_order(self):
        guard = ['const', True]
        before = ['if', guard, ['const', 0], ['const', 1]]
        after = ['if', guard, ['const', 1], ['const', 0]]
        g = dict(
            leaves=[
                dict(text='a', expression=['const', 0]),
                dict(text='b', expression=['const', 1]),
                dict(text='(if g a b)', expression=after),
            ],
            guards=[dict(text='g', expression=guard)],
            size_bound=dict(nodes=4),
            rules=[],
        )
        pair = [expr for text, expr in literal.pieces(g, 7).values() if text == '(if g a b)']
        self.assertEqual(pair, [before, after])

    def test_n2_concrete_budget_belongs_to_list(self):
        manifest = self.f.write(
            'list.json',
            dict(
                schema='zal/shift-candidates/1',
                candidates=[dict(id='entry', path=str(SHIFTS / 'identity.json'), budget_work=1)],
            ),
        )
        result = native.candidates(manifest, budget_work=1, witness_mode='first')
        self.assertEqual(result['status'], 'Unknown')
        self.assertEqual(result['evidence_card']['evidence']['coverage']['work'], 1)
        self.assertEqual(result['candidates'][0]['result']['evidence_card']['evidence']['coverage']['budget_work'], 1)
        # The public list API has no preparation, charge, report or twin handles.
        for key in ('_work', '_report', '_verified', '_twin'):
            with self.assertRaises(TypeError):
                native.candidates(manifest, budget_work=1, **{key: object()})

    def test_n3_refutation_at_replay_only_binding(self):
        path = self.request(
            [('one', ['if', ['eq', ['param', 'C'], ['const', 4]], ['const', 0], ['var', 'z']])], replay=[4]
        )
        out = self.root / 'out'
        out.mkdir()
        v = kernel.prepare_search(path)
        r = v.exhaust(out)
        packet = v.publish(out)
        self.assertEqual(r['status'], 'Refuted')
        self.assertEqual(packet['refutation']['bindings'], {'C': 4})
        self.assertIn('1, 2, 4', packet['scope'])
        proof = packet['refutation']
        self.assertEqual(
            proof['concrete_sha256'], sha(Path(proof['evidence']).with_name('card.json').read_bytes())
        )

    def test_f3_work_prediction_is_a_separate_diagnostic(self):
        path = self.request([('good', ['var', 'z'])])
        out = self.root / 'out'
        packet = fixed.search_path(path, out=out)
        row = packet['replays'][0]
        binding = next(iter(row['bindings']))
        expected = {binding: row['bindings'][binding]['work'] + 1}
        self.assertEqual(fixed.prediction_disagreements(row, expected), [binding])
        self.assertEqual(row['status'], 'Found')

    def test_registered_sources_are_opened_once_for_the_entire_kernel_call(self):
        from collections import Counter

        path = self.request([('good', ['var', 'z'])])
        request = read_json(path)
        base_path = path.parent / request['base']['path']
        source_path = Path(read_json(base_path)['source']['path'])
        tracked = {
            Path(v).resolve()
            for v in [path, base_path, source_path, *[path.parent / v for v in request['values'].values()]]
        }
        opens = Counter()
        original = Path.open

        def count_open(file, *args, **kwargs):
            if file.resolve() in tracked:
                opens[file.resolve()] += 1
            return original(file, *args, **kwargs)

        out = self.root / 'out'
        out.mkdir()
        with patch.object(Path, 'open', count_open):
            v = kernel.prepare_search(path)
            v.candidate(out, ['t000'])
            self.assertEqual(v.publish(out)['status'], 'Found')
        self.assertEqual(opens, {p: 1 for p in tracked})

    def test_kernel_refuses_undeclared_hole_or_unknown_rule(self):
        for kind in ('case', 'rule', 'size', 'interface'):
            path = self.request([('good', ['var', 'z'])])
            r = read_json(path)
            if kind == 'case':
                r['decoder']['cases'].append('missing')
            if kind == 'rule':
                r['grammar']['rules'] = ['mystery']
            if kind == 'size':
                r['grammar']['size_bound']['nodes'] = True
            if kind == 'interface':
                r['decoder']['interface'] = 'native callback'
            self.f.write(path.name, r)
            reason = {'case': 'skeleton needs exactly one hole', 'rule': 'rule', 'size': 'size bound',
                      'interface': 'unsupported decoder interface'}[kind]
            with self.subTest(kind=kind), self.assertRaisesRegex(ValueError, reason):
                kernel.prepare_search(path)

    def test_value_manifest_pin_survives_until_publication(self):
        card = self.f.write('member.json', value_card())
        manifest = self.f.write(
            'value-list.json',
            dict(
                schema='zal/value-candidates/1',
                candidates=[dict(id='value', path=card.name, sha256=sha(card.read_bytes()), budget_work=1000)],
            ),
        )
        from shift_value_cost import evaluate

        def after(*args, **kwargs):
            result = evaluate(*args, **kwargs)
            self.f.write(manifest.name, {'changed': True})
            return result

        with patch('shift_value_cost.evaluate', after), self.assertRaisesRegex(ValueError, 'changed'):
            value.candidates(manifest, budget_work=1000)

    def test_ordinary_mixed_replays_keep_both_selected_outcomes(self):
        # The C2-only shift admits two different decoder functions at J.
        # One faults at the replay-only value while the other remains total.
        def leaf(n):
            return ['if', ['eq', ['param', 'C'], ['const', 5]], ['const', 999 if n == 2 else 1], ['const', n]]

        path = self.request([('a', leaf(1)), ('b', leaf(2))], development=2, held=3, replay=[5])
        base = read_json(self.root / 'base.json')
        base['strength'] = 'sound-for-no'
        base_raw = self.f.write('base.json', base)
        r = read_json(path)
        r['base']['sha256'] = sha(base_raw.read_bytes())
        # Returning the source counter answer on J keeps C2 and nonvacuity true.
        r['decoder']['skeleton'] = [
            'record',
            {
                'class': ['const', 'Accept'],
                'state': ['const', 'ready'],
                'reason': ['const', None],
                'variables': ['record', {'count': ['hole', 'all']}],
            },
        ]
        path = self.f.write(path.name, r)
        out = self.root / 'mixed'
        packet = fixed.search_path(path, out=out)
        # Compare each proposal with a native family check. Serving the same
        # output at J does not imply the same answer on the replay-only binding.
        for i, row in enumerate(packet['replays']):
            records = [read_json(Path(v['evidence']))['result']['answer'] for v in row['receipts']]
            self.assertEqual(row['status'], kernel.design(records))
        self.assertEqual([row['status'] for row in packet['replays']], ['Found', 'Refuted'])
        self.assertEqual(packet['status'], 'Found')

    def test_reporting_meter_and_native_options_are_owned(self):
        path = SHIFTS / 'T1.json'
        manifest = self.f.write(
            'reasons.json',
            dict(
                schema='zal/shift-candidates/1', candidates=[dict(id='entry', path=str(path), budget_work=34)]
            ),
        )
        packet = native.candidates(manifest, budget_work=34, witness_mode='reasons')
        child = packet['candidates'][0]['result']
        detail = child['evidence_card']['evidence']
        self.assertFalse(detail['reason_report']['completed'])
        self.assertLessEqual(detail['coverage']['witness_work'], 34)
        detail['coverage']['witness_work'] = 62
        with self.assertRaisesRegex(ValueError, 'reporting'):
            kernel.bind(child, child['candidate_sha256'], budget_work=34, witness_mode='reasons')

    def test_nonmember_cannot_supply_an_iterator_or_output_metadata(self):
        req = self.request([('good', ['var', 'z'])])
        verifier = kernel.prepare_search(req)
        for wrong in ({'t000': True}, iter(['t000']), {'pieces': ['t000'], 'status': 'Found'}):
            with self.assertRaisesRegex(ValueError, 'candidate'):
                verifier.candidate(self.root / 'invalid', wrong)
        self.assertEqual(verifier.ledger.instances, 0)
        self.assertFalse((self.root / 'invalid').exists())

    def test_edit_to_published_probe_is_detected_before_search_publication(self):
        req = self.request([('good', ['var', 'z'])])
        out = self.root / 'edited-probe'
        original = kernel.SearchVerifier.publish

        def edit(verifier, destination):
            first = next((out / 'runs').glob('*/result.json'))
            first.write_bytes(b'{}')
            return original(verifier, destination)

        with (
            patch.object(kernel.SearchVerifier, 'publish', edit),
            self.assertRaisesRegex(ValueError, 'changed'),
        ):
            fixed.search_path(req, out=out)
        self.assertFalse((out / 'result.json').exists())

    def test_publication_decides_enumeration_from_its_own_candidates(self):
        path = self.request([('bad', ['const', 0])])
        out = self.root / 'search'
        verifier = kernel.prepare_search(path)
        reply = verifier.candidate(out, ['t000'])
        reply['status'] = 'Found'
        published = verifier.publish(out)
        self.assertEqual(published['status'], 'Refuted')
        self.assertEqual(published['enumeration']['designs_checked'], 1)
        self.assertEqual(published['replays'][0]['status'], 'Refuted')

    def test_misidentified_probe_is_reported_beside_the_verified_answer(self):
        def wrong(path, *, observed, **options):
            observed['family']['sha256'] = '0' * 64
            return observed
        path = self.request([('good', ['var', 'z'])])
        out = self.root / 'search'
        try:
            packet = fixed.search_path(path, out=out, _judge=wrong)
        except ValueError as error:
            self.fail('a diagnostic prevented independently registered replay: ' + str(error))
        self.assertEqual(packet['status'], 'Found')
        issues = read_json(out / 'proposal.json').get('probe_disagreements', [])
        self.assertTrue(any('another family' in f['reason'] for f in issues))
        self.assertNotIn('probe_disagreements', packet)

    def test_failed_observation_preserves_native_probe_and_selection(self):
        path = self.request([('identity', ['var', 'z'])])
        def refused(*args, **kwargs):
            raise ValueError('probe diagnostic could not classify the case')
        out = self.root / 'diagnostic-exception'
        try:
            result = fixed.search_path(path, out=out, _judge=refused)
        except ValueError as error:
            self.fail('observation prevented a native selection: ' + str(error))
        self.assertEqual(result['status'], 'Found')
        self.assertEqual(result['replays'][0]['status'], 'Found')
        issues = read_json(out / 'proposal.json').get('probe_disagreements', [])
        self.assertTrue(any('could not classify the case' in row['reason'] for row in issues))

    def test_native_publication_uses_the_requested_destination(self):
        folder = HERE / 'examples/shift-families'
        opts = dict(development=folder / 'development.json', held_out=folder / 'held-out.json',
                    budget_work=391, machine_row_allowance=7, witness_mode='first')
        fixed_request = self.request([('good', ['var', 'z'])])
        joint_request = self.f.write('joint.json', self.f.joint_request())
        for cmd, card, options, label in [
            (family.check_path, folder / 'identity.json', opts, 'family'),
            (family.candidates, folder / 'candidates.json', opts, 'list'),
            (fixed.search_path, fixed_request, {}, 'fixed'),
            (joint.search_path, joint_request, {}, 'joint'),
        ]:
            out = self.root / label
            def redirect(path):
                return Path(path).with_name('displaced-' + Path(path).name)
            with self.subTest(route=label), patch.object(family, 'new_destination', redirect):
                try:
                    result = cmd(card, out=out, **options)
                except (OSError, ValueError, KeyError) as error:
                    self.fail('native verdict was displaced from the requested output: ' + str(error))
                self.assertTrue((out / 'result.json').is_file(), 'no native verdict in the requested output')
                self.assertEqual(read_json(out / 'result.json'), result)

    def test_oversized_diagnostics_do_not_suppress_checked_replay(self):
        from unittest.mock import patch
        import shift_family_card as cards
        original = cards.exchange_text
        def limited(packet):
            if type(packet) is dict and packet.get('schema') == 'zal/shift-search-diagnostics/1' and 'evaluation' in packet:
                raise ValueError('serialized data budget exceeded')
            return original(packet)
        path = self.request([('good', ['var', 'z'])])
        out = self.root / 'large-report'
        with patch.object(cards, 'exchange_text', limited):
            try:
                result = fixed.search_path(path, out=out)
            except ValueError as e:
                self.fail('diagnostic framing prevented a checked result: ' + str(e))
        self.assertEqual(result['status'], 'Found')
        self.assertIn('serialized data budget exceeded', read_json(out / 'proposal.json')['reason'])

    def test_search_uses_the_registered_grammar_under_a_faulty_proposer(self):
        real_admit = fixed.admit
        for i, terms in enumerate(([('bad', ['const', 0]), ('good', ['var', 'z'])], [('bad', ['const', 0])])):
            path = self.request(terms)
            def wrong_admission(request, read):
                proposal = real_admit(request, read)
                pieces = proposal['pieces'][None]
                if i == 0:
                    del pieces[1:]
                else:
                    pieces[0]['expression'] = ['var', 'z']
                return proposal
            out = self.root / ('displaced-' + str(i))
            with self.subTest(terms=terms), patch.object(fixed, 'admit', wrong_admission):
                result = fixed.search_path(path, out=out)
                self.assertEqual(result['status'], ('Found', 'Refuted')[i])
                self.assertEqual(result['enumeration']['designs'], len(terms))
                if i:
                    proof = result['refutation']
                    self.assertEqual(proof['witness']['obligation'], 'decoder')
                    self.assertIn(proof['witness'], read_json(Path(proof['evidence']))['evidence']['witnesses'])
                else:
                    self.assertEqual(result['replays'][0]['decoder'], ['t001'])

    def test_full_routes_open_each_registered_file_once(self):
        from collections import Counter
        fixed_path = self.request([('good', ['var', 'z'])])
        joint_path = self.f.write('joint.json', self.f.joint_request())
        for route, request in [('fixed', fixed_path), ('joint', joint_path)]:
            document = read_json(request)
            base = (request.parent / document['base']['path']).resolve()
            endpoints = read_json(base)
            registered = {request.resolve(), base, *[(base.parent / endpoints[k]['path']).resolve()
                                                     for k in ('source', 'target')],
                          *[(request.parent / v).resolve() for v in document['values'].values()]}
            for action in ('plan', 'search'):
                opened = Counter()
                original = Path.open
                def count(path, *args, **kwargs):
                    if path.resolve() in registered:
                        opened[path.resolve()] += 1
                    return original(path, *args, **kwargs)
                with self.subTest(route=route, action=action), patch.object(Path, 'open', count):
                    if action == 'plan':
                        result = fixed.plan_path(request)
                        self.assertEqual(result['status'], 'planned')
                    else:
                        result = fixed.search_path(request, out=self.root/(route+'-full'))
                        self.assertEqual(result['status'], 'Found')
                    self.assertEqual(dict(opened), dict.fromkeys(registered, 1))

    def test_family_case_file_is_pinned_until_publication(self):
        import io
        import json
        from contextlib import redirect_stdout, redirect_stderr
        from test_shift_search_round2 import ONE
        cases = self.f.write('cases.json', ONE)
        fixtures_dir = HERE / 'examples/shift-families'
        original = native._interpret_card
        def change(*args, **kwargs):
            result = original(*args, **kwargs)
            cases.write_text(cases.read_text() + '\n')
            return result
        for listed, file in [(False, 'identity.json'), (True, 'candidates.json')]:
            out = self.root / ('family-' + str(listed))
            errors = io.StringIO()
            args = ['check', *(['--candidates'] if listed else []), str(fixtures_dir / file),
                    '--development', str(fixtures_dir/'development.json'), '--held-out', str(fixtures_dir/'held-out.json'),
                    '--budget-work', '391', '--machine-row-allowance', '7', '--witness-mode', 'cases',
                    '--cases', str(cases), '--out', str(out)]
            with self.subTest(listed=listed), patch.object(native, '_interpret_card', change), redirect_stdout(io.StringIO()), redirect_stderr(errors):
                code = family.main(args)
                self.assertEqual(code, 2)
                self.assertIn('changed', json.loads(errors.getvalue())['reason'])
                self.assertFalse((out/'result.json').exists())
