# 2026-12-07: source-backed CTZ transport review and fused verifier probe; independent signed saturation replay

Resume experimental draft #197 on this branch, not a duplicate. Its original title/body describe the earlier native ZenoFCIS bitselect synthesis. No upstream submission or main mutation.

## Current pins and qualification

- ZenoFCIS main d490124fd4bdff63bc2130d4129adfa181eff3f5 unchanged. Machine-code qualification 47452086118 at 377a95c8476f6a0db36a048c1c5c877b97f5f6e6: all three jobs succeeded; checked job 145456181373 steps and actual logs. Both relevant 2.7 WIP branches are ancestors; contract-guided branch remains 25 commits diverged. Previous launch gate stands; original bitselect draft describes 511 proposals and two 13-byte candidates, not a global optimum.
- New Wasmtime main 2788fcbb17a2fdc689e6aa139cda251323536a14, 13 commits after 26f6ca575e955db17e8fe574fad5ac5be5fcb326. x64 inst.isle blob unchanged 99e810e179372981c63fa48affb650023b5fb467; lower.isle blob now e4ce4606ee58f20b53359ef06022add5c1715e76. Narrow CTZ/do_ctz and uextend bodies inspected at new pin; new compiler measurements not yet established. Prior corrected hashbrown 36/36 success reconfirmed at old pin, not carried forward as newly executed.
- Existing verifier obstacle: prelude_lower.isle put_in_regs uses conv_to 128 arg, and does not tie arbitrary padding to its originating producer. See previous diagnostic 47424601858. Do not constrain all narrow values.

## Static source support for the transport premise

The actual implementation provides more than a conjecture about individual move widths:
- machinst/lower.rs blob e152cdcb6bd3d2679a2a9d6dcf7fc181b6f65aab lines 1741ff: put_value_in_regs obtains self.value_regs[val], checks validity, increments use count; lines 952ff alias each lowering result's destination virtual register to the returned temporary.
- machinst/vcode.rs blob 57f47f9b09e6ad9a69ebb6d34f31897f858748a5 lines 1112-1140: allocator Edit::Move dispatches to canonical class-width register move, spill, or reload; stack-to-stack edits are rejected.
- machinst/abi.rs blob 8584e4a29b7ff58e0ae511498f349ff12dbbda19 lines 2605-2625: spill/reload use canonical register-class type, then gen_store_stack/gen_load_stack.
- isa/x64/inst/mod.rs blob f6e72f91fa3157fc7cebb63521adf7ea83f75f53 lines 1421ff,1495ff: integer move is movq_mr; canonical Int is I64.
- isa/x64/abi.rs blob 8142f1d9c7ab0eebabfc3ec8fb6d6b21e1d152f4 lines 455-478: stack integer loads are full 64 bits, stores use Inst::store with canonical type.
- machinst/compile.rs blob 4d1a0a8fcf0a88b1e71ee1b4a2fe845e743be02b lines 83ff: optional regalloc2 symbolic checker verifies allocation before emission.

This establishes source support for full-width allocation edit operations. It is not a general theorem of correct SSA value identity, aliasing, allocation, spills, or emission. Existing fixture symbolic checks remain restricted. A producer-linked verifier bridge must establish that the exact CTZ definition reaches the reused value, never arbitrary phi or call result.

## Distinct verifier experiment

Commit 26aacba11df9ad0a1734a8de9eb6173aaef25bec adds .github/workflows/tier1-ctz-fused-veriisle-20261207.yml, confirmed run [47925371087](https://github.com/TheDarkLightX/ZenoFCIS/actions/runs/47925371087) in progress, both checkout steps succeeded. No results yet.

At current Wasmtime pin compare known iadd verifier control, existing i32 add/uextend reuse precedent, narrow i16 CTZ/uextend reuse, and explicit fused i16->i64 OR-with-stop-bit plus BSF/TZCNT, each with a wrong-sentinel mutant. Fused experiment computes result directly from original input rather than requiring high bits of a previous SSA result. No new global padding or helper spec; no missing-spec exclusions. Must have nonzero applicable cases, no failures/unknown/expansion errors and mutant rejected with actual counterexample before calling fused variant verified. Even a pass would not verify reuse rule. Possible extra recomputation with live CTZ users and cost regressions; require separate compiler A/B if viable. Existing extension-only candidate remains incumbent.

## Independent native and QF_BV replay: signed saturation

Fetched exact current-main source JSONs below. Current library test asserts at least 12 entries and explicitly checks dominated cases. The earlier 10/10 and 27 vs 31 reports are not reproduced as such. Instead independently decoded and executed these three concrete current library entries (each includes RET in byte count, instruction count excludes RET). No Cranelift cost or speed claim. All are proposal route, two smaller entries labeled LLM-proposed, not native synthesis.

| Entry | Git blob | Bytes | Instructions | SHA256 machine body |
|---|---|---:|---:|---|
| signed-saturating-add-x86 | fc5d02c808c493d130e3b9cd958a2182b5ba33ca |31|7|214c51e666af6d4b9370537a3a66f1a40035c3bbb0b0d3ed3430b721afd25c15|
| signed-saturating-add-adc-x86 |9cf5ddd56a177f3ec11fdd033af25190a98cb02c|22|6|823ee5322b076a7b0a04997c0b1404e33645d58b29822a5d76cd58efad4b6425|
| signed-saturating-add-sbb-x86 |17d17491d204416e8cdc5f175db8f68741b5f1d8|25|5|4ecce50a68501078d5f6726cac939c8267afa384524328a7a7d1ccd7b6bbcb34|

Source path test-data/machine-code/kernels/<entry>.json. Exact code hex respectively:
- 4889fa48c1fa3f48b9ffffffffffffff7f4831ca4889f84801f0480f40c2c3
- 4883c8ff48d1e84839f84883d0004801f7480f41c7c3
- 48b800000000000000804839c74883d8004801f7480f41c7c3

Executed Python 3 using libz3.so.4 4.13.3.0 and GNU objdump 2.44; Intel Xeon Platinum 8370C, Linux x86-64. Native calls via SysV signed i64 ctypes function after RW->RX protection transition, independent Python arbitrary precision clamp. 131,681 vectors per body (edge Cartesian product, 100,000 seeded random pairs and feasible boundary-straddling pairs), 395,043 correct calls with no mismatches; three actual native CMOV condition-flip mutants each failed 121,641/131,681 calls. No exhaustive 128-bit native domain claim.

Independent SMT model compares each machine expression against signed 65-bit exact addition clamped to signed 64-bit bounds, not the ZenoFCIS output-expression oracle. Three UNSAT, three CMOV condition-flip SAT, no unknown. Machine model: sum modular 64 bits, overflow iff operand signs equal and differ from sum sign. Baseline saturation bound = arithmetic shift x by 63 XOR INT64_MAX; ADC bound = INT64_MAX + unsigned CF(INT64_MAX < x), SBB bound = INT64_MIN - unsigned CF(x < INT64_MIN). On OF choose bound, else sum. OR with -1 makes ADC path independent of initial RAX, scratch registers caller-saved; live flags not admitted, no data memory, valid SysV return stack. No proof of independent decoder implementation or compiler refinement, no global optimum. Actual machine bodies manually inspected as well as mnemonic counts checked. The 22-byte body uses one fewer instruction than baseline; 25-byte body uses two fewer. Different objectives; neither dominates the other. No throughput assertion.

Downloadable replay archive zenofcis-satadd-replay-20261207.zip SHA256 d2313b77286db2ef8ee2cebbef48f1ee0a9f02147393152a34eacad224f1d320; replay.py SHA256 6f9b16b345e55732b673d875ac8b43ee7f13b2cba7c1a551441edc5e29154e25, receipt.json SHA256 710f2f07a2613148f45ff8f647bbc88ea167b3b2bf8e666215905d65724d1056. Contains code, disassembly, SMT-LIB, native counts and hashes. Run sha256sum -c SHA256SUMS and python3 replay.py. Local environment has no Cargo and cannot resolve github.com; compiler/VeriISLE execution delegated to pinned repository CI, not claimed complete. Resume by reading new job and summary before another experiment.
