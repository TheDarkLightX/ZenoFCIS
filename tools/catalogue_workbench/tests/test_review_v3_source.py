"""Disk changes must not mix loaded semantics with new source bindings."""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
# The copied adapter executes the in-tree ZAL package; give the isolated process the same frontend.
ZAL_ROOT = ROOT.parents[1] / 'integrations' / 'zal'

class SourceReview(unittest.TestCase):
    def test_stale_process_refuses_after_source_change(self):
        with tempfile.TemporaryDirectory() as temp:
            dst = Path(temp)
            for name in ('core','zal_adapter'):
                shutil.copytree(ROOT/name,dst/name,ignore=shutil.ignore_patterns('__pycache__'))
            shutil.copy2(ROOT/'server.py',dst/'server.py')
            script = '''
from pathlib import Path
from core import engine,pruning
from core.strict import Refusal
cert=pruning.learn('first-original-index',['sort_values'])['certificate']
p=Path('core/plugins/batch_search.py')
p.write_bytes(p.read_bytes()+b'\\n# isolated adversarial disk change\\n')
for name,call in [('identity',engine.source_identity),('context',lambda:pruning.context('membership')),('learn',lambda:pruning.learn('first-original-index',['sort_values'])),('replay',lambda:pruning.replay(cert))]:
    try: call()
    except Refusal: pass
    else: raise RuntimeError(name+' accepted changed source')
print('4 stale-process paths refused')
'''
            command=[sys.executable]+(['-O'] if not __debug__ else [])+['-c',script]
            env=dict(os.environ,PYTHONPATH=str(ZAL_ROOT))
            result=subprocess.run(command,cwd=dst,env=env,text=True,capture_output=True,timeout=20)
            self.assertEqual(result.returncode,0,result.stdout+result.stderr)
            self.assertIn('4 stale-process paths refused',result.stdout)

if __name__ == '__main__':
    unittest.main()
