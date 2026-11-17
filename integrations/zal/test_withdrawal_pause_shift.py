"""The family tool decides fixed-target pause-class proposals; offline QA."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from finite_evidence import read_json
import shift_family_card as cards
from test_withdrawal_total_template import DEVELOPMENT, HELD_OUT

HERE=Path(__file__).resolve().parent
EXAMPLES=HERE/'examples/shift-families/withdrawal'


class PauseClassProposalTests(unittest.TestCase):
    def test_fixed_target_feedback_and_revised_proposal(self):
        self.assertTrue((EXAMPLES/'pause-class-rounds.json').is_file(),'retain both pause-class proposal rounds')
        manifest=read_json(EXAMPLES/'pause-class-rounds.json')
        allowance=read_json(EXAMPLES/'pause-class-allowance.json')
        for entry in manifest['candidates']:
            card=read_json(EXAMPLES/entry['path'])
            self.assertEqual(card['target']['kind'],'zal-model')
            self.assertEqual(card['target']['path'],'pause-class-target.zal')
            self.assertGreater(cards.expression_nodes(card['decoder']['program']),1)
        with tempfile.TemporaryDirectory() as tmp:
            result=subprocess.run([sys.executable,'-B',str(HERE/'shift_family.py'),'check',
                '--candidates',str(EXAMPLES/'pause-class-rounds.json'),'--development',str(EXAMPLES/'development.json'),
                '--held-out',str(EXAMPLES/'held-out.json'),'--budget-work',str(allowance['budget_work']),
                '--machine-row-allowance',str(allowance['machine_row_allowance']),'--out',str(Path(tmp)/'checked')],capture_output=True,text=True)
            self.assertEqual(result.returncode,0,result.stderr)
            packet=json.loads(result.stdout)
            first,second=packet['candidates']
            for candidate in packet['candidates']:self.assertFalse(candidate['target_grows_with_parameters'])
            for record in first['result']['development']+first['result']['held_out']:
                self.assertEqual(record['verdict'],'Found' if record['bindings']['C']<=2 else 'Refuted')
            self.assertTrue(first['result']['refutations'])
            self.assertTrue(all('input' in item['witness'] for item in first['result']['refutations']))
            self.assertEqual(second['result']['status'],'Found')
            self.assertEqual(second['result']['scope'],'finite checked at C in {1, 2, 3, 4, 21}')

if __name__=='__main__':unittest.main()
