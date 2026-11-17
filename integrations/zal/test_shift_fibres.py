"""Offline quality assurance on fibre feedback from our production shift judge."""
from copy import deepcopy
import itertools
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import shift_check as judge
from finite_evidence import read_json, sha
from test_shift_check import BUDGET, FIXTURES, expr, problem
from test_shift_witness import capture_cli, shipped_shifts
from zal_notation.core import MAX_BYTES, canonical

# A literal generated control: redundant members force real deletion; the
# three pairwise-overlapping sets require a conflict certificate of size three.
CONTROL_SETS = ({0}, {1}, {0, 1, 2}, {0, 1}, {1, 2}, {0, 2},
                {0, 1, 2}, {1, 2}, {2}, {0})
CONTROL_ENCODING = (0, 0, 0, 1, 1, 1, 1, 2, 2, 3)
CONTROL_TARGET_INPUTS = 5  # includes one genuinely empty fibre
CONTROL_UNIVERSE = frozenset({0, 1, 2})


def expression_nodes(term):
    # These generated predicates have only eager scalar operators, so one
    # visit per expression node is an exact semantic execution bound.
    return 1 + sum(expression_nodes(arg) for arg in term[1:] if type(arg) is list)


def generated(root, sets=CONTROL_SETS, encoding=CONTROL_ENCODING,
              target_inputs=CONTROL_TARGET_INPUTS, current=0, decision=False):
    root = Path(root)
    root.mkdir(parents=True, exist_ok=True)
    source = problem(['or', *[
        ['and', ['eq', ['var', 'x'], ['const', x]],
         ['or', *[['eq', ['var', 'y'], ['const', z]] for z in sorted(answers)]]]
        for x, answers in enumerate(sets)]],
        input_type=f'int 0..={len(sets) - 1}', answer_type='int 0..=2')
    target = problem(['eq', ['var', 'y'], ['const', current]],
                     input_type=f'int 0..={target_inputs - 1}', answer_type='int 0..=2')
    if decision:
        for endpoint, term in ((source, ['eq', ['mod', ['var', 'x'], ['const', 2]], ['const', 0]]),
                               (target, ['const', False])):
            endpoint.pop('predicate')
            endpoint.update(form='decision', decision=expr(term))
            endpoint['types']['Answer'] = 'bool'
    refs = {}
    for side, endpoint in (('source', source), ('target', target)):
        body = endpoint['decision' if decision else 'predicate']['expression']
        endpoint['semantic_bound'] = {'steps': expression_nodes(body),
                                      'reason': 'Exact node count of an eager scalar control predicate'}
        path = root / (side + '.json')
        path.write_text(json.dumps(endpoint))
        refs[side] = {'kind': 'problem-card', 'path': str(path), 'sha256': sha(path.read_bytes())}
    encoder = ['const', encoding[-1]]
    for x, y in reversed(list(enumerate(encoding[:-1]))):
        encoder = ['if', ['eq', ['var', 'x'], ['const', x]], ['const', y], encoder]
    return {'schema': judge.PROFILE, **refs, 'encoder': expr(encoder),
            'decoder': {'interface': "g: Y' -> Y", 'program': expr(['var', 'z'])},
            'strength': 'exact', 'required': ['nonvacuity'],
            'semantic_bound': {'steps': BUDGET, 'reason': 'QA bound for the finite literal control encoding'}}


def detail(result):
    return result['evidence_card']['evidence']


def intersection(sets, universe=CONTROL_UNIVERSE):
    result = set(universe)
    for values in sets:
        result.intersection_update(values)
    return result


class FibreDefinitionTests(unittest.TestCase):
    def check_control(self, result, sets, encoding, current, universe=CONTROL_UNIVERSE):
        report = detail(result)['fibre_report']
        self.assertTrue(report['completed'])
        self.assertTrue(report['membership_complete'])
        self.assertEqual(report['target_answer_universe'], sorted(universe))
        self.assertEqual(len(report['fibres']), CONTROL_TARGET_INPUTS)
        counts = dict(fixable_fibres=0, conflicting_fibres=0, unknown_fibres=0,
                      failing_inputs_fixable=0, failing_inputs_conflicting=0,
                      failing_inputs_unknown=0, unencoded_inputs=0)
        for y, fibre in enumerate(report['fibres']):
            members = [x for x, value in enumerate(encoding) if value == y]
            common = intersection([sets[x] for x in members], universe)
            classification = 'fixable' if common else 'conflicting'
            self.assertEqual(fibre['encoded'], y)
            self.assertEqual(fibre['size'], len(members))
            self.assertEqual(fibre['known_inputs'], len(members))
            self.assertEqual(fibre['failing_inputs'], sum(current not in sets[x] for x in members))
            self.assertEqual(fibre['current_target_answers'], [current])
            self.assertEqual(fibre['classification'], classification)
            self.assertEqual(fibre['empty'], not members)
            counts[classification + '_fibres'] += 1
            counts['failing_inputs_' + classification] += fibre['failing_inputs']
            if common:
                self.assertEqual(fibre['acceptable_target_answers'], sorted(common))
                self.assertNotIn('minimal_conflicting_subset', fibre)
            else:
                certificate = fibre['minimal_conflicting_subset']
                inputs = [row['input'] for row in certificate]
                self.assertEqual(len(inputs), len(set(inputs)))
                self.assertTrue(set(inputs) <= set(members))
                for row in certificate:
                    self.assertEqual(row['acceptable_target_answers'], sorted(sets[row['input']]))
                self.assertFalse(intersection([sets[x] for x in inputs], universe))
                # Deletion argument: removing ANY retained member restores a
                # witness. Every proper subset omits one such member, so its
                # intersection is nonempty too. This is inclusion minimality.
                for removed in inputs:
                    self.assertTrue(intersection([sets[x] for x in inputs if x != removed], universe))
        self.assertEqual(report['totals'], counts)

    def test_empty_intersection_is_conflicting_and_fixable_answers_are_exact(self):
        with tempfile.TemporaryDirectory() as tmp:
            result = judge.check(generated(tmp), budget_work=BUDGET, witness_mode='fibres')
            self.assertEqual(result['status'], 'Refuted')
            self.check_control(result, CONTROL_SETS, CONTROL_ENCODING, 0)

    def test_conflicting_subsets_are_minimal_by_deletion_including_size_three(self):
        with tempfile.TemporaryDirectory() as tmp:
            result = judge.check(generated(tmp), budget_work=BUDGET, witness_mode='fibres')
            self.check_control(result, CONTROL_SETS, CONTROL_ENCODING, 0)
            fibres = detail(result)['fibre_report']['fibres']
            self.assertEqual([len(f['minimal_conflicting_subset']) for f in fibres if f['classification'] == 'conflicting'], [2, 3])

    def test_generated_family_permuted_answers_current_rules_and_member_order(self):
        with tempfile.TemporaryDirectory() as tmp:
            for permutation, reverse, current in itertools.product(
                    itertools.permutations(CONTROL_UNIVERSE), (False, True), CONTROL_UNIVERSE):
                sets = tuple({permutation[z] for z in s} for s in CONTROL_SETS)
                encoding = CONTROL_ENCODING
                if reverse:
                    sets, encoding = sets[::-1], encoding[::-1]
                document = generated(tmp, sets=sets, encoding=encoding, current=current)
                result = judge.check(document, budget_work=BUDGET, witness_mode='fibres')
                self.check_control(result, sets, encoding, current)

    def test_singleton_conflict_and_empty_fibres(self):
        with tempfile.TemporaryDirectory() as tmp:
            result = judge.check(generated(tmp, sets=(set(),), encoding=(0,)),
                                 budget_work=BUDGET, witness_mode='fibres')
            self.check_control(result, (set(),), (0,), 0)
            self.assertEqual(len(detail(result)['fibre_report']['fibres'][0]['minimal_conflicting_subset']), 1)

    def test_decision_form_false_is_an_answer(self):
        with tempfile.TemporaryDirectory() as tmp:
            # Inputs 0 and 1 disagree but are merged; input 2 is fixable by true.
            document = generated(tmp, sets=({0}, {0}, {0}), encoding=(0, 0, 1), decision=True)
            result = judge.check(document, budget_work=BUDGET, witness_mode='fibres')
            self.check_control(result, ({True}, {False}, {True}), (0, 0, 1), False, {False, True})

    def test_x_dependent_decoder_faults_and_alternative_answer_do_not_change_verdict(self):
        with tempfile.TemporaryDirectory() as tmp:
            document = generated(tmp, sets=({0}, {1}), encoding=(0, 0))
            # The current answer z=0 is sound using x. An alternative z=2
            # faults; the reporting evaluation must not create a judge failure.
            document['decoder'] = {'interface': "g: D x Y' -> Y", 'program': expr(
                ['if', ['eq', ['var', 'z'], ['const', 2]],
                 ['div', ['const', 1], ['const', 0]], ['var', 'x']])}
            result = judge.check(document, budget_work=BUDGET, witness_mode='fibres')
            self.assertEqual(result['status'], 'Found')
            self.assertEqual(result['failures'], [])
            self.assertEqual(detail(result)['fibre_report']['fibres'][0]['acceptable_target_answers'], [0, 1])

    def test_decoded_boolean_and_integer_are_canonically_distinct(self):
        with tempfile.TemporaryDirectory() as tmp:
            document = generated(tmp, sets=({0},), encoding=(0,), decision=True)
            document['decoder']['program'] = expr(['const', 0])
            result = judge.check(document, budget_work=BUDGET, witness_mode='fibres')
            fibre = detail(result)['fibre_report']['fibres'][0]
            self.assertEqual(fibre['classification'], 'conflicting')
            self.assertEqual(fibre['minimal_conflicting_subset'][0]['acceptable_target_answers'], [])

    def test_multiple_current_answers_fail_once_per_input_and_empty_current_set_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            document = generated(tmp, sets=({0}, {0}), encoding=(0, 0))
            target_path = Path(tmp) / 'target.json'
            target = read_json(target_path)
            for predicate, expected in ((['const', True], 2), (['const', False], 2)):
                target['predicate'] = expr(predicate)
                target_path.write_text(json.dumps(target))
                document['target']['sha256'] = sha(target_path.read_bytes())
                result = judge.check(document, budget_work=BUDGET, witness_mode='fibres')
                fibre = detail(result)['fibre_report']['fibres'][0]
                self.assertEqual(fibre['failing_inputs'], expected)
                self.assertEqual(fibre['classification'], 'fixable')
                self.assertEqual(fibre['acceptable_target_answers'], [0])


class FibreBoundaryTests(unittest.TestCase):
    def test_no_fibre_is_classified_from_partial_membership_or_partial_rows(self):
        with tempfile.TemporaryDirectory() as tmp:
            document = generated(tmp, sets=({0}, {1}), encoding=(0, 1))
            full = judge.check(document, budget_work=BUDGET, witness_mode='first')
            used = detail(full)['coverage']['work']
            saw_complete_and_unknown = False
            for budget in range(used + 1):
                first = judge.check(document, budget_work=budget, witness_mode='first')
                result = judge.check(document, budget_work=budget, witness_mode='fibres')
                self.assertEqual(result['status'], first['status'], budget)
                self.assertEqual(result['checked_parts'], first['checked_parts'], budget)
                self.assertEqual(result['failures'], first['failures'], budget)
                coverage = detail(result)['coverage']
                for key, value in detail(first)['coverage'].items():
                    self.assertEqual(coverage[key], value, (budget, key))
                report = detail(result)['fibre_report']
                if not report['membership_complete']:
                    self.assertTrue(all(f['classification'] == 'unknown' for f in report['fibres']))
                    self.assertTrue(all(f['size'] is None for f in report['fibres']))
                if budget == used - 1:
                    self.assertTrue(report['membership_complete'])
                    self.assertEqual(report['fibres'][0]['classification'], 'fixable')
                    self.assertEqual(report['fibres'][1]['classification'], 'unknown')
                    self.assertIsNone(report['fibres'][1]['failing_inputs'])
                    saw_complete_and_unknown = True
                if not coverage['completed']:
                    self.assertIsNone(detail(result)['failure_counts'])
            self.assertTrue(saw_complete_and_unknown)

    def test_reporting_is_separately_charged_and_output_is_measured_and_bounded(self):
        import shift_fibres
        import shift_witness
        with tempfile.TemporaryDirectory() as tmp:
            result = judge.check(generated(tmp), budget_work=BUDGET, witness_mode='fibres')
            coverage = detail(result)['coverage']
            report = detail(result)['fibre_report']
            charges = report['work']
            self.assertEqual(coverage['witness_work'],
                             len(shift_witness.FAILURE_OBLIGATIONS) * (coverage['visited_inputs'] + 1) + sum(charges.values()))
            self.assertEqual(charges['partition'], CONTROL_TARGET_INPUTS + len(CONTROL_SETS))
            self.assertEqual(charges['answers'], len(CONTROL_SETS) * len(CONTROL_UNIVERSE) * 2)
            self.assertGreater(charges['deletion'], 0)
            self.assertEqual(coverage['total_work'], coverage['work'] + coverage['witness_work'])
            output = detail(result)['fibre_output']
            self.assertEqual(output['canonical_bytes'], len(canonical(report).encode()))
            self.assertEqual(output['fibre_bound'], CONTROL_TARGET_INPUTS)
            self.assertEqual(output['subset_input_bound'], len(CONTROL_SETS))
            self.assertEqual(output['acceptable_answer_bound'], CONTROL_TARGET_INPUTS * len(CONTROL_UNIVERSE))
            self.assertEqual(output['exchange_byte_bound'], MAX_BYTES)
            self.assertEqual(output['fibres'], CONTROL_TARGET_INPUTS)
            self.assertEqual(output['subset_inputs'], 5)
            self.assertEqual(output['acceptable_answers'], 5)
            self.assertEqual(output['subset_answers'], 8)
            self.assertEqual(output['subset_answer_bound'], len(CONTROL_SETS) * len(CONTROL_UNIVERSE))
            # A reduced injected transport allowance exercises the production
            # refusal branch without generating a large, unrelated endpoint.
            with patch.object(shift_fibres, 'MAX_BYTES', output['canonical_bytes'] - 1):
                with self.assertRaisesRegex(ValueError, 'fibres.*MAX_BYTES'):
                    judge.check(generated(tmp), budget_work=BUDGET, witness_mode='fibres')

    def test_encoder_fault_is_excluded_and_unsupported_forms_refuse_by_name(self):
        with tempfile.TemporaryDirectory() as tmp:
            document = generated(tmp, sets=({0}, {1}), encoding=(0, CONTROL_TARGET_INPUTS))
            result = judge.check(document, budget_work=BUDGET, witness_mode='fibres')
            self.assertEqual(result['status'], 'Refuted')
            report = detail(result)['fibre_report']
            self.assertTrue(report['completed'])
            self.assertEqual(report['totals']['unencoded_inputs'], 1)
            self.assertEqual(report['fibres'][0]['size'], 1)
            document.pop('decoder')
            document['strength'], document['required'] = 'sound-for-no', []
            with self.assertRaisesRegex(ValueError, 'fibres.*decoder'):
                judge.check(document, budget_work=BUDGET, witness_mode='fibres')
            for side in ('source', 'target'):
                document = generated(tmp)
                path = Path(tmp) / (side + '.json')
                endpoint = read_json(path)
                endpoint['form'] = 'optimization'
                path.write_text(json.dumps(endpoint))
                document[side]['sha256'] = sha(path.read_bytes())
                with self.assertRaisesRegex(ValueError, 'fibres.*' + side + '.*optimization'):
                    judge.check(document, budget_work=BUDGET, witness_mode='fibres')

    def test_report_has_no_input_or_retained_result_aliases(self):
        with tempfile.TemporaryDirectory() as tmp:
            document = generated(tmp)
            original = deepcopy(document)
            result = judge.check(document, budget_work=BUDGET, witness_mode='fibres')
            clean = deepcopy(result)
            report = detail(result)['fibre_report']
            report['fibres'][0]['minimal_conflicting_subset'][0]['acceptable_target_answers'].append('changed')
            self.assertEqual(document, original)
            self.assertEqual(judge.check(document, budget_work=BUDGET, witness_mode='fibres'), clean)

    def test_candidate_evidence_owns_its_report_snapshots(self):
        result = judge.candidates(FIXTURES / 'T4.json', budget_work=BUDGET, witness_mode='fibres')
        evidence_before = deepcopy(detail(result)['fibre_reports'])
        child = result['candidates'][-1]['result']
        detail(child)['fibre_report']['completed'] = 'changed'
        self.assertEqual(detail(result)['fibre_reports'], evidence_before)

    def test_result_and_candidate_output_refuse_without_truncation(self):
        import shift_fibres
        with tempfile.TemporaryDirectory() as tmp:
            document = generated(tmp)
            result = judge.check(document, budget_work=BUDGET, witness_mode='fibres')
            result_bytes = len(canonical(result).encode())
            self.assertGreater(result_bytes, detail(result)['fibre_output']['canonical_bytes'])
            # Place the allowance strictly between report and result sizes.
            # Changing the allowance also changes its emitted decimal digits.
            between_report_and_result = (result_bytes + detail(result)['fibre_output']['canonical_bytes']) // 2
            with patch.object(shift_fibres, 'MAX_BYTES', between_report_and_result):
                with self.assertRaisesRegex(ValueError, 'fibres.*MAX_BYTES'):
                    judge.check(document, budget_work=BUDGET, witness_mode='fibres')
            path = FIXTURES / 'T4.json'
            result = judge.candidates(path, budget_work=BUDGET, witness_mode='fibres')
            child_bytes = max(len(canonical(r['result']).encode()) for r in result['candidates'])
            self.assertGreater(len(canonical(result).encode()), child_bytes)
            with patch.object(shift_fibres, 'MAX_BYTES', child_bytes + 1):
                with self.assertRaisesRegex(ValueError, 'fibres.*MAX_BYTES'):
                    judge.candidates(path, budget_work=BUDGET, witness_mode='fibres')

    def test_fibre_policy_refuses_irrelevant_seed_and_k(self):
        for options, reason in (({'witness_seed': 0}, 'witness-seed'), ({'witnesses': 1}, 'witnesses')):
            with self.assertRaisesRegex(ValueError, reason):
                judge.check_path(FIXTURES / 'identity.json', budget_work=BUDGET, witness_mode='fibres', **options)

    def test_cli_replay_and_candidate_scope_reproduce_reports_and_refuse_mode_mismatch(self):
        for filename, schema in (('T1.json', judge.PROFILE), ('T4.json', 'zal/shift-candidates/1')):
            path = FIXTURES / filename
            code, raw = capture_cli(path, schema, ('--witness-mode', 'fibres'))
            self.assertIn('evidence.json', raw)
            with tempfile.TemporaryDirectory() as tmp:
                evidence_path = Path(tmp) / 'evidence.json'
                evidence_path.write_bytes(raw['evidence.json'])
                replay_code, replayed = capture_cli(path, schema, ('--witness-mode', 'fibres', '--replay', str(evidence_path)))
                self.assertEqual((replay_code, replayed), (code, raw))
                bad_code, bad = capture_cli(path, schema, ('--witness-mode', 'first', '--replay', str(evidence_path)))
                self.assertEqual(bad_code, 2)
                self.assertIn('witness-mode mismatch', json.loads(bad['stderr'])['reason'])
                evidence = json.loads(raw['evidence.json'])
                if schema == judge.PROFILE:
                    evidence['evidence']['fibre_report']['fibres'][0]['classification'] = 'tampered'
                else:
                    evidence['evidence']['fibre_reports'][0]['report']['completed'] = 'tampered'
                evidence_path.write_text(json.dumps(evidence))
                refused_code, refused = capture_cli(path, schema, ('--witness-mode', 'fibres', '--replay', str(evidence_path)))
                self.assertEqual(refused_code, 2)
                self.assertIn('evidence replay mismatch', json.loads(refused['stderr'])['reason'])

    def test_every_shipped_card_preserves_verdict_claims_and_stage1_counts(self):
        for path, schema in shipped_shifts():
            function = judge.candidates if schema.endswith('candidates/1') else judge.check_path
            with self.subTest(path=path):
                try:
                    first = function(path, budget_work=BUDGET, witness_mode='first')
                except (ValueError, OSError, KeyError, TypeError):
                    with self.assertRaises((ValueError, OSError, KeyError, TypeError)):
                        function(path, budget_work=BUDGET, witness_mode='fibres')
                    continue
                counted = function(path, budget_work=BUDGET, witness_mode='first-k', witnesses=1)
                result = function(path, budget_work=BUDGET, witness_mode='fibres')
                self.assertEqual(result['status'], first['status'])
                pairs = [(result, counted, first)]
                if 'candidates' in result:
                    pairs += [(a['result'], b['result'], c['result']) for a, b, c in zip(
                        result['candidates'], counted['candidates'], first['candidates'])]
                    self.assertEqual(detail(result)['coverage']['witness_work'], sum(
                        detail(c['result'])['coverage']['witness_work'] for c in result['candidates']))
                for actual, counts, legacy in pairs:
                    self.assertEqual(actual['status'], legacy['status'])
                    self.assertEqual(actual.get('checked_parts'), legacy.get('checked_parts'))
                    self.assertEqual(detail(actual).get('failure_counts'), detail(counts).get('failure_counts'))
                    for key, value in detail(legacy)['coverage'].items():
                        self.assertEqual(detail(actual)['coverage'][key], value)


if __name__ == '__main__':
    unittest.main()
