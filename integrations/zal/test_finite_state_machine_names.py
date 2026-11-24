"""Self-describing syntax, compatible old syntax, canonical models and endpoint forms."""
from copy import deepcopy
import json
from pathlib import Path
import re
import unittest

import app_effects
import typed2
import behavior2 as B
import shift_check as judge
from test_shift_admissible import AdmissibleShiftTests, MODEL
from test_withdrawal_total_template import identity

ROOT = Path(__file__).resolve().parents[2]
NEW = 'finite state machine '
ENGLISH = 'The finite state machine is '


class FiniteStateMachineNames(AdmissibleShiftTests):
    def test_new_symbolic_and_english_headers_and_legacy_alias(self):
        for version in ('zal 1;','zal 2;','zal 3;'):
            if version == 'zal 1;':
                text = MODEL.replace('zal 2;',version).replace('var count in 0..=2 initially 0;\n','').replace(
                    'control_and_variables','control_only').replace('invariant admitted: count <= 1;\n','')
            else:
                text = MODEL.replace('zal 2;',version)
            legacy = B.parse_any(text)
            model = B.parse_any(text.replace('machine domain_control;', NEW+'domain_control;'))
            self.assertEqual(model, legacy)
            self.assertEqual(model.revision, legacy.revision)
            self.assertIn(NEW+'domain_control;', model.render())
            self.assertIn(ENGLISH+'domain_control.', model.render(True))
            self.assertEqual(B.parse_any(model.render(True), 'english'), model)
            old_english = model.render(True).replace(ENGLISH,'The machine is ')
            self.assertEqual(B.parse_any(old_english,'english'), model)

    def test_primary_code_names_and_compatible_alias(self):
        self.assertTrue(hasattr(B,'FiniteStateMachine'), 'The owned type must name its finite state machine form')
        self.assertIs(B.Machine, B.FiniteStateMachine)
        self.assertEqual(B.FiniteStateMachine.__name__, 'FiniteStateMachine')
        from test_domain_caps import OLD_TUPLES
        self.assertEqual(judge.admit_machine_row_allowance(OLD_TUPLES + 1), OLD_TUPLES + 1)
        with self.assertRaisesRegex(ValueError, 'positive machine row allowance'):
            judge.admit_machine_row_allowance(0)

    def test_explicit_default_form_means_the_same_and_other_forms_refuse(self):
        card = identity(self.source())
        missing = self.check(card)
        for side in ('source','target'):
            card[side] = {**card[side], 'form':'finite-state-machine'}
        explicit = self.check(card)
        self.assertEqual(explicit['status'],missing['status'])
        self.assertEqual(explicit['rows'],missing['rows'])
        self.assertEqual(explicit['checked_parts'],missing['checked_parts'])
        for side in ('source','target'):
            for form in ('abstract-machine','problem',None,False,[],{}):
                bad = deepcopy(card); bad[side]['form'] = form
                with self.subTest(side=side,form=form), self.assertRaisesRegex(ValueError,'unsupported zal-model form'):
                    self.check(bad)

    def test_every_migrated_example_keeps_its_baseline_canonical_model_digest(self):
        records=json.loads((ROOT/'integrations/zal/test-data/finite-state-machine-migration.json').read_text())
        for item in records:
            with self.subTest(path=item['path']):
                text=(ROOT/item['path']).read_text()
                self.assertFalse(re.search(r'^(machine |The machine is )',text,re.M))
                self.assertTrue(re.search(r'^(finite state machine |The finite state machine is )',text,re.M))
                old=text.replace(NEW,'machine ').replace(ENGLISH,'The machine is ')
                if item['effects']:
                    legacy,*_,old_digest=app_effects.parse(old)
                    migrated,*_,new_digest=app_effects.parse(text)
                else:
                    parse=B.parse_template if item['template'] else typed2.parse_any
                    legacy=parse(old,item['syntax']); migrated=parse(text,item['syntax'])
                    old_digest,new_digest=legacy.revision,migrated.revision
                self.assertEqual(legacy,migrated)
                self.assertEqual(old_digest,new_digest)
                self.assertEqual(old_digest,item['model_sha256'])
                self.assertIn(NEW,migrated.render())
                self.assertIn(ENGLISH,migrated.render(True))

if __name__ == '__main__': unittest.main()
