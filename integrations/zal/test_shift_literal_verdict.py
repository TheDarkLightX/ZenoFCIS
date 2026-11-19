"""Round-six controls using literal grammar members and whole-card receipts as oracles."""

from copy import deepcopy
import json
import os
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

import shift_check as native
import shift_family as family
import shift_joint as joint
import shift_search as fixed
import shift_value
import shift_verdict as kernel
import test_shift_adoption as fixtures
from finite_evidence import read_json
from zal_notation.core import canonical


class LiteralVerdictTests(unittest.TestCase):
    def setUp(self):
        self.f = fixtures.AdoptionTests()
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)
        self.out = self.f.root
        self.card = fixtures.SHIFTS / 'T1.json'
        self.base = self.card.parent
        self.options = dict(budget_work=100, witness_mode='first')

    def only_safe(self, run, forbidden):
        try:
            result = run()
        except ValueError:
            return
        self.assertNotEqual(result['status'], forbidden)

    def test_01_no_exclusion_certificate(self):
        path = self.f.counter(strength='sound-for-no')
        request = read_json(path)
        request['decoder'].update(
            cases=['all'],
            skeleton=[
                'record',
                {
                    'class': ['const', 'Accept'],
                    'reason': ['const', None],
                    'state': ['const', 'ready'],
                    'variables': ['record', {'count': ['hole', 'all']}],
                },
            ],
        )
        request['grammar']['leaves'] = [dict(text=str(i), expression=['const', i]) for i in (0, 1)]
        request['card_allowance'] = dict(value=2, reason='One probe for each constant.')
        for role, c in [('development', 1), ('held_out', 2)]:
            file = self.out / request['values'][role]
            self.f.write(file.name, dict(read_json(file), values=[{'C': c}]))
        path = self.f.write(path.name, request)
        # Construct the two literal programs without using either grammar compiler.
        base = read_json(self.out / request['base']['path'])
        outcomes = []
        for i in (0, 1):
            expression = deepcopy(request['decoder']['skeleton'])
            expression[1]['variables'][1]['count'] = ['const', i]
            literal = dict(
                base,
                decoder=dict(interface=request['decoder']['interface'], program=fixtures.expression(expression)),
            )
            card = self.f.write('constant-' + str(i) + '.json', literal)
            result = family.check_path(
                card,
                development=self.out / 'development.json',
                held_out=self.out / 'held_out.json',
                budget_work=391,
                machine_row_allowance=5,
                out=self.out / ('literal' + str(i)),
                witness_mode='first',
            )
            outcomes.append(result['status'])
        self.assertCountEqual(outcomes, ['Found', 'Refuted'])
        winner = outcomes.index('Found')
        stock = fixed.search_path(path, out=self.out / 'stock')
        self.assertEqual(stock['status'], 'Found')
        selected = read_json(Path(stock['replays'][0]['card']))
        self.assertEqual(
            selected['decoder'], read_json(self.out / ('constant-' + str(winner) + '.json'))['decoder']
        )
        # Request the old outside-field attribution on this C2-only family.
        original = fixed.factor_verdict

        def count_optional(case, field, instances, **options):
            changed = deepcopy(instances)
            for row in changed:
                row['obligations']['required'].append('C1')
            return original(case, field, changed, **options)

        with patch.object(fixed, 'factor_verdict', count_optional):
            self.assertEqual(fixed.search_path(path, out=self.out / 'misattributed')['status'], 'Unknown')
        result = kernel.enumerate_grammar(fixed.admit(path), self.out / 'c2', kernel.Replay())
        self.assertEqual(result['designs'], 2)
        self.assertEqual(result['status'], 'Unknown')
        self.assertEqual(result['reason'], 'literal-design-found')
        self.assertEqual(result['designs_checked'], winner + 1)

    def test_01_two_axis_literal_winner(self):
        path = fixtures.HERE / 'examples/shift-joint/grid/request.json'
        req = read_json(path)
        req['base']['path'] = str(path.parent / req['base']['path'])
        req['values'] = {k: str(path.parent / v) for k, v in req['values'].items()}
        # The registered Grid has eight winners among 216 tables and decoders.
        req['enumeration_allowance'] = {'value': 216, 'reason': 'Two decoders times four by 27 tables.'}
        self.assertTrue(hasattr(kernel, 'enumerate_grammar'), 'missing independent enumerator')
        a = joint.admit(self.f.write('grid.json', req))
        verdict = kernel.enumerate_grammar(a, self.out / 'grid', kernel.Replay())
        self.assertEqual(verdict['status'], 'Unknown')
        self.assertEqual(verdict['reason'], 'literal-design-found')
        self.assertEqual(verdict['designs'], 216)
        # Same input above a reasoned enumeration bound must perform zero native calls.
        del req['enumeration_allowance']
        ledger = kernel.Replay()
        bounded = kernel.enumerate_grammar(
            joint.admit(self.f.write('bounded.json', req)), self.out / 'bound', ledger
        )
        self.assertEqual(
            (bounded['status'], bounded['reason'], ledger.instances),
            ('Unknown', 'kernel-enumeration-allowance-exceeded', 0),
        )

    def test_01_enumeration_requires_registered_reason(self):
        path = fixtures.HERE / 'examples/shift-joint/grid/request.json'
        req = read_json(path)
        req['base']['path'] = str(path.parent / req['base']['path'])
        req['values'] = {k: str(path.parent / v) for k, v in req['values'].items()}
        native_admit = fixed.named_value

        def misadmit(value, label):
            return value['value'] if label == 'enumeration allowance' else native_admit(value, label)

        registrations = ({'value': 216, 'reason': '   '}, {'value': 216, 'reason': 'Grid', 'extra': True})
        for i, registration in enumerate(registrations):
            with self.subTest(registration=registration):
                request = self.f.write('grid-unreasoned.json', dict(req, enumeration_allowance=registration))
                with patch.object(fixed, 'named_value', misadmit):
                    _, verifier = kernel.prepare_search(joint.admit, request)
                try:
                    status, cost, reason = verifier.decide(self.out / ('unreasoned' + str(i)), [], enumerate_all=True)
                except ValueError as error:
                    self.assertIn('enumeration allowance', str(error))
                else:
                    self.assertEqual((status, cost['instances']), ('Unknown', 0), reason)
                self.assertEqual(verifier.ledger.instances, 0)

    def test_02_concrete_endpoints(self):
        manifest = self.f.write(
            'entry.json',
            {
                'schema': 'zal/shift-candidates/1',
                'candidates': [{'id': 'entry', 'path': str(self.card), 'budget_work': 100}],
            },
        )
        self.assertEqual(native.candidates(manifest, **self.options)['status'], 'Refuted')
        fn = kernel.ConcreteList.run

        def other(s, member, document, base, options, **kw):
            kw['_verified'] = native.verify_endpoints(read_json(self.base / 'identity.json'), self.base)
            return fn(s, member, document, base, options, **kw)

        with patch.object(kernel.ConcreteList, 'run', other):
            self.only_safe(lambda: native.candidates(manifest, **self.options), 'Found')

    def test_03_common_compiler(self):
        req, base = self.f.complementary_stay(passing=False)
        good, _ = self.f.complementary_stay(passing=True)
        old = req['decoder']['menus']['b'][1]['expression']
        new = good['decoder']['menus']['b'][1]['expression']
        original = joint.card_document

        def change(term):
            if term == old:
                return deepcopy(new)
            if isinstance(term, dict):
                return {k: change(v) for k, v in term.items()}
            return [change(v) for v in term] if isinstance(term, list) else term

        def compiled(*args):
            card = original(*args)
            p = card['decoder']['program']
            p['expression'] = change(p['expression'])
            return card

        path = next(p for route, _, _, p in self.f.stay_routes(req, base) if route == 'whole-decoder')
        with patch.object(joint, 'card_document', compiled):
            self.only_safe(lambda: joint.search_path(path, out=self.out / 'lowering'), 'Found')

    def test_03_literal_cartesian_coverage(self):
        req, base = self.f.complementary_stay(passing=False)

        def programs(card):
            return canonical([card['encoder'], card['decoder']])

        expected = {programs(read_json(path)) for _, path in self.f.stay_whole_cards(req, base)}
        self.assertEqual(len(expected), 16)
        for route, _, _, path in self.f.stay_routes(req, base):
            if route == 'branches':
                continue
            admitted = (fixed if route == 'fixed' else joint).admit(path)
            grammar = kernel.Grammar(admitted)
            literal = [programs(grammar.compile(choice, 'e')[0]) for choice in grammar.selections()]
            if route == 'fixed':
                encoder = read_json(admitted['base_path'])['encoder']
                wanted = {canonical([encoder, json.loads(item)[1]]) for item in expected}
            else:
                wanted = expected
            self.assertEqual(len(literal), len(wanted))
            self.assertEqual(set(literal), wanted)

    def test_04_review_and_value(self):
        from extended_review import Document, inspect, REPLAY
        from test_shift_value import value_card

        identity = read_json(self.base / 'identity.json')
        passing = native.check(identity, base=self.base, **self.options)
        with patch.object(native, 'check', return_value=passing):
            for source in (
                self.card.read_text(),
                json.dumps(
                    {'schema': REPLAY, 'request': read_json(self.card), 'evidence_card': passing['evidence_card']}
                ),
            ):
                with self.subTest(source=source[:15]):
                    self.only_safe(
                        lambda: inspect(Document.parse(source, base=self.base, budget_work=100)), 'pass-with-scope'
                    )
        original = Path.open
        reads = []

        def middle(p, *a, **kw):
            if p == self.card:
                reads.append(p)
                if len(reads) == 2:
                    p = self.base / 'identity.json'
            return original(p, *a, **kw)

        value = value_card('T1')
        with patch.object(Path, 'open', middle):
            self.only_safe(lambda: shift_value.check(value, budget_work=10000), 'Found')

    def test_04_terminal_and_workspace_bridge(self):
        from contextlib import redirect_stdout
        from io import StringIO
        from mcp import Bridge
        import terminal

        workspace = self.out / 'workspace'

        def call(args, commands=''):
            output = StringIO()
            with (
                patch.object(sys, 'argv', ['terminal.py', *map(str, args), '--json']),
                patch.object(sys, 'stdin', StringIO(commands)),
                redirect_stdout(output),
            ):
                terminal.main()
            return json.loads(output.getvalue())

        call(['init', '--workspace', workspace, '--source', self.card, '--budget-work', 100])
        other = native.check(read_json(self.base / 'identity.json'), base=self.base, **self.options)
        with patch.object(native, 'check', return_value=other):
            self.assertEqual(
                call(['review', '--workspace', workspace], 'check\nquit\n')['status'], 'counterexample'
            )
            bridge = Bridge(terminal.SharedWorkspace(workspace))
            version = bridge.call('zal_read', {})['model']['revision']
            self.assertEqual(bridge.call('zal_check', {'revision': version})['status'], 'counterexample')

    def test_05_family_phase(self):
        d = fixtures.HERE / 'examples/shift-families'
        fn = family.run_instance

        def incomplete(*args, **kw):
            row = fn(*args, **kw)
            row['coverage']['completed'] = False
            return row

        with patch.object(family, 'run_instance', incomplete):
            try:
                result = family.check_path(
                    d / 'identity.json',
                    development=d / 'development.json',
                    held_out=d / 'held-out.json',
                    budget_work=391,
                    machine_row_allowance=7,
                    out=self.out / 'phase',
                    witness_mode='first',
                )
            except ValueError:
                return
        self.assertTrue(all(r['coverage']['completed'] for r in result['development'] + result['held_out']))

    def test_05_list_member(self):
        d = fixtures.HERE / 'examples/shift-families'
        fn = family._check_path

        def wrong(path, **kw):
            r = fn(path, **kw)
            if path.name == 'wrong-only-at-5.json':
                r['status'] = 'Found'
            return r

        with patch.object(family, '_check_path', wrong):
            try:
                result = family.candidates(
                    d / 'candidates.json',
                    development=d / 'development.json',
                    held_out=d / 'held-out.json',
                    budget_work=391,
                    machine_row_allowance=7,
                    out=self.out / 'members',
                    witness_mode='first',
                )
            except ValueError:
                return
        for item in result['candidates']:
            r = item['result']
            self.assertEqual(r['status'], kernel.design([v['verdict'] for v in r['development'] + r['held_out']]))

    def test_05_list_envelope_is_complete(self):
        directory = fixtures.HERE / 'examples/shift-families'
        original = kernel.family_list

        def invoke(mode):
            def altered(raw, prepared, snapshots, selected, out, options, ledger, replies, *paths):
                if mode == 'extra':
                    replies.append(dict(replies[0], id='unadmitted'))
                else:
                    replies[-1]['id'] = 'another-member'
                return original(
                    raw, prepared, snapshots, selected, out, options, ledger, replies, *paths
                )

            with patch.object(kernel, 'family_list', altered):
                try:
                    response = family.candidates(
                        directory / 'candidates.json',
                        development=directory / 'development.json',
                        held_out=directory / 'held-out.json',
                        budget_work=391,
                        machine_row_allowance=7,
                        out=self.out / ('envelope-' + mode),
                        witness_mode='first',
                    )
                except ValueError:
                    return
                ids = [r['id'] for r in response['candidates']]
                self.assertEqual(ids, [e['id'] for e in read_json(directory / 'candidates.json')['candidates']])

        for mode in ('extra', 'identity'):
            with self.subTest(mode=mode):
                invoke(mode)

    def test_05_list_child_envelope_is_replayed(self):
        directory = fixtures.HERE / 'examples/shift-families'
        original = family._check_path
        for field in ('extra', 'kernel_replay', 'extra_role'):
            with self.subTest(field=field):
                def altered(*args, **options):
                    result = original(*args, **options)
                    if field == 'extra_role':
                        result['value_sets']['unregistered'] = deepcopy(result['value_sets']['held_out'])
                    else:
                        result[field] = ({'witness': 'unverified'} if field == 'extra' else
                                         {'instances': 99, 'verification_work': -1})
                    (options['out'] / 'result.json').write_text(canonical(result) + '\n')
                    return result

                with patch.object(family, '_check_path', altered):
                    try:
                        result = family.candidates(directory / 'candidates.json',
                            development=directory / 'development.json', held_out=directory / 'held-out.json',
                            budget_work=391, machine_row_allowance=7, out=self.out / ('child-' + field),
                            witness_mode='first')
                    except ValueError:
                        continue
                for candidate in result['candidates']:
                    child = candidate['result']
                    self.assertNotIn('extra', child)
                    self.assertEqual(set(child['value_sets']), {'development', 'held_out'})
                    self.assertEqual(child['kernel_replay'], {'instances': 0, 'verification_work': 0})

    def test_05_selected_bindings(self):
        req, base = self.f.complementary_stay()
        p = next(p for route, _, _, p in self.f.stay_routes(req, base) if route == 'branches')
        out = self.out / 'selected'
        result = joint.search_path(p, out=out)
        self.assertEqual(result['status'], 'Found')
        for change in ('binding', 'unchecked'):
            rows = deepcopy(result['replays'])
            if change == 'binding':
                rows[0]['bindings']['{"C":99}'] = rows[0]['bindings'].pop('{"C":1}')
            else:
                rows.append(dict(rows[0], agrees=False, card=str(out / 'missing')))
            try:
                verdict, _, _ = kernel.search(joint.admit(p), out, rows)
            except ValueError:
                continue
            self.assertNotEqual(verdict, 'Found', change)

    def test_05_receipt_fields_survive_final_writer(self):
        req, base = self.f.complementary_stay()
        path = next(p for route, _, _, p in self.f.stay_routes(req, base) if route == 'branches')
        publish = kernel.SearchVerifier.publish

        def displace(v, out, packet):
            packet['scope'] = 'all integers'
            packet['budget']['confirmation']['budget_work_per_instance'] = 1
            packet['value_sets']['development']['bindings'] = [{'C': 99}]
            packet['replays'][0]['bindings']['{"C":1}']['work'] = -1
            return publish(v, out, packet)

        with patch.object(kernel.SearchVerifier, 'publish', displace):
            result = joint.search_path(path, out=self.out / 'writer')
        self.assertEqual(result['status'], 'Found')
        self.assertIn('finite checked at C in {1, 2}', result['scope'])
        self.assertEqual(
            result['budget']['confirmation']['budget_work_per_instance'], req['replay_budget_work']['value']
        )
        self.assertEqual(result['value_sets']['development']['bindings'], [{'C': 1}])
        row = result['replays'][0]
        self.assertEqual(len(row.get('receipts', [])), 2)
        for r in row['receipts']:
            receipt = Path(r['evidence'])
            self.assertEqual(r['evidence_sha256'], fixtures.sha(receipt))
            self.assertEqual(r['coverage'], read_json(receipt)['evidence']['coverage'])
            self.assertEqual(row['bindings'][canonical(r['bindings'])]['work'], r['coverage']['work'])

    def test_05_fixed_budget_names_checked_bindings(self):
        req, base = self.f.complementary_stay()
        # The positive fixed table is 01. Read its literal encoder independently.
        card = next(doc for name, doc in self.f.stay_tables(base) if name == '01')
        path = self.f.write('fixed-budget.json', self.f.fixed_stay(req, card, 'fixed-budget'))
        publish = kernel.SearchVerifier.publish

        def mislabel(verifier, out, packet):
            packet['budget']['judged']['values'] = [99]
            packet['budget']['replay']['values'] = [99]
            packet['budget']['replay']['values_never_judged_in_search'] = [99]
            packet['value_sets']['unregistered'] = packet['value_sets']['development']
            return publish(verifier, out, packet)

        with patch.object(kernel.SearchVerifier, 'publish', mislabel):
            result = fixed.search_path(path, out=self.out / 'fixed-budget')
        self.assertEqual(result['status'], 'Found')
        budget = result['budget']
        self.assertEqual((budget['judged']['values'], budget['replay'].get('values'),
                          budget['replay']['values_never_judged_in_search']), ([1, 2], [1, 2], []))
        self.assertEqual(set(result['value_sets']), {'development', 'held_out', 'replay_held_out'})

    def test_05_budget_envelopes(self):
        manifest, _, options = self.f.wrong_value_list()
        wrong = {'budget_work_per_instance': -1, 'reason': 'displaced'}
        with self.subTest(route='list'), patch.object(family.RefutationReplays, 'allowance', return_value=wrong):
            result = family.candidates(manifest, **options, out=self.out / 'manifest-budget')
            self.assertEqual(result['budget']['confirmation']['budget_work_per_instance'], options['budget_work'])

        request, base = self.f.complementary_stay()
        publish = kernel.SearchVerifier.publish

        def displace(verifier, out, packet):
            budget = packet['budget']
            budget['extra'] = budget['judged']['extra'] = budget['replay']['extra'] = 'displaced'
            budget['replay']['check'] = 'no budget applies'
            return publish(verifier, out, packet)

        for name, _, _, path in self.f.stay_routes(request, base):
            if name not in ('fixed', 'branches'):
                continue
            with self.subTest(route=name), patch.object(kernel.SearchVerifier, 'publish', displace):
                run = fixed.search_path if name == 'fixed' else joint.search_path
                b = run(path, out=self.out / (name + '-budget-envelope'))['budget']
                self.assertTrue(all('extra' not in section for section in (b, b['judged'], b['replay'])))
                self.assertIn('replay the budget stops is Unknown', b['replay']['check'])

    def test_05_kernel_covers_every_judged_binding(self):
        request, base = self.f.complementary_stay()
        path = next(p for route, _, _, p in self.f.stay_routes(request, base) if route == 'fixed')
        admitted = fixed.admit(path)
        submitted = read_json(path)
        replay = read_json(path.parent / submitted['values']['held_out'])
        replay['values'] = [{'C': 3}]
        replacement = self.f.write('replay-without-c2.json', replay)
        submitted['values']['replay_held_out'] = str(replacement)
        path.write_text(json.dumps(submitted))
        admitted['raw'] = path.read_bytes()
        admitted['snapshots']['replay_held_out'] = family.value_set(replacement, admitted['source'])
        # Even if a proposer accepts the disjoint held-out sets, the kernel owns coverage.
        with self.assertRaises(ValueError):
            kernel.prepare_search(lambda _: admitted, path)

    def test_06_detached_positive_rechecks_its_statement(self):
        req, base = self.f.complementary_stay()
        path = next(p for route, _, _, p in self.f.stay_routes(req, base) if route == 'branches')
        admitted = joint.admit(path)
        out = self.out / 'detached-positive'
        result = joint.search_path(path, out=out)
        self.assertEqual(result['status'], 'Found')
        changed = read_json(path)
        changed['id'] += '-other'
        path.write_text(json.dumps(changed))
        try:
            status, _, _ = kernel.search(admitted, out, result['replays'])
        except ValueError:
            return
        self.assertNotEqual(status, 'Found')

    def test_06_publish_pinned_receipt(self):
        req, base = self.f.complementary_stay()
        path = next(p for route, _, _, p in self.f.stay_routes(req, base) if route == 'branches')
        out = self.out / 'parent'
        original = family.check_family_sources

        def replace(files):
            p = out / 'replays/0/development/0/evidence.json'
            p.write_bytes((out / 'replays/0/held-out/0/evidence.json').read_bytes())
            return original(files)

        with patch.object(family, 'check_family_sources', replace):
            self.only_safe(lambda: joint.search_path(path, out=out), 'Found')
        self.assertFalse((out / 'result.json').exists())

    def test_07_witness_bytes(self):
        original = native.check

        def wrong(*args, **kw):
            result = original(*args, **kw)
            result['evidence_card']['evidence']['witnesses'][0]['input'] = False
            return result

        with patch.object(native, 'check', wrong):
            try:
                r = native.check_path(self.card, **self.options)
            except ValueError:
                return
        self.assertEqual(canonical(r['evidence_card']['evidence']['witnesses'][0]['input']), '0')

    def test_07_joint_certificate_cannot_relabel_native_witness(self):
        req, base = self.f.complementary_stay(passing=False)
        for name, _, _, path in self.f.stay_routes(req, base):
            if name == 'fixed':
                continue
            out = self.out / (name + '-negative')
            result = joint.search_path(path, out=out)
            self.assertEqual(result['status'], 'Refuted')
            for change in ('case', 'input', 'bindings'):
                proof = deepcopy(result['refutation'])
                if change == 'case':
                    proof['case'] = False
                elif change == 'input':
                    proof['witness']['input'] = False
                else:
                    proof['bindings']['C'] = True
                status, cost, _ = kernel.search(joint.admit(path), out, [], negative=[], headline=proof)
                self.assertEqual((status, cost['instances']), ('Unknown', 0))

    def test_07_enum_witness_owned_until_publication(self):
        req, base = self.f.complementary_stay(passing=False)
        path = next(p for route, _, _, p in self.f.stay_routes(req, base) if route == 'branches')
        publish = kernel.SearchVerifier.publish

        def displace(v, out, packet):
            packet['enumeration']['witnesses'][0]['witness']['input'] = False
            packet['refutation']['bindings'] = {'C': 99}
            return publish(v, out, packet)

        with patch.object(kernel.SearchVerifier, 'publish', displace):
            result = joint.search_path(path, out=self.out / 'negative-writer')
        self.assertEqual(result['status'], 'Refuted')
        for r in [result['refutation'], *result['enumeration']['witnesses']]:
            self.assertIn(r['bindings'], [{'C': 1}, {'C': 2}])
            receipt = Path(r['evidence'])
            self.assertEqual(r['evidence_sha256'], fixtures.sha(receipt))
            self.assertIn(
                canonical(r['witness']), [canonical(w) for w in kernel.counterexamples(read_json(receipt))]
            )

    def test_07_list_rebuilds_witnesses_without_submission(self):
        manifest, _, options = self.f.wrong_value_list()
        # Local confirmation metadata supplies no authority over the parent verdict or witness.
        bogus = {'evidence_sha256': '0' * 64, 'concrete_sha256': '0' * 64}
        with patch.object(family.RefutationReplays, 'receipt_pins', return_value=bogus):
            try:
                result = family.candidates(manifest, **options, out=self.out / 'literal-list')
            except ValueError as error:
                self.fail('The kernel has all genuine whole-card receipts for this list: ' + str(error))
        self.assertEqual(result['status'], 'Refuted')
        self.assertEqual(result['refutation'], result['candidates'][0]['refutation'])
        for member in result['candidates']:
            proof = member['refutation']
            path = Path(proof['evidence'])
            self.assertEqual(proof['evidence_sha256'], fixtures.sha(path))
            self.assertEqual(proof['concrete_sha256'], fixtures.sha(path.with_name('card.json')))
            self.assertIn(canonical(proof['witness']), [canonical(w) for w in kernel.counterexamples(read_json(path))])

    def test_08_list_fallback_witness(self):
        manifest = self.f.write(
            'random.json',
            {
                'schema': 'zal/shift-candidates/1',
                'candidates': [{'id': 'one', 'path': str(self.card), 'budget_work': 33}],
            },
        )
        result = native.candidates(manifest, budget_work=33, witness_mode='random', witness_seed=1)
        witness = result['candidates'][0]['result']['evidence_card']['evidence']['counterexample']
        detail = result['evidence_card']['evidence']
        for ws in (detail['witnesses'], detail['exclusions'][0]['witnesses']):
            self.assertEqual(len(ws), 1)
            self.assertEqual(canonical({k: ws[0][k] for k in witness}), canonical(witness))

    def test_09_policy(self):
        first = native.check_path(self.card, **self.options)
        for mode in ('repair', 'first-k-last', 'reasons'):
            options = dict(budget_work=100, witness_mode=mode)
            if mode == 'first-k-last':
                options['witnesses'] = 1
            with self.subTest(mode=mode), self.assertRaises(ValueError):
                kernel.bind(first, first['candidate_sha256'], **options)
        rich = native.check_path(self.card, budget_work=100, witness_mode='reasons')
        rich['evidence_card']['evidence']['witness_policy']['implementation_sha256'] = '0' * 64
        with self.assertRaises(ValueError):
            kernel.bind(rich, rich['candidate_sha256'], budget_work=100, witness_mode='reasons')

    def test_09_fallback_cause(self):
        options = dict(budget_work=100, witness_mode='repair')
        rich = native.check_path(self.card, **options)
        marker = dict(
            mode='first',
            reason='report-exceeds-exchange-bound',
            exchange_byte_bound=native.MAX_BYTES,
            framed_bytes=native.MAX_BYTES + 1,
            exchange_refusal='framed JSON exceeds exchange byte allowance',
        )
        for fake in (dict(marker, reason='changed'), dict(marker, framed_bytes=100), None):
            packet = deepcopy(rich)
            detail = packet['evidence_card']['evidence']
            detail.pop('failure_counts')
            if fake:
                detail['witness_fallback'] = fake
            with self.subTest(fallback=fake), self.assertRaises(ValueError):
                kernel.bind(packet, packet['candidate_sha256'], **options)

    def test_10_plan_bounds(self):
        req, base = self.f.complementary_stay()
        for route, _, _, p in self.f.stay_routes(req, base):
            for field, change in [
                ('id', 'x' * 128),
                (
                    'machine_row_allowance',
                    {'value': native.MAX_MACHINE_ROWS + 1, 'reason': 'First unsupported row.'},
                ),
            ]:
                r = read_json(p)
                r[field] = change
                with self.subTest(route=route, field=field), self.assertRaises(ValueError):
                    fixed.plan_path(self.f.write(route + field + '.json', r))

    def test_11_piece_identity(self):
        grammar = {
            'leaves': [
                {'text': 'a', 'expression': ['const', 1]},
                {'text': 'b', 'expression': ['const', 0]},
                {'text': '(if g a b)', 'expression': ['if', ['const', True], ['const', 0], ['const', 1]]},
            ],
            'guards': [{'text': 'g', 'expression': ['const', True]}],
            'rules': [],
            'size_bound': {'nodes': 4},
        }
        script = (
            'import json,sys,shift_search as s;print(json.dumps(s.enumerate_pieces(json.loads(sys.argv[1]),7)))'
        )
        results = [
            subprocess.check_output(
                [sys.executable, '-B', '-c', script, json.dumps(grammar)],
                cwd=fixtures.HERE,
                env={**os.environ, 'PYTHONHASHSEED': str(seed)},
            )
            for seed in (0, 11)
        ]
        self.assertEqual(*results)
