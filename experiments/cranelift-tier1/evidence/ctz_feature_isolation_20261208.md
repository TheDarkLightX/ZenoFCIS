# CTZ feature-predicate isolation and independent sentinel replay

2026-12-07 UTC source snapshot (checkpoint 2026-12-08 UTC).

- ZenoFCIS main: d490124fd4bdff63bc2130d4129adfa181eff3f5; machine-code CI run 47452086118, three jobs successful. Both machine-code 2.7 WIP branches are ancestors of main; contract-guided research branch is 25 commits ahead on its side of the divergence.
- Wasmtime current main: 5fdd7a904a8bc40d1e37aec6f2bf7c7a532d70ea (8 commits after previous pin 2788fcbb17a2fdc689e6aa139cda251323536a14). x64 inst.isle and lower.isle blob identities unchanged: 99e810e179372981c63fa48affb650023b5fb467 and e4ce4606ee58f20b53359ef06022add5c1715e76.
- Diagnostic CI 47925371087 job 146999172414, artifact 16107161627, archive digest reported by CI 62158faf891af9f4b39a4e93013e0b89af2a6cd7a08a41c90bf33d1152d36134 (not independently downloaded).
- Positive control iadd_base_case_32_or_64_lea: 130/130 verified. Both standalone add reuse and CTZ reuse: one applicable obligation, one counterexample each. Fused BSF/TZCNT and their mutants: each one expansion error, no applicable obligation, missing spec for has_bmi1. Successful diagnostic job does not mean verification succeeded. The add comparison is a diagnostic rule, not a claim that upstream has a compiler defect.
- Follow-up diagnostic workflow commit 3b4ff3eb28e469ae1a756c7b8aba8c62f2137e0f: temporarily omit feature predicate in verifier-only variants to isolate semantic obstacles. Do not deploy those rules. BMI1 remains required for TZCNT admission; no new assumptions or feature specs added. No change to incumbent patch. Positive control and mutant requirements retained.

## Independent native test (executed locally)
x86_64, GCC Debian 14.2.0-19, BMI1 CPUID present. Build command: cc -O2 -Wall -Wextra -o replay replay.c; ./replay. Native input domain: all 65536 low values, five upper-half patterns, two instruction alternatives, 655360 checks, zero mismatches. Wrong sentinel bit 15 failed five cases per instruction. Flags are clobbered/dead, not verified; 32-bit writes zero upper 32 bits. No memory effects in the tested instruction pair. This is not a compiler build or ZenoFCIS synthesis and not exhaustive over all upper bits. Independently, for any 32-bit x, OR with bit 16 guarantees a nonzero operand. If low16 is nonzero, its lowest set bit is below bit 16; otherwise bit 16 is the lowest set bit. This proves the abstract bit-index identity irrespective of high bits under instruction semantics, not the full lowering or feature predicate.

Source SHA256 6b670b3d6f100fe7eb1291a46e12209182c214fccdfe73bf323cf014b462a013, executable SHA256 8e869253a4c5b30407302be2c24ab5e540dea137d05fcdb59439f67ad1865014, output SHA256 47881870a8d2ecd8ed8d878f405009a15d22d52f63019ad365b4d8f6ebed03d3. Output:
```json
{"bmi1":1,"checks":655360,"mismatches":0,"mutant_bsf_mismatches":5,"mutant_tzcnt_mismatches":5}
```

Replay source (save as replay.c):
```c
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <cpuid.h>
static unsigned ref(uint16_t x){unsigned i=0;while(i<16 && ((x>>i)&1)==0)++i;return i;}
static uint64_t bsf(uint32_t x, uint32_t mask){uint64_t r; __asm__("orl %k2,%k1; bsfl %k1,%k0":"=&r"(r),"+r"(x):"r"(mask):"cc");return r;}
static uint64_t tzcnt(uint32_t x,uint32_t mask){uint64_t r;__asm__("orl %k2,%k1; tzcntl %k1,%k0":"=&r"(r),"+r"(x):"r"(mask):"cc");return r;}
int main(void){unsigned a,b,c,d;int bmi=__get_cpuid_count(7,0,&a,&b,&c,&d)&&(b&(1u<<3)); uint32_t high[]={0,0x10000,0x80000000,0xfffe0000,0xffff0000};unsigned long checks=0,bad=0,mut_bsf=0,mut_tzcnt=0;for(unsigned h=0;h<sizeof high/sizeof *high;h++)for(unsigned x=0;x<65536;x++){uint32_t v=high[h]|x;unsigned want=ref(x);bad+=bsf(v,65536)!=want;checks++; /* mutant always nonzero due to bit15 */ mut_bsf+=bsf(v,32768)!=want;if(bmi){bad+=tzcnt(v,65536)!=want;checks++;mut_tzcnt+=tzcnt(v,32768)!=want;}}printf("{\"bmi1\":%d,\"checks\":%lu,\"mismatches\":%lu,\"mutant_bsf_mismatches\":%lu,\"mutant_tzcnt_mismatches\":%lu}\n",bmi,checks,bad,mut_bsf,mut_tzcnt);return bad||!mut_bsf||(bmi&&!mut_tzcnt);}
```

## Handoff
Existing PR #197 is a bitselect research draft, not a CTZ-specific upstream submission. Keep private-to-research workflow on existing experimental branch, no main mutations. Wasmtime contributing guide and AI policy require human review and personal engagement before upstream review, with maintainer vouch path for unapproved contributors. No autonomous upstream PR/comment. Check whether user has already been approved; allowlist unavailable via connector. Focus next on remaining actual verifier failures and compare fused cost/multiple-consumer behavior; do not equate successful diagnostic workflow with proof. No fresh native ZenoFCIS discovery in this checkpoint.