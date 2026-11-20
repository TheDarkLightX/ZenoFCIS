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
                full = accepted(lambda: judge.check(candidate, budget_work=BUDGET, witness_mode='first'))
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
            judge.check(doc, base=FIXTURES / 'review', budget_work=BUDGET, witness_mode='first')
        with self.assertRaisesRegex(ValueError, 'functional existence'):
            spec.context(doc, frozen, program.Work(BUDGET))

    def test_private_remember_cannot_prune_found(self):
        doc = generated(self.root, sets=({0}, {0}), encoding=(0, 0))
        self.assertEqual(judge.check(doc, budget_work=BUDGET, witness_mode='first')['status'], 'Found')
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

    def test_public_refusal_restores_validator_memory(self):
        import inspect
        doc = generated(self.root)
        row = records(report(doc), 'K2')[0]
        forged = deepcopy(row)
        forged['certificate']['members'][0]['acceptable_target_answers'] = []
        for fault in ('certificate', 'serialization'):
            with self.subTest(fault=fault):
                path = self.root / (fault + '.jsonl')
                session = store.Session(path, budget_work=BUDGET)
                state = deepcopy(session.__dict__)
                work = session._check.work()
                cache = inspect.getclosurevars(session._check.many).nonlocals['semantic_cache']
                prepared = dict(cache)
                if fault == 'certificate':
                    with self.assertRaisesRegex(ValueError, 'K2-acceptable-answer-set'):
                        session.admit(reseal(forged))
                else:
                    with patch.object(store, 'exchange_text', side_effect=ValueError('serialization-refused')):
                        with self.assertRaisesRegex(ValueError, 'serialization-refused'):
                            session.admit(row)
                self.assertFalse(path.exists())
                self.assertEqual(session.__dict__, state)
                self.assertEqual(session._check.work(), work)
                self.assertEqual(set(cache), set(prepared))
                self.assertTrue(all(cache[key] is value for key, value in prepared.items()))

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

    def test_forged_member_set_is_rejected(self):
        doc = generated(self.root)
        core = next(row for row in records(report(doc), 'K2') if len(row['certificate']['members']) == 3)
        forged = deepcopy(core)
        self.assertTrue(forged['certificate']['members'][0]['acceptable_target_answers'])
        forged['certificate']['members'][0]['acceptable_target_answers'] = []
        path = self.root / 'store.jsonl'
        with self.assertRaisesRegex(ValueError, 'K2-acceptable-answer-set'):
            store.admit(path, reseal(forged), budget_work=BUDGET)
        self.assertFalse(path.exists())

    def test_k4_boolean_size_coordinate_and_direction_refused(self):
        from test_shift_reasons import coordinate_control
        from test_shift_fibres import expression_nodes
        from finite_evidence import sha
        doc = coordinate_control(self.root)
        source = read_json(self.root / 'source.json')
        source['types']['Input'] = '{u: bool}'
        source['predicate'] = expr(['eq', ['var', 'y'], ['if',
            ['get', ['var', 'x'], ['const', 'u']], ['const', 1], ['const', 0]]])
        source['semantic_bound']['steps'] = expression_nodes(source['predicate']['expression'])
        raw = canonical(source).encode(); (self.root / 'source.json').write_bytes(raw)
        doc['source']['sha256'] = sha(raw)
        row = records(report(doc), 'K4')[0]
        self.assertEqual(row['certificate']['size'], 1)
        self.assertEqual(row['certificate']['faces'][0]['coordinate'], 0)
        for field, value in (('size', True), ('coordinate', False), ('direction', False)):
            forged = deepcopy(row)
            if field == 'size':
                forged['certificate'][field] = value
            else:
                # A lower face has direction -1; Boolean false must be refused by type,
                # independently of whether it also fails the geometric match.
                forged['certificate']['faces'][0][field] = value
            with self.subTest(field=field):
                with self.assertRaisesRegex(ValueError, 'K4-' + ('box-size' if field == 'size' else 'face-field-types')):
                    checker.validate(reseal(forged), budget_work=BUDGET)

    def test_active_dominance_keeps_history_and_one_obstruction_per_scope(self):
        doc = generated(self.root, sets=(set(), set()), encoding=(0, 0), target_inputs=1)
        result = report(doc)
        emitted = records(result)
        self.assertEqual(len([r for r in emitted if r['kind'] == 'K3']), 1)
        self.assertFalse([r for r in emitted if r['kind'] == 'K2' and len(r['certificate']['members']) == 1])
        obstruction = records(result, 'K3')[0]
        second = deepcopy(obstruction); second['certificate']['input'] = 1; reseal(second)
        path = self.root / 'dominance.jsonl'; session = store.Session(path, budget_work=BUDGET)
        session.admit(obstruction); prefix = path.read_bytes()
        session.admit(second); session.admit(obstruction)
        self.assertTrue(path.read_bytes().startswith(prefix))
        self.assertGreater(len(path.read_bytes()), len(prefix))
        active = session.view()['records']
        self.assertEqual([r['id'] for r in active], [obstruction['id']])
        self.assertEqual(store.view(path, budget_work=BUDGET)['records'], active)

    def test_minimal_cores_cannot_have_a_strict_subset_core(self):
        doc = generated(self.root)
        row = next(r for r in records(report(doc), 'K2') if len(r['certificate']['members']) == 3)
        # The full core is admitted, every proper subset has a nonempty intersection.
        checker.validate(row, budget_work=BUDGET)
        from itertools import combinations
        members = row['certificate']['members']
        for size in range(1, len(members)):
            for subset in combinations(members, size):
                forged = deepcopy(row); forged['certificate']['members'] = list(subset)
                with self.assertRaisesRegex(ValueError, 'K2-nonempty-intersection'):
                    checker.validate(reseal(forged), budget_work=BUDGET)

    def test_k3_suppresses_checked_k2_in_active_view(self):
        doc = generated(self.root, sets=(set(), {0}), encoding=(0, 1), target_inputs=2)
        k3 = records(report(doc), 'K3')[0]
        # Compatibility: old checked one-member K2 remains admissible history.
        core = spec.record('K2', {'encoded': 0, 'intersection': [],
            'members': [{'input': 0, 'acceptable_target_answers': [], 'empty_allowed': False}],
            'without_each': [{'input': 0, 'options': [[0], [1], [2], []]}]},
            doc, k3['frozen'], k3['scope'])
        checker.validate(core, budget_work=BUDGET)
        for order in ((core, k3), (k3, core)):
            path = self.root / ('order-' + order[0]['kind'] + '.jsonl')
            session = store.Session(path, budget_work=BUDGET)
            session.admit_many(list(order))
            self.assertEqual([r['kind'] for r in session.view()['records']], ['K3'])
            self.assertEqual(session.view()['raw_cores'], 1)

    def test_forged_hits_are_only_unverified_ordering_weights(self):
        doc = generated(self.root, sets=(set(), {0}), encoding=(0, 1))
        row = records(report(doc), 'K3')[0]
        path = self.root / 'weights.jsonl'; store.admit(path, row, budget_work=BUDGET)
        with path.open('a') as stream:
            for _ in range(10):  # Fable A5 iii's ten forged ordering events.
                stream.write(canonical({'schema': store.HIT, 'reason_id': row['id'], 'candidate_sha256': digest(doc)})+'\n')
        session = store.Session(path, budget_work=BUDGET)
        hit = session.prefilter(doc, base='.', budget_work=BUDGET, enabled=True)
        self.assertNotIn('earlier_refutations', hit)
        self.assertEqual(hit['ordering_weight'], 10)
        self.assertIn('ordering_weights', session.view())
        out = io.StringIO()
        with redirect_stdout(out):
            self.assertEqual(store.cli(['view', '--store', str(path), '--budget-work', str(BUDGET)]), 0)
        self.assertNotIn('earlier_refutations', out.getvalue())

    def test_torn_last_line_recovery_copies_only_checked_prefix(self):
        doc = generated(self.root)
        row = records(report(doc), 'K2')[0]
        path = self.root / 'torn.jsonl'; store.admit(path, row, budget_work=BUDGET)
        prefix = path.read_bytes(); original = prefix + b'{"schema":'
        path.write_bytes(original)
        with self.assertRaisesRegex(ValueError, 'reason-store-torn-last-line'):
            store.Session(path, budget_work=BUDGET)
        output = self.root / 'recovered.jsonl'
        store.recover_prefix(path, output, budget_work=BUDGET)
        self.assertEqual(path.read_bytes(), original)
        self.assertEqual(output.read_bytes(), prefix)
        self.assertEqual(store.view(output, budget_work=BUDGET)['records'], [row])
        with self.assertRaisesRegex(ValueError, 'reason-recovery-output-exists'):
            store.recover_prefix(path, output, budget_work=BUDGET)

    def test_appends_are_synced(self):
        import os
        doc = generated(self.root)
        row = records(report(doc), 'K2')[0]
        with patch.object(os, 'fsync', wraps=os.fsync) as synced:
            store.admit(self.root / 'synced.jsonl', row, budget_work=BUDGET)
        self.assertGreater(synced.call_count, 0)

    def test_long_lived_session_admits_each_record_once(self):
        doc = generated(self.root, sets=(set(), {0}), encoding=(0, 1))
        row = records(report(doc), 'K3')[0]
        path = self.root / 'once.jsonl'; store.admit(path, row, budget_work=BUDGET)
        factory = checker.new_validator
        counts = []
        def tracked(**kwargs):
            validator = factory(**kwargs)
            def check(row):
                counts.append(1); return validator(row)
            def many(rows, **opts):
                counts.extend([1] * len(rows)); return validator.many(rows, **opts)
            check.many = many
            return check
        with patch.object(checker, 'new_validator', side_effect=tracked):
            session = store.Session(path, budget_work=BUDGET)
            self.assertEqual(len(counts), 1)
            for _ in range(2):  # Multiple queries expose per-query re-admission.
                self.assertEqual(session.prefilter(doc, base='.', budget_work=BUDGET, enabled=True)['status'], 'Refuted')
                session.retrieve(doc, base='.', budget_work=BUDGET)
            self.assertEqual(len(counts), 1)

    def test_old_build_is_readmitted_as_a_new_checked_record(self):
        doc = generated(self.root)
        row = records(report(doc), 'K2')[0]
        old = deepcopy(row); old['scope']['judge_build'] = 'old-build'; reseal(old)
        path = self.root / 'old.jsonl'; path.write_text(canonical(old)+'\n'); prefix = path.read_bytes()
        session = store.Session(path, budget_work=BUDGET)
        self.assertEqual(session.view()['records'], [])
        receipt = session.readmit()
        self.assertEqual(receipt['admitted'], [row['id']])
        self.assertTrue(path.read_bytes().startswith(prefix))
        self.assertEqual(session.view()['records'], [row])
        self.assertEqual(checker.validate(session.view()['records'][0], budget_work=BUDGET), row)

    def test_reports_and_new_store_use_full_records_without_lookup_index(self):
        doc = generated(self.root)
        result = report(doc)
        detail = result['evidence_card']['evidence']['reason_report']
        self.assertNotIn('context', detail)
        self.assertTrue(all(spec.RECORD_FIELDS == set(row) for row in detail['records']))
        session = store.Session(self.root / 'plain.jsonl', budget_work=BUDGET)
        session.admit_many(records(result))
        self.assertNotIn('_families', session.__dict__)
        self.assertNotIn('_pending', session.__dict__)
        wire = [__import__('json').loads(line) for line in session.path.read_text().splitlines()]
        self.assertTrue(all(row['schema'] == spec.PROFILE for row in wire))

    def test_frozen_text_bound_is_the_profile_constant(self):
        from zal_notation.core import MAX_JSON_STRING_CHARACTERS
        from test_shift_repair import STRING_LIMIT
        self.assertEqual(spec.FROZEN_TEXT_CHUNK_CHARACTERS, MAX_JSON_STRING_CHARACTERS)
        self.assertEqual(STRING_LIMIT, MAX_JSON_STRING_CHARACTERS)

    def test_shared_admission_refuses_review_headers(self):
        doc = generated(self.root)
        for change, name in (({'id': ''}, 'shift identity'),
                             ({'target': {**doc['target'], 'accepting_output': {}}}, 'problem-card defines')):
            changed = {**deepcopy(doc), **change}
            frozen = spec.freeze(judge.verify_endpoints(doc, '.'))
            for call in (lambda: judge.check(changed, budget_work=BUDGET, witness_mode='first'),
                         lambda: spec.context(changed, frozen, program.Work(BUDGET))):
                with self.assertRaisesRegex(ValueError, name):
                    call()

    def test_honest_producer_has_no_withheld_reasons(self):
        doc = generated(self.root, sets=({0}, {1}), encoding=(0, 1), target_inputs=2)
        result = report(doc)
        self.assertEqual(result['evidence_card']['evidence']['reason_report']['withheld'], [])
        self.assertEqual([r['kind'] for r in records(result)], ['K1'])

    def test_honest_coordinate_producer_has_no_withheld_regions(self):
        from test_shift_reasons import coordinate_control
        result = report(coordinate_control(self.root))
        self.assertEqual(result['evidence_card']['evidence']['reason_report']['withheld'], [])
        self.assertTrue(records(result, 'K4'))

    def test_session_cli_keeps_one_open_snapshot(self):
        doc = generated(self.root, sets=(set(), {0}), encoding=(0, 1))
        path = self.root / 'serve.jsonl'; store.admit(path, records(report(doc), 'K3')[0], budget_work=BUDGET)
        command = [sys.executable, '-B', store.__file__, 'session', '--store', str(path),
                   '--enable-prefilter', '--budget-work', str(BUDGET)]
        done = subprocess.run(command, input=(canonical(doc)+'\n')*2, capture_output=True, text=True)
        self.assertEqual(done.returncode, 0, done.stderr)
        replies = [__import__('json').loads(line) for line in done.stdout.splitlines()]
        self.assertEqual([r['status'] for r in replies], ['Refuted', 'Refuted'])
        self.assertEqual([r['hit']['ordering_weight'] for r in replies], [0, 1])

    def test_all_endpoint_and_obligation_forms_have_admission_parity(self):
        import behavior2
        import table_export
        from factory import lower, write_new
        from finite_evidence import sha
        model_path = self.root / 'model.zal'
        model_path.write_bytes((FIXTURES / 'review/always_accept.zal').read_bytes())
        export_path = self.root / 'export'
        write_new(lower(behavior2.parse_any(model_path.read_text())), export_path)
        table = table_export.generate(export_path, model_source=model_path)
        base = generated(self.root)
        refs = [base['source'], {'kind':'zal-model', 'path':str(model_path), 'sha256':sha(model_path.read_bytes())},
                {'kind':'zal-export', 'path':str(export_path), 'model_source':str(model_path), 'sha256':table['origin']['source_sha256']}]
        for ref in refs:
            for strength in judge.STRENGTH:
                for required in ([], ['C1'], ['C2'], ['nonvacuity'], ['C1','C2','nonvacuity']):
                    for predicate in (None, ['const', True], ['const', 1], ['div', ['const',1], ['const',0]]):
                        doc = deepcopy(base); doc.update(source=deepcopy(ref), target=deepcopy(ref), strength=strength, required=required)
                        doc['decoder'] = {'interface':"g: Y' -> Y", 'program':expr(['var','z'])}
                        if predicate is not None:
                            for side in ('source','target'):
                                doc[side]['accepting_output'] = {'program':expr(predicate), 'semantic_bound':{'steps':BUDGET,'reason':'QA allowance'}}
                        def outcome(call):
                            try:
                                call(); return True
                            except ValueError:
                                return False
                        frozen = spec.freeze(judge.verify_endpoints(base, '.')) if ref['kind']=='problem-card' else None
                        # Header-invalid combinations refuse before freezing; valid frozen
                        # bytes come from the same production endpoint admission as the judge.
                        def admission():
                            admitted = judge.admit_candidate(doc)
                            snapshots = spec.freeze(judge.verify_endpoints(doc, '.'))
                            return spec.context(doc, snapshots, program.Work(BUDGET))
                        with self.subTest(kind=ref['kind'], strength=strength, required=required, predicate=predicate):
                            self.assertEqual(outcome(admission), outcome(lambda:judge.check(doc,budget_work=BUDGET, witness_mode='first')))


SCOPE_FIELDS = ('card_id', 'card_sha256', 'source_semantics', 'decoder_id',
                'target_answer_universe', 'required_obligations', 'semantic_bound', 'judge_build')


class ScopeBoundaries(unittest.TestCase):
    def scope_case(self, root, field):
        from finite_evidence import sha
        from test_shift_fibres import expression_nodes
        doc = generated(root, sets=(set(), {0}), encoding=(0, 1), target_inputs=2)
        # Fable's weaker-obligation control is Found: empty is permitted at x=0.
        target_path = Path(doc['target']['path']); target = read_json(target_path)
        term = ['and', ['eq', ['var', 'y'], ['const', 0]], ['eq', ['var', 'x'], ['const', 1]]]
        target['predicate'] = expr(term); target['semantic_bound']['steps'] = expression_nodes(term)
        target_path.write_text(canonical(target)); doc['target']['sha256'] = sha(target_path.read_bytes())
        if field == 'card_id':
            model = FIXTURES / 'review/always_accept.zal'
            source_path = root / 'source.zal'; source_path.write_bytes(model.read_bytes())
            doc['source'] = {'kind': 'zal-model', 'path': str(source_path), 'sha256': sha(model.read_bytes()),
                             'accepting_output': {'program': expr(['const', False]),
                                                 'semantic_bound': {'steps': 1, 'reason': 'one constant'}}}
            doc['encoder'] = expr(['const', 0])
        row = records(report(doc), 'K3')[0]
        changed = deepcopy(doc)
        if field == 'card_id':
            alias = root / 'alias.zal'; alias.write_bytes(Path(doc['source']['path']).read_bytes())
            changed['source']['path'] = str(alias)
        elif field == 'card_sha256':
            source_path = Path(doc['source']['path']); source = read_json(source_path)
            source['assumptions'] = ['same predicate, new frozen version']
            source_path.write_text(canonical(source)); changed['source']['sha256'] = sha(source_path.read_bytes())
        elif field == 'source_semantics':
            changed['source']['syntax'] = 'symbolic'
        elif field == 'decoder_id':
            changed['decoder']['program'] = expr(['const', 0])
        elif field == 'target_answer_universe':
            target['types']['Answer'] = 'int 0..=3'
            target_path.write_text(canonical(target)); changed['target']['sha256'] = sha(target_path.read_bytes())
        elif field == 'required_obligations':
            changed.update(strength='sound-for-yes', required=[])
            self.assertEqual(judge.check(changed, budget_work=BUDGET, witness_mode='first')['status'], 'Found')
        elif field == 'semantic_bound':
            changed['semantic_bound']['steps'] += 1
        return doc, changed, row

    def check_field(self, field, operation):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            doc, changed, row = self.scope_case(root, field)
            path = root / 'scope.jsonl'
            session = store.Session(path, budget_work=BUDGET); session.admit(row)
            def query():
                if operation == 'prefilter':
                    self.assertIsNone(session.prefilter(changed, base='.', budget_work=BUDGET, enabled=True))
                else:
                    reply = session.retrieve(changed, base='.', budget_work=BUDGET)
                    self.assertEqual(reply['reasons'], [])
                    self.assertTrue(any(r['reason'] == 'out of scope: ' + field for r in reply['out_of_scope']))
            if field == 'judge_build':
                # Also exercise the per-query scope comparison while this session still holds an active row.
                scoped = spec.scope
                def other_build(*args):
                    return dict(scoped(*args),judge_build='different-query-build')
                with patch.object(spec,'scope',other_build):
                    self.assertTrue(session.view()['records'])
                    query()
                # A new build makes historical rows inert on OPEN, before either query.
                with patch.object(judge, 'identity', return_value='new-build'):
                    session = store.Session(path, budget_work=BUDGET)
                    self.assertEqual(session.view()['records'], [])
                    query()
            else:
                frozen = spec.freeze(judge.verify_endpoints(changed, '.'))
                ctx = spec.context(changed, frozen, program.Work(BUDGET))
                current = spec.scope(changed, frozen, ctx.target)
                self.assertEqual([k for k in SCOPE_FIELDS if canonical(current[k]) != canonical(row['scope'][k])], [field])
                query()


def scope_test(field, operation):
    def test(self):
        self.check_field(field, operation)
    return test


for _field in SCOPE_FIELDS:
    for _operation in ('prefilter', 'retrieve'):
        setattr(ScopeBoundaries, 'test_' + _operation + '_' + _field, scope_test(_field, _operation))


if __name__ == '__main__':
    unittest.main()
