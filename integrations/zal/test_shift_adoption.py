"""Public reproductions and route agreement for the 2.8 adoption reviews."""
from contextlib import redirect_stderr, redirect_stdout
from copy import deepcopy
import hashlib
from io import StringIO
from itertools import product
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from finite_evidence import read_json
import shift_family
import shift_joint
import shift_search
import shift_check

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
        self.assertIn(proof['witness'], checked['evidence_card']['evidence']['witnesses'])
        self.assertEqual(result['enumeration']['designs_checked'],1)

    def test_missing_refutation_confirmation_is_unknown(self):
        def changed_receipt(path, **options):
            result = shift_family.check_path(path, **options)
            for instance in result['development'] + result['held_out']:
                receipt = options['out'] / instance['artifacts'] / 'evidence.json'
                receipt.rename(receipt.with_suffix('.unavailable'))
            return result

        try:
            result = shift_search.search_path(self.counter(), out=self.root / 'search', _judge=changed_receipt)
        except (KeyError, OSError, ValueError) as error:
            self.fail('A missing confirmation must return an Unknown packet: ' + str(error))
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

    def stay_grammar(self, *, depends_on_target=False, passing_piece=True):
        request = self.joint_request()
        request['values']['replay_held_out'] = request['values']['held_out']
        root = ['var', 'z' if depends_on_target else 'x']
        count = ['get', ['get', root, ['const', 'variables']], ['const', 'c']]
        variable = 'x' if depends_on_target else 'count'
        guard = ['eq', ['var', variable], ['const', 0]]
        left = {'text': 'a-copy' if passing_piece else 'a-fault',
                'expression': ['var', 'z'] if passing_piece else ['const', 0]}
        right = {'text': 'b-empty', 'expression': ['const', None]}
        request['decoder'] = {
            'interface': "g: Y' -> Y" if depends_on_target else "g: D x Y' -> Y",
            'skeleton': ['let', variable, count, ['if', guard, ['shared', 'a'], ['shared', 'b']]],
            'menus': {'a': [left, right], 'b': [right, left]},
        }
        request['fold_allowance'] = {'value': 4, 'reason': 'Two choices in each menu, one slice per decoder.'}
        request['card_allowance'] = {'value': 8, 'reason': 'Four decoders times two uniform images.'}
        request['replay_allowance'] = {'value': 16, 'reason': 'Four decoders times four encoder tables.'}
        base = read_json(STAY / 'base.json')
        for side in ('source', 'target'):
            base[side]['path'] = str(STAY / base[side]['path'])
        return request, base

    def family_args(self, request):
        return ('--development', self.root / request['values']['development'],
                '--held-out', self.root / request['values']['held_out'],
                '--budget-work', request['budget_work']['value'],
                '--machine-row-allowance', request['machine_row_allowance']['value'],
                '--witness-mode', 'first-k', '--witnesses', 1)

    def stay_tables(self, base):
        key = ['get', ['get', ['var', 'x'], ['const', 'variables']], ['const', 'p']]
        for p0, p1 in product((0, 1), repeat=2):
            card = deepcopy(base)
            card['encoder']['expression'][1]['variables'][1]['p'] = [
                'if', ['eq', key, ['const', 0]], ['const', p0],
                ['if', ['eq', key, ['const', 1]], ['const', p1], ['const', 'no-table-entry']]]
            yield f'{p0}{p1}', card

    def stay_whole_cards(self, request, base):
        decoder = request['decoder']
        for table, card in self.stay_tables(base):
            for a, b in product(decoder['menus']['a'], decoder['menus']['b']):
                term = deepcopy(decoder['skeleton'])
                term[3][2:] = [a['expression'], b['expression']]
                whole = {**card, 'decoder': {'interface': decoder['interface'], 'program': expression(term)}}
                yield table, self.write(f'{request["id"]}-{table}-{a["text"]}-{b["text"]}.json', whole)

    def assert_replayed_refutation(self, result, request, label):
        proof = result.get('refutation')
        self.assertIsInstance(proof, dict, result.get('answer'))
        listed = [value for role in ('development', 'held_out')
                  for value in read_json(self.root / request['values'][role])['values']]
        self.assertIn(proof['bindings'], listed)
        receipt = Path(proof['evidence'])
        replay = self.root / (label + '-confirmation')
        checked = self.packet(self.cli('run.py', 'shift-check', receipt.with_name('card.json'), '--replay', receipt,
                                       '--budget-work', request['budget_work']['value'], '--out', replay),
                              'Refuted', 1, replay)
        self.assertEqual(receipt.read_bytes(), (replay / 'evidence.json').read_bytes())
        detail = checked['evidence_card']['evidence']
        witnesses = detail['witnesses']
        if 'case' in proof:
            case = next(entry for entry in detail['case_report']['cases'] if entry['case'] == proof['case'])
            witnesses = [case['failures'][proof['obligation']]['first']]
        self.assertIn(proof['witness'], witnesses)

    def test_target_bound_x_is_refused_for_branch_packing(self):
        request, base = self.stay_grammar(depends_on_target=True)
        identity = next(path for _, path in self.stay_whole_cards(request, base)
                        if path.stem.endswith('01-a-copy-a-copy'))
        self.packet(self.cli('shift_family.py', 'check', identity, *self.family_args(request),
                             '--out', self.root / 'whole-identity'), 'Found', 0, self.root / 'whole-identity')
        request['probe_packing'] = 'whole-decoder'
        _, whole = self.search(self.write('whole-request.json', request), 'Found', 0, tool='shift_joint.py')
        self.assertEqual(whole['evaluation']['syntactic_count'], 1)
        request['probe_packing'] = 'branches'
        path = self.write('packed-request.json', request)
        for options in [('--plan',), ('--out', self.root / 'packed')]:
            with self.subTest(options=options):
                self.refused(self.cli('shift_joint.py', 'search', path, *options), 'packing needs a dispatch')
        self.assertFalse((self.root / 'packed').exists())

    def test_slot_skeleton_with_repeated_visits_is_refused(self):
        for unrolled in (False, True):
            with self.subTest(unrolled=unrolled):
                request = read_json(self.counter())
                base_path = self.root / 'base.json'
                base = read_json(base_path)
                get = lambda field: ['get', ['var', 'z'], ['const', field]]
                fields = ('class', 'state')
                def piece(field, slow):
                    return ['if', ['const', not slow], get(field), ['let', 'scratch', ['const', 0], get(field)]]
                common = ['const', 9] if unrolled else ['sum', 'n', ['const', [1] * 9], ['var', 'n']]
                skeleton = ['let', 'padding', common, ['record', {
                    'class': ['hole', 'every', 'class'], 'state': ['hole', 'every', 'state'],
                    'reason': get('reason'), 'variables': get('variables')}]]
                decoder = {'interface': "g: D x Y' -> Y", 'skeleton': skeleton, 'cases': ['every'],
                           'slots': list(fields)}
                menus = {}
                for field, texts in zip(fields, (('a-fast', 'b-slow'), ('b-fast', 'a-slow'))):
                    menus[field] = {'guards': [], 'rules': [],
                                    'leaves': [{'text': label, 'expression': piece(field, slow)}
                                               for slow, label in enumerate(texts)],
                                    'size_bound': {'nodes': shift_search.nodes(piece(field, True)),
                                                   'reason': 'Exact AST node count of both choices.'}}
                bound = shift_search.nodes(skeleton) + sum(m['size_bound']['nodes'] for m in menus.values())
                base['semantic_bound'] = {'steps': bound, 'reason': 'Exact expanded node count in the review.'}
                self.write(base_path.name, base)
                request.update(base={'path': base_path.name, 'sha256': sha(base_path)}, decoder=decoder,
                               grammar={'slots': menus},
                               budget_work={'value': len(fields) * request['budget_work']['value'],
                                            'reason': 'The counter allowance per slot.'},
                               card_allowance={'value': 2, 'reason': 'Two diagonal probes.'},
                               replay_allowance={'value': 4, 'reason': 'Four whole decoders.'})
                request['replay_budget_work'] = request['budget_work']
                path = self.write('slot-request.json', request)
                for a, b in product((False, True), repeat=2):
                    whole = deepcopy(skeleton)
                    for field, slow in zip(fields, (a, b)):
                        whole[3][1][field] = piece(field, slow)
                    member = self.write('slot-member.json', {**base, 'decoder': {
                        'interface': decoder['interface'], 'program': expression(whole)}})
                    dest = self.root / f'whole-{unrolled}-{a}-{b}'
                    fault = not unrolled and a and b
                    result = self.packet(self.cli('shift_family.py', 'check', member, *self.family_args(request),
                                                  '--out', dest), 'Refuted' if fault else 'Found', int(fault), dest)
                    if fault:
                        self.assertIn('semantic-bound-exceeded', json.dumps(result['refutations']))
                out = self.root / f'slots-{unrolled}'
                if unrolled:
                    result = self.packet(self.cli('shift_family.py', 'search', path, '--out', out), 'Found', 0, out)
                    self.assertEqual(len(result['evaluation']['smallest']['decoders']), 4)
                else:
                    for options in (('--plan',), ('--out', out)):
                        self.refused(self.cli('shift_family.py', 'search', path, *options), 'slot skeleton must be loop-free')
                    self.assertFalse(out.exists())

    def test_missing_variable_operand_refuses_both_cli_modes(self):
        fixed = read_json(self.counter(strength='sound-for-no'))
        joint = self.joint_request()
        for tool, request, entry in [('shift_family.py', fixed, fixed['grammar']['leaves'][0]),
                                     ('shift_joint.py', joint, joint['decoder']['menus']['d'][0])]:
            for term, reason in [(['var'], 'var needs one variable name'),
                                 (['var', 'missing'], 'not bound at its holes')]:
                entry['expression'] = term
                path = self.write('incomplete.json', request)
                out = self.root / 'incomplete'
                for args in [('--plan',), ('--out', out)]:
                    with self.subTest(tool=tool, term=term, args=args):
                        self.refused(self.cli(tool, 'search', path, *args), reason)
                        self.assertFalse(out.exists())

    def test_relocated_relative_zal_export_replays(self):
        packet = self.root / 'export-packet'
        packet.mkdir()
        source = packet / 'source.zal'
        shutil.copyfile(SHIFTS / 'review/always_accept.zal', source)
        exported = self.cli('run.py', 'export', source, '--out', packet / 'export')
        self.assertEqual(exported.returncode, 0, exported.stderr)
        table = self.root / 'table.json'
        generated = self.cli('run.py', 'table', packet / 'export', '--model-source', source, '--out', table)
        self.assertEqual(generated.returncode, 0, generated.stderr)
        ref = {'kind': 'zal-export', 'path': 'export', 'model_source': source.name,
               'sha256': read_json(table)['origin']['source_sha256'],
               'accepting_output': {'program': expression(['const', True]),
                                    'semantic_bound': {'steps': 1, 'reason': 'One constant.'}}}
        card = self.write('export-packet/card.json', {**read_json(SHIFTS / 'identity.json'), 'source': ref, 'target': ref})
        budget = next(entry['budget_work'] for entry in read_json(SHIFTS / 'T4.json')['candidates'] if entry['id'] == 'known')
        checked = self.concrete_check(card, 'initial', budget=budget)
        evidence = packet / 'evidence.json'
        shutil.copyfile(checked / evidence.name, evidence)
        self.concrete_check(card, 'in-place', budget=budget, options=('--replay', evidence))
        moved = self.root / 'relocated'
        shutil.copytree(packet, moved)
        replay = self.concrete_check(moved / card.name, 'moved-replay', budget=budget,
                                     options=('--replay', moved / evidence.name))
        self.assertEqual(evidence.read_bytes(), (replay / evidence.name).read_bytes())
        recorded = read_json(evidence)['problem']['statement']
        self.assertEqual((recorded['path'], recorded['model_source']), ('export', source.name))

    def test_joint_replay_only_stop_exits_two(self):
        request = self.joint_request()
        request['replay_budget_work'] = {'value': 406, 'reason': 'Measured maximum across all eight Stay replays at J.'}
        _, result = self.search(self.write('replay-stop.json', request), 'Unknown', 2, tool='shift_joint.py')
        self.assertEqual(result['evaluation']['syntactic_count'], 8)
        self.assertEqual(len(result['replays']), 8)
        self.assertTrue(all(r['agrees_at_J'] and r['bindings']['{"C":3}']['verdict'] == 'Unknown'
                            for r in result['replays']))

    def test_all_routes_agree_with_whole_card_enumeration(self):
        for label, passing, parameter in [('complement', True, False), ('empty', False, False),
                                           ('parameter', True, True)]:
            with self.subTest(grammar=label):
                request, base = self.complementary_stay(passing=passing, parameter=parameter)
                request['id'] = label
                members, winners = [], {}
                for table, card in self.stay_whole_cards(request, base):
                    checked = self.cli('shift_family.py', 'check', card, *self.family_args(request),
                                       '--out', self.root / card.stem)
                    self.assertIn(checked.returncode, (0, 1), checked.stderr)
                    if checked.returncode == 0:
                        self.assertNotIn(table, winners, 'multiple passing decoders for this table')
                        winners[table] = card
                    members.append({'id': card.stem, 'path': card.name, 'sha256': sha(card)})
                self.assertEqual(list(winners), ['01'] if passing else [])
                self.assertEqual(len(members), 16)

                def verdict(tool, args, name, exists):
                    out = self.root / name
                    result = self.packet(self.cli(tool, *args, '--out', out),
                                         'Found' if exists else 'Refuted', 0 if exists else 1, out)
                    if not exists:
                        self.assert_replayed_refutation(result, request, name)
                    return result

                def match_design(replay, winner):
                    card = Path(replay['card'])
                    self.assertEqual(replay['card_sha256'], sha(card))
                    for key in ('encoder', 'decoder'):
                        self.assertEqual(read_json(card)[key], read_json(winner)[key])

                manifest = self.write(label + '-list.json', {'schema': shift_family.CANDIDATES, 'candidates': members})
                listed = verdict('shift_family.py', ('check', '--candidates', manifest, *self.family_args(request)),
                                 label + '-list', bool(winners))
                for entry in listed['candidates']:
                    native = entry['result']
                    self.assertEqual(native['family']['sha256'], entry['sha256'])
                    for role in ('development', 'held_out'):
                        expected = Path(request['values'][role])
                        self.assertEqual(native['value_sets'][role]['sha256'], sha(expected))
                        self.assertEqual([row['bindings'] for row in native[role]], read_json(expected)['values'])
                    if not passing:
                        self.assert_replayed_refutation(entry, request, entry['id'])
                if passing:
                    self.assertEqual(listed['selected_candidate'], winners['01'].stem)
                else:
                    self.assertEqual(listed['judge_calls']['confirmation_instances'], len(members))
                    total = sum(read_json(Path(e['refutation']['evidence']))['evidence']['coverage']['work']
                                for e in listed['candidates'])
                    self.assertEqual(listed['judge_calls']['confirmation_work'], total)

                base_path = self.write(label + '-joint-base.json', base)
                request['base'] = {'path': base_path.name, 'sha256': sha(base_path)}
                for route, probes in [('whole-decoder', 8), ('branches', 4)]:
                    request['probe_packing'] = route
                    path = self.write(label + '-' + route + '.json', request)
                    result = verdict('shift_joint.py', ('search', path), label + '-' + route, bool(winners))
                    self.assertEqual(result['evaluation']['syntactic_count'], len(winners))
                    self.assertEqual(result['judge_calls']['probe_cards'], probes)
                    if passing:
                        self.assertEqual(len(result['replays']), 1)
                        match_design(result['replays'][0], winners['01'])
                for table, card in self.stay_tables(base):
                    fixed = self.fixed_stay(request, card, label + '-fixed')
                    path = self.write(label + '-fixed.json', fixed)
                    result = verdict('shift_family.py', ('search', path), label + '-fixed-' + table, table in winners)
                    self.assertEqual(result['evaluation']['syntactic_count'], int(table in winners))
                    if table in winners:
                        self.assertEqual(len(result['replays']), 1)
                        match_design(result['replays'][0], winners[table])
                    else:
                        rows = [json.loads(line) for line in
                                Path(result['refutations']['path']).read_text().splitlines()]
                        confirmed = [row for row in rows if row.get('replay_confirmed')]
                        pieces = shift_search.admit(path)['pieces'][None]
                        if not any(case['dead'] for case in result['per_case'].values()):
                            self.assertEqual({row['piece']['id'] for row in confirmed}, {p['id'] for p in pieces})
                        self.assertEqual(result['judge_calls']['confirmation_instances'], len(confirmed))
                        self.assertEqual(result['judge_calls']['confirmation_work'], sum(
                            read_json(Path(row['evidence']))['evidence']['coverage']['work'] for row in confirmed))
                        for index, row in enumerate(confirmed):
                            self.assert_replayed_refutation({'refutation': {
                                **row['scope'], **row['cause'], 'evidence': row['evidence']}},
                                request, label + '-fixed-' + table + '-' + str(index))

    def fixed_stay(self, request, base, label):
        card = self.write(label + '-base.json', base)
        skeleton = deepcopy(request['decoder']['skeleton'])
        skeleton[3][2:] = [['hole', 'equal'], ['hole', 'different']]
        fixed = {key: request[key] for key in ('values', 'budget_work', 'replay_budget_work',
                                               'machine_row_allowance', 'replay_allowance')}
        fixed.update(schema=shift_search.REQUEST, id=label, base={'path': card.name, 'sha256': sha(card)},
                     decoder={'interface': request['decoder']['interface'], 'skeleton': skeleton,
                              'cases': ['equal', 'different']},
                     grammar={'guards': [], 'rules': [], 'leaves': request['decoder']['menus']['a'],
                              'size_bound': {'nodes': 6, 'reason': 'Largest piece has six nodes.'}},
                     card_allowance={'value': 2, 'reason': 'At most two pieces per case.'})
        return fixed

    def complementary_stay(self, *, passing=True, parameter=False):
        request, base = self.stay_grammar()
        skeleton = request['decoder']['skeleton']
        c = skeleton[2]
        p = deepcopy(c)
        p[2] = ['const', 'p']
        skeleton[2] = ['add', c, p]
        guard = ['eq', ['var', skeleton[1]], ['param', 'C'] if parameter else ['const', 1]]
        skeleton[3][1] = guard
        leaves = [
            {'text': 'when-equal', 'expression': ['if', guard, ['var', 'z'], ['const', None]]},
            {'text': 'when-different', 'expression': ['if', guard, ['const', None], ['var', 'z']]
             if passing else ['if', guard, ['var', 'z'], ['const', False]]},
        ]
        request['decoder']['menus'] = {'a': leaves, 'b': leaves}
        return request, base

    def stay_routes(self, request, base):
        fixed = self.fixed_stay(request, base, 'fixed')
        yield 'fixed', shift_search, 'shift_family.py', self.write('fixed.json', fixed)
        for route in ('whole-decoder', 'branches'):
            joint = {**request, 'base': fixed['base'], 'probe_packing': route}
            yield route, shift_joint, 'shift_joint.py', self.write(route + '.json', joint)

    def wrong_value_list(self):
        directory = HERE / 'examples/shift-families'
        entries = read_json(directory / 'candidates.json')['candidates'][1:]
        manifest = self.write('wrong-at-value.json', {'schema': shift_family.CANDIDATES, 'candidates': [
            {**entry, 'path': str(directory / entry['path'])} for entry in entries]})
        values = read_json(directory / 'held-out.json')
        return manifest, values, {'development': directory / 'development.json',
                                 'held_out': self.write('held.json', values),
                                 'budget_work': 391, 'machine_row_allowance': 7,
                                 'witness_mode': 'first-k', 'witnesses': 1}

    def test_family_list_uses_one_binding_set_even_during_member_delivery(self):
        manifest, values, options = self.wrong_value_list()
        held = options['held_out']
        five, six = ({**values, 'values': [{'C': c}]} for c in (5, 6))
        for version, selected in ((five, 'wrong-only-at-6'), (six, 'wrong-only-at-5')):
            self.write(held.name, version)
            normal = shift_family.candidates(manifest, **options, out=self.root / selected)
            self.assertEqual((normal['status'], normal['selected_candidate']), ('Found', selected))
        original = self.write(held.name, five).read_bytes()
        replacement = self.write('replacement.json', six).read_bytes()
        real = shift_family._check_path
        packets = []

        def edited(path, **kwargs):
            packet = real(path, **kwargs)
            packets.append(packet)
            if len(packets) == 1:
                self.write('incoming.json', six).replace(held)
            return packet

        out = self.root / 'edited'
        with patch.object(shift_family, '_check_path', side_effect=edited):
            so, se = StringIO(), StringIO()
            with redirect_stdout(so), redirect_stderr(se):
                code = shift_family.main(list(map(str, (
                    'check', '--candidates', manifest, '--development', options['development'],
                    '--held-out', held, '--budget-work', options['budget_work'], '--machine-row-allowance',
                    options['machine_row_allowance'], '--witness-mode', 'first-k', '--witnesses', 1, '--out', out))))
        self.assertEqual(held.read_bytes(), replacement)
        self.assertEqual(code, 2, so.getvalue()[:1000])
        self.assertEqual(so.getvalue(), '')
        self.assertEqual(json.loads(se.getvalue())['status'], 'refused')
        self.assertIn('changed during checking', se.getvalue())
        self.assertFalse((out / 'result.json').exists())
        self.assertEqual([p['value_sets']['held_out']['sha256'] for p in packets],
                         [hashlib.sha256(original).hexdigest()] * 2)

    def test_search_plans_read_an_aliased_value_file_once(self):
        request, base = self.stay_grammar()
        held = Path(request['values']['held_out'])
        self.assertEqual(held, Path(request['values']['replay_held_out']))
        for route, engine, _, path in self.stay_routes(request, base):
            with self.subTest(route=route), patch.object(shift_family, 'read_bytes',
                                                        wraps=shift_family.read_bytes) as read:
                self.assertEqual(engine.plan_path(path)['status'], 'planned')
                self.assertEqual(sum(Path(args[0]) == held for args, _ in read.call_args_list), 1)

    def test_positive_child_must_check_the_selected_family_on_all_routes(self):
        request, base = self.stay_grammar()
        request['values']['replay_held_out'] = str(STAY / 'replay-held-out.json')
        base['target'] = deepcopy(base['source'])
        base['encoder']['expression'][1]['variables'][1]['c'] = [
            'get', ['get', ['var', 'x'], ['const', 'variables']], ['const', 'c']]
        bad = ['if', ['eq', ['param', 'C'], ['const', 3]],
               ['const', {'class': 'Accept', 'reason': None, 'state': 's', 'variables': {'p': 0, 'c': 0}}],
               ['var', 'z']]
        good = [*bad[:2], ['var', 'z'], ['var', 'z']]
        request['decoder']['menus'] = {k: [{'text': 'fails-at-three', 'expression': bad}] for k in ('a', 'b')}
        saved = {}
        real = shift_family.check_path

        def replace(term):
            if term == bad:
                return good
            return [replace(child) for child in term] if type(term) is list else term

        for route, engine, _, path in self.stay_routes(request, base):
            with self.subTest(route=route):
                normal = engine.search_path(path, out=self.root / (route + '-normal'))
                self.assertEqual(normal['status'], 'Unknown')
                selected = Path(normal['replays'][0]['card'])
                self.assertEqual(normal['replays'][0]['status'], 'Refuted')
                family = read_json(selected)
                decoder = family['decoder']['program']
                decoder['expression'] = replace(decoder['expression'])
                other = self.write(route + '-other.json', family)
                saved[route] = selected, other
                def displaced(card, **kwargs):
                    picked = other if card.parent.name == 'replay-cards' else card
                    result = real(picked, **kwargs)
                    if picked == other:
                        self.assertEqual(result['status'], 'Found')
                    return result
                out = self.root / (route + '-wrong-family')
                with self.assertRaisesRegex(ValueError, 'another family'):
                    engine.search_path(path, out=out, _judge=displaced)
                self.assertFalse((out / 'result.json').exists())
        selected, other = saved['fixed']
        manifest = self.write('selected.json', {'schema': shift_family.CANDIDATES, 'candidates': [
            {'id': 'selected', 'path': str(selected), 'sha256': sha(selected)}]})
        options = {'development': request['values']['development'], 'held_out': request['values']['replay_held_out'],
                   'budget_work': request['replay_budget_work']['value'], 'machine_row_allowance': 8,
                   'witness_mode': 'first-k', 'witnesses': 1}
        normal = shift_family.candidates(manifest, **options, out=self.root / 'list-normal')
        self.assertEqual((normal['status'], normal['refutation']['bindings']), ('Refuted', {'C': 3}))
        native_member = shift_family._check_path
        def displaced_member(card, **kwargs):
            self.assertEqual(card, selected)
            result = native_member(other, **kwargs)
            self.assertEqual(result['status'], 'Found')
            return result
        out = self.root / 'list-wrong-family'
        with patch.object(shift_family, '_check_path', side_effect=displaced_member):
            with self.assertRaisesRegex(ValueError, 'another family'):
                shift_family.candidates(manifest, **options, out=out)
        self.assertFalse((out / 'result.json').exists())

    def test_malformed_base_skeleton_and_menu_refuse_before_plan_or_search(self):
        for component, term, reason in [('base', ['record'], 'record fields required'),
                                         ('base', ['const'], 'const arity'),
                                         ('skeleton', ['const'], 'const arity'),
                                         ('menu', ['const'], 'const arity')]:
            request, base = self.stay_grammar()
            if component == 'base':
                base['encoder']['expression'] = term
            if component == 'menu':
                request['decoder']['menus']['a'][0]['expression'] = term
            for route, _, tool, path in self.stay_routes(request, base):
                if component == 'skeleton':
                    route_request = read_json(path)
                    decoder = route_request['decoder']
                    # The malformed let value is outside the derived dispatch.
                    decoder['skeleton'] = ['let', 'unused', term, decoder['skeleton']]
                    self.write(path.name, route_request)
                out = self.root / (component + '-' + term[0] + '-' + route + '-malformed')
                args_list = [('--plan',), ('--out', out)]
                if route != 'fixed':
                    # The family CLI also dispatches joint requests.
                    args_list += [('family-entry', '--plan'), ('family-entry', '--out', out.with_suffix('.family'))]
                for args in args_list:
                    with self.subTest(component=component, term=term, route=route, args=args):
                        command = tool
                        if args[0] == 'family-entry':
                            command, args = 'shift_family.py', args[1:]
                        self.refused(self.cli(command, 'search', path, *args), reason)
                        if args[0] == '--out':
                            self.assertFalse(args[1].exists())

    def test_late_list_confirmation_is_required(self):
        manifest, _, options = self.wrong_value_list()
        normal = shift_family.candidates(manifest, **options, out=self.root / 'normal')
        self.assertEqual(normal['status'], 'Refuted')
        self.assertEqual([row.get('refutation', {}).get('bindings') for row in normal['candidates']],
                         [{'C': 5}, {'C': 6}])
        real = shift_check.replay_path
        calls = []
        out = self.root / 'late'

        def displaced(card, receipt, **kwargs):
            calls.append(card)
            if card.is_relative_to(out / '1'):
                receipt = out / '1/development/0/evidence.json'
            return real(card, receipt, **kwargs)

        with patch.object(shift_check, 'replay_path', side_effect=displaced):
            with self.assertRaisesRegex(ValueError, 'replay mismatch'):
                shift_family.candidates(manifest, **options, out=out)
        self.assertEqual(len(calls), 2)
        self.assertFalse((out / 'result.json').exists())

    def test_negative_confirmations_obey_replay_allowance(self):
        request, base = self.complementary_stay(passing=False)
        request['replay_budget_work'] = {'value': 1, 'reason': 'Least positive allowance, below one input.'}
        for route, _, tool, path in self.stay_routes(request, base):
            with self.subTest(route=route):
                out = self.root / (route + '-capped')
                result = self.packet(self.cli(tool, 'search', path, '--out', out), 'Unknown', 2, out)
                self.assertIsNone(result['refutation'])
                self.assertIn('refutation-replay-budget-exhausted', result['blocked'])
                counts = result['judge_calls']
                self.assertEqual(counts['replay_instances'], 0)
                self.assertEqual(counts['confirmation_attempts'], 1)
                self.assertEqual(counts['confirmation_instances'], 0)
                self.assertLessEqual(counts['confirmation_work'], 1)
                self.assertEqual(result['budget']['confirmation']['budget_work_per_instance'], 1)
                self.assertTrue(result['budget']['confirmation']['reason'])

    def test_direct_family_refuses_displaced_concrete_delivery(self):
        manifest, _, options = self.wrong_value_list()
        member = Path(read_json(manifest)['candidates'][0]['path'])
        control = shift_family.check_path(member, out=self.root / 'control', **options)
        self.assertEqual(control['refuted_values'], [{'C': 5}])
        passing = read_json(self.root / 'control/development/0/result.json')
        native = shift_check.check_path
        for part in ('packet', 'receipt', 'both'):
            out = self.root / part
            def deliver(card, **kwargs):
                result = native(card, **kwargs)
                if result['status'] == 'Refuted':
                    if part == 'both':
                        return passing
                    field = 'candidate_sha256' if part == 'packet' else 'evidence_card'
                    result[field] = passing[field]
                return result
            with self.subTest(part=part), patch.object(shift_check, 'check_path', side_effect=deliver):
                with self.assertRaisesRegex(ValueError, 'concrete card'):
                    shift_family.check_path(member, out=out, **options)
                self.assertFalse((out / 'result.json').exists())

    def test_direct_family_cannot_override_value_sources(self):
        manifest, values, options = self.wrong_value_list()
        member = Path(read_json(manifest)['candidates'][0]['path'])
        _, source = shift_family.cards.admit(read_json(member), member.parent)
        held = options['held_out']
        self.write(held.name, {**values, 'values': [{'C': 6}]})
        alternate = tuple(shift_family.value_set(options[role], source) for role in shift_family.VALUE_ROLES)
        self.write(held.name, {**values, 'values': [{'C': 5}]})
        with self.assertRaises((TypeError, ValueError)):
            shift_family.check_path(member, **options, out=self.root / 'override', _values=alternate)
        self.assertFalse((self.root / 'override/result.json').exists())

    def test_list_owns_a_delivered_member_before_checking_the_next(self):
        manifest, _, options = self.wrong_value_list()
        real = shift_family.checked_family
        delivered = []
        def intercept(check, card, expected, **options):
            def delivery(path, **kwargs):
                packet = shift_family.check_path(path, **kwargs)
                if delivered:
                    delivered[0]['status'] = 'Found'
                delivered.append(packet)
                return packet
            return real(delivery, card, expected, **options)
        with patch.object(shift_family, 'checked_family', side_effect=intercept):
            try:
                packet = shift_family.candidates(manifest, **options, out=self.root / 'owned')
            except ValueError as error:
                self.fail('A later change to the delivered object must preserve the admitted member: ' + str(error))
        self.assertEqual(packet['status'], 'Refuted')
        self.assertEqual([row['result']['status'] for row in packet['candidates']], ['Refuted', 'Refuted'])

    def test_staged_values_are_bound_at_search_publication(self):
        request, base = self.complementary_stay()
        for route, engine, _, path in self.stay_routes(request, base):
            out = self.root / (route + '-edited')
            def edit_after_judging(card, **kwargs):
                result = shift_family.check_path(card, **kwargs)
                if card.parent.name == 'replay-cards':
                    stage = out / 'values/development.json'
                    stage.write_bytes(stage.read_bytes() + b' ')
                return result
            with self.subTest(route=route):
                with self.assertRaisesRegex(ValueError, 'value set changed'):
                    engine.search_path(path, out=out, _judge=edit_after_judging)
                self.assertFalse((out / 'result.json').exists())

    def test_search_revalidates_delivered_family_artifacts(self):
        request, base = self.complementary_stay()
        for route, engine, _, path in self.stay_routes(request, base):
            for victim in ('probe', 'replay'):
                out = self.root / (route + '-' + victim)
                probes = []
                def edit(card, **kwargs):
                    packet = shift_family.check_path(card, **kwargs)
                    if card.parent.name == 'replay-cards':
                        target = probes[0] if victim == 'probe' else card
                        target.write_bytes(target.read_bytes() + b' ')
                    else:
                        probes.append(card)
                    return packet
                with self.subTest(route=route, victim=victim):
                    with self.assertRaisesRegex(ValueError, 'family changed'):
                        engine.search_path(path, out=out, _judge=edit)
                    self.assertFalse((out / 'result.json').exists())

    def test_malformed_base_endpoint_predicates_refuse_in_both_modes(self):
        for side in ('source', 'target'):
            request, base = self.stay_grammar()
            base[side]['accepting_output']['program']['expression'] = ['const']
            for route, _, tool, path in self.stay_routes(request, base):
                out = self.root / (side + '-' + route)
                for command in dict.fromkeys((tool, 'shift_family.py')):
                    for args in (('--plan',), ('--out', out)):
                        with self.subTest(side=side, route=route, command=command, args=args):
                            self.refused(self.cli(command, 'search', path, *args), 'const arity')
                            self.assertFalse(out.exists())

    def test_parameter_bound_source_dispatch_retains_probe_savings(self):
        request, base = self.complementary_stay(parameter=True)
        for route, _, tool, path in self.stay_routes(request, base):
            if route == 'fixed':
                continue
            with self.subTest(route=route):
                self.packet(self.cli(tool, 'search', path, '--plan'), 'planned', 0)
                out = self.root / (route + '-param')
                result = self.packet(self.cli(tool, 'search', path, '--out', out), 'Found', 0, out)
                self.assertEqual(result['judge_calls']['probe_cards'], 4 if route == 'branches' else 8)
                self.assertEqual(result['evaluation']['syntactic_count'], 1)

    def test_joint_and_candidate_list_require_independent_replay(self):
        request, base = self.stay_grammar(passing_piece=False)
        path = next(path for _, path in self.stay_whole_cards(request, base))
        manifest = self.write('one.json', {'schema': shift_family.CANDIDATES, 'candidates': [
            {'id': 'wrong', 'path': path.name, 'sha256': sha(path)}]})
        base_path = self.write('replay-base.json', base)
        request['base'] = {'path': base_path.name, 'sha256': sha(base_path)}
        with patch.object(shift_check, 'replay_path', side_effect=OSError('receipt unavailable')):
            for route in ('whole-decoder', 'branches'):
                with self.subTest(route=route):
                    request['probe_packing'] = route
                    path = self.write(route + '.json', request)
                    result = shift_joint.search_path(path, out=self.root / route)
                    self.assertEqual(result['status'], 'Unknown')
                    self.assertIn('refutation-replay-disagrees', result['blocked'])
                    self.assertIsNone(result['evaluation'])
            result = shift_family.candidates(
                manifest, development=self.root / request['values']['development'],
                held_out=self.root / request['values']['held_out'], budget_work=request['budget_work']['value'],
                machine_row_allowance=request['machine_row_allowance']['value'],
                out=self.root / 'candidate-stop', witness_mode='first-k', witnesses=1)
            self.assertEqual(result['status'], 'Unknown')
            self.assertEqual(result['blocked'], ['refutation-replay-disagrees'])
            self.assertIsNone(result['refutation'])

    def test_negative_receipt_matches_the_listed_binding_and_instantiated_card(self):
        request, base = self.stay_grammar(passing_piece=False)
        member = next(path for _, path in self.stay_whole_cards(request, base))
        out = self.root / 'negative-member'
        result = self.packet(self.cli('shift_family.py', 'check', member, *self.family_args(request),
                                      '--out', out), 'Refuted', 1, out)
        first = result['development'][0]['bindings']
        second = result['held_out'][0]['bindings']
        receipt = out / result['held_out'][0]['artifacts'] / 'evidence.json'
        listed = {'{"C":1}', '{"C":2}'}
        options = {'budget_work': request['budget_work']['value'],
                   'machine_row_allowance': request['machine_row_allowance']['value']}
        def confirmation(bindings):
            return shift_family.RefutationReplays(bindings, options['budget_work'], 'Fixture allowance.',
                                                 options['machine_row_allowance'])
        self.assertIsNotNone(confirmation(listed).replay(member, sha(member), second, receipt))
        with self.assertRaisesRegex(ValueError, 'instantiated card'):
            confirmation(listed).replay(member, sha(member), first, receipt)
        with self.assertRaisesRegex(ValueError, 'unlisted binding'):
            confirmation({'{"C":1}'}).replay(member, sha(member), second, receipt)

        recorded = read_json(receipt)['evidence']['coverage']
        self.assertLess(recorded['work'], recorded['budget_work'])
        replay = shift_family.RefutationReplays(listed, recorded['work'], 'Exact measured work.',
                                               options['machine_row_allowance'])
        try:
            constrained = replay.replay(member, sha(member), second, receipt)
        except ValueError as error:
            self.fail('Exact-work replay of the same receipt refused: ' + str(error))
        self.assertIsNotNone(constrained)
        self.assertEqual(constrained['evidence']['coverage']['budget_work'], recorded['work'])
        self.assertEqual(replay.calls()['confirmation_work'], recorded['work'])

    def test_confirmation_identity_precedes_the_work_stop(self):
        manifest, _, options = self.wrong_value_list()
        member = Path(read_json(manifest)['candidates'][0]['path'])
        out = self.root / 'member'
        packet = shift_family.check_path(member, out=out, **options)
        failure = next(row for row in packet['held_out'] if row['verdict'] == 'Refuted')
        receipt = out / failure['artifacts'] / 'evidence.json'
        listed = [shift_family.canonical(failure['bindings'])]
        replay = shift_family.RefutationReplays(listed, 1, 'Least positive cap.', options['machine_row_allowance'])
        with self.assertRaisesRegex(ValueError, 'another family'):
            replay.replay(member, sha(manifest), failure['bindings'], receipt)
        native = shift_check.replay_path
        def displaced_result(*args, **kwargs):
            packet = native(*args, **kwargs)
            packet['candidate_sha256'] = sha(manifest)
            return packet
        full = shift_family.RefutationReplays(listed, options['budget_work'], 'Control cap.',
                                              options['machine_row_allowance'])
        with patch.object(shift_check, 'replay_path', side_effect=displaced_result):
            with self.assertRaisesRegex(ValueError, 'another concrete card'):
                full.replay(member, sha(member), failure['bindings'], receipt)
        receipt.write_bytes((out / 'development/0/evidence.json').read_bytes())
        with self.assertRaisesRegex(ValueError, 'another concrete card'):
            replay.replay(member, sha(member), failure['bindings'], receipt)
        self.assertEqual(replay.calls()['confirmation_instances'], 0)

    def test_joint_probe_allowance_refusal_names_needed_and_declared(self):
        request, base = self.stay_grammar()
        base_path = self.write('probe-base.json', base)
        request['base'] = {'path': base_path.name, 'sha256': sha(base_path)}
        for route, needed in [('whole-decoder', 8), ('branches', 4)]:
            with self.subTest(route=route):
                request['probe_packing'] = route
                request['card_allowance'] = {'value': needed - 1, 'reason': 'One below the calculated probe count.'}
                path = self.write('probe-allowance.json', request)
                self.refused(self.cli('shift_joint.py', 'search', path, '--plan'),
                             f'{needed} needed, {needed - 1} declared; adjust card_allowance.value')

    def test_joint_report_keeps_every_distinct_native_diagnostic(self):
        def wrong_split(path, **options):
            result = shift_family.check_path(path, **options)
            result['witness_options']['case_split'] = None
            return result

        out = self.root / 'search'
        result = shift_joint.search_path(STAY / 'positive.json', out=out, _judge=wrong_split)
        self.assertEqual(result['status'], 'Unknown')
        diagnostics = out / 'native-report-checks.jsonl'
        self.assertTrue(diagnostics.is_file(), result['blocked'])
        reasons = [json.loads(line) for line in diagnostics.read_text().splitlines()]
        expected = {f'a probe packet used another case split: {p.name}' for p in (out / 'runs').iterdir()}
        self.assertEqual(set(reasons), expected)
        self.assertIn(f'{len(expected)} reason(s)', result['blocked'][0])

    def test_joint_wrong_probe_identity_is_a_refusal(self):
        def wrong_card(path, **options):
            result = shift_family.check_path(path, **options)
            result['family']['sha256'] = 'wrong probe identity'
            return result

        out = self.root / 'search'
        with self.assertRaisesRegex(ValueError, 'another family'):
            shift_joint.search_path(STAY / 'positive.json', out=out, _judge=wrong_card)
        self.assertFalse((out / 'result.json').exists())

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
