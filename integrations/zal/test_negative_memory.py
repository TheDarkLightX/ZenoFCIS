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
        self.assertEqual(NM.journal(self.workspace).read()[-1]['type'], 'status')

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
        row = json.loads(original)
        row['kind'] = 'counterexample'
        row['hash'] = NM.digest({k: v for k, v in row.items() if k != 'hash'})
        path.write_text(NM.canonical(row) + '\n')
        with self.assertRaisesRegex(Refusal, 'differs'): self.workspace.load()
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
        path.write_bytes(b'')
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

if __name__ == '__main__': unittest.main()
