# CTZ timing qualification, 2026-12-24

Scope: generic x64 unique-use i16 ctz -> i64 extension. This is an independent native replay of existing compiler output, not new synthesis, compiler rebuilding, whole-application benchmarking, or an ISLE refinement proof.

Pins:
- Wasmtime main: 2984ebe33cde25d67ea118063785fd101690c13b
- ZenoFCIS main: d490124fd4bdff63bc2130d4129adfa181eff3f5
- Experimental pre-run head: d0373123fe48140c87f9d3180c306f11a5a7c612
- Qualification workflow: https://github.com/TheDarkLightX/ZenoFCIS/actions/runs/51499828910
- Native artifact 17731319676 SHA256 b18b713684552fe5da7651fc48ca1fd0738eeca7efa47a32d276ad17c62818b0, independently downloaded and matched.
- Host AMD EPYC 9V74, virtualized Linux 6.18.64, GCC 14.2.0; pinned logical CPU 2.
- Each of ten ELF .text sections independently extracted with objcopy, matched against the archive .bin and checked with readelf -r for no relocations.
- For each of two fresh same-address processes, 65,536 input checks per function against independent unsigned low-16-bit CTZ oracle, upper bits randomized, and result checksum equality for all timed pairs. 1,310,720 pre-timing checks total, no mismatches. This is not exhaustive over multiple input arguments or flags.
- 21 paired measurements per context/mode/process; 2,097,152 calls per timed sample; 262,144 warmup calls per loaded variant. Alternating order, identical mapping address in each process, W^X transitions outside measured interval. Unsigned modulo-64 arithmetic. No flags observed by caller. No throughput claim for any real application.

Initial separate-address test (17 pairs per mode, two reversed code layout builds) was confounded: even byte-identical controls showed large timing differences. Do not use those numbers to claim improvement/regression. Same-address replay controls are much closer to unity.

Same-address result: median of paired patched/baseline wall-clock ratios (less than 1 is faster), with counts of faster pairs out of 21. Independent-input and loop-carried-XOR input modes are different workloads, neither is a pure instruction throughput/latency measurement.

| Context | bytes baseline -> patched | mode | process 0 ratio (wins) | process 1 ratio (wins) |
|---|---:|---|---:|---:|
| direct generic | 35 -> 18 | independent | .9986 (11) | .9991 (12) |
| direct generic | 35 -> 18 | chained | 1.0130 (9) | .9993 (12) |
| pair generic | 60 -> 33 | independent | 1.0028 (8) | 1.0002 (10) |
| pair generic | 60 -> 33 | chained | .9950 (12) | .9783 (12) |
| pressure generic | 87 -> 72 | independent | 1.0005 (10) | .9990 (11) |
| pressure generic | 87 -> 72 | chained | .8118 (20) | .8207 (21) |
| live-input control | 37 -> 37 | independent | 1.0001 (9) | .9957 (14) |
| live-input control | 37 -> 37 | chained | .9930 (14) | 1.0042 (6) |
| BMI1 direct control | 26 -> 26 | independent | 1.0031 (9) | 1.0003 (10) |
| BMI1 direct control | 26 -> 26 | chained | 1.0028 (9) | .9991 (12) |

Pressure chained median absolute ns/call: 3.967 -> 3.214 and 3.932 -> 3.226. This is preliminary, host- and context-specific evidence of ~18-19% lower elapsed time, not a speedup claim for all CTZ or hashbrown. Other median ratios are close to unity, and paired variability is nontrivial. No general speed regression or benefit established. Retain size-first justification and request real hardware/workload confirmation if needed.

Raw CSV SHA256: fixed0.csv 81462cf92c06597a5217032af2bcb2a4b1ca48c075a8156581bc1c71d67184a0; fixed1.csv 54f2a1b719d23a449c913bb97379a2c548ed5e9772c6e9f0e7cad7b3d84fa3a6. Original complete replay bundle SHA256 30043b70688c1d3f116890064d4e1b9973b2713704316103426f9e7c246f992e, delivered separately in run output. Reproduction below includes the same-address harness; the original C file SHA256 a6ab1e22b67cf4350de04a675366b830fbfb47c28d29f518b4ae0e2d3d5375e1.

Reproduction (run in a scratch directory, using the verified artifact ZIP):
1. For kinds in this order: direct-speed-generic, pair-speed-generic, pressure-speed-generic, live_input-speed-generic, direct-speed-bmi1; for variants baseline, patched in that order, extract contexts/<kind>-<variant>.o and .bin. Save object as f<K><V>.o, objcopy --only-section=.text -O binary to f<K><V>.bin. Compare to archive binary, require no relocations. K and V are zero-based.
2. Save the C block below as bench_fixed.c. On this host CPU 2 is available; adjust pin for other hosts, record changes. Compile gcc -O3 -Wall -Wextra -fno-lto -o bench_fixed bench_fixed.c (do not use -DNDEBUG; assertions are required). Run twice to fixed0.csv and fixed1.csv. Ratios are per-pair patch_ns/base_ns, then median by kind and chain.
3. Exact function byte hashes: direct a0abd4b427b75bba04822e0d187d4b8d0491d3e3a7d04699861d7dc5168a729b / df09c6733527cb2349fcc0e43a647217e7a8e63c9d75cdde312d493d921e253d; pair f636721004c2d35442e141c0d04678715d8218e52efe75bb1a6f4dedcddbd58e / baf6267371f7fa53541186295adf7d70308ae73aa33e82b67452219cd7f3153b; pressure 521d9a1999bf9bb6aec9d57747f8eab0dfb153e98b4805a399d785ba20a0faaf / 715d859cbcd34b6d82be04777f5540a415123124aac2e13588bcd812018b6aed; live input both 7ac5bead406524ea790c56738974064c21231ab8c38277edb6bb0a59831ce8d0; BMI1 both 86ba46af6759a32e0ff0365127f07d70da0efbaf8771a9af4b0d523addbb69cd.

~~~c
#define _GNU_SOURCE
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <time.h>
#include <sched.h>
#include <assert.h>
#include <string.h>
#include <sys/mman.h>
#include <unistd.h>
typedef uint64_t (*fn)(uint64_t,uint64_t,uint64_t,uint64_t,uint64_t,uint64_t,uint64_t,uint64_t,uint64_t);
static unsigned char code[5][2][256];
static size_t lens[5][2];
static void *page;
static fn load(int k,int v){assert(mprotect(page,4096,PROT_READ|PROT_WRITE)==0);memcpy(page,code[k][v],lens[k][v]);assert(mprotect(page,4096,PROT_READ|PROT_EXEC)==0);return (fn)page;}
static uint64_t x[65536],y[65536];
static uint64_t rand64(uint64_t *s){*s^=*s<<13;*s^=*s>>7;*s^=*s<<17;return *s;}
static uint64_t ctz(uint64_t a){a&=65535; return a?__builtin_ctzll(a):16;}
static uint64_t oracle(int k,uint64_t a,uint64_t b){uint64_t n=ctz(a); switch(k){case 1:return n+ctz(b);case 2:return (((((((n+b)^3)+4)^5)+6)^7)+8)^9;case 3:return n^(a&65535);default:return n;}}
static uint64_t now(void){struct timespec t;clock_gettime(CLOCK_MONOTONIC_RAW,&t);return (uint64_t)t.tv_sec*1000000000+t.tv_nsec;}
static volatile uint64_t sink;
__attribute__((noinline)) static uint64_t run(fn f,int chain,unsigned n,uint64_t *checksum){uint64_t s=0,a=0;uint64_t t=now();for(unsigned i=0;i<n;i++){unsigned j=i&65535; a=f(x[j]^(chain?a:0),y[j],3,4,5,6,7,8,9);s+=a;}uint64_t elapsed=now()-t;sink=s;*checksum=s;return elapsed;}
int main(void){cpu_set_t set; CPU_ZERO(&set); CPU_SET(2,&set); if(sched_setaffinity(0,sizeof(set),&set)){perror("affinity");return 2;} page=mmap(NULL,4096,PROT_READ|PROT_WRITE,MAP_PRIVATE|MAP_ANONYMOUS,-1,0);assert(page!=MAP_FAILED);for(int k=0;k<5;k++)for(int v=0;v<2;v++){char name[32];snprintf(name,sizeof(name),"f%d%d.bin",k,v);FILE *in=fopen(name,"rb");assert(in);lens[k][v]=fread(code[k][v],1,256,in);assert(lens[k][v]>0 && lens[k][v]<256 && feof(in));fclose(in);} uint64_t seed=20261224; for(unsigned i=0;i<65536;i++){x[i]=(rand64(&seed)&~65535ULL)|i;y[i]=rand64(&seed);} for(int k=0;k<5;k++)for(int v=0;v<2;v++){fn f=load(k,v);for(unsigned i=0;i<65536;i++)assert(f(x[i],y[i],3,4,5,6,7,8,9)==oracle(k,x[i],y[i]));} puts("kind,chain,rep,first,base_ns,patch_ns,checksum");for(int k=0;k<5;k++)for(int c=0;c<2;c++){for(int r=0;r<21;r++){int first=(r+(int)(seed&1))%2; uint64_t t[2],s[2],z;for(int j=0;j<2;j++){int v=first^j;fn f=load(k,v);run(f,c,262144,&z);t[v]=run(f,c,2097152,&s[v]);}assert(s[0]==s[1]);printf("%d,%d,%d,%d,%lu,%lu,%lu\n",k,c,r,first,t[0],t[1],s[0]);}}}
~~~

VeriISLE status unchanged: run 51554882208 positive control 130/130, candidate and mutant both blocked by missing GprMem32 model; no proof. Pinned inst.isle blob 8138d3b741ad089c842889745bd0b17e8f9e6582 declares GprMem32 external and separates result-only OR emission from explicitly paired flags-producing OR. This supports the design intent of result-only lowering but does not establish full flag liveness/refinement. No new axioms introduced. The raw GprMem32 conversion is a register/memory wrapper, so any supplemental model should preserve the register-only provenance of the OR result and not assume arbitrary memory operands are register values. Do not qualify the raw constructor alternative yet.

No main change or upstream submission; existing draft #197 is a broad research stack (190 commits/151 files at pre-run head), not a focused upstream-ready PR. Fork lookup still returned 404.
