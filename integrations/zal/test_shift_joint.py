"""`shift_family.py search` with zal/shift-joint-search-request/1: encoder lookup tables and a decoder grammar searched
together; the unchanged judge (`shift_family.check_path`, witness mode `cases`) decides every cell.

These tests were committed, and recorded failing, before the implementation (DESIGN.md, "Test-first build order").
The flat oracle builds every whole card of a tiny grammar itself (its own lookup trees and decoder fills) and asks
the native judge for each one; the search's sets, counts, minimum ties, Pareto points and replay work must equal it.
"""
from contextlib import redirect_stderr, redirect_stdout
from copy import deepcopy
import io
import itertools
import json
from pathlib import Path
import random
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import shift_family
import shift_family_card as cards
from shift_search_qa import observations
from finite_evidence import read_json, sha
from zal_notation.core import canonical, digest

HERE = Path(__file__).resolve().parent
JOINT = HERE / 'examples/shift-joint'
STAY = JOINT / 'stay'
GRID = JOINT / 'grid'
ROUND2 = HERE / 'examples/shift-search'
IDENTITIES = HERE / 'test-data/shift-adoption-r8-plan-identities.json'
PREVIOUS_IDENTITIES = HERE / 'test-data/shift-adoption-r7-plan-identities.json'


def search(request_path, out, judge=None):
    stdout, stderr = io.StringIO(), io.StringIO()
    with redirect_stdout(stdout), redirect_stderr(stderr):
        try:
            if judge is None:
                code = shift_family.main(['search', str(request_path), '--out', str(out)])
            else:
                import shift_joint
                result = shift_joint.search_path(request_path, out=out, _judge=judge)
                return shift_family.EXIT[result['status']], observations(out,result)
        except SystemExit as stop:
            return stop.code, {'reason': stderr.getvalue()}
    return code, observations(out, (json.loads(stdout.getvalue()) if stdout.getvalue() else json.loads(stderr.getvalue())))


def plan(request_path):
    stdout, stderr = io.StringIO(), io.StringIO()
    with redirect_stdout(stdout), redirect_stderr(stderr):
        code = shift_family.main(['search', str(request_path), '--plan'])
    return code, (json.loads(stdout.getvalue()) if stdout.getvalue() else json.loads(stderr.getvalue()))


def variant(root, folder, name, change, base_change=None):
    """A copy of a fixture folder with one request changed (and optionally the base card)."""
    root = Path(root)
    root.mkdir(parents=True, exist_ok=True)
    for path in folder.iterdir():
        if path.is_file():
            (root / path.name).write_bytes(path.read_bytes())
    base = read_json(root / 'base.json')
    for side in ('source', 'target'):
        base[side]['path'] = str((folder / base[side]['path']).resolve())
    if base_change is not None:
        base_change(base)
    (root / 'base.json').write_text(json.dumps(base))
    request = read_json(root / name)
    request['base']['sha256'] = sha((root / 'base.json').read_bytes())
    change(request)
    (root / name).write_text(json.dumps(request))
    return root / name


# --- the flat oracle: its own cards, the native judge ----------------------------------------------------------

def lookup(variable, keys, leaves):
    """The oracle's own lookup tree: test each key in order; an unlisted key yields a value no target admits."""
    term = ['const', 'no-table-entry']
    for key, leaf in reversed(list(zip(keys, leaves))):
        term = ['if', ['eq', ['get', ['get', ['var', 'x'], ['const', 'variables']], ['const', variable]],
                       ['const', key]], ['const', leaf], term]
    return term


def filled(term, choice):
    if type(term) is list and term and term[0] == 'shared':
        return deepcopy(choice[term[1]])
    if type(term) is list and term and term[0] == 'record':
        return ['record', {k: filled(v, choice) for k, v in term[1].items()}]
    if type(term) is list and term and term[0] in {'const', 'var', 'param'}:
        return deepcopy(term)
    if type(term) is list and term and term[0] in {'let', 'all', 'any', 'sum'}:
        return [term[0], term[1], filled(term[2], choice), filled(term[3], choice)]
    return [term[0], *[filled(v, choice) for v in term[1:]]]


def source_keys(request_path, variable):
    """Declared values of a source variable at every binding of J, from the instantiated templates."""
    request = read_json(request_path)
    folder = request_path.parent
    base_path = folder / request['base']['path']
    base = read_json(base_path)
    template = cards.template(base['source'], base_path.parent)
    keys = set()
    for role in ('development', 'held_out'):
        for bindings in read_json(folder / request['values'][role])['values']:
            item = next(v for v in template.instantiate(bindings).variables if v.name == variable)
            keys |= set(range(item.low, item.high + 1))
    return sorted(keys)


def flat(request_path, scratch, *, replay=False):
    """Every (decoder, tables) design, judged as a whole card at J or J and R."""
    request = read_json(request_path)
    folder = request_path.parent
    base_path = folder / request['base']['path']
    base = read_json(base_path)
    for side in ('source', 'target'):
        base[side]['path'] = str((base_path.parent / base[side]['path']).resolve())
    ids = sorted(request['decoder']['menus'])
    axes = request['encoder_axes']
    keys = [source_keys(request_path, axis['from']) for axis in axes]
    seen, decoders = set(), []
    for pick in itertools.product(*(request['decoder']['menus'][i] for i in ids)):
        expression = filled(request['decoder']['skeleton'], {i: m['expression'] for i, m in zip(ids, pick)})
        if digest(expression) in seen:
            continue
        seen.add(digest(expression))
        decoders.append((tuple(m['text'] for m in pick), expression))
    tables = list(itertools.product(*(itertools.product(axis['image'], repeat=len(k)) for axis, k in zip(axes, keys))))
    out = {}
    for d, (texts, expression) in enumerate(decoders):
        for t, table in enumerate(tables):
            card = deepcopy(base)
            card['id'] = 'oracle-' + str(d) + '-' + str(t)
            encoder = deepcopy(card['encoder'])
            for axis, k, leaves in zip(axes, keys, table):
                encoder['expression'][1]['variables'][1][axis['to']] = lookup(axis['from'], k, leaves)
            card['encoder'] = encoder
            card['decoder'] = {'interface': request['decoder']['interface'],
                               'program': {'schema': 'zal/finite-expression/1', 'expression': expression}}
            path = Path(scratch) / 'cards' / (card['id'] + '.json')
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(card))
            held_role = 'replay_held_out' if replay else 'held_out'
            work_limit = 'replay_budget_work' if replay else 'budget_work'
            result = shift_family.check_path(path, development=folder / request['values']['development'],
                                             held_out=folder / request['values'][held_role],
                                             budget_work=request[work_limit]['value'],
                                             machine_row_allowance=request['machine_row_allowance']['value'],
                                             out=Path(scratch) / 'runs' / card['id'], witness_mode='first-k',
                                             witnesses=1)
            instances = result['development'] + result['held_out']
            out[(texts, table)] = {
                'verdicts': {canonical(i['bindings']): i['verdict'] for i in instances},
                'work': {canonical(i['bindings']): i['work'] for i in instances},
                'size': cards.expression_nodes(encoder) + cards.expression_nodes(card['decoder']['program'])}
    return out, keys


def declared(request_path, axis, bindings_text):
    request = read_json(request_path)
    base_path = request_path.parent / request['base']['path']
    base = read_json(base_path)
    template = cards.template(base['source'], base_path.parent)
    item = next(v for v in template.instantiate(json.loads(bindings_text)).variables if v.name == axis['from'])
    return set(range(item.low, item.high + 1))


def design_key(design):
    """(decoder choice texts in sorted hole order, table per axis as image values in key order)."""
    choices = design['choices']
    return (tuple(choices[i] for i in sorted(choices)),
            tuple(tuple(table[str(k)] for k in sorted(map(int, table))) for table in
                  (design['tables'][axis] for axis in design['axes'])))


def pareto(points):
    return sorted({p for p in points if not any(o[0] <= p[0] and o[1] <= p[1] and o != p for o in points)})


class FlatOracleTests(unittest.TestCase):
    """DESIGN.md step 1: tiny native flat enumerations against the search."""

    def compare(self, request_path, expected_found, *, observed=None):
        with tempfile.TemporaryDirectory() as scratch:
            truth, keys = flat(request_path, scratch)
            code, result = search(request_path, Path(scratch) / 'search')
            self.assertEqual(result['status'], 'Found' if expected_found else 'Refuted', result.get('answer'))
            j = sorted({b for row in truth.values() for b in row['verdicts']})
            passing = {key for key, row in truth.items() if all(v == 'Found' for v in row['verdicts'].values())}
            evaluation = result['evaluation']
            self.assertEqual(evaluation['syntactic_count'], len(passing))
            self.assertEqual(evaluation['exists'], bool(passing))
            # Joint functions: distinct tables restricted to the observed keys; composed: one if any pass.
            observed = observed or keys
            projected = {tuple(tuple(v for k, v in zip(ks, t) if k in obs) for ks, obs, t in zip(keys, observed, table))
                         for _, table in passing}
            self.assertEqual(evaluation['joint_function_count'], len(projected))
            self.assertEqual(evaluation['composed_function_count'], 1 if passing else 0)
            # Per binding, on the active table: designs whose whole card is Found at that binding alone, with keys
            # that have no input there projected away (they pass under every image).
            by_binding = {canonical(e['bindings']): e['count'] for e in evaluation['syntactic_count_by_binding']}
            self.assertEqual(sorted(by_binding), j)
            for b in j:
                active = [[k for k in ks if k in obs and k in declared(request_path, axis, b)]
                          for ks, obs, axis in zip(keys, observed, read_json(request_path)['encoder_axes'])]
                found = {(texts, tuple(tuple(v for k, v in zip(ks, t) if k in act) for ks, act, t in
                                       zip(keys, active, table)))
                         for (texts, table), row in truth.items() if row['verdicts'][b] == 'Found'}
                self.assertEqual(by_binding[b], len(found), b)
            if not passing:
                self.assertIsNone(evaluation['smallest'])
                self.assertEqual(evaluation['pareto'], [])
                self.assertFalse(result['replays'])
                return truth, result
            cost = canonical(result['cost_binding'])
            least = min(truth[k]['size'] for k in passing)
            self.assertEqual(evaluation['smallest']['size'], least)
            self.assertEqual(evaluation['smallest']['count'], sum(1 for k in passing if truth[k]['size'] == least))
            self.assertEqual({design_key(d) for d in evaluation['smallest']['designs']},
                             {k for k in passing if truth[k]['size'] == least})
            points = pareto([(truth[k]['size'], truth[k]['work'][cost]) for k in passing])
            self.assertEqual([(p['size'], p['work']) for p in evaluation['pareto']], points)
            for p in evaluation['pareto']:
                tied = {k for k in passing if (truth[k]['size'], truth[k]['work'][cost]) == (p['size'], p['work'])}
                self.assertEqual(p['count'], len(tied))
                self.assertEqual({design_key(d) for d in p['designs']}, tied)
            # Every replayed design is native Found with the oracle's own work at every judged binding.
            for replay in result['replays']:
                key = design_key(replay['design'])
                self.assertIn(key, passing)
                self.assertEqual(result['proposal']['work_disagreements'], [])
                for b in j:
                    self.assertEqual(replay['bindings'][b]['work'], truth[key]['work'][b])
                    self.assertEqual(result['proposal']['predicted_work'][result['replays'].index(replay)][b], truth[key]['work'][b])
            return truth, result

    def test_the_eight_card_contradiction_is_refuted_with_two_locally_feasible_keys(self):
        truth, result = self.compare(STAY / 'contradiction.json', False)
        self.assertEqual(len(truth), 8)
        self.assertTrue(all('Refuted' in row['verdicts'].values() for row in truth.values()))
        self.assertEqual(result['evaluation']['syntactic_count'], 0)
        local = {entry['decoder_choices']['d']: entry['allowed'] for entry in result['evaluation']['local']}
        self.assertEqual(local['zero'], {'p': {'0': [0, 1], '1': []}})
        self.assertEqual(local['one'], {'p': {'0': [], '1': [0, 1]}})
        self.assertIn('none in this grammar', result['answer'])

    def test_a_positive_multi_map_grammar_has_ties_two_pareto_points_and_an_empty_fibre(self):
        truth, result = self.compare(STAY / 'positive.json', True)
        evaluation = result['evaluation']
        self.assertEqual(evaluation['syntactic_count'], 8)
        self.assertEqual(evaluation['smallest']['count'], 4)
        self.assertEqual(len(evaluation['pareto']), 2)
        local = {entry['decoder_choices']['d']: entry['allowed'] for entry in evaluation['local']}
        self.assertEqual(local['zero']['p']['1'], [])              # the empty fibre kills only its decoder's slice
        self.assertEqual(len(result['replays']), 8)
        self.assertTrue(all(r['status']=='Found' for r in result['replays']))

    def test_a_padded_table_key_counts_in_syntax_but_not_in_joint_functions(self):
        request = STAY / 'padded' / 'request.json'
        truth, result = self.compare(request, True, observed=[[0, 1]])
        evaluation = result['evaluation']
        self.assertEqual(evaluation['syntactic_count'], 16)       # 2 decoders x 2^3 tables, key 2 never observed
        self.assertEqual(evaluation['joint_function_count'], 4)   # aliases and the padded key collapse
        self.assertEqual(result['axes'][0]['observed_keys'], [0, 1])

    def test_the_two_axis_join_equals_the_native_flat_enumeration(self):
        truth, result = self.compare(GRID / 'request.json', True)
        evaluation = result['evaluation']
        self.assertEqual(evaluation['syntactic_count'], 8)
        self.assertEqual(evaluation['joint_function_count'], 4)
        by_binding = {canonical(e['bindings']): e['count'] for e in evaluation['syntactic_count_by_binding']}
        # Equal A, different B: two distinct evidence keys.
        self.assertEqual(set(by_binding), {canonical({'A': 1, 'B': 1}), canonical({'A': 1, 'B': 2})})
        # A winner with different menu indices for its two holes is kept.
        self.assertIn(('decrement source a if positive', 'decrement source b if positive'),
                      {design_key(d)[0] for d in result['designs']['selected']})
        controls = {canonical(e['bindings']): e['count'] for e in evaluation['split_decoder_unsound_count']}
        self.assertTrue(all(c > evaluation['syntactic_count'] for c in controls.values()))


class SchemaTests(unittest.TestCase):
    def test_joint_cli_plans_and_searches_the_same_request(self):
        request = STAY / 'contradiction.json'
        command = [sys.executable, '-B', str(HERE / 'shift_joint.py'), 'search', str(request)]
        with tempfile.TemporaryDirectory() as scratch:
            out = Path(scratch) / 'out'
            planned = subprocess.run(command + ['--plan'], capture_output=True, text=True)
            self.assertEqual(planned.returncode, 0, planned.stderr)
            self.assertTrue(planned.stdout, 'the joint script must emit a plan')
            self.assertEqual(json.loads(planned.stdout), plan(request)[1])
            self.assertFalse(out.exists())
            judged = subprocess.run(command + ['--out', str(out)], capture_output=True, text=True)
            self.assertEqual(judged.returncode, 1, judged.stderr)
            self.assertEqual(json.loads(judged.stdout)['status'], 'Refuted')
            self.assertEqual(read_json(out / 'result.json')['status'], 'Refuted')

    """Refusals, multiple parameters and compatibility with round-2 requests."""

    def refused(self, change, text, base_change=None, name='positive.json'):
        with tempfile.TemporaryDirectory() as scratch:
            path = variant(Path(scratch) / 'r', STAY, name, change, base_change)
            code, result = search(path, Path(scratch) / 'out')
            self.assertEqual(code, 2, result)
            self.assertIn(text, result['reason'])
            if 'replay values must cover' in text:
                import shift_joint
                with self.assertRaisesRegex(ValueError, 'replay values must cover'):
                    shift_joint.admit(path)
            self.assertFalse((Path(scratch) / 'out').exists())

    def test_requests_that_cannot_be_searched_exactly_are_refused_before_any_judge_call(self):
        cases = [
            (lambda r: r.update(extra=1), 'unknown'),
            (lambda r: r.update(dead_case_stop={'enabled': True, 'reason': 'x'}), 'unknown'),
            (lambda r: r['encoder_axes'].append({'from': 'c', 'to': 'c', 'image': [0]}) or
             r['encoder_axes'].append({'from': 'c', 'to': 'p', 'image': [0]}), 'one or two encoder axes'),
            (lambda r: r['encoder_axes'][0].update(image=[0, 0]), 'distinct integers'),
            (lambda r: r['encoder_axes'][0].update(image=[0, True]), 'distinct integers'),
            (lambda r: r['encoder_axes'][0].update({'from': 'q'}), 'not a source variable'),
            (lambda r: r['encoder_axes'][0].update({'to': 'q'}), 'encoder field'),
            (lambda r: r['encoder_axes'].append({'from': 'c', 'to': 'p', 'image': [0]}), 'distinct'),
            (lambda r: r.update(cost_binding={'C': 3}), 'cost binding'),
            (lambda r: r['decoder']['menus'].update(e=[{'text': 'zero', 'expression': ['const', 0]}]),
             'every menu'),
            (lambda r: r['decoder']['menus']['d'].append({'text': 'nested', 'expression': ['shared', 'd']}),
             'shared hole'),
            (lambda r: r['decoder']['menus']['d'].append({'text': 'reads y', 'expression': ['var', 'y']}),
             'reads a name'),
            (lambda r: r['decoder']['menus']['d'].append({'text': 'param D', 'expression': ['param', 'D']}),
             'parameter'),
            (lambda r: r['decoder']['menus']['d'].append(
                {'text': 'loops', 'expression': ['sum', 'i', ['range', ['const', 0], ['const', 2]], ['var', 'i']]}),
             'loop-free'),
            (lambda r: r['card_allowance'].update(value=1), 'card allowance'),
            (lambda r: r['fold_allowance'].update(value=1), 'fold allowance'),
            (lambda r: r.update(replay_selection='best'), 'replay_selection'),
            (lambda r: r['values'].update(replay_held_out='development.json'), 'replay values must cover'),
        ]
        for change, text in cases:
            with self.subTest(text=text):
                self.refused(change, text)

    def test_a_base_card_without_c1_and_nonvacuity_or_with_a_relational_obligation_is_refused(self):
        self.refused(lambda r: None, 'C1', base_change=lambda b: b.update(strength='sound-for-no'))
        self.refused(lambda r: None, 'nonvacuity', base_change=lambda b: b.update(required=[]))
        self.refused(lambda r: None, 'not decided per input', base_change=lambda b: b.update(
            required=['nonvacuity', 'monotone']))
        self.refused(lambda r: None, 'semantic bound', base_change=lambda b: b['semantic_bound'].update(steps=5))

    def test_round_two_requests_keep_their_bytes_and_plan_identity(self):
        import shift_search
        recorded = read_json(IDENTITIES)
        self.assertEqual(recorded['previous_golden_sha256'], sha(PREVIOUS_IDENTITIES.read_bytes()))
        for name, identity in recorded['requests'].items():
            path = ROUND2 / name / 'request.json'
            self.assertEqual(sha(path.read_bytes()), identity['request_sha256'])
            output = shift_search.plan_path(path)
            output['request'].pop('path')
            self.assertEqual(digest(output), identity['plan_sha256'], name)

    def test_the_joint_plan_lists_counts_and_allowances_with_two_parameters(self):
        code, result = plan(GRID / 'request.json')
        self.assertEqual(code, 0, result)
        self.assertEqual(result['schema'], 'zal/shift-joint-search-plan/1')
        self.assertEqual(result['judged'], 'nothing')
        self.assertEqual(result['parameters'], ['A', 'B'])
        self.assertEqual(result['decoders'], 2)
        self.assertEqual(result['probe_cards'], 12)
        self.assertEqual(result['probe_instances'], 24)
        self.assertEqual(result['fold_slices'], 8)
        self.assertEqual([a['keys'] for a in result['axes']], [[0, 1], [0, 1, 2]])
        self.assertEqual(result['flat_designs'], 2 * 4 * 27)


def brute_one(passes, decoders, keys, image):
    designs = set()
    for g in decoders:
        for table in itertools.product(image, repeat=len(keys)):
            if all(passes[(g, (v,), (q,))] for v, q in zip(keys, table)):
                designs.add((g, table))
    return designs


def brute_two(passes, decoders, keys_a, keys_b, image_a, image_b):
    designs = set()
    for g in decoders:
        for u in itertools.product(image_a, repeat=len(keys_a)):
            for w in itertools.product(image_b, repeat=len(keys_b)):
                if all(passes[(g, (a, b), (u[i], w[j]))] for i, a in enumerate(keys_a) for j, b in enumerate(keys_b)):
                    designs.add((g, u, w))
    return designs


class FoldTests(unittest.TestCase):
    """The pure folds against brute force on seeded synthetic cell tables (no judge calls)."""

    def test_one_axis_product_equals_brute_force(self):
        import shift_joint
        rng = random.Random(20261118)
        for _ in range(40):
            decoders, keys, image = ['g0', 'g1', 'g2'], [0, 1, 2], [0, 1, 2]
            passes = {(g, (v,), (q,)): rng.random() < 0.6 for g in decoders for v in keys for q in image}
            sets = shift_joint.one_axis(passes, decoders, keys, image)
            count = sum(shift_joint.product_size(sets[g]) for g in decoders)
            self.assertEqual(count, len(brute_one(passes, decoders, keys, image)))

    def test_two_axis_conditioned_join_equals_brute_force(self):
        import shift_joint
        rng = random.Random(20261117)
        for _ in range(25):
            decoders, ka, kb, ia, ib = ['g0', 'g1'], [0, 1, 2], [0, 1], [0, 1], [0, 1, 2]
            passes = {(g, (a, b), (q, r)): rng.random() < 0.8 for g in decoders for a in ka for b in kb
                      for q in ia for r in ib}
            slices = shift_joint.two_axes(passes, decoders, ka, kb, ia, ib)
            self.assertIs(iter(slices), slices, 'conditioned slices must stream')
            sizes = [shift_joint.product_size(columns) for _, _, columns in slices]
            self.assertTrue(all(sizes), 'the conditioned join must discard dead slices')
            count = sum(sizes)
            self.assertEqual(count, len(brute_two(passes, decoders, ka, kb, ia, ib)))

    def test_union_count_of_boxes_equals_brute_force(self):
        import shift_joint
        rng = random.Random(7)
        for _ in range(60):
            n, image = rng.randint(1, 4), [0, 1, 2]
            boxes = [[sorted(rng.sample(image, rng.randint(0, 3))) for _ in range(n)] for _ in range(rng.randint(0, 4))]
            brute = {t for box in boxes for t in itertools.product(*box)}
            self.assertEqual(shift_joint.union_count(boxes), len(brute))


class BlockingTests(unittest.TestCase):
    """Named blocks and the one-local-assignment rule, on the stay-put fixture."""

    def test_a_withheld_case_report_blocks_the_folds(self):
        def withholding(*args, **kwargs):
            result = kwargs['observed']
            if kwargs.get('witness_mode') == 'cases':
                instance = result['held_out'][0]
                instance['case_report'] = {'schema': 'zal/shift-case-report/1', 'completed': False,
                                           'reason': 'reporting-allowance-exhausted'}
            return result
        with tempfile.TemporaryDirectory() as scratch:
            code, result = search(STAY / 'positive.json', Path(scratch) / 'out', judge=withholding)
            self.assertEqual(result['status'], 'Unknown')
            self.assertIsNone(result['evaluation'])
            self.assertTrue(any(b.startswith('unresolved-cells') for b in result['proposal']['blocked']), result['proposal']['blocked'])

    def test_an_encoder_failure_eliminates_only_its_own_image_choice(self):
        def change(request):
            request['encoder_axes'][0]['image'] = [0, 1, 2]
            request['card_allowance']['value'] = 6
            request['replay_allowance']['value'] = 54
        with tempfile.TemporaryDirectory() as scratch:
            path = variant(Path(scratch) / 'r', STAY / 'padded', 'request.json', change)
            code, result = search(path, Path(scratch) / 'out')
            self.assertEqual(result['status'], 'Found', result.get('answer'))
            local = {e['decoder_choices']['d']: e['allowed'] for e in result['evaluation']['local']}
            self.assertEqual(local['copy source p']['p'], {'0': [0, 1], '1': [0, 1], '2': [0, 1, 2]})
            with open(result['negatives']['path']) as stream:
                negatives = [json.loads(line) for line in stream]
            self.assertTrue(any(n['obligation'] == 'encoder' and n['choice']['images'] == [2] for n in negatives))

    def test_a_budget_between_the_largest_probe_and_the_sum_bound_blocks_the_fold(self):
        expensive_zero = ['sub', ['add', ['get', ['get', ['var', 'x'], ['const', 'variables']], ['const', 'p']],
                                  ['get', ['get', ['var', 'x'], ['const', 'variables']], ['const', 'p']]],
                          ['add', ['get', ['get', ['var', 'x'], ['const', 'variables']], ['const', 'p']],
                           ['get', ['get', ['var', 'x'], ['const', 'variables']], ['const', 'p']]]]
        expensive_one = ['sub', ['add', ['get', ['get', ['var', 'x'], ['const', 'variables']], ['const', 'p']],
                                 ['get', ['get', ['var', 'x'], ['const', 'variables']], ['const', 'p']]],
                         ['get', ['get', ['var', 'x'], ['const', 'variables']], ['const', 'p']]]
        p = ['get', ['get', ['var', 'x'], ['const', 'variables']], ['const', 'p']]
        menu = [{'text': 'costly at p = 0', 'expression': ['if', ['eq', p, ['const', 0]], expensive_zero, p]},
                {'text': 'costly at p = 1', 'expression': ['if', ['eq', p, ['const', 1]], expensive_one, p]}]

        def first(request):
            request['decoder']['menus'] = {'d': menu}
            request['card_allowance']['value'] = 4
            request['fold_allowance']['value'] = 2
        with tempfile.TemporaryDirectory() as scratch:
            raise_bound = lambda b: b['semantic_bound'].update(steps=60, reason='The 52-node costly decoders.')
            path = variant(Path(scratch) / 'r', STAY, 'positive.json', first, raise_bound)
            code, result = search(path, Path(scratch) / 'out')
            self.assertEqual(result['status'], 'Found', result.get('answer'))
            budget = result['budget']['judged']
            cost = canonical({'C': 2})
            largest_probe = budget['largest_probe_work'][cost]
            bound = budget['product_bound'][cost]
            self.assertLess(largest_probe, bound)

            def second(request):
                first(request)
                request['budget_work']['value'] = (largest_probe + bound) // 2
            path = variant(Path(scratch) / 'r2', STAY, 'positive.json', second, raise_bound)
            code, result = search(path, Path(scratch) / 'out2')
            self.assertEqual(result['status'], 'Unknown')
            self.assertIn('budget-could-bind', result['proposal']['blocked'])

    def test_a_binding_where_every_probe_is_vacuous_for_c2_blocks_the_folds(self):
        # The source predicate admits no decision at C = 1 (stay/vacuous): every probe there is vacuous for C2.
        with tempfile.TemporaryDirectory() as scratch:
            code, result = search(STAY / 'vacuous' / 'request.json', Path(scratch) / 'out')
            runs = sorted((Path(scratch) / 'out' / 'runs').iterdir())
            self.assertEqual(len(runs), 2)
            for run in runs:
                packet = read_json(run / 'result.json')
                self.assertIn('vacuous:C2', packet['development'][0]['unresolved_obligations'])
                self.assertNotIn('vacuous:C2', packet['held_out'][0]['unresolved_obligations'])
            self.assertEqual(result['status'], 'Unknown', result.get('answer'))
            self.assertTrue(any(b.startswith('vacuous-at-binding') and '{"C":1}' in b for b in result['proposal']['blocked']),
                            result['proposal']['blocked'])
            self.assertIsNone(result['evaluation'])
            self.assertEqual(result['replays'], [])

    def test_a_replay_whose_work_differs_from_the_prediction_blocks(self):
        import shift_verdict as kernel
        candidate=kernel.SearchVerifier.candidate
        def inflated(verifier,out,choice):
            observed=candidate(verifier,out,choice)
            observed['bindings'][canonical({'C':1})]['work']+=1
            return observed
        with tempfile.TemporaryDirectory() as scratch, patch.object(kernel.SearchVerifier,'candidate',inflated):
            code,result=search(STAY/'positive.json',Path(scratch)/'out')
            self.assertEqual((code,result['status']),(0,'Found'))
            self.assertTrue(result['proposal']['work_disagreements'])
            for row in result['proposal']['work_disagreements']:
                self.assertEqual((row['bindings'],row['observed']-row['predicted']),({'C':1},1))

    def test_replay_allowance_blocks_before_constructing_any_design(self):
        import shift_joint
        with tempfile.TemporaryDirectory() as scratch:
            root = Path(scratch)
            _, expected = search(STAY / 'positive.json', root / 'reference')
            selected = len(expected['designs']['selected'])
            self.assertGreater(selected, 1)
            for selection, count in [('smallest-and-pareto', selected),
                                     ('all-survivors', expected['evaluation']['syntactic_count'])]:
                def lower_allowance(request):
                    request['replay_allowance']['value'] = 1
                    request['replay_selection'] = selection

                path = variant(root / selection, STAY, 'positive.json', lower_allowance)
                with patch.object(shift_joint, 'design_entry', wraps=shift_joint.design_entry) as listed:
                    _, result = search(path, root / (selection + '-out'))
                self.assertEqual(result['status'], 'Unknown')
                self.assertIn(f'replay-allowance-below-selected-designs: {count} selected, allowance 1',
                              result['proposal']['blocked'])
                self.assertIsNone(result['evaluation']['smallest'])
                self.assertEqual(result['replays'], [])
                self.assertEqual(listed.call_count, 0)

    def test_replay_only_unknown_is_reported_as_unknown(self):
        # Measure the largest judged replay, then use that exact allowance at C=3.
        # This exercises an actual native Unknown at the replay-only value.
        with tempfile.TemporaryDirectory() as scratch:
            root = Path(scratch)
            _, reference = search(STAY/'positive.json', root/'reference')
            limit = max(binding['work'] for row in reference['replays'] for binding in row['bindings'].values()
                        if binding['judged_in_search'])
            def cap(request):
                request['replay_budget_work'] = dict(value=limit, reason='Largest measured work over J.')
            request = variant(root/'input', STAY, 'positive.json', cap)
            _, result = search(request, root/'out')
            self.assertEqual(result['status'], 'Unknown')
            self.assertTrue(result['evaluation']['exists'])
            self.assertTrue(result['replays'])
            for row in result['replays']:
                self.assertEqual(row['bindings'][canonical({'C':3})]['verdict'],'Unknown')

    def test_an_unreplayed_alias_gets_no_expanded_scope(self):
        with tempfile.TemporaryDirectory() as scratch:
            code, result = search(STAY / 'alias.json', Path(scratch) / 'out')
            self.assertEqual(result['status'], 'Found', result.get('answer'))
            replayed = {design_key(r['design']) for r in result['replays']}
            self.assertTrue(all(k[0] == ('copy source p',) for k in replayed))
            self.assertEqual(result['evaluation']['syntactic_count'], 8)
            self.assertEqual(result['evaluation']['joint_function_count'], 4)
            for design in result['designs']['not_replayed']:
                self.assertNotIn('finite checked', design.get('scope', ''))
            self.assertIn('finite checked at C in {1, 2, 3}', result['scope'])

    def test_an_alias_divergent_at_a_replay_only_binding_is_refuted_there_by_its_own_replay(self):
        with tempfile.TemporaryDirectory() as scratch:
            path = variant(Path(scratch) / 'r', STAY, 'alias.json', lambda r: r.update(replay_selection='all-survivors'))
            code, result = search(path, Path(scratch) / 'out')
            alias = [r for r in result['replays'] if design_key(r['design'])[0] == ('source p except at c = 3',)]
            self.assertTrue(alias)
            self.assertTrue(all(r['bindings'][canonical({'C': 3})]['verdict'] == 'Refuted' for r in alias))
            self.assertTrue(all('finite checked' not in r['scope'] for r in alias))
            copies = [r for r in result['replays'] if design_key(r['design'])[0] == ('copy source p',)]
            self.assertTrue(all(r['status']=='Found' for r in copies))


REDUCED = JOINT / 'dual' / 'reduced'


def whole_cells(result):
    with open(Path(result['cells']['path']).parent / 'whole-cells.jsonl') as stream:
        return [json.loads(line) for line in stream]


class PackingTests(unittest.TestCase):
    """DESIGN.md "How 96 probes cover #73": the packed route agrees with the whole-decoder route cell by cell."""

    def test_packed_probes_recover_every_whole_decoder_cell_and_its_work(self):
        with tempfile.TemporaryDirectory() as scratch:
            code, whole = search(REDUCED / 'whole.json', Path(scratch) / 'whole')
            code, packed = search(REDUCED / 'packed.json', Path(scratch) / 'packed')
            self.assertEqual(whole['status'], 'Found', whole.get('answer'))
            self.assertEqual(packed['status'], 'Found', packed.get('answer'))
            self.assertEqual(whole['judge_calls']['probe_cards'], 96)
            self.assertEqual(packed['judge_calls']['probe_cards'], 24)
            self.assertEqual(whole_cells(whole), whole_cells(packed))
            self.assertEqual(whole['evaluation'], packed['evaluation'])
            self.assertEqual([(r['design'], r['bindings']) for r in whole['replays']],
                             [(r['design'], r['bindings']) for r in packed['replays']])
            # The winner uses tick index 3 (decrement, decrement) and reset index 0 (parameter, parameter).
            winners = {tuple(sorted(d['choices'].items())) for d in packed['designs']['selected']}
            self.assertIn((('DAr', 'reset to parameter A'), ('DAt', 'decrement if positive'),
                           ('DBr', 'reset to parameter B'), ('DBt', 'decrement if positive')), winners)

    def test_packing_is_refused_when_a_hole_is_shared_by_two_branches_or_a_guard_reads_z(self):
        def shared_hole(request):
            variables = request['decoder']['skeleton'][1]['variables']
            variables[3][2][1]['delay'] = ['shared', 'DAt']        # the reset branch reuses the tick hole
            del request['decoder']['menus']['DAr']
        def guard_reads_z(request):
            variables = request['decoder']['skeleton'][1]['variables']
            variables[1] = ['eq', ['get', ['var', 'z'], ['const', 'class']], ['const', 'Accept']]
        for change, text in ((shared_hole, 'exclusively'), (guard_reads_z, 'read only x')):
            with self.subTest(text=text), tempfile.TemporaryDirectory() as scratch:
                root = Path(scratch) / 'r'
                root.mkdir()
                for path in REDUCED.iterdir():
                    (root / path.name).write_bytes(path.read_bytes())
                base = read_json(root / 'base.json')
                for side in ('source', 'target'):
                    base[side]['path'] = str((REDUCED / base[side]['path']).resolve())
                (root / 'base.json').write_text(json.dumps(base))
                request = read_json(root / 'packed.json')
                request['base']['sha256'] = sha((root / 'base.json').read_bytes())
                change(request)
                (root / 'packed.json').write_text(json.dumps(request))
                code, result = plan(root / 'packed.json')
                self.assertEqual(code, 2, result)
                self.assertIn(text, result['reason'])


if __name__ == '__main__':
    unittest.main()
