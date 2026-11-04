#!/usr/bin/env python3
"""Qualify revision-bound collection pages. Run under the shared heavy lock.

Mutations touch compiled storage and generated HTTP source, then restore exact
bytes. A compilation failure is never a detected behavioral control.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
from cargo_source_scope import source_environment

ROOT = Path(__file__).resolve().parents[1]

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cli', type=Path, required=True)
    parser.add_argument('--out', type=Path, required=True)
    parser.add_argument('--timeout', type=int, default=3000, help='Caller wall-clock budget per command; exhaustion fails')
    args = parser.parse_args()
    out = args.out.resolve(); out.mkdir(parents=True, exist_ok=False)
    env = dict(os.environ, INGRESS_TEST_MEMORY='1', CARGO_NET_OFFLINE='true')
    cargo = ['cargo','+1.97.1']
    report = {'status':'incomplete','checks':[], 'controls':[]}
    def run(label, command, environment=env, expected=0, marker=None):
        command = list(map(str,command))
        result = subprocess.run(command,cwd=ROOT,env=environment,capture_output=True,text=True,timeout=args.timeout)
        log = result.stdout + result.stderr
        (out/(label+'.log')).write_text(log)
        report['checks'].append({'label':label,'command':command,'exit':result.returncode,'expected':expected,'marker':marker})
        (out/'checks.json').write_text(json.dumps(report,indent=2)+'\n')
        print(label,result.returncode,flush=True)
        if result.returncode != expected or (marker and marker not in log):
            raise RuntimeError(f'{label}: inspect log; not a passing control')
    app = out/'app'
    run('generate',[args.cli.resolve(),'new',app,'--app','--contract',ROOT/'examples/collections/library','--source',ROOT])
    appenv = source_environment(app,env)
    test = cargo+['test','--locked','--offline','--manifest-path',app/'Cargo.toml','-j','4','--test','collection_journey']
    run('journey',test+['collection_','--','--nocapture'],appenv,marker='test result: ok')
    page_test = test+['collection_pages_http_restart_and_selected_key','--','--exact','--nocapture']
    store = ROOT/'crates/zeno-fcis-shell-sqlite/src/collections/pages.rs'
    storage_test = cargo+['test','--locked','--offline','-p','zeno-fcis-shell-sqlite','-j','4','--test','collection_pages']
    controls = [
        ('repeat-key',store,'key>?2','key>=?2',storage_test,env,'page omitted or repeated original key'),
        ('stale-revision',store,'if revision != expected {','if false && revision != expected {',storage_test,env,'stale deletion cursor accepted'),
        ('row-substitution',app/'src/app.rs','"key":hex(key)','"key":hex(&[0;32])',page_test,appenv,'page original key changed'),
    ]
    for name,path,before,after,command,environment,marker in controls:
        original = path.read_bytes(); text = original.decode()
        if text.count(before) != 1: raise RuntimeError('mutation anchor: '+name)
        try:
            path.write_text(text.replace(before,after))
            run(name+'-compile',command[:command.index('--')] + ['--no-run'] if '--' in command else command+['--no-run'],environment)
            run(name,command,environment,101,marker)
        finally:
            path.write_bytes(original)
        run(name+'-restored',command,environment,marker='test result: ok')
        report['controls'].append({'name':name,'source':str(path),'restored_sha256':hashlib.sha256(original).hexdigest(),'detected':True})
    report['status']='passed'
    (out/'checks.json').write_text(json.dumps(report,indent=2)+'\n')

if __name__ == '__main__': main()
