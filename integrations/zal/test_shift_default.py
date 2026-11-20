"""The shift judge's default witness mode (2.8): repair with the registered K when no mode is given.

Owner, 2026-11-17, after the held-out live test H1e: "Repair mode shouldbe the default. It seems to work well."
First mode stays available by name and keeps its byte golden; fibre mode and first-k-last stay opt-in. Internal
callers whose behaviour must not change name first mode explicitly. These tests were committed, and recorded
failing, before the default changed.
"""
import ast
from copy import deepcopy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import shift_check as judge
import shift_witness
from finite_evidence import read_json, sha
from test_shift_check import BUDGET, FIXTURES
from test_shift_witness import GOLDEN, ROOT, byte_record, capture_cli, planted, shipped_shifts
from zal_notation.core import canonical

HERE = Path(__file__).resolve().parent
CANDIDATES = 'zal/shift-candidates/1'
# The owner's decision and the K registered and measured in H1d and H1e. They are stated again here, not imported
# from shift_witness, so that a changed production constant is caught instead of followed.
REGISTERED_DEFAULT = 'repair'
REGISTERED_K = 4
REPAIR_K = {'mode': REGISTERED_DEFAULT, 'witnesses': REGISTERED_K}
EXPLICIT_REPAIR = ('--witness-mode', 'repair', '--witnesses', str(REGISTERED_K))
FIRST = ('--witness-mode', 'first')
# The least positive K; it differs from the default, so a result that records it shows that an explicit K won.
OTHER_K = 1
# Recorded at e6adc0b3 on 2026-11-17, before the default changed (lane log baseline-identity):
# `shift_check.identity()` (the first-mode semantics identity) and the SHA-256 of the first golden file.
FIRST_IDENTITY = '733cfd51854e7fdd5d1cafe78f3868459c2bb67d70926ca5fe74996ed9ffec09'
FIRST_GOLDEN_SHA256 = 'bb1274ad6248d93b6c2da4c1d2b02bbd2d4ad395d0c642fef10626580201cbb0'


def card_policy(evidence_card):
    """The witness policy an evidence card records, without its source identity. Absent means first mode."""
    recorded = evidence_card['evidence'].get('witness_policy', {'mode': 'first'})
    return {key: value for key, value in recorded.items() if key != 'implementation_sha256'}


def refusal(outputs):
    return json.loads(outputs['stderr'])['reason']


class DefaultModeTests(unittest.TestCase):
    def test_named_defaults_are_the_owner_decision(self):
        self.assertEqual(getattr(shift_witness, 'DEFAULT_MODE', None), REGISTERED_DEFAULT)
        self.assertEqual(getattr(shift_witness, 'DEFAULT_REPAIR_WITNESSES', None), REGISTERED_K)

    def test_card_command_without_mode_records_repair_with_the_registered_k(self):
        path = FIXTURES / 'T1.json'
        code, outputs = capture_cli(path, judge.PROFILE)
        self.assertEqual(code, 1, outputs['stderr'])
        result, evidence = json.loads(outputs['result.json']), json.loads(outputs['evidence.json'])
        self.assertEqual(card_policy(evidence), REPAIR_K)
        self.assertEqual(card_policy(result['evidence_card']), REPAIR_K)
        self.assertTrue(evidence['evidence'].get('repair', {}).get('completed'))
        self.assertEqual(capture_cli(path, judge.PROFILE, EXPLICIT_REPAIR), (code, outputs))

    def test_candidates_command_without_mode_records_repair_with_the_registered_k(self):
        path = FIXTURES / 'T4.json'
        code, outputs = capture_cli(path, CANDIDATES)
        self.assertEqual(code, 0, outputs['stderr'])
        result, evidence = json.loads(outputs['result.json']), json.loads(outputs['evidence.json'])
        self.assertEqual(card_policy(evidence), REPAIR_K)
        for reply in result['candidates']:
            with self.subTest(candidate=reply['id']):
                self.assertEqual(card_policy(reply['result']['evidence_card']), REPAIR_K)
        self.assertEqual(capture_cli(path, CANDIDATES, EXPLICIT_REPAIR), (code, outputs))

    def test_every_shipped_card_without_mode_is_repair_with_the_registered_k_byte_for_byte(self):
        # The no-mode half of the former first-mode compatibility test: since 2.8 these bytes are repair mode's.
        cases = 0
        for path, schema in shipped_shifts():
            with self.subTest(path=path):
                self.assertEqual(byte_record(path, schema), byte_record(path, schema, EXPLICIT_REPAIR))
            cases += 1
        self.assertEqual(cases, len(read_json(GOLDEN)['cases']))

    def test_python_entry_points_without_mode_record_repair_with_the_registered_k(self):
        explicit = {'witness_mode': 'repair', 'witnesses': REGISTERED_K}
        with tempfile.TemporaryDirectory() as tmp:
            document = planted(tmp)
            plain = judge.check(document, budget_work=BUDGET)
            self.assertEqual(card_policy(plain['evidence_card']), REPAIR_K)
            self.assertEqual(canonical(plain), canonical(judge.check(document, budget_work=BUDGET, **explicit)))
        for function, name in ((judge.check_path, 'T1.json'), (judge.candidates, 'T4.json')):
            with self.subTest(function=function.__name__):
                plain = function(FIXTURES / name, budget_work=BUDGET)
                self.assertEqual(card_policy(plain['evidence_card']), REPAIR_K)
                self.assertEqual(canonical(plain), canonical(function(FIXTURES / name, budget_work=BUDGET, **explicit)))

    def test_repair_without_k_takes_the_registered_k_and_an_explicit_k_wins(self):
        with tempfile.TemporaryDirectory() as tmp:
            document = planted(tmp)
            result = judge.check(document, budget_work=BUDGET, witness_mode='repair')
            self.assertEqual(card_policy(result['evidence_card']), REPAIR_K)
            for options in ({'witness_mode': 'repair', 'witnesses': OTHER_K}, {'witnesses': OTHER_K}):
                with self.subTest(options=options):
                    result = judge.check(document, budget_work=BUDGET, **options)
                    self.assertEqual(card_policy(result['evidence_card']), {'mode': 'repair', 'witnesses': OTHER_K})
        path = FIXTURES / 'T1.json'
        for options, expected in ((('--witness-mode', 'repair'), REPAIR_K),
                                  (('--witness-mode', 'repair', '--witnesses', str(OTHER_K)),
                                   {'mode': 'repair', 'witnesses': OTHER_K}),
                                  (('--witnesses', str(OTHER_K)), {'mode': 'repair', 'witnesses': OTHER_K})):
            with self.subTest(options=options):
                code, outputs = capture_cli(path, judge.PROFILE, options)
                self.assertEqual(code, 1, outputs['stderr'])
                self.assertEqual(card_policy(json.loads(outputs['evidence.json'])), expected)

    def test_first_mode_by_name_versions_identity_and_keeps_its_golden(self):
        # The golden's bytes are compared by test_shift_witness.FirstCompatibilityTests; here its file and the
        # historical golden file stays pinned; only the source-bound checker identity is versioned.
        # The imported GOLDEN now binds the admissible-domain revision. This
        # historical digest still guards the original file, retained verbatim.
        self.assertEqual(sha((GOLDEN.parent/'shift-first-bytes.json').read_bytes()), FIRST_GOLDEN_SHA256)
        self.assertNotEqual(judge.identity(), FIRST_IDENTITY)
        self.assertEqual(judge.identity(witness_mode='first'), judge.identity())
        result = judge.check_path(FIXTURES / 'T1.json', budget_work=BUDGET, witness_mode='first')
        self.assertNotIn('witness_policy', result['evidence_card']['evidence'])
        self.assertEqual(result['evidence_card']['problem']['semantics_version'], judge.identity())
        self.assertTrue(result['rows'])

    def test_witnesses_are_still_refused_with_first_random_and_fibres(self):
        document = read_json(FIXTURES / 'T1.json')
        reason = 'witnesses requires witness-mode first-k, first-k-last or repair'
        for options, flags in (({'witness_mode': 'first'}, ('--witness-mode', 'first')),
                               ({'witness_mode': 'random', 'witness_seed': 0},
                                ('--witness-mode', 'random', '--witness-seed', '0')),
                               ({'witness_mode': 'fibres'}, ('--witness-mode', 'fibres'))):
            with self.subTest(options=options):
                with self.assertRaisesRegex(ValueError, reason):
                    judge.check(document, base=FIXTURES, budget_work=BUDGET, witnesses=OTHER_K, **options)
                code, outputs = capture_cli(FIXTURES / 'T1.json', judge.PROFILE, (*flags, '--witnesses', str(OTHER_K)))
                self.assertEqual(code, 2)
                self.assertIn(reason, refusal(outputs))
                self.assertEqual(set(outputs), {'stdout', 'stderr'})

    def test_listing_modes_still_require_k(self):
        document = read_json(FIXTURES / 'T1.json')
        for mode in ('first-k', 'first-k-last'):
            reason = mode + ' witness-mode requires positive integer witnesses'
            with self.subTest(mode=mode):
                with self.assertRaisesRegex(ValueError, reason):
                    judge.check(document, base=FIXTURES, budget_work=BUDGET, witness_mode=mode)
                with self.assertRaisesRegex(ValueError, reason):
                    judge.candidates(FIXTURES / 'T4.json', budget_work=BUDGET, witness_mode=mode)
                code, outputs = capture_cli(FIXTURES / 'T1.json', judge.PROFILE, ('--witness-mode', mode))
                self.assertEqual(code, 2)
                self.assertIn(reason, refusal(outputs))

    def test_a_seed_without_random_mode_is_still_refused(self):
        document = read_json(FIXTURES / 'T1.json')
        with self.assertRaisesRegex(ValueError, 'witness-seed requires witness-mode random'):
            judge.check(document, base=FIXTURES, budget_work=BUDGET, witness_seed=0)
        code, outputs = capture_cli(FIXTURES / 'T1.json', judge.PROFILE, ('--witness-seed', '0'))
        self.assertEqual(code, 2)
        self.assertIn('witness-seed requires witness-mode random', refusal(outputs))


class DefaultReplayTests(unittest.TestCase):
    def replayed(self, call):
        """A replay that should succeed; a refusal is a failed obligation here, not an error of the test."""
        try:
            return call()
        except ValueError as error:
            self.fail('replay refused: ' + str(error))

    def test_first_mode_evidence_replays_with_no_mode(self):
        with tempfile.TemporaryDirectory() as tmp:
            document = planted(tmp)
            first = judge.check(document, budget_work=BUDGET, witness_mode='first')
            evidence = deepcopy(first['evidence_card'])
            self.assertNotIn('witness_policy', evidence['evidence'])   # recorded under the old default: no policy
            self.assertEqual(self.replayed(lambda: judge.replay(document, evidence, budget_work=BUDGET)), first)
        for filename, schema, run in (('T1.json', judge.PROFILE, judge.check_path),
                                      ('T4.json', CANDIDATES, judge.candidates)):
            path = FIXTURES / filename
            with self.subTest(path=filename), tempfile.TemporaryDirectory() as tmp:
                code, original = capture_cli(path, schema, FIRST)
                evidence_path = Path(tmp) / 'evidence.json'
                evidence_path.write_bytes(original['evidence.json'])
                expected = run(path, budget_work=BUDGET, witness_mode='first')
                replayed = self.replayed(lambda: judge.replay_path(path, evidence_path, budget_work=BUDGET,
                                                                   candidate_scope=schema == CANDIDATES))
                self.assertEqual(replayed, expected)
                self.assertEqual(capture_cli(path, schema, ('--replay', str(evidence_path))), (code, original))

    def test_default_evidence_replays_with_no_mode(self):
        with tempfile.TemporaryDirectory() as tmp:
            document = planted(tmp)
            plain = judge.check(document, budget_work=BUDGET)
            evidence = deepcopy(plain['evidence_card'])
            self.assertEqual(self.replayed(lambda: judge.replay(document, evidence, budget_work=BUDGET)), plain)
        for filename, schema in (('T1.json', judge.PROFILE), ('T4.json', CANDIDATES)):
            path = FIXTURES / filename
            with self.subTest(path=filename), tempfile.TemporaryDirectory() as tmp:
                code, original = capture_cli(path, schema)
                evidence_path = Path(tmp) / 'evidence.json'
                evidence_path.write_bytes(original['evidence.json'])
                self.assertEqual(capture_cli(path, schema, ('--replay', str(evidence_path))), (code, original))

    def test_an_explicit_different_mode_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            document = planted(tmp)
            first = judge.check(document, budget_work=BUDGET, witness_mode='first')['evidence_card']
            plain = judge.check(document, budget_work=BUDGET)['evidence_card']
            for evidence, options in ((first, {'witness_mode': 'repair'}),
                                      (first, {'witness_mode': 'repair', 'witnesses': REGISTERED_K}),
                                      (plain, {'witness_mode': 'first'}),
                                      (plain, {'witness_mode': 'first-k', 'witnesses': REGISTERED_K})):
                with self.subTest(recorded=card_policy(evidence), options=options), \
                        self.assertRaisesRegex(ValueError, 'witness-mode mismatch'):
                    judge.replay(document, evidence, budget_work=BUDGET, **options)
        path = FIXTURES / 'T1.json'
        for recorded, requested in ((FIRST, ('--witness-mode', 'repair')), ((), FIRST)):
            with self.subTest(recorded=recorded, requested=requested), tempfile.TemporaryDirectory() as tmp:
                _, original = capture_cli(path, judge.PROFILE, recorded)
                evidence_path = Path(tmp) / 'evidence.json'
                evidence_path.write_bytes(original['evidence.json'])
                code, outputs = capture_cli(path, judge.PROFILE, (*requested, '--replay', str(evidence_path)))
                self.assertEqual(code, 2)
                self.assertIn('witness-mode mismatch', refusal(outputs))
                self.assertEqual(set(outputs), {'stdout', 'stderr'})

    def test_a_replay_with_no_mode_checks_a_given_k_or_seed_against_the_record(self):
        with tempfile.TemporaryDirectory() as tmp:
            document = planted(tmp)
            first = judge.check(document, budget_work=BUDGET, witness_mode='first')['evidence_card']
            plain = judge.check(document, budget_work=BUDGET)['evidence_card']
            for evidence, options, reason in ((plain, {'witnesses': OTHER_K}, 'witnesses mismatch'),
                                              (first, {'witnesses': OTHER_K}, 'witnesses requires'),
                                              (first, {'witness_seed': 0}, 'witness-seed requires')):
                with self.subTest(recorded=card_policy(evidence), options=options), \
                        self.assertRaisesRegex(ValueError, reason):
                    judge.replay(document, evidence, budget_work=BUDGET, **options)

    def test_repair_replay_without_k_uses_the_registered_k(self):
        with tempfile.TemporaryDirectory() as tmp:
            document = planted(tmp)
            registered = judge.check(document, budget_work=BUDGET, witness_mode='repair', witnesses=REGISTERED_K)
            self.assertEqual(self.replayed(lambda: judge.replay(document, registered['evidence_card'],
                                                                budget_work=BUDGET, witness_mode='repair')), registered)
            other = judge.check(document, budget_work=BUDGET, witness_mode='repair', witnesses=OTHER_K)['evidence_card']
            with self.assertRaisesRegex(ValueError, 'witnesses mismatch'):
                judge.replay(document, other, budget_work=BUDGET, witness_mode='repair')


# Production callers that name no mode on purpose, each with its reason. No other production call may omit it.
FOLLOW_THE_DEFAULT = {
    ('integrations/zal/mcp.py', 'check_path'):
        'MCP zal_shift_check has no mode parameter and follows the default; workflow.checker_identity hashes mcp.py, '
        'so naming first there would change the first-mode identity and every first-mode evidence byte',
}
ENTRY_POINTS = frozenset({'check', 'check_path', 'candidates', 'replay', 'replay_path'})


def judge_calls(path):
    """(line, entry point, names a mode) for every call of a judge entry point in one module, by its AST."""
    tree = ast.parse(path.read_text(encoding='utf-8'))
    modules = {alias.asname or alias.name for node in ast.walk(tree) if isinstance(node, ast.Import)
               for alias in node.names if alias.name == 'shift_check'}
    imported = {alias.asname or alias.name: alias.name for node in ast.walk(tree)
                if isinstance(node, ast.ImportFrom) and node.module == 'shift_check'
                for alias in node.names if alias.name in ENTRY_POINTS}
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        if isinstance(func, ast.Attribute) and isinstance(func.value, ast.Name) and func.value.id in modules \
                and func.attr in ENTRY_POINTS:
            name = func.attr
        elif isinstance(func, ast.Name) and func.id in imported:
            name = imported[func.id]
        else:
            continue
        yield node.lineno, name, any(keyword.arg == 'witness_mode' for keyword in node.keywords)


class InternalCallerTests(unittest.TestCase):
    def test_every_production_caller_names_its_mode(self):
        missing, followers = [], set()
        for directory in (HERE, ROOT / 'tools'):
            for path in sorted(directory.rglob('*.py')):
                relative = str(path.relative_to(ROOT))
                # Tests may rely on the default; the judge's own delegation passes resolved options.
                if path.name.startswith('test_') or path.resolve() == Path(judge.__file__).resolve():
                    continue
                if b'shift_check' not in path.read_bytes():
                    continue
                for line, name, named in judge_calls(path):
                    if named:
                        continue
                    if (relative, name) in FOLLOW_THE_DEFAULT:
                        followers.add((relative, name))
                    else:
                        missing.append(relative + ':' + str(line) + ' ' + name)
        self.assertEqual(missing, [])
        self.assertEqual(followers, set(FOLLOW_THE_DEFAULT))

    def spied(self, call):
        """The witness_mode argument of every judge.check made while `call` runs."""
        modes, real = [], judge._interpret_card

        def spy(*args, **kwargs):
            modes.append(kwargs.get('witness_mode', 'NOT NAMED'))
            return real(*args, **kwargs)
        with patch.object(judge, '_interpret_card', spy):
            value = call()
        return modes, value

    def test_extended_review_checks_a_shift_card_in_first_mode(self):
        from extended_review import Document, inspect
        source = (FIXTURES / 'T1.json').read_text()
        modes, review = self.spied(lambda: inspect(Document.parse(source, base=FIXTURES, budget_work=BUDGET)))
        self.assertEqual(modes, ['first'])
        expected = judge.check(json.loads(source), base=FIXTURES, budget_work=BUDGET, witness_mode='first')
        self.assertEqual(review['detail'], expected)

    def test_extended_review_replays_first_mode_evidence_in_first_mode(self):
        from extended_review import REPLAY, Document, inspect
        request = read_json(FIXTURES / 'identity.json')
        card = judge.check(request, base=FIXTURES, budget_work=BUDGET, witness_mode='first')['evidence_card']
        source = json.dumps({'schema': REPLAY, 'request': request, 'evidence_card': card})
        try:
            modes, review = self.spied(lambda: inspect(Document.parse(source, base=FIXTURES, budget_work=BUDGET)))
        except ValueError as error:
            self.fail('review refused first-mode evidence: ' + str(error))
        self.assertEqual(modes, ['first'])
        self.assertEqual(review['card'], card)

    def test_shift_value_checks_its_shift_in_first_mode(self):
        import shift_value
        from test_shift_value import BUDGET as VALUE_BUDGET, value_card
        modes, result = self.spied(lambda: shift_value.check(value_card(), budget_work=VALUE_BUDGET))
        self.assertEqual(modes, ['first'])
        self.assertEqual(result['status'], 'Found')

    def test_the_mcp_tool_follows_the_default(self):
        from mcp import Bridge
        path = FIXTURES / 'T1.json'
        result = Bridge(None).call('zal_shift_check', {'card_path': str(path), 'budget_work': BUDGET})
        self.assertEqual(card_policy(result['evidence_card']), REPAIR_K)
        self.assertEqual(result, judge.check_path(path, budget_work=BUDGET))


if __name__ == '__main__':
    unittest.main()
