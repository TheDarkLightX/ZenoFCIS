"""Offline quality assurance for the public finite API routes."""
from copy import deepcopy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import finite_routes as R
from finite_library import prototype as F
from zal_notation import lenses as L, lens_library
from zal_notation.tests.test_reasoning import table
from zal_notation.tests.test_lens_library import library_entry
from mcp import Bridge, TOOLS

HERE = Path(__file__).resolve().parent
# The largest fixture has 12 rows. This caller allowance covers its finite products.
BUDGET = 100000


class RouteTests(unittest.TestCase):
    def cli(self, *args):
        result = subprocess.run([sys.executable, '-B', str(HERE / 'run.py'), *map(str, args)], capture_output=True, text=True)
        return result.returncode, json.loads(result.stdout or result.stderr)

    def test_exact_cli_and_mcp_preserve_requested_direction(self):
        left = table('left', ['a', 'b'], [0], [[0], [0]])
        right = table('right', ['merged'], [0, 1], [[0, 1]])
        request = dict(left=left, right=right, relation='abstraction', input_map=[0, 0], exact=True)
        direct = R.relation(request)
        self.assertEqual(direct['result']['status'], 'refuted')
        self.assertEqual(direct, Bridge(None).call('zal_relation_check', request))
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name, value in [('left', left), ('right', right), ('map', [0, 0])]:
                (root / name).write_text(json.dumps(value))
            code, result = self.cli('relation', '--left', root / 'left', '--right', root / 'right',
                                    '--input-map', root / 'map', '--relation', 'abstraction', '--exact')
            self.assertEqual(code, 1)
            self.assertEqual(result['result'], direct['result'])
            self.assertEqual(result['evidence_card']['result']['answer'], 'Refuted')
        request['exact'] = False
        self.assertEqual(R.relation(request)['result']['status'], 'checked')

    def test_T1_T2_provenance_and_nonempty_domain(self):
        left = table('left', ['a'], [0], [[0]])
        args = dict(left=left, right=deepcopy(left), relation='equivalence')
        result = R.relation(args)
        self.assertIn('unchecked', result['evidence_card']['problem']['assumptions'][0])
        with self.assertRaises(ValueError): R.relation({**args, 'require_provenance': True})
        left['rows'] = [[]]
        with self.assertRaises(ValueError): R.relation(args)

    def test_T3_T4_T5_no_fault_erasure_or_unsupported_optimality(self):
        result = R.relation(dict(left=table('left', [0], [{'fault': 'range'}], [[0]]),
                                 right=table('right', [0], [1], [[0]]), relation='equivalence'))
        self.assertEqual(result['exit_code'], 1)
        for action in ('fit', 'distinguish', 'meet', 'product'):
            result = R.dispatch('zal_finite_' + action, dict(left=F.slot(reusable=False).data(), right=F.slot(reusable=False, resource='right_slot').data() if action == 'product' else F.slot(reusable=False).data(), budget_work=0))
            self.assertEqual(result['exit_code'], 2)
            self.assertEqual(result['evidence_card']['result']['answer'], 'Unknown')
            self.assertEqual(result['evidence_card']['result']['optimality'], 'not-claimed')

    def test_lens_routes_roundtrip_and_receipt_replay(self):
        source = L.make_counter_source()
        before = deepcopy(source)
        for lens in ('parity-quotient', 'all-effects-group'):
            app = Bridge(None).call('zal_lens_apply', dict(source=source, lens_id=lens, parameters={}, budget_work=BUDGET))['result']
            args = dict(source=source, application=app, budget_work=BUDGET)
            checked = Bridge(None).call('zal_lens_check', args)
            self.assertEqual(checked['result'], L.check(source, app, BUDGET))
            self.assertEqual(checked['exit_code'], 0 if lens == 'parity-quotient' else 1)
            replay = R.dispatch('zal_lens_verify', dict(source=source, application=app, receipt=checked['result']))
            self.assertTrue(replay['result'])
            self.assertEqual(replay['evidence_card']['result']['answer'], 'Unknown')
            self.assertEqual(R.dispatch('zal_lens_restore', dict(source=source, application=app))['result'], source)
        self.assertEqual(source, before)

    def test_library_entry_lens_routes(self):
        library, entry = library_entry()
        source = {'library': library, 'entry_digest': entry}
        app = R.dispatch('zal_lens_apply', dict(source=source, lens_id='parity-quotient', parameters={}, budget_work=BUDGET))['result']
        receipt = R.dispatch('zal_lens_check', dict(source=source, application=app, budget_work=BUDGET))['result']
        self.assertEqual(receipt, lens_library.check(library, entry, app, BUDGET))
        self.assertTrue(R.dispatch('zal_lens_verify', dict(source=source, application=app, receipt=receipt))['result'])
        self.assertEqual(R.dispatch('zal_lens_restore', dict(source=source, application=app))['result'], lens_library.restore(library, entry, app))

    def test_finite_library_routes_match_apis(self):
        c = F.slot(reusable=False)
        for action, op in [('fit', F.fit), ('distinguish', F.distinguish), ('meet', F.meet), ('product', F.independent_product)]:
            right = F.slot(reusable=False, resource='right_slot') if action == 'product' else c
            args = dict(left=c.data(), right=right.data(), budget_work=BUDGET)
            result = R.dispatch('zal_finite_' + action, args)
            expected = op(c, right, F.Budget(BUDGET))
            if isinstance(expected, F.Contract): expected = expected.data()
            self.assertEqual(result['result'], json.loads(json.dumps(expected)))
        mapping = {s: s for s in c.inputs[0].values}
        result = R.dispatch('zal_finite_projection', dict(left=c.data(), mapping=mapping, budget_work=BUDGET))
        self.assertEqual(result['result'], F.check_projection(c, mapping, F.Budget(BUDGET)))
        self.assertEqual(result['exit_code'], 0)

    def test_cli_chain_needs_no_script_adapter(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / 'contract').write_text(json.dumps(L.counter_contract().data()))
            for args in [ ('lens', 'source', root / 'contract', '--out', root / 'source'),
                          ('lens', 'discover', root / 'source'),
                          ('lens', 'apply', root / 'source', '--lens', 'parity-quotient', '--budget-work', BUDGET, '--out', root / 'app'),
                          ('lens', 'check', root / 'source', '--application', root / 'app', '--budget-work', BUDGET, '--out', root / 'receipt'),
                          ('lens', 'verify', root / 'source', '--application', root / 'app', '--receipt', root / 'receipt'),
                          ('lens', 'restore', root / 'source', '--application', root / 'app') ]:
                code, result = self.cli(*args)
                self.assertEqual(code, 0, result)
            code, result = self.cli('finite-library', 'fit', '--left', root / 'contract', '--right', root / 'contract', '--budget-work', BUDGET)
            self.assertEqual(code, 0, result)

    def test_request_types_fail_closed(self):
        for invalid in (True, -1, '100', None):
            with self.assertRaises(ValueError):
                R.dispatch('zal_finite_fit', dict(left=F.slot(reusable=False).data(), right=F.slot(reusable=False).data(), budget_work=invalid))
        for flag in ('yes', 1, None):
            with self.assertRaises(ValueError):
                R.dispatch('zal_relation_check', dict(left={}, right={}, relation='equivalence', exact=flag))
        names = {tool['name'] for tool in TOOLS}
        self.assertTrue({d['name'] for d in R.tool_definitions()} <= names)

if __name__ == '__main__': unittest.main()
