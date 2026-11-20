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


    def family_fixture(self, out, *, listed=False):
        directory=fixtures.HERE/'examples/shift-families'
        fn=family.candidates if listed else family.check_path
        return fn(directory/('candidates.json' if listed else 'identity.json'),development=directory/'development.json',
                  held_out=directory/'held-out.json',budget_work=391,machine_row_allowance=7,out=out,witness_mode='first')

    def joint_request_path(self, *, passing=True):
        req,base=self.f.complementary_stay(passing=passing)
        return next(p for route,_,_,p in self.f.stay_routes(req,base) if route=='branches')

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
        request['enumeration_work']={'value':2*2*391,'reason':'Two constant designs at two bindings.'}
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
            self.assertEqual(fixed.search_path(path, out=self.out / 'misattributed')['status'], 'Found')
        result=kernel.prepare_search(path).exhaust(self.out/'c2')
        self.assertEqual(result['designs'],2)
        self.assertEqual(result['status'],'Found')
        self.assertEqual(result['designs_checked'], winner + 1)

    def test_01_two_axis_literal_winner(self):
        path = fixtures.HERE / 'examples/shift-joint/grid/request.json'
        req = read_json(path)
        req['base']['path'] = str(path.parent / req['base']['path'])
        req['values'] = {k: str(path.parent / v) for k, v in req['values'].items()}
        # The registered Grid has eight winners among 216 tables and decoders.
        path=self.f.write('grid.json',req)
        plan=kernel.prepare_search(path).plan()
        self.assertEqual(plan['designs'],216)
        for extra in (0,-1):
            req['enumeration_work']={'value':plan['required_work']+extra,'reason':'Grid product times whole-card budget.'}
            v=kernel.prepare_search(self.f.write(path.name,req))
            verdict=v.exhaust(self.out/('grid'+str(extra)))
            self.assertEqual(verdict['status'],'Found' if extra==0 else 'Unknown')
            if extra:
                self.assertEqual((verdict['reason'],v.ledger.instances),('kernel-enumeration-work-exceeded',0))

    def test_01_enumeration_requires_registered_reason(self):
        path = fixtures.HERE / 'examples/shift-joint/grid/request.json'
        req = read_json(path)
        req['base']['path'] = str(path.parent / req['base']['path'])
        req['values'] = {k: str(path.parent / v) for k, v in req['values'].items()}
        for registration in ({'value':216,'reason':'   '},{'value':216,'reason':'Grid','extra':True}):
            with self.subTest(registration=registration), patch.object(joint,'admit',return_value={}), self.assertRaises(ValueError):
                kernel.prepare_search(self.f.write('invalid.json',dict(req,enumeration_work=registration)))

    def test_02_concrete_endpoints(self):
        manifest = self.f.write(
            'entry.json',
            {
                'schema': 'zal/shift-candidates/1',
                'candidates': [{'id': 'entry', 'path': str(self.card), 'budget_work': 100}],
            },
        )
        self.assertEqual(native.candidates(manifest, **self.options)['status'], 'Refuted')
        with patch.object(native,'check',return_value=native.check_path(self.base/'identity.json',**self.options)):
            result=native.candidates(manifest,**self.options)
        self.assertEqual(result['status'],'Refuted')
        receipt=result['candidates'][0]['result']['evidence_card']
        self.assertEqual(receipt['problem']['version_sha256'],read_json(self.card)['source']['sha256'])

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
            grammar = kernel.prepare_search(path)._grammar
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
        out=self.out/'phase'
        result=self.family_fixture(out)
        for role in ('development','held_out'):
            for row in result[role]:
                receipt=read_json(out/row['artifacts']/'evidence.json')
                self.assertTrue(row['coverage']['completed'])
                self.assertEqual(row['coverage'],receipt['evidence']['coverage'])
                self.assertEqual(row['obligations'],receipt['shift_obligations'])
                self.assertEqual(row['work'],receipt['evidence']['coverage']['work'])

    def test_05_list_member(self):
        out=self.out/'members'
        with patch.object(family,'check_path',return_value={'status':'Found'}):
            packet=self.family_fixture(out,listed=True)
        for row in packet['candidates']:
            child=read_json(out/row['artifacts']/'result.json')
            self.assertEqual(child,row['result'])
            self.assertEqual(child['status'],kernel.design([v['verdict'] for v in child['development']+child['held_out']]))

    def test_05_list_envelope_is_complete(self):
        out=self.out/'complete'
        packet=self.family_fixture(out,listed=True)
        manifest=read_json(Path(packet['manifest']['path']))
        self.assertEqual([r['id'] for r in packet['candidates']],[e['id'] for e in manifest['candidates']])
        self.assertEqual([r['sha256'] for r in packet['candidates']],[e['sha256'] for e in manifest['candidates']])
        found=[r['id'] for r in packet['candidates'] if r['result']['status']=='Found']
        self.assertTrue(found)
        self.assertEqual(packet['selected_candidate'],found[0])

    def test_05_list_child_envelope_is_replayed(self):
        out=self.out/'child'
        packet=self.family_fixture(out,listed=True)
        for member in packet['candidates']:
            child=member['result']
            rows=child['development']+child['held_out']
            self.assertEqual(set(child['value_sets']),{'development','held_out'})
            self.assertEqual(child['kernel_replay'],dict(instances=len(rows),verification_work=sum(r['work'] for r in rows)))
            self.assertEqual(child['family']['sha256'],member['sha256'])
            self.assertEqual(child['authority'],'none')

    def test_05_selected_bindings(self):
        path=self.joint_request_path()
        out=self.out/'selected'
        result=joint.search_path(path,out=out)
        self.assertEqual(result['status'],'Found')
        for row in result['replays']:
            self.assertEqual(set(row['bindings']),{'{"C":1}','{"C":2}'})
            for entry in row['receipts']:
                self.assertEqual(row['bindings'][canonical(entry['bindings'])]['verdict'],read_json(Path(entry['evidence']))['result']['answer'])

    def test_05_receipt_fields_survive_final_writer(self):
        req, base = self.f.complementary_stay()
        path = next(p for route, _, _, p in self.f.stay_routes(req, base) if route == 'branches')
        result=joint.search_path(path,out=self.out/'writer')
        self.assertEqual(result['status'],'Found')
        self.assertEqual(result['scope'],'finite checked at C in {1, 2}')
        self.assertEqual(result['checked_allowances']['replay_budget_work'],req['replay_budget_work'])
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
        result=fixed.search_path(path,out=self.out/'fixed-budget')
        self.assertEqual(result['status'],'Found')
        self.assertEqual((result['J'],result['R']),([{'C':1},{'C':2}],[]))
        self.assertEqual(result['checked_allowances']['replay_budget_work'],req['replay_budget_work'])
        self.assertEqual(set(result['value_sets']), {'development', 'held_out', 'replay_held_out'})

    def test_05_budget_envelopes(self):
        req,base=self.f.complementary_stay()
        for route,engine,_,path in self.f.stay_routes(req,base):
            result=engine.search_path(path,out=self.out/route)
            for key,value in result['checked_allowances'].items():
                self.assertEqual(value,read_json(path)[key])
            self.assertEqual(set(result['checked_allowances']),{'budget_work','machine_row_allowance','enumeration_work','replay_budget_work'})
            self.assertNotIn('budget',result)

    def test_05_kernel_covers_every_judged_binding(self):
        path=self.joint_request_path()
        r=read_json(path)
        held=read_json(path.parent/r['values']['held_out'])
        other=self.f.write('other.json',dict(held,values=[{'C':3}]))
        r['values']['replay_held_out']=str(other)
        with self.assertRaisesRegex(ValueError,'cover every judged'):
            kernel.prepare_search(self.f.write(path.name,r))

    def test_06_detached_positive_rechecks_its_statement(self):
        path=self.joint_request_path()
        out=self.out/'first'
        v=kernel.prepare_search(path)
        result=v.exhaust(out)
        self.assertEqual(result['status'],'Found')
        r=read_json(path)
        r['id']='another-statement'
        self.f.write(path.name,r)
        with self.assertRaisesRegex(ValueError,'changed'):
            v.publish(out)

    def test_06_publish_pinned_receipt(self):
        req, base = self.f.complementary_stay()
        path = next(p for route, _, _, p in self.f.stay_routes(req, base) if route == 'branches')
        out = self.out / 'parent'
        original = kernel.SearchVerifier.publish

        def replace(verifier, directory):
            p = out / 'replays/0/development/0/evidence.json'
            p.write_bytes((out / 'replays/0/held-out/0/evidence.json').read_bytes())
            return original(verifier, directory)

        with patch.object(kernel.SearchVerifier, 'publish', replace):
            with self.assertRaisesRegex(ValueError, 'registered input or result file changed'):
                joint.search_path(path, out=out)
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
        path=self.joint_request_path(passing=False)
        out=self.out/'negative'
        v=kernel.prepare_search(path)
        result=v.exhaust(out)
        self.assertEqual(result['status'],'Refuted')
        for row in result['witnesses']:
            row.update(case=False,bindings={'C':99})
            row['witness']['input']=False
        packet=v.publish(out)
        for row in packet['enumeration']['witnesses']:
            self.assertIn(row['bindings'],packet['J'])
            self.assertNotIn('case',row)
            self.assertIn(canonical(row['witness']),list(map(canonical,kernel.counterexamples(read_json(Path(row['evidence']))))))

    def test_07_enum_witness_owned_until_publication(self):
        req, base = self.f.complementary_stay(passing=False)
        path = next(p for route, _, _, p in self.f.stay_routes(req, base) if route == 'branches')
        out=self.out/'negative-writer'
        verifier=kernel.prepare_search(path)
        delivered=verifier.exhaust(out)
        delivered['witnesses'][0]['witness']['input']=False
        delivered['witnesses'][0]['bindings']={'C':99}
        result=verifier.publish(out)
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
        with patch.object(family, 'check_path', return_value=bogus):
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
        missing = deepcopy(rich)
        del missing['evidence_card']['evidence']['failure_counts']
        with self.assertRaisesRegex(ValueError, 'rich report'):
            kernel.bind(missing, missing['candidate_sha256'], budget_work=100, witness_mode='reasons')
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
        for route, engine, _, p in self.f.stay_routes(req, base):
            for field, change in [
                ('id', 'x' * 128),
                (
                    'machine_row_allowance',
                    {'value': native.MAX_MACHINE_ROWS + 1, 'reason': 'First unsupported row.'},
                ),
            ]:
                r = read_json(p)
                r[field] = change
                changed = self.f.write(route + field + '.json', r)
                with self.subTest(route=route, field=field), self.assertRaises(ValueError):
                    fixed.plan_path(changed)
                if field == 'machine_row_allowance':
                    with self.subTest(route=route, boundary='proposer'), self.assertRaises(ValueError):
                        engine.admit(changed)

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
