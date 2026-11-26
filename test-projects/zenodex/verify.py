#!/usr/bin/env python3
"""Compare the library's concrete map replay with Spot-reference scenarios."""
import argparse
import json
from pathlib import Path
import subprocess
import unittest

class PoolReference(unittest.TestCase):
    def test_keyed_pool_matches_spot_reference(self):
        argv=[args.cli,'--no-kb','contract','scenario',str(args.contract),'--file',str(args.scenarios),'--out',str(args.out),'--format','json']
        p=subprocess.run(argv,capture_output=True,text=True,timeout=120)
        args.out.with_suffix('.invocation.json').write_text(json.dumps({'argv':argv,'exit':p.returncode,'stdout':p.stdout,'stderr':p.stderr},indent=2)+'\n')
        packet=json.loads(args.out.read_text()) if args.out.is_file() else {}
        failures=[{'name':s['name'],'step':s.get('failure_step'),'observed':s['steps'][-1]} for s in packet.get('scenarios',[]) if s.get('failure_step') is not None]
        self.assertEqual(p.returncode,0,json.dumps(failures)[:2200] or p.stderr or p.stdout)
        self.assertEqual(packet.get('status'),'passed')
        self.assertEqual(packet.get('failed'),0)
        self.assertGreaterEqual(len(packet['scenarios'][0]['steps']),200)

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--cli',required=True);p.add_argument('--contract',required=True,type=Path);p.add_argument('--scenarios',required=True,type=Path);p.add_argument('--out',required=True,type=Path);args=p.parse_args();args.out.parent.mkdir(parents=True,exist_ok=True)
    suite=unittest.defaultTestLoader.loadTestsFromTestCase(PoolReference)
    result=unittest.TextTestRunner(verbosity=2).run(suite)
    raise SystemExit(0 if result.wasSuccessful() else 1)
