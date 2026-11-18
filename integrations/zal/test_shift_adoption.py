"""Public reproductions from the 2.8 round-one adoption review."""
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from finite_evidence import read_json
import shift_family
import shift_joint
import shift_search

HERE = Path(__file__).resolve().parent
COUNTER = HERE / 'examples/templates/bounded-counter.zal'
SHIFTS = HERE / 'examples/shifts'
STAY = HERE / 'examples/shift-joint/stay'


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def expression(term):
    return {'schema': 'zal/finite-expression/1', 'expression': term}


class AdoptionTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))

    def write(self, name, document):
        path = self.root / name
        path.write_text(json.dumps(document) + '\n')
        return path

    def cli(self, tool, *args):
        return subprocess.run([sys.executable, '-B', str(HERE / tool), *map(str, args)],
                              capture_output=True, text=True)

    def packet(self, process, status, code, out=None):
        self.assertEqual(process.returncode, code, process.stderr or process.stdout[:1600])
        self.assertTrue(process.stdout, process.stderr)
        result = json.loads(process.stdout)
        self.assertEqual(result['status'], status, process.stdout[:1600])
        if out:
            self.assertEqual(result, read_json(out / 'result.json'))
        return result

    def refused(self, process, reason):
        self.assertEqual(process.returncode, 2, process.stdout[:1600])
        self.assertEqual(process.stdout, '')
        result = json.loads(process.stderr)
        self.assertEqual(result['status'], 'refused')
        self.assertIn(reason, result['reason'])

    def counter(self, *, strength='exact', budget=391, concrete=False):
        # 391 is the recorded nonbinding whole-card allowance. The partial control
        # uses exactly the measured C=2 cost, below the C=4 cost of 167.
        accepts = {'program': expression(['const', True]),
                   'semantic_bound': {'steps': 1, 'reason': 'One Boolean expression node.'}}
        source = {'kind': 'zal-template', 'path': str(COUNTER), 'sha256': sha(COUNTER),
                  'accepting_output': accepts}
        target = source
        if concrete:
            path = self.root / 'target.zal'
            process = self.cli('run.py', 'instantiate', COUNTER, '--param', 'C=6', '--out', path)
            self.assertEqual(process.returncode, 0, process.stderr)
            target = {**source, 'kind': 'zal-model', 'form': 'finite-state-machine',
                      'path': path.name, 'sha256': sha(path)}
        base = {'schema': 'zal/shift-family-card/1', 'id': 'review-counter', 'source': source,
                'target': target, 'strength': strength, 'required': ['nonvacuity'],
                'encoder': expression(['var', 'x']),
                'semantic_bound': {'steps': 32, 'reason': 'Covers every expression node in the decoder.'}}
        base_path = self.write('base.json', base)
        for role, value in [('development', 2), ('held_out', 4)]:
            self.write(role + '.json', {'schema': 'zal/shift-family-values/1', 'id': role.replace('_', '-'),
                                        'reason': 'The listed adoption review binding.', 'values': [{'C': value}]})
        slots = ['if', ['eq', ['var', 'n'], ['const', 0]], ['hole', 'zero'], ['hole', 'more']]
        skeleton = ['let', 'n', ['get', ['get', ['var', 'x'], ['const', 'variables']], ['const', 'count']],
                    ['let', 'm', ['get', ['get', ['var', 'z'], ['const', 'variables']], ['const', 'count']],
                     ['record', {'class': ['const', 'Reject'], 'reason': ['const', 'full'],
                                 'state': ['get', ['var', 'z'], ['const', 'state']],
                                 'variables': ['record', {'count': slots}]}]]]
        return self.write('request.json', {
            'schema': 'zal/shift-search-request/2', 'id': 'review-counter-search',
            'base': {'path': base_path.name, 'sha256': sha(base_path)},
            'decoder': {'interface': "g: D x Y' -> Y", 'cases': ['zero', 'more'], 'skeleton': skeleton},
            'grammar': {'guards': [], 'rules': [], 'leaves': [{'text': 'capacity', 'expression': ['param', 'C']}],
                        'size_bound': {'nodes': 1, 'reason': 'The sole leaf.'}},
            'values': {'development': 'development.json', 'held_out': 'held_out.json',
                       'replay_held_out': 'held_out.json'},
            'budget_work': {'value': budget, 'reason': 'Measured bounded-counter control allowance.'},
            'replay_budget_work': {'value': 391, 'reason': 'Recorded whole-card control allowance.'},
            'machine_row_allowance': {'value': 5, 'reason': 'Source at C=4 has five rows.'},
            'card_allowance': {'value': 1, 'reason': 'One piece in the grammar.'},
            'replay_allowance': {'value': 1, 'reason': 'One whole decoder.'}})

    def search(self, request, status, code, *, tool='shift_family.py'):
        out = self.root / 'search'
        return out, self.packet(self.cli(tool, 'search', request, '--out', out), status, code, out)

    def test_c2_only_counter_agrees_with_whole_replay(self):
        _, result = self.search(self.counter(strength='sound-for-no'), 'Found', 0)
        self.assertEqual(result['evaluation']['syntactic_count'], 1)
        self.assertEqual(result['replays'][0]['scope'], 'finite checked at C in {2, 4}')

    def test_exact_counter_refutation_names_a_replayed_witness(self):
        out, result = self.search(self.counter(), 'Refuted', 1)
        self.assertTrue(result.get('refutation'), result['answer'])
        proof = result['refutation']
        self.assertEqual(proof['bindings'], {'C': 2})
        self.assertEqual(proof['obligation'], 'C1')
        receipt = Path(proof['evidence'])
        replay = out / 'witness-replay'
        checked = self.packet(self.cli('run.py', 'shift-check', receipt.with_name('card.json'),
                                       '--replay', receipt, '--budget-work', 391, '--out', replay),
                              'Refuted', 1, replay)
        self.assertEqual(receipt.read_bytes(), (replay / 'evidence.json').read_bytes())
        entries = checked['evidence_card']['evidence']['case_report']['cases']
        case = next(e for e in entries if e['case'] == proof['case'])
        self.assertEqual(case['fields']['outside']['first'], proof['witness'])

    def test_missing_refutation_confirmation_is_unknown(self):
        def changed_receipt(path, **options):
            result = shift_family.check_path(path, **options)
            for instance in result['development'] + result['held_out']:
                receipt = options['out'] / instance['artifacts'] / 'evidence.json'
                evidence = read_json(receipt)
                evidence['authority'] = 'changed after checking'
                receipt.write_text(json.dumps(evidence) + '\n')
            return result

        result = shift_search.search_path(self.counter(), out=self.root / 'search', _judge=changed_receipt)
        self.assertEqual(result['status'], 'Unknown')
        self.assertIn('refutation-replay-disagrees', result['blocked'])
        self.assertIsNone(result['evaluation'])

    def test_partial_counter_stops_with_frontier_and_no_refuted_exit(self):
        _, result = self.search(self.counter(budget=101), 'Unknown', 2)
        self.assertIsNone(result['evaluation'])
        self.assertEqual(result['frontier']['budget_stops'], [{'card': 0, 'bindings': {'C': 4}}])

    def test_fixed_plan_counts_the_concrete_target_used_by_search(self):
        request = self.counter(concrete=True)
        plan = self.packet(self.cli('shift_family.py', 'search', request, '--plan'), 'planned', 0)
        rows = plan['allowances']['machine_row_allowance']
        self.assertEqual(rows['needed'], 7)
        self.assertEqual(rows['per_binding'], {'{"C":2}': 7, '{"C":4}': 7})
        doc = read_json(request)
        doc['machine_row_allowance'] = {'value': rows['needed'], 'reason': 'Exact endpoint count from the plan.'}
        _, searched = self.search(self.write(request.name, doc), 'Refuted', 1)
        self.assertFalse(searched['blocked'])

    def joint_request(self, name='positive.json'):
        doc = read_json(STAY / name)
        doc['base']['path'] = str(STAY / doc['base']['path'])
        doc['values'] = {role: str(STAY / path) for role, path in doc['values'].items()}
        return doc

    def test_joint_plan_uses_concrete_targets_declared_syntax(self):
        doc = self.joint_request('contradiction.json')
        base = read_json(Path(doc['base']['path']))
        base['source']['path'] = str(STAY / base['source']['path'])
        target = self.root / 'target.en.zal'
        target.write_text("""ZAL version 2.
The finite state machine is stay_put.
The states are s.
The events are stay.
The context observations are none.
Initially the state is s.
Each step is atomic. Only the control state and the declared variables may change.
Otherwise reject because closed and keep the state unchanged.
The variable c is an integer from 0 to 2 inclusive, initially 0.
The variable p is an integer from 0 to 1 inclusive, initially 0.
Rule keep: when the state is s and the event is stay, if true, move to s.
""")
        base['target'].update(path=target.name, sha256=sha(target), syntax='english')
        base_path = self.write('base.json', base)
        doc['base'] = {'path': base_path.name, 'sha256': sha(base_path)}
        request = self.write('joint.json', doc)
        plan = self.packet(self.cli('shift_joint.py', 'search', request, '--plan'), 'planned', 0)
        self.assertEqual(plan['allowances']['machine_row_allowance']['per_binding']['{"C":1}'], 6)
        self.search(request, 'Refuted', 1, tool='shift_joint.py')

    def test_joint_cost_binding_must_be_integer_in_plan_and_search(self):
        doc = self.joint_request()
        doc['cost_binding'] = {'C': True}
        request = self.write('cost.json', doc)
        for args in [('--plan',), ('--out', self.root / 'search')]:
            with self.subTest(args=args):
                self.refused(self.cli('shift_joint.py', 'search', request, *args), 'integer binding required: C')

    def test_joint_unknown_packet_exits_two(self):
        self.search(STAY / 'vacuous/request.json', 'Unknown', 2, tool='shift_joint.py')

    def test_joint_report_keeps_every_distinct_native_diagnostic(self):
        def wrong_card(path, **options):
            result = shift_family.check_path(path, **options)
            result['family']['sha256'] = 'wrong probe identity'
            return result

        out = self.root / 'search'
        result = shift_joint.search_path(STAY / 'positive.json', out=out, _judge=wrong_card)
        self.assertEqual(result['status'], 'Unknown')
        diagnostics = out / 'native-report-checks.jsonl'
        self.assertTrue(diagnostics.is_file(), result['blocked'])
        reasons = [json.loads(line) for line in diagnostics.read_text().splitlines()]
        expected = {f'a probe packet judged another card: {p.name}' for p in (out / 'runs').iterdir()}
        # Stay has six distinct probe cards. The previous five-reason display lost one.
        self.assertEqual(set(reasons), expected)
        self.assertIn(f'{len(expected)} reason(s)', result['blocked'][0])

    def concrete_card(self, name='candidate.json'):
        doc = read_json(SHIFTS / 'identity.json')
        for side in ('source', 'target'):
            endpoint = SHIFTS / doc[side]['path']
            shutil.copyfile(endpoint, self.root / endpoint.name)
            doc[side]['path'] = endpoint.name
        return self.write(name, doc)

    def concrete_check(self, card, name, status='Found', code=0, *, budget=24, options=()):
        out = self.root / name
        self.packet(self.cli('run.py', 'shift-check', *options, card, '--budget-work', budget,
                             '--witness-mode', 'first', '--out', out), status, code, out)
        return out

    def candidate_list(self, *members):
        return self.write('list.json', {'schema': 'zal/shift-candidates/1', 'candidates': [
            {'id': path.stem, 'path': path.name, 'budget_work': 24} for path in members]})

    def test_candidate_replay_binds_selected_decoder_and_exact_bytes(self):
        card = self.concrete_card()
        manifest = self.candidate_list(card)
        check = self.concrete_check(manifest, 'first', options=('--candidates',))
        evidence = check / 'evidence.json'
        for revision in ('different valid decoder', 'same terms with different bytes'):
            original = card.read_bytes()
            doc = read_json(card)
            if revision == 'different valid decoder':
                doc['decoder']['program']['expression'] = ['const', 0]
                self.write(card.name, doc)
            else:
                card.write_bytes(original + b'\n')
            with self.subTest(revision=revision):
                second = self.concrete_check(manifest, 'second-' + revision, options=('--candidates',))
                self.assertNotEqual(evidence.read_bytes(), (second / 'evidence.json').read_bytes())
                self.refused(self.cli('run.py', 'shift-check', '--candidates', manifest, '--replay', evidence,
                                      '--budget-work', 24, '--out', self.root / 'replay'), 'replay mismatch')
            card.write_bytes(original)

    def test_candidate_replay_also_binds_an_unevaluated_member(self):
        first = self.concrete_card()
        later = self.concrete_card('later.json')
        manifest = self.candidate_list(first, later)
        check = self.concrete_check(manifest, 'first', options=('--candidates',))
        self.assertEqual(read_json(check / 'result.json')['candidates'][1]['result']['status'], 'NotEvaluated')
        later.write_bytes(later.read_bytes() + b'\n')
        self.refused(self.cli('run.py', 'shift-check', '--candidates', manifest, '--replay', check / 'evidence.json',
                              '--budget-work', 24, '--out', self.root / 'replay'), 'replay mismatch')

    def test_zero_row_unknown_receipts_claim_only_a_declared_domain(self):
        card = self.concrete_card()
        manifest = self.candidate_list(card)
        for args in ((), ('--candidates',)):
            with self.subTest(args=args):
                out = self.concrete_check(manifest if args else card, 'list' if args else 'one',
                                          'Unknown', 2, budget=1, options=args)
                evidence = read_json(out / 'evidence.json')
                self.assertFalse(evidence['evidence']['coverage']['completed'])
                self.assertIn('declared domain', evidence['shift_obligations']['scope'])
                self.assertNotIn('finite checked', evidence['shift_obligations']['scope'])

    def test_packet_replay_can_move_and_changed_endpoints_still_refuse(self):
        card = self.concrete_card()
        check = self.concrete_check(card, 'checked')
        moved = self.root / 'moved'
        moved.mkdir()
        shutil.copyfile(card, moved / card.name)
        doc = read_json(card)
        for path in {doc[side]['path'] for side in ('source', 'target')}:
            shutil.copyfile(self.root / path, moved / path)
        evidence = moved / 'evidence.json'
        shutil.copyfile(check / evidence.name, evidence)
        replay = self.concrete_check(moved / card.name, 'replayed', options=('--replay', evidence))
        self.assertEqual(evidence.read_bytes(), (replay / evidence.name).read_bytes())
        endpoint = moved / doc['source']['path']
        endpoint.write_bytes(endpoint.read_bytes() + b'\n')
        self.refused(self.cli('run.py', 'shift-check', moved / card.name, '--replay', evidence,
                              '--budget-work', 24, '--out', self.root / 'changed'), 'source digest mismatch')

    def test_family_candidates_surface_the_winning_scope(self):
        root = HERE / 'examples/shift-families/admissible'
        out = self.root / 'candidates'
        packet = self.packet(self.cli('shift_family.py', 'check', '--candidates', root / 'domain-controls.json',
                                      '--development', root / 'development.json', '--held-out', root / 'held-out.json',
                                      '--budget-work', 140, '--machine-row-allowance', 6, '--out', out),
                             'Found', 0, out)
        self.assertEqual(packet.get('selected_candidate'), 'inadmissible-only')
        self.assertIn('finite checked at C in {1, 2, 3, 4, 21}', packet['scope'])


if __name__ == '__main__':
    unittest.main()
