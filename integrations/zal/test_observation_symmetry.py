"""Observation-profile obligations and full-arena replay of orbit search."""
from copy import deepcopy
from dataclasses import replace
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import behavior
import behavior2 as B
import observation_game as G
import observation_symmetry as S
import observations
from resource_policy import LEGACY

HERE = Path(__file__).parent
EXAMPLES = HERE/'examples/observations'
GENERATOR = 'symmetry worlds: swap (applied absent) (apply drop) (retry stop);'


def example(mode='partial', equal=True):
    original = behavior.parse((EXAMPLES/'delivery.zal').read_text())
    model = B.parse(B.lift_profile1(original).render() + GENERATOR)
    profile = json.loads((EXAMPLES/('delivery.'+mode+'.json')).read_text())
    profile['model_revision'] = model.revision
    if equal:
        for item in profile['costs']:
            if item['event'] == 'retry': item['units'] = 1
    return model,profile


class ObservationSymmetryTests(unittest.TestCase):
    def test_T1_unequal_cost_refuses_equal_cost_matches_full_on_both_profiles(self):
        model,document = example(equal=False)
        with self.assertRaisesRegex(ValueError,'cost obligation'): G.parse_profile(document,model)
        for mode in ('partial','perfect'):
            model,document = example(mode)
            profile = G.parse_profile(document,model)
            result = G.check(model,profile)
            self.assertEqual(result['status'],'UNREALIZABLE' if mode == 'partial' else 'CHECKED',result)
            self.assertLess(result['symmetry']['orbit_nodes'],result['symmetry']['full_game_nodes'])
            full = replace(model,symmetries=())
            full_profile = G.parse_profile({**document,'model_revision':full.revision},full)
            baseline = G.check(full,full_profile)
            self.assertEqual(result['status'],baseline['status'])
            self.assertEqual(result['verdict']['winning_concrete_roots'],baseline['verdict']['winning_concrete_roots'])
            self.assertEqual(result['packet']['certificate']['winning'],baseline['packet']['certificate']['winning'])
            self.assertEqual(G.verify(model,profile,result),result['verdict'])
            self.assertEqual(result['symmetry']['optimality'],'not-claimed')

    def test_T2_service_state_must_stay_service(self):
        model,document = example(equal=True)
        model = B.parse(model.render().replace(GENERATOR,'symmetry outcomes: swap (bad good) (retry stop);'))
        # Canonical rendering may reorder the original generator's pairs.
        model = B.parse(replace(model,symmetries=()).render()+'symmetry outcomes: swap (bad good) (retry stop);')
        document.update(model_revision=model.revision,bad_states=[])
        with self.assertRaisesRegex(ValueError,'service-state obligation'): G.parse_profile(document,model)

    def test_owners_bad_states_and_observation_partition_are_preserved(self):
        for mutation,expected in [('owner','owner obligation'),('bad','bad-state obligation'),('labels','observation-label')]:
            model,document = example('perfect')
            if mutation == 'owner':
                for row in document['states']:
                    if row['state'] == 'absent': row['owner'] = 1
            elif mutation == 'bad': document['bad_states'] = ['applied']
            else:
                for row in document['states']:
                    if row['state'] == 'applied': row['observation'] = 'pending'
            with self.assertRaisesRegex(ValueError,expected): G.parse_profile(document,model)

    def test_T3_response_bound_counts_original_transitions(self):
        for bound,expected in [(1,'UNREALIZABLE'),(2,'CHECKED')]:
            model,document = example('perfect'); document['response_bound'] = bound
            result = G.check(model,G.parse_profile(document,model))
            self.assertEqual(result['status'],expected,result)
            self.assertEqual(result['scope']['completion'],'first service visit within the declared number of original model transitions')

    def test_full_checker_rejects_corrupt_lifted_certificate(self):
        model,document = example('perfect'); profile = G.parse_profile(document,model)
        solve = S.solve
        def corrupt(*args):
            packet,summary = solve(*args)
            packet['certificate']['winning'] = list(range(len(packet['game']['nodes'])))
            return packet,summary
        with patch.object(S,'solve',corrupt):
            result = G.check(model,profile)
            self.assertEqual(result['status'],'UNKNOWN',result)
            self.assertNotIn('packet',result)
        result = G.check(model,profile)
        forged = deepcopy(result); forged['symmetry']['orbit_nodes'] += 1
        with self.assertRaisesRegex(ValueError,'symmetry evidence'): G.verify(model,profile,forged)

    def test_explicit_modern_policy_and_zero_budget(self):
        model,document = example('perfect')
        policy = LEGACY
        document.update(schema=G.SCHEMA_2,resource_policy=policy.wire())
        profile = G.parse_profile(document,model)
        result = G.check_with_policy(model,profile,policy=policy)
        self.assertEqual(result['status'],'CHECKED',result)
        self.assertEqual(G.verify(model,profile,result),result['verdict'])
        tiny = replace(policy,max_work=0)
        document['resource_policy'] = tiny.wire()
        stopped = G.check_with_policy(model,G.parse_profile(document,model),policy=tiny)
        self.assertEqual(stopped['status'],'UNKNOWN'); self.assertNotIn('packet',stopped)

    def test_profile2_variables_need_explicit_state_views_and_ownership(self):
        model,document = example()
        with self.assertRaisesRegex(ValueError,'state views require no variables'):
            other = B.parse(model.render()+'var count in 0..=1 initially 0;')
            G.parse_profile({**document,'model_revision':other.revision},other)
        original = model.data(),deepcopy(document)
        result = G.check(model,G.parse_profile(document,model))
        result['symmetry']['classes'].clear()
        self.assertEqual((model.data(),document),original)
        self.assertTrue(G.check(model,G.parse_profile(document,model))['symmetry']['classes'])

    def test_cli_bundle_replays_profile2_symmetries(self):
        model,document = example('perfect')
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp); source=root/'model.zal'; profile=root/'profile.json'; out=root/'bundle'
            source.write_text(model.render()); profile.write_text(json.dumps(document))
            command = [sys.executable,'-B',str(HERE/'observations.py')]
            checked = subprocess.run(command+['game',str(source),str(profile),'--out',str(out)],capture_output=True,text=True)
            self.assertEqual(checked.returncode,0,checked.stdout+checked.stderr)
            verdict = observations.verify(out,source,profile)
            self.assertTrue(verdict)

if __name__ == '__main__': unittest.main()
