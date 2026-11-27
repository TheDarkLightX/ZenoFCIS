#!/usr/bin/env python3
"""Generate shell wiring from a closed, source-bound handler catalog.

This selects existing checked implementations. It never infers I/O semantics
from law prose. Qualification records are local evidence, not authorization.
"""
from __future__ import annotations
import argparse
import hashlib
import json
import re
from pathlib import Path
import sys
from check_shell_backend import source_closure, test_closure, digest
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'integrations/zal'))
import effects
from finite_resources import parser_policy
CATALOG=ROOT/'test-data/shell-factory/sqlite.json'
AUTHORING=['effects.py','adt.py','behavior.py','constructs.py','finite_resources.py']
REQUIRED={'common-model','production-boundaries','publication-binding','store-identity','ingress-recovery','ingress-durable','independent-protocol','generated-journey','ingress-dependencies','foreign-publication-restored','missing-pending-restored','exclusive-reopen-restored','exclusive-external-refusal'}

def need(condition,message):
    if not condition:raise ValueError('ShellFactory: '+message)

def dump(value):return json.dumps(value,sort_keys=True,indent=2)+'\n'
def pairs(items):
    out={}
    for key,value in items:
        need(key not in out,'duplicate field '+key);out[key]=value
    return out

def read_json(path):return json.loads(path.read_text(encoding='utf-8'),object_pairs_hook=pairs)

def seal(record):
    """Verify the backend run's recorded Rust and test sources, then bind the current selector inputs."""
    proof=read_json(record)
    need(proof.get('format')=='zeno-fcis/backend-qualification/1' and proof.get('status')=='passed','incomplete qualification')
    need(proof['sources']==source_closure() and proof['test_sources']==test_closure(),'qualification source changed')
    checked={row['name']:row for row in proof['checks']}
    need(REQUIRED<=set(checked),'missing conformance checks')
    for name in REQUIRED:
        row=checked[name];need(row['exit']==row['expected']==0,'failed conformance '+name)
        need(digest(record.parent/(name+'.log'))==row['log_sha256'],'changed conformance log '+name)
    need({row['name'] for row in proof['controls'] if row.get('detected')}=={'foreign-publication','missing-pending','exclusive-reopen'},'missing production controls')
    model=effects.parse((ROOT/'integrations/zal/examples/shell_effects.zal').read_text())
    need(effects.identity(model)==proof['registry'],'ZAL and native registry differ')
    law_checks={str(law.id):['common-model','production-boundaries'] if law.id<=7 else ['independent-protocol'] for law in model.laws}
    law_checks['7'] += ['exclusive-external-refusal','exclusive-reopen-restored']
    catalog={'format':'zeno-fcis/qualified-handlers/1','terminal':'sqlite','registry':proof['registry'],'implementation':proof['implementation'],
        'signature':model.data(),'sources':proof['sources'],'layers':[],
        'configuration':{'open':'exclusive','transport':'host','time':'host'},
        'law_checks':law_checks,'checks':{name:{k:checked[name][k] for k in ['exit','log_sha256']} for name in sorted(REQUIRED)},
        'test_sources':proof['test_sources'],
        'authoring_sources':{str(Path('integrations/zal')/name):digest(ROOT/'integrations/zal'/name) for name in AUTHORING},
        'premises':['finite checks, not universal proof','SQLite exclusive writers respect advisory locking','host transport is separately reviewed; reports do not prove receipt', 'host time must be monotonic per epoch and jitter must stay below its bound','receiver deduplicates original delivery IDs','no PostgreSQL qualification','no publication authority']}
    CATALOG.parent.mkdir(parents=True,exist_ok=True);CATALOG.write_text(dump(catalog))

def select(description):
    description=Path(description).resolve();choice=read_json(description);catalog=read_json(CATALOG)
    need(catalog.get('format')=='zeno-fcis/qualified-handlers/1','unknown catalog format')
    need(all(isinstance(catalog.get(k),str) and re.fullmatch('[0-9a-f]{64}',catalog[k]) for k in ['registry','implementation']),'invalid implementation binding')
    need(set(choice)=={'format','terminal','layers','configuration','effects'},'description fields differ')
    need(choice['format']=='zal/shell/1' and choice['terminal']==catalog['terminal']=='sqlite','unknown terminal')
    need(choice['layers']==catalog['layers']==[],'no qualified optional layer selection')
    need(choice['configuration']==catalog['configuration'],'unsupported explicit configuration')
    need(isinstance(choice['effects'],str),'effects path must be relative text')
    relative=Path(choice['effects']);need(not relative.is_absolute() and '..' not in relative.parts,'effects path leaves description')
    need(set(catalog['authoring_sources'])=={str(Path('integrations/zal')/name) for name in AUTHORING},'missing authoring source binding')
    for path,sha in catalog['authoring_sources'].items():need(digest(ROOT/path)==sha,'qualified effect parser source changed')
    source_limit = parser_policy(None).source_bytes
    with (description.parent / relative).open('rb') as stream:
        source = stream.read(source_limit + 1)
    need(len(source) <= source_limit, 'effect source exceeds zal/effects/1 byte budget')
    model=effects.parse(source.decode('ascii'));record=effects.lower(model)
    need(model.data()==catalog['signature'] and hashlib.sha256(record).hexdigest()==catalog['registry'],'ports, capabilities, footprints, frames or laws are not qualified')
    need(catalog['sources']==source_closure(),'qualified implementation source changed')
    need(REQUIRED<=set(catalog['checks']) and all(catalog['checks'][n]['exit']==0 for n in REQUIRED),'missing conformance evidence')
    need(set(catalog['law_checks'])=={str(l.id) for l in model.laws} and all(rows and set(rows)<=REQUIRED for rows in catalog['law_checks'].values()),'law lacks executable checks')
    need(catalog['test_sources']==test_closure(),'qualified test source changed')
    return {'format':'zeno-fcis/generated-shell/1','authority':'none','selection':choice,'catalog_sha256':digest(CATALOG),
        'description_sha256':digest(description),'effects_sha256':hashlib.sha256(source).hexdigest(),
        'registry':catalog['registry'],'implementation':catalog['implementation'],'law_checks':catalog['law_checks'],
        'checks':catalog['checks'],'premises':catalog['premises']}

def rust(binding):
    array=lambda value:', '.join(str(b) for b in bytes.fromhex(value))
    return '''//! Generated from a qualified ZAL shell selection. No publication authority.
use std::path::Path;
use zeno_fcis_codec::Hash32;
use zeno_fcis_shell::effects::{handler::{self,Terminal},registry::{self,REGISTRY,Port}};
use zeno_fcis_shell_sqlite::{effects::production::{Production,Transport,Time,implementation_source},v2::{Lineage,Error}};
/// Open the selected terminal after checking compiled source and exact ports.
pub fn open<'a,'p,T:Transport,C:Time>(path:impl AsRef<Path>,lineage:&'a Lineage<'a,'p>,handle:u32,transport:T,time:Option<C>)->Result<Production<'a,'p,T,C>,Error>{
    if implementation_source()!=Hash32::new([@IMPL@]) || registry::identity(&REGISTRY)!=Hash32::new([@REG@]) { return Err(Error::Identity); }
    if time.is_none() { return Err(Error::Range); }
    let terminal=Production::open_exclusive(path,lineage,handle,transport,time)?;
    handler::bind(terminal.ports(),&Port::ALL).map_err(|_|Error::Identity)?;
    Ok(terminal)
}
'''.replace('@IMPL@',array(binding['implementation'])).replace('@REG@',array(binding['registry']))

def emit(description,out):
    binding=select(description);out=Path(out)
    text=rust(binding);binding['wiring_sha256']=hashlib.sha256(text.encode()).hexdigest()
    (out/'src').mkdir(parents=True,exist_ok=True)
    need(not (out/'src/generated_shell.rs').exists() and not (out/'shell-manifest.json').exists(),'output already contains a shell')
    (out/'src/generated_shell.rs').write_text(text);(out/'shell-manifest.json').write_text(dump(binding))
    return binding

def main():
    p=argparse.ArgumentParser(description=__doc__);sub=p.add_subparsers(dest='operation',required=True)
    q=sub.add_parser('qualify');q.add_argument('--record',type=Path,required=True)
    q=sub.add_parser('generate');q.add_argument('--description',type=Path,required=True);q.add_argument('--out',type=Path,required=True)
    q=sub.add_parser('check');q.add_argument('--description',type=Path,required=True)
    a=p.parse_args()
    if a.operation=='qualify':seal(a.record.resolve())
    elif a.operation=='generate':emit(a.description,a.out)
    else:print(dump(select(a.description)),end='')
if __name__=='__main__':main()
