"""Finite domain work accounting and fail-closed command boundaries."""
import contextlib
import io
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import behavior2 as B
from behavior import Refusal
from factory import lower
from finite_program import Work, BudgetStop
import model_work as W
import table_export

_cli_spec = importlib.util.spec_from_file_location('zal_domain_run', Path(__file__).with_name('run.py'))
run = importlib.util.module_from_spec(_cli_spec)
_cli_spec.loader.exec_module(run)

SMALL = '''zal 2;
machine budgeted;
states idle, ready;
events tick;
context gate;
var value in 0..=1 initially 0;
initial idle;
step atomic; frame control_and_variables;
default reject closed unchanged;
rule move: idle + tick [gate] -> accept ready, value = value;
invariant range_ok: value >= 0;
require only_gate: accepted => gate;
'''


def cli(argv):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = run.main(argv)
    return code, out.getvalue(), err.getvalue()


class ModelWorkTests(unittest.TestCase):
    def test_context_enumeration_charges_before_yield(self):
        model = B.parse(SMALL)
        work = Work(1)  # Exactly one enumerated context is authorized.
        with W.using(work=work):
            contexts = model.contexts()
            self.assertEqual(next(contexts), {'gate': False})
            self.assertEqual(work.used, 1)
            with self.assertRaises(BudgetStop): next(contexts)
        self.assertEqual(work.used, work.limit)

    def test_configuration_and_tuple_enumeration_share_the_meter(self):
        model = B.parse(SMALL)
        # Four configurations, two contexts and eight tuples, no evaluator calls.
        count = len(model.states) * 2
        contexts = 2
        tuples = count * len(model.events) * contexts
        work = Work(count + contexts + tuples)
        with W.using(work=work): rows = list(model.inputs_domain())
        self.assertEqual(len(rows), tuples)
        self.assertEqual(work.used, work.limit)
        with W.using(budget_work=work.used - 1), self.assertRaises(BudgetStop):
            list(model.inputs_domain())

    def test_configuration_stream_does_not_materialize_value_product(self):
        huge = SMALL.replace('var value in 0..=1 initially 0;',
            '\n'.join(f'var v{k} in 0..=63 initially 0;' for k in range(4)))
        huge = '\n'.join(line for line in huge.splitlines() if not line.startswith(('rule ', 'invariant ', 'require ')))
        model = B.parse(huge)
        seen = []
        def values():
            for n in range(3):
                seen.append(n)
                yield (n, n, n, n)
        class IndexOnly:
            def __len__(self):
                return 64

            def __iter__(self):
                raise AssertionError("range axes cannot be copied before the first charge")

            def __getitem__(self, index):
                return index

        self.assertEqual(next(B._product([IndexOnly(), IndexOnly()])), (0, 0))
        with patch.object(B, '_product', return_value=values()):
            with W.using(budget_work=1), self.assertRaises(BudgetStop):
                list(model.configurations())
        # One yielded value, then one refused value; no eager product list.
        self.assertEqual(seen, [0, 1])

    def test_admission_and_check_stop_exactly_without_partial_verdict(self):
        for version in (2, 3):
            text = SMALL.replace('zal 2;', f'zal {version};')
            work = Work(W.DEFAULT_BUDGET_WORK)
            with W.using(work=work):
                model = B.parse(text)
                report = B.check(model)
            self.assertEqual(report['status'], 'pass-with-scope')
            with W.using(budget_work=work.used):
                self.assertEqual(B.check(B.parse(text)), report)
            with W.using(budget_work=work.used - 1), self.assertRaises(W.Exhausted) as stopped:
                B.check(B.parse(text))
            self.assertEqual(stopped.exception.work, work.used - 1)
            self.assertEqual(stopped.exception.report()['status'], 'UNKNOWN')

    def test_nested_scope_restores_meter_after_refusal(self):
        outer = Work(2)
        with W.using(work=outer):
            W.charge()
            with self.assertRaises(BudgetStop), W.using(budget_work=0): W.charge()
            W.charge()
        self.assertEqual(outer.used, 2)
        self.assertIsNone(W.current())

    def test_nested_allowance_spends_the_parent_without_reset(self):
        parent = Work(5)  # One outer unit, two inner units, two outer units.
        with W.using(work=parent):
            W.charge()
            child = W.for_budget(2)
            with self.assertRaises(BudgetStop), W.using(work=child):
                for _ in range(3): W.charge()
            self.assertEqual(parent.used, 3)
            W.charge(); W.charge()
        self.assertEqual(parent.used, parent.limit)

    def test_explicit_nested_scope_cannot_reset_spending(self):
        parent = Work(3)
        with W.using(work=parent):
            W.charge()
            with W.using(budget_work=2):
                W.charge(); W.charge()
            self.assertEqual(parent.used,3)
            with self.assertRaises(BudgetStop), W.using(budget_work=3): W.charge()

    def test_counterexample_requires_complete_tuple_enumeration(self):
        source = SMALL + 'rule duplicate: idle + tick [gate] -> accept ready, value = value;\n'
        model = B.parse(source)
        work = Work(W.DEFAULT_BUDGET_WORK)
        seen = []
        original = B.Machine.outcome
        def outcome(self, *args):
            seen.append(args)
            return original(self, *args)
        with patch.object(B.Machine, 'outcome', outcome), W.using(work=work):
            report = B.check(model)
        self.assertEqual(report['status'], 'counterexample')
        self.assertEqual(len(seen), 8)
        with W.using(budget_work=work.used-1), self.assertRaises(BudgetStop): B.check(model)

    def test_invalid_budgets_fail_closed(self):
        for bad in (-1, True, 0.5, '10'):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                with W.using(budget_work=bad): pass
        with W.using(budget_work=0), self.assertRaises(BudgetStop): B.parse(SMALL)

    def test_budget_stop_never_passes_or_generates_partial_files(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / 'm.zal'; source.write_text(SMALL)
            for verb in ('check', 'export', 'lower'):
                out = Path(directory) / verb
                argv = [verb, str(source), '--budget-work', '5']
                if verb != 'check': argv += ['--out', str(out)]
                code, stdout, stderr = cli(argv)
                self.assertEqual(code, 2, (verb, stdout, stderr))
                self.assertEqual(stderr, '')
                result = json.loads(stdout)
                self.assertEqual(result['status'], 'UNKNOWN')
                self.assertEqual(result['work'], 5)
                self.assertEqual(result['budget_work'], 5)
                self.assertFalse(out.exists())

    def test_export_is_atomic_at_the_last_work_unit(self):
        work = Work(W.DEFAULT_BUDGET_WORK)
        with W.using(work=work): expected = lower(B.parse(SMALL))
        self.assertTrue(expected)
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / 'm.zal'; source.write_text(SMALL)
            out = Path(directory) / 'export'
            code, stdout, stderr = cli(['export', str(source), '--out', str(out), '--budget-work', str(work.used-1)])
            self.assertEqual(code, 2, stderr)
            self.assertEqual(json.loads(stdout)['status'], 'UNKNOWN')
            self.assertFalse(out.exists())
            code, stdout, stderr = cli(['export', str(source), '--out', str(out), '--budget-work', str(work.used)])
            self.assertEqual(code, 0, (stdout, stderr))
            self.assertEqual({str(p.relative_to(out)):p.read_text() for p in out.rglob('*') if p.is_file()}, expected)

    def test_default_cli_budget_uses_the_named_constant(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / 'm.zal'; source.write_text(SMALL)
            with patch.object(W, 'Work', wraps=Work) as constructor:
                code, stdout, stderr = cli(['render', str(source), '--to', 'symbolic'])
            self.assertEqual(code, 0, stderr)
            self.assertEqual(stdout, B.parse(SMALL).render())
            self.assertEqual(constructor.call_args_list[0].args, (W.DEFAULT_BUDGET_WORK,))

    def test_model_cli_spellings_take_the_smaller_explicit_allowance(self):
        source = Path(__file__).with_name('examples') / 'order2.zal'
        for root, subcommand in ((1000, 0), (0, 1000), (None, 0), (0, None)):
            with self.subTest(root=root, subcommand=subcommand):
                prefix = [] if root is None else ['--model-budget-work', str(root)]
                suffix = [] if subcommand is None else ['--budget-work', str(subcommand)]
                code, stdout, stderr = cli([*prefix, 'check', str(source), *suffix])
                self.assertEqual((code, stderr), (2, ''))
                result = json.loads(stdout)
                self.assertEqual(result['status'], 'UNKNOWN')
                self.assertEqual((result['budget_work'], result['work']), (0, 0))

    def test_model_cli_validates_both_spellings_before_selecting(self):
        source = Path(__file__).with_name('examples') / 'order2.zal'
        for root, subcommand in ((1000, -1), (-1, 1000), (-1, 0), (0, -1)):
            with self.subTest(root=root, subcommand=subcommand):
                code, stdout, stderr = cli(['--model-budget-work', str(root), 'check', str(source),
                                            '--budget-work', str(subcommand)])
                self.assertEqual((code, stdout), (2, ''))
                self.assertEqual(json.loads(stderr)['status'], 'refused')

    def test_repeated_model_work_flags_use_all_values(self):
        source = Path(__file__).with_name('examples') / 'order2.zal'
        for flag, root in (('--model-budget-work', True), ('--budget-work', False)):
            for limit in (0, -1):
                with self.subTest(flag=flag, limit=limit):
                    allowances = [flag, str(limit), flag, '1000']
                    check = ['check', str(source)]
                    code, stdout, stderr = cli(allowances + check if root else check + allowances)
                    self.assertEqual(code, 2)
                    packet = json.loads(stderr if limit < 0 else stdout)
                    self.assertEqual(packet['status'], 'refused' if limit < 0 else 'UNKNOWN')

    def test_coverage_does_not_publish_rejected_proposal_inputs(self):
        source = Path(__file__).with_name('examples') / 'order2.zal'
        contract = Path(__file__).resolve().parents[2] / 'examples/guide-counter'
        with tempfile.TemporaryDirectory() as directory:
            out = Path(directory) / 'absent'
            with patch('loop_coverage.binary_path', return_value=Path(directory) / 'native'):
                code, stdout, stderr = cli(['--model-budget-work', '0', 'coverage', str(contract),
                                            '--zal', str(source), '--proposals', str(source), '--out', str(out)])
            self.assertEqual((code, stderr), (2, ''))
            self.assertEqual(json.loads(stdout)['reason'], 'model-work-budget-exhausted')
            self.assertFalse(out.exists())

    def test_other_model_commands_accept_the_budget_flag(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / 'm.zal'; source.write_text(SMALL)
            for verb, tail in [
                ('render',['--to','symbolic']), ('legend',[]), ('story',[]), ('diff',[str(source)]),
                ('what-if',['--input','{}','--change','{}']), ('why-not',['--input','{}','--want','{}']),
                ('explain',['--input','{}']), ('guide',[]), ('ui',[]),
                ('export-game',['--property','absent','--out',str(Path(directory)/'game')]),
                ('qualify',['--cli','/nonexistent/offline-cli']),
                ('refine-check',[directory,'--cli','/nonexistent/offline-cli']),
                ('convert',['--to-profile','2','--out',str(Path(directory)/'converted')]),
                ('table',['--out',str(Path(directory)/'table.json')]),
            ]:
                code, stdout, stderr = cli([verb,str(source),*tail,'--budget-work','0'])
                self.assertEqual(code, 2, (verb,stdout,stderr))
                self.assertNotIn('unrecognized arguments', stderr)
                self.assertIn(json.loads(stdout or stderr)['status'], {'UNKNOWN','refused'})

    def test_optional_caps_do_not_restore_legacy_defaults(self):
        from test_domain_caps import WIDE
        self.assertEqual(B.check(B.parse(WIDE))['status'], 'pass-with-scope')
        with B.domain_caps(None, None): self.assertEqual(B.parse(WIDE).name, 'wide_slot')
        with B.domain_caps(None, 1), self.assertRaises(Refusal): B.parse(WIDE)
        self.assertEqual(B.parse(WIDE).name, 'wide_slot')

    def test_raw_rows_have_only_a_positive_optional_caller_cap(self):
        model = B.parse(SMALL)
        self.assertEqual(len(list(table_export.decision_rows(model, maximum=None))), 8)
        for bad in (0, -1, True):
            with self.assertRaises(ValueError): list(table_export.decision_rows(model, maximum=bad))
        with self.assertRaises(ValueError): list(table_export.decision_rows(model, maximum=7))

    def test_explanation_retries_have_identical_work(self):
        import explain2
        model = B.parse(SMALL)
        observed = []
        for _ in range(2):
            work = Work(W.DEFAULT_BUDGET_WORK)
            with W.using(work=work):
                result = explain2.why_not(model,'idle',{'value':0},'tick',{'gate':False},{'class':'Accept'})
            observed.append((work.used, result))
        self.assertEqual(observed[0], observed[1])

    def test_mcp_reports_unknown_without_a_successful_check(self):
        from mcp import Bridge
        bridge = object.__new__(Bridge)
        with patch.object(bridge,'call',side_effect=W.Exhausted(1,1)):
            reply = bridge.handle({'jsonrpc':'2.0','id':1,'method':'tools/call',
                                   'params':{'name':'zal_check','arguments':{}}})
        result = json.loads(reply['content'][0]['text'])
        self.assertEqual(result['status'],'UNKNOWN')
        self.assertEqual(result['work'],1)

    def test_unknown_review_cannot_be_accepted(self):
        from extended_review import Document, Session
        admission = Work(W.DEFAULT_BUDGET_WORK)
        with W.using(work=admission):
            B.parse(SMALL)
        document = Document.parse(SMALL, budget_work=admission.used)
        session = Session(document)
        self.assertEqual(session.evidence['status'],'unfinished')
        self.assertEqual(session.evidence['detail']['status'],'UNKNOWN')
        with self.assertRaisesRegex(ValueError,'Current checks failed'):
            session.accept_current_human(document.revision,session.display_digest())

    def test_memory_stop_reports_work_and_never_exports(self):
        with tempfile.TemporaryDirectory() as directory:
            source=Path(directory)/'m.zal';source.write_text(SMALL)
            out=Path(directory)/'export'
            with patch.object(B.Machine,'outcome',side_effect=MemoryError):
                code,stdout,stderr=cli(['export',str(source),'--out',str(out)])
            result=json.loads(stdout)
            self.assertEqual((code,result['status'],result['reason']),(2,'UNKNOWN','model-memory-exhausted'))
            self.assertGreater(result['work'],0)
            self.assertFalse(out.exists())


class ExistingWorkFieldTests(unittest.TestCase):
    """Counter fixtures measured at b21d455f before the separate-meter repair.

    SMALL has eight raw rows. The depth-zero full lens route reports 35
    legacy units and its identity simulation reports 32. Those observations
    are retained in experiments/zal-domain-budget-repair-20261115/logs/
    BASELINE-COUNTERS.json, with three baseline command runs.
    """
    # Exact pre-change observations, not new domain or default limits.
    RAW_WORK = 8
    LENS_WORK = 35
    SIMULATION_WORK = 32

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.source = Path(self.tmp.name) / 'small.zal'
        self.source.write_text(SMALL)

    def test_raw_rows_keep_the_existing_counter(self):
        import finite_machine as F
        legacy = Work(self.RAW_WORK)  # The baseline charges exactly one per raw row.
        model_work = Work(W.DEFAULT_BUDGET_WORK)
        with W.using(work=model_work):
            table = F.table(F.read_source(self.source), legacy)
        self.assertEqual(sum(map(len, table.rows)), self.RAW_WORK)
        self.assertEqual(legacy.used, self.RAW_WORK)
        self.assertGreater(model_work.used, legacy.used)
        stopped = Work(0)
        with W.using(), self.assertRaises(BudgetStop) as error:
            F.table(F.read_source(self.source), stopped)
        self.assertNotIsInstance(error.exception, W.Exhausted)
        self.assertEqual(stopped.used, 0)

    def test_existing_lens_work_fields_are_preserved(self):
        import machine_lenses as L
        # Exact completing allowance measured at the original revision.
        result = L.run_model('check', self.source, 'execution-tree', {'depth': 0}, budget_work=self.LENS_WORK)
        self.assertEqual(result['status'], 'checked')
        self.assertEqual(result['work'], self.LENS_WORK)
        self.assertEqual(result['evidence_card']['evidence']['coverage']['work'], self.LENS_WORK)
        short = L.run_model('check', self.source, 'execution-tree', {'depth': 0}, budget_work=self.LENS_WORK - 1)
        self.assertEqual(short['status'], 'incomplete')
        self.assertEqual(short['work'], self.LENS_WORK - 1)
        self.assertEqual(short['evidence_card']['evidence']['coverage']['work'], self.LENS_WORK - 1)

    def test_simulation_keeps_its_existing_counter(self):
        import finite_machine as F
        import simulation as S
        source = F.read_source(self.source)
        table = F.table(source, Work(W.DEFAULT_BUDGET_WORK))
        document = {'schema': S.PROFILE,
                    'state_map': [json.loads(v) for v in table.configurations],
                    'letters': [{'concrete': json.loads(v), 'image': json.loads(v)} for v in table.letters],
                    'macros': [], 'observe': ['class', 'reason'],
                    'semantic_bounds': {k: {'steps': 0, 'reason': 'identity has no macro or silent step'} for k in ('macro', 'tau')},
                    'required': ['C1', 'C2', 'nonvacuity']}
        result = S.check(source, source, document, budget_work=self.SIMULATION_WORK)
        self.assertEqual(result['status'], 'Found')
        self.assertEqual(result['evidence_card']['evidence']['coverage']['work'], self.SIMULATION_WORK)

    def test_model_stop_escapes_legacy_lens_budget_handlers(self):
        import machine_lenses as L
        work = Work(W.DEFAULT_BUDGET_WORK)
        with W.using(work=work):
            L.run_model('check', self.source, 'execution-tree', {'depth': 0}, budget_work=self.LENS_WORK)
        with W.using(budget_work=work.used - 1), self.assertRaises(W.Exhausted):
            L.run_model('check', self.source, 'execution-tree', {'depth': 0}, budget_work=self.LENS_WORK)
        code, out, err = cli(['--model-budget-work', '0', 'lens', 'check', str(self.source),
                             '--lens', 'execution-tree', '--depth', '0', '--budget-work', str(self.LENS_WORK)])
        self.assertEqual((code, err), (2, ''))
        self.assertEqual(json.loads(out)['work_profile'], W.PROFILE)
        self.assertEqual(json.loads(out)['status'], 'UNKNOWN')
        code, out, err = cli(['lens', 'check', str(self.source), '--lens', 'execution-tree',
                             '--depth', '0', '--budget-work', '0'])
        self.assertEqual((code, err), (2, ''))
        self.assertEqual(json.loads(out)['result']['work'], 0)
        self.assertEqual(json.loads(out)['result']['status'], 'incomplete')


if __name__ == '__main__': unittest.main()
