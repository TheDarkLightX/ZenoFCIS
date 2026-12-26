# CTZ emitted-body replay — 2026-12-20

Continuation of 55033363e3d7f447643ab84d14be09d0369e9b76 and a6d9587ae5af7143d841b98c69f158a8c5730a76. Wasmtime main 150776ea0b44aca413f97aa259968c9c7da83649; ZenoFCIS main d490124fd4bdff63bc2130d4129adfa181eff3f5; qualification harness bd2182490b3728940f583f261e720ef8ab5dd08b. CI 50575154050 artifact 17344388989, archive SHA256 cf2035572637701e7e89ff4f1353b44daadbd2cea4481f85f3d83a17c38decf5. No new candidate or lowering.

## Executed experiment

AMD EPYC 9V74 KVM, logical CPU 0 pinned; GCC Debian 14.2.0-19. Independently extracted four .text sections from audited ELF objects with objcopy; matched archive and object/text hashes. Removed only the common 4-byte frame prologue 554889e5 and 5-byte epilogue 4889ec5dc3. Exact body bytes:
- baseline generic: 0fb7f781ce00000100bf10000000440fbcd6440f44d7490fb7c2
- candidate generic: 81cf000001000fbcc7
- baseline BMI1: 0fb7f781ce00000100f30fbcfe480fb7c7
- candidate BMI1: 81cf00000100f30fbcc7

Two modes, each using 32 exact unrolled copies per loop iteration. Chain uses mov rdi,rax to feed prior result, reset uses mov rdi,r8 for constant input. SysV function arguments seed in rdi, positive loop count in rsi; setup mov rcx,rsi; mov r8,rdi; mov rax,rdi. Align loop to 64 bytes. After 32 repetitions dec rcx; jnz loop; ret. Independently checked all 256 copies and common moves against linked executable section at aligned loop symbols. For every logical 16-bit input with one seeded random upper-register pattern, run each mode/function for one outer iteration, check final result against independent Python low16 CTZ oracle (zero returns 16). Chain expected result is 32 oracle applications; reset expected is one application. 524,288 final-result checks, zero mismatches; not individual intermediate checks or exhaustive physical-state proof.

32 randomized-order trials per mode, 100,000 outer iterations (3.2 million bodies) per function per trial. Four repeating logical seeds 0,1,0x8000,0x1234, random upper bits. Seed 20261220, Python Random. One warmup per mode/function. Thread CPU time and wall-clock elapsed both measured; each sample has one Python-to-native call, not one per body.

| Mode | Target | Median paired thread-time baseline/candidate | Range | Candidate faster | Median wall ratio |
|---|---|---:|---:|---:|---:|
| Chain | Generic | 2.5144 | 2.3431–3.5528 | 32/32 | 2.5146 |
| Chain | BMI1 | 1.9863 | 1.3976–3.1555 | 32/32 | 1.9866 |
| Reset | Generic | 2.5077 | 0.9713–4.7745 | 31/32 | 2.5087 |
| Reset | BMI1 | 1.9667 | 0.4009–3.7315 | 30/32 | 1.9670 |

Thread-time medians ns/body baseline -> candidate: chain generic 1.4054 -> 0.5590; chain BMI1 1.1222 -> 0.5717; reset generic 0.7016 -> 0.2773; reset BMI1 0.2884 -> 0.1482. Do not interpret as hardware cycles; VM timing and fixed register dependencies can distort results.

## Limits / next gate

This supports a favorable isolated hot-loop body result on this AMD VM, including BMI1, not a robust end-to-end throughput claim. Chain converges to the CTZ cycle; reset reuses the same registers, not a register-renamed independent-operand throughput benchmark. Common moves and loop remain measured. No new SMT or VeriISLE refinement, no compiler rebuild, no new Zeno search. Flags dead, modulo/unsigned low16 input; no memory or signed overflow obligation for this body; prior full function proofs and boundaries unchanged. Earlier whole-function timing remains inconclusive. Next: repeat with independent register allocation and representative multi-use CLIF workloads on controlled hardware; do not replace qualified patch on this evidence alone.

Reproduction package ctz-body-replay-20261220.zip SHA256 117ef442bb47b57ac529054e6e6fea964d4b4b51a247518e50a51b218e07ff48 (attached in research run). Contains exact replay.py, generated loops.S, linked ELF and disassembly, raw.csv, receipt.json, original CI archive and audit. Run python replay.py ctz-focused-150776ea-20261220.zip ctz-focused-150776ea-audit-20261220.json. Raw CSV SHA256 fd41c3e34cddadda4bb6b820e1267c5fbbb963513754f0e6d5cb70c64a9cca87; script SHA256 8223960bc3b10e21c0735f3fe1def1174b0990d3b0049d0df3d048e12c0498a7.

Main pins unchanged, machine-code WIPs and proof composition branch ancestors of main; contract-guided branch 25 commits ahead. Relevant CI still successful. Wasmtime fork returns 404; author introduction search empty; follow upstream human approval and review policy. No upstream submission.
