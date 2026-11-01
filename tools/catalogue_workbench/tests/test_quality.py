"""Quality grades: a pure function of the evidence an entry shows, where a check counts only once it was shown able
to fail in the same run, and a second independent method is needed for the top level."""
import copy
import json
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

import catalogue
from catalogue import quality


def item(check, state, basis='rechecked-now', caught=None, of=None, scope='stated scope', reason=None):
    value = {'check': check, 'state': state, 'basis': basis, 'scope': scope}
    if caught is not None:
        value['controls'] = {'caught': caught, 'of': of, 'what': 'planted cases'}
    if reason:
        value['reason'] = reason
    return value


def row(kind, evidence, contract=None, links=None, identifier=None):
    return {'id': identifier or f'{kind}:example', 'kind': kind, 'evidence': evidence, 'contract': contract or {},
            'links': links or {}}


FAMILY_LINKS = {'reference': {'independence': 'Shares no code with the implementation.'}}
X86 = {'target': 'x86_64-sysv-register/2'}
RV64I = {'target': 'rv64i-register/2'}


def kernel(contract, *extra, caught=1):
    return row('kernel', [item('decoded', 'decoded-machine-checked', caught=caught, of=1), *extra], contract,
               {'speed': None})


def met(grade):
    return {criterion['id']: criterion['met'] for criterion in grade['criteria']}


class Rules(unittest.TestCase):
    def test_a_family_whose_check_caught_every_mutant_is_tested_not_assured(self):
        grade = quality.grade(row('family', [item('finite', 'finite-checked', 'bound-record', 3, 3)],
                                  links=FAMILY_LINKS))
        self.assertEqual((grade['level'], grade['name']), (3, 'tested'))
        self.assertEqual(grade['next']['criterion'], 'second-method')
        self.assertIn('Shares no code', next(c['detail'] for c in grade['criteria']
                                             if c['id'] == 'independent-reference'))

    def test_a_check_never_shown_to_fail_stops_at_checked(self):
        for caught, of in ((2, 3), (0, 3)):
            grade = quality.grade(row('family', [item('finite', 'finite-checked', caught=caught, of=of)],
                                      links=FAMILY_LINKS))
            self.assertEqual(grade['level'], 2)
            self.assertEqual(grade['next']['criterion'], 'can-fail')
        grade = quality.grade(row('family', [item('finite', 'finite-checked')], links=FAMILY_LINKS))
        self.assertEqual((grade['level'], met(grade)['can-fail']), (2, False))

    def test_declared_recorded_or_stale_evidence_establishes_nothing(self):
        for basis, state in (('declared', 'finite-checked'), ('recorded', 'finite-checked'),
                             ('bound-record', 'stale')):
            grade = quality.grade(row('family', [item('finite', state, basis, 3, 3)], links=FAMILY_LINKS))
            self.assertEqual((grade['level'], grade['name']), (0, 'not established'), basis)

    def test_a_refutation_anywhere_is_level_zero_and_says_why(self):
        grade = quality.grade(kernel(X86, item('native', 'refuted', reason='mismatch'),
                                     item('calling-convention', 'abi-qualified')))
        self.assertEqual(grade['level'], 0)
        self.assertIn('native', grade['blocked_by'])
        self.assertEqual(grade['next']['criterion'], 'native')

    def test_an_x86_kernel_is_assured_only_with_native_execution_and_the_calling_convention(self):
        full = kernel(X86, item('calling-convention', 'abi-qualified', 'bound-record'),
                      item('native', 'native-tested', 'bound-record'))
        self.assertEqual(quality.grade(full)['level'], 4)
        no_native = kernel(X86, item('calling-convention', 'abi-qualified'))
        grade = quality.grade(no_native)
        self.assertEqual((grade['level'], grade['next']['criterion']), (3, 'second-method'))
        no_abi = kernel(X86, item('native', 'native-tested'),
                        item('calling-convention', 'not-established', reason='A-03'))
        self.assertEqual(quality.grade(no_abi)['level'], 3)
        grade = quality.grade(kernel(RV64I, item('calling-convention', 'abi-qualified')))
        self.assertEqual(grade['level'], 3)
        self.assertIn('RV64I', grade['next']['action'])
        self.assertEqual(quality.grade(kernel(X86, caught=0))['level'], 2)  # its planted kernel survived

    def test_a_kernels_reference_criterion_is_not_applicable_rather_than_met(self):
        """The decoded check compares the bytes with the entry's own specification, so no separate reference exists
        whose independence could be shown; the criterion is not applicable, never claimed as met."""
        for contract in (X86, RV64I):
            grade = quality.grade(kernel(contract, item('calling-convention', 'abi-qualified')))
            criterion = next(c for c in grade['criteria'] if c['id'] == 'independent-reference')
            self.assertIsNone(criterion['met'])
            self.assertTrue(criterion['detail'].startswith('not applicable'), criterion['detail'])
            self.assertEqual(grade['level'], 3)

    def test_an_x86_kernels_second_method_says_what_it_shares_with_the_first(self):
        grade = quality.grade(kernel(X86, item('calling-convention', 'abi-qualified'),
                                     item('native', 'native-tested', 'bound-record')))
        detail = next(c['detail'] for c in grade['criteria'] if c['id'] == 'second-method')
        self.assertIn('specification evaluator', detail)

    def test_a_timing_observation_never_changes_the_grade(self):
        base = kernel(X86, item('calling-convention', 'abi-qualified'), item('native', 'native-tested'))
        timed = copy.deepcopy(base)
        timed['evidence'].append(item('timing', 'stale', 'recorded'))
        self.assertEqual(quality.grade(base)['level'], quality.grade(timed)['level'])

    def test_recipes_climb_from_example_and_stop_at_their_shared_reference(self):
        fixture = item('fixture', 'example-agreement')
        grade = quality.grade(row('recipe', [fixture]))
        self.assertEqual((grade['level'], grade['next']['criterion']), (1, 'checked'))
        grade = quality.grade(row('recipe', [item('finite', 'finite-checked', 'bound-record', 1, 1), fixture]))
        self.assertEqual((grade['level'], grade['next']['criterion']), (2, 'independent-reference'))
        stale = quality.grade(row('recipe', [item('finite', 'finite-checked', caught=1, of=1),
                                             item('fixture', 'stale', reason='source changed')]))
        self.assertEqual(stale['level'], 0)  # every lower criterion must hold too

    def test_an_identity_needs_every_negative_control_refuted_and_a_64_bit_vector_test(self):
        vectors = item('concrete-64', 'vector-tested')
        grade = quality.grade(row('idiom', [item('solver-64', 'solver-proved', caught=18, of=18), vectors]))
        self.assertEqual(grade['level'], 4)
        self.assertIsNone(met(grade)['independent-reference'])  # not applicable to an equation
        grade = quality.grade(row('idiom', [item('solver-64', 'solver-proved', caught=17, of=18), vectors]))
        self.assertEqual(grade['level'], 2)
        # The small-width check reads literals at a smaller width: a related statement, never the second method.
        grade = quality.grade(row('idiom', [item('solver-64', 'solver-proved', caught=18, of=18),
                                            item('small-width', 'finite-checked')]))
        self.assertEqual(grade['level'], 3)

    def test_a_goal_without_a_refuted_plan_has_no_gauge(self):
        scan = item('independent-scan', 'finite-checked')
        grade = quality.grade(row('goal', [item('search', 'finite-checked', caught=0), scan]))
        self.assertEqual((grade['level'], grade['next']['criterion']), (2, 'can-fail'))

    def test_goals_stop_at_tested_because_one_evaluator_runs_every_plan(self):
        scan = item('independent-scan', 'finite-checked')
        grade = quality.grade(row('goal', [item('search', 'finite-checked', caught=3), scan]))
        self.assertEqual((grade['level'], grade['next']['criterion']), (3, 'second-method'))
        grade = quality.grade(row('goal', [item('search', 'finite-checked', caught=3)]))
        self.assertEqual((grade['level'], grade['next']['criterion']), (2, 'independent-reference'))
        larger = item('larger-tests', 'finite-checked', 'bound-record')
        plugin = [item('evaluation', 'finite-checked', 'bound-record', caught=9), scan]
        self.assertEqual(quality.grade(row('goal', plugin + [larger]))['level'], 3)
        grade = quality.grade(row('goal', plugin + [item('larger-tests', 'not-established', 'bound-record')]))
        self.assertEqual((grade['level'], grade['next']['criterion']), (2, 'larger-tests'))

    def test_components_measurements_and_negative_controls_are_not_graded(self):
        self.assertEqual(quality.grade(row('operator', []))['name'], 'component')
        self.assertEqual(quality.grade(row('palette', []))['name'], 'measured')
        control = quality.grade(row('idiom', [item('expected-counterexample', 'refuted', 'bound-record')],
                                    {'expected': 'refuted'}))
        self.assertEqual((control['level'], control['name']), (None, 'negative control'))
        self.assertTrue(control['criteria'][0]['met'])

    def test_speed_is_read_only_in_a_mode_whose_controls_passed(self):
        self.assertEqual(quality.speed(row('kernel', [], links={'speed': None}))['status'], 'not-measured')
        record = {'status': 'uncalibrated', 'modes': {'latency': 'withheld', 'throughput': 'withheld'},
                  'campaign': 'c/summary.json'}
        self.assertEqual(quality.speed(row('kernel', [], links={'speed': record}))['status'], 'withheld')
        record = dict(record, modes={'latency': 'improved', 'throughput': 'withheld'})  # one mode calibrated
        value = quality.speed(row('kernel', [], links={'speed': record}))
        self.assertEqual(value['status'], 'classified')
        self.assertIn('latency', value['detail'])

    def test_the_gap_pareto_counts_next_steps_most_frequent_first(self):
        rows = [dict(row('family', []), quality=quality.grade(row('family', [item('finite', 'finite-checked', caught=1,
                                                                                    of=1)], links=FAMILY_LINKS)))
                for _ in range(3)]
        rows.append(dict(row('recipe', []), quality=quality.grade(row('recipe', [item('fixture',
                                                                                      'example-agreement')]))))
        summary = quality.summarize(rows)
        self.assertEqual(summary['by_grade'], {'family': {'tested': 3}, 'recipe': {'example': 1}})
        self.assertEqual([(gap['kind'], gap['criterion'], gap['count']) for gap in summary['gaps']],
                         [('family', 'second-method', 3), ('recipe', 'checked', 1)])


class Listing(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows, cls.sources = catalogue.entries()

    def test_every_grade_is_backed_by_the_evidence_it_names(self):
        strong = {'finite-checked', 'solver-proved', 'decoded-machine-checked'}
        second = {'kernel': ('native', 'native-tested'), 'idiom': ('concrete-64', 'vector-tested')}
        core = {'goal': ('search', 'evaluation'), 'recipe': ('finite',), 'family': ('finite',), 'kernel': ('decoded',),
                'idiom': ('solver-64',)}
        for entry in self.rows:
            grade = entry['quality']
            if grade['level'] is None:
                continue
            established = [i for i in entry['evidence'] if i['basis'] in ('rechecked-now', 'bound-record')]
            with self.subTest(entry=entry['id']):
                self.assertEqual(grade, quality.grade(entry))  # recomputable from what the entry shows
                if any(i['state'] == 'refuted' for i in established):
                    self.assertEqual(grade['level'], 0)
                if grade['level'] >= 2:
                    items = [i for i in established if i['check'] in core[entry['kind']] and i['state'] in strong]
                    self.assertTrue(items)
                if grade['level'] >= 3:
                    controls = items[0]['controls']
                    self.assertGreater(controls['caught'], 0)
                    self.assertTrue(controls['of'] is None or controls['caught'] == controls['of'])
                if grade['level'] == 4:
                    check, state = second[entry['kind']]  # only kernels and idioms have a second method today
                    self.assertTrue(any(i['check'] == check and i['state'] == state for i in established))

    def test_known_gaps_are_shown_not_hidden(self):
        grades = {entry['id']: entry['quality'] for entry in self.rows}
        self.assertEqual(grades['goal:membership']['next']['criterion'], 'can-fail')  # only precondition refusals
        self.assertEqual(grades['goal:first-original-index']['level'], 3)
        recipe = grades['recipe:algo.bfs.v1']
        self.assertEqual((recipe['level'], recipe['next']['criterion']), (2, 'independent-reference'))
        for entry in self.rows:
            if entry['kind'] == 'kernel' and entry['contract']['target'].startswith('rv64i'):
                self.assertLessEqual(entry['quality']['level'], 3, entry['id'])

    def test_summary_grades_cover_every_graded_entry(self):
        value = catalogue.summary(self.rows, self.sources)
        graded = [entry for entry in self.rows if entry['quality'] is not None]
        self.assertEqual(sum(sum(bucket.values()) for bucket in value['by_grade'].values()), len(graded))
        counts = [gap['count'] for gap in value['quality_gaps']]
        self.assertEqual(counts, sorted(counts, reverse=True))
        self.assertEqual(sum(counts), sum(1 for entry in graded if entry['quality']['next']))

    def test_unverified_listings_carry_no_grade(self):
        self.assertTrue(all(entry['quality'] is None for entry in catalogue.entries(['family'], verify=False)[0]))


class Gauges(unittest.TestCase):
    """A gauge that stops detecting defects must lower the grade of everything it measured."""

    def test_every_library_target_has_a_planted_kernel_that_is_refuted_on_semantics(self):
        controls = catalogue._kernel_controls()
        targets = {json.loads(path.read_text())['problem']['target'] for directory in catalogue.KERNEL_DIRECTORIES
                   for path in (catalogue.MACHINE / directory).glob('*.json')}
        self.assertEqual(set(controls), targets)
        self.assertEqual({value['verdict'] for value in controls.values()}, {'counterexample'})

    def test_a_planted_kernel_that_survives_drops_its_target_to_checked(self):
        real = catalogue._kernel_controls()
        broken = dict(real, **{'x86_64-sysv-register/2': dict(real['x86_64-sysv-register/2'], verdict='equivalent')})
        with patch.object(catalogue, '_kernel_controls', return_value=broken):
            rows = catalogue.entries(['kernel'])[0]
        for entry in rows:
            with self.subTest(entry=entry['id']):
                if entry['contract']['target'] == 'x86_64-sysv-register/2':
                    self.assertEqual(entry['quality']['level'], 2)
                    self.assertEqual(entry['quality']['next']['criterion'], 'can-fail')
                else:
                    self.assertGreaterEqual(entry['quality']['level'], 3)

    def test_a_negative_control_that_stops_failing_drops_every_identity(self):
        record = json.loads(catalogue.RECORD.read_text())
        forged = copy.deepcopy(record)
        control = next(name for name, value in record['idioms'].items() if value['result']['z3_64'] == 'refuted')
        forged['idioms'][control]['result']['z3_64'] = 'holds'
        with patch.object(catalogue, '_record', return_value=forged):
            rows = catalogue.entries(['idiom'])[0]
        identities = [entry for entry in rows if entry['contract']['expected'] != 'refuted']
        self.assertTrue(identities)
        self.assertEqual({entry['quality']['level'] for entry in identities}, {2})
        self.assertFalse(next(entry for entry in rows if entry['id'] == 'idiom:' + control)
                         ['quality']['criteria'][0]['met'])

    def test_an_unreadable_idiom_file_counts_as_a_negative_control_not_caught(self):
        """A file the idiom tool refuses might be a negative control, so it joins the denominator: one unreadable
        file turns 18 of 18 into 18 of 19, and no identity's solver check counts as shown able to fail."""
        import idioms
        record = json.loads(catalogue.RECORD.read_text())
        shared = catalogue._shared_inputs('idioms', record['idiom_machine_code_modules'])
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp) / 'idioms'
            shutil.copytree(catalogue.MACHINE / 'idioms', folder)
            whole = catalogue._idiom_controls(idioms, folder, record, shared, live=False)
            (folder / 'zz-unreadable.json').write_text('{"name": ')
            broken = catalogue._idiom_controls(idioms, folder, record, shared, live=False)
        self.assertEqual(whole['caught'], whole['of'])
        self.assertEqual((broken['caught'], broken['of']), (whole['caught'], whole['of'] + 1))
        self.assertIn('unreadable', broken['what'])
        identity = row('idiom', [dict(item('solver-64', 'solver-proved'), controls=broken),
                                 item('concrete-64', 'vector-tested')])
        grade = quality.grade(identity)
        self.assertEqual((grade['level'], grade['next']['criterion']), (2, 'can-fail'))

    def test_a_plugin_goal_with_no_qualified_plan_is_not_checked(self):
        import server
        report = server.workload_report()
        broken = copy.deepcopy(report)
        broken['goals']['graph-reachability']['qualified_candidate_ids'] = []
        with patch.object(server, 'workload_report', return_value=broken):
            rows = catalogue.entries(['goal'])[0]
        graph = next(entry for entry in rows if entry['id'] == 'goal:graph-reachability')
        states = {i['check']: i['state'] for i in graph['evidence']}
        self.assertEqual((states['evaluation'], states['independent-scan']), ('not-established', 'not-established'))
        self.assertEqual(graph['quality']['level'], 0)

    def test_a_counterexample_in_the_larger_experiment_refutes_the_goal(self):
        import server
        report = server.workload_report()
        broken = copy.deepcopy(report)
        broken['goals']['batch-lower-bounds']['status_counts']['MISMATCH'] = 2
        with patch.object(server, 'workload_report', return_value=broken):
            rows = catalogue.entries(['goal'])[0]
        batch = next(entry for entry in rows if entry['id'] == 'goal:batch-lower-bounds')
        self.assertEqual(next(i['state'] for i in batch['evidence'] if i['check'] == 'larger-tests'), 'refuted')
        self.assertEqual(batch['quality']['level'], 0)
        self.assertEqual(catalogue.EXIT_FOR['refuted'], 1)

    def test_the_vector_test_catches_a_false_identity_and_refuses_a_vacuous_one(self):
        import idioms
        base = idioms.load(catalogue.MACHINE / 'idioms' / 'absolute-value.json')
        false = dict(base, rhs=['add', base['rhs'], ['const', '1']])
        self.assertEqual(catalogue._idiom_vectors(idioms, false)['state'], 'refuted')
        narrow = dict(base, precondition=['eq', ['input', base['inputs'][0]], ['const', '12345678901']])
        evidence = catalogue._idiom_vectors(idioms, narrow)
        self.assertEqual(evidence['state'], 'not-established')  # one admitted input is too few for a test
        self.assertEqual(catalogue._idiom_vectors(idioms, base)['state'], 'vector-tested')

    def test_a_recheck_that_cannot_run_natively_keeps_the_recorded_counterexample(self):
        record = json.loads(catalogue.RECORD.read_text())
        forged = copy.deepcopy(record)
        forged['kernels']['kernels/abs-x86']['result']['native'] = 'mismatch'
        native = catalogue._machine_module('machine_code.native')
        with patch.object(catalogue, '_record', return_value=forged), \
                patch.object(native, 'unsupported_host', return_value='no native runner on this host'):
            value = catalogue.recheck('kernel:abs-x86')
        states = [i['state'] for i in value['evidence'] if i['check'] == 'native']
        self.assertEqual(sorted(states), ['not-established', 'refuted'])
        self.assertEqual((value['status'], value['quality']['level']), ('refuted', 0))

    def test_an_independent_scan_that_disagrees_refutes_the_goal(self):
        import independent_oracle
        real = independent_oracle.full_check

        def missing_one(goal, depth=None):
            value = real(goal, depth)
            return dict(value, qualified_candidate_ids=value['qualified_candidate_ids'][1:])
        with patch.object(independent_oracle, 'full_check', side_effect=missing_one):
            rows = catalogue.entries(['goal'])[0]
        for entry in rows:
            scan = next(i for i in entry['evidence'] if i['check'] == 'independent-scan')
            self.assertEqual(scan['state'], 'refuted', entry['id'])
            self.assertEqual(entry['quality']['level'], 0)


if __name__ == '__main__':
    unittest.main()
