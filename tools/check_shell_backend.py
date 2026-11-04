#!/usr/bin/env python3
"""Qualify the common backend observations and SQLite terminal, offline.

Run under the host heavy lock. The record retains exact production dependency
sources and test commands; it is local qualification evidence, not attestation.
"""
import argparse
import hashlib
import json
import os
import signal
from pathlib import Path
import subprocess
import tomllib
from cargo_source_scope import source_environment
from app_factory import external
ROOT=Path(__file__).resolve().parents[1]

def digest(path):return hashlib.sha256(path.read_bytes()).hexdigest()

def source_closure():
    """Normal path dependencies of the actual ingress and SQLite terminal."""
    pending=[ROOT/'crates/zeno-fcis-ingress',ROOT/'crates/zeno-fcis-shell-sqlite'];seen=set();files={ROOT/'Cargo.lock',ROOT/'Cargo.toml'}
    while pending:
        crate=pending.pop().resolve()
        if crate in seen:continue
        seen.add(crate);manifest=crate/'Cargo.toml';files.add(manifest)
        files.update((crate/'src').rglob('*.rs'))
        if (crate/'build.rs').is_file():files.add(crate/'build.rs')
        files.update(p for p in (crate/'source-snapshots').rglob('*') if p.is_file())
        document=tomllib.loads(manifest.read_text())
        groups=[document.get('dependencies',{}),document.get('build-dependencies',{})]
        groups += [target.get('dependencies',{}) for target in document.get('target',{}).values()]
        for group in groups:
            for dep in group.values():
                if isinstance(dep,dict) and 'path' in dep:pending.append(crate/dep['path'])
    return {str(p.relative_to(ROOT)):digest(p) for p in sorted(files)}

def test_closure():
    files={ROOT/'tools/check_shell_backend.py'}
    for name in ['zeno-fcis-shell-sqlite','zeno-fcis-ingress','zeno-fcis-shell']:
        files.update(p for p in (ROOT/'crates'/name/'tests').rglob('*') if p.is_file())
    # The conformance fixture uses this actual native contract.
    files.add(ROOT/'crates/zeno-fcis-cli/templates/durable-counter/src/v2_contract.rs')
    return {str(p.relative_to(ROOT)):digest(p) for p in sorted(files)}

def main():
    def interrupted(number, _frame):
        raise SystemExit(128 + number)
    # The outer time budget must unwind active production mutations.
    signal.signal(signal.SIGTERM, interrupted)
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--out',type=Path,required=True);p.add_argument('--app',type=Path,required=True)
    p.add_argument('--timeout',type=int,default=3000,help='Caller wall budget per command; exhaustion fails')
    args=p.parse_args();out=args.out.resolve();out.mkdir(parents=True,exist_ok=False)
    env=dict(os.environ,INGRESS_TEST_MEMORY='1',CARGO_NET_OFFLINE='true');report={'format':'zeno-fcis/backend-qualification/1','status':'incomplete','checks':[],'controls':[]}
    def run(name,command,environment=env,expected=0,marker=None):
        command=list(map(str,command));r=subprocess.run(command,cwd=ROOT,env=environment,capture_output=True,text=True,timeout=args.timeout)
        log=r.stdout+r.stderr;path=out/(name+'.log');path.write_text(log)
        report['checks'].append({'name':name,'command':command,'exit':r.returncode,'expected':expected,'marker':marker,'log_sha256':digest(path)})
        (out/'qualification.json').write_text(json.dumps(report,indent=2)+'\n');print(name,r.returncode,flush=True)
        if r.returncode!=expected or (marker and marker not in log):raise RuntimeError(name+': inspect log')
        return log
    original_sources=source_closure();original_tests=test_closure()
    command=['cargo','+1.97.1','test','--locked','--offline','-j','4','-p','zeno-fcis-shell-sqlite','--features','crash-injection']
    model=command+['--test','backend_conformance','--','--nocapture']
    log=run('common-model',model,marker='1 passed')
    for label in ['implementation','registry']:
        report[label]=log.split('backend '+label+' ')[1].splitlines()[0].strip()
    run('authority-no-std',['cargo','+1.97.1','check','--locked','--offline','-j','4','-p','zeno-fcis-authority','--no-default-features'])
    boundaries=run('production-boundaries',command+['--test','effects_production','production_','--','--skip','production_agrees_with_model','--nocapture'],marker='test result: ok')
    for name in ['production_statement_boundaries','production_real_busy','production_keeps_v2_refusals','production_abort_reopen','production_dispatch_rejects_forged_intents_before_transport','production_dispatch_preserves_unknown_retry_reopen_and_acknowledgement']:
        if name+' ... ok' not in boundaries:raise RuntimeError('required production test did not pass: '+name)
    run('publication-binding',command+['--test','effects','publication_binding'],marker='1 passed')
    run('store-identity',command+['--test','effects_production','store_identity_binds_genesis_authority_and_interpreter'],marker='1 passed')
    ingress=['cargo','+1.97.1','test','--locked','--offline','-j','4','-p','zeno-fcis-ingress','--test','journey']
    run('ingress-recovery',ingress+['lost_reply_reopen_original_packet'],marker='1 passed')
    run('ingress-durable',ingress+['durable_journey_and_changed_key'],marker='1 passed')
    run('exclusive-external-refusal',ingress+['exclusive_recovery_does_not_adopt_external_changes'],marker='1 passed')
    run('independent-protocol',['cargo','+1.97.1','test','--locked','--offline','-j','4','-p','zeno-fcis-shell','--lib','effects::','--','--skip','simulation_laws'],marker='effects::tests::port_registry ... ok')
    controls=[('foreign-publication',ROOT/'crates/zeno-fcis-authority/src/shell_backend.rs','if authority.identity() != data.identity.as_slice() {','if false && authority.identity() != data.identity.as_slice() {','foreign publication reached commit'),
        ('missing-pending',ROOT/'crates/zeno-fcis-shell-sqlite/src/effects/production.rs','pending.iter().map(delivery).collect()','pending.iter().skip(1).map(delivery).collect()','backend pending observations differ from model'),
        ('exclusive-reopen',ROOT/'crates/zeno-fcis-shell-sqlite/src/effects/production.rs','if self.exclusive.is_none() {\n            shell.audit()?;', 'if true {\n            shell.audit()?;','backend reopen refused')]
    for name,path,before,after,marker in controls:
        original=path.read_bytes();text=original.decode();assert text.count(before)==1,name
        try:
            path.write_text(text.replace(before,after));run(name+'-compile',model[:model.index('--')]+['--no-run'])
            run(name,model,expected=101,marker=marker)
        finally:path.write_bytes(original)
        run(name+'-restored',model,marker='1 passed');report['controls'].append({'name':name,'detected':True,'source':str(path.relative_to(ROOT))})
    app=args.app.resolve();appenv=source_environment(app,env)
    # Reconcile this generated consumer after the backend dependency extraction.
    admitted=(ROOT/'Cargo.lock').read_text();(app/'Cargo.lock').write_text(admitted)
    run('app-lock',['cargo','+1.97.1','metadata','--offline','--format-version','1','--manifest-path',app/'Cargo.toml'],appenv)
    if not external((app/'Cargo.lock').read_text()).issubset(external(admitted)):raise RuntimeError('app lock escaped admitted set')
    run('generated-journey',['cargo','+1.97.1','test','--locked','--offline','--manifest-path',app/'Cargo.toml','-j','4','--all-features','--test','app_journey','app_factory_journey'],appenv,marker='1 passed')
    tree=run('ingress-dependencies',['cargo','+1.97.1','tree','--locked','--offline','-p','zeno-fcis-ingress','--edges','normal'])
    if 'zeno-fcis-shell-sqlite' in tree or 'rusqlite' in tree:raise RuntimeError('ingress still couples SQLite')
    if source_closure()!=original_sources or test_closure()!=original_tests:raise RuntimeError('qualification sources changed during run')
    report.update(status='passed',sources=original_sources,test_sources=original_tests,premises=['SQLite real engine only','host transport and time remain caller premises','PostgreSQL unavailable offline'])
    (out/'qualification.json').write_text(json.dumps(report,indent=2)+'\n')
if __name__=='__main__':main()
