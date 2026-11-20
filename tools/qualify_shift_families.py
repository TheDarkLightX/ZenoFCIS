#!/usr/bin/env python3
"""Plant five named defects in our new family tools; require assertion failures.

Run serially with no other use of these production files. Original bytes are
restored in finally, and checked after each defect. Errors/timeouts never count
as detections. The caller chooses a timeout after measuring the normal tests.
"""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
ZAL = ROOT/'integrations/zal'
CONTROLS = (
    ('substitution-in-every-position', 'An integer binding must replace every declared program position.',
     'shift_family_card.py', "card['decoder']['program'] = bind_program(card['decoder']['program'], bindings)",
     "card['decoder']['program'] = bind_program(card['decoder']['program'], {k: v+1 for k, v in bindings.items()})",
     'test_shift_family_card.FamilyCardTests.test_instances_equal_explicit_substitution_bytes_in_every_position'),
    ('held-out-coverage', 'Every held-out binding must be checked after development.',
     'shift_verdict.py', "for role, directory in [('development', 'development'), ('held_out', 'held-out')]:",
     "for role, directory in [('development', 'development'), ('held_out', 'held-out')]:\n        if role == 'held_out':\n            phases[role] = []\n            continue",
     'test_shift_family.FamilyCheckTests.test_all_values_are_checked_development_first_and_judge_bytes_are_preserved'),
    ('unknown-is-not-found', 'A family with an unresolved value and no refutation must remain Unknown.',
     'shift_verdict.py', "if verdicts and all(v == 'Found' for v in verdicts)",
     'if verdicts',
     'test_shift_family.FamilyCheckTests.test_unknown_never_reports_found_and_lists_its_values'),
    ('parameter-input-witness', 'Each refuting input must retain its parameter binding.',
     'shift_verdict.py', "dict(bindings=r['bindings'], witness=w) for r in failures",
     'dict(bindings={}, witness=w) for r in failures',
     'test_shift_family.FamilyCheckTests.test_planted_wrong_only_at_k_including_largest_held_out'),
    ('concrete-target-growth', 'A concrete target must be recorded as independent of the parameter.',
     'shift_verdict.py', "target_grows_with_parameters=doc['target']['kind'] == cards.TEMPLATE_KIND,",
     'target_grows_with_parameters=True,',
     'test_shift_family_candidates.CandidateTests.test_quality_records_growth_nodes_verdicts_work_and_no_proposer_field'),
)


def sha(raw): return hashlib.sha256(raw).hexdigest()


def run(test, out, label, timeout):
    start=time.monotonic()
    command=[sys.executable,'-B','-m','unittest','-v',test]
    try:
        done=subprocess.run(command,cwd=ZAL,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,timeout=timeout)
        raw=done.stdout; code=done.returncode
    except subprocess.TimeoutExpired as error:
        raw=error.stdout or b''; code=None
    (out/(label+'.log')).write_bytes(raw)
    return {'command':command,'exit_code':code,'elapsed_seconds':round(time.monotonic()-start,6),
            'assertion_failure':code == 1 and b'AssertionError' in raw and b'FAILED (failures=' in raw and b'errors=' not in raw}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out',required=True,type=Path)
    parser.add_argument('--timeout-seconds',required=True,type=float)
    args=parser.parse_args()
    if args.timeout_seconds<=0: parser.error('positive timeout required')
    args.out.mkdir(parents=True,exist_ok=False)
    # Register the obligation of EVERY defect before any production mutation.
    plan=[dict(id=n,obligation=o,file=f,test=t) for n,o,f,_,_,t in CONTROLS]
    (args.out/'plan.json').write_text(json.dumps(plan,indent=2)+'\n')
    records=[]
    for label, obligation, file, old, new, test in CONTROLS:
        path=ZAL/file; original=path.read_bytes()
        if original.count(old.encode()) != 1: raise RuntimeError('mutation anchor must be unique: '+label)
        normal=run(test,args.out,label+'-normal',args.timeout_seconds)
        if normal['exit_code'] != 0: raise RuntimeError('normal test did not pass: '+label)
        try:
            path.write_bytes(original.replace(old.encode(),new.encode()))
            mutated=run(test,args.out,label+'-mutated',args.timeout_seconds)
        finally:
            path.write_bytes(original)
        restored=run(test,args.out,label+'-restored',args.timeout_seconds)
        identical=path.read_bytes()==original
        record={'id':label,'obligation':obligation,'source_sha256':sha(original),
                'restored_sha256':sha(path.read_bytes()),'byte_identical_restoration':identical,
                'normal':normal,'mutated':mutated,'restored':restored}
        records.append(record)
        (args.out/'results.json').write_text(json.dumps(records,indent=2)+'\n')
        if not (mutated['assertion_failure'] and restored['exit_code']==0 and identical):
            raise RuntimeError('defect not assertion-detected or restoration failed: '+label)
    print(json.dumps({'status':'all named defects assertion-detected; every source restored byte for byte','results':records},indent=2))
    return 0


if __name__=='__main__': sys.exit(main())
