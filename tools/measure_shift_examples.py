#!/usr/bin/env python3
"""Measure shipped finite-expression bounds and refresh only matching source pins.

QA driver only: production interpreters supply all step counts and verdicts.
The caller supplies one work allowance; no sampled maximum is called exhaustive.
"""
import argparse
import hashlib
import json
import platform
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'integrations/zal'))
import finite_program as P
import problem_card
from finite_evidence import read_json,sha


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--budget-work',type=int,required=True)
    parser.add_argument('--write',action='store_true')
    parser.add_argument('--directory',type=Path,help='only measure this fixture directory')
    parser.add_argument('--out',type=Path,required=True)
    args=parser.parse_args()
    work=P.Work(args.budget_work)
    examples=ROOT/'integrations/zal/examples'
    files=sorted(examples.rglob('*.json'))
    originals={p:sha(p.read_bytes()) for p in files}
    scope=args.directory.absolute() if args.directory is not None else examples/'shifts'
    if not scope.is_dir():parser.error('fixture directory required')
    records=[]
    for path in sorted(scope.rglob('*.json')):
        document=read_json(path)
        if document.get('schema')!='zal/problem-card/1':continue
        admitted=problem_card.admit(document)
        maximum=0;at=None
        for x in admitted.inputs:
            for y in admitted.universe:
                _,used=P.evaluate(admitted.predicate,{'x':json.loads(x),'y':json.loads(y)} if admitted.form=='witness-search' else {'x':json.loads(x)},args.budget_work,work)
                if used>maximum:maximum=used;at={'x':json.loads(x),'y':json.loads(y)} if admitted.form=='witness-search' else {'x':json.loads(x)}
        reason=(f"{document['id']}: measured maximum {maximum} expression/graph visits over all "
                f"{len(admitted.inputs)} instances x {len(admitted.universe)} answers; "
                "2026-11-15, Python on Linux x86_64; tools/measure_shift_examples.py")
        records.append({'path':str(path.relative_to(ROOT)),'maximum':maximum,'maximizer':at,
                        'pairs':len(admitted.inputs)*len(admitted.universe)})
        if args.write:
            document['semantic_bound']={'steps':maximum,'reason':reason}
            path.write_text(json.dumps(document,indent=2)+'\n')
        elif document['semantic_bound']['steps']!=maximum:
            raise ValueError('stale measured bound: '+str(path))
    # Ordinary shift fixture encoders and decoders are identity programs. T3 and
    # review controls deliberately use smaller/faulting bounds and retain them.
    for path in sorted(scope.rglob('*.json')):
        document=read_json(path)
        if document.get('schema')!='zal/shift-card/1' or path.stem in {'T3', 'c2_broken_decoder'}:continue
        try:
            source=problem_card.admit(read_json(path.parent/document['source']['path']))
            target=problem_card.admit(read_json(path.parent/document['target']['path']))
            environments=[{'x':json.loads(x)} for x in source.inputs]
            decodings=[{'x':json.loads(x),'z':json.loads(z)} for x in source.inputs for z in target.universe]
        except (ValueError,OSError):
            # Negative admission controls have no interpretable domains. Their
            # maps are single variable lookups or closed faulting expressions.
            environments=[{'x':0}];decodings=[{'x':0,'z':0}]
        programs=[(document['encoder'],env) for env in environments]
        if 'decoder' in document:programs.extend((document['decoder']['program'],env) for env in decodings)
        maximum=0;faults=[]
        for p,env in programs:
            start=work.used
            try:
                _,used=P.evaluate(P.compile_program(p,set(env)),env,args.budget_work,work)
            except P.Fault as error:
                used=work.used-start;faults.append(str(error))
            maximum=max(maximum,used)
        reason=(f'{path.stem}: measured {maximum} visits to ' + ', '.join(faults) + '; intentional negative control'
                if faults else f'{path.stem}: measured maximum {maximum} visits over source inputs and target answer universe; tools/measure_shift_examples.py, Linux x86_64, 2026-11-15')
        records.append({'path':str(path.relative_to(ROOT)),'maximum':maximum,'faults':faults})
        if args.write:
            document['semantic_bound']={'steps':maximum,'reason':reason}
            path.write_text(json.dumps(document,indent=2)+'\n')
        elif document['semantic_bound']['steps']!=maximum:raise ValueError('stale identity bound: '+str(path))
    if args.write:
        # Bottom-up pin refresh: update only pins matching the original bytes.
        # Intentionally incorrect review pins remain incorrect.
        for _ in files:
            changed=False
            for path in files:
                document=read_json(path)
                def refresh(value):
                    nonlocal changed
                    if type(value) is dict:
                        if type(value.get('path')) is str and 'sha256' in value:
                            target=(path.parent/value['path']).resolve()
                            if target in originals and value['sha256']==originals[target]:
                                actual=sha(target.read_bytes())
                                if actual!=value['sha256']:value['sha256']=actual;changed=True
                        for v in value.values():refresh(v)
                    elif type(value) is list:
                        for v in value:refresh(v)
                before=json.dumps(document,sort_keys=True)
                refresh(document)
                if before!=json.dumps(document,sort_keys=True):path.write_text(json.dumps(document,indent=2)+'\n')
            if not changed:break
    args.out.write_text(json.dumps({'command':sys.argv,'platform':platform.platform(),
                                   'work':work.used,'measurements':records},indent=2)+'\n')
    print(json.dumps({'measured':len(records),'work':work.used}))


if __name__=='__main__':main()
