"""Independent finite problem QA, explicit empty rows, and provenance replay."""
from copy import deepcopy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import problem_card as P
from finite_program import Work, BudgetStop
from table_export import require_provenance
from oracles import shift_oracle
from test_shift_check import problem, expr, FIXTURES, BUDGET


class ProblemTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / 'problem.json'

    def save(self, document): self.path.write_text(json.dumps(document)); return self.path

    def test_T1_complete_answer_universe_and_forged_table_refusal(self):
        self.save(problem(['const', True]))
        table = P.generate(self.path, budget_work=BUDGET)
        self.assertEqual(table['outputs'], [{'kind': 'answer', 'value': 0}, {'kind': 'answer', 'value': 1}])
        self.assertEqual(table['rows'], [[0, 1], [0, 1]])
        require_provenance(table)
        table['rows'][0] = [0]
        with self.assertRaisesRegex(ValueError, 'provenance'): require_provenance(table)

    def test_T2_no_answer_is_flagged_and_never_encoded_as_an_answer(self):
        document = problem(['eq', ['var', 'y'], ['var', 'x']], answer_type='int 0..=0')
        result = P.assessment(document, budget_work=BUDGET)
        self.assertEqual(result['no_answer'], [1])
        self.assertEqual(result['no_answer_count'], 1)
        self.assertFalse(result['pointwise_realizable'])
        self.assertEqual(result['status'], 'Refuted')
        self.save(document)
        table = P.generate(self.path, budget_work=BUDGET)
        self.assertEqual(table['outputs'][table['rows'][1][0]], {'kind': 'no-answer'})
        require_provenance(table)
        self.assertNotEqual(table['outputs'][table['rows'][0][0]], {'kind': 'no-answer'})

    def test_T3_predicate_semantic_bound_is_a_fault(self):
        document = problem(['eq', ['var', 'x'], ['var', 'y']])
        document['semantic_bound']['steps'] = 2
        result = P.assessment(document, budget_work=BUDGET)
        self.assertEqual(result['status'], 'Refuted')
        self.assertEqual(len(result['faults']), 4)
        self.assertTrue(all(f['reason'] == 'semantic-bound-exceeded' for f in result['faults']))
        table = P.generate(self.save(document), budget_work=BUDGET)
        self.assertTrue(all(y['kind'] == 'fault' for y in table['outputs']))
        require_provenance(table)

    def test_T4_T5_budget_never_yields_partial_table_or_optimality(self):
        document = problem(['const', True]); self.save(document)
        result = P.assessment(document, budget_work=0)
        self.assertEqual(result['status'], 'Unknown')
        self.assertEqual(result['evidence_card']['result']['optimality'], 'not-claimed')
        self.assertEqual(result['evidence_card']['cost']['kind'], 'none')
        with self.assertRaises(BudgetStop): P.generate(self.path, budget_work=0)

    def test_euler_64_instances_match_independent_edge_subset_oracle(self):
        document = json.loads((FIXTURES / 'trails4.json').read_text())
        p = P.admit(document); relation = P.interpret(p, Work(BUDGET))
        self.assertEqual(len(relation.inputs), 64)
        for x, answers in zip(relation.inputs, relation.answers):
            self.assertEqual([json.loads(y) for y in answers], shift_oracle.answers(document, json.loads(x)))
        expected_empty = [x for x in range(64) if not shift_oracle.answers(document, x)]
        self.assertEqual(P.assessment(document, budget_work=BUDGET)['no_answer'], expected_empty)
        # A decision version also answers no: its answer relation is total.
        document['predicate'] = expr(['eq', ['var', 'y'], ['trail-exists', ['var', 'x'], ['const', 4]]])
        self.assertTrue(P.assessment(document, budget_work=BUDGET)['pointwise_realizable'])

    def test_records_variants_and_lists_have_counted_lossless_domains(self):
        document = problem(['const', True])
        document['types'] = {'Input': '{flag: bool, choices: list ..=1 of bool}', 'Answer': 'none | some(bool)'}
        p = P.admit(document)
        self.assertEqual(len(p.inputs), 6)
        self.assertEqual(len(p.universe), 3)
        self.assertEqual(json.loads(p.inputs[0]), {'flag': False, 'choices': []})
        result = P.assessment(document, budget_work=BUDGET)
        self.assertTrue(result['pointwise_realizable'])
        self.assertEqual(result['evidence_card']['evidence']['coverage']['pairs'], 18)

    def test_stale_source_and_unsupported_predicate_refuse(self):
        self.save(problem(['const', True]))
        table = P.generate(self.path, budget_work=BUDGET)
        self.save(problem(['const', False]))
        with self.assertRaisesRegex(ValueError, 'provenance'): require_provenance(table)
        document = problem(['const', True]); document['predicate']['schema'] = 'native-bytecode'
        with self.assertRaisesRegex(ValueError, 'native evaluator'): P.admit(document)
        document = problem(['const', True]); document['answers'] = [0]
        with self.assertRaisesRegex(ValueError, 'unknown keys'): P.admit(document)

    def test_cli_and_mcp_check_and_table(self):
        self.save(problem(['const', True])); output = Path(self.tmp.name) / 'table.json'
        from mcp import Bridge
        result = Bridge(None).call('zal_problem_check', {'card_path': str(self.path), 'budget_work': BUDGET})
        self.assertEqual(result, P.check_path(self.path, budget_work=BUDGET))
        here = Path(P.__file__).parent
        call = subprocess.run([sys.executable, '-B', str(here / 'run.py'), 'problem', 'table', str(self.path),
                               '--budget-work', str(BUDGET), '--out', str(output)], capture_output=True, text=True)
        self.assertEqual(call.returncode, 0, call.stderr)
        require_provenance(json.loads(output.read_text()))
        self.assertEqual(json.loads(call.stdout)['status'], 'Found')
        unknown = subprocess.run([sys.executable, '-B', str(here / 'run.py'), 'problem', 'table', str(self.path),
                                  '--budget-work', '0', '--out', str(output.with_name('absent.json'))], capture_output=True, text=True)
        self.assertEqual(unknown.returncode, 2)
        self.assertFalse(output.with_name('absent.json').exists())

if __name__ == '__main__': unittest.main()
