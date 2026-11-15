"""Offline QA of negative bookkeeping and strict scope; no search pruner."""
from copy import deepcopy
import json
import os
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

from behavior import Refusal
import negative_memory as NM
import loop_language as Z
import loop_workspace as LW
import test_loop_workspace as fixtures
from test_loop_workspace import REFUTED, ACCEPTED


def soft():
    return {'attempted': 'register-0 four-value abstraction', 'failure_reason': 'needs law 499',
            'scope': 'this subject and representation only', 'assumptions': ['law 499 is pending'],
            'reported_witness': None, 'proposed_generalization': '',
            'alternative_representation': 'four-value register quotient',
            'revisit_when': [{'kind': 'law-accepted', 'match': {}}]}


class NegativeTests(unittest.TestCase):
    def setUp(self):
        self.f = fixtures.LoopWorkspaceTests('test_channels_carry_authority_by_convention')
        self.f.setUp()
        self.addCleanup(self.f.tearDown)
        self.workspace = self.f.workspace
        # This fixture records mocked native replies, explicitly identified by
        # its own bytes. The end-to-end suite uses the pinned release binary.
        native = self.f.dir / 'fixture-judge'
        native.write_bytes(b'offline QA report fixture, not a release checker')
        state = self.workspace.load()
        state['cli'] = str(native)
        self.workspace.save(state)

    def submit_soft(self, id='p1', payload=None, author='model'):
        return self.f.submit('soft ' + id + ': ' + NM.canonical(payload or soft()) + ';\n', author)

    def records(self): return NM.records(self.workspace, self.workspace.load())['records']

    def test_N1_soft_never_prunes_candidate_is_fully_judged(self):
        self.submit_soft()
        self.f.fake.reports.append(ACCEPTED)
        result = self.f.submit('program p1 out0 = 0;\n')
        self.assertEqual(len(self.f.fake.calls), 1)
        self.assertIn('accepted', [e['act']['kind'] for e in result])
        record = self.records()[0]
        self.assertEqual(record['kind'], 'soft')
        self.assertFalse(record['application']['prune'])
        self.assertEqual(record['application']['reason'], 'soft-never-prunes')
        self.assertEqual(self.workspace.load()['refuted'], {})

    def test_N2_all_scope_components_must_match(self):
        self.f.fake.reports.append(REFUTED)
        events = self.f.submit('program p1 out0 = 0;\n')
        record = self.records()[0]
        self.assertEqual(record['kind'], 'counterexample')
        self.assertEqual(record['evidence']['reply'], events[1])
        current = NM.context(self.workspace.load())
        self.assertEqual(record['semantics'], current['semantics'])
        for field, subfield in [('problem', 'version_sha256'), ('candidate_scope', 'scope_sha256'),
                                ('semantics', 'checker_identity'), ('semantics', 'profile'), ('semantics', 'bounds')]:
            changed = deepcopy(current)
            changed[field][subfield] = 'changed'
            result = NM.applicability(record, changed)
            self.assertEqual(result['status'], 'not-applied')
            self.assertFalse(result['prune'])
            self.assertNotEqual(result['reason'], 'hard-record-requires-replay')
        state = self.workspace.load()
        state['subject']['revision'] = 'c' * 64
        before = NM.journal(self.workspace).path.read_bytes()
        self.workspace.save(state)
        self.assertTrue(NM.journal(self.workspace).path.read_bytes().startswith(before))
        self.assertEqual(self.records()[0]['status'], 'superseded')
        self.assertTrue(any(r['type'] == 'status' and r['to'] == 'superseded' for r in NM.journal(self.workspace).read()))

    def test_N3_unknown_and_budget_stop_never_become_hard(self):
        state = self.workspace.load()
        event = self.workspace._record(state, Z.Context(state['subject']), 'judge', Z.act('fact', 'stopped', text='UNKNOWN'))
        self.assertEqual(NM.from_event(state, event)['kind'], 'failure')
        for n, status in enumerate(('UNKNOWN', 'inconclusive', 'not-found', 'budget-exhausted')):
            self.f.fake.reports.append({'status': status, 'detail': {'reason': status}})
            self.f.submit(f'program p{n} out0 = {n};\n')
        for record in self.records():
            self.assertEqual(record['kind'], 'failure')
            self.assertTrue(record['evidence']['budget_stop'])
            self.assertFalse(record['application']['prune'])
        self.assertEqual(len(self.records()), 4)
        self.assertEqual(self.workspace.load()['refuted'], {})

    def test_chain_edits_and_resealed_forged_reply_refused(self):
        self.submit_soft()
        path = NM.journal(self.workspace).path
        original = path.read_bytes()
        path.write_bytes(original.replace(b'needs law 499', b'needs law 498'))
        with self.assertRaisesRegex(Refusal, 'chain'): self.workspace.load()
        rows = [json.loads(line) for line in original.splitlines()]
        row = rows[-1]
        row['kind'] = 'counterexample'
        row['hash'] = NM.digest({k: v for k, v in row.items() if k != 'hash'})
        path.write_text(''.join(NM.canonical(r) + '\n' for r in rows))
        with self.assertRaisesRegex(Refusal, 'differs'): self.workspace.load()
        path.write_bytes(original)
        self.assertEqual(len(self.records()), 1)

    def test_journal_numbers_keep_exact_meaning_or_refuse(self):
        self.submit_soft()
        path = NM.journal(self.workspace).path
        original = path.read_bytes()
        for token, reason in [(b'0.30000000000000001', 'json-number-inexact-decimal'),
                              (b'NaN', 'json-number-nonfinite'), (b'-0', 'json-number-negative-zero-integer')]:
            with self.subTest(token=token):
                path.write_bytes(original.replace(b'"reported_witness":null', b'"reported_witness":' + token))
                with self.assertRaisesRegex(Refusal, reason): NM.journal(self.workspace).read()
        path.write_bytes(original)
        self.assertEqual(len(self.records()), 1)

    def test_journal_duplicate_fields_refuse_before_chain_validation(self):
        self.submit_soft()
        path = NM.journal(self.workspace).path
        original = path.read_bytes()
        path.write_bytes(original.replace(b'"seq":1', b'"seq":1,"seq":1'))
        with self.assertRaisesRegex(Refusal, 'duplicate journal key'): NM.journal(self.workspace).read()
        path.write_bytes(original)
        self.assertEqual(len(self.records()), 1)

    def test_soft_both_surfaces_and_model_cannot_propose_hard(self):
        events = self.submit_soft()
        ctx = Z.Context(self.workspace.load()['subject'])
        for english in (False, True):
            line = events[0]['english' if english else 'symbolic']
            self.assertEqual(Z.parse_statement(line, ctx, english).data(), events[0]['act'])
        before = self.workspace.path.read_bytes()
        with self.assertRaises(Refusal): self.f.submit('counterexample p2: {};\n')
        self.assertEqual(self.workspace.path.read_bytes(), before)
        self.submit_soft('owner_note', author='owner')
        payload = soft(); payload['kind'] = 'impossibility'
        with self.assertRaises(Refusal): self.submit_soft('forged', payload)

    def test_complete_sketch_is_recorded_without_generalizing_completion(self):
        self.f.fake.reports.append({'status': 'unrealizable', 'detail': {'door': {
            'status': 'unrealizable', 'reason': 'complete-space-exhausted',
            'evidence': {'kind': 'complete-space', 'candidates': 2}}}})
        self.f.submit('program sketch out0 = ?c;\n')
        record = self.records()[0]
        self.assertEqual(record['kind'], 'impossibility')
        self.assertEqual(record['scope']['declaration'], 'exact submitted candidate only')
        self.assertEqual(record['subject']['candidate_id'], 'sketch')
        self.assertEqual(record['proposed_generalization'], '')

    def test_bounded_store_and_interrupted_append_recovery(self):
        self.submit_soft()
        store = NM.journal(self.workspace)
        path = store.path
        original = path.read_bytes()
        # A missing tail is recoverable from the committed source transcript.
        path.write_bytes(b'\n'.join(original.splitlines()[:-1]) + b'\n')
        self.assertEqual(len(self.records()), 1)
        self.workspace.save(self.workspace.load())
        self.assertEqual(path.read_bytes(), original)
        with patch.object(LW, 'MAX_EVENTS', 0):
            with self.assertRaisesRegex(Refusal, 'allowance'): store.read()
        path.write_bytes(original[:-1])
        with self.assertRaisesRegex(Refusal, 'incomplete'): store.read()

    def test_cli_mcp_and_shared_helper_roundtrip_all_kinds(self):
        self.submit_soft()
        self.f.fake.reports += [REFUTED, {'status': 'UNKNOWN', 'detail': {'reason': 'UNKNOWN'}},
            {'status': 'unrealizable', 'detail': {'door': {'status': 'unrealizable', 'reason': 'complete-space-exhausted',
                                                        'evidence': {'kind': 'complete-space', 'candidates': 2}}}}]
        self.f.submit('program bad out0 = 0;\nprogram stopped out0 = 1;\nprogram sketch out0 = ?c;\n')
        records = self.records()
        self.assertEqual({r['kind'] for r in records}, NM.KINDS)
        with patch.dict(os.environ, {'ZAL_LOOP_WORKSPACE': str(self.workspace.path)}):
            result = LW.mcp_call('zal_loop_negatives', {})
        self.assertEqual(result['records'], records)
        run = subprocess.run([sys.executable, '-B', str(Path(LW.__file__).with_name('terminal.py')), 'loop',
                              'negatives', '--workspace', str(self.workspace.path), '--export', 'nm'], capture_output=True, text=True)
        self.assertEqual(run.returncode, 0, run.stderr)
        exports = json.loads(run.stdout)
        for exported, record in zip(exports, records):
            self.assertEqual(exported, NM.export_nm(record))
        helper = Path('/home/trevormoc/.claude/skills/negative-memory/nm.py')
        if not helper.is_file(): self.skipTest('owner helper unavailable; ZAL export checked above')
        source = self.f.dir / 'export.json'; source.write_text(json.dumps(exports))
        env = {**os.environ, 'NM_STORE': str(self.f.dir / 'nm.jsonl')}
        add = subprocess.run([sys.executable, '-I', '-B', str(helper), 'add', str(source)], env=env, capture_output=True, text=True)
        self.assertEqual(add.returncode, 0, add.stderr)
        query = subprocess.run([sys.executable, '-I', '-B', str(helper), 'query'], env=env, capture_output=True, text=True)
        self.assertEqual(query.returncode, 0, query.stderr)
        restored = [json.loads(line) for line in query.stdout.splitlines()]
        self.assertEqual(len(restored), 4)
        for exported, record in zip(exports, restored):
            for field in NM.FIELDS: self.assertEqual(exported[field], record[field])

class ReopenTests(NegativeTests):
    # Inherited N1-N3 also run with the event machinery enabled.
    def test_N4_accepted_owner_answer_reopens_and_retry_is_judged(self):
        self.submit_soft('p1')
        self.f.submit('ask law499 at value = 0, action = Inc, authorized = false: reject not_authorized | reject at_zero;\n')
        before = NM.journal(self.workspace).path.read_bytes()
        self.workspace.answer('law499', '1')
        record = self.records()[0]
        self.assertEqual(record['status'], 'reopened')
        self.assertIn('register-0 four-value abstraction', self.workspace.packet())
        self.assertIn('# retry p1:', self.workspace.packet())
        self.assertTrue(NM.journal(self.workspace).path.read_bytes().startswith(before))
        self.assertFalse(record['application']['prune'])
        self.f.fake.reports.append(ACCEPTED)
        self.f.submit('program p1 out0 = 0;\n')
        self.assertEqual(len(self.f.fake.calls), 1)
        record = self.records()[0]
        self.assertEqual(record['status'], 'resolved')
        self.assertEqual(record['retry']['verdict'], 'Found')
        self.assertNotIn('# retry p1:', self.workspace.packet())

    def test_N3_inconclusive_retry_remains_reopened_then_refutation_returns_active(self):
        self.submit_soft()
        NM.reopen(self.workspace, 'law-accepted', {'law': 499})
        self.f.fake.reports.append({'status': 'UNKNOWN', 'detail': {'reason': 'budget-stop'}})
        self.f.submit('program p1 out0 = 0;\n')
        self.assertEqual(self.records()[0]['status'], 'reopened')
        self.assertEqual(self.records()[0]['retry']['verdict'], 'Unknown')
        self.f.fake.reports.append(REFUTED)
        self.f.submit('program p1 out0 = 1;\n')
        self.assertEqual(self.records()[0]['status'], 'active')
        self.assertEqual(self.records()[0]['retry']['verdict'], 'Refuted')
        self.assertIn('refuted', self.records()[0]['failure_reason'])

    def test_N2_other_subject_and_unmatched_detail_do_not_reopen(self):
        payload = soft(); payload['revisit_when'][0]['match'] = {'law': 499}
        self.submit_soft(payload=payload)
        state = self.workspace.load()
        event = NM.trigger_event(state, 'law-accepted', {'law': 499}, origin='test')
        event['problem']['version_sha256'] = 'f' * 64
        self.assertEqual(NM.reopen_entries(NM.journal(self.workspace).read(), event), [])
        self.assertEqual(NM.reopen(self.workspace, 'law-accepted', {'law': 498})['reopened'], [])
        self.assertEqual(self.records()[0]['status'], 'active')
        self.assertEqual(len(NM.reopen(self.workspace, 'law-accepted', {'law': 499})['reopened']), 1)

    def test_profile_facility_and_model_events_are_automatic(self):
        payload = soft(); payload['revisit_when'] = [{'kind': 'profile-extended', 'match': {}}]
        self.submit_soft('profile', payload)
        payload['revisit_when'] = [{'kind': 'facility-added', 'match': {}}]
        self.submit_soft('facility', payload)
        payload['revisit_when'] = [{'kind': 'model-edited', 'match': {}}]
        self.submit_soft('model', payload)
        state = self.workspace.load()
        state['profile'] += '-extension'
        self.workspace.save(state)
        self.assertEqual(self.records()[0]['status'], 'reopened')
        existing = NM.facilities()
        with patch.object(NM, 'facilities', return_value=existing + ['tool:QA-new-facility']):
            self.workspace.save(self.workspace.load())
            self.assertEqual(self.records()[1]['status'], 'reopened')
        state = self.workspace.load(); state['subject']['revision'] = 'e' * 64
        self.workspace.save(state)
        self.assertEqual(self.records()[2]['status'], 'reopened')

    def test_checked_lens_tool_and_mcp_recall_only_this_workspace(self):
        from finite_routes import dispatch
        from zal_notation import lenses
        payload = soft(); payload['revisit_when'] = [{'kind': 'lens-checked', 'match': {'lens_id': 'parity-quotient'}}]
        self.submit_soft(payload=payload)
        source = lenses.make_counter_source()
        app = lenses.apply(source, 'parity-quotient')
        with patch.dict(os.environ, {'ZAL_LOOP_WORKSPACE': str(self.workspace.path)}):
            dispatch('zal_lens_check', {'source': source, 'application': app, 'budget_work': 100000})
            result = LW.mcp_call('zal_loop_reopened', {})
            self.assertEqual(len(result['records']), 1)
            before = NM.journal(self.workspace).path.read_bytes()
            dispatch('zal_lens_check', {'source': source, 'application': app, 'budget_work': 100000})
            self.assertEqual(NM.journal(self.workspace).path.read_bytes(), before)
        self.assertEqual(self.records()[0]['status'], 'reopened')

    def test_checked_duplicate_needs_native_verdict_and_replay(self):
        event = {'act': {'kind': 'fact', 'text': 'completed: checked duplicate'},
                 'detail': {'door': {'status': 'completed', 'selection': 'duplicate',
                                    'check': {'verdict': 'equivalent', 'replay': 'matched'}}}}
        self.assertEqual(NM._retry_verdict(event), 'Found')
        event['detail']['door']['check']['replay'] = 'unmatched'
        self.assertIsNone(NM._retry_verdict(event))
        event['detail']['door'].pop('check')
        self.assertIsNone(NM._retry_verdict(event))

    def test_symmetry_cli_event_and_manual_cli_reopen(self):
        payload = soft(); payload['revisit_when'] = [{'kind': 'symmetry-accepted', 'match': {}}]
        self.submit_soft('symmetry', payload)
        here = Path(LW.__file__).parent
        env = {**os.environ, 'ZAL_LOOP_WORKSPACE': str(self.workspace.path)}
        result = subprocess.run([sys.executable, '-B', str(here / 'run.py'), 'check',
                                 str(here / 'examples/ladder_symmetry2.zal')], env=env, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.records()[0]['status'], 'reopened')
        self.submit_soft('manual')
        result = subprocess.run([sys.executable, '-B', str(here / 'terminal.py'), 'loop', 'reopen',
                                 '--workspace', str(self.workspace.path), '--event', 'law-accepted', '--detail', '{"law":499}'],
                                 capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(len(json.loads(result.stdout)['reopened']), 1)


if __name__ == '__main__': unittest.main()
