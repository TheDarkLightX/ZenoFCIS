#!/usr/bin/env python3
"""Qualify the effectful ZAL app and production emitter controls, offline.

Run under the host heavy lock with an owned CARGO_TARGET_DIR. All logs and
generated consumers stay in --out. Evidence is finite and socket-free.
"""
import argparse
import hashlib
import json
import os
import signal
from pathlib import Path
import shutil
import subprocess
import sys

from cargo_source_scope import source_environment
ROOT=Path(__file__).resolve().parents[1]

def main():
    def interrupted(number, _frame):
        raise SystemExit(128 + number)
    # The outer time budget must unwind active production mutations.
    signal.signal(signal.SIGTERM, interrupted)
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cli',type=Path,required=True);parser.add_argument('--out',type=Path,required=True)
    parser.add_argument('--timeout',type=int,default=3000,help='Caller wall budget per command; exhaustion fails')
    args=parser.parse_args();out=args.out.resolve();out.mkdir(parents=True,exist_ok=False)
    scratch=out/'scratch';scratch.mkdir()
    env=dict(os.environ,TMPDIR=str(scratch),INGRESS_TEST_MEMORY='1',CARGO_NET_OFFLINE='true')
    report={'status':'incomplete','checks':[],'controls':[]}
    def run(label,command,environment=env,expected=0,marker=None):
        command=list(map(str,command));p=subprocess.run(command,cwd=ROOT,env=environment,capture_output=True,text=True,timeout=args.timeout)
        log=p.stdout+p.stderr;(out/(label+'.log')).write_text(log)
        report['checks'].append({'label':label,'command':command,'exit':p.returncode,'expected':expected,'marker':marker})
        (out/'checks.json').write_text(json.dumps(report,indent=2)+'\n');print(label,p.returncode,flush=True)
        if p.returncode!=expected or (marker and marker not in log):raise RuntimeError(label+': inspect log')
    example=ROOT/'examples/zal-apps/refund'
    def lower(label):
        contract=out/(label+'-contract')
        run(label+'-lower',['python3','-B',ROOT/'integrations/zal/app_effects.py','--source',example/'model.zal','--binding',example/'binding.json','--out',contract])
        return contract
    def scaffold(label,contract,full=False):
        app=out/(label+'-app')
        run(label+'-generate',[args.cli.resolve(),'new',app,'--contract',contract,'--source',ROOT,*(['--app','--scratch',scratch] if full else [])])
        for name in ['zal_correspondence.rs','zal-authority-examples.txt']:
            shutil.copyfile(app/'provenance/zal/tests'/name,app/'tests'/name)
        return app
    def test(app,target,filter=None,features=True):
        return ['cargo','+1.97.1','test','--locked','--offline','--manifest-path',app/'Cargo.toml','-j','4',*(['--all-features'] if features else ['--no-default-features']),'--test',target,*([filter] if filter else []),'--','--nocapture']
    contract=lower('baseline');app=scaffold('baseline',contract,True);environment=source_environment(app,env)
    run('correspondence',test(app,'zal_correspondence',features=False),environment,marker='ZAL whole-domain tuples checked: 144')
    for name in ['app_factory_journey','effect_delivery_fail_unknown_restart_and_deduplication','committed_reply_marks_pending_delivery']:
        run(name,test(app,'app_journey',name),environment,marker='1 passed')
    run('confirmation',['node',ROOT/'site/tests/zenoui-effects.test.mjs'])
    for name in ['zenoui-contract','zenoui-durable-dispatch','zenoui-workflow-view','zenoui-idioms-review','zenoui-masked-replies','zenoui-layout-search']:
        run(name,['node',ROOT/'site/tests'/(name+'.test.mjs')])
    path=ROOT/'integrations/zal/app_effects.py';original=path.read_text()
    controls=[
        ('drop-send',"enumerate(sends.get(case['rule'],()))","enumerate(sends.get(case['rule'],())[:-1])",'ZAL delivery destination differs'),
        ('reorder-sends',"enumerate(sends.get(case['rule'],()))","enumerate(reversed(sends.get(case['rule'],())))",'ZAL delivery destination differs'),
        ('destination',"'destination':channels[channel]['destination'],\n            'payload'","'destination':'another-desk',\n            'payload'",'ZAL delivery destination differs'),
        ('wrong-key',"'idempotency_ordinal':key}","'idempotency_ordinal':key+1}",'ZAL decision differs'),
        ('poststate-payload',"term(t,('pre','pre')) for f,t in terms.items()", "('command.101.164' if t.op=='var' else term(t,('pre','pre'))) for f,t in terms.items()",'ZAL decision differs'),
    ]
    for name,before,after,marker in controls:
        if original.count(before)!=1:raise RuntimeError('mutation anchor '+name)
        try:
            path.write_text(original.replace(before,after))
            changed=lower(name);consumer=scaffold(name,changed);environment=source_environment(consumer,env)
            command=test(consumer,'zal_correspondence',features=False)
            run(name+'-compile',command[:command.index('--')]+['--no-run'],environment)
            run(name+'-control',command,environment,101,marker)
            report['controls'].append({'name':name,'detected':True,'production_path':str(path.relative_to(ROOT))})
        finally:path.write_text(original)
    for name,relative,before,after,marker in [
        ('hidden-confirmation','site/public/zenoui/app-state.js','if(!quote&&s.review?.command===id&&!same(s.reviewReply,event.reply))','if(false&&s.review?.command===id&&!same(s.reviewReply,event.reply))','changed delivery retained confirmation'),
        ('fresh-preview','site/public/zenoui/durable.js','if((data.preview&&canonical(data.preview)!==canonical(reply))||(!data.preview&&reply.outbox?.length))', 'if(false)','changed server delivery was dispatched'),
    ]:
        source=ROOT/relative;normal=source.read_text()
        if normal.count(before)!=1:raise RuntimeError('mutation anchor '+name)
        try:
            source.write_text(normal.replace(before,after))
            run(name,['node',ROOT/'site/tests/zenoui-effects.test.mjs'],expected=1,marker=marker)
        finally:source.write_text(normal)
        run(name+'-restored',['node',ROOT/'site/tests/zenoui-effects.test.mjs'])
        report['controls'].append({'name':name,'detected':True,'production_path':relative})
    plan=contract/'zal-effect-plan.json';normal=plan.read_bytes()
    try:
        plan.write_bytes(normal+b' ')
        run('changed-plan',[args.cli.resolve(),'new',out/'refused-plan','--contract',contract,'--source',ROOT],expected=1,marker='app provenance hash mismatch: zal-effect-plan.json')
    finally:plan.write_bytes(normal)
    restored=lower('restored')
    for path in contract.rglob('*'):
        if path.is_file() and path.read_bytes()!=(restored/path.relative_to(contract)).read_bytes():raise RuntimeError('restored output differs')
    run('restored-correspondence',test(app,'zal_correspondence',features=False),source_environment(app,env),marker='144')
    report.update(status='passed',source_sha256=hashlib.sha256(original.encode()).hexdigest())
    (out/'checks.json').write_text(json.dumps(report,indent=2)+'\n')

if __name__=='__main__':main()
