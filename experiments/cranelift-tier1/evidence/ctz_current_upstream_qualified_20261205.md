# 2026-12-05 CTZ extension-only checkpoint

Scope: experimental PR #197, not an upstream submission. Resume this branch, not a duplicate. ZenoFCIS functional launch gate remains satisfied on previously qualified source; CTZ was independently derived, not a native ZenoFCIS search result.

## Pins and executable evidence

- ZenoFCIS main b6094165a25508b9a3348672fa24c005eb3c5798. Machine-code run 47428784287: registered-isa-kernels cancelled during reference-pruner exactness control; preceding search, second solver, receipt replay, ABI controls and recorded-cost library checks succeeded. Checker-controls and RV64I jobs succeeded; no blanket current-main qualification claimed.
- Wasmtime main 26f6ca575e955db17e8fe574fad5ac5be5fcb326. lower.isle blob 5dc9b8985d75b1951b40db1916238d2331e287fc; inst.isle blob 99e810e179372981c63fa48affb650023b5fb467.
- A/B source dcc43a7d29f78df56cf925dc968739cf7d6cf20e, workflow run 47474893258 job 145531898577 success, artifact 15913956473 SHA256 772f8fa58b069efb42ef24b0a8c4723d932a3025b7a4030016b32b6615b27f07. Rust 1.98.0.
- Prior A/B artifact: run 47203967521. Every one of the 192 object files in the new archive is byte-identical to its prior counterpart; 72 distinct bodies. Freshly re-linked all 192 and independently checked hashes, disassembly, symbol sizes, linked-body identity and native outputs on x86-64 BMI1 host. 50,528,256 calls, including 8,421,376 pressure calls, zero mismatches. CI separately reports 25,264,128 native calls and all eight filetest invocations passed.
- Fresh restricted spill-pattern check: 240 matched spill/reload pairs, 16 patched contexts. Fresh symbolic machine-body check: 64 contexts, 28 bodies, 32 distinct UNSAT queries, 12 SAT mutant controls and 4 equivalent controls, no unknown. See previous replay methodology; only pins/archive digest changed.

| Kind | Pairs | Before B | After B |
|---|---:|---:|---:|
| Direct | 16 | 494 | 416 |
| Multi-use | 16 | 704 | 656 |
| Cross-block | 16 | 1140 | 1052 |
| Pressure | 16 | 14330 | 12892 |
| Unrelated iadd | 16 | 236 | 236 |
| Phi control | 16 | 700 | 700 |

64/64 affected contexts smaller (16668 -> 15016, 9.9112%); all 32 controls byte-identical. Full function bytes including frame/return, not CLIF cost. No new timing claim; adverse historical timing retained.

## New compositional model

Source: experiments/cranelift-tier1/ctz_producer_contract_20261205.py at 803580826aef755b5f841345a6d47b0c89e85b44, git blob abe63040444dd17d89f6df4b46b495fba9a9bd32; run with Python 3 and libz3.so.4 (4.13.3.0): python3 experiments/cranelift-tier1/ctz_producer_contract_20261205.py /tmp/producer_queries.

Pinned lower.isle lines 2505-2508 force bit n after zero-extending narrow input, then use do_ctz I32; lines 2526-2531 dispatch to TZCNT or BSF/CMOVE. inst.isle lines 3217-3220, 3241-3255 select the 32-bit machine forms. The model separately checks producer exact count and range/nonzero input, then i32/i64 extension omission after a full-width identity transport. No assumed zero-padding premise at producer; result follows from modeled 32-bit destination semantics and disjoint oracle classes. BSF zero-input destination modeled arbitrary; stop bit makes that path unreachable. No live flags out. Full-width transport is explicitly assumed, not compiler-proved.

Executed 48 queries: 12/12 unmutated obligations UNSAT; 24 SAT mutant queries, 12 UNSAT mutant queries as predicted (wrong stop bit fails the producer but not zero padding; corrupt transport fails consumer but not producer). Zero unknown. Receipt SHA256 708b6314a4f0de11a52d8357cf90fcba7bad0df2fb6dcc477a1921760b895208.

## Independent downloadable bundle receipts

ctz-current-independent-20261205.zip SHA256 3f345375fa5eafba326c975cfe2ce6b2342969e45bf252d8251552d742263c8b. Contains replay.c, callback.S, replay.py, catalog.json, spill_check.py, spill_receipt.json, prove.py, all machine-body SMT queries and producer-contract source/queries.
catalog.json SHA256 c203b924a4cc88a568b453c282af0ea85c4415ecbd06ac547c9b3c3ea604c428
spill_receipt.json SHA256 f46351dc038815c0af509493ff7b23e385fa7b851c349e6129722ea3e96fc66e
queries/receipt.json SHA256 818fee0542cd560bdc30f155f716b7d800613531a3dba632852dd468bf23877d

## Remaining gate for upstream promotion

The previous VeriISLE SAT counterexamples are not discharged by this independent model: connect exact producer physical-register guarantee and full-width transport to the consumer in the verifier, without globally constraining arbitrary narrow values. Register allocator checker and finite pressure tests are not a general proof. Do not broaden to unrelated producers. No robust speed benefit, no arbitrary live-flags/memory or full compiler refinement, no upstream submission. Keep draft and preserve evidence. Next: determine whether upstream's existing value32_zeros_upper32 convention can express a producer-scoped fact with a sound verifier bridge, and establish representative workload reachability/profitability before promoting.
