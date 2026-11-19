"""Verdict boundary controls. Deliver real results from a different native call."""
from contextlib import redirect_stderr, redirect_stdout
from copy import deepcopy
from io import StringIO
from importlib.util import module_from_spec, spec_from_file_location
import json
from pathlib import Path
import unittest
from unittest.mock import patch

import shift_check
import shift_family as family
import shift_joint as joint
import test_shift_adoption as fixtures
from finite_evidence import read_json

# Other discovery modules put a trace-game run.py on sys.path.
cli_spec = spec_from_file_location('verdict_test_zal_cli', fixtures.HERE / 'run.py')
cli = module_from_spec(cli_spec)
cli_spec.loader.exec_module(cli)


class VerdictTests(unittest.TestCase):
    def setUp(self):
        self.fixture = fixtures.AdoptionTests()
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        self.root = self.fixture.root

    def call(self, entry, args):
        output, error = StringIO(), StringIO()
        with redirect_stdout(output), redirect_stderr(error):
            code = entry(list(map(str, args)))
        return code, json.loads(output.getvalue() or error.getvalue())

    def routes(self, request, base):
        for route, _, _, path in self.fixture.stay_routes(request, base):
            for entry in ([family.main] if route == 'fixed' else [joint.main, family.main]):
                yield route, entry, path

    def test_displaced_partition_on_uniform_image(self):
        request, base = self.fixture.stay_grammar()
        copy = {'text': 'copy', 'expression': ['var', 'z']}
        request['decoder']['menus'] = {'a': [copy], 'b': [copy]}
        native = shift_check.check_path
        for route, entry, path in self.routes(request, base):
            if route == 'fixed':
                continue
            out = self.root / (route + entry.__module__)
            def deliver(card, **options):
                if card.parents[2].name.endswith('g000-1'):
                    split = deepcopy(options['case_split'])
                    # Invert the binary key wherever the source split reads p.
                    def swap(term):
                        if term == joint.source_lookup('p'):
                            return ['sub', ['const', 1], term]
                        return [swap(x) for x in term] if isinstance(term, list) else term
                    split['program']['expression'] = swap(split['program']['expression'])
                    split['semantic_bound']['steps'] += 2
                    options['case_split'] = split
                return native(card, **options)
            with self.subTest(route=route, entry=entry.__module__), patch.object(shift_check, 'check_path', deliver):
                code, packet = self.call(entry, ['search', path, '--out', out])
                self.assertEqual(code, 2, packet['status'])
                self.assertIn(packet['status'], ('Unknown', 'refused'))

    def test_late_receipt_replacement(self):
        manifest, _, options = self.fixture.wrong_value_list()
        native, seen = shift_check.replay_path, []
        def deliver(card, receipt, **kwargs):
            if seen:
                seen[0].write_bytes(receipt.read_bytes())
            seen.append(receipt)
            return native(card, receipt, **kwargs)
        out = self.root / 'list'
        with patch.object(shift_check, 'replay_path', deliver):
            with self.assertRaisesRegex(ValueError, 'changed'):
                family.candidates(manifest, out=out, **options)
        self.assertFalse((out / 'result.json').exists())

    def test_concrete_once_read_and_list_member(self):
        card = self.fixture.concrete_card()
        passing = read_json(card)
        wrong = deepcopy(passing)
        wrong['decoder']['program']['expression'] = ['const', None]
        self.fixture.write(card.name, wrong)
        alternate = self.fixture.write('alternate.json', passing)
        manifest = self.fixture.candidate_list(card)
        original, reads = Path.open, []
        def open_card(path, *args, **opts):
            if path == card:
                reads.append(card)
                if len(reads) == 2:
                    path = alternate
            return original(path, *args, **opts)
        def check(subject, label):
            return self.call(cli.main, ['shift-check', *subject, '--budget-work', 24,
                                       '--witness-mode', 'first', '--out', self.root / label])
        with patch.object(Path, 'open', open_card), self.subTest(entry='concrete'):
            code, packet = check([card], 'direct')
            self.assertIn(code, (1, 2), packet['status'])
        native = shift_check.check
        with patch.object(shift_check, 'check', side_effect=lambda document, **kw: native(passing, **kw)):
            code, packet = check(['--candidates', manifest], 'list')
            self.assertEqual(code, 2, packet['status'])

    def test_positive_native_options(self):
        request, base = self.fixture.complementary_stay()
        request['replay_budget_work']['value'] = 1
        member = next(p for table,p in self.fixture.stay_whole_cards(request, base)
                      if table == '01' and p.stem.endswith('when-equal-when-different'))
        manifest = self.fixture.write('one.json', {'schema':family.CANDIDATES, 'candidates':[
            {'id':'one','path':str(member),'sha256':fixtures.sha(member)}]})
        calls = [(entry, ['search', path], route + entry.__module__)
                 for route,entry,path in self.routes(request, base)]
        args = list(self.fixture.family_args(request))
        args[args.index('--budget-work')+1] = 1
        calls.extend([(family.main,['check',member,*args],'direct'),
                      (family.main,['check','--candidates',manifest,*args],'list')])
        native = shift_check.check_path
        for change in ('budget_work','machine_row_allowance'):
            def deliver(card, **options):
                if options['budget_work'] == 1:
                    if change == 'budget_work':
                        options['budget_work'] = request['budget_work']['value']
                    else:
                        options['machine_row_allowance'] += 1
                return native(card, **options)
            for entry,argv,label in calls:
                with self.subTest(change=change, entry=label), patch.object(shift_check, 'check_path', deliver):
                    code, packet = self.call(entry, [*argv, '--out', self.root / (change+label)])
                    self.assertEqual(code, 2, packet['status'])

    def test_missing_label_named_refusal(self):
        path = self.fixture.counter()
        native = shift_check.check_path
        def deliver(card, **options):
            options['case_split'] = {'schema':'zal/shift-case-split/1','cases':['all'],
                'semantic_bound':{'steps':1,'reason':'One constant.'}, 'program':fixtures.expression(['const','all'])}
            return native(card, **options)
        with patch.object(shift_check, 'check_path', deliver):
            code, packet = self.call(family.main, ['search',path,'--out',self.root/'missing'])
        self.assertEqual((code, packet['status']), (2, 'refused'))
        self.assertRegex(packet['reason'], 'case (split|labels)')

    def test_reporting_stop_keeps_accounting(self):
        request, base = self.fixture.complementary_stay(passing=False)
        base['encoder']['expression'] = ['const',None]
        fixed = self.fixture.fixed_stay(request, base, 'reporting')
        branch = fixed['decoder']['skeleton'][3]
        branch[1] = ['and',branch[1],*([['const',True]] * 32)]
        path = self.fixture.write('reporting.json', fixed)
        _, normal = self.call(family.main, ['search',path,'--out',self.root/'normal'])
        measured = read_json(Path(normal['refutation']['evidence']))['evidence']['coverage']['work']
        fixed['replay_budget_work']['value'] = measured
        path = self.fixture.write(path.name,fixed)
        code, packet = self.call(family.main, ['search',path,'--out',self.root/'limited'])
        self.assertEqual((code, packet['status']), (2,'Unknown'))
        self.assertIn('reporting-allowance-exhausted',packet['blocked'])
        self.assertEqual(packet['judge_calls']['confirmation_work'],measured)

    def test_admission_in_plan_and_execution(self):
        for fault in ('duplicate','missing','problem'):
            request, base = self.fixture.stay_grammar()
            if fault == 'duplicate':
                base['required'] *= 2
            elif fault == 'missing':
                base['target'].pop('accepting_output')
            else:
                t = read_json(fixtures.SHIFTS/'T1.json')['target']
                problem = read_json(fixtures.SHIFTS/t['path'])
                problem['predicate']['expression'] = ['const']
                p = self.fixture.write('problem.json',problem)
                base['target'] = {'kind':'problem-card','path':str(p),'sha256':fixtures.sha(p)}
            for route, entry, path in self.routes(request, base):
                out = self.root/(fault+route+entry.__module__)
                for args in (['--plan'],['--out',out]):
                    with self.subTest(fault=fault, route=route, args=args):
                        code, packet = self.call(entry,['search',path,*args])
                        self.assertEqual((code,packet['status']), (2,'refused'))
                        self.assertFalse(out.exists())

    def test_forged_empty_fold_has_no_authority(self):
        request, base = self.fixture.complementary_stay()
        for route, entry, path in self.routes(request, base):
            if route == 'fixed':
                continue
            with self.subTest(route=route, entry=entry.__module__), patch.object(joint, 'product_size', return_value=0):
                code, packet = self.call(entry,['search',path,'--out',self.root/(route+entry.__module__)])
                self.assertEqual(code, 2, packet['status'])
                self.assertIn(packet['status'], ('Unknown','refused'))

    def test_empty_fold_requires_the_cited_cells(self):
        # A displaced proposer cell cannot change the verdict of complete literal enumeration.
        original = shift_check.replay_path
        request, base = self.fixture.complementary_stay(passing=False)
        for route, entry, path in self.routes(request, base):
            if route == 'fixed':
                continue
            out = self.root / (route + entry.__module__)
            def changed(*args, **kwargs):
                result = original(*args, **kwargs)
                ledger = out / 'whole-cells.jsonl'
                rows = ledger.read_text().splitlines()
                row = json.loads(rows[-1])
                row['work'] += 1
                rows[-1] = joint.canonical(row)
                ledger.write_text('\n'.join(rows) + '\n')
                return result
            with self.subTest(route=route, entry=entry.__module__), patch.object(shift_check,'replay_path',changed):
                code, packet = self.call(entry, ['search',path,'--out',out])
                self.assertEqual((code,packet['status']), (1,'Refuted'))
                self.assertEqual(packet['enumeration']['designs_checked'],16)
                self.assertEqual(len(packet['enumeration']['witnesses']),16)

    def test_native_receipt_fields_are_independently_bound(self):
        import shift_verdict as kernel
        from test_shift_search_round2 import ONE
        p = self.fixture.concrete_card()
        options = dict(budget_work=24, witness_mode='cases', case_split=ONE)
        native = shift_check.check_path(p, **options)
        self.assertEqual(native['status'], 'Found')
        expected = native['candidate_sha256']

        def refuse(reply, requested, message):
            with self.subTest(field=message), self.assertRaisesRegex(ValueError, message):
                kernel.bind(reply, expected, **requested)

        refuse(native, {**options, 'budget_work': 25}, 'verification work allowance')
        refuse(native, {**options, 'machine_row_allowance': 1}, 'machine row allowance')
        different = deepcopy(ONE)
        different['program']['expression'] = ['if', ['const', True], ['const', 'all'], ['const', 'all']]
        different['semantic_bound']['steps'] = 3
        refuse(native, {**options, 'case_split': different}, 'witness policy')
        for field, alter, reason in [
                ('work', lambda e: e['coverage'].update(work=25), 'verification work allowance'),
                ('completed', lambda e: e['coverage'].update(completed=False), 'incomplete coverage'),
                ('labels', lambda e: e['case_report']['cases'][0].update(case='else'), 'case labels')]:
            with self.subTest(field=field):
                changed = deepcopy(native)
                alter(changed['evidence_card']['evidence'])
                refuse(changed, options, reason)
        changed = deepcopy(native)
        changed['status'] = 'Unknown'
        refuse(changed, options, 'receipt verdict')
        changed['evidence_card']['result']['answer'] = changed['status'] = 'Refuted'
        refuse(changed, options, 'counterexample')

    def test_public_entries_bind_native_call_options(self):
        from test_shift_search_round2 import ONE
        split = self.fixture.write('one-case.json', ONE)
        case_args = ['--witness-mode', 'cases', '--cases', split]
        card = self.fixture.concrete_card()
        manifest = self.fixture.candidate_list(card)
        native = shift_check.check
        direct = ['--budget-work', 24, *case_args]
        calls = []
        for kind, subject in [('card', [card]), ('concrete-list', ['--candidates', manifest])]:
            dest = self.root / ('stock-' + kind)
            code, packet = self.call(cli.main, ['shift-check', *subject, *direct, '--out', dest])
            self.assertEqual(code, 0, packet.get('reason'))
            calls.extend([(cli.main, ['shift-check', *subject, *direct], kind),
                          (cli.main, ['shift-check', *subject, *direct, '--replay', dest/'evidence.json'],
                           kind + '-replay')])
        req, base = self.fixture.complementary_stay()
        _, member = next(self.fixture.stay_whole_cards(req, base))
        one = self.fixture.write('one.json', {'schema': family.CANDIDATES, 'candidates': [
            {'id': 'member', 'path': str(member), 'sha256': fixtures.sha(member)}]})
        standard = self.fixture.family_args(req)
        args = [*standard[:standard.index('--witness-mode')], *case_args]
        calls.extend([(family.main, ['check', member, *args], 'family'),
                      (family.main, ['check', '--candidates', one, *args], 'family-list')])
        calls.extend((entry, ['search', path], route + entry.__module__) for route,entry,path in self.routes(req,base))
        for fault in ('card', 'split', 'budget', 'rows'):
            def deliver(doc, **kwargs):
                if fault == 'card':
                    doc = dict(doc, id='another-native-card')
                elif fault == 'budget':
                    kwargs['budget_work'] += 1
                    kwargs.pop('_work', None)
                elif fault == 'rows':
                    rows = kwargs.get('machine_row_allowance') or 0
                    kwargs['machine_row_allowance'] = rows - 1 if rows == shift_check.MAX_MACHINE_ROWS else rows + 1
                elif kwargs.get('case_split'):
                    changed = deepcopy(kwargs['case_split'])
                    expr = changed['program']['expression']
                    changed['program']['expression'] = ['if', ['const', True], expr, expr]
                    changed['semantic_bound']['steps'] += 2
                    kwargs['case_split'] = changed
                return native(doc, **kwargs)
            with patch.object(shift_check, 'check', deliver):
                for entry, argv, name in calls:
                    with self.subTest(entry=name, fault=fault):
                        code, packet = self.call(entry, [*argv, '--out', self.root / (fault + '-' + name)])
                        self.assertEqual(code, 2, packet.get('status'))
                        self.assertIn(packet['status'], ('Unknown', 'refused'))

    def test_card_witness_and_budget_are_replayed_before_family_publication(self):
        req, base = self.fixture.complementary_stay()
        _, member = next(self.fixture.stay_whole_cards(req, base))
        original = family.run_instance
        def changed(*args, **kwargs):
            record = original(*args, **kwargs)
            record['work'] += 1
            return record
        out = self.root/'changed-row'
        with patch.object(family, 'run_instance', changed):
            code, packet = self.call(family.main, ['check',member,*self.fixture.family_args(req),'--out',out])
        self.assertEqual((code,packet['status']), (2,'refused'))
        self.assertFalse((out/'result.json').exists())

    def test_certificate_pins_until_publication(self):
        import shift_verdict as kernel
        for kind in ('card', 'receipt'):
            p = self.root / kind
            p.write_bytes(b'checked')
            ledger = kernel.Replay()
            ledger.pin(p, b'checked')
            p.write_bytes(b'displaced')
            with self.subTest(kind=kind), self.assertRaisesRegex(ValueError, 'changed'):
                ledger.check_files()

    def test_kernel_rechecks_the_assignment_and_factor_coverage(self):
        import shift_search as fixed
        import shift_verdict as kernel
        req, base = self.fixture.complementary_stay()
        for route, entry, path in self.routes(req, base):
            if entry != joint.main:
                continue
            out = self.root/('checked-' + route)
            code, packet = self.call(entry, ['search', path, '--out', out])
            self.assertEqual(code, 0, packet.get('reason'))
            wider = deepcopy(packet['replays'])
            wider[0]['scope'] += ' and C=99'
            with self.assertRaisesRegex(ValueError, 'scope different'):
                kernel.search(joint.admit(path), out, wider)
            row = json.loads((out/'negatives.jsonl').read_text().splitlines()[0])
            receipt = Path(row['evidence'])
            headline = {'evidence':str(receipt), 'case':row['scope']['case'], 'bindings':row['scope']['bindings'],
                        'obligation':row['obligation'], 'witness':row['failures'][row['obligation']]['first'],
                        'evidence_sha256':fixtures.sha(receipt), 'concrete_sha256':fixtures.sha(receipt.with_name('card.json'))}
            status, cost, _ = kernel.search(joint.admit(path), out, [], negative=[], headline=headline)
            self.assertEqual(status, 'Unknown', route)
            self.assertEqual(cost['instances'],0)
        req, base = self.fixture.complementary_stay(passing=False)
        request = self.fixture.fixed_stay(req, base, 'missing-piece')
        path = self.fixture.write('fixed-negative.json', request)
        out = self.root/'fixed-negative'
        code, packet = self.call(family.main, ['search', path, '--out', out])
        self.assertEqual(code, 1, packet)
        rows = [json.loads(s) for s in (out/'refutations.jsonl').read_text().splitlines()]
        confirmed = [r for r in rows if r.get('replay_confirmed')]
        self.assertGreater(len(confirmed), 1)
        proof = dict(packet['refutation'], confirmed_witnesses=len(confirmed)-1)
        status, cost, _ = kernel.search(fixed.admit(path), out, [], negative=confirmed[:-1], headline=proof)
        self.assertEqual(status, 'Unknown')
        self.assertEqual(cost['instances'],0)
        wrong = deepcopy(confirmed)
        wrong[-1]['card']['sha256'] = '0' * 64
        verdict, _, _ = kernel.search(fixed.admit(path), out, [], negative=wrong, headline=packet['refutation'])
        self.assertEqual(verdict, 'Unknown')

    def test_concrete_manifest_requires_the_native_member(self):
        import shift_verdict as kernel
        p = self.fixture.concrete_card()
        document = read_json(p)
        key = 'member'
        self.assertTrue(hasattr(kernel, 'ConcreteList'), 'the kernel must own native executions for the manifest')
        manifest = json.dumps({'candidates':[{'id':key, 'budget_work':24}]}).encode()
        scope = kernel.ConcreteList(manifest, {key: shift_check.digest(document)},
                                    dict(budget_work=24, witness_mode='first'))
        result = scope.run(key, document, p.parent, dict(budget_work=24, witness_mode='first'))
        for budget in (23, 25):
            other = kernel.ConcreteList(manifest, {key: shift_check.digest(document)},
                                        dict(budget_work=24, witness_mode='first'))
            with self.subTest(budget=budget), self.assertRaisesRegex(ValueError, 'remaining allowance'):
                other.run(key, document, p.parent, dict(budget_work=budget, witness_mode='first'))
        self.assertEqual(scope.verdict([{'id':key,'result':result}]), 'Found')
        for change in ('status','member','omission'):
            copied = deepcopy(result)
            replies = [{'id':key,'result':copied}]
            if change == 'status':
                copied['status'] = 'Refuted'
            elif change == 'member':
                replies[0]['id'] = 'another'
            else:
                replies = []
            with self.subTest(change=change), self.assertRaises(ValueError):
                scope.verdict(replies)

    def test_published_family_instance_pins_identify_its_bytes(self):
        req,base = self.fixture.complementary_stay()
        _, member = next(self.fixture.stay_whole_cards(req, base))
        out = self.root/'published-family'
        code, packet = self.call(family.main,['check',member,*self.fixture.family_args(req),'--out',out])
        self.assertIn(code,(0,1),packet)
        for row in packet['development'] + packet['held_out']:
            for field,name in [('evidence_sha256','evidence.json'),('concrete_sha256','card.json')]:
                self.assertEqual(row.get(field), fixtures.sha(out/row['artifacts']/name))

    def test_cell_replay_uses_pinned_bytes_and_meter(self):
        import shift_verdict as kernel
        manifest, _, options = self.fixture.wrong_value_list()
        entry = read_json(manifest)['candidates'][0]
        member = Path(entry['path'])
        document = read_json(member)
        out = self.root/'member-cert'
        result = family.check_path(member, out=out, **options)
        row = next(r for r in result['held_out'] if r['verdict'] == 'Refuted')
        dest = out/row['artifacts']
        opts = {k:v for k,v in options.items() if k not in ('development','held_out')}
        def replay(ledger, limit=None):
            return ledger.instance(document, member.parent, row['bindings'], dest, opts, limit)
        ledger = kernel.Replay()
        receipt = replay(ledger)
        self.assertEqual(ledger.work, receipt['evidence']['coverage']['work'])
        self.assertEqual(ledger.instances, 1)
        limited = kernel.Replay()
        try:
            replay(limited, limit=ledger.work-1)
        except ValueError as error:
            self.assertIsInstance(error, kernel.Unavailable)
            self.assertIn('budget-exhausted', str(error))
        else:
            self.fail('The replay exceeded its recorded work cap')
        self.assertEqual((limited.instances,limited.work), (0,0))
        for name in ['source.zal','evidence.json']:
            p = dest/name
            original = p.read_bytes()
            if name == 'source.zal':
                p.write_bytes(original+b'\n')
            else:
                changed = json.loads(original)
                changed['evidence']['coverage']['work'] -= 1
                p.write_text(json.dumps(changed))
            try:
                with self.subTest(name=name), self.assertRaisesRegex(ValueError,'instantiated card|replay mismatch'):
                    replay(kernel.Replay())
            finally:
                p.write_bytes(original)

    def test_refuted_fold_requires_the_published_headline(self):
        import shift_verdict as kernel
        req, base = self.fixture.complementary_stay(passing=False)
        for route, entry, path in self.routes(req,base):
            if entry != joint.main:
                continue
            out = self.root/('headline-' + route)
            code, result = self.call(entry, ['search',path,'--out',out])
            self.assertEqual(code, 1, result.get('reason'))
            proof = dict(result['refutation'], witness=None)
            try:
                status, _, _ = kernel.search(joint.admit(path), out, [], negative=[], headline=proof)
            except TypeError as error:
                self.fail('The kernel must check the published witness: ' + str(error))
            self.assertEqual(status, 'Unknown')

    def test_family_manifest_cannot_drop_an_entry(self):
        import shift_verdict as kernel
        manifest, _, _ = self.fixture.wrong_value_list()
        raw = manifest.read_bytes()
        prepared = [(entry, Path(entry['path']), Path(entry['path']).read_bytes(), None)
                    for entry in read_json(manifest)['candidates'][:-1]]
        try:
            kernel.family_list(raw, prepared, (), None, {}, self.root, {}, kernel.Replay())
        except (ValueError, TypeError, KeyError, IndexError) as error:
            self.assertIn('incomplete family manifest certificate',str(error))
        else:
            self.fail('An incomplete family manifest reached publication')

    def test_public_entries_refuse_changed_bytes_at_publication(self):
        import shift_verdict as kernel
        card = self.fixture.concrete_card()
        manifest = self.fixture.candidate_list(card)
        native = shift_check.check
        for label, subject in [('concrete', [card]), ('concrete-list', ['--candidates', manifest])]:
            args = ['shift-check', *subject, '--budget-work', 24, '--witness-mode', 'first']
            previous = self.root/('previous-' + label)
            self.assertEqual(self.call(cli.main, [*args,'--out',previous])[0], 0)
            for replay in (False,True):
                changed = previous/'evidence.json' if replay else card
                original = changed.read_bytes()
                def swap(*argv, **opts):
                    result = native(*argv, **opts)
                    changed.write_bytes(original+b'\n')
                    return result
                replay_args = ['--replay',changed] if replay else []
                try:
                    with self.subTest(entry=label,replay=replay), patch.object(shift_check,'check',swap):
                        dest = self.root/(label+str(replay))
                        code, packet = self.call(cli.main,[*args,*replay_args,'--out',dest])
                        self.assertEqual((code,packet['status']), (2,'refused'))
                        self.assertFalse(dest.exists())
                finally:
                    changed.write_bytes(original)
        req, base = self.fixture.complementary_stay()
        _, member = next(self.fixture.stay_whole_cards(req,base))
        one = self.fixture.write('published-list.json', {'schema': family.CANDIDATES, 'candidates': [
            {'id':'member', 'path':str(member), 'sha256':fixtures.sha(member)}]})
        args = self.fixture.family_args(req)
        calls = [(family.main, ['check',member,*args], 'family'),
                 (family.main, ['check','--candidates',one,*args], 'family-list')]
        calls.extend((entry, ['search',path], route+entry.__module__) for route,entry,path in self.routes(req,base))
        check_files = kernel.Replay.check_files
        for entry, argv, label in calls:
            edits = []
            def replace_pinned(ledger):
                receipt = next((p for p in ledger.pins if p.name=='evidence.json'),None)
                if receipt and not edits:
                    receipt.write_bytes(receipt.read_bytes()+b'\n')
                    edits.append(receipt)
                return check_files(ledger)
            with self.subTest(entry=label), patch.object(kernel.Replay,'check_files',replace_pinned):
                code, packet = self.call(entry,[*argv,'--out',self.root/('published-'+label)])
                self.assertTrue(edits)
                self.assertEqual(code, 2, packet['status'])
                self.assertIn(packet['status'], ('Unknown','refused'))
