# CTZ native replay and alignment-sensitive timing, 2026-12-19

Continuation of 500be5924d7a489e67184f96a0e9dae904d2d99d; do not create a duplicate candidate. Upstream compiled pin b25ce2f3ccc08e9ac16ced4c70dd222f3cea07a7; current upstream ffb34fbe55239d35aee59ca6b4b2f470647a7d8c (not rebuilt); ZenoFCIS main d490124fd4bdff63bc2130d4129adfa181eff3f5. Source [CI #50391150418](https://github.com/TheDarkLightX/ZenoFCIS/actions/runs/50391150418), artifact 17268341740; archive SHA256 6df8f0b4ead92a3c7f11e7370b09897ccb099e56cac12b1efe29c283f8df0a26. All four original ELF and extracted text hashes matched the earlier audit. GNU objcopy 2.44; GCC 14.2.0; Linux 6.18.64; virtual AMD EPYC 9V74, BMI1 present, CPU affinity 0, shared KVM host. No new compiler build or synthesis.

**Executed** two native replays, each 16,777,216 calls (all 65,536 logical i16 inputs x 64 upper-register patterns x 4 compiled functions), zero mismatches in both. Second replay repeats the same inputs, not a larger distinct input set. The contract is CTZ16 (zero maps to 16), zero-extended to 64 bits; only result values observed. Upper bits are arbitrary in the existing symbolic model, but here sampled. Existing SMT receipt is separate; no full ABI, flag, compiler refinement, or VeriISLE result is added.

Function bytes including frame and return: generic 35 -> 18; BMI1 26 -> 19. Timing: same hot input array and indirect-call loop, 24 randomized-order rounds, each 4,000,000 calls per function; warmup 100,000 calls before each sample. CLOCK_MONOTONIC_RAW wall time, includes call overhead and accumulator. First replay original linker layout (addresses 0x17e1, 0x1804, 0x1816, 0x1830), second all functions 64-byte aligned (0x1800, 0x1840, 0x1880, 0x18c0); alignment not counted in reported body bytes.

| Layout | Generic median paired baseline/patched | Pairs faster | BMI1 median paired baseline/patched | Pairs faster |
|---|---:|---:|---:|---:|
| Default | 1.106103 | 17/24 | 0.869542 | 8/24 |
| 64-byte aligned | 1.004968 | 13/24 | 0.952267 | 7/24 |

**Decision:** size benefit survives; no reproducible throughput gain established. BMI1 apparent slowdown warrants a controlled hardware measurement before speed-mode submission. Do not infer isolated instruction throughput from this microbenchmark. No upstream PR until personal review/approval, no main mutation. No extra independent correctness coverage from repeated identical input sets.

## Reproduction

Extract original objects from the pinned CI artifact, verify archive and each original ELF/text SHA against the previous committed audit. For each of baseline-generic, patched-generic, baseline-bmi1, patched-bmi1, rename symbol `%ctz_16_64_direct` to its basename with hyphens replaced by underscores using `objcopy --redefine-sym`; for aligned run also use `--set-section-alignment .text=64`. Link in the listed order with `gcc -O3 -Wall -Wextra -Werror -Wl,-z,noexecstack replay.c baseline-generic-renamed.o patched-generic-renamed.o baseline-bmi1-renamed.o patched-bmi1-renamed.o -o replay`; run `taskset -c 0 ./replay` on a BMI1-capable host. Check symbol addresses with objdump. Compare per-trial baseline/patched elapsed ns and take median of ratios, not ratio of pooled totals.

C source (as executed, SHA256 8244832a9acb7b437d54ffc4e2ba3ab99e5833d9c87dd4b6088cd5ad0b55b6e7):
```c
#define _GNU_SOURCE
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <time.h>
#include <inttypes.h>
typedef uint64_t (*fn)(uint64_t);
extern uint64_t baseline_generic(uint64_t),patched_generic(uint64_t),baseline_bmi1(uint64_t),patched_bmi1(uint64_t);
static fn const f[]={baseline_generic,patched_generic,baseline_bmi1,patched_bmi1};
static uint64_t data[4096];
static volatile uint64_t sink;
static uint64_t rng=0x95e31e7c22d98b75ULL;
static uint64_t next(void){rng^=rng<<13;rng^=rng>>7;rng^=rng<<17;return rng;}
static unsigned reference(unsigned x){unsigned n=0;while(n<16 && (x&1)==0){n++;x>>=1;}return n;}
static uint64_t ns(void){struct timespec t;if(clock_gettime(CLOCK_MONOTONIC_RAW,&t))abort();return (uint64_t)t.tv_sec*1000000000+t.tv_nsec;}
__attribute__((noinline,noclone)) static uint64_t bench(fn g,unsigned count){uint64_t s=0,t=ns();for(unsigned i=0;i<count;i++)s+=g(data[i&4095]);uint64_t elapsed=ns()-t;sink=s;return elapsed;}
int main(void){
 for(unsigned p=0;p<64;p++){uint64_t high=(p==0?0:p==1?UINT64_MAX:p==2?0x10000ULL:p==3?0x8000000000000000ULL:next())&~0xffffULL;
 for(unsigned x=0;x<65536;x++){unsigned want=reference(x);for(unsigned k=0;k<4;k++){uint64_t got=f[k](high|x);if(got!=want){fprintf(stderr,"mismatch %u %016" PRIx64 " %" PRIu64 " %u\n",k,high|x,got,want);return 1;}}}}
 puts("checks,16777216,0");puts("trial,order,baseline_generic,patched_generic,baseline_bmi1,patched_bmi1");
 for(unsigned i=0;i<4096;i++){data[i]=next();} for(unsigned i=0;i<4;i++)(void)bench(f[i],100000);
 for(unsigned i=0;i<24;i++){unsigned order[4]={0,1,2,3}; for(unsigned j=3;j>0;j--){unsigned k=next()%(j+1);unsigned t=order[j];order[j]=order[k];order[k]=t;} uint64_t t[4];for(unsigned j=0;j<4;j++){(void)bench(f[order[j]],100000);t[order[j]]=bench(f[order[j]],4000000);}printf("%u,%u,%" PRIu64 ",%" PRIu64 ",%" PRIu64 ",%" PRIu64 "\n",i,1000*order[0]+100*order[1]+10*order[2]+order[3],t[0],t[1],t[2],t[3]);}
 return 0;}

```

## Raw output: default layout

SHA256 5544042cb9ddc90a674457a3598c090935388ac3f187d7315ed951acb67f06d9
```csv
checks,16777216,0
trial,order,baseline_generic,patched_generic,baseline_bmi1,patched_bmi1
0,2013,12606878,9564331,8280669,10643249
1,2310,11863847,11064993,7660910,13433714
2,3012,10096719,10153493,10368101,7975306
3,3201,10397434,10061047,9814872,11179644
4,213,11336416,10165151,7720980,10732702
5,3210,11802186,8280278,9288812,10786401
6,213,10366345,9449871,9104309,10042409
7,1230,8829592,8840638,8292135,9889352
8,1032,8086762,9131248,8932735,7355388
9,2310,10516581,9335732,9175274,6787286
10,3210,11523773,8617117,11189539,11737821
11,2301,9015257,10477353,9050860,10758560
12,3201,12963096,10566456,9957312,10846911
13,3201,14926515,10762856,11749509,11481211
14,1032,12031696,13897750,9789955,11912159
15,1230,11188167,10463402,7630285,11233994
16,231,10707324,10958186,7287467,12612016
17,2310,10644321,9397213,8280348,10809074
18,3021,10873129,9697939,9260821,12473961
19,312,9520976,10377345,9506354,9430482
20,3021,11679825,9525323,7796672,11816227
21,3102,11481321,9759070,11577182,9610759
22,123,10988040,10254182,10170890,8256452
23,1023,11790979,9593794,10121706,7981836
```

## Raw output: aligned layout

SHA256 5f49c9c128f3c0920ff5700f79b03a1a3fab76939a40ad2ee23557145a6cf200
```csv
checks,16777216,0
trial,order,baseline_generic,patched_generic,baseline_bmi1,patched_bmi1
0,2013,8076897,7951861,9123728,8990270
1,2310,10224208,13500883,9186781,10329915
2,3012,8990500,8927657,8603057,9482008
3,3201,8541986,9347959,7349308,8314989
4,213,7874327,9032272,9329583,8352124
5,3210,8709314,9009859,8276252,8470380
6,213,8103626,8805396,8836422,8184636
7,1230,9150197,8889882,9040705,8882510
8,1032,9138740,8168994,7622283,9110067
9,2310,9250055,9267220,7231073,9143167
10,3210,9521116,7898192,9088265,8996139
11,2301,9181723,7901647,8962498,9382160
12,3201,8877783,8788080,8718807,9230276
13,3201,8419715,8883772,8708623,9387819
14,1032,8820959,8922349,7781409,8352885
15,1230,8801570,8127061,7906614,8674673
16,231,7956378,9238387,8028725,9363994
17,2310,9199861,8409099,7066099,8145088
18,3021,9072301,9046093,8422048,8213659
19,312,8303923,8651438,7791704,8153871
20,3021,9097469,7825364,8424151,8874399
21,3102,9050909,9387408,7489807,7763242
22,123,8876972,7776962,8856873,8979584
23,1023,8890592,8085850,8860067,7686078
```
