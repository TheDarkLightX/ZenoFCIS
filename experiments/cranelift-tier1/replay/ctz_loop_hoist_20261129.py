import ctypes as C, hashlib, json, os, pathlib as P, random, statistics as S, subprocess as SP, time, platform
p=P.Path(__file__).resolve().parent
# Four independent loaded words per iteration; either tied or separate scan destination.
# Sequential accumulation is common to all variants, and may mask differences.
asm=['.intel_syntax noprefix','.text']; names=[]
for w in (8,16):
 for layout in ('tied','separate'):
  for method in ('baseline','hoist','or','bts'):
   name=f'ctz{w}_{layout}_{method}'; names.append((w,layout,method,name))
   asm += [f'.global {name}',f'.type {name}, @function','.p2align 6',f'{name}:','  xor r10d,r10d','  xor r9d,r9d',*(['  mov r11d, '+str(w)] if method=='hoist' else []),f'.L{name}:']
   for i in range(4):
    src='eax';dst='eax' if layout=='tied' else 'r8d'
    asm += [f'  mov {src}, DWORD PTR [rdi+r9*4+{i*4}]']
    if method in ('baseline','hoist'):asm += [f'  movzx eax, {"al" if w==8 else "ax"}',f'  or eax, {1<<w}',*([f'  mov r11d, {w}'] if method=='baseline' else []),f'  bsf {dst}, eax',f'  cmovz {dst}, r11d']
    elif method=='or':asm += [f'  or eax, {1<<w}',f'  bsf {dst}, eax']
    else:asm += [f'  bts eax, {w}',f'  bsf {dst}, eax']
    asm += [f'  add r10d, {dst}']
   asm += ['  add r9,4','  cmp r9,rsi',f'  jb .L{name}','  mov eax,r10d','  ret',f'.size {name}, .-{name}']
asm += ['.section .note.GNU-stack,"",@progbits'];(p/'loops.s').write_text('\n'.join(asm)+'\n')
SP.run(['gcc','-shared','-o',str(p/'loops.so'),str(p/'loops.s')],check=True)
(p/'disassembly.txt').write_text(SP.check_output(['objdump','-d','-Mintel',str(p/'loops.so')],text=True));sizes={l.split()[0]:int(l.split()[3],16) for l in SP.check_output(['nm','-S','--defined-only','--format=posix',str(p/'loops.so')],text=True).splitlines() if len(l.split())==4}
lib=C.CDLL(str(p/'loops.so'));f={};checks=0
for w,l,m,n in names:
 t=getattr(lib,n);t.argtypes=[C.POINTER(C.c_uint32),C.c_size_t];t.restype=C.c_uint32;f[w,l,m]=t
r=random.Random(20261129); N=1<<19
# Keep raw high bits arbitrary. Zero density refers to low logical bits.
inputs={};expected={}
for w in (8,16):
 mask=(1<<w)-1
 for d in (0,50,100):
  xs=[(r.getrandbits(32)&~mask)|(0 if r.randrange(100)<d else r.randrange(1,mask+1)) for _ in range(N)]
  inputs[w,d]=(C.c_uint32*N)(*xs);expected[w,d]=sum((v&-v).bit_length()-1 if v else w for v in (x&mask for x in xs))&0xffffffff
 for l in ('tied','separate'):
  for m in ('baseline','hoist','or','bts'):
   for d in (0,50,100):
    assert f[w,l,m](inputs[w,d],N)==expected[w,d];checks+=N
cpu=min(os.sched_getaffinity(0));os.sched_setaffinity(0,{cpu});rows=[]
for run in range(2):
 contexts=[(w,l,d) for w in (8,16) for l in ('tied','separate') for d in (0,50,100)]
 r.shuffle(contexts)
 for w,l,d in contexts:
  a=inputs[w,d];ms=['baseline','hoist','or','bts']; order=list(ms)
  for m in ms:f[w,l,m](a,N)
  for block in range(36):
   r.shuffle(order);times={}
   for m in order:
    t=time.perf_counter_ns();y=f[w,l,m](a,N);dt=time.perf_counter_ns()-t;assert y==expected[w,d];times[m]=dt
   rows.append(dict(run=run,width=w,layout=l,zero_density=d,block=block,order=list(order),ns=times))
summary=[]
for run in range(2):
 for w in (8,16):
  for l in ('tied','separate'):
   for d in (0,50,100):
    cell=[x for x in rows if (x['run'],x['width'],x['layout'],x['zero_density'])==(run,w,l,d)]
    for m in ('or','bts'):
     v=[x['ns'][m]/x['ns']['hoist']-1 for x in cell];b=[S.median(r.choices(v,k=len(v))) for _ in range(2000)];b.sort();summary.append(dict(run=run,width=w,layout=l,zero_density=d,method=m,median_pct=100*S.median(v),ci_pct=[100*b[50],100*b[1949]]))
receipt=dict(cpu=open('/proc/cpuinfo').read().split('model name')[1].split('\n')[0].split(':')[1].strip(),cpu_affinity=cpu,platform=platform.platform(),gcc=SP.check_output(['gcc','--version'],text=True).splitlines()[0],operations_per_timed_call=N,checks=checks,sizes={n:sizes[n] for w,l,m,n in names},rows=rows,summary=summary,asm_sha256=hashlib.sha256((p/'loops.s').read_bytes()).hexdigest())
(p/'receipt.json').write_text(json.dumps(receipt,indent=2));print(json.dumps({k:v for k,v in receipt.items() if k!='rows'},indent=2))
