#!/usr/bin/env python3
"""Offline QA: named production defects must cause assertions; restore exact bytes."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import time

ROOT=Path(__file__).resolve().parents[1]
ZAL=ROOT/'integrations/zal'
DOMAIN='test_shift_admissible.AdmissibleShiftTests.'
NAMES='test_finite_state_machine_names.FiniteStateMachineNames.'
DEFECTS=(
 {'id':'includes-inadmissible','obligation':'The source domain contains exactly invariant-satisfying configurations, with every input.',
  'file':'shift_check.py','before':'        if configurations[key] is not None:\n            continue',
  'after':'        if False:\n            continue','test':DOMAIN+'test_domain_is_all_admissible_configurations_with_every_input'},
 {'id':'drops-admissible','obligation':'Every admissible configuration is judged, including unreachable configurations.',
  'file':'shift_check.py','before':'        if configurations[key] is not None:\n            continue',
  'after':"        if configurations[key] is not None or json.loads(key)['variables'].get('count') == 1:\n            continue",
  'test':DOMAIN+'test_domain_is_all_admissible_configurations_with_every_input'},
 {'id':'skips-reachable-invariants','obligation':'A reachable invariant violation refuses the source and target by name before filtering.',
  'file':'shift_check.py','before':"        if configurations[key] is not None:\n            raise EndpointRefusal('reachable-invariants: '",
  'after':"        if False:\n            raise EndpointRefusal('reachable-invariants: '",
  'test':DOMAIN+'test_reachable_invariant_failure_refuses_both_endpoints_by_name'},
 {'id':'accepts-inadmissible-encoding','obligation':'An encoded input must belong to the admissible target domain; failure is Refuted with an encoder witness.',
  'file':'shift_check.py','before':'        targets = {x: row for x, row in zip(target.inputs, target.answers)}',
  'after':'        targets = {x: row for x, row in zip(target.inputs, target.answers)}\n        for x, p in zip(source.inputs, source.answers): targets.setdefault(x, p)',
  'test':DOMAIN+'test_encoded_input_must_be_an_admissible_target_state'},
 {'id':'renders-old-keyword','obligation':'Every renderer emits finite state machine while retaining legacy parser aliases.',
  'file':'behavior2.py','before':'f"finite state machine {self.name};"','after':'f"machine {self.name};"',
  'test':NAMES+'test_new_symbolic_and_english_headers_and_legacy_alias'},
 {'id':'ignores-form','obligation':'A zal-model form other than finite-state-machine refuses by name.',
  'file':'shift_check.py','before':"        need(type(reference.get('form', 'finite-state-machine')) is str and",
  'after':"        need(True or type(reference.get('form', 'finite-state-machine')) is str and",
  'test':NAMES+'test_explicit_default_form_means_the_same_and_other_forms_refuse'},
 {'id':'skips-target-preservation','obligation':'Target invariants pass their own invariant-preservation check.',
  'file':'shift_check.py','before':'        if preservation_failure is not None:',
  'after':'        if False:',
  'test':DOMAIN+'test_target_invariant_preservation_must_pass_its_own_check'},
)

def sha(raw):return hashlib.sha256(raw).hexdigest()

def main():
 parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--out',type=Path,required=True);args=parser.parse_args()
 args.out.mkdir(exist_ok=False,parents=True)
 originals={d['file']:(ZAL/d['file']).read_bytes() for d in DEFECTS}
 # The plan, exact obligations and source pins exist before the first mutation.
 (args.out/'plan.json').write_text(json.dumps({'defects':DEFECTS,'sources':{k:sha(v) for k,v in originals.items()}},indent=2)+'\n')
 records=[]
 def run(d,phase):
  start=time.monotonic();done=subprocess.run([sys.executable,'-B','-m','unittest','-v',d['test']],cwd=ZAL,text=True,capture_output=True)
  output=done.stdout+done.stderr;(args.out/(d['id']+'-'+phase+'.log')).write_text(output)
  return {'exit':done.returncode,'elapsed_seconds':time.monotonic()-start,
          'assertion_caught':done.returncode==1 and 'AssertionError' in output and 'FAILED (failures=' in output and 'errors=' not in output}
 try:
  for d in DEFECTS:
   path=ZAL/d['file'];raw=originals[d['file']];before=d['before'].encode();after=d['after'].encode()
   assert raw.count(before)==1,(d['id'],'mutation must select exactly one production site')
   normal=run(d,'normal');assert normal['exit']==0,(d['id'],normal)
   try:
    path.write_bytes(raw.replace(before,after));mutated=run(d,'mutated')
   finally:path.write_bytes(raw)
   assert path.read_bytes()==raw
   restored=run(d,'restored')
   row={'id':d['id'],'obligation':d['obligation'],'normal':normal,'mutated':mutated,'restored':restored,'restored_sha256':sha(path.read_bytes()),'byte_exact':path.read_bytes()==raw}
   records.append(row);(args.out/'result.json').write_text(json.dumps(records,indent=2)+'\n')
   print(json.dumps(row),flush=True)
   assert mutated['assertion_caught'],(d['id'],'only assertions count')
   assert restored['exit']==0
 finally:
  for name,raw in originals.items():
   (ZAL/name).write_bytes(raw)
   assert (ZAL/name).read_bytes()==raw
 return 0

if __name__=='__main__':sys.exit(main())
