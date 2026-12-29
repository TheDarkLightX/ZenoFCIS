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

## Actual frontend output recovered from first CI run

Run 47666866327 completed with a driver error copying an expected LLVM .ll file; cg_clif emits CLIF, not LLVM IR. The compiler nevertheless produced 56 optimized CLIF function dumps. Downloaded artifact 15995410538 and independently matched SHA-256 ddcf1965d660a91140c0045778705386172b1853ef9fc4a0aee077f411a6f0a5. Actual frontend rustc 1.102.0-nightly commit 61893d56367670287cae0462cb6618d050a27b2f, not the separately inspected Rust main. Verified the following direct SSA uses with explicit widths from actual optimized IR (not handwritten CLIF):

| Symbol | Producer | Consumer | Raw CLIF SHA-256 |
|---|---|---|---|
| mask_total | v2 = ctz.i16 v0 | v6 = uextend.i64 v2 | 7d45b630a24208f89549ec21231f3698a243805435bb704b7bf2251658fe6917 |
| mask_first | v18 = ctz.i16 v0 | v39 = uextend.i64 v18 | 06c575822ec543b1fb57a56b678729c44d2dfbe3b03af080f144804f63c3b3be |
| actual BitMaskIter::next | v23 = ctz.i16 v2 | v70 = uextend.i64 v23 | db7e14094e01e9e578f7b7a90a660241d61fbe1a3fb97b82b0673c445ba5aef5 |
| positive_control | v2 = ctz.i8 v0 | v3 = uextend.i32 v2 | 119046660a867d5b607c8deb46f909a5d5c39bc3273c16f25c10a72fa0783980 |

Exactly four such direct pairs across the 56 optimized function dumps. The iterator is the actual pinned hashbrown BitMask source included unchanged with its SSE2 group type/constants recreated; not yet whole-crate reachability. First run did not execute native Rust or full HashMap workload. Corrective commit 173f655ccf4536df59b2bab58d79146a4f4c335e separates native executable builds from IR dump commands, preserves diagnostic logs, permits only the identified .ll copy error when CLIF files exist, and retains the independent native oracle. Replacement run 47667079822 confirmed queued. No upstream mutation or new draft.

## Native extracted-source leaf executed; whole-crate workspace fix

Run [47667079822](https://github.com/TheDarkLightX/ZenoFCIS/actions/runs/47667079822), job 146137423699, compiled and ran the actual pinned BitMask source with the recreated SSE2 type/constants using unchanged nightly cg_clif. Log: `leaf exhaustive masks 65536, positive control 256`. The source checks total CTZ, first set bit, and iterator fold on each of 65,536 inputs, plus 256 i8 positive controls (196,864 assertion comparisons). This is exhaustive over those wrapper input domains, not a full iterator sequence proof (fold can collide), nor patched-backend evidence. The previous independent archived-object replay checked exact position sequences separately. The expected diagnostic .ll copy error was recognized; the full HashMap build then failed before compilation due to Cargo enrolling the generated probe in the enclosing ZenoFCIS workspace. Artifact 15999820315 digest reported by CI: 516a5fcddddee853935433a59a35d94d628a6c99188103f1e05d31d088e1df1f (not independently downloaded in this run).

Corrected on the existing research branch in b8a4431467ae056798e583d57f83451cc3a7847f: standalone `[workspace]` in generated probe manifest, metadata capture, and check insert's previous value against the array oracle in addition to lookup/removal/final state. [Replacement run 47704276426](https://github.com/TheDarkLightX/ZenoFCIS/actions/runs/47704276426) confirmed queued. Resume there, not a duplicate run. Full application correctness, actual optimized CLIF reachability, patched compiler A/B and VeriISLE remain outstanding. Do not conflate the nightly frontend's actual code with archived pinned Wasmtime objects. Main pins unchanged, WIP machine-code branches remain ancestors, contract-guided branch 25 ahead; successful three-job run 47452086118 reconfirmed. No upstream submission or main changes.


## Whole-crate baseline success and verified application reachability (2026-12-06 local / 2026-12-07 UTC)

[Run 47704276426](https://github.com/TheDarkLightX/ZenoFCIS/actions/runs/47704276426), job 146255133800, completed successfully. Actual pinned hashbrown v0.17.2 with inline-more and default features disabled was built using unchanged nightly-2026-12-05 cg_clif (rustc 61893d56367670287cae0462cb6618d050a27b2f; backend SHA256 8774db9284af21e640d713a0c4c303dc17bccbcd56f9a6e32b1f033afc297596). The oracle checked 262,144 deterministic mixed map operations including previous values on insert, 8,192 final lookups, and final length. Native leaf assertions also passed. This is a single deterministic trace, not exhaustive map-state verification or patched backend correctness.

[Artifact 16020241067](https://github.com/TheDarkLightX/ZenoFCIS/actions/runs/47704276426/artifacts/16020241067) downloaded and SHA256 independently matched: aacb1118bf5acc94178c707f6c6c396a8431ff6f22e741bdc1781a229d0c0099. All 200 optimized CLIF file hashes in reachability.json were independently checked against the archived files (144 application functions, 56 leaf functions). Six direct i16 CTZ to i64 zero-extension pairs independently confirmed in actual application CLIF:

| Function | Producer | Consumer |
| --- | --- | --- |
| RawTableInner::find_inner | v61 = ctz.i16 v25 | v158 = uextend.i64 v61 |
| RawTableInner::fix_insert_index | v51 = ctz.i16 v28 | v75 = uextend.i64 v51 |
| RawTableInner::find_insert_index_in_group | v32 = ctz.i16 v15 | v88 = uextend.i64 v32 |
| RawTableInner::find_or_find_insert_index_inner | v105 = ctz.i16 v33 | v210 = uextend.i64 v105 |
| RawTableInner::erase | v105 = ctz v98 (v98 = ireduce.i16 v96) | v120 = uextend.i64 v105 |
| FullBucketsIndices::next_impl | v19 = ctz.i16 v2 | v88 = uextend.i64 v19 |

Static reachability only: no dynamic hit counters. Archive contains leaf executable but not whole HashMap executable; the map run is evidenced by successful CI and native log, not independently replayed locally.

Next experiment committed in [778a7f0](https://github.com/TheDarkLightX/ZenoFCIS/commit/778a7f0213327df5b43cfe419df91182fff2f51b) on existing research branch. [Run 47740686723](https://github.com/TheDarkLightX/ZenoFCIS/actions/runs/47740686723) confirmed queued. It recompiles six actual app functions and twelve deterministically selected non-CTZ negative controls using baseline and extension-only candidate at pinned Wasmtime 26f6ca575e955db17e8fe574fad5ac5be5fcb326, checks source blob, retains original target settings except enabling verifier and regalloc checker, captures full compiler outputs, emitted raw bytes, hashes and failures. It avoids object-module/link claims because external Rust symbol identities belong to the original module. Raw buffers may include padding/data and unresolved relocation fields; do not call this linked executable size or application performance. Cross-version IR compatibility is unqualified until the run completes; reject unsupported inputs instead of silently changing semantics. Resume from this run. Full patched Rust backend A/B and VeriISLE remain open. Current main pins unchanged; both 2.7 machine-code WIP branches remain ancestors, contract-guided branch 25 ahead, run 47452086118 three jobs successful. Existing draft #197 remains open; its title is bitselect research, not an upstream CTZ PR. No changes to main or upstream.
