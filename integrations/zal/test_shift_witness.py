"""Offline quality assurance for opt-in feedback on our open-source shift judge."""
from collections import Counter
from contextlib import redirect_stderr, redirect_stdout
from copy import deepcopy
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import shift_check as judge
from finite_evidence import read_json, sha
from test_shift_check import BUDGET, FIXTURES, expr, problem
from zal_notation.core import canonical
import shift_witness

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
GOLDEN = HERE / 'test-data/shift-first-bytes.json'
# These are test populations, not production limits. Four unequal positions
# expose first-only sampling; 256 deterministic seeds give 64 expected per bin.
PLANTED_INPUTS = 12
PLANTED_FAILURES = (1, 4, 8, 11)
SAMPLE_SEEDS = 256
EXPECTED_PER_BIN = SAMPLE_SEEDS // len(PLANTED_FAILURES)
BIN_TOLERANCE = EXPECTED_PER_BIN // 2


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


def byte_record(path, schema, extra=()):
    code, outputs = capture_cli(path, schema, extra)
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
    def test_first_bytes_match_3f856596(self):
        golden = read_json(GOLDEN)
        actual_paths = {str(p.relative_to(ROOT)) for p, _ in shipped_shifts()}
        self.assertEqual(actual_paths, set(golden['cases']))
        for path, schema in shipped_shifts():
            for extra in ((), ('--witness-mode', 'first')):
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
                full = judge.check(document, budget_work=BUDGET)
                used = full['evidence_card']['evidence']['coverage']['work']
                for budget in range(used + 1):
                    first = judge.check(document, budget_work=budget)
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
            self.assertGreater(charges[0], 0)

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
                               ({'witness_seed': 0}, 'witness-seed'),
                               ({'witnesses': 1}, 'witnesses')):
            with self.subTest(kwargs=kwargs), self.assertRaisesRegex(ValueError, reason):
                judge.check(document, base=FIXTURES, budget_work=BUDGET, **kwargs)


if __name__ == '__main__':
    unittest.main()
