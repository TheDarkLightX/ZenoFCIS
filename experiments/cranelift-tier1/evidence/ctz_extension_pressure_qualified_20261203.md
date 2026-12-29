# CTZ extension-only qualification, 2026-12-03

This is a research checkpoint, not an upstream contribution or proof of arbitrary compiler refinement. Resume the existing experimental branch and draft PR #197; do not duplicate or merge.

## Pins and provenance

- Experimental compiler-fixture revision: 81e174cec10587bef0c5bfe80bd6cb75f0e41194.
- Wasmtime A/B source: e7238f7011619a4832794f36db8ff685ffc7eff8.
- ZenoFCIS main at recheck: 4160086fb9d19f3ebe25047e69b1caa467aa74fd. Machine-code workflow 41384803589: rv64i-execution, registered-isa-kernels and checker-controls all successful. The broader main CI is not all green.
- Wasmtime main at recheck: 9b997f9b8fd9e413537f2286ada363e28c56b560. Exact Git blob equality against A/B source: cranelift/codegen/src/isa/x64/inst.isle 8a9eeb4820fac7dee2ede4ffb852085beeb05d15; lower.isle e9c6c6f27681b7d6489c66d1048dcf4c963f0f3f. No whole-current-tree requalification claimed.
- Successful qualification run: https://github.com/TheDarkLightX/ZenoFCIS/actions/runs/47203967521 (job 144602922333). Download: https://github.com/TheDarkLightX/ZenoFCIS/actions/runs/47203967521/artifacts/15773109056 (30-day retention). Artifact ZIP SHA256 6ce5d2ea7a50f222c1dd2527f10af312b52e39eedb400925bd57cd7c50520edb, matched independently before use.
- Rebuild recipe: experiments/cranelift-tier1/ctz_result_extension_20261202.py at the experimental fixture pin. Rust toolchain 1.98.0. The original source checkout is unchanged aside from the extension-only ISLE rule during A/B compilation.

## Measured emitted sizes

Each row aggregates 16 paired contexts: source width i8/i16, result i32/i64, speed/speed_and_size, BMI1 disabled/enabled. Includes framing and return instructions, not whole executable size or CLIF cost.

| Context | Bytes before | Bytes after | Instructions before | Instructions after | Smaller |
|---|---:|---:|---:|---:|---:|
| direct | 494 | 416 | 160 | 144 | 16 |
| multiuse | 704 | 656 | 208 | 208 | 16 |
| crossblock | 1140 | 1052 | 336 | 304 | 16 |
| pressure | 14330 | 12892 | 3328 | 3008 | 16 |
| unrelated control | 236 | 236 | 112 | 112 | 0 |
| phi control | 700 | 700 | 192 | 192 | 0 |

Affected subtotal 16668 -> 15016 bytes (-9.9112%); pressure alone -10.0349%. All 64 affected pairs smaller, all 32 controls byte-identical. No general workload frequency or speed claim.

## Verification evidence

CI compiled every fixture with regalloc_checker=true, tested all 192 compiler objects, reported 25,264,128 native calls and passed four targeted upstream filetest files on each compiler. The corrected phi fixture now uses iconst and band with explicit block edges. The earlier malformed fixture and parser failures are retained in history.

Independent replay on AMD EPYC 9V74, x86-64 Linux, BMI1 present:
- Recomputed archive hash, all 192 object hashes, function body bytes and hashes from contiguous objdump decode, sizes and instruction counts. Freshly linked each object and compared the function body against the original object. All matched.
- 72 distinct body hashes. 50,528,256 fresh native calls; 8,421,376 of these pressure calls. No return or guarded-memory mismatches. Logical i8/i16 input exhaustive, eight incoming upper-bit patterns sampled. Other 19 pressure operands generated independently or as structured all-zero, one-hot and all-ones patterns (not exhaustive Cartesian product). Callback overwrites source memory, clobbers caller-saved GPRs, and returns varied 64-bit values including UINT64_MAX, UINT32_MAX, zero and seeded random values. Oracle compares return modulo result width and entire 160-byte buffer including guards. C function pointer casts intentionally exercise x86-64 SysV register/return contract; this is platform-specific native testing, not portable C equivalence.
- Restricted disassembly pattern check: all 16 patched pressure contexts show exactly 15 distinct 64-bit stack slots written immediately after the narrow store of the CTZ result (matching physical register aliases and preceding TZCNT or BSF/CMOVE), reloaded after the sole indirect call, and immediately accumulated in the return register. 240 context-level spill/reload pairs, not 240 distinct machine bodies. This verifies actual spills in these fixtures rather than merely counting stack references. It is not a general symbolic machine-code proof.

Independent replay bundle delivered separately as ctz-pressure-independent-20261203.zip, SHA256 1934c2c8259d8e0eda7e3c63c94a35e7a2a0711035b6ec5d46c2d94b43704be3. It contains:
- replay.c ddca2bcfa7cbdc68402bd96b87b20930796b19547ee670fa432f323ad54f815d
- callback.S 44c4471d833f7f8ac5cba79369e62fb43ad1a1f4c81000a5c25bb14c9e55c01e
- replay.py 70500bbeb7aa0465580087bb58d8a51f3b333065179581a7e1d39f530ba6805e
- catalog.json 824ba0640d67e44508fde777bbbe1131f8ead5fcb386afb5a52d34812ed1148f
- spill_check.py 78972870a5866089f36f3e28460afdccae02a31246f9c3cb56ea58541417462c
- spill_receipt.json f46351dc038815c0af509493ff7b23e385fa7b851c349e6129722ea3e96fc66e

Replay: extract the independent bundle, then python replay.py ctz-pressure-ci-20261203.zip catalog.json; python spill_check.py catalog.json spill_receipt.json. Host metadata may differ. Hashes above are the original receipt hashes, not expected across all hosts.

## Scope and decision

The functional launch gate was already satisfied by earlier bounded synthesis/independent machine-code qualification; this specific candidate was independently derived, not discovered by the native ZenoFCIS search. The mathematical argument is that narrow CTZ is total (zero maps to the width), bounded by 16, and existing lowering defines the result with a 32-bit register write. Zero-extension to i32 or i64 is redundant if those upper zeros are preserved. No signed interpretation, overflow flags or poison assumptions may be imported from LLVM; pressure sums wrap at result width, and flags are not observable CLIF outputs. This run supports actual compiler preservation under the tested register pressure and cross-block contexts, and the allocator checker independently covers allocation dataflow for these compilations. Full VeriISLE refinement, all high-bit patterns, all pressure operand combinations, and general ABI/flags equivalence are not established. Prior adverse timing evidence remains binding: do not describe the change as a universal speed improvement. No upstream submission; contributor approval and maintainers' contribution requirements must be respected.

Next: isolate verifier obligations for existing value reuse, scope the claim to x64 and the existing lowering, and investigate representative inlined workloads or a size-focused acceptance path. Do not repeat completed pressure qualification unless relevant code changes. No upstream or main branch mutation.
