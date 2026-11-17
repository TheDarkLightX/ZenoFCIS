"""First-use controls are proposals checked only by the production family CLI."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from finite_evidence import read_json
from test_withdrawal_total_template import DEVELOPMENT, HELD_OUT

HERE=Path(__file__).resolve().parent
EXAMPLES=HERE/'examples/shift-families/withdrawal'


class WithdrawalFamilyUseTests(unittest.TestCase):
    def test_frozen_controls_and_largest_parser_value(self):
        self.assertTrue((EXAMPLES/'candidates.json').is_file(),'withdrawal family controls must be shipped')
        allowance=read_json(EXAMPLES/'allowance.json')
        for role,values in (('development',DEVELOPMENT),('held-out',HELD_OUT)):
            document=read_json(EXAMPLES/(role+'.json'))
            self.assertEqual(document['values'],[{'C':c} for c in values])
            self.assertTrue(document['reason'])
        n=720*(max(HELD_OUT)+1)
        self.assertEqual(allowance['machine_row_allowance'],n)
        self.assertEqual(allowance['budget_work'],10*n+2)
        with tempfile.TemporaryDirectory() as tmp:
            result=subprocess.run([sys.executable,'-B',str(HERE/'shift_family.py'),'check',
                    '--candidates',str(EXAMPLES/'candidates.json'),'--development',str(EXAMPLES/'development.json'),
                    '--held-out',str(EXAMPLES/'held-out.json'),'--budget-work',str(allowance['budget_work']),
                    '--machine-row-allowance',str(allowance['machine_row_allowance']),'--out',str(Path(tmp)/'checked')],capture_output=True,text=True)
            self.assertEqual(result.returncode,0,result.stderr)
            packet=json.loads(result.stdout)
            self.assertEqual(packet['status'],'Found')
            for candidate in packet['candidates']:
                records=candidate['result']['development']+candidate['result']['held_out']
                self.assertEqual([r['bindings']['C'] for r in records],list(DEVELOPMENT+HELD_OUT))
                wrong=None if candidate['id']=='identity' else int(candidate['id'].rsplit('-',1)[1])
                for record in records:
                    c=record['bindings']['C']
                    self.assertEqual(record['verdict'],'Refuted' if c==wrong else 'Found')
                    self.assertEqual(record['work'],(6 if wrong is None else 10)*720*(c+1)+2)
                    if c==wrong:
                        self.assertTrue(record['witnesses'])
                        self.assertIn('input',record['witnesses'][0])
                self.assertEqual(candidate['result']['refuted_values'],[] if wrong is None else [{'C':wrong}])
                if wrong is None:self.assertEqual(candidate['result']['scope'],'finite checked at C in {1, 2, 3, 4, 21}')

if __name__=='__main__':unittest.main()
