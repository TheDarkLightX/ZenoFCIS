"""Verdict boundary controls. Deliver real results from a different native call."""
from contextlib import redirect_stderr, redirect_stdout
from copy import deepcopy
from io import StringIO
import json
from pathlib import Path
import unittest
from unittest.mock import patch

import run
import shift_check
import shift_family as family
import shift_joint as joint
import test_shift_adoption as fixtures
from finite_evidence import read_json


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
            return self.call(run.main, ['shift-check', *subject, '--budget-work', 24,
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
                    options['budget_work'] = request['budget_work']['value']
                    if change == 'machine_row_allowance':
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
        # Replace one native cell in the certificate after the route has folded it.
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
                rows[-1] = json.dumps(row)
                ledger.write_text('\n'.join(rows) + '\n')
                return result
            with self.subTest(route=route, entry=entry.__module__), patch.object(shift_check,'replay_path',changed):
                code, packet = self.call(entry, ['search',path,'--out',out])
                self.assertEqual((code,packet['status']), (2,'Unknown'))
                self.assertIsNone(packet['evaluation'])
