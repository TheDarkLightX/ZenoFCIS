# Generic-only narrow CTZ qualification — 2026-12-22

Status: passed focused compiler-context gate; experimental, not approved for upstream submission. Resume here, not by duplicating earlier BMI1 investigations.

- ZenoFCIS main: d490124fd4bdff63bc2130d4129adfa181eff3f5; Wasmtime main and build source: ff72488937dc00d81532de88ff1d560e42a5c888.
- Candidate source: 62cdbb8d301bfb0d95330963aa3666cc9ec42f4c; workflow: 7725704e4ddeac3dfacb588b6ac1677a0ffe4604.
- [CI run](https://github.com/TheDarkLightX/ZenoFCIS/actions/runs/51094814765) completed successfully; [artifact](https://github.com/TheDarkLightX/ZenoFCIS/actions/runs/51094814765/artifacts/17560289974), SHA256 8f4ba8d4dfb229e890d5db1e6f734faac6266d82f7f42b23bf33b1b1b86acaa1, 156931 bytes, 266 members; expires 2027-01-21.
- Exact archived patch preserved at ctz-extend-generic-only-20261222.patch; Git blob 7a173d786b986b40954a028d6a03eb3add842ca8; SHA256 451cb61a088e6a4881b141f88306d511e46563fa283a988d4d2800659b7f9501. The Git blob was independently compared with the archive.
- Both locked clif-util builds, frozen generic precise-output test (baseline fails as expected), and targeted interpret/run, bitops, arithmetic and APX tests passed. Regalloc checker enabled for context compilation.

| Context | Generic baseline -> patched .text bytes | BMI1 baseline -> patched |
|---|---:|---:|
| direct | 35 -> 18 | 26 -> 26 |
| pair | 60 -> 33 | 52 -> 52 |
| pressure | 87 -> 72 | 79 -> 79 |
| live_input | 37 -> 37 | 28 -> 28 |
| shared_count | 49 -> 49 | 39 -> 39 |

Both speed and speed_and_size tested: 6 smaller, 14 byte-identical including all 10 BMI1 cases. Unweighted sum 984 -> 866 bytes, not an application size claim.

Independent replay on AMD EPYC 9V74: matched archive SHA256, ZIP integrity, per-row CLIF/object/library/text SHA256, independently extracted and renamed 40 objects, relinked with cc -shared -Wl,-z,noexecstack and checked loaded function bytes against exact .text. Reused previous independent audit with digest, patch filename, workflow pin and seed updated; seed 0xFC152228. Independently enumerated least set bit by scanning indices 0..15, returning 16 for zero. Each of 20 pairs exercised all 65536 first operand low-bit patterns; sampled upper-register bits and other arguments. 2,621,440 local native calls, zero mismatches; another 2,621,440 in CI, zero mismatches. No exhaustive joint-register/flag/compiler proof, throughput measurement or new synthesis.

Semantic argument: OR sets bit 16, so the 32-bit BSF operand cannot be zero. Bits above 16 cannot affect its least set bit; result is 0..16 and the 32-bit destination zero-extends to 64 bits. Unsigned count, no arithmetic overflow; machine flags are not part of the CLIF result, their integration/liveness still requires appropriate compiler validation. Rule requires sinkable count and has_bmi1=false. This is not a full VeriISLE refinement.

Gate status unchanged: historical machine qualification CI 47452086118 confirms bounded proposal/search, independent decode, second solver, ABI/flag tests, library cost replay and hard bounds; no new palette reproduction claim. Both machine-code WIP branches and proof composition branch ancestors of main; contract-guided research branch diverged, 25 ahead. Keep broader BMI1 candidate experimental.

Next: human reviews this small patch and independently authors contributor introduction; current fork lookup 404 and issue search for author TheDarkLightX empty. Upstream contribution policy requires review and approved contributor; do not submit automatically. If further technical work is warranted, qualify generic-only rule over existing real Rust/hashbrown cases or a narrower full-compiler verifier, not more redundant synthetic timing. Neither main modified; no upstream submission.
