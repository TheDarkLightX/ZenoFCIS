"""Offline quality assurance for opt-in feedback on our open-source shift judge."""
from collections import Counter
from contextlib import redirect_stderr, redirect_stdout
from copy import deepcopy
import hashlib
import importlib.util
import io
import json
import re
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import shift_check as judge
import table_export
from workflow import checker_identity
from finite_evidence import read_json, sha
from test_shift_check import BUDGET, FIXTURES, expr, problem
from zal_notation.core import MAX_BYTES, canonical, digest
from zal_notation.reasoning import MAX_CASES
import shift_witness

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
GOLDEN = HERE / 'test-data/shift-adoption-r9-first-bytes.json'
PREVIOUS_GOLDEN = HERE / 'test-data/shift-adoption-r8-first-bytes.json'
PREVIOUS_BUDGET_GOLDEN = HERE / 'test-data/shift-domain-budget-5-first-bytes.json'
ROUND_SIX_BUDGET_GOLDEN = HERE / 'test-data/shift-domain-budget-6-first-bytes.json'
ROUND_SEVEN_BUDGET_GOLDEN = HERE / 'test-data/shift-domain-budget-7-first-bytes.json'
ROUND_EIGHT_BUDGET_GOLDEN = HERE / 'test-data/shift-domain-budget-8-first-bytes.json'
ROUND_NINE_BUDGET_GOLDEN = HERE / 'test-data/shift-domain-budget-9-first-bytes.json'
ROUND_TEN_BUDGET_GOLDEN = HERE / 'test-data/shift-domain-budget-10-first-bytes.json'
ROUND_ELEVEN_BUDGET_GOLDEN = HERE / 'test-data/shift-domain-budget-11-first-bytes.json'
ROUND_FOURTEEN_BUDGET_GOLDEN = HERE / 'test-data/shift-domain-budget-14-first-bytes.json'
BUDGET_GOLDEN = HERE / 'test-data/shift-domain-budget-15-first-bytes.json'
# These are test populations, not production limits. Four unequal positions
# expose first-only sampling; 256 deterministic seeds give 64 expected per bin.
PLANTED_INPUTS = 12
PLANTED_FAILURES = (1, 4, 8, 11)
SAMPLE_SEEDS = 256
EXPECTED_PER_BIN = SAMPLE_SEEDS // len(PLANTED_FAILURES)
BIN_TOLERANCE = EXPECTED_PER_BIN // 2
# Request more than the profile's entire input domain to exercise uncapped K.
FULL_DOMAIN_K = MAX_CASES + 1


def shipped_shifts():
    for path in sorted((HERE / 'examples').rglob('*.json')):
        try:
            schema = read_json(path).get('schema')
        except (ValueError, AttributeError):
            continue
        if schema in {judge.PROFILE, 'zal/shift-candidates/1'}:
            yield path, schema


def capture_cli(path, schema, extra=()):
    """Drive the production CLI in one process, retaining every output byte."""
    spec = importlib.util.spec_from_file_location('zal_shift_cli_qa', HERE / 'run.py')
    run = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(run)
    out, err = io.StringIO(), io.StringIO()
    with tempfile.TemporaryDirectory() as tmp:
        destination = Path(tmp) / 'out'
        args = ['shift-check', *(['--candidates'] if schema.endswith('candidates/1') else []),
                str(path), '--budget-work', str(BUDGET), '--out', str(destination), *extra]
        with redirect_stdout(out), redirect_stderr(err), patch('sys.argv', [str(HERE / 'run.py'), *args]):
            code = run.main()
        files = {p.name: p.read_bytes() for p in sorted(destination.glob('*'))}
    return code, {'stdout': out.getvalue().encode(), 'stderr': err.getvalue().encode(), **files}


# The first-mode closure policy is this explicit six-file inventory. Feedback
# implementations are outside it. Derive from actual file bytes, independently
# of identity()'s exclusion filter, so normalization cannot conceal a bad filter.
FIRST_CORE_FILES = ('shift_check.py', 'shift_verdict.py', 'shift_literal.py', 'shift_request_syntax.py', 'shift_family_card.py', 'table_export.py', 'finite_program.py', 'problem_card.py', 'adt.py')


def expected_first_identity():
    table_export.identity()  # retain the actual loaded-closure drift check
    generator_sources = {p.name: sha(p.read_bytes()) for p in table_export._FILES}
    if generator_sources['core.py'] == judge.NAMED_BOUND_CORE_SOURCE_SHA256:
        generator_sources['core.py'] = judge.FIRST_JSON_CORE_SOURCE_SHA256
    interpreter = checker_identity()
    generator = digest({'generator': generator_sources, 'interpreter': interpreter})
    return digest({'sources': {name: sha((HERE/name).read_bytes()) for name in FIRST_CORE_FILES},
                   'table_generator': generator, 'interpreter': interpreter})


def byte_record(path, schema, extra=()):
    code, outputs = capture_cli(path, schema, extra)
    # This revision has a separate exact-byte golden. The historical golden is
    # retained byte for byte; the versioned model-domain change is not projected.
    return {'exit': code, 'sha256': {
        field: sha(raw.replace(str(ROOT).encode(), b'<REPO>'))
        for field, raw in outputs.items()}}



def planted(root, failed=PLANTED_FAILURES, inputs=PLANTED_INPUTS):
    """A generated wrong decoder: C1 fails exactly on `failed`, twice per input.

    Both endpoints are interpreted by the production judge. The expected set
    follows from the literal decoder table, independently of witness selection.
    """
    root = Path(root)
    source = problem(['eq', ['var', 'y'], ['const', 0]], input_type=f'int 0..={inputs - 1}')
    target = problem(['const', True], input_type=f'int 0..={inputs - 1}')
    refs = {}
    for side, document in (('source', source), ('target', target)):
        path = root / (side + '.json')
        path.write_text(json.dumps(document))
        refs[side] = {'kind': 'problem-card', 'path': str(path), 'sha256': sha(path.read_bytes())}
    wrong = ['or', *[['eq', ['var', 'x'], ['const', x]] for x in failed]] if failed else ['const', False]
    return {'schema': judge.PROFILE, **refs, 'encoder': expr(['var', 'x']),
            'decoder': {'interface': "g: D x Y' -> Y", 'program': expr(['if', wrong, ['const', 1], ['const', 0]])},
            'strength': 'exact', 'required': ['nonvacuity'],
            'semantic_bound': {'steps': BUDGET, 'reason': 'QA allowance for the literal planted decoder table'}}


class FirstCompatibilityTests(unittest.TestCase):
    def test_first_bytes_match_admissible_revision(self):
        self.assertEqual(judge.identity(), expected_first_identity(),
                         'first identity must bind exactly the declared core files')
        historical = read_json(GOLDEN)
        golden = read_json(BUDGET_GOLDEN)
        self.assertEqual(historical['previous_golden_sha256'], sha(PREVIOUS_GOLDEN.read_bytes()))
        self.assertEqual(golden['previous_golden_sha256'], sha(GOLDEN.read_bytes()))
        self.assertEqual(golden['previous_default_golden_sha256'], sha(PREVIOUS_BUDGET_GOLDEN.read_bytes()))
        self.assertEqual(golden['previous_round_six_golden_sha256'], sha(ROUND_SIX_BUDGET_GOLDEN.read_bytes()))
        self.assertEqual(golden['previous_round_seven_golden_sha256'], sha(ROUND_SEVEN_BUDGET_GOLDEN.read_bytes()))
        self.assertEqual(golden['previous_round_eight_golden_sha256'], sha(ROUND_EIGHT_BUDGET_GOLDEN.read_bytes()))
        self.assertEqual(golden['previous_round_nine_golden_sha256'], sha(ROUND_NINE_BUDGET_GOLDEN.read_bytes()))
        self.assertEqual(golden['previous_round_ten_golden_sha256'], sha(ROUND_TEN_BUDGET_GOLDEN.read_bytes()))
        self.assertEqual(golden['previous_round_eleven_golden_sha256'], sha(ROUND_ELEVEN_BUDGET_GOLDEN.read_bytes()))
        self.assertEqual(golden['previous_round_fourteen_golden_sha256'], sha(ROUND_FOURTEEN_BUDGET_GOLDEN.read_bytes()))
        self.assertEqual(golden['cases'].keys(), historical['cases'].keys())
        actual_paths = {str(p.relative_to(ROOT)) for p, _ in shipped_shifts()}
        self.assertEqual(actual_paths, set(golden['cases']))
        for path, schema in shipped_shifts():
            # Since 2.8 a command with no mode runs repair mode (shift_witness.DEFAULT_MODE), so the first golden binds
            # the explicitly named first mode; test_shift_default checks the bytes of a command with no mode.
            for extra in (('--witness-mode', 'first'),):
                with self.subTest(path=path, extra=extra):
                    self.assertEqual(byte_record(path, schema, extra), golden['cases'][str(path.relative_to(ROOT))])


class RandomWitnessTests(unittest.TestCase):
    def test_prng_rank_vectors_and_rejection_remove_modulo_bias(self):
        # Independent fixed vectors pin the stream's separator, endian and
        # counter encoding. This also pins the input/answer deduplication rank.
        ranks = [int.from_bytes(hashlib.sha256(
            canonical([seed, 'C1']).encode() + b'\0' + b'0').digest(), 'big') % len(PLANTED_FAILURES)
                 for seed in range(len(PLANTED_FAILURES))]
        self.assertEqual([shift_witness.random_index(seed, 'C1', len(PLANTED_FAILURES))
                          for seed in range(len(PLANTED_FAILURES))], ranks)
        block_bytes = hashlib.sha256().digest_size
        with patch.object(shift_witness.hashlib, 'sha256') as hashed:
            # For a set of size three, the maximal block must be rejected.
            hashed.return_value.digest.side_effect = [b'\xff' * block_bytes, (1).to_bytes(block_bytes, 'big')]
            self.assertEqual(shift_witness.random_index(0, 'C1', 3), 1)
            self.assertEqual(hashed.call_count, 2)

    def test_random_is_deterministic_and_does_not_always_take_first(self):
        with tempfile.TemporaryDirectory() as tmp:
            document = planted(tmp)
            original = deepcopy(document)
            counts = Counter()
            for seed in range(SAMPLE_SEEDS):
                result = judge.check(document, budget_work=BUDGET, witness_mode='random', witness_seed=seed)
                self.assertEqual(result['status'], 'Refuted')
                self.assertEqual(len(result['failures']), 1)
                witness = result['failures'][0]
                self.assertEqual(witness['obligation'], 'C1')
                self.assertIn(witness['input'], PLANTED_FAILURES)
                rank = int.from_bytes(hashlib.sha256(canonical([seed, 'C1']).encode() + b'\0' + b'0').digest(), 'big') % len(PLANTED_FAILURES)
                self.assertEqual(witness['input'], PLANTED_FAILURES[rank])
                self.assertEqual(witness['target_answer'], 0)
                counts[witness['input']] += 1
                if seed == 0:
                    self.assertEqual(result, judge.check(document, budget_work=BUDGET,
                                                        witness_mode='random', witness_seed=seed))
                    self.assertEqual(result['rows'], [])
                    detail = result['evidence_card']['evidence']
                    self.assertEqual(detail['witnesses'], result['failures'])
                    self.assertEqual(detail['witness_policy']['mode'], 'random')
                    self.assertEqual(detail['witness_policy']['seed'], seed)
                    self.assertNotIn('failure_counts', detail)
            self.assertEqual(set(counts), set(PLANTED_FAILURES))
            for count in counts.values():
                self.assertLessEqual(abs(count - EXPECTED_PER_BIN), BIN_TOLERANCE, counts)
            self.assertEqual(document, original)

    def test_modes_preserve_verdict_at_every_work_boundary(self):
        with tempfile.TemporaryDirectory() as tmp:
            for failed in ((), PLANTED_FAILURES):
                document = planted(tmp, failed=failed)
                full = judge.check(document, budget_work=BUDGET, witness_mode='first')
                used = full['evidence_card']['evidence']['coverage']['work']
                for budget in range(used + 1):
                    first = judge.check(document, budget_work=budget, witness_mode='first')
                    random = judge.check(document, budget_work=budget, witness_mode='random', witness_seed=-1)
                    self.assertEqual(random['status'], first['status'], budget)
                    self.assertEqual(random['checked_parts'], first['checked_parts'], budget)
                    a = first['evidence_card']['evidence']['coverage']
                    b = random['evidence_card']['evidence']['coverage']
                    for field in a:
                        self.assertEqual(a[field], b[field], (budget, field))
                    self.assertEqual(b['total_work'], b['work'] + b['witness_work'])
                    if not b['completed']:
                        self.assertEqual(random['failures'], [])

    def test_feedback_meter_does_not_disclose_failure_count(self):
        with tempfile.TemporaryDirectory() as tmp:
            charges = []
            for failed in ((), (1,), PLANTED_FAILURES, tuple(range(PLANTED_INPUTS))):
                result = judge.check(planted(tmp, failed), budget_work=BUDGET,
                                     witness_mode='random', witness_seed=0)
                charges.append(result['evidence_card']['evidence']['coverage']['witness_work'])
            self.assertEqual(len(set(charges)), 1)
            self.assertEqual(charges[0], len(shift_witness.FAILURE_OBLIGATIONS) * (PLANTED_INPUTS + 1))

    def test_random_cli_matches_keyword_interface(self):
        path = FIXTURES / 'T1.json'
        expected = judge.check_path(path, budget_work=BUDGET, witness_mode='random', witness_seed=7)
        code, outputs = capture_cli(path, judge.PROFILE, ('--witness-mode', 'random', '--witness-seed', '7'))
        self.assertEqual(code, 1)
        self.assertEqual(json.loads(outputs['stdout']), expected)
        self.assertEqual(outputs['result.json'], (canonical(expected) + '\n').encode())

    def test_invalid_mode_arguments_refused_by_name(self):
        document = read_json(FIXTURES / 'identity.json')
        for kwargs, reason in (({'witness_mode': 'other'}, 'witness-mode'),
                               ({'witness_mode': 'random'}, 'witness-seed'),
                               ({'witness_mode': 'random', 'witness_seed': True}, 'witness-seed'),
                               ({'witness_mode': 'first', 'witness_seed': 0}, 'witness-seed'),
                               ({'witness_mode': 'first', 'witnesses': 1}, 'witnesses')):
            with self.subTest(kwargs=kwargs), self.assertRaisesRegex(ValueError, reason):
                judge.check(document, base=FIXTURES, budget_work=BUDGET, **kwargs)


class FirstKWitnessTests(unittest.TestCase):
    def test_full_domain_witness_output_bound(self):
        with tempfile.TemporaryDirectory() as tmp:
            document = planted(tmp, failed=(), inputs=MAX_CASES)
            # The profile bounds inputs x answers, so a full input domain
            # uses a singleton answer universe. Decoding to 1 is then a
            # decoder fault at every input, rather than a C1 membership fault.
            for side in ('source', 'target'):
                path = Path(tmp) / (side + '.json')
                endpoint = read_json(path)
                endpoint['types']['Answer'] = 'int 0..=0'
                path.write_text(json.dumps(endpoint))
                document[side]['sha256'] = sha(path.read_bytes())
            document['decoder']['program'] = expr(['const', 1])
            first = judge.check(document, budget_work=BUDGET, witness_mode='first')
            result = judge.check(document, budget_work=BUDGET, witness_mode='first-k', witnesses=FULL_DOMAIN_K)
            self.assertEqual(result['status'], first['status'])
            self.assertEqual(result['status'], 'Refuted')
            self.assertEqual([w['input'] for w in result['failures']], list(range(MAX_CASES)))
            detail = result['evidence_card']['evidence']
            self.assertEqual(detail['failure_counts']['decoder'], MAX_CASES)
            self.assertEqual(detail['witness_output']['entries'], MAX_CASES)
            self.assertLessEqual(len(canonical(result).encode()), MAX_BYTES)

    def test_generated_wrong_shifts_have_planted_exact_failure_sets(self):
        # Exhaust all subsets of a four-input QA domain. The production judge
        # supplies every verdict; the literal table supplies expected counts.
        input_count = len(PLANTED_FAILURES)
        with tempfile.TemporaryDirectory() as tmp:
            for mask in range(1 << input_count):
                failed = tuple(i for i in range(input_count) if mask & (1 << i))
                document = planted(tmp, failed=failed, inputs=input_count)
                first = judge.check(document, budget_work=BUDGET, witness_mode='first')
                for k in (1, input_count):
                    many = judge.check(document, budget_work=BUDGET, witness_mode='first-k', witnesses=k)
                    self.assertEqual(many['status'], first['status'], (mask, k))
                    self.assertEqual(many['evidence_card']['evidence']['failure_counts']['C1'], len(failed))
                    self.assertEqual([w['input'] for w in many['failures']], list(failed[:k]))
                random = judge.check(document, budget_work=BUDGET, witness_mode='random', witness_seed=mask)
                self.assertEqual(random['status'], first['status'], mask)
                self.assertEqual({w['obligation'] for w in random['failures']}, {'C1'} if failed else set())
                if failed:
                    self.assertIn(random['failures'][0]['input'], failed)

    def test_first_k_counts_distinct_inputs_and_has_no_hidden_k_cap(self):
        with tempfile.TemporaryDirectory() as tmp:
            document = planted(tmp)
            # A 101-bit K is intentionally much larger than the finite domain.
            for k in (1, 2, len(PLANTED_FAILURES), PLANTED_INPUTS, 1 << 100):
                result = judge.check(document, budget_work=BUDGET, witness_mode='first-k', witnesses=k)
                self.assertEqual(result['status'], 'Refuted')
                self.assertEqual([w['input'] for w in result['failures']], list(PLANTED_FAILURES[:k]))
                detail = result['evidence_card']['evidence']
                self.assertEqual(detail['failure_counts'], {'encoder': 0, 'decoder': 0, 'C1': len(PLANTED_FAILURES),
                                                          'C2': 0, 'nonvacuity': 0})
                self.assertEqual(detail['witnesses'], result['failures'])
                self.assertEqual(detail['witness_policy']['mode'], 'first-k')
                self.assertEqual(detail['witness_policy']['witnesses'], k)
                self.assertEqual(result['rows'], [])
                size = detail['witness_output']
                self.assertEqual(size['entry_bound'], len(shift_witness.FAILURE_OBLIGATIONS) * min(k, PLANTED_INPUTS))
                self.assertEqual(size['entries'], min(k, len(PLANTED_FAILURES)))
                self.assertEqual(size['canonical_bytes'], len(canonical(result['failures']).encode()))
                self.assertEqual(size['exchange_byte_bound'], MAX_BYTES)

    def test_planted_counts_for_every_production_failure_site(self):
        with tempfile.TemporaryDirectory() as tmp:
            for obligation in shift_witness.FAILURE_OBLIGATIONS:
                document = planted(tmp)
                condition = ['or', *[['eq', ['var', 'x'], ['const', x]] for x in PLANTED_FAILURES]]
                if obligation == 'encoder':
                    document['encoder'] = expr(['if', condition, ['const', PLANTED_INPUTS], ['var', 'x']])
                    document['decoder']['program'] = expr(['const', 0])
                elif obligation == 'decoder':
                    # The source universe contains exactly 0 and 1.
                    document['decoder']['program'] = expr(['if', condition, ['const', 2], ['const', 0]])
                elif obligation in {'C2', 'nonvacuity'}:
                    target = read_json(Path(tmp) / 'target.json')
                    target['predicate'] = expr(['not', condition])
                    Path(tmp, 'target.json').write_text(json.dumps(target))
                    document['target']['sha256'] = sha(Path(tmp, 'target.json').read_bytes())
                    document['decoder']['program'] = expr(['const', 0])
                first = judge.check(document, budget_work=BUDGET, witness_mode='first')
                many = judge.check(document, budget_work=BUDGET, witness_mode='first-k', witnesses=PLANTED_INPUTS)
                random = judge.check(document, budget_work=BUDGET, witness_mode='random', witness_seed=-7)
                self.assertEqual(first['status'], 'Refuted', obligation)
                self.assertEqual(many['status'], first['status'], obligation)
                self.assertEqual(random['status'], first['status'], obligation)
                self.assertEqual(many['checked_parts'], first['checked_parts'], obligation)
                counts = many['evidence_card']['evidence']['failure_counts']
                expected = {obligation} if obligation not in {'C2', 'nonvacuity'} else {'C2', 'nonvacuity'}
                for name, count in counts.items():
                    self.assertEqual(count, len(PLANTED_FAILURES) if name in expected else 0, (obligation, name))
                for name in expected:
                    self.assertEqual([w['input'] for w in many['failures'] if w['obligation'] == name],
                                     list(PLANTED_FAILURES))
                    self.assertIn(next(w['input'] for w in random['failures'] if w['obligation'] == name), PLANTED_FAILURES)

    def test_first_k_partial_counts_are_unknown_and_verdicts_are_preserved(self):
        with tempfile.TemporaryDirectory() as tmp:
            document = planted(tmp, failed=(0,), inputs=2)
            full = judge.check(document, budget_work=BUDGET, witness_mode='first')
            used = full['evidence_card']['evidence']['coverage']['work']
            for budget in range(used + 1):
                first = judge.check(document, budget_work=budget, witness_mode='first')
                many = judge.check(document, budget_work=budget, witness_mode='first-k', witnesses=1)
                self.assertEqual(many['status'], first['status'], budget)
                detail = many['evidence_card']['evidence']
                if detail['coverage']['completed']:
                    self.assertEqual(detail['failure_counts']['C1'], 1)
                else:
                    self.assertIsNone(detail['failure_counts'])
                self.assertEqual([w['input'] for w in many['failures']], [w['input'] for w in first['failures']])

    def test_empty_failure_set_counts_and_positive_k_validation(self):
        with tempfile.TemporaryDirectory() as tmp:
            document = planted(tmp, failed=())
            result = judge.check(document, budget_work=BUDGET, witness_mode='first-k', witnesses=PLANTED_INPUTS)
            self.assertEqual(result['status'], 'Found')
            self.assertEqual(set(result['evidence_card']['evidence']['failure_counts'].values()), {0})
            self.assertEqual(result['failures'], [])
            for k in (None, 0, -1, True, 1.0):
                with self.subTest(k=k), self.assertRaisesRegex(ValueError, 'positive.*witnesses'):
                    judge.check(document, budget_work=BUDGET, witness_mode='first-k', witnesses=k)
            with self.assertRaisesRegex(ValueError, 'witness-seed'):
                judge.check(document, budget_work=BUDGET, witness_mode='first-k', witnesses=1, witness_seed=0)

    def test_first_k_cli_and_candidates_use_the_same_policy_and_meters(self):
        path = FIXTURES / 'T4.json'
        expected = judge.candidates(path, budget_work=BUDGET, witness_mode='first-k', witnesses=2)
        code, outputs = capture_cli(path, 'zal/shift-candidates/1', ('--witness-mode', 'first-k', '--witnesses', '2'))
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(outputs['stdout']), expected)
        detail = expected['evidence_card']['evidence']
        children = [r['result']['evidence_card']['evidence'] for r in expected['candidates']]
        self.assertEqual(detail['witness_policy']['witnesses'], 2)
        self.assertEqual(detail['coverage']['witness_work'], sum(c['coverage']['witness_work'] for c in children))
        self.assertTrue(all(c['witness_policy']['mode'] == 'first-k' for c in children))


class ReplayWitnessTests(unittest.TestCase):
    def test_replay_reproduces_evidence_for_every_mode(self):
        with tempfile.TemporaryDirectory() as tmp:
            document = planted(tmp)
            for options in ({}, {'witness_mode': 'first'}, {'witness_mode': 'random', 'witness_seed': -7},
                            {'witness_mode': 'first-k', 'witnesses': 2}):
                result = judge.check(document, budget_work=BUDGET, **options)
                evidence = deepcopy(result['evidence_card'])
                self.assertEqual(judge.replay(document, evidence, budget_work=BUDGET, **options), result)
                self.assertEqual(evidence, result['evidence_card'])
                if options == {'witness_mode': 'first'}:
                    self.assertNotIn('witness_policy', evidence['evidence'])

    def test_replay_refuses_mode_mismatch_by_name(self):
        with tempfile.TemporaryDirectory() as tmp:
            document = planted(tmp)
            configurations = ({'witness_mode': 'first'}, {'witness_mode': 'random', 'witness_seed': 0},
                              {'witness_mode': 'first-k', 'witnesses': 2})
            for stored in configurations:
                evidence = judge.check(document, budget_work=BUDGET, **stored)['evidence_card']
                for requested in configurations:
                    if stored['witness_mode'] != requested['witness_mode']:
                        with self.subTest(stored=stored, requested=requested), self.assertRaisesRegex(ValueError, 'witness-mode mismatch'):
                            judge.replay(document, evidence, budget_work=BUDGET, **requested)

    def test_replay_refuses_seed_k_budget_and_witness_tampering(self):
        with tempfile.TemporaryDirectory() as tmp:
            document = planted(tmp)
            for original, changed, reason in (
                    ({'witness_mode': 'random', 'witness_seed': 0}, {'witness_mode': 'random', 'witness_seed': 1}, 'witness-seed mismatch'),
                    ({'witness_mode': 'first-k', 'witnesses': 2}, {'witness_mode': 'first-k', 'witnesses': 3}, 'witnesses mismatch')):
                evidence = judge.check(document, budget_work=BUDGET, **original)['evidence_card']
                with self.assertRaisesRegex(ValueError, reason):
                    judge.replay(document, evidence, budget_work=BUDGET, **changed)
                with self.assertRaisesRegex(ValueError, 'evidence replay mismatch'):
                    judge.replay(document, evidence, budget_work=BUDGET - 1, **original)
                tampered = deepcopy(evidence)
                tampered['evidence']['witnesses'][0]['input'] = 0
                with self.assertRaisesRegex(ValueError, 'evidence replay mismatch'):
                    judge.replay(document, tampered, budget_work=BUDGET, **original)
                tampered = deepcopy(evidence)
                tampered['evidence']['witness_policy']['implementation_sha256'] = '0' * len(sha(b''))
                with self.assertRaisesRegex(ValueError, 'evidence replay mismatch'):
                    judge.replay(document, tampered, budget_work=BUDGET, **original)

    def test_cli_replay_card_and_candidate_manifest(self):
        for filename, schema in (('T1.json', judge.PROFILE), ('T4.json', 'zal/shift-candidates/1')):
            path = FIXTURES / filename
            for options in ((), ('--witness-mode', 'random', '--witness-seed', '7'),
                            ('--witness-mode', 'first-k', '--witnesses', '2')):
                code, original = capture_cli(path, schema, options)
                with tempfile.TemporaryDirectory() as tmp:
                    evidence_path = Path(tmp) / 'evidence.json'
                    evidence_path.write_bytes(original['evidence.json'])
                    replayed_code, replayed = capture_cli(path, schema, (*options, '--replay', str(evidence_path)))
                    self.assertEqual(replayed_code, code)
                    self.assertEqual(replayed, original)
                    mismatched = ('--witness-mode', 'first') if options else ('--witness-mode', 'random', '--witness-seed', '7')
                    bad_code, bad = capture_cli(path, schema, (*mismatched, '--replay', str(evidence_path)))
                    self.assertEqual(bad_code, 2)
                    self.assertIn('witness-mode mismatch', json.loads(bad['stderr'])['reason'])
                    self.assertEqual(set(bad), {'stdout', 'stderr'})


if __name__ == '__main__':
    unittest.main()
