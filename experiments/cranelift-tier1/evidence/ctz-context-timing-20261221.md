# CTZ context timing — 2026-12-21
Research checkpoint only. No upstream submission, no main mutation, no new synthesis or SMT claim.

## Pins and artifact
- ZenoFCIS main d490124fd4bdff63bc2130d4129adfa181eff3f5.
- Existing experiment branch parent b01b9621b9c86bea5115f619f3fe8be86e99dee0; candidate source pin bd2182490b3728940f583f261e720ef8ab5dd08b.
- Actual compiled upstream pin 55577231da9fd3af128b3def10de515a8bdf9645, CI run 50769096597 / job 156667044136. Original archive ctz-context-20261221.zip SHA256 22b2bcf1d9e6ac1df5ff107f07fe4c277df4b67b54ccca582f133ecddf866719, 327 members.
- Current upstream e7a51850c3c3d910dcf01fe5a48ea235428a1bb4 is five commits ahead, no cranelift paths in compare. lower.isle blob 751aabeec52cafed96c027a9db3aaf122d975b8d, inst.isle blob 8138d3b741ad089c842889745bd0b17e8f9e6582. Not rebuilt at new pin.
- Attached reproducibility bundle ctz-context-timing-20261221.zip SHA256 58a56a3157725899e0763d3ac74ea7aedcfb1860fef10606fb7223b7c2e2c776 includes original archive, C harness, Python drivers, raw paired results and logs. Bundle was checked with unzip -t; not itself uploaded to GitHub.
- bench.c SHA256 1fb98fc7199321de8f9a594be317e9688b41eb1f1fc45cf4dfb273af9b8622cf; replay.py 4505c966f121ae69da49a0faa88893bd166e825f8a4c267405736a7f21ffffd1; replay-long.py 464f03dad7f0c80d7ea50e26d66b3c24f1c9df2b849deec5e906d1c34adcfe6a; receipt.json 25cb3fc686830e71b91c3dea04eb72dd04f6fc837103d12cc47cd00641f6f886; receipt-long.json 579bd1f9a2f2e821c1a4b9ca763e75ccd230ef79e1665af15a9ab280b0f34711.

## Method
Run python replay.py <original archive> <receipt> and replay-long.py likewise, beside bench.c. Linux x86-64, virtualized AMD EPYC 9V74, affinity CPU 0, GCC 14.2.0. Independently extract .text from each of 40 original objects, match expected SHA256, rename %ctz_ctx symbol, relink, match actual loaded executable bytes. All function entry addresses mod64 were 57; same within and across modes. No body rewriting. Five CLIF contexts, generic/BMI1, speed/speed_and_size, two input distributions (uniform and balanced across 17 logical CTZ values). 4096 input rows repeated, upper bits and other operands sampled. Independently check each of 4096 rows against a Python oracle for every object and distribution, then compare each timed run checksum with oracle checksum. C function pointer calls in loop, wall and thread CPU timers, balanced randomized baseline-first/patched-first, warmups. Pass 1 seed 0xC7212026, 24 pairs per configuration/distribution, 524288 calls/sample. Pass 2 seed 0xC7212027, shuffled configuration order, 16 pairs, 2097152 calls/sample. Both completed. 655360 individual oracle comparisons, no mismatch; 3690987520 timed calls excluding warmups. Repeated calls are not distinct correctness inputs.

## Results
The 20 compiler comparisons are only 10 distinct baseline/patched executable byte pairs: both optimization policies generate identical bytes for every case/feature. 8/20 comparisons are unchanged (live input and shared count), 12 smaller, none larger. Retain 984 -> 806 aggregate bytes; do not claim application savings.
| Group | pass 1 median of paired medians (range) | pass 2 median of paired medians (range) |
|---|---|---|
| Changed bodies, 24 rows incl. both modes/distributions | 0.99625 (0.90998–1.38505), 290/576 trial wins | 1.00333 (0.96678–1.35579), 224/384 wins |
| Byte-identical controls, 16 rows | 1.00358 (0.93705–1.06714), 196/384 wins | 1.00410 (0.93853–1.04681), 137/256 wins |

Generic pair uniform speed_and_size: 1.385x (24/24) then 1.356x (15/16); same-byte speed mode 0.930x then 1.007x. This cannot be attributed to policy or sequence alone. Placement beyond mod64, branch prediction, VM noise, and harness overhead remain possible confounds. Direct speed BMI1 balanced: 0.937x then 0.983x. Do not claim a robust regression or improvement. Prior 2–3.5x isolated body speedups are not replicated as full-call speedups. The smaller emitted bytes remain valid, and full-call throughput remains inconclusive.
## Next gate
Do not add more duplicate timing claims. Use controlled placement (same virtual function address for alternating bodies or matched address sweeps, appropriate executable-memory safety) and independent workload reachability; then evaluate in actual Wasm/CLIF application contexts, measuring frequency, code size, throughput, and no-regression evidence. A focused CTZ-only patch separate from the mixed research draft is preferable after human review. VeriISLE refinement coverage remains incomplete; tests and previous model-conditional equivalence are not full compiler proof. Contributor introduction and personal review required; no accessible user Wasmtime fork found. No new upstream PR. Both main branches untouched.
