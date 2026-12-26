# CLZ compiler-loop A/B/C qualification — 2026-11-28

Resume existing draft #197; no upstream submission. Read-only source inspection: ZenoFCIS main 4160086fb9d19f3ebe25047e69b1caa467aa74fd, research head b6644c23b455171aec6b69ee4133af06719c1f39; Wasmtime main remains b738a89287bb78e51c06ac9624014bbda3c1429f, lower.isle blob 545c79528cbb10fb1280623f23f53880b9762e49. Existing bounded machine synthesis gate is evidenced by bitselect draft; CLZ candidates are independent/human-proposed, not native ZenoFCIS BSR synthesis.

Both pending compiler-loop runs completed successfully. A/B run 46130416457 (a80227ba83c2c7a1ff69cb842873f7ac32367ff0), artifact 15257516996, independently downloaded SHA256 2d8f9b1f82f94c5c2a4339fa05b42f049db89bd1436bb1ba083782351b1a9139. A/B/C run 46130507017 (b9c8271e48ebb2baa50b6b6eda3c5b6766b3b1f5), artifact 15257482965, independently downloaded SHA256 3928d395f00ff334062ccdd531e90dba71a0783db5757b7a4ed642cab0bfbb9d. Both runner CPUs AMD EPYC 7763. XOR patch SHA256 4660b63ade3d188b47c1dac5a420072922cbdf68055b6674090d4d6652d9fab3; swap patch 776b25de924e72209d8297798eb221b851ebf35cda572d1575ed511bfcff5334.

## Actual compiler loop costs

Four CLZ per iteration; two optimization modes (identical symbol sizes); LZCNT disabled. Positive iteration count, accessible nonconcurrent input array, modular accumulation. Sizes include loop and ABI frame, not whole Wasmtime module size.

| width / mode | baseline bytes | XOR | reversed CMOV |
|---|---:|---:|---:|
| i32 independent | 180 | 155 | 155 |
| i32 dependent | 141 | 115 | 115 |
| i64 independent | 194 | 163 | 164 |
| i64 dependent | 150 | 122 | 118 |
| total including both opt settings | 1330 | 1110 | 1104 |

Instruction totals 344 / 312 / 312. Both variants 8/8 smaller than baseline; both have 8/8 identical LZCNT control body hashes. i32 is same implementation for both variants. Disassembly: i64 independent loops in all three variants tie BSR destination to its freshly loaded source; reversed CMOV uses sentinel register as result, but not cheaper than XOR in this case (164 vs 163 B). In dependent loop reversed CMOV ties BSR to input and uses eax for result, whereas XOR reuses rax for BSR destination. This explains why the hand-assembled single-register screen cannot predict actual compiler timing directly.

## Verification and performance

CI A/B/C 48 objects, 960 native oracle calls. Fresh independent replay: re-disassembled all 48 objects and checked actual instruction bytes and counts against catalog SHA256, relinked using GCC 14.2.0 and executed 128 new seeded oracle cases per object (6144 total), zero mismatches. Includes zero, all ones, single-bit inputs, variable widths and both LZCNT states. No new SMT proof or full loop/ISA/ABI refinement claimed; previous narrow-patch local decoded equivalence proofs apply only to those earlier fixtures; reversed CMOV quotient proof remains conditional on ZF and arbitrary zero destination being discarded; flags/scratch dead. Memory access and loop bounds are assumed valid.

A/B/C CI 768 randomized paired blocks across two library orders, 1,048,576 CLZ operations per variant/block. Median elapsed time changes vs baseline, independent i32 XOR -10.48..-10.18%, swap -10.52..-10.09%; i64 XOR -8.04..-7.78%, swap -2.75..-2.45%. All independent bootstrap intervals exclude zero. All dependent intervals include zero. Independent replay AMD EPYC 9V74 (single pinned CPU, one load order, randomized variant order, 320 blocks): i32 XOR -15.56/-10.51%, swap -13.54/-12.04%; i64 XOR -15.07/-14.04%, swap -13.88/-15.95% (speed/speed_and_size); all independent intervals exclude zero, all dependent intervals include zero. Virtualized wall-clock screening, not universal throughput; no Intel replay in current AMD environment. This falsifies universal reversed-CMOV dominance: CI XOR clearly faster in i64 independent loops, swap smaller in dependent loops; prefer narrow XOR for further speed qualification, keep swap as distinct Pareto candidate. Intel earlier single-register regression still unresolved for actual compiler loops. Prior whole-module savings unestablished and no new real-app runtime claim.

Independent replay bundle clz-compiler-loop-independent-20261128.zip SHA256 973bf23bb2379e4f1ecbca44d04175e68df7b15aed4146035b8acc92197f1491; contains exact objects, independent_replay.py, independent_receipt.json, CI timing files, patches, disassembly, catalog, fixtures and source pins. Replay command python independent_replay.py after extraction, requires x86-64 with LZCNT and GCC/objdump, no compiler rebuild required. Next: run the same actual object catalog on Intel, not another hand-assembled variant; if qualifying, settle whether XOR or swap merits upstream, update expected assembly filetests only after review, and qualify exact selected patch against workload and appropriate verifier. No main mutation, upstream PR or merge.