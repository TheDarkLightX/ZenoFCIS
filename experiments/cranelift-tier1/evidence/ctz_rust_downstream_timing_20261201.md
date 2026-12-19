# Downstream Rust narrow CTZ timing — 2026-12-01

## Source and evidence pins
- Experimental parent ee5a77d3791976dcbea88c1e0aa04ca2280113b4, existing draft #197, Zeno main 4160086fb9d19f3ebe25047e69b1caa467aa74fd.
- Wasmtime main a5f82f1a52883b28ace4cf383c523018ea335f4a: original lower.isle and ctz.clif unchanged, blobs e9c6c6f27681b7d6489c66d1048dcf4c963f0f3f and 3a3b1e441eeb2064780f25d56fbd6ee1e5fd0d71.
- Original CI https://github.com/TheDarkLightX/ZenoFCIS/actions/runs/46571419161 and artifact 15450986885; original ZIP SHA256 906165994a1a31c2c742430272f504f327dc02a883850b18ad7184eff658d5bc, all 26 manifest entries checked again. Same exact Rust opt2 objects; no rebuilt compiler.
- Independent synthesis CI 46571426352 all three jobs successful (connector rechecked). CTZ discovery remains independent enumeration, not native Zeno synthesis.
- New portable replay bundle ctz-rust-timing-20261201.zip SHA256 91fde034dbc155225355a9e272101bc660a4c060dbbd8c0e8a6695758623d112; raw timing CSVs and body receipts included in the conversation artifact.

## Actual execution
AMD EPYC 9V74, GCC 14.2.0, Linux 6.18.64. Logical CPUs 1 and 2, reversed object order, natural layout and 64-byte-aligned input sections. 48 randomized paired measurement blocks per context, 4 warmup blocks, 65536 calls per timed variant. 6144 timed pairs in 128 run/context summaries. All aggregate checksums matched independent bit-loop oracle. All eight linked bodies in each of four executables matched original compiler object instruction bytes exactly (32 comparisons). No frequency/host contention control. Timed loop includes indirect call, accumulation, and input array traversal; not a direct instruction throughput benchmark or whole application. Bootstrap intervals descriptive, unadjusted for multiple comparisons.

Positive median change means lower elapsed time. Across 4 runs per layout, ranges and interval signs (+ lower elapsed, - higher, ? inconclusive):
| width/function/distribution | natural median reduction % | signs | aligned median reduction % | signs |
|---|---:|---|---:|---|
| 8 trailing uniform | -28.57..29.98 | +-+? | 22.90..22.94 | ++++ |
| 8 trailing one bit | -28.48..30.50 | +?+? | -29.20..22.96 | -+++ |
| 8 trailing all but one | -28.57..26.28 | +-?? | -29.09..22.95 | -+++ |
| 8 trailing half zero | -42.79..31.99 | ++-? | 22.82..30.23 | ++++ |
| 8 bitmap uniform | -6.43..8.80 | -+++ | -3.11..2.59 | ?+-? |
| 8 bitmap one bit | 19.11..27.27 | ?+++ | -24.98..21.57 | ?+-+ |
| 8 bitmap all but one | 0.65..6.17 | +??+ | 2.36..3.42 | ?+++ |
| 8 bitmap half zero | 3.42..7.97 | +++? | -2.75..9.93 | ++-+ |
| 16 trailing uniform | -29.30..24.58 | +?+- | -29.37..22.84 | +-+- |
| 16 trailing one bit | -45.49..24.47 | -+-+ | -29.24..-28.97 | ---- |
| 16 trailing all but one | -45.37..22.80 | ---+ | -29.23..-28.94 | ---- |
| 16 trailing half zero | -45.56..24.40 | -+-+ | -29.03..22.84 | ?+-- |
| 16 bitmap uniform | -1.11..5.13 | +?+? | -0.24..4.05 | ++?- |
| 16 bitmap one bit | 20.00..34.28 | ++++ | -1.08..30.00 | ?+++ |
| 16 bitmap all but one | 0.07..1.38 | ?+?? | 0.01..1.10 | ???? |
| 16 bitmap half zero | -5.06..7.89 | ?++- | -3.84..5.24 | ?-++ |

Natural layout 34 positive, 13 negative, 17 inconclusive. Aligned 33 positive, 19 negative, 12 inconclusive. Do not claim downstream universal performance gain. Reproducible slowdown for aligned 16-bit trailing wrapper on two distributions warrants isolating call target prediction and register dependencies before claiming generic speed profitability. Prior inlined CLIF loop evidence remains separate. Code size and correctness receipts unaffected. Consider speed-and-size-only gating if regression remains after direct-call/layout-controlled experiments; no speculative upstream submission. Human review remains required. No main changes, no upstream PR.

## Exact benchmark source
```c
#define _GNU_SOURCE
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <time.h>
#include <inttypes.h>
#include <string.h>
#define DECL(p) extern uint32_t p##trailing8(uint8_t),p##bitmap8(uint8_t),p##trailing16(uint16_t),p##bitmap16(uint16_t)
DECL(b_); DECL(c_);
static uint64_t rng=0x37e8f0fa8da7cabbULL;
static uint64_t next(void){rng^=rng<<13;rng^=rng>>7;rng^=rng<<17;return rng;}
#define N 65536
#define BLOCKS 48
static uint8_t a8[N];static uint16_t a16[N];static volatile uint64_t sink;
static uint64_t ns(void){struct timespec t;clock_gettime(CLOCK_MONOTONIC_RAW,&t);return (uint64_t)t.tv_sec*1000000000+t.tv_nsec;}
#define LOOP(w) __attribute__((noinline,noclone)) static uint64_t run##w(uint32_t(*f)(uint##w##_t),uint64_t *sum){uint64_t s=0,t=ns();for(size_t i=0;i<N;i++)s+=f(a##w[i]);uint64_t e=ns();*sum=s;sink=s;return e-t;}
LOOP(8) LOOP(16)
static unsigned oracle(unsigned x,unsigned w,int bitmap){if(!bitmap){if(!x)return w;unsigned p=0;while(!(x&1)){p++;x>>=1;}return p;} unsigned s=0;for(unsigned i=1;i<=w;i++,x>>=1)s+=(x&1)*i;return s;}
int main(int argc,char**argv){if(argc>1)rng^=strtoull(argv[1],0,10);puts("width,kind,distribution,block,order,baseline_ns,candidate_ns,checksum");for(unsigned w=8;w<=16;w+=8)for(int kind=0;kind<2;kind++)for(int d=0;d<4;d++){
 unsigned mask=(1u<<w)-1;uint64_t want=0;for(size_t i=0;i<N;i++){unsigned x;switch(d){case 0:x=next()&mask;break;case 1:x=1u<<(next()%w);break;case 2:x=mask^(1u<<(next()%w));break;default:x=(next()&1)?0:(next()&mask);break;}a8[i]=x;a16[i]=x;want+=oracle(x,w,kind);}
 for(int block=-4;block<BLOCKS;block++){uint64_t t[2],s[2];int order=next()&1;for(int k=0;k<2;k++){int stage=k^order;if(w==8){uint32_t(*f)(uint8_t)=kind?(stage?c_bitmap8:b_bitmap8):(stage?c_trailing8:b_trailing8);t[stage]=run8(f,&s[stage]);}else{uint32_t(*f)(uint16_t)=kind?(stage?c_bitmap16:b_bitmap16):(stage?c_trailing16:b_trailing16);t[stage]=run16(f,&s[stage]);}if(s[stage]!=want){fprintf(stderr,"bad checksum\n");return 1;}}if(block>=0)printf("%u,%s,%d,%d,%d,%" PRIu64 ",%" PRIu64 ",%" PRIu64 "\n",w,kind?"bitmap":"trailing",d,block,order,t[0],t[1],want);}
 }return 0;}
```
## Replay
Extract original CI artifact, verify SHA256SUMS, save C above as bench.c:
```sh
objcopy --prefix-symbols=b_ baseline-opt2.o b.o
objcopy --prefix-symbols=c_ candidate-opt2.o c.o
objcopy --set-section-alignment .text.subsection=64 b.o b64.o
objcopy --set-section-alignment .text.subsection=64 c.o c64.o
gcc -O2 -fno-ipa-cp -fno-ipa-sra bench.c b.o c.o -o bench-bc
gcc -O2 -fno-ipa-cp -fno-ipa-sra bench.c c.o b.o -o bench-cb
gcc -O2 -fno-ipa-cp -fno-ipa-sra bench.c b64.o c64.o -o aligned-bc
gcc -O2 -fno-ipa-cp -fno-ipa-sra bench.c c64.o b64.o -o aligned-cb
mkdir -p aligned
for layout in bc cb; do for cpu in 1 2; do
 taskset -c "$cpu" ./bench-$layout "$cpu" > "$layout-$cpu.csv"
 taskset -c "$cpu" ./aligned-$layout "$cpu" > "aligned/$layout-$cpu.csv"
done; done
```
Group by width, kind, distribution; median of 100*(1-candidate_ns/baseline_ns). Bootstrap 4000 medians with replacement, seed 4783, sorted indices 100 and 3899. Use available CPUs if 1 and 2 unavailable. Verify linked bodies against original objects with objdump --disassemble per symbol. 
