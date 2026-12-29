# Guarded CTZ==1: verification coverage gap and qualification checkpoint (2026-12-09)

## Pins and status
- ZenoFCIS main d490124fd4bdff63bc2130d4129adfa181eff3f5; machine-code qualification run 47452086118 all three jobs successful (checker-controls, rv64i-execution, registered-isa-kernels); main is four commits ahead of qualification pin 377a95c8476f6a0db36a048c1c5c877b97f5f6e6, changed files limited to machine-code.yml and two site files. Both machine-code WIP branches are ancestors of main.
- Wasmtime main b66d03eaff7fe193a764e0755aa0451dc69a24de, one commit ahead of verifier pin 9234802edc8eb05cfc74aa854cdb12cc02ca2367; changes C API only. x64 inst.isle blob 99e810e179372981c63fa48affb650023b5fb467.
- Existing draft research PR #197 (bitselect title; shared experimental branch, not an upstream CTZ PR). No upstream submission or merge.

## Exact guarded rule diagnostic
Run https://github.com/TheDarkLightX/ZenoFCIS/actions/runs/48408275592 job 148676482955 completed on Dec 9. Raw logs confirm:
- Upstream iadd positive control: 130 passed, zero failed/unknown/expansion errors.
- Exact guarded emit_cmp CTZ==1 candidate: zero passed, zero failed/unknown, one expansion error: unspecified model for GprMem32, binding b19.
- Incorrect immediate mutant: same expansion error, not rejected on semantic grounds.
- Diagnostic workflow green is not proof. Artifact 16337115671, reported zip SHA256 3a33cb41560970d3adc42bd7ad0ec0b4fe0f225f66c2ac1f1c779f8cf438ee83 (metadata only, not independently downloaded this run).
- No new axioms or specs. Upstream README explicitly acknowledges limited x64 coverage. Prior mid-end proof and native machine-code SMT receipts remain distinct; no compiler-level proof of the exact guarded rule.

## New real-code screen
Independently read archived hashbrown/leaf optimized CLIF corpus from run 47790843967. Archive SHA256 78f25d4b1fded2c42137e8458602f5bfa17d60a46d2e624f0a971476971fccf0; verified each of the 200 listed source hashes. Direct textual SSA CTZ assignments: 10; direct icmp eq against an iconst 1: 0 (all widths, both operand orders). This does not prove absence in other code or after alias/folding; no positive workload reachability for CTZ==1 established. The earlier narrow CTZ-extension application gains cannot be attributed to this candidate.

## Next executable experiment
Commit 029cb598eae01f91191925068c796aede316413f adds a 20-pair x64 A/B matrix at current Wasmtime pin: live source, loaded source, loaded-and-live source, loaded-and-shared-count, negative control; BMI1 on/off and speed/speed_and_size. Native finite tests, actual ELF symbol sizes, and a forked protected-page test to detect incorrectly narrowing a trapping i64 load to a 32-bit memory read. Execution not yet confirmed. Preserve fault outcomes, no throughput or formal proof claim. Resume this commit; do not duplicate. No local compiler rebuild possible in current sandbox (no cargo/network). Prior filetest and native receipts remain qualified in their scope.

Prioritize evidence of real-world frequency and exact load/flag/register correctness before considering submission. Missing verifier model is a coverage gap, not an equivalence counterexample. Do not introduce unconstrained memory semantics to make the proof green. Do not make upstream changes before human review and appropriate contributor permissions.
