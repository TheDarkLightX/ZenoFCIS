# Narrow CTZ pivot — 2026-11-29

Resume existing research draft #197 on research/tier1-bitselect-x64-20261123, not a new upstream PR. Previous CLZ negative profitability checkpoint 9f7b4b3aee40f061d7c847a9d4693ec0c2e384a3 remains binding. Rechecked main listing 4160086fb9d19f3ebe25047e69b1caa467aa74fd, 2.7 machine-code source 3267216ee68bed6eeb541ef5e20dc3fa1e599b98 and ZAL integration 47470843f69a8cfe5b8555818170d0a77da01955 docs; prior bitselect run 45365538489 job successful. The registered palette does not cover BSF/BTS, so the new search is an independent portable enumeration, not native ZenoFCIS synthesis.

## Source and discovery

Upstream b738a89287bb78e51c06ac9624014bbda3c1429f, lower.isle blob 545c79528cbb10fb1280623f23f53880b9762e49; inst.isle defines x64_bsf and bsf_or_else, filetests/isa/x64/ctz.clif confirms emitted narrow baseline. Current narrow CTZ zero extends then ORs a stop bit then calls do_ctz, which for non-BMI1 emits a zero-case CMOV despite the stop bit. For arbitrary 32-bit x, logical width n=8 or 16, y=x OR 2^n has a lowest set bit at or below n. Its index equals CTZ of the low n bits (with zero mapped to n). Upper input bits need not be zero, so the extension, fallback immediate, and CMOV are redundant. BSF zero destination undefined is unreachable; flags dead, no memory effects or overflow; TZCNT alternatives require BMI1 in the tested contract.

## Executed independent screen

768 candidates over extension (none/zero/sign), one-bit sentinel location (0..31), scan (BSF/TZCNT) and repair (yes/no). Exact least-bit quotient includes top logical bit independently because of sign extension and lowest high set bit. 400 representative inputs for i8, 544 for i16. 24 passed: exactly sentinel n, all extensions/scans/repair variants; no global grammar optimum claim. Two QF_BV value-model formulas using arbitrary 32-bit x proved UNSAT in libz3 4.13.3.0; two off-by-one sentinel mutants SAT. The same model applies to BTS setting the bit. No full ISA/ABI/VeriISLE proof.

GCC 14.2.0 fixed-register assembled functions on AMD EPYC 9V74. Baseline transcribed from pinned upstream filetest, framing omitted; all sizes include RET. 7,237,824 native return checks across 12 correct functions, every logical low input crossed with high zero, all-one and each singleton, plus 10k random full words per body; no mismatches; both native mutants rejected. 14 unique body SHA256 identities including 2 mutants. Native tests not exhaustive over all 32-bit words.

| Width | original generic | OR+BSF | BTS+BSF | original BMI1 | OR+TZCNT | BTS+TZCNT |
|---|---:|---:|---:|---:|---:|---:|
| i8 |22|10|8|15|11|9|
| i16 |21|10|8|14|11|9|

Cost is assembled fixed ABI bytes, not newly compiler-emitted sizes, throughput or CLIF cost. Preserve BMI1 unchanged initially, and do not expand scope to BTS until OR candidate qualifies.

## Next checkpoint

Committed .github/workflows/tier1-narrow-ctz-20261129.yml at ebcd5a3e4f071a3911d8bfdf7294a4b709eae652, pinned source and new high-priority generic-only ISLE rule. Workflow builds baseline/candidate, checks actual object sizes and disassembly, native plain/live/memory fixtures, narrow dirty upper bits, wide and BMI1 identical-byte controls. Execution not yet confirmed. Next: fetch results, address any ISLE type/emission errors, confirm safe load width, run actual upstream filetests and cross-CPU timing/workload reachability before deciding upstream submission. Do not repeat CLZ trials.

Replay attachment ctz-narrow-replay-20261129.zip SHA256 d50e3f4a94f34907bc91c83457ac530b360ae03f75045ca8f743d756f9823846. Includes replay.py SHA256 2e3d773466a399ea61fcc059a87b883a60cc6711c3fa314e32eb7e24cdaa50c1, receipt.json SHA256 58f3d1d2a93e502bf9f4c16f858f0ca438f2ad29437919fb723601d47dc22255, kernels.s SHA256 c816bc42f4c43b19ca93e20ff0b08a2826525ecb995993b11b7e995a0f7fb703, disassembly and four SMT-LIB formulas. No main mutation, upstream submission, or new native ZenoFCIS execution claimed.
