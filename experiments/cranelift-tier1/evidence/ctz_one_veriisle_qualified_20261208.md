# CTZ-one: named VeriISLE proof and mutant qualification — 2026-12-08

Continuation of e322a0334e6992cc8311c0f63255e681e2a49ea7. No main changes or upstream submission. Existing research draft #197 remains open (bitselect title; not a CTZ-specific upstream PR).

## Pins and fresh execution
- ZenoFCIS main d490124fd4bdff63bc2130d4129adfa181eff3f5. Both WIP branches are ancestors: machine-code 3267216ee68bed6eeb541ef5e20dc3fa1e599b98, ZAL-machine-code 47470843f69a8cfe5b8555818170d0a77da01955 (compare behind=0).
- Wasmtime measurement and proof pin 5fdd7a904a8bc40d1e37aec6f2bf7c7a532d70ea. Current upstream 1c1d240c14b4751b1eb0574163919a8745177428, 11 commits ahead; fetched icmp.isle blob a08e3d927b3db1e282d4239fda7bede8dee10fed identical to qualified source. No claim that newer compiler emitted identical bytes.
- Corrected CI https://github.com/TheDarkLightX/ZenoFCIS/actions/runs/48169217295 at workflow commit 3c055277021da0a904133d79e93d7db190b6de4a. Both jobs completed successfully. Machine job 147842309567: 433 proposals, 3 SMT checks (1 equivalent, 2 counterexamples), 280 concrete refutations, grammar exhausted, 0 unresolved, 0.310833 s, 15 bytes including RET. No global optimality or throughput claim.
- Machine artifact https://github.com/TheDarkLightX/ZenoFCIS/actions/runs/48169217295/artifacts/16220637257 SHA256 reported 67180b91b6c9fda205cc52c96662f795b82fcb06c0176098f9629e3c7e6f386a. Replayed code SHA256 c737d1089b568bbcaec6b06046f3999b432bcb51c459f7a7c8fe7ab19b0abcd0.
- Compiler job 147842310171 repeated 16 object builds and 5,402,880 native comparisons, 0 failures. BMI1 false 34->25 B / 11->9 instructions, BMI1 true 26->25 B / 9->9 instructions, both speed and speed_and_size. All four CTZ-two controls byte-identical. Compiler proof artifact https://github.com/TheDarkLightX/ZenoFCIS/actions/runs/48169217295/artifacts/16221746649 SHA256 reported 582b5c5e8b2d5873c61cc9975231340f1d34fd8ed2047e56a5341f503b250db5. Artifact digests from API/logs, not independent archive download in this run.
- Named VeriISLE command cargo run --locked -p cranelift-isle-veri --bin veri -- --name opt --rule tier1_ctz_eq_one --no-skip-todo --num-threads=3. Candidate applicable 1, passed 1, failed 0, unknown 0, expansion errors 0. Mutant (compare mask result with 1 instead of 2) applicable 1, passed 0, failed 1, unknown 0, expansion errors 0, failure #1222 instantiation 9. No verifier axioms added. This is a proof of the exact i64 mid-end rule under VeriISLE semantics, not whole-compiler refinement.

## Independent native mutant replay (local execution)
Assemble the following SysV x64 function with GNU assembler via gcc -c, extract .text with objcopy, and link into a shared library.
```asm
.intel_syntax noprefix
.text
.globl zeno_kernel
.type zeno_kernel,@function
zeno_kernel:
mov rax,rdi
and rax,3
cmp rax,2
sete al
ret
.size zeno_kernel,.-zeno_kernel
.section .note.GNU-stack,"",@progbits
```
Exact bytes 4889f84883e0034883f8020f94c0c3, SHA256 matches fresh CI. Mutant replaces immediate 2 with 1 (one byte changes), SHA256 645e1e5bd41e8d6dc9b2eabcf2842a105835103d12516bc7bc504b6fe3c8c2da. Executed each function on every low 16-bit value crossed with high 48-bit words 0, 0xffffffffffff, 0xdeadbeef1234, 0x123456789abc plus 10,000 random.Random(48169217295).getrandbits(64) samples. Direct repeated-division CTZ reference with CTZ(0)=64. 272,144 inputs, candidate zero mismatches, mutant 136,064 mismatches, first counterexample x=1 expected 0 actual 1. Native execution is finite testing, not 2^64 exhaustive execution; flags clobbered and not observed. Mathematical four-case low-bit partition covers all i64 words, no signedness/overflow/poison preconditions, output 0/1.

## Next experiment
Committed 38424d3571f2c5e6cbd15f6c75792aaa5f5fea86 on existing branch: .github/workflows/tier1-ctz-one-contexts-20261208.yml. Run https://github.com/TheDarkLightX/ZenoFCIS/actions/runs/48223354514 observed in_progress. Tests five contexts (single consumer, shared count, branch, shared count+branch, CTZ-two control) across x86_64 (BMI1 off/on), AArch64, RISC-V, s390x and two opt levels, expected 50 A/B pairs and 100 objects. x64 native checks, other architectures compile-only; ELF function symbol sizes (not throughput); record every regression rather than suppress. Current upstream pin, same rule blob. No execution results asserted yet. Need resolve any shared-use/cross-target regressions, add focused filetest and confirm maintainer contribution eligibility before an upstream-facing PR. Do not broaden to smaller widths absent additional proofs and measurements.

Launch gate satisfied; first contribution not yet submission-ready. Main push workflow list also includes unrelated security-hotspots and adopter-acceptance failures, miri cancelled; not claiming repository-wide green CI. CTZ rule proof does not repair those. No new PR; avoid duplicate or speculative submissions.
