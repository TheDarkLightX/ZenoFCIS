"""Review boundary regressions; production tools decide every certificate."""
from copy import deepcopy
from pathlib import Path
import tempfile
import unittest
import subprocess
import sys
import io
from contextlib import redirect_stdout, redirect_stderr
from unittest.mock import patch

import finite_program as program
import shift_check as judge
import shift_reason_check as checker
import shift_reason_spec as spec
import shift_reason_store as store
from test_shift_check import BUDGET, expr
from test_shift_fibres import generated
from test_shift_reasons import records, report, reseal
from test_shift_check import FIXTURES
from finite_evidence import read_json
from zal_notation.core import canonical, digest


class Boundaries(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def test_candidate_admission_parity(self):
        doc = generated(self.root)
        mutations = [dict(id=''), dict(id=1), dict(id='x' * 129), dict(schema='bad'),
                     dict(strength='bad'), dict(strength=[]), dict(required=['bad']),
                     dict(required=['C1', 'C1']), dict(required='C1'), dict(unknown=True),
                     dict(semantic_bound={'steps': True, 'reason': 'invalid'}),
                     dict(encoder=expr(['var', 'z'])),
                     dict(decoder={'interface': 'bad', 'program': expr(['var', 'z'])}),
                     dict(decoder={'interface': "g: Y' -> Y", 'program': expr(['var', 'x'])})]
        cases = [doc] + [{**deepcopy(doc), **m} for m in mutations]
        for side in ('source', 'target'):
            for update in ({'accepting_output': {'program': expr(['const', True]),
                                               'semantic_bound': {'steps': 1, 'reason': 'one term'}}},
                           {'kind': 'bad'}, {'path': 1}, {'unknown': True}):
                changed = deepcopy(doc); changed[side].update(update); cases.append(changed)
        for strength in judge.STRENGTH:
            for required in ([], ['C1'], ['C2'], ['nonvacuity'], ['C1', 'C2', 'nonvacuity']):
                cases.append({**deepcopy(doc), 'strength': strength, 'required': required})
        cases.append({**deepcopy(doc), 'strength': 'sound-for-no', 'required': [],
                      **{}})
        frozen = spec.freeze(judge.verify_endpoints(doc, '.'))
        for candidate in cases:
            with self.subTest(candidate=candidate):
                def accepted(call):
                    try:
                        call(); return True
                    except (ValueError, TypeError, KeyError):
                        return False
                full = accepted(lambda: judge.check(candidate, budget_work=BUDGET))
                independent = accepted(lambda: spec.context(candidate, frozen, program.Work(BUDGET)))
                self.assertEqual(independent, full)
                if not full:
                    session = store.Session(self.root / 'parity.jsonl', budget_work=BUDGET)
                    with self.assertRaises((ValueError, TypeError)):
                        session.prefilter(candidate, base='.', budget_work=BUDGET, enabled=True)

    def test_nonvacuity_model_admission_parity(self):
        doc = read_json(FIXTURES / 'review/zal_model_vacuous_c2.json')
        doc.update(strength='sound-for-yes', required=['nonvacuity'])
        frozen = spec.freeze(judge.verify_endpoints(doc, FIXTURES / 'review'))
        with self.assertRaisesRegex(ValueError, 'functional existence'):
            judge.check(doc, base=FIXTURES / 'review', budget_work=BUDGET)
        with self.assertRaisesRegex(ValueError, 'functional existence'):
            spec.context(doc, frozen, program.Work(BUDGET))

    def test_private_remember_cannot_prune_found(self):
        doc = generated(self.root, sets=({0}, {0}), encoding=(0, 0))
        self.assertEqual(judge.check(doc, budget_work=BUDGET)['status'], 'Found')
        frozen = spec.freeze(judge.verify_endpoints(doc, '.'))
        ctx = spec.context(doc, frozen, program.Work(BUDGET))
        forged = spec.record('K3', {'input': 0, 'options': []}, doc, frozen, spec.scope(doc, frozen, ctx.target))
        with self.assertRaisesRegex(ValueError, 'K3-option-passes'):
            checker.validate(forged, budget_work=BUDGET)
        session = store.Session(self.root / 'store.jsonl', budget_work=BUDGET)
        before = deepcopy(session.__dict__)
        with self.assertRaisesRegex(ValueError, 'K3-option-passes'):
            session._remember(forged)
        self.assertEqual(session._rows, before['_rows'])
        self.assertIsNone(session.prefilter(doc, base='.', budget_work=BUDGET, enabled=True))
        self.assertEqual(session.retrieve(doc, base='.', budget_work=BUDGET)['reasons'], [])

    def test_public_admit_hit_event_is_atomic(self):
        doc = generated(self.root)
        row = records(report(doc), 'K2')[0]
        path = self.root / 'store.jsonl'
        session = store.Session(path, budget_work=BUDGET)
        session.admit(row)
        before_bytes, before_view = path.read_bytes(), session.view()
        event = {'schema': store.HIT, 'reason_id': row['id'], 'candidate_sha256': spec.digest(doc)}
        with self.assertRaisesRegex(ValueError, 'reason-record-required'):
            session.admit(event)
        self.assertEqual(path.read_bytes(), before_bytes)
        self.assertEqual(session.view(), before_view)

    def test_cli_fault_and_list_hit_id_are_named_refusals(self):
        doc = generated(self.root)
        row = records(report(doc), 'K2')[0]
        card = self.root / 'card.json'; card.write_text(canonical(doc))
        bad = deepcopy(row)
        bad['candidate']['encoder'] = expr(['div', ['const', 1], ['const', 0]])
        bad['candidate_sha256'] = digest(bad['candidate']); reseal(bad)
        for name, text in (('encoder-fault', canonical(bad) + '\n'),
                           ('list-hit-id', canonical(row) + '\n' + canonical(
                               {'schema': store.HIT, 'reason_id': [], 'candidate_sha256': digest(doc)}) + '\n')):
            path = self.root / (name + '.jsonl'); path.write_text(text)
            done = subprocess.run([sys.executable, '-B', store.__file__, 'prefilter', '--enable-prefilter',
                                   '--card', str(card), '--store', str(path), '--budget-work', str(BUDGET)],
                                  capture_output=True, text=True)
            with self.subTest(name=name):
                self.assertEqual(done.returncode, 2, done.stderr)
                self.assertEqual(done.stdout, '')
                self.assertIn('reason-validation-fault' if name == 'encoder-fault' else 'reason-hit-id', done.stderr)

    def test_unexpected_exception_has_distinct_exit(self):
        with patch.object(store, 'Session', side_effect=RuntimeError('unexpected-control')):
            out, err = io.StringIO(), io.StringIO()
            with redirect_stdout(out), redirect_stderr(err):
                code = store.cli(['view', '--store', str(self.root / 'x'), '--budget-work', str(BUDGET)])
        self.assertEqual(code, 3)
        self.assertEqual(out.getvalue(), '')
        self.assertIn('internal-error: RuntimeError: unexpected-control', err.getvalue())

    def export_command(self, row, gate=False):
        return subprocess.run([sys.executable, '-B', checker.__file__, '--record', '-',
                               '--budget-work', str(BUDGET), *(['--negative-memory'] if gate else [])],
                              input=canonical(row), capture_output=True, text=True)

    def test_export_every_field_is_bound_and_success_is_normalized(self):
        doc = generated(self.root)
        session = store.Session(self.root / 'export.jsonl', budget_work=BUDGET)
        session.admit(records(report(doc), 'K2')[0])
        row = session.export()[0]
        for field in row:
            if field == 'zal_record':
                continue
            forged = deepcopy(row); forged[field] = 'invented'
            with self.subTest(field=field):
                bad = self.export_command(forged)
                self.assertEqual(bad.returncode, 2, bad.stdout + bad.stderr)
                self.assertIn('negative-memory-' + field.replace('_', '-') + '-mismatch', bad.stderr)
        astra = deepcopy(row)
        astra.update(candidate='forged', candidate_scope='every candidate, without scope restrictions',
                     bounds={'steps': 0}, semantics={}, witness={'proposed': 'invented'},
                     specification={}, reason_id='invented', problem='invented')
        fable = deepcopy(row)
        fable.update(candidate_scope='every candidate covered by this certificate', problem='other',
                     witness={'input': 'anything'}, why='a model made this explanation up')
        fable['verdict']['tool'] = 'no tool at all'
        for envelope in (astra, fable, {**row, 'why': 'invented'}):
            self.assertEqual(self.export_command(envelope).returncode, 2)
        good = self.export_command(row)
        self.assertEqual(good.returncode, 0, good.stderr)
        self.assertEqual(__import__('json').loads(good.stdout), row)

    def test_negative_memory_gate_refuses_made_up_impossibility(self):
        made_up = {'kind': 'impossibility', 'problem': 'invented', 'candidate_scope': 'all',
                   'semantics': 'none', 'bounds': {}, 'verdict': {'quote': 'no tool'},
                   'certificate': {'why': 'generated explanation'}}
        bad = self.export_command(made_up, gate=True)
        self.assertEqual(bad.returncode, 2)
        self.assertIn('negative-memory-zal-record-required', bad.stderr)

    def test_feedback_admits_before_emission_and_names_producer_fault(self):
        import shift_reasons
        doc = generated(self.root, sets=({0}, {1}), encoding=(0, 1), target_inputs=2)
        honest = report(doc)
        with patch.object(shift_reasons, 'input_names', return_value=frozenset()):
            result = report(doc)
        self.assertEqual(result['status'], honest['status'])
        detail = result['evidence_card']['evidence']
        emitted = records(result)
        self.assertFalse([r for r in emitted if r['kind'] in {'K2', 'K3'}])
        refused = detail['reason_report']['withheld']
        self.assertTrue(any(r['reason'] == 'K3-option-passes' for r in refused))
        self.assertGreater(detail['reason_report']['work']['admission'], 0)
        for row in emitted:
            self.assertEqual(checker.validate(row, budget_work=BUDGET), row)


if __name__ == '__main__':
    unittest.main()
