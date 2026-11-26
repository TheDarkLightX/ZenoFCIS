"""Offline quality assurance of the supported contract-reading adapter."""
from dataclasses import replace
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import behavior2 as B
import lift

HERE = Path(__file__).parent
ROOT = HERE.parents[1]
CONTRACT = ROOT / 'examples/guide-counter'
CLI = os.environ.get('ZAL_LOWERING_TEST_CLI')

class LiftTests(unittest.TestCase):
    def test_reading_preserves_priority_all_laws_and_owned_model(self):
        raw = lift.snapshot(CONTRACT); original = dict(raw)
        model, mapping = lift.interpret(raw)
        self.assertEqual(len(model.rules), 5)
        self.assertEqual(len(model.invariants), 1); self.assertEqual(len(model.requirements), 2)
        self.assertEqual(lift.law_correspondence(model), 12)
        self.assertEqual(B.parse(model.render(True), 'english'), model)
        self.assertEqual(raw, original)
        mapping['fields'].clear()
        self.assertEqual(lift.law_correspondence(model), 12)
        self.assertTrue(lift.interpret(raw)[1]['fields'])
        self.assertEqual(len(lift.interpret(raw)[1]['not_lifted']), 1)  # native claim is not a ZAL law

    def test_channel_effect_sparse_enum_and_unsupported_law_refuse(self):
        raw = lift.snapshot(CONTRACT)
        for project, policy, expected in [
            (raw['project.zeno'] + b'channel 700 deliveries;\n', raw['v2/policy.json'], 'channels'),
            (raw['project.zeno'].replace(b'variant 151', b'variant 153'), raw['v2/policy.json'], 'noncontiguous'),
            (raw['project.zeno'].replace(b'on accept', b'on publish'), raw['v2/policy.json'], 'law scope')]:
            with self.assertRaisesRegex(ValueError, expected): lift.interpret({'project.zeno': project, 'v2/policy.json': policy})
        # A well-formed delivery is an unsupported effect; a malformed one is refused by the rules schema first.
        delivery = {'ordinal': 0, 'channel': 700, 'destination': 'deliveries', 'payload': {}, 'idempotency_ordinal': 0}
        for outbox, expected in (([delivery], 'delivery effects'), ([1], r'\$\.cases\[0\]\.outbox\[0\]: expected object')):
            policy = json.loads(raw['v2/policy.json']); policy['cases'][0]['outbox'] = outbox
            with self.subTest(outbox=outbox), self.assertRaisesRegex(ValueError, expected):
                lift.interpret({**raw, 'v2/policy.json': json.dumps(policy).encode()})

    def test_law_invalid_unreachable_tuple_is_not_omitted(self):
        source = '''zal 2;\nmachine hidden;\nstates ready;\nevents tick;\ncontext none;
var count in 0..=2 initially 0;\ninitial ready;\nstep atomic; frame control_and_variables;
default reject idle unchanged;\ninvariant bounded: count <= 1;'''
        model = B.parse(source)
        with self.assertRaisesRegex(ValueError, 'law-invalid declared pre-state'): lift.law_correspondence(model)

    @unittest.skipUnless(CLI, 'pinned native CLI required')
    def test_T1_native_refines_and_dropped_case_is_counterexample(self):
        raw = lift.snapshot(CONTRACT); model, mapping = lift.interpret(raw)
        result, code = lift.check_contract(model, raw, mapping, CLI, 262144, 120)
        self.assertEqual(code, 0, result); self.assertEqual(result['status'], 'refines')
        self.assertEqual(result['contract_check']['checked_rows'], 12)
        bad = replace(model, rules=tuple(r for r in model.rules if r.id != 'case_3'))
        result, code = lift.check_contract(bad, raw, mapping, CLI, 262144, 120)
        self.assertEqual(code, 1, result); self.assertEqual(result['status'], 'counterexample')
        self.assertEqual(result['card']['result']['answer'], 'Refuted')
        self.assertIsNone(result['card']['execution_semantics']['semantic_bound'])
        self.assertEqual(result['card']['result']['optimality'], 'not-claimed')
        self.assertEqual(result['card']['cost']['kind'], 'none')

    @unittest.skipUnless(CLI, 'pinned native CLI required')
    def test_native_budget_stop_and_absent_runtime_are_named(self):
        raw = lift.snapshot(CONTRACT); model, mapping = lift.interpret(raw)
        result, code = lift.check_contract(model, raw, mapping, CLI, 1, 120)
        self.assertEqual(code, 2, result); self.assertEqual(result['card']['result']['answer'], 'Unknown')
        with self.assertRaisesRegex(ValueError, 'runtime required'):
            lift.check_contract(model, raw, mapping, '/absent/zeno-fcis', 1, 120)

    @unittest.skipUnless(CLI, 'pinned native CLI required')
    def test_cli_english_replay_stale_and_no_overwrite(self):
        run = [sys.executable, '-B', str(HERE/'run.py')]
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)/'counter.zal'
            args = ['lift', str(CONTRACT), '--out', str(out), '--syntax', 'english', '--cli', CLI, '--max-checks', '262144', '--seconds', '120']
            result = subprocess.run(run + args, capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            replay = subprocess.run(run + ['refine-check', str(out), str(CONTRACT), '--syntax', 'english', '--cli', CLI], capture_output=True, text=True)
            self.assertEqual(replay.returncode, 0, replay.stdout + replay.stderr)
            self.assertEqual(json.loads(replay.stdout)['status'], 'refines')
            same = out.read_bytes()
            self.assertEqual(subprocess.run(run + args, capture_output=True).returncode, 2)
            self.assertEqual(out.read_bytes(), same)
            model = B.parse(out.read_text(), 'english')
            with self.assertRaisesRegex(ValueError, 'stale'):
                lift.replay(replace(model, rules=model.rules[1:]), CONTRACT, str(out)+'.source-map.json', CLI, 262144)

if __name__ == '__main__': unittest.main()
