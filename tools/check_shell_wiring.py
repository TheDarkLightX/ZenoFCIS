#!/usr/bin/env python3
"""Qualify actual emitted shell wiring and planted production controls offline.

Run behind the heavy lock, with an owned target. The closed catalog must already
be bound to a completed backend qualification at these exact source bytes.
"""
import argparse
import hashlib
import json
import os
import signal
from pathlib import Path
import shutil
import subprocess
from cargo_source_scope import source_environment
import shell_factory
ROOT=Path(__file__).resolve().parents[1]

def main():
    def interrupted(number, _frame):
        raise SystemExit(128 + number)
    # The outer time budget must unwind active production mutations.
    signal.signal(signal.SIGTERM, interrupted)
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--cli',type=Path,required=True);p.add_argument('--contract',type=Path,required=True);p.add_argument('--out',type=Path,required=True)
    p.add_argument('--timeout',type=int,default=3000,help='Caller wall budget per command; exhaustion fails')
    a=p.parse_args();out=a.out.resolve();out.mkdir(parents=True,exist_ok=False);scratch=out/'scratch';scratch.mkdir()
    env=dict(os.environ,TMPDIR=str(scratch),INGRESS_TEST_MEMORY='1',CARGO_NET_OFFLINE='true');report={'status':'incomplete','checks':[],'controls':[]}
    def run(name,command,environment=env,expected=0,marker=None):
        command=list(map(str,command));r=subprocess.run(command,cwd=ROOT,env=environment,capture_output=True,text=True,timeout=a.timeout);log=r.stdout+r.stderr
        (out/(name+'.log')).write_text(log);report['checks'].append({'name':name,'command':command,'exit':r.returncode,'expected':expected,'marker':marker})
        (out/'checks.json').write_text(json.dumps(report,indent=2)+'\n');print(name,r.returncode,flush=True)
        if r.returncode!=expected or (marker and marker not in log):raise RuntimeError(name+': inspect log')
    contract=out/'contract';shutil.copytree(a.contract,contract)
    for name in ['shell.json','effects.zal']:shutil.copyfile(ROOT/'examples/shell-factory/sqlite-host'/name,contract/name)
    app=out/'app';run('generate',[a.cli.resolve(),'new',app,'--app','--contract',contract,'--source',ROOT,'--scratch',scratch])
    manifest=json.loads((app/'shell-manifest.json').read_text());assert manifest['wiring_sha256']==hashlib.sha256((app/'src/generated_shell.rs').read_bytes()).hexdigest()
    environment=source_environment(app,env);cargo=['cargo','+1.97.1','test','--locked','--offline','--manifest-path',app/'Cargo.toml','-j','4','--all-features']
    run('generated-journey',cargo+['--test','app_journey','app_factory_journey'],environment,marker='1 passed')
    run('unknown-send-restart',cargo+['--test','app_journey','effect_delivery_fail_unknown_restart_and_deduplication'],environment,marker='1 passed')
    replay=cargo+['--test','shell_journey','--','--nocapture'];run('emitted-transcript',replay,environment,marker='1 passed')
    # Production admission controls: no emitted Rust on any failed selection.
    source=contract/'effects.zal';normal=source.read_text()
    missing='\n'.join(line for line in normal.replace('Acknowledge = 6, ','').splitlines() if not line.startswith(('operation Acknowledge(','footprint Acknowledge:')))+'\n'
    widened=normal.replace('footprint Send: capability Transport, reads {transport}, writes {transport}', 'footprint Send: capability Transport, reads {transport}, writes {durable, transport}')
    for name,changed in [('missing-ack',missing),('widened-footprint',widened)]:
        assert changed!=normal
        try:
            source.write_text(changed);destination=out/name
            run(name,['python3','-B',ROOT/'tools/shell_factory.py','generate','--description',contract/'shell.json','--out',destination],expected=1)
            assert not destination.exists(),'refused selection emitted files'
        finally:source.write_text(normal)
        shell_factory.select(contract/'shell.json');report['controls'].append({'name':name,'detected':True})
    path=ROOT/'crates/zeno-fcis-shell-sqlite/src/effects/production.rs';original=path.read_bytes()
    try:
        path.write_bytes(original+b'\n// planted source change\n')
        run('stale-source',['python3','-B',ROOT/'tools/shell_factory.py','generate','--description',contract/'shell.json','--out',out/'stale-source'],expected=1,marker='qualified implementation source changed')
        assert not (out/'stale-source').exists()
    finally:path.write_bytes(original)
    shell_factory.select(contract/'shell.json');report['controls'].append({'name':'stale-source','detected':True})
    catalog=shell_factory.CATALOG;original=catalog.read_bytes();changed=json.loads(original);del changed['checks']['common-model']
    try:
        catalog.write_text(json.dumps(changed));run('missing-evidence',['python3','-B',ROOT/'tools/shell_factory.py','generate','--description',contract/'shell.json','--out',out/'missing-evidence'],expected=1,marker='missing conformance evidence')
        assert not (out/'missing-evidence').exists()
    finally:catalog.write_bytes(original)
    shell_factory.select(contract/'shell.json');report['controls'].append({'name':'missing-evidence','detected':True})
    selected=contract/'shell.json';original=selected.read_bytes();changed=json.loads(original);changed['terminal']='postgresql'
    try:
        selected.write_text(json.dumps(changed));run('unqualified-terminal',['python3','-B',ROOT/'tools/shell_factory.py','generate','--description',selected,'--out',out/'unqualified-terminal'],expected=1,marker='unknown terminal')
        assert not (out/'unqualified-terminal').exists()
    finally:selected.write_bytes(original)
    source=app/'src/generated_shell.rs';original=source.read_text();before='implementation_source()!=Hash32::new([';assert original.count(before)==1
    # Change the emitted expected terminal identity; the compiled production open must refuse.
    at=original.index(before)+len(before);end=original.index(']',at)
    try:
        source.write_text(original[:at]+'0; 32'+original[end:])
        run('runtime-binding-compile',replay[:replay.index('--')]+['--no-run'],environment)
        run('runtime-binding',replay,environment,101,'qualified generated shell refused')
    finally:source.write_text(original)
    run('runtime-binding-restored',replay,environment,marker='1 passed');report['controls'].append({'name':'runtime-binding','detected':True})
    path=ROOT/'crates/zeno-fcis-shell-sqlite/src/effects/production.rs';normal=path.read_bytes()
    before=b'pending.iter().map(delivery).collect()';assert normal.count(before)==1
    try:
        path.write_bytes(normal.replace(before,b'pending.iter().skip(1).map(delivery).collect()'))
        run('changed-handler-compile',replay[:replay.index('--')]+['--no-run'],environment)
        run('changed-handler',replay,environment,101,'qualified generated shell refused')
    finally:path.write_bytes(normal)
    run('changed-handler-restored',replay,environment,marker='1 passed')
    report['controls'].append({'name':'changed-handler','detected':True,'source':str(path.relative_to(ROOT))})
    collection=out/'collection';shutil.copytree(ROOT/'examples/collections/library',collection)
    shutil.copyfile(contract/'shell.json',collection/'shell.json')
    for label,source in [('collection-directory',collection),('collection-project',collection/'project.zeno')]:
        destination=out/label
        run(label,[a.cli.resolve(),'new',destination,'--app','--contract',source,'--source',ROOT],expected=1,marker='shell selection for collection applications is not qualified')
        assert not destination.exists(),'unsupported collection selection emitted an app'
    report.update(status='passed',catalog_sha256=shell_factory.digest(catalog),wiring_sha256=hashlib.sha256(original.encode()).hexdigest())
    (out/'checks.json').write_text(json.dumps(report,indent=2)+'\n')
if __name__=='__main__':main()
