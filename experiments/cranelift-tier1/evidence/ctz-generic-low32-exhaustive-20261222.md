# Generic-only CTZ: exhaustive physical low-32 input replay — 2026-12-22

Resume from the [generic-only qualification](ctz-generic-only-qualification-20261222.md). No new upstream patch or main mutation. The direct speed generic candidate's actual 18-byte function was independently relinked from CI run 51094814765, artifact 17560289974. Archive SHA256 8f4ba8d4dfb229e890d5db1e6f734faac6266d82f7f42b23bf33b1b1b86acaa1; ZIP integrity and individual object/text digest verified. Object SHA256 e12f9c104745e6d66d6f1a469ffb8ae245634e1320d70d80898ea385a2034297, .text SHA256 df09c6733527cb2349fcc0e43a647217e7a8e63c9d75cdde312d493d921e253d. Independent objdump and readelf confirm the function and absence of relocations. Renaming symbol did not alter .text; loaded executable bytes checked before running.

**Observed result:** native_calls=4294967296 mismatches=0 elapsed_seconds=16.528970 on AMD EPYC 9V74 (virtualized). All low 32 physical input bits enumerated; high 32 bits chosen deterministically as low32 XOR 0xa5b6c7d8 (one high pattern per low value). Not 2^64 native calls, not a throughput benchmark, not a whole-compiler or flags proof. The mathematical reduction for all 64-bit input register values assumes standard x86-64 instruction semantics: OR EDI reads only the low 32 bits and sets bit 16, so BSF is never undefined from a zero operand; bits above 16 cannot affect least set bit; BSF EAX defines the count and zero extends to RAX. Unsigned result 0..16, no arithmetic overflow. Flag outputs not part of direct contract; OF/CF from OR and ZF from BSF must not be assumed preserved; other BSF flags are undefined. No claim of live flag preservation or general lowering refinement.

## Reproduce
Extract contexts/direct-speed-generic-patched.o and .bin from the pinned qualification artifact as candidate.o and candidate.bin. Verify the hashes above, then:

```sh
objcopy --redefine-sym '%ctz_ctx=ctz_ctx' candidate.o candidate-renamed.o
objcopy --dump-section .text=extracted.bin candidate-renamed.o
cmp extracted.bin candidate.bin
objdump -dr candidate-renamed.o
readelf -r candidate-renamed.o
cc -O3 -Wall -Wextra -Werror -Wl,-z,noexecstack audit.c candidate-renamed.o -o audit
./audit
```

audit.c:

```c
#include <inttypes.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <time.h>
extern uint64_t ctz_ctx(uint64_t);
static const unsigned char expected[] = {0x55,0x48,0x89,0xe5,0x81,0xcf,0x00,0x00,0x01,0x00,0x0f,0xbc,0xc7,0x48,0x89,0xec,0x5d,0xc3};
static unsigned char oracle[65536];
int main(void) {
    if (memcmp((const void*)ctz_ctx, expected, sizeof expected)) { fputs("loaded bytes differ\n", stderr); return 2; }
    for (unsigned i=0; i<65536; ++i) {unsigned j=0; while (j<16 && !(i & (1u<<j))) ++j; oracle[i]=j;}
    struct timespec a,b; clock_gettime(CLOCK_MONOTONIC,&a);
    for (uint64_t x=0; x<UINT64_C(0x100000000); ++x) {
        uint64_t arg=x | ((x ^ UINT64_C(0xa5b6c7d8))<<32);
        uint64_t got=ctz_ctx(arg); unsigned want=oracle[x & 65535];
        if (got!=want) {fprintf(stderr,"counterexample arg=%016" PRIx64 " got=%" PRIu64 " want=%u\n",arg,got,want); return 1;}
    }
    clock_gettime(CLOCK_MONOTONIC,&b);
    printf("native_calls=4294967296 mismatches=0 elapsed_seconds=%.6f\n",(b.tv_sec-a.tv_sec)+(b.tv_nsec-a.tv_nsec)*1e-9); return 0;
}
```

## Source and submission status
ZenoFCIS main d490124fd4bdff63bc2130d4129adfa181eff3f5 unchanged; main push CI has unrelated failures (security-hotspots, adopter-acceptance) and cancelled miri. Both machine-code WIP branches and proof composition branch ancestors of main; contract-guided branch 25 ahead, diverged. Historical machine qualification 47452086118 reconfirmed successful registered ISA search, independently decoded checks, second solver, ABI/flag controls, library replay and hard bounds. No new synthesis or SMT claim; reported palette aggregate and satadd result not independently reproduced in this run.

Wasmtime main advanced to 02fda6edc6f58d9fbaeebe7f5711824af3da7781 from ff72488937dc00d81532de88ff1d560e42a5c888; only approval workflow and actions lock changed, x64 lower.isle blob remains 751aabeec52cafed96c027a9db3aaf122d975b8d. New workflow uses shared contributor permissions repo; direct allowlist lookup 404 so approval not independently established. Author issue search empty and fork lookup 404. Personal review and introduction remain required. No upstream submission. The current patch has passed focused CI and independent replay, not complete VeriISLE. Next technical priority if warranted: real Rust/hashbrown reachability under the generic-only patch, not redundant direct-domain replays. Preserve existing checkpoint and avoid claiming broad speedup.
