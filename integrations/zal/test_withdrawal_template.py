"""Offline QA of the supplied withdrawal pause family and its actual bounds."""
import hashlib
import math
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import behavior2 as B
from test_domain_caps import OLD_CONFIGURATIONS, OLD_RANGE_VALUES, OLD_TUPLES

HERE = Path(__file__).resolve().parent
TEMPLATE = HERE / 'examples/templates/withdrawal-pause.zal'
SOURCE_SHA256 = 'f222115a0e68c4611e90cfe57b277392d97aa1b9ed24c94a73c5b121610a7892'
# Lower endpoint, original instance, and the larger values in the supplied lead probe.
CHECK_VALUES = (1, 2, 3, 4, 6, 8)


def limits(template):
    model = template.instantiate({'C': 1})
    fixed = len(model.states) * math.prod(v.high-v.low+1 for v in model.variables if v.name != 'pause')
    fresh = len(model.events) * 2**len(model.facts) * math.prod(i.high-i.low+1 for i in model.inputs)
    configuration_limit = OLD_CONFIGURATIONS // fixed - 1
    tuple_limit = OLD_TUPLES // (fixed*fresh) - 1
    return fixed, fresh, configuration_limit, min(configuration_limit, tuple_limit, OLD_RANGE_VALUES-1, B.MAX_LITERAL)


class WithdrawalTemplateTests(unittest.TestCase):
    def template(self):
        self.assertTrue(TEMPLATE.is_file(), 'the supplied withdrawal template must be shipped')
        self.assertEqual(hashlib.sha256(TEMPLATE.read_bytes()).hexdigest(), SOURCE_SHA256)
        return B.parse_template(TEMPLATE.read_text())

    def test_supplied_bytes_and_both_surfaces(self):
        template = self.template()
        for english in (False, True):
            self.assertEqual(B.parse_template(template.render(english), 'english' if english else 'symbolic'), template)

    def test_check_lead_values(self):
        template = self.template()
        for c in CHECK_VALUES:
            with self.subTest(C=c):
                result = B.check(template.instantiate({'C': c}), 'offline QA')
                self.assertEqual(result['status'], 'pass-with-scope')

    def test_original_instance_cli_diff(self):
        with tempfile.TemporaryDirectory() as tmp:
            instance = Path(tmp) / 'two.zal'
            command = [sys.executable, '-B', str(HERE/'run.py')]
            result = subprocess.run(command+['instantiate', str(TEMPLATE), '--param', 'C=2', '--out', str(instance)], capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            result = subprocess.run(command+['diff', str(HERE/'examples/withdrawal2.zal'), str(instance)], capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            import json
            packet = json.loads(result.stdout)
            self.assertEqual(packet['comparison'], 'same-functional-observations-on-declared-domain')
            self.assertFalse(packet['witnesses'])

    def test_derived_admission_boundary_and_configuration_only_estimate(self):
        template = self.template()
        fixed, fresh, configuration_limit, maximum = limits(template)
        self.assertEqual(fixed, 2*5*3*2)
        self.assertEqual(fresh, 3*2*2)
        for c in (1, 2, maximum):
            model = template.instantiate({'C': c})
            self.assertEqual(sum(1 for _ in model.configurations()), fixed*(c+1))
        with B.domain_caps(tuples=OLD_TUPLES), self.assertRaisesRegex(B.Refusal, 'input tuples'):
            template.instantiate({'C': maximum+1})
        self.assertIsInstance(template.instantiate({'C': maximum+1}), B.Machine)
        # The brief's 67 is the former configuration-only limit. The historical
        # scalar-width caller policy still refuses both values.
        self.assertEqual(configuration_limit, 67)
        for c in (configuration_limit, configuration_limit+1):
            with self.subTest(C=c), B.domain_caps(range_values=OLD_RANGE_VALUES), self.assertRaisesRegex(B.Refusal, 'Integer pause.*range'):
                template.instantiate({'C': c})

if __name__ == '__main__':
    unittest.main()
