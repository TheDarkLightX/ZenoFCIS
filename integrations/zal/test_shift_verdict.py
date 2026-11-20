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
import shift_verdict as kernel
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
                self.assertEqual((code,packet['status']), (0,'Found'))
                self.assertTrue(all(v['verdict']=='Found' for v in packet['replays'][0]['bindings'].values()))

    def test_late_receipt_replacement(self):
        manifest, _, options = self.fixture.wrong_value_list()
        original=kernel.Replay.check_files
        out=self.root/'list'
        def replace(ledger):
            paths=sorted(out.glob('*/development/0/evidence.json'))
            if len(paths)>1:
                paths[0].write_bytes(b'{}')
            original(ledger)
        with patch.object(kernel.Replay,'check_files',replace), self.assertRaisesRegex(ValueError,'changed'):
            family.candidates(manifest,out=out,**options)
        self.assertFalse((out/'result.json').exists())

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
            self.assertEqual((code,packet['status']),(1,'Refuted'))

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
        request,base=self.fixture.complementary_stay()
        route,entry,path=next(self.routes(request,base))
        original=shift_check._interpret_card
        def wrong(doc,**kw):
            result=original(doc,**kw)
            report=result['evidence_card']['evidence'].get('case_report') or {}
            if report.get('cases'):
                report['cases'][0]['case']='unregistered'
            return result
        with patch.object(shift_check,'_interpret_card',wrong):
            code,packet=self.call(entry,['search',path,'--out',self.root/'missing'])
            self.assertEqual((code,packet['status']),(0,'Found'))
            self.assertEqual(packet['enumeration']['status'],'Found')
            self.assertTrue(all(r['verdict']=='Found' for r in packet['replays'][0]['bindings'].values()))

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
        self.assertEqual((code,packet['status']),(1,'Refuted'))
        self.assertEqual(packet['enumeration']['designs_checked'],4)
        self.assertEqual(len(packet['enumeration']['witnesses']),4)
        self.assertEqual(packet['kernel_replay']['instances'],4)
        self.assertTrue(all(read_json(Path(w['evidence']))['evidence']['coverage']['work']<=measured
                            for w in packet['enumeration']['witnesses']))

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
                self.assertNotEqual(packet['status'],'Refuted')
                if code==0:
                    self.assertEqual(packet['replays'][0]['status'],'Found')
                    self.assertTrue(all(r['verdict']=='Found' for r in packet['replays'][0]['bindings'].values()))
                else:
                    self.assertEqual(code,2)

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

        for place in ('packet', 'receipt'):
            other = deepcopy(native)
            subject = other if place == 'packet' else other['evidence_card']['evidence']['membership']
            subject['candidate_sha256'] = '0' * 64
            refuse(other, options, 'another concrete card')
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
        native = shift_check._interpret_card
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
            with patch.object(shift_check, '_interpret_card', deliver):
                for entry, argv, name in calls:
                    with self.subTest(entry=name, fault=fault):
                        code, packet = self.call(entry, [*argv, '--out', self.root / (fault + '-' + name)])
                        if fault=='split' and argv[0]=='search':
                            self.assertEqual((code,packet['status']),(0,'Found'))
                            self.assertTrue(all(row['verdict']=='Found' for row in packet['replays'][0]['bindings'].values()))
                        else:
                            self.assertEqual(code,2,packet.get('status'))
                            self.assertIn(packet['status'],('Unknown','refused'))

    def test_card_witness_and_budget_are_replayed_before_family_publication(self):
        request,base=self.fixture.complementary_stay()
        _,member=next(self.fixture.stay_whole_cards(request,base))
        out=self.root/'checked'
        code,result=self.call(family.main,['check',member,*self.fixture.family_args(request),'--out',out])
        self.assertEqual(code,1)
        for row in result['development']+result['held_out']:
            evidence=read_json(out/row['artifacts']/'evidence.json')
            self.assertEqual(row['work'],evidence['evidence']['coverage']['work'])
            self.assertEqual(row['witnesses'],evidence['evidence']['witnesses'])
            self.assertEqual(row['concrete_sha256'],fixtures.sha(out/row['artifacts']/'card.json'))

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
        request,base=self.fixture.complementary_stay(passing=False)
        for route,engine,_,path in self.fixture.stay_routes(request,base):
            out=self.root/('coverage-'+route)
            result=engine.search_path(path,out=out)
            expected=4 if route=='fixed' else 16
            witnesses=result['enumeration']['witnesses']
            self.assertEqual(len(witnesses),expected)
            self.assertEqual(len({joint.canonical(w['selection']) for w in witnesses}),expected)
            self.assertEqual(set(w['design'] for w in witnesses),set(range(expected)))
            for w in witnesses:
                self.assertIn(w['witness'],kernel.counterexamples(read_json(Path(w['evidence']))))

    def test_concrete_manifest_requires_the_native_member(self):
        card=self.fixture.concrete_card()
        path=self.fixture.candidate_list(card)
        m=read_json(path)
        m['candidates'][0]['sha256']=fixtures.sha(card)
        self.fixture.write(path.name,m)
        for cap in (1,m['candidates'][0]['budget_work']):
            packet=shift_check.candidates(path,budget_work=cap,witness_mode='first')
            native=shift_check.check_path(card,budget_work=cap,witness_mode='first')
            self.assertEqual(packet['candidates'][0]['result'],native)
            self.assertLessEqual(packet['evidence_card']['evidence']['coverage']['work'],cap)
        card.write_bytes(card.read_bytes()+b' ')
        with self.assertRaisesRegex(ValueError,'digest'):
            shift_check.candidates(path,budget_work=24)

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
        path=self.fixture.counter(strength='sound-for-no')
        out=self.root/'one'
        v=kernel.prepare_search(path)
        row=v.candidate(out,['t000','t000'])
        measured=sum(read_json(Path(r['evidence']))['evidence']['coverage']['work'] for r in row['receipts'])
        self.assertEqual(v.ledger.costs(),dict(instances=2,verification_work=measured))
        file=Path(row['receipts'][0]['evidence']).with_name('source.zal')
        file.write_bytes(file.read_bytes()+b' ')
        with self.assertRaisesRegex(ValueError,'changed'):
            v.publish(out)

    def test_refuted_fold_requires_the_published_headline(self):
        req,base=self.fixture.complementary_stay(passing=False)
        for route,engine,_,path in self.fixture.stay_routes(req,base):
            out=self.root/route
            packet=engine.search_path(path,out=out)
            self.assertEqual(packet['status'],'Refuted')
            self.assertEqual(packet['refutation'],packet['enumeration']['witnesses'][0])
            self.assertIn(packet['refutation']['witness'],kernel.counterexamples(read_json(Path(packet['refutation']['evidence']))))

    def test_family_manifest_cannot_drop_an_entry(self):
        manifest,_,options=self.fixture.wrong_value_list()
        out=self.root/'members'
        registered=read_json(manifest)['candidates']
        result=family.candidates(manifest,out=out,**options)
        self.assertEqual([r['id'] for r in result['candidates']],[r['id'] for r in registered])
        for row,ref in zip(result['candidates'],registered,strict=True):
            self.assertEqual(row['sha256'],ref['sha256'])
            self.assertEqual(row['result'],read_json(out/row['artifacts']/'result.json'))

    def test_public_entries_refuse_changed_bytes_at_publication(self):
        import shift_verdict as kernel
        card = self.fixture.concrete_card()
        manifest = self.fixture.candidate_list(card)
        native = shift_check._interpret_card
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
                    with self.subTest(entry=label,replay=replay), patch.object(shift_check,'_interpret_card',swap):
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
