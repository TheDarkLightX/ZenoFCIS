"""Quality assurance: all target answers, separate bounds, and independent cases."""
from copy import deepcopy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import shift_check as judge
from finite_evidence import read_json, sha
from finite_program import Work, Fault, BudgetStop, compile_program, evaluate
from oracles import shift_oracle

HERE = Path(__file__).resolve().parent
FIXTURES = HERE / 'examples/shifts'
# Caller QA allowance: each small fixture has at most 64 x 2 predicate pairs;
# the graph predicate declares its own combinatorial execution bound.
BUDGET = 1000000


def expr(term):
    return {'schema': 'zal/finite-expression/1', 'expression': term}


def problem(predicate, input_type='int 0..=1', answer_type='int 0..=1'):
    return {'schema': 'zal/problem-card/1', 'id': 'fixture',
            'types': {'Input': input_type, 'Answer': answer_type}, 'instance_type': 'Input',
            'answer_type': 'Answer', 'predicate': expr(predicate),
            'semantic_bound': {'steps': 100, 'reason': 'QA predicate has fewer than 100 visited terms'},
            'assumptions': []}


class ShiftTests(unittest.TestCase):
    def run_fixture(self, name, budget=BUDGET):
        return judge.check_path(FIXTURES / (name + '.json'), budget_work=budget, witness_mode='first')

    def test_T1_tool_enumerates_omitted_valid_target_answer(self):
        result = self.run_fixture('T1')
        self.assertEqual(result['status'], 'Refuted')
        self.assertEqual(result['failures'][0]['target_answer'], 1)
        self.assertEqual(result['failures'][0]['obligation'], 'C1')
        self.assertEqual(result['rows'][0]['target_answers'], [0, 1])
        proposed = read_json(FIXTURES / 'T1.json')
        proposed['answers'] = [0]
        with self.assertRaisesRegex(ValueError, 'unknown keys'):
            judge.check(proposed, base=FIXTURES, budget_work=BUDGET, witness_mode='first')

    def test_T2_nonvacuity_and_existence_preservation(self):
        result = self.run_fixture('T2')
        self.assertEqual(result['status'], 'Refuted')
        self.assertEqual({f['obligation'] for f in result['failures']}, {'C2', 'nonvacuity'})
        self.assertEqual({f['input'] for f in result['failures']}, {1})
        self.assertFalse(result['evidence_card']['shift_obligations']['total_transfer'])

    def test_T3_semantic_bound_refutes_instead_of_unknown(self):
        result = self.run_fixture('T3')
        self.assertEqual(result['status'], 'Refuted')
        self.assertEqual(result['failures'][0]['reason'], 'semantic-bound-exceeded')
        self.assertEqual(result['failures'][0]['obligation'], 'decoder')

    def test_T4_unknown_never_erases_found(self):
        result = judge.candidates(FIXTURES / 'T4.json', budget_work=BUDGET, witness_mode='first')
        self.assertEqual(result['status'], 'Found')
        self.assertEqual(result['selected_candidate'], 'known')
        self.assertEqual(result['evidence_card']['result']['optimality'], 'unresolved')
        self.assertEqual(result['evidence_card']['result']['unresolved_obligations'], ['candidate:cheaper-unchecked'])
        self.assertEqual(result['candidates'][0]['result']['status'], 'Unknown')

    def test_T5_cost_ranking_refused_here(self):
        document = read_json(FIXTURES / 'T5.json')
        with self.assertRaisesRegex(ValueError, 'unknown keys'):
            judge.check(document, base=FIXTURES, budget_work=BUDGET, witness_mode='first')
        result = self.run_fixture('identity')
        self.assertEqual(result['evidence_card']['cost']['kind'], 'none')
        self.assertEqual(result['evidence_card']['result']['optimality'], 'not-claimed')

    def test_every_fixture_agrees_with_independent_oracle(self):
        for name in ('T1', 'T2', 'T3', 'identity', 'euler4', 'degree4', 'degree5-exact', 'degree5-no'):
            with self.subTest(name=name):
                shift = read_json(FIXTURES / (name + '.json'))
                source, target = [read_json(FIXTURES / shift[side]['path']) for side in ('source', 'target')]
                expected = shift_oracle.check(source, target, shift)
                result = self.run_fixture(name)
                self.assertEqual({f['obligation'] for f in result['failures']}, expected)
                self.assertEqual(result['status'], 'Refuted' if expected else 'Found')

    def test_connectivity_counterexample_needs_five_simple_graph_vertices(self):
        self.assertEqual(self.run_fixture('euler4')['status'], 'Found')
        self.assertEqual(self.run_fixture('degree4')['status'], 'Found')
        result = self.run_fixture('degree5-exact')
        self.assertEqual(result['status'], 'Refuted')
        self.assertTrue(result['failures'][0]['input'])
        self.assertEqual(self.run_fixture('degree5-no')['status'], 'Found')

    def test_budget_mid_enumeration_is_unknown(self):
        full = self.run_fixture('identity')
        work = full['evidence_card']['evidence']['coverage']['work']
        for budget in (0, work - 1):
            result = self.run_fixture('identity', budget)
            self.assertEqual(result['status'], 'Unknown')
            self.assertFalse(result['evidence_card']['shift_obligations']['total_transfer'])

    def test_encoder_domain_and_source_digest_are_checked(self):
        shift = read_json(FIXTURES / 'identity.json')
        shift['encoder'] = expr(['const', 9])
        result = judge.check(shift, base=FIXTURES, budget_work=BUDGET, witness_mode='first')
        self.assertEqual(result['failures'][0]['reason'], 'encoder-output-outside-target-domain')
        shift['source']['sha256'] = '0' * 64
        with self.assertRaisesRegex(ValueError, 'digest mismatch'):
            judge.check(shift, base=FIXTURES, budget_work=BUDGET, witness_mode='first')

    def test_invalid_endpoint_predicate_never_passes(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'bad.json'
            path.write_text(json.dumps(problem(['div', ['const', 1], ['const', 0]])))
            shift = read_json(FIXTURES / 'identity.json')
            shift['source'] = {'kind': 'problem-card', 'path': str(path), 'sha256': sha(path.read_bytes())}
            with self.assertRaisesRegex(ValueError, 'predicate fault'):
                judge.check(shift, base=FIXTURES, budget_work=BUDGET, witness_mode='first')

    def test_decoder_interface_is_enforced_even_on_unused_branches(self):
        shift = read_json(FIXTURES / 'identity.json')
        shift['decoder']['interface'] = "g: Y' -> Y"
        shift['decoder']['program'] = expr(['if', ['const', False], ['var', 'x'], ['var', 'z']])
        with self.assertRaisesRegex(ValueError, 'unknown expression variable'):
            judge.check(shift, base=FIXTURES, budget_work=BUDGET, witness_mode='first')

    def test_strength_cannot_drop_its_obligation(self):
        shift = read_json(FIXTURES / 'T1.json')
        shift['required'] = []
        self.assertEqual(judge.check(shift, base=FIXTURES, budget_work=BUDGET, witness_mode='first')['status'], 'Refuted')
        shift['strength'] = 'sound-for-no'
        self.assertEqual(judge.check(shift, base=FIXTURES, budget_work=BUDGET, witness_mode='first')['status'], 'Found')

    def test_cli_mcp_parity_and_source_ownership(self):
        from mcp import Bridge
        # The MCP tool names no mode, like the command line below, so both follow the judge's default mode
        # (shift_witness.DEFAULT_MODE; test_shift_default checks which mode that is).
        expected = judge.check_path(FIXTURES / 'identity.json', budget_work=BUDGET)
        result = Bridge(None).call('zal_shift_check', {'card_path': str(FIXTURES / 'identity.json'), 'budget_work': BUDGET})
        self.assertEqual(result, expected)
        for bad_budget in (True, -1):
            with self.assertRaises(ValueError):
                Bridge(None).call('zal_shift_check', {'card_path': str(FIXTURES / 'identity.json'), 'budget_work': bad_budget})
        with tempfile.TemporaryDirectory() as tmp:
            call = subprocess.run([sys.executable, '-B', str(HERE / 'run.py'), 'shift-check', str(FIXTURES / 'identity.json'),
                                   '--budget-work', str(BUDGET), '--out', str(Path(tmp) / 'out')], capture_output=True, text=True)
            self.assertEqual(call.returncode, 0, call.stderr)
            self.assertEqual(json.loads(call.stdout), expected)
        original = read_json(FIXTURES / 'identity.json')
        saved = deepcopy(original)
        result = judge.check(original, base=FIXTURES, budget_work=BUDGET, witness_mode='first')
        result['evidence_card']['execution_semantics']['semantic_bound']['steps'] = 0
        self.assertEqual(original, saved)


class ExpressionTests(unittest.TestCase):
    def test_lazy_branch_bound_and_distinct_verifier_budget(self):
        p = compile_program(expr(['if', ['const', True], ['const', 7], ['div', ['const', 1], ['const', 0]]]), set())
        self.assertEqual(evaluate(p, {}, 3, Work(3)), (7, 3))
        with self.assertRaisesRegex(Fault, 'semantic-bound'):
            evaluate(p, {}, 2, Work(4))
        with self.assertRaises(BudgetStop):
            evaluate(p, {}, 3, Work(2))

    def test_boolean_integer_alias_and_output_ownership(self):
        p = compile_program(expr(['eq', ['const', True], ['const', 1]]), set())
        self.assertEqual(evaluate(p, {}, 3, Work(3))[0], False)
        environment = {'x': {'items': [1, 2]}}
        p = compile_program(expr(['var', 'x']), {'x'})
        result, _ = evaluate(p, environment, 1, Work(1))
        result['items'].append(3)
        self.assertEqual(environment, {'x': {'items': [1, 2]}})

    def test_unknown_operations_and_out_of_range_literals_refuse(self):
        for term in (['python', 'pass'], ['const', 1 << 128], ['const', 1.5]):
            with self.assertRaises(ValueError):
                compile_program(expr(term), set())


if __name__ == '__main__':
    unittest.main()
