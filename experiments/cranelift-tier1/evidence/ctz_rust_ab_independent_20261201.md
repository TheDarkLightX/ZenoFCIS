# Narrow CTZ: downstream Rust A/B qualification, 2026-12-01

## Provenance
- Experimental source/workflow: 100c077c535c6f6209fa406d99e6c921d419cb4b
- CI: https://github.com/TheDarkLightX/ZenoFCIS/actions/runs/46571419161 (completed success); job 142383222466.
- Artifact: https://github.com/TheDarkLightX/ZenoFCIS/actions/runs/46571419161/artifacts/15450986885
- ZIP SHA-256 906165994a1a31c2c742430272f504f327dc02a883850b18ad7184eff658d5bc matched independently; all 23 manifest entries verified.
- Rust cg_clif d10c285b61a52055169fef874d4027ba05fab5be; Wasmtime release 32656dc4873fcec5c8662aa937bd01acda3b2e85 (Cranelift 0.138.0); rustc 6c709eb428d472a3c3d93681c1ba37d44a1c27cf, nightly-2026-11-26. Same resolved Cargo.lock for A/B.
- Current main inspected: Wasmtime 0e3ddc621f89769495c1e128bcc8aacfc3c7db79, original narrow rule still present, lower.isle blob e9c6c6f27681b7d6489c66d1048dcf4c963f0f3f, ctz.clif blob 3a3b1e441eeb2064780f25d56fbd6ee1e5fd0d71. Zeno main 4160086fb9d19f3ebe25047e69b1caa467aa74fd. This A/B release adaptation is not a new full current-main compile.
- Latest independent synthesis CI: https://github.com/TheDarkLightX/ZenoFCIS/actions/runs/46571426352 all three targeted jobs successful, independent-profile job 142383246214. CTZ discovery was independent bounded enumeration, not native Zeno synthesis.

## Executed evidence
CI built baseline and patched Rust backends, compiled four source functions at opt0 and opt2, and passed 526336 logical-input checks. I independently downloaded the ZIP, checked its hash, relinked all four objects with the archived C oracle and executed 526336 fresh checks. I also relinked both opt2 objects with a different oracle and assembly entry wrappers to inject arbitrary selected upper-bit patterns: 2,105,344 checks per object, 4,210,688 total, zero mismatches. GCC 14.2.0, AMD EPYC 9V74. This is exhaustive over logical inputs, sampled (16 listed patterns, not necessarily distinct after masking) over upper bits. No claim of exhaustive full register space, formal ABI verification, new SMT proof or new timing. The 16 patterns include zeros, ones, alternating, sign bit, stop bit, and mixed values.

## Catalog (opt2, non-BMI1 x64)
Each row is a full function body including frame and return; byte hash deduplicates bodies, not semantic contracts. Counts independently obtained from objdump -drwC and matched nm symbol sizes. Contract: trailingN returns first set bit of low N bits or N on zero; bitmapN returns sum of one-based set-bit positions in low N bits. Unsigned input, modular narrow decrement, 32-bit result; high input bits not observed, flags not part of function return; ordinary valid stack and calling convention assumed. BSF input is made nonzero by stop bit. Prior conditional machine-code SMT proofs remain separate; VeriISLE is blocked by missing helper specifications.
 
| stage/function | bytes | instructions | SHA-256 of body |
|---|---:|---:|---|
| baseline/bitmap16 | 68 | 21 | 1ed39cc0a573dd4f8425f0e9dc8651ea49e07259bf13fd00620d73fda6cdf981 |
| baseline/bitmap8 | 69 | 21 | 32285183e439abeb79343a3aaf774b59c7d85e26e2c701ed7bb95b32c7a1e4c6 |
| baseline/trailing16 | 34 | 11 | 9936346f8d9134788e9641b59c94318f99142300696258789586f4690caef0f2 |
| baseline/trailing8 | 35 | 11 | 6c1dc9d6faa7929c118b0d0a4e970ee5126ab52a3eea13a1d06bd611d0049431 |
| candidate/bitmap16 | 57 | 18 | e4ad86016f4f9be241dbf84395029361012aac1ec4cb4212a03b97a7792f24a3 |
| candidate/bitmap8 | 56 | 18 | feb2fd0d0e973b9510e25ce97a31bb27fd45d4022262d6416a739fb60a1ce8fc |
| candidate/trailing16 | 21 | 8 | cd4458629da76c0eefd3cee48f403327291b1c85db3b67a2029dacb513b089b5 |
| candidate/trailing8 | 22 | 8 | 1352646bc959e8ebaa1a5b2f204409a5d63f620e735a0349a38d31d37fde4b19 |

Total 206 -> 156 bytes (24.27% reduction), 64 -> 52 instructions (18.75%). All four opt2 bodies smaller, no cmov; opt0 wrapper symbol sizes unchanged, not a claim that all opt0 object bytes are identical. These are source microcases, not whole applications. No new performance estimate.

## Independent replay
Extract the exact artifact and run sha256sum -c SHA256SUMS. Save the following as independent.c:
```c
#include <stdint.h>
#include <stdio.h>
#include <inttypes.h>
extern uint32_t raw_trailing8(uint64_t),raw_trailing16(uint64_t),raw_bitmap8(uint64_t),raw_bitmap16(uint64_t);
static unsigned first(unsigned v,unsigned n) { return v ? (unsigned)__builtin_ctz(v) : n; }
static unsigned sum(unsigned v,unsigned n) { unsigned r=0; for(unsigned i=1;i<=n;i++,v>>=1) r+=(v&1)*i; return r; }
int main(void) {
 uint64_t checks=0;
 const uint64_t patterns[]={0,UINT64_MAX,0xaaaaaaaaaaaaaaaaULL,0x5555555555555555ULL,0x8000000000000000ULL,0x0000000080000000ULL,0x0000000000010000ULL,0x0000000000000100ULL,0x00000000ffff0000ULL,0xffffffff00000000ULL,0x0123456789abcdefULL,0xfedcba9876543210ULL,0x0000000000000200ULL,0x0000000000020000ULL,0x1000000000000000ULL,0x0000000000800000ULL};
 for(unsigned n=8;n<=16;n+=8) { unsigned limit=1u<<n; uint64_t mask=limit-1; for(unsigned p=0;p<sizeof patterns/sizeof *patterns;p++) for(unsigned v=0;v<limit;v++) { uint64_t raw=(patterns[p]&~mask)|v; unsigned a=n==8?raw_trailing8(raw):raw_trailing16(raw), b=n==8?raw_bitmap8(raw):raw_bitmap16(raw); if(a!=first(v,n)||b!=sum(v,n)){fprintf(stderr,"mismatch n=%u raw=%" PRIx64 " got %u,%u\\n",n,raw,a,b);return 1;} checks+=2; }}
 printf("%" PRIu64 " checks passed across 16 upper-bit patterns, two functions per width\\n",checks);return 0;
}
```
Save raw.S:
```asm
.text
.macro WRAP name
.globl raw_\name
.type raw_\name,@function
raw_\name:
 jmp \name
.size raw_\name,.-raw_\name
.endm
WRAP trailing8
WRAP trailing16
WRAP bitmap8
WRAP bitmap16
.section .note.GNU-stack,"",@progbits
```
```sh
set -e
for s in baseline candidate; do
 for opt in 0 2; do
  cc -O2 oracle.c "$s-opt$opt.o" -o "$s-opt$opt.replay"
  "./$s-opt$opt.replay"
 done
 cc -O2 independent.c raw.S "$s-opt2.o" -o "$s-dirty.replay"
 "./$s-dirty.replay"
done
```
Expected four lines of 131584 checks and two lines of 2105344 checks (interleaved). The original artifact includes build logs, lockfiles, object code and exact release patch. Human review is still required before any upstream submission under the Bytecode Alliance AI policy. Do not duplicate the research PR or mutate main.
