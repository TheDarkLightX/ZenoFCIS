import json
from pathlib import Path
import subprocess
import sys
import unittest
import tempfile
import app_effects as e
import model_work

ROOT=Path(__file__).resolve().parents[2]
SOURCE=(ROOT/'examples/zal-apps/refund/model.zal').read_text()
BINDING=(ROOT/'examples/zal-apps/refund/binding.json').read_text()
HERE = Path(__file__).resolve().parent
REFUND_SOURCE = ROOT / 'examples/zal-apps/refund/model.zal'

# Reproduce the round-12 review's encoder window and decoder case, respectively.
DEEP_TITLE = 1_000
DEEP_EVENT = 30_000
# Below the default interpreter limit, but large enough to inflate an indent-2 dump.
SHALLOW_TITLE = 900


def nested_binding(field, depth):
    binding = json.loads(BINDING)
    owner = binding['ui'] if field == 'title' else binding['ui']['events']
    owner[field] = '@nested@'
    return json.dumps(binding).replace('"@nested@"', '[' * depth + ']' * depth)

class EffectBridge(unittest.TestCase):
    def test_deep_binding_refuses_on_both_entry_points_and_modes(self):
        routes = ((HERE / 'run.py', 'effect-app'), (HERE / 'app_effects.py',))
        with tempfile.TemporaryDirectory() as root:
            binding, out = Path(root) / 'binding.json', Path(root) / 'out'
            for field, depth in (('title', DEEP_TITLE), ('approve', DEEP_EVENT)):
                binding.write_text(nested_binding(field, depth), encoding='ascii')
                self.assertLess(binding.stat().st_size, e.app_profile.MAX_BINDING_BYTES)
                for route in routes:
                    for mode in (('--plan',), ('--out', out)):
                        with self.subTest(field=field, route=route, mode=mode):
                            result = subprocess.run(
                                [sys.executable, '-B', *route, '--source', REFUND_SOURCE,
                                 '--binding', binding, *mode], capture_output=True, text=True)
                            self.assertEqual(result.returncode, 2, result.stderr)
                            self.assertEqual(result.stdout, '')
                            refusal = json.loads(result.stderr)
                            self.assertEqual(refusal['status'], 'refused')
                            self.assertEqual(refusal['authority'], 'none')
                            self.assertTrue(refusal['reason'])
                            self.assertFalse(out.exists())

    def test_small_raw_binding_reaches_title_validation(self):
        binding = nested_binding('title', SHALLOW_TITLE)
        self.assertLess(len(binding.encode('ascii')), e.app_profile.MAX_BINDING_BYTES)
        with self.assertRaisesRegex(e.b.Refusal, 'ui.title must be visible text'):
            e.lower(SOURCE, binding)

    def test_nonconsequential_send_refuses_before_spending_on_lowering(self):
        binding = json.loads(BINDING)
        binding['ui']['events']['approve']['consequential'] = False
        with model_work.using() as work:
            e.parse(SOURCE)
        # Enough for effects parsing and no further model work.
        with model_work.using(budget_work=work.used):
            try:
                with self.assertRaisesRegex(e.b.Refusal, 'a sending event must be consequential'):
                    e.lower(SOURCE, json.dumps(binding))
            except model_work.Exhausted:
                self.fail('lowering exhausted the budget before the binding refusal')

    def test_full_reference_and_prestate_payload(self):
        files=e.lower(SOURCE,BINDING)
        plan=json.loads(files['zal-effect-plan.json'])
        self.assertEqual(plan['tuples'],144)
        self.assertIn(['draft','approve'],plan['never_sends'])
        model,_,channels,sends,_,_=e.parse(SOURCE)
        result,out=e.interpret(model,channels,sends,('requested',{'paid':0},'approve',{'authorized':True,'amount':3}))
        self.assertEqual(result['variables']['paid'],3)
        self.assertEqual([(d['destination'],d['payload'],d['key']) for d in out],[('payments-desk',{'amount':3},0),('audit-desk',{'previous':0},1)])
        self.assertEqual(len(files['tests/zal-authority-examples.txt'].splitlines()),144)
        self.assertIn('destination differs',files['tests/zal_correspondence.rs'])

    def test_exact_source_bytes_and_budget(self):
        with tempfile.TemporaryDirectory() as root:
            source=Path(root)/'source.zal';binding=Path(root)/'binding.json'
            source.write_bytes(SOURCE.replace('\n','\r\n').encode())
            binding.write_bytes(BINDING.replace('\n','\r\n').encode())
            files=e.lower_files(source,binding)
            self.assertEqual(files['zal-original.zal'].encode(),source.read_bytes())
            self.assertEqual(files['zal-app-binding.json'].encode(),binding.read_bytes())
            source.write_bytes(b' '*(e.b.MAX_SOURCE+1))
            with self.assertRaises(e.b.Refusal):e.lower_files(source,binding)

    def test_unsupported_refuses(self):
        for changed in [SOURCE.replace('previous = paid)',"previous = paid')"),SOURCE.replace('key 1','key -1'),SOURCE.replace('key 1','key '+str(2**127)),SOURCE.replace('paid = amount, send','paid = amount, send unknown(x = 1) key 0, send'),SOURCE.replace('-> accept approved, paid = amount, send','-> reject denied unchanged, send'),SOURCE.replace('0..=3;\nrule','0..=1;\nrule'),SOURCE.replace('<= 1;','== 1;')]:
            with self.subTest(source=changed):
                with self.assertRaises((e.b.Refusal,ValueError)):
                    # A deliberate changed model requires a newly bound revision.
                    binding=json.loads(BINDING);binding['model_revision']=e.parse(changed)[-1]
                    e.lower(changed,json.dumps(binding))

    def test_plan_is_source_and_revision_bound(self):
        changed=SOURCE.replace('payments-desk','different-desk')
        with self.assertRaises(e.b.Refusal):e.lower(changed,BINDING)
        binding=json.loads(BINDING);binding['model_revision']=e.parse(changed)[-1]
        files=e.lower(changed,json.dumps(binding))
        plan=json.loads(files['zal-effect-plan.json'])
        self.assertEqual(plan['source_sha256'],e.sha(changed))
        self.assertNotEqual(plan['revision'],json.loads(BINDING)['model_revision'])
        binding['ui']['events']['approve']['consequential']=False
        with self.assertRaises(e.b.Refusal):e.lower(changed,json.dumps(binding))

if __name__=='__main__':unittest.main()
