"""Registered domain controls, checked through shift_family.py only."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from finite_evidence import read_json

HERE = Path(__file__).resolve().parent
EXAMPLES = HERE/'examples/shift-families/admissible'


class AdmissibleFamilyUseTests(unittest.TestCase):
    def test_registered_original_source_and_domain_controls(self):
        self.assertTrue((EXAMPLES/'registration.json').is_file(), 'Freeze first-use values, cards and allowances before checking')
        registration = read_json(EXAMPLES/'registration.json')
        self.assertEqual(registration['development'], [1,2])
        self.assertEqual(registration['held_out'], [3,4,21])
        for name, expected in (
            ('original-controls', {'identity':set(), 'wrong-only-at-4':{4}, 'wrong-only-at-21':{21}}),
            ('domain-controls', {'inadmissible-only':set(), 'admissible-unreachable':{1,2,3,4,21}})):
            allowance = registration['runs'][name]
            with tempfile.TemporaryDirectory() as tmp:
                completed = subprocess.run([sys.executable,'-B',str(HERE/'shift_family.py'),'check',
                    '--candidates',str(EXAMPLES/(name+'.json')),'--development',str(EXAMPLES/'development.json'),
                    '--held-out',str(EXAMPLES/'held-out.json'),'--budget-work',str(allowance['budget_work']),
                    '--machine-row-allowance',str(allowance['machine_row_allowance']),
                    '--witness-mode','first-k','--witnesses','1','--out',str(Path(tmp)/'checked')],
                    text=True,capture_output=True)
                self.assertEqual(completed.returncode,0,completed.stderr)
                result=json.loads(completed.stdout)
                for candidate in result['candidates']:
                    family=candidate['result']; wrong=expected[candidate['id']]
                    rows=family['development']+family['held_out']
                    self.assertEqual([r['bindings']['C'] for r in rows], [1,2,3,4,21])
                    for row in rows:
                        self.assertEqual(row['verdict'],'Refuted' if row['bindings']['C'] in wrong else 'Found')
                    self.assertEqual({b['C'] for b in family['refuted_values']},wrong)
                    if wrong:
                        self.assertTrue(family['refutations'])
                        self.assertTrue(all('input' in r['witness'] and 'C' in r['bindings'] for r in family['refutations']))

if __name__ == '__main__': unittest.main()
