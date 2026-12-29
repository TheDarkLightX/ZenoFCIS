#!/usr/bin/env python3
"""Independent QF_BV proof of the pinned narrow-CTZ producer contract.
Model only: no proof that arbitrary compiler paths implement this model.
"""
import ctypes as C, hashlib as H, json, pathlib as P, sys
lib=C.CDLL('libz3.so.4')
for name,args,ret in [('Z3_mk_config',[],C.c_void_p),('Z3_mk_context',[C.c_void_p],C.c_void_p),('Z3_del_config',[C.c_void_p],None),('Z3_del_context',[C.c_void_p],None),('Z3_eval_smtlib2_string',[C.c_void_p,C.c_char_p],C.c_char_p),('Z3_get_full_version',[],C.c_char_p)]:
 f=getattr(lib,name);f.argtypes=args;f.restype=ret

def solve(q):
 cfg=lib.Z3_mk_config();ctx=lib.Z3_mk_context(cfg);lib.Z3_del_config(cfg)
 try:return lib.Z3_eval_smtlib2_string(ctx,q.encode()).decode().strip()
 finally:lib.Z3_del_context(ctx)

def bv(x,n):return f'(_ bv{x%(1<<n)} {n})'
def low(v,n):return v if n==64 else f'((_ extract {n-1} 0) {v})'
def ext(v,n,m):return v if n==m else f'((_ zero_extend {m-n}) {v})'
def ctz(v,n):
 # Search first set bit, default n. 32-bit output.
 r=bv(n,32)
 for i in reversed(range(n)):r=f'(ite (= ((_ extract {i} {i}) {v}) #b1) {bv(i,32)} {r})'
 return r

out=P.Path(sys.argv[1]);out.mkdir(exist_ok=True,parents=True)
rows=[]
for n in (8,16):
 for feature in ('bmi1','generic'):
  for mutant in ('none','wrong_stopbit','dirty_producer_upper','dirty_transport'):
   stop=1<<(n-1 if mutant=='wrong_stopbit' else n)
   q=['(set-logic QF_BV)','(set-option :timeout 15000)','(declare-const input (_ BitVec 64))','(declare-const undef_bsf (_ BitVec 64))','(declare-const dirt (_ BitVec 64))']
   def define(name,width,term):
    q.append(f'(define-fun {name} () (_ BitVec {width}) {term})');return name
   x=define('x',n,low('input',n));v=define('stop_input',32,f'(bvor {ext(x,n,32)} {bv(stop,32)})')
   scan=ctz(v,32)
   # 32-bit destination write zeros the high 32; generic BSF on zero is wholly undefined.
   if feature=='generic':
    bsf=define('bsf_result',64,f'(ite (= {v} {bv(0,32)}) undef_bsf {ext(scan,32,64)})')
    scan=f'(ite (= {v} {bv(0,32)}) {bv(n,32)} {low(bsf,32)})'
   producer=define('producer',64,ext(scan,32,64))
   if mutant=='dirty_producer_upper':producer=define('dirty_producer',64,f'(bvor {producer} (bvand dirt {bv(((1<<64)-1)^((1<<n)-1),64)}))')
   # Copy/reload identity is the explicit transport contract, not a proof of regalloc.
   transported=define('transported',64,producer if mutant!='dirty_transport' else f'(bvor {producer} (bvand dirt {bv(((1<<64)-1)^((1<<n)-1),64)}))')
   # Independent oracle via disjoint input classes, not another invocation of ctz().
   bad=[]
   for k in range(n+1):
    mask=(1<<(k+1))-1 if k<n else (1<<n)-1; bits=1<<k if k<n else 0
    cls=f'(= (bvand {x} {bv(mask,n)}) {bv(bits,n)})'
    bad.append(f'(and {cls} (distinct {producer} {bv(k,64)}))')
   obligations={'producer':f'(or (= {v} {bv(0,32)}) (bvugt {producer} {bv(n,64)}) '+ ' '.join(bad)+')', 'consumer64':f'(distinct {transported} {ext(low(transported,n),n,64)})', 'consumer32':f'(distinct {low(transported,32)} {ext(low(transported,n),n,32)})'}
   for obligation,violation in obligations.items():
    query='\n'.join(q+[f'(assert {violation})','(check-sat)'])+'\n';result=solve(query)
    expected='unsat' if mutant=='none' or (mutant=='wrong_stopbit' and obligation!='producer') or (mutant=='dirty_transport' and obligation=='producer') else 'sat'
    assert result==expected,(n,feature,mutant,obligation,result,expected)
    name=f'{n}-{feature}-{mutant}-{obligation}.smt2';(out/name).write_text(query)
    rows.append(dict(width=n,feature=feature,mutant=mutant,obligation=obligation,result=result,sha256=H.sha256(query.encode()).hexdigest(),query=name))
receipt={'upstream':'26f6ca575e955db17e8fe574fad5ac5be5fcb326','lower_isle_blob':'5dc9b8985d75b1951b40db1916238d2331e287fc','inst_isle_blob':'99e810e179372981c63fa48affb650023b5fb467','solver':lib.Z3_get_full_version().decode(),'scope':'QF_BV producer and consumer model; arbitrary input bits, zero extension before stop bit, BSF undefined on zero and CMOVE fallback using ZF, 32-bit write zeroes high bits, TZCNT only with BMI1, unsigned count, no live flags out, full-width identity transport assumed not proved, no arbitrary compiler refinement','rows':rows}
(out/'receipt.json').write_text(json.dumps(receipt,indent=2)+'\n');print('queries',len(rows),'UNSAT',sum(r['result']=='unsat' for r in rows),'SAT',sum(r['result']=='sat' for r in rows),'baseline',sum(r['mutant']=='none' and r['result']=='unsat' for r in rows))
