"""Outcome regressions for the round-seven verifier review."""

from copy import deepcopy
from pathlib import Path
import unittest
from unittest.mock import patch

from finite_evidence import read_json, sha
import shift_check as native
import shift_family as family
import shift_search as fixed
import shift_value as value
import shift_verdict as kernel
import test_shift_registered as registered
from test_shift_adoption import SHIFTS
from test_shift_value import value_card


class RoundEightTests(unittest.TestCase):
    def setUp(self):
        self.fixture = registered.RegisteredTests()
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        self.root = self.fixture.root

    def manifest(self, schema, members):
        return self.fixture.f.write('manifest.json', {
            'schema': schema,
            'candidates': [dict(id=f'member-{i}', path=str(path), budget_work=budget)
                           for i, (path, budget) in enumerate(members)],
        })

    def family_arguments(self, out):
        return dict(development=self.root / 'development.json',
                    held_out=self.root / 'held_out.json',
                    out=out, budget_work=391, machine_row_allowance=10)

    def fixed_family(self, expression, stem):
        path = self.fixture.request([('choice', expression)])
        directory = self.root / stem
        kernel.prepare_search(path).candidate(directory, ['t000'])
        return directory / 'replay-cards/0.json'

    def corrupt_native_call(self, index, corrupt):
        original = native._interpret_card
        calls = 0

        def interpret(document, **options):
            nonlocal calls
            calls += 1
            if calls == index:
                return corrupt(original, document, options)
            return original(document, **options)

        return patch.object(native, '_interpret_card', interpret)

    @staticmethod
    def bad_work(original, document, options):
        result = original(document, **options)
        result['evidence_card']['evidence']['coverage']['work'] = options['budget_work'] + 1
        return result

    @staticmethod
    def bad_identity(original, document, options):
        with patch.object(native, 'identity',
                          side_effect=ValueError('shift checker source changed; restart before checking')):
            return original(document, **options)

    def test_family_does_not_absorb_bind_refusal(self):
        path = self.fixed_family(['const', 0], 'seed')
        out = self.root / 'family'

        def incomplete(original, document, options):
            result = original(document, **options)
            result['status'] = result['evidence_card']['result']['answer'] = 'Found'
            result['evidence_card']['evidence']['coverage']['completed'] = False
            return result

        with self.corrupt_native_call(1, incomplete):
            with self.assertRaisesRegex(ValueError, 'positive certificate has incomplete coverage'):
                family.check_path(path, **self.family_arguments(out))
        self.assertFalse((out / 'result.json').exists())

    def test_family_does_not_absorb_identity_refusal(self):
        path = self.fixed_family(['const', 0], 'seed')
        out = self.root / 'family'
        with self.corrupt_native_call(1, self.bad_identity):
            with self.assertRaisesRegex(ValueError, 'shift checker source changed'):
                family.check_path(path, **self.family_arguments(out))
        self.assertFalse((out / 'result.json').exists())

    def test_exhaust_does_not_absorb_bind_refusal(self):
        verifier = kernel.prepare_search(self.fixture.request([('bad', ['const', 0])]))
        out = self.root / 'exhaust'
        with self.corrupt_native_call(1, self.bad_work):
            with self.assertRaisesRegex(ValueError, 'native verification work allowance mismatch'):
                verifier.publish(out)
        self.assertFalse((out / 'result.json').exists())
        # The failed invocation cannot be retried into a verdict from partial enumeration.
        with self.assertRaises((ValueError, OSError)):
            verifier.publish(out)
        self.assertFalse((out / 'result.json').exists())

    def test_concrete_list_does_not_absorb_bind_refusal(self):
        path = self.manifest('zal/shift-candidates/1', [(SHIFTS / 'T1.json', 100)])
        out = self.root / 'list'
        with self.corrupt_native_call(1, self.bad_work):
            with self.assertRaisesRegex(ValueError, 'native verification work allowance mismatch'):
                native.candidates(path, budget_work=100, witness_mode='first', out=out)
        self.assertFalse((out / 'result.json').exists())

    def test_concrete_list_does_not_absorb_identity_refusal_after_found(self):
        path = self.manifest('zal/shift-candidates/1', [
            (SHIFTS / 'identity.json', 100), (SHIFTS / 'T1.json', 100),
        ])
        out = self.root / 'list'
        with self.corrupt_native_call(2, self.bad_identity):
            with self.assertRaisesRegex(ValueError, 'shift checker source changed'):
                native.candidates(path, budget_work=200, witness_mode='first', out=out)
        self.assertFalse((out / 'result.json').exists())

    def test_report_refusal_on_family_and_list(self):
        good = self.fixed_family(['var', 'z'], 'seed')
        document = read_json(good)
        document.pop('decoder')
        document.update(strength='sound-for-no', required=['C2'])
        bad = self.fixture.f.write('decoderless.json', document)
        manifest = self.fixture.f.write('manifest.json', {
            'schema': 'zal/shift-family-candidates/1',
            'candidates': [dict(id=k, path=str(p), sha256=sha(p.read_bytes()))
                           for k, p in [('good', good), ('decoderless', bad)]],
        })
        for i, args in enumerate([(bad,), ('--candidates', manifest)]):
            out = self.root / f'report-{i}'
            with self.subTest(args=args):
                process = self.fixture.f.cli(
                    'shift_family.py', 'check', *args,
                    '--development', self.root / 'development.json',
                    '--held-out', self.root / 'held_out.json',
                    '--budget-work', 391, '--machine-row-allowance', 10,
                    '--witness-mode', 'fibres', '--out', out,
                )
                self.fixture.f.refused(process, 'fibres witness-mode requires a decoder')
                self.assertFalse((out / 'result.json').exists())
        out = self.root / 'concrete-report'
        control = self.fixture.f.cli(
            'run.py', 'shift-check', self.root / 'report-0/development/0/card.json',
            '--budget-work', 391, '--witness-mode', 'fibres', '--out', out,
        )
        self.fixture.f.refused(control, 'fibres witness-mode requires a decoder')
        self.assertFalse((out / 'result.json').exists())

    def test_concrete_list_report_refusal_after_found(self):
        original = SHIFTS / 'identity.json'
        document = read_json(original)
        for side in ('source', 'target'):
            document[side]['path'] = str(SHIFTS / document[side]['path'])
        document.pop('decoder')
        document.update(strength='sound-for-no', required=['C2'])
        bad = self.fixture.f.write('decoderless.json', document)
        path = self.manifest('zal/shift-candidates/1', [(original, 100), (bad, 100)])
        out = self.root / 'list'
        with self.assertRaisesRegex(ValueError, 'fibres witness-mode requires a decoder'):
            native.candidates(path, budget_work=200, witness_mode='fibres', out=out)
        self.assertFalse((out / 'result.json').exists())

    def test_g1_executed_source_identity(self):
        card = SHIFTS / 'identity.json'
        path = self.manifest('zal/shift-candidates/1', [(card, 100), (card, 100)])
        out = self.root / 'list'

        def displaced(original, document, options):
            result = original(document, **options)
            problem = result['evidence_card']['problem']
            problem['version_sha256'] = '0' * len(problem['version_sha256'])
            return result

        with self.corrupt_native_call(2, displaced):
            with self.assertRaisesRegex(ValueError, 'executed members must name the same source problem'):
                native.candidates(path, budget_work=200, out=out)
        self.assertFalse((out / 'result.json').exists())

    def test_g2_receipt_work_must_equal_meter(self):
        out = self.root / 'concrete'

        def miscount(original, document, options):
            result = original(document, **options)
            result['evidence_card']['evidence']['coverage']['work'] -= 1
            return result

        with self.corrupt_native_call(1, miscount):
            with self.assertRaisesRegex(ValueError, 'native receipt differs from measured work'):
                kernel.concrete_path(SHIFTS / 'identity.json', dict(budget_work=100), out)
        self.assertFalse((out / 'result.json').exists())

    def test_g3_partial_witnesses_leave_grammar_unknown(self):
        # Deliberately spend extra term visits on the passing decoder.
        padded = ['var', 'z']
        for i in range(10):
            padded = ['let', f'padding{i}', ['const', 0], padded]
        request = self.fixture.request([('bad', ['const', 0]), ('good', padded)])
        adequate = kernel.prepare_search(request).publish(self.root / 'adequate')
        self.assertEqual(adequate['status'], 'Found')
        self.assertEqual(adequate['replays'][0]['card'],
                         str(self.root / 'adequate/enumeration/1/family.json'))
        self.assertFalse((self.root / 'adequate/enumeration/1/result.json').exists())
        document = read_json(request)
        document['replay_budget_work']['value'] = 25  # enough for the first concrete failure
        self.fixture.f.write(request.name, document)
        out = self.root / 'tight'
        result = kernel.prepare_search(request).publish(out)
        self.assertEqual(result['status'], 'Unknown')
        self.assertEqual(result['reason'], 'literal-design-unresolved')
        self.assertEqual(result['enumeration']['designs_checked'], 2)
        self.assertEqual([w['design'] for w in result['enumeration']['witnesses']], [0])
        self.assertIsNone(result['refutation'])
        self.assertEqual(read_json(out / 'result.json')['status'], 'Unknown')

    def test_g4_value_comparison_rejects_distinct_sources(self):
        original = SHIFTS / 'identity.json'
        other = read_json(original)
        ref = other['source']
        source = self.root / 'source.json'
        source.write_bytes((SHIFTS / ref['path']).read_bytes() + b'\n')
        ref.update(path=str(source), sha256=sha(source.read_bytes()))
        other['target']['path'] = str(SHIFTS / other['target']['path'])
        shift = self.fixture.f.write('other-shift.json', other)
        first = value_card()
        second = dict(first, shift=dict(path=str(shift), sha256=sha(shift.read_bytes())))
        a = self.fixture.f.write('a.json', first)
        b = self.fixture.f.write('b.json', second)
        self.assertEqual(value.check_path(b, budget_work=1000)['status'], 'Found')
        path = self.manifest('zal/value-candidates/1', [(a, 1000), (b, 1000)])
        out = self.root / 'value'
        with self.assertRaisesRegex(ValueError, 'value comparison requires the same source problem version'):
            value.candidates(path, budget_work=1000, out=out)
        self.assertFalse((out / 'result.json').exists())

    def test_g5_value_comparison_rejects_incompatible_costs(self):
        first = value_card()
        a = self.fixture.f.write('a.json', first)
        for i, (key, k, changed) in enumerate([
            ('metric', 'aggregate', 'worst-case'),
            ('workload', 'weights', [dict(input=i, weight=dict(numerator=i + 1, denominator=3)) for i in range(2)]),
            ('amortisation', 'queries', 3),
        ]):
            with self.subTest(key=key):
                second = deepcopy(first)
                second[key][k] = changed
                b = self.fixture.f.write('b.json', second)
                self.assertEqual(value.check_path(b, budget_work=1000)['status'], 'Found')
                path = self.manifest('zal/value-candidates/1', [(a, 1000), (b, 1000)])
                out = self.root / f'value-{i}'
                with self.assertRaisesRegex(ValueError, 'cost comparison requires the same metric'):
                    value.candidates(path, budget_work=1000, out=out)
                self.assertFalse((out / 'result.json').exists())

    def test_probe_change_during_exhaust_refuses_publication(self):
        request = self.fixture.request([('bad', ['const', 0])])
        out = self.root / 'search'
        original = kernel.SearchVerifier.exhaust

        def tamper(verifier, directory):
            result = original(verifier, directory)
            (Path(directory) / 'runs/0/result.json').write_bytes(b'{}\n')
            return result

        with patch.object(kernel.SearchVerifier, 'exhaust', tamper):
            with self.assertRaisesRegex(ValueError, r'registered .*changed: .*/runs/0/result.json'):
                fixed.search_path(request, out=out)
        self.assertFalse((out / 'result.json').exists())

    def test_value_refutation_has_each_native_witness_once(self):
        result = value.check(value_card('T1'), budget_work=1000)
        self.assertEqual(result['status'], 'Refuted')
        self.assertTrue(result['failures'])
        self.assertEqual(result['evidence_card']['evidence']['witnesses'], result['failures'])

    def test_unknown_value_after_completed_shift_has_incomplete_evidence(self):
        shift = native.check_path(SHIFTS / 'identity.json', budget_work=1000, witness_mode='first')
        work = shift['evidence_card']['evidence']['coverage']['work']
        result = value.check(value_card(), budget_work=work)
        self.assertEqual((result['shift_status'], result['status']), ('Found', 'Unknown'))
        self.assertFalse(result['evidence_card']['evidence']['coverage']['completed'])

    def test_unknown_value_list_has_incomplete_evidence(self):
        bad = self.fixture.f.write('refuted.json', value_card('T1'))
        later = self.fixture.f.write('unknown.json', value_card())
        path = self.manifest('zal/value-candidates/1', [(bad, 1000), (later, 1)])
        out = self.root / 'value'
        result = value.candidates(path, budget_work=1000, out=out)
        evidence = result['evidence_card']
        self.assertEqual([r['result']['status'] for r in result['candidates']], ['Refuted', 'Unknown'])
        self.assertEqual(result['status'], 'Unknown')
        self.assertEqual(evidence['result']['answer'], 'Unknown')
        self.assertFalse(evidence['evidence']['coverage']['completed'])
        self.assertEqual(evidence['evidence']['witnesses'], [])
        self.assertTrue(result['candidates'][0]['result']['evidence_card']['evidence']['witnesses'])
        self.assertEqual(read_json(out / 'evidence.json'), evidence)

    def test_python_destinations_match_cli(self):
        card = SHIFTS / 'identity.json'
        value_path = self.fixture.f.write('value.json', value_card())
        manifest = self.manifest('zal/value-candidates/1', [(value_path, 1000)])
        for label, call in [
            ('concrete', lambda out: kernel.concrete_path(card, dict(budget_work=100), out)),
            ('value', lambda out: kernel.value_path(value_path, budget_work=1000, out=out)),
            ('value-list', lambda out: kernel.value_candidates(manifest, budget_work=1000, out=out)),
        ]:
            for linked in (False, True):
                with self.subTest(route=label, symlink=linked):
                    target = self.root / f'{label}-{linked}'
                    target.mkdir()
                    out = self.root / f'{label}-link' if linked else target
                    if linked:
                        out.symlink_to(target, target_is_directory=True)
                    with self.assertRaisesRegex(ValueError, 'symbolic link' if linked else 'must be new'):
                        call(out)
                    self.assertEqual(list(target.iterdir()), [])
            with self.subTest(route=label, symlink='parent'):
                # A new leaf under a linked parent would write through the link.
                target = self.root / f'{label}-parent-target'
                target.mkdir()
                parent = self.root / f'{label}-parent-link'
                parent.symlink_to(target, target_is_directory=True)
                with self.assertRaisesRegex(ValueError, 'symbolic link'):
                    call(parent / 'new')
                self.assertEqual(list(target.iterdir()), [])

    def test_search_rejects_invalid_fixed_registration(self):
        path = self.fixture.request([('good', ['var', 'z'])])
        request = read_json(path)
        for edit, reason in [
            (dict(id='x' * 127), 'generated family identity'),
            (dict(dead_case_stop=dict(enabled='yes', reason='test')), 'dead_case_stop.enabled'),
        ]:
            with self.subTest(edit=edit):
                p = self.fixture.f.write(path.name, dict(request, **edit))
                for plan in (fixed.plan_path, kernel.prepare_search):
                    with self.assertRaisesRegex(ValueError, reason):
                        plan(p)
