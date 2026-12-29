"""Standalone legacy/REX register allocation qualification; not compiler refinement.

2026-12-27 local run: AMD EPYC 9V74, GCC 14.2.0, GNU as 2.44.
225 register pairs, 58,982,400 checks, zero mismatches, mutant rejected.
Isolated body bytes histogram: 8:7, 9:50, 10:48, 11:120.
Generated assembly SHA256 6264ee366388184dd51e5ebed8fbe1f4c82e5b6d270dfa62f5a71ddca89e7274.
Re-run to recover complete per-assignment byte catalog and receipt.
No APX extended registers, memory, live flags, compiler refinement, or new synthesis.
"""
import hashlib, json, pathlib, platform, subprocess as sp, tempfile
REGS=['ax','cx','dx','bx','bp','si','di','8','9','10','11','12','13','14','15']
def r32(r): return 'e'+r if r[0].isalpha() else 'r'+r+'d'
def r64(r): return 'r'+r
def run(*args): return sp.check_output(args,text=True)
with tempfile.TemporaryDirectory() as tmp:
 p=pathlib.Path(tmp); a=['.intel_syntax noprefix','.text']; decl=[]; names=[]
 for src in REGS:
  for dst in REGS:
   n='ctz_'+src+'_'+dst; names.append(n);decl.append(f'extern uint64_t {n}(uint64_t);')
   saved=sorted(set([src,dst])&{'bx','bp','12','13','14','15'})
   a += [f'.globl {n}',f'.type {n},@function',f'{n}:']+[f'push {r64(r)}' for r in saved]
   if src!='di': a += [f'mov {r64(src)}, rdi']
   if src!=dst: a += [f'mov {r64(dst)}, -1']
   a += [f'{n}_begin:',f'or {r32(src)}, 65536',f'bsf {r32(dst)}, {r32(src)}',f'{n}_end:']
   if dst!='ax': a += [f'mov rax, {r64(dst)}']
   a += [f'pop {r64(r)}' for r in reversed(saved)]+['ret',f'.size {n}, .-{n}']
 a += ['.globl mutant','.type mutant,@function','mutant:','or edi, 32768','bsf eax, edi','ret','.section .note.GNU-stack,"",@progbits']
 (p/'matrix.s').write_text('\n'.join(a)+'\n')
 (p/'matrix.c').write_text('''#include <stdint.h>\n#include <stdio.h>\n'''+ '\n'.join(decl)+'''\nextern uint64_t mutant(uint64_t);\nuint64_t (*f[])(uint64_t)={'''+','.join(names)+'''};
int main(void){uint64_t calls=0; uint64_t high[]={0,0xffffffffffff0000ULL,0xaaaaaaaaaaaa0000ULL,0x5555555555550000ULL};
uint64_t oracle[65536]; for(unsigned x=0;x<65536;x++){unsigned i=0;while(i<16 && !(x&(1u<<i)))i++;oracle[x]=i;}
if(mutant(0)==oracle[0])return 2;
for(unsigned j=0;j<sizeof(f)/sizeof(f[0]);j++)for(unsigned h=0;h<4;h++)for(unsigned x=0;x<65536;x++){uint64_t v=high[h]|x;uint64_t y=f[j](v);if(y!=oracle[x]){fprintf(stderr,"mismatch %u %llx %llu\\n",j,(unsigned long long)v,(unsigned long long)y);return 1;}calls++;}
printf("%llu\\n",(unsigned long long)calls);return 0;}\n''')
 run('gcc','-c',str(p/'matrix.s'),'-o',str(p/'matrix.o'))
 run('gcc','-O2',str(p/'matrix.c'),str(p/'matrix.o'),'-o',str(p/'test'))
 calls=int(run(str(p/'test')).strip()); assert calls==225*4*65536
 symbols={l.split()[0]:int(l.split()[2],16) for l in run('nm','--format=posix',str(p/'matrix.o')).splitlines() if len(l.split())>=3}
 # section is contiguous from zero; extract exact .text bytes, not wrapper costs
 run('objcopy','-O','binary','--only-section=.text',str(p/'matrix.o'),str(p/'text.bin')); b=(p/'text.bin').read_bytes()
 rows=[]
 for n in names:
  lo,hi=symbols[n+'_begin'],symbols[n+'_end']; code=b[lo:hi]; rows.append({'assignment':n,'bytes':len(code),'hex':code.hex()})
 assert len({r['hex'] for r in rows})==225
 print(json.dumps({'source_pin':'63c1a5b674c9e2264a3e56f4a10a7a39a20aedf2','upstream_pin':'2984ebe33cde25d67ea118063785fd101690c13b','cpu':next(l.split(':',1)[1].strip() for l in open('/proc/cpuinfo') if l.startswith('model name')),'platform':platform.platform(),'gcc':run('gcc','--version').splitlines()[0],'assembler':run('as','--version').splitlines()[0],'register_pairs':len(rows),'calls':calls,'mismatches':0,'mutant_rejected':True,'cost_histogram':{str(n):sum(r['bytes']==n for r in rows) for n in sorted({r['bytes'] for r in rows})},'asm_sha256':hashlib.sha256((p/'matrix.s').read_bytes()).hexdigest(),'scope':'all 225 ordered pairs of legacy/REX GPRs excluding RSP; full low16 exhaustive at four upper48 patterns, destination initialized to all ones when distinct; flags dead, source scratch, no APX r16-r31, no memory or compiler refinement; byte costs are isolated two-instruction bodies only; wrappers excluded','rows':rows},indent=2))
