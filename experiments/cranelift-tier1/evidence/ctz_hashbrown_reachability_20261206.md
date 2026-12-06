# CTZ reachability: hashbrown, 2026-12-06

Status: real library source path identified; actual frontend workload qualification running, not yet qualified. No upstream submission.

## Source pins

- ZenoFCIS main d490124fd4bdff63bc2130d4129adfa181eff3f5; successful machine-code qualification run 47452086118 (all three jobs). Compared with qualified 377a95c8476f: only workflow and website changes.
- Wasmtime main 26f6ca575e955db17e8fe574fad5ac5be5fcb326.
- Rust frontend source 7b6d9238481a2e17adc7adbf68597e05269ec47b, compiler/rustc_codegen_cranelift/src/intrinsics/mod.rs lines 557–565: both cttz and cttz_nonzero lower to ctz then unsigned clif_intcast to I32; cast.rs uses uextend for widening. This is source evidence, not an executed frontend proof.
- hashbrown f5c588ae047169f30474a541668cc1a57cab2650, src/control/group/sse2.rs blob c502d780d80152cc9436b000089027d470e77c2c: u16 mask, NonZeroU16, stride 1. src/control/bitmask.rs blob 72283126cfd5df6f538e6fa379700507ecb457b4: total and nonzero trailing zeros widen to usize; iterator clears the lowest set bit after consuming its index.
- Actual Rust frontend workload CI: workflow commit 838d95d21ff8a9e5c750a83203aaa95e66edd110, run 47666866327. Uses pinned hashbrown source, dated nightly cg_clif, exhaustive bitmask leaf wrappers, mixed HashMap operations with independent array oracle, dumps optimized CLIF. Does not build a patched Rust backend or measure application A/B. Inspect actual frontend revision from rustc -Vv; do not equate nightly backend with current pinned Wasmtime.

## Independent local replay executed

On Intel Xeon Platinum 8573C, GCC 14.2.0, relinked 16 archived Wasmtime objects (baseline and extension-only, 32/64-bit result, two opt modes, BMI1 on/off). Verified each object SHA-256 and extracted machine body SHA-256. For each object, exhaustively traverse all 65536 u16 masks: total CTZ (zero returns 16), then iterate nonzero masks by clearing lowest set bit and compare the complete position sequence with a bit-by-bit reference.

9,437,184 native leaf calls, 8,388,608 returned iterator positions, zero mismatches. No new timing. This is a source-inspired iterator using existing compiler objects, not the actual compiled hashbrown library.

8 paired sizes, all smaller: i32 generic 35 -> 29 B, BMI1 25 -> 22 B; i64 generic 35 -> 29 B, BMI1 26 -> 22 B, same in each opt mode. Total 242 -> 204 B. Function bytes include frame/return; not CLIF cost or full HashMap size.

Archive from run 47474893258 artifact 15913956473 SHA-256 772f8fa58b069efb42ef24b0a8c4723d932a3025b7a4030016b32b6615b27f07. Local replay script replay_ctz_hashbrown_masks.py SHA-256 a801c01af0fc186ad7e8d86a900201ce16af4c0b32cd2f73543b5fe759925161; receipt ctz-hashbrown-mask-replay-20261206.json SHA-256 2f504cfd6b46c1ecb4602b84f8919a9d251fd15b0b8015b031a6df111c36acdc (both retained in run attachments).

## Resume

Inspect run 47666866327 and optimized CLIF for actual narrow operand width and direct uextend consumers. If scanner positive control fails, inspect original IR rather than accepting zero results. If real workload pattern survives, prepare an A/B at pinned Wasmtime or the exact frontend dependency revision, distinguish actual application from extracted leaf. Do not weaken producer-specific physical-register proof or claim full VeriISLE refinement. Existing draft #197 is titled bitselect and serves as the experimental branch history; no CTZ-specific upstream PR is claimed. CTZ remains independently derived, not a native ZenoFCIS discovery.
