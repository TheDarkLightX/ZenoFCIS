# CTZ same-address timing — 2026-12-21

Research checkpoint only; no main changes or upstream submission.

## Pins
- ZenoFCIS main d490124fd4bdff63bc2130d4129adfa181eff3f5; experiment parent 8e07a7ae6a9119c05cf281d6b0ad5757ab9d37ce.
- Actual compiler build upstream 55577231da9fd3af128b3def10de515a8bdf9645, candidate source bd2182490b3728940f583f261e720ef8ab5dd08b; CI 50769096597 / job 156667044136 success. Original artifact SHA256 22b2bcf1d9e6ac1df5ff107f07fe4c277df4b67b54ccca582f133ecddf866719.
- Current Wasmtime main ff72488937dc00d81532de88ff1d560e42a5c888, one commit after e7a51850c3c3d910dcf01fe5a48ea235428a1bb4, only Winch and exception tests changed. x64 lower.isle and inst.isle blobs remain 751aabeec52cafed96c027a9db3aaf122d975b8d and 8138d3b741ad089c842889745bd0b17e8f9e6582. No new compiler build.
- Relevant WIP machine-code and ZAL machine-code branches plus proof-carrying composition are ancestors of main; contract-guided branch diverged 25 ahead / 1424 behind. Current main palette, sequence rewrite and catalogue source inspected, prior bounded search evidence not rerun. No new SMT claim.

## Method and receipts
Both passes independently verified all 40 compiler objects by object SHA, objcopy .text, raw SHA and absence of relocations (readelf). Both policies emit identical bytes, hence deduplicated to 10 pairs. Copy exact bodies alternately to the same virtual entry address in one anonymous page (RW then RX, never RWX, byte match after install); offsets 0,32,57 from page start, 16,384 warmup calls per install excluded from timing. AMD EPYC 9V74 VM, CPU 0, GCC 14.2.0. 4096 rows per distribution, uniform and balanced logical CTZ values; upper bits and additional operands sampled. 60 rows per pass, randomized context order, balanced randomized A/B first order, thread CPU and raw wall, individual Python oracle checks plus checksum. Pass 1 seed 0xC7212028, 16 pairs x 262144 calls per sample; pass 2 seed 0xC7212029, 20 pairs x 1048576 calls per sample. 983040 total individual oracle calls, all pass; 3019898880 timed calls (not distinct correctness inputs).
Artifact ctz-same-address-20261221.zip SHA256 0a7a47136978e4ba84fc7c142981d9d233858a7140a2f2a7f63f1cc1a6af7527; integrity checked. Attached to chat, not uploaded as archive to GitHub. Contains original archive, bench.c, replay.py, replay-long.py, raw JSON receipts, timing logs. Run python replay.py <original archive> <output JSON> and replay-long.py likewise, beside bench.c.
SHA256: bench.c 1fb98fc7199321de8f9a594be317e9688b41eb1f1fc45cf4dfb273af9b8622cf; replay.py 4a0e40b75b5c642d612fdb1ed3a972fae8f04736f01034a4e8591c830b61e75b; replay-long.py 9d4faf10b2543365b45a3e30e834ff00d4ea10f2567f7e7b550a87b91a649b38; receipt.json 416f1952fc47c7feef9cd795fad868ae8e0500cea9a0a0c23473c7838f187cd8; receipt-long.json 831176be02d4ddbabebd27c45e558e6a362834929c72f566b102924d3c0c216e.

## Results
Median of paired CPU-time medians (range across rows, not a confidence interval):
| Group | Pass 1 | Pass 2 |
|---|---|---|
| Changed (36 rows) | 1.01769 (0.57926–1.78822) | 1.02206 (0.77719–1.37523) |
| Byte-identical controls (24 rows) | 0.99047 (0.58344–1.43517) | 1.04791 (0.80760–1.17265) |
| Generic direct (6 rows) | 1.06263 | 1.2036 |
| BMI1 direct (6 rows) | 1.08126 | 0.9873 |
| Generic pair (6 rows) | 0.96283 | 1.0645 |
| BMI1 pair (6 rows) | 0.85854 | 0.9018 |
| Generic pressure (6 rows) | 1.21079 | 1.0409 |
| BMI1 pressure (6 rows) | 1.00778 | 1.0096 |

Same virtual addresses do not eliminate timing confounding: identical controls show substantial variation. BMI1 pair median below 1 in both passes is an actionable performance risk, not an established regression. Do not claim speedup or non-regression. Preserve independently qualified sizes, no larger contexts observed. The earlier isolated speedups are not representative full-function results.

## Reachability: new source evidence
Wasm translator at current upstream crates/cranelift/src/translate/code_translator.rs:1078 (blob 2ed7b84608e263a555f6b3b2ff65de6f1facd03c) translates only I32Ctz/I64Ctz directly. The experimental rule is specifically unique-use i16 ctz then uextend.i64. Wasm CTZ counts cannot establish this exact pattern's frequency.
A better frontend to target is rustc_codegen_cranelift at c9046282d12adf36e04cd9f820eafe9582185fca, src/intrinsics/mod.rs:554–563 (blob 05d41dc509a77c97d2a5e85129dc08ae09c803ef): cttz emits ctz on loaded scalar then unsigned cast to I32. Current Cranelift opts/extends.isle:2–3 (blob 0e7cb007919dc5ea5b389a128cdcb3ee7e6aefb1) collapses chained uextend. Thus u16.trailing_zeros() as u64 is a plausible source-level route to the admitted pattern; no actual Rust compilation or application frequency established. The i16->i32 variant may be more relevant, but is not the qualified rule. Do not generalize its savings or assume it matches. Next: qualify frontend-emitted CLIF from real Rust code, compare i16->i32 and i16->i64 rules, report occurrence counts and costs, and isolate BMI1 pair regression risk before upstream. Do not resubmit mixed research PR; personal introduction / vouch and human review remain necessary, fork lookup 404. No new upstream PR.
