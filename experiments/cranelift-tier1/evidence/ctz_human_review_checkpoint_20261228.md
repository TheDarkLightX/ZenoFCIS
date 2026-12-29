# CTZ16 zero-extension: human pre-submission review checkpoint (2026-12-28)

This is a private/experimental handoff, not an upstream PR description or authorization to submit. The existing research draft #197 spans 167 files and 206 commits and is titled for bitselect; do not submit that entire branch. Review only the three-file CTZ patch, whose exact qualified blob is `7a173d786b986b40954a028d6a03eb3add842ca8`:
https://github.com/TheDarkLightX/ZenoFCIS/blob/ffdb83e8a9e1eb0096e8b9b8990d909d864ac91c/experiments/cranelift-tier1/evidence/ctz-extend-generic-only-20261222.patch

## Fresh checks
- ZenoFCIS main `d490124fd4bdff63bc2130d4129adfa181eff3f5`; the machine-code, ZAL machine-code and proof-composition branch heads are ancestors. All three jobs of https://github.com/TheDarkLightX/ZenoFCIS/actions/runs/47452086118 remain successful (historical execution, not a new run).
- Wasmtime observed main `85de7f208d80ddbce37ae7457bd836ed88af250c`, one commit ahead of tested `2984ebe33cde25d67ea118063785fd101690c13b`, no Cranelift codegen/ISLE file changes in that comparison. Current lower.isle and inst.isle blobs equal qualified `37d2e37dfb889bc606d1bd92d3e7e96f14c59a13` and `8138d3b741ad089c842889745bd0b17e8f9e6582`.
- Retrieved patch and current lower.isle; old hunk context matches exactly once. This is a text-context check, not a fresh git apply or compilation.
- Independently evaluated all 66 literal runtime assertions from the patch using a low-bit scanning integer oracle (direct CTZ and multi-use expression); 66/66 agree. Not compiler execution.
- Reaggregated the existing 52-row receipt: all 52 patched/diagnostic text hashes agree, 20 smaller and 32 equal; 5,505,024 previously recorded native calls. Generic non-BMI1 624 -> 434 bytes, APX non-BMI1 522 -> 358, BMI1 914 -> 914. These are sums over selected configurations, not workload frequency-weighted estimates. No speed claim.
- CI https://github.com/TheDarkLightX/ZenoFCIS/actions/runs/52265251511 and https://github.com/TheDarkLightX/ZenoFCIS/actions/runs/52325225361 still report success. No new CI launched.

## Review questions for the human contributor
1. Why does setting bit 16 ensure the source is nonzero and make arbitrary upper physical register bits irrelevant? For nonzero low16 the least set bit is below 16; for zero low16 the least set bit is exactly 16. The destination is written at 32 bits and zero extends to 64. Unsigned bit-pattern interpretation; no arithmetic overflow or poison assumption in this value contract.
2. Why is the change restricted to unique/sinkable CTZ feeding i64 uextend and BMI1 disabled? Review the actual guard behavior and rule priority; preserve multi-use fallback and BMI1 path.
3. Why does the register-only argument not authorize a wider memory read? Review operand constructors, register allocation, flag lifetimes and the guard-page and overflow-select contexts. Flags are not preserved by the value-level proof. The existing supplemental VeriISLE proof is conditional, and exact emitted-byte equality on 52 cases is not a universal refinement theorem.
4. Why code size rather than speed? Timing was inconclusive; do not claim throughput, APX native execution, whole-application savings, or global optimality.
5. Review both filetests and the production patch personally. Consider whether the exact-output test is appropriately narrow and whether the patch is maintainable. Write the upstream explanation in your own words under the Bytecode Alliance AI policy: https://github.com/bytecodealliance/governance/blob/main/AI_TOOL_POLICY.md.

## Resume
The connected GitHub lookup of TheDarkLightX/wasmtime again returned 404. A fork with access plus human review is needed before any upstream review request. No upstream action, main changes, fresh synthesis, compiler execution or new proof claimed here. Do not rerun unchanged matrices just to generate activity. Once human review and fork access are available, prepare a clean branch based on then-current upstream, apply only the three-file patch, rerun relevant tests and verify current source pins before submission.
