"""Tests committed before checker-decided reasons; all verdicts use production ZAL."""
from copy import deepcopy
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import shift_check as judge
from finite_evidence import read_json
from test_shift_check import BUDGET, FIXTURES, expr, problem
from test_shift_fibres import generated, expression_nodes
from zal_notation.core import canonical, digest


def report(document, base='.', budget=BUDGET):
    return judge.check(document, base=base, budget_work=budget, witness_mode='reasons')


def records(result, kind=None):
    from shift_reason_spec import expand_report
    rows = expand_report(result['evidence_card']['evidence']['reason_report'])
    return [r for r in rows if kind is None or r['kind'] == kind]


def reseal(record):
    record['certificate_sha256'] = digest(record['certificate'])
    record['id'] = digest({k: v for k, v in record.items() if k != 'id'})
    return record


def coordinate_control(root):
    """Named coordinate tuple, represented by the problem-card record type."""
    source = problem(['eq', ['var', 'y'], ['if', ['lt', ['get', ['var', 'x'], ['const', 'u']],
                   ['const', 2]], ['const', 1], ['const', 0]]],
                     input_type='{u: int 0..=2, v: int 0..=2}')
    target = problem(['eq', ['var', 'y'], ['const', 0]], input_type='int 0..=0')
    document = {'schema': judge.PROFILE, 'encoder': expr(['const', 0]),
                'decoder': {'interface': "g: Y' -> Y", 'program': expr(['var', 'z'])},
                'strength': 'exact', 'required': ['nonvacuity'],
                'semantic_bound': {'steps': BUDGET, 'reason': 'QA caller allowance'}}
    for side, card in (('source', source), ('target', target)):
        card['semantic_bound'] = {'steps': expression_nodes(card['predicate']['expression']),
                                  'reason': 'Exact eager scalar predicate node count'}
        text = canonical(card)
        path = Path(root) / (side + '.json')
        path.write_text(text)
        from finite_evidence import sha
        document[side] = {'kind': 'problem-card', 'path': str(path), 'sha256': sha(text.encode())}
    return document


class CertificateTests(unittest.TestCase):
    def setUp(self):
        import shift_reason_check as checker
        import shift_reason_store as store
        self.checker, self.store = checker, store
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.document = generated(self.root)
        self.result = report(self.document)

    def validate(self, row):
        return self.checker.validate(row, budget_work=BUDGET)

    def refuse(self, row, name):
        path = self.root / 'reasons.jsonl'
        before = path.read_bytes() if path.exists() else None
        with self.assertRaisesRegex(ValueError, name):
            self.store.admit(path, row, budget_work=BUDGET)
        self.assertEqual(path.read_bytes() if path.exists() else None, before)

    def test_k1_replayed_and_forged_point_refused(self):
        row = records(self.result, 'K1')[0]
        self.assertEqual(self.validate(row), row)
        forged = deepcopy(row)
        forged['certificate']['witness']['input'] = 9
        self.refuse(reseal(forged), 'K1-witness')

    def test_k2_minimal_core_and_nonempty_intersection_forgery(self):
        cores = records(self.result, 'K2')
        self.assertTrue(any(len(r['certificate']['members']) == 3 for r in cores))
        for row in cores:
            self.assertEqual(self.validate(row), row)
            self.assertTrue(all(d['options'] for d in row['certificate']['without_each']))
        row = deepcopy(cores[0])
        member = deepcopy(row['certificate']['members'][0])
        row['certificate']['members'] = [member]
        row['certificate']['without_each'] = [{'input': member['input'], 'options': [[0], [1], [2], []]}]
        self.refuse(reseal(row), 'K2-nonempty-intersection')

    def test_k3_exhausts_single_answers_and_the_permitted_empty_option(self):
        document = generated(self.root / 'obstruction', sets=(set(), {0}), encoding=(0, 1))
        rows = records(report(document), 'K3')
        self.assertEqual([r['certificate']['input'] for r in rows], [0])
        self.validate(rows[0])
        forged = deepcopy(rows[0]); forged['certificate']['input'] = 1
        self.refuse(reseal(forged), 'K3-option-passes')
        document['strength'] = 'sound-for-yes'; document['required'] = []
        result = report(document)
        self.assertFalse(records(result, 'K2'))
        self.assertFalse(records(result, 'K3'))

    def test_k4_box_contains_only_failures_and_faces_have_passing_blockers(self):
        result = report(coordinate_control(self.root))
        row = records(result, 'K4')[0]
        certificate = row['certificate']
        self.assertEqual(certificate['coordinates'], ['u', 'v'])
        self.assertEqual(certificate['box'], [[0, 1], [0, 2]])
        self.assertEqual(certificate['size'], 6)
        self.assertEqual(len(certificate['faces']), 1)
        self.validate(row)
        forged = deepcopy(row); forged['certificate']['box'][0][1] = 2
        forged['certificate']['size'] = 9
        self.refuse(reseal(forged), 'K4-passing-input')

    def test_k4_non_coordinate_domain_is_named(self):
        info = self.result['evidence_card']['evidence']['reason_report']['k4']
        self.assertEqual(info['reason'], 'K4-requires-coordinate-tuples')
        self.assertFalse(records(self.result, 'K4'))

    def test_each_scope_field_forgery_refused_without_writing(self):
        row = records(self.result, 'K2')[0]
        for field in row['scope']:
            with self.subTest(field=field):
                forged = deepcopy(row); forged['scope'][field] = 'forged'
                self.refuse(reseal(forged), 'scope mismatch: ' + field)

    def test_validator_is_independent_of_producer_search(self):
        import shift_reasons
        for row in records(self.result):
            with patch.object(shift_reasons, 'build', side_effect=AssertionError('producer called')), \
                 patch.object(shift_reasons, 'minimal_core', side_effect=AssertionError('core producer called')), \
                 patch.object(shift_reasons, 'grow_box', side_effect=AssertionError('region producer called')):
                self.assertEqual(self.validate(row), row)

    def test_free_text_and_edited_certificate_byte_are_refused(self):
        row = deepcopy(records(self.result, 'K1')[0]); row['text'] = 'a model invented this reason'
        self.refuse(row, 'free-text')
        row = deepcopy(records(self.result, 'K1')[0])
        row['certificate']['witness']['input'] += 1
        self.refuse(row, 'certificate-digest')

    def test_report_and_validation_do_not_alias_inputs_or_other_results(self):
        initial = canonical(self.document)
        row = records(self.result)[0]
        checked = self.validate(row); checked['scope']['card_id'] = 'changed'
        self.assertNotEqual(row['scope']['card_id'], 'changed')
        self.assertEqual(canonical(self.document), initial)


class StoreTests(CertificateTests):
    def test_store_rechecks_before_any_append(self):
        row = deepcopy(records(self.result, 'K2')[0])
        row['certificate']['members'] = [row['certificate']['members'][0]]
        self.refuse(reseal(row), 'K2-nonempty-intersection')

    def test_append_only_subsumption_and_frozen_endpoints_survive_source_edits(self):
        path = self.root / 'store.jsonl'
        core = records(self.result, 'K2')[0]
        self.store.admit(path, core, budget_work=BUDGET)
        prefix = path.read_bytes()
        self.store.admit(path, core, budget_work=BUDGET)
        self.assertTrue(path.read_bytes().startswith(prefix))
        (self.root / 'target.json').write_text('{}')
        view = self.store.view(path, budget_work=BUDGET)
        self.assertEqual(view['raw_cores'], 2)
        self.assertEqual(len([r for r in view['records'] if r['kind'] == 'K2']), 1)
        self.assertEqual(self.validate(core), core)

    def test_soft_is_proposed_and_never_returned_as_a_reason_or_prunes(self):
        path = self.root / 'store.jsonl'
        soft = {'schema': 'zal/shift-reason/1', 'kind': 'soft', 'status': 'proposed',
                'problem': 'fixture', 'idea': 'maybe every encoder fails', 'representation': 'finite expression',
                'blocking': 'model explanation', 'revisit_triggers': ['new decoder']}
        self.store.admit(path, soft, budget_work=BUDGET)
        self.assertEqual(self.store.retrieve(path, self.document, base='.', budget_work=BUDGET)['reasons'], [])
        self.assertIsNone(self.store.prefilter(path, self.document, base='.', budget_work=BUDGET, enabled=True))
        bad = deepcopy(soft); bad['status'] = 'hard'
        self.refuse(bad, 'soft-must-be-proposed')

    def test_external_file_forgery_is_refused_on_read_export_and_prefilter(self):
        path = self.root / 'store.jsonl'
        row = deepcopy(records(self.result, 'K2')[0]); row['certificate']['members'] = [row['certificate']['members'][0]]
        path.write_text(canonical(reseal(row)) + '\n')
        operations = [lambda: self.store.view(path, budget_work=BUDGET),
                      lambda: self.store.export(path, budget_work=BUDGET),
                      lambda: self.store.retrieve(path, self.document, base='.', budget_work=BUDGET),
                      lambda: self.store.prefilter(path, self.document, base='.', budget_work=BUDGET, enabled=True)]
        for operation in operations:
            with self.assertRaisesRegex(ValueError, 'K2-nonempty-intersection'):
                operation()

    def test_prefilter_is_opt_in_scope_exact_and_full_judge_refutes(self):
        path = self.root / 'store.jsonl'
        for row in records(self.result, 'K2'):
            self.store.admit(path, row, budget_work=BUDGET)
        before = path.read_bytes()
        self.assertIsNone(self.store.prefilter(path, self.document, base='.', budget_work=BUDGET))
        self.assertEqual(before, path.read_bytes())
        hit = self.store.prefilter(path, self.document, base='.', budget_work=BUDGET, enabled=True)
        self.assertEqual(hit['status'], 'Refuted')
        self.assertEqual(judge.check(self.document, budget_work=BUDGET, witness_mode='first')['status'], 'Refuted')
        changed = deepcopy(self.document); changed['decoder']['program'] = expr(['const', 0])
        self.assertIsNone(self.store.prefilter(path, changed, base='.', budget_work=BUDGET, enabled=True))
        retrieved = self.store.retrieve(path, changed, base='.', budget_work=BUDGET)
        self.assertTrue(all(r['reason'] == 'out of scope: decoder_id' for r in retrieved['out_of_scope']))
        self.assertTrue(path.read_bytes().startswith(before))

    def test_hit_counts_only_change_order(self):
        path = self.root / 'store.jsonl'
        for row in records(self.result, 'K2'):
            self.store.admit(path, row, budget_work=BUDGET)
        first = self.store.prefilter(path, self.document, base='.', budget_work=BUDGET, enabled=True)
        second = self.store.prefilter(path, self.document, base='.', budget_work=BUDGET, enabled=True)
        self.assertEqual(first['reason_id'], second['reason_id'])
        self.assertEqual(second['ordering_weight'], 1)
        self.assertEqual(self.store.view(path, budget_work=BUDGET)['ordering_weights'][first['reason_id']], 2)

    def test_renderer_uses_certificate_never_record_text(self):
        from shift_reason_spec import render
        row = records(self.result, 'K2')[0]
        expected = render(row)
        forged = deepcopy(row); forged['text'] = 'invented'
        self.assertEqual(render(forged), expected)
        self.assertIn(canonical(row['certificate']), expected)

    def test_negative_memory_export_is_accepted(self):
        path = self.root / 'store.jsonl'
        for row in records(self.result):
            self.store.admit(path, row, budget_work=BUDGET)
        exported = self.store.export(path, budget_work=BUDGET)
        self.assertEqual({r['kind'] for r in exported}, {'counterexample', 'impossibility'})
        for row in exported:
            self.assertEqual(row['verdict']['certificate_status'], 'finite-checked')
            self.assertTrue(row['scope']['card_sha256'])
        target = self.root / 'export.json'; target.write_text(canonical(exported))
        helper = Path.home() / '.claude/skills/negative-memory/nm.py'
        if helper.exists():
            done = subprocess.run([sys.executable, '-I', '-B', str(helper), 'add', str(target)],
                                  env={**os.environ, 'NM_STORE': str(self.root / 'nm.jsonl')}, capture_output=True)
            self.assertEqual(done.returncode, 0, done.stderr)


class FeedbackTests(unittest.TestCase):
    def test_first_witness_verdict_and_work_preserved_and_replay(self):
        with tempfile.TemporaryDirectory() as root:
            document = generated(Path(root))
            first = judge.check(document, budget_work=BUDGET, witness_mode='first')
            richer = report(document)
            self.assertEqual(richer['status'], first['status'])
            self.assertEqual(richer['failures'], first['failures'])
            a = first['evidence_card']['evidence']['coverage']; b = richer['evidence_card']['evidence']['coverage']
            self.assertEqual(a['work'], b['work']); self.assertLessEqual(b['witness_work'], BUDGET)
            self.assertEqual(b['total_work'], b['work'] + b['witness_work'])
            self.assertEqual(judge.replay(document, richer['evidence_card'], budget_work=BUDGET,
                                         witness_mode='reasons'), richer)
            forged = deepcopy(richer['evidence_card']); forged['evidence']['reason_report']['records'][0]['kind'] = 'K3'
            with self.assertRaisesRegex(ValueError, 'replay mismatch'):
                judge.replay(document, forged, budget_work=BUDGET, witness_mode='reasons')

    def test_every_budget_boundary_retains_verdict_and_withholds_incomplete_reasons(self):
        document = read_json(FIXTURES / 'T3.json')
        full = judge.check(document, base=FIXTURES, budget_work=BUDGET, witness_mode='first')
        work = full['evidence_card']['evidence']['coverage']['work']
        for budget in range(work + 1):
            first = judge.check(document, base=FIXTURES, budget_work=budget, witness_mode='first')
            result = report(document, FIXTURES, budget)
            self.assertEqual(first['status'], result['status'])
            self.assertEqual(first['failures'], result['failures'])
            detail = result['evidence_card']['evidence']
            self.assertLessEqual(detail['coverage']['witness_work'], budget)
            if not detail['coverage']['completed']:
                self.assertFalse(detail['reason_report']['completed'])
                self.assertFalse(detail['reason_report'].get('records'))

    def test_exchange_uses_framed_allowance_notice_then_first_fallback(self):
        import shift_reasons
        with tempfile.TemporaryDirectory() as root:
            document = generated(Path(root)); first = judge.check(document, budget_work=BUDGET, witness_mode='first')
            result = report(document)
            self.assertEqual(shift_reasons.exchange(result, first), result)
            with patch.object(shift_reasons, 'fits', side_effect=[False, True]):
                notice = shift_reasons.exchange(deepcopy(result), first)
                self.assertEqual(notice['evidence_card']['evidence']['reason_report']['reason'], 'report-exceeds-exchange-bound')
            with patch.object(shift_reasons, 'fits', return_value=False):
                self.assertEqual(shift_reasons.exchange(deepcopy(result), first), first)


class RemainingContractTests(CertificateTests):
    def test_build_change_keeps_history_and_reports_out_of_scope(self):
        path = self.root / 'build.jsonl'
        row = records(self.result, 'K2')[0]
        self.store.admit(path, row, budget_work=BUDGET)
        before = path.read_bytes()
        with patch.object(judge, 'identity', return_value='changed-build'):
            reply = self.store.retrieve(path, self.document, base='.', budget_work=BUDGET)
            self.assertEqual(reply['reasons'], [])
            self.assertEqual(reply['out_of_scope'][0]['reason'], 'out of scope: judge_build')
            self.assertIsNone(self.store.prefilter(path, self.document, base='.', budget_work=BUDGET, enabled=True))
        self.assertEqual(path.read_bytes(), before)

    def test_malformed_edited_face_blocker_and_nonmaximal_region_refused(self):
        row = records(report(coordinate_control(self.root)), 'K4')[0]
        forged = deepcopy(row)
        forged['certificate']['faces'][0]['input']['u'] = 0
        self.refuse(reseal(forged), 'K4-face')
        forged = deepcopy(row)
        forged['certificate']['box'][0][1] = 0
        forged['certificate']['size'] = 3
        forged['certificate']['faces'][0]['input']['u'] = 1
        self.refuse(reseal(forged), 'K4-face-not-blocked')

    def test_cli_add_retrieve_export_rejects_forgery_and_preserves_files(self):
        import shift_reason_store
        from contextlib import redirect_stdout, redirect_stderr
        import io
        path = self.root / 'cli.jsonl'
        rows = records(self.result)
        incoming = self.root / 'incoming.json'
        incoming.write_text(canonical({'records': rows}))
        card = self.root / 'shift.json'; card.write_text(canonical(self.document))
        def call(args):
            output, errors = io.StringIO(), io.StringIO()
            with redirect_stdout(output), redirect_stderr(errors):
                code = shift_reason_store.cli([*args, '--store', str(path), '--budget-work', str(BUDGET)])
            return code, output.getvalue(), errors.getvalue()
        self.assertEqual(call(['add', '--record', str(incoming)])[0], 0)
        self.assertIn('K2:', call(['retrieve', '--card', str(card)])[1])
        self.assertIn('impossibility', call(['export'])[1])
        self.assertEqual(call(['prefilter', '--card', str(card)])[1].strip(), 'null')
        self.assertEqual(call(['prefilter', '--card', str(card), '--enable-prefilter'])[0], 1)
        before = path.read_bytes()
        forged = deepcopy(rows[0]); forged['text'] = 'invented'
        incoming.write_text(canonical(forged))
        status, output, error = call(['add', '--record', str(incoming)])
        self.assertEqual(status, 2); self.assertIn('free-text', error)
        self.assertEqual(before, path.read_bytes())

    def test_candidate_list_reasons_share_one_allowance_and_replay(self):
        from finite_evidence import sha
        paths = []
        for i in range(2):  # two children expose independent allowance renewal
            path = self.root / ('shift' + str(i) + '.json')
            path.write_text(canonical(self.document)); paths.append(path)
        manifest = self.root / 'list.json'
        manifest.write_text(canonical({'schema': 'zal/shift-candidates/1', 'candidates': [
            {'id': 'c' + str(i), 'path': str(path), 'budget_work': BUDGET}
            for i, path in enumerate(paths)]}))
        first = judge.candidates(manifest, budget_work=BUDGET, witness_mode='first')
        richer = judge.candidates(manifest, budget_work=BUDGET, witness_mode='reasons')
        self.assertEqual(richer['status'], first['status'])
        self.assertEqual(richer['evidence_card']['evidence']['coverage']['work'],
                         first['evidence_card']['evidence']['coverage']['work'])
        self.assertLessEqual(richer['evidence_card']['evidence']['coverage']['witness_work'], BUDGET)
        evidence = self.root / 'evidence.json'; evidence.write_text(canonical(richer['evidence_card']))
        self.assertEqual(judge.replay_path(manifest, evidence, budget_work=BUDGET,
                                          witness_mode='reasons', candidate_scope=True), richer)


class WriterAndFramingTests(CertificateTests):
    def test_lowest_store_writer_cannot_bypass_rechecking(self):
        path = self.root / 'writer.jsonl'
        row = deepcopy(records(self.result, 'K2')[0])
        member = row['certificate']['members'][0]
        row['certificate']['members'] = [member]
        row['certificate']['without_each'] = [{'input': member['input'], 'options': [[0], [1], [2], []]}]
        session = self.store.Session(path, budget_work=BUDGET)
        with self.assertRaisesRegex(ValueError, 'K2-nonempty-intersection'):
            session._append([reseal(row)])
        self.assertFalse(path.exists())

    def test_external_edit_requires_reopen_before_append(self):
        path = self.root / 'writer.jsonl'
        session = self.store.Session(path, budget_work=BUDGET)
        row = records(self.result)[0]
        session.admit(row)
        path.write_bytes(path.read_bytes() + b'\n')
        with self.assertRaisesRegex(ValueError, 'reason-store-changed'):
            session.admit(row)

    def test_real_framed_boundary_keeps_verdict_for_card_and_list(self):
        from test_shift_repair import NearBound, ArtifactFramingTests
        from zal_notation.core import MAX_BYTES
        reader = ArtifactFramingTests()
        for listed in (False, True):
            with tempfile.TemporaryDirectory() as root:
                control = NearBound(root, listed)
                path = control.materialize(control.padding_for(0))
                first = control.run(path, budget_work=BUDGET)
                richer = control.run(path, budget_work=BUDGET, witness_mode='reasons')
                self.assertEqual(richer['status'], first['status'])
                detail = richer['evidence_card']['evidence']
                self.assertEqual(detail['witness_policy']['mode'], 'reasons')
                self.assertEqual(detail['witness_fallback']['reason'], 'report-exceeds-exchange-bound')
                self.assertEqual(detail['witnesses'], first['evidence_card']['evidence']['witnesses'])
                code, docs = reader.read_back(control, path, ('--witness-mode', 'reasons'))
                if control.file_bytes(richer) <= MAX_BYTES:
                    self.assertEqual(code, 1)
                    self.assertEqual(docs['result.json'], richer)
                else:
                    self.assertEqual(code, 2)

class CompactTransportTests(CertificateTests):
    def test_feedback_shares_one_frozen_context_and_expands_exact_records(self):
        from shift_reason_spec import expand_report
        detail = self.result['evidence_card']['evidence']['reason_report']
        self.assertNotIn('context', detail)
        self.assertTrue(all('frozen' in row and 'candidate' in row for row in detail['records']))
        for row in expand_report(detail):
            self.assertEqual(self.validate(row), row)

    def test_store_shares_context_but_rechecks_every_certificate_on_reopen(self):
        path = self.root / 'compact.jsonl'
        rows = records(self.result)
        session = self.store.Session(path, budget_work=BUDGET)
        session.admit_many(rows)
        text = path.read_text()
        self.assertNotIn('"schema":"zal/shift-reason-context/1"', text)
        self.assertEqual(len(self.store.view(path, budget_work=BUDGET)['records']), len(rows))
        def refused(row):
            raise ValueError('rechecked')
        refused.many = refused
        with patch.object(self.checker, 'new_validator', return_value=refused):
            with self.assertRaisesRegex(ValueError, 'rechecked'):
                self.store.view(path, budget_work=BUDGET)

    def test_a_changed_shared_context_is_refused_on_read(self):
        path = self.root / 'compact.jsonl'
        self.store.admit(path, records(self.result, 'K2')[0], budget_work=BUDGET)
        from shift_reason_spec import split_record
        row = records(self.result, 'K2')[0]
        common, compact = split_record(row)
        context_row = {'schema': self.store.CONTEXT, **common}
        context_row['id'] = digest(context_row)
        path.write_text(canonical(context_row)+'\n'+canonical({'schema':self.store.ENTRY,
                        'context_id':context_row['id'], 'record':compact})+'\n')
        self.assertEqual(self.store.view(path, budget_work=BUDGET)['records'], [row])
        text = path.read_text()
        path.write_text(text.replace('"candidate_sha256":"', '"candidate_sha256":"f', 1))
        with self.assertRaisesRegex(ValueError, 'reason-context-digest'):
            self.store.view(path, budget_work=BUDGET)


class RetrievalOrderTests(CertificateTests):
    def test_a_later_core_moves_first_after_it_refutes_an_earlier_candidate(self):
        path = self.root / 'order.jsonl'
        cores = records(self.result, 'K2')
        self.assertGreaterEqual(len(cores), 2)
        session = self.store.Session(path, budget_work=BUDGET)
        session.admit_many(cores)
        other = deepcopy(self.document)
        other['encoder'] = expr(['if', ['lt', ['var', 'x'], ['const', 3]], ['var', 'x'], ['const', 3]])
        hit = session.prefilter(other, base='.', budget_work=BUDGET, enabled=True)
        self.assertEqual(hit['reason_id'], cores[1]['id'])
        again = session.prefilter(self.document, base='.', budget_work=BUDGET, enabled=True)
        self.assertEqual(again['reason_id'], cores[1]['id'])
        self.assertEqual(again['ordering_weight'], 1)

    def test_k3_alone_refutes_and_the_full_judge_agrees(self):
        path = self.root / 'k3.jsonl'
        document = generated(self.root / 'k3', sets=(set(), {0}), encoding=(0, 1))
        reason = records(report(document), 'K3')[0]
        self.store.admit(path, reason, budget_work=BUDGET)
        document['encoder'] = expr(['const', 1])
        hit = self.store.prefilter(path, document, base='.', budget_work=BUDGET, enabled=True)
        self.assertEqual(hit['status'], 'Refuted')
        self.assertEqual(judge.check(document, budget_work=BUDGET, witness_mode='first')['status'], 'Refuted')


class ShippedReasonTests(unittest.TestCase):
    def test_every_shipped_card_or_list_preserves_verdict_and_admits_emitted_certificates(self):
        from test_shift_witness import shipped_shifts
        from shift_reason_spec import expand_report
        from shift_reason_check import new_validator
        check = new_validator(budget_work=BUDGET)
        for path, schema in shipped_shifts():
            function = judge.candidates if schema == 'zal/shift-candidates/1' else judge.check_path
            try:
                first = function(path, budget_work=BUDGET, witness_mode='first')
            except ValueError as refusal:
                with self.assertRaisesRegex(ValueError, __import__('re').escape(str(refusal))):
                    function(path, budget_work=BUDGET, witness_mode='reasons')
                continue
            richer = function(path, budget_work=BUDGET, witness_mode='reasons')
            self.assertEqual(first['status'], richer['status'], path)
            children = ([r['result'] for r in richer['candidates']] if 'candidates' in richer else [richer])
            for child in children:
                for row in expand_report(child['evidence_card']['evidence'].get('reason_report', {})):
                    self.assertEqual(check(row), row, path)


class ExportReplayTests(CertificateTests):
    def test_export_carries_the_exact_record_and_rechecks_from_stdin(self):
        path = self.root / 'export-replay.jsonl'
        self.store.admit(path, records(self.result, 'K2')[0], budget_work=BUDGET)
        row = self.store.export(path, budget_work=BUDGET)[0]
        self.assertEqual(row['zal_record']['scope'], row['scope'])
        script = Path(__file__).with_name('shift_reason_check.py')
        command = [sys.executable, '-B', str(script), '--record', '-', '--budget-work', str(BUDGET)]
        good = subprocess.run(command, input=canonical(row).encode(), capture_output=True)
        self.assertEqual(good.returncode, 0, good.stderr)
        forged = deepcopy(row); forged['certificate']['intersection'] = [[0]]
        bad = subprocess.run(command, input=canonical(forged).encode(), capture_output=True)
        self.assertEqual(bad.returncode, 2)
        self.assertIn(b'negative-memory-certificate-mismatch', bad.stderr)


class ReasonMeterTests(unittest.TestCase):
    def test_completed_report_accounts_for_selection_and_every_report_stage(self):
        with tempfile.TemporaryDirectory() as root:
            result = report(coordinate_control(root))
            detail = result['evidence_card']['evidence']
            meter = detail['reason_report']['work']
            from shift_witness import FAILURE_OBLIGATIONS
            selection = len(FAILURE_OBLIGATIONS) * (detail['coverage']['visited_inputs'] + 1)
            self.assertEqual(detail['coverage']['witness_work'], selection + sum(meter.values()))
            self.assertTrue(all(type(v) is int and v > 0 for v in meter.values()))
            self.assertIn('regions', meter)


class AdmissionAtomicityTests(CertificateTests):
    def test_full_record_serialization_refusal_happens_before_file_creation(self):
        path = self.root / 'serialization.jsonl'
        row = records(self.result)[0]
        from shift_reason_spec import RECORD_FIELDS
        def bounded(value):
            if type(value) is dict and set(value) == RECORD_FIELDS:
                raise ValueError('full-record-serialization-refused')
            return canonical(value)
        with patch.object(self.store, 'canonical', side_effect=bounded):
            with self.assertRaisesRegex(ValueError, 'full-record-serialization-refused'):
                self.store.admit(path, row, budget_work=BUDGET)
        self.assertFalse(path.exists())

class BatchValidatorTests(CertificateTests):
    def test_batch_prepares_each_certificate_and_rechecks_its_semantics(self):
        import shift_reason_spec
        proposed = records(self.result)
        validator = self.checker.new_validator(budget_work=BUDGET)
        with patch.object(shift_reason_spec, 'context', wraps=shift_reason_spec.context) as prepare:
            self.assertEqual(validator.many(proposed), proposed)
            self.assertEqual(prepare.call_count, len(proposed))
        forged = deepcopy(proposed)
        row = next(r for r in forged if r['kind'] == 'K2')
        member = row['certificate']['members'][0]
        row['certificate']['members'] = [member]
        row['certificate']['without_each'] = [{'input': member['input'], 'options': [[0], [1], [2], []]}]
        reseal(row)
        with self.assertRaisesRegex(ValueError, 'K2-nonempty-intersection'):
            validator.many(forged)

    def test_batch_refuses_source_drift_before_releasing_checked_records(self):
        proposed = records(self.result)
        validator = self.checker.new_validator(budget_work=BUDGET)
        validator.many(proposed)
        original = judge.identity
        completed = []
        check_record = self.checker._check
        def checked(*args, **kwargs):
            result = check_record(*args, **kwargs)
            completed.append(result['id'])
            return result
        def changing(*, witness_mode='first'):
            result = original(witness_mode=witness_mode)
            if len(completed) == len(proposed):
                raise ValueError('source-drift-control')
            return result
        with patch.object(judge, 'identity', side_effect=changing), \
             patch.object(self.checker, '_check', side_effect=checked):
            with self.assertRaisesRegex(ValueError, 'source-drift-control'):
                validator.many(proposed)


class FiniteCoordinateTests(unittest.TestCase):
    def test_boolean_and_negative_coordinates_use_declared_domain_intervals(self):
        from finite_evidence import sha
        from shift_reason_spec import expand_report
        from shift_reason_check import validate
        with tempfile.TemporaryDirectory() as root:
            root = Path(root)
            document = coordinate_control(root)
            source = read_json(root / 'source.json')
            source['types']['Input'] = '{u: int -1..=1, v: bool}'
            source['predicate'] = expr(['eq', ['var', 'y'], ['if',
                ['lt', ['get', ['var', 'x'], ['const', 'u']], ['const', 1]], ['const', 1], ['const', 0]]])
            source['semantic_bound']['steps'] = expression_nodes(source['predicate']['expression'])
            raw = canonical(source).encode()
            (root / 'source.json').write_bytes(raw); document['source']['sha256'] = sha(raw)
            result = report(document)
            rows = [r for r in expand_report(result['evidence_card']['evidence']['reason_report']) if r['kind'] == 'K4']
            self.assertTrue(rows)
            cert = rows[0]['certificate']
            self.assertEqual(cert['coordinate_values'], [[-1, 0, 1], [False, True]])
            self.assertEqual(cert['box'], [[-1, 0], [False, True]])
            self.assertEqual(cert['size'], 4)
            self.assertEqual(validate(rows[0], budget_work=BUDGET), rows[0])

class CommandStreamingTests(CertificateTests):
    def cli(self, args):
        from contextlib import redirect_stdout, redirect_stderr
        import io
        output, errors = io.StringIO(), io.StringIO()
        with redirect_stdout(output), redirect_stderr(errors):
            code = self.store.cli(args)
        return code, output.getvalue(), errors.getvalue()

    def test_add_preflights_its_receipt_before_appending(self):
        path = self.root / 'receipt.jsonl'
        incoming = self.root / 'incoming.json'
        incoming.write_text(canonical(records(self.result)[0]))
        original = self.store.exchange_text
        def refuse_receipt(value):
            if type(value) is dict and 'admitted' in value:
                raise ValueError('receipt-exceeds-exchange-bound')
            return original(value)
        with patch.object(self.store, 'exchange_text', side_effect=refuse_receipt):
            code, out, error = self.cli(['add', '--record', str(incoming), '--store', str(path),
                                         '--budget-work', str(BUDGET)])
        self.assertEqual(code, 2)
        self.assertIn('receipt-exceeds-exchange-bound', error)
        self.assertFalse(path.exists())

    def test_view_and_export_do_not_apply_one_packet_bound_to_the_whole_history(self):
        path = self.root / 'streaming.jsonl'
        session = self.store.Session(path, budget_work=BUDGET)
        session.admit_many(records(self.result))
        original = self.store.exchange_text
        def one_packet(value):
            if type(value) is list or type(value) is dict and 'records' in value:
                raise ValueError('whole-history-is-not-one-packet')
            return original(value)
        args = ['--store', str(path), '--budget-work', str(BUDGET)]
        with patch.object(self.store, 'exchange_text', side_effect=one_packet):
            code, text, error = self.cli(['view', *args])
            self.assertEqual(code, 0, error)
            lines = [__import__('json').loads(line) for line in text.splitlines()]
            self.assertTrue(any(row.get('kind') == 'K2' for row in lines))
            code, text, error = self.cli(['export', *args])
            self.assertEqual(code, 0, error)
            exported = __import__('json').loads(text)
            self.assertTrue(any(row['kind'] == 'impossibility' for row in exported))

    def test_negative_budget_is_refused_even_for_an_empty_store(self):
        with self.assertRaisesRegex(ValueError, 'budget-work'):
            self.store.view(self.root / 'empty.jsonl', budget_work=-1)


class BooleanFaceTests(unittest.TestCase):
    def test_boolean_face_has_one_passing_blocker(self):
        from finite_evidence import sha
        from shift_reason_check import validate
        with tempfile.TemporaryDirectory() as root:
            root = Path(root); document = coordinate_control(root)
            source = read_json(root / 'source.json')
            source['types']['Input'] = '{u: bool}'
            source['predicate'] = expr(['eq', ['var', 'y'], ['if',
                ['get', ['var', 'x'], ['const', 'u']], ['const', 1], ['const', 0]]])
            source['semantic_bound']['steps'] = expression_nodes(source['predicate']['expression'])
            raw = canonical(source).encode()
            (root / 'source.json').write_bytes(raw); document['source']['sha256'] = sha(raw)
            row = records(report(document), 'K4')[0]
            cert = row['certificate']
            self.assertEqual(cert['box'], [[True, True]])
            self.assertEqual(cert['faces'], [{'coordinate': 0, 'direction': -1, 'input': {'u': False}}])
            self.assertEqual(validate(row, budget_work=BUDGET), row)


class SemanticEvaluationTests(CertificateTests):
    def test_producer_input_dependencies_are_not_shared_with_validator(self):
        import shift_reasons
        import finite_program
        for term, expected in [
            (['var', 'x'], {'x'}), (['var', 'z'], {'z'}),
            (['const', ['var', 'x']], set()),
            (['record', {'var': ['var', 'x']}], {'x'}),
            (['let', 'u', ['var', 'z'], ['var', 'u']], {'z'})]:
            compiled = finite_program.compile_program(expr(term), {'x', 'z'})
            self.assertEqual(shift_reasons.input_names(compiled), frozenset(expected))
        with patch.object(shift_reasons, 'input_names', side_effect=AssertionError('producer dependency analysis called')):
            for row in records(self.result):
                self.validate(row)

    def test_producer_reuses_dependencies_but_admission_evaluates_each_option(self):
        from finite_evidence import sha
        import shift_reasons
        import finite_program
        source_count = 8  # finite control population, with more than one input and answer
        target_count = source_count * source_count  # exposes a full Cartesian repetition
        document = generated(self.root / 'many', sets=({0},) * source_count,
                             encoding=(0,) * source_count, target_inputs=1)
        path = self.root / 'many/target.json'
        target = read_json(path); target['types']['Answer'] = f'int 0..={target_count - 1}'
        raw = canonical(target).encode(); path.write_bytes(raw); document['target']['sha256'] = sha(raw)
        document['decoder'] = {'interface': "g: D x Y' -> Y", 'program': expr(['var', 'x'])}
        calls = []
        original = finite_program.evaluate
        compiled_decoder = finite_program.compile_program(document['decoder']['program'], {'x', 'z'})
        def observed(compiled, environment, steps, work):
            if compiled == compiled_decoder and 'z' in environment:
                calls.append((canonical(environment.get('x')), canonical(environment['z'])))
            return original(compiled, environment, steps, work)
        with patch.object(finite_program, 'evaluate', side_effect=observed):
            result = report(document)
        current_decodings = source_count  # the current target has one answer
        emitted = records(result)
        # This control has one target answer per current input, one producer
        # evaluation per x, one K1 replay per point, and all options at the K3.
        independent_decodings = (sum(r['kind'] == 'K1' for r in emitted)
                                 + target_count * sum(r['kind'] == 'K3' for r in emitted))
        self.assertEqual(len(calls), current_decodings + source_count + independent_decodings)
        calls.clear()
        with patch.object(finite_program, 'evaluate', side_effect=observed):
            self.checker.new_validator(budget_work=BUDGET).many(records(result))
        self.assertEqual(len(calls), independent_decodings)


class BatchOwnershipTests(CertificateTests):
    def test_decoder_execution_scratch_is_released_between_batches(self):
        import finite_program
        proposed = records(self.result)
        validator = self.checker.new_validator(budget_work=BUDGET)
        compiled_decoder = finite_program.compile_program(self.document['decoder']['program'], {'z'})
        calls = []
        original = finite_program.evaluate
        def observed(compiled, environment, steps, work):
            if compiled == compiled_decoder and 'z' in environment:
                calls.append(1)
            return original(compiled, environment, steps, work)
        with patch.object(finite_program, 'evaluate', side_effect=observed):
            validator.many(proposed)
            first = len(calls)
            calls.clear()
            validator.many(proposed)
        self.assertGreater(first, 0)
        self.assertEqual(len(calls), first)


class InputSnapshotTests(CertificateTests):
    def test_caller_mutation_during_validation_cannot_replace_the_admitted_certificate(self):
        proposal = deepcopy(records(self.result, 'K2')[0])
        original_record = deepcopy(proposal)
        original = self.checker.permits
        changed = []
        def mutate(*args, **kwargs):
            value = original(*args, **kwargs)
            if not changed:
                member = deepcopy(proposal['certificate']['members'][0])
                proposal['certificate'] = {'encoded': 0, 'members': [member], 'intersection': [],
                                          'without_each': [{'input': member['input'], 'options': [[0], [1], [2], []]}]}
                reseal(proposal)
                changed.append(True)
            return value
        with patch.object(self.checker, 'permits', side_effect=mutate):
            checked = self.validate(proposal)
        self.assertTrue(changed)
        self.assertNotEqual(proposal, original_record)
        self.assertEqual(checked, original_record)


class LookupIndexTests(CertificateTests):
    def test_prefilter_does_not_parse_a_complete_scope_copy_for_every_reason(self):
        path = self.root / 'index.jsonl'
        document = generated(self.root / 'index', sets=(set(),) * 8, encoding=(0,) * 8, target_inputs=1)
        session = self.store.Session(path, budget_work=BUDGET)
        session.admit_many(records(report(document)))
        parsed_scopes = []
        original = self.store.loads
        def observe(text):
            value = original(text)
            if type(value) is dict and 'scope' in value:
                parsed_scopes.append(value)
            return value
        with patch.object(self.store, 'loads', side_effect=observe):
            hit = session.prefilter(document, base='.', budget_work=BUDGET, enabled=True)
        self.assertEqual(hit['status'], 'Refuted')
        self.assertEqual(hit['scope']['card_sha256'], document['source']['sha256'])
        self.assertGreater(len(parsed_scopes), 0)
        self.assertNotIn('_families', session.__dict__)


class NumericClosureTests(CertificateTests):
    def test_unpinned_numeric_module_cannot_change_reason_semantics(self):
        import json_numbers
        with patch.object(json_numbers, 'hooks', side_effect=AssertionError('untracked numeric dependency')):
            for row in records(self.result):
                self.assertEqual(self.validate(row), row)
