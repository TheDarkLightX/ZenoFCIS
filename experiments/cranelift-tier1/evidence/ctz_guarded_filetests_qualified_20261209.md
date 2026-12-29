# Guarded CTZ-one: upstream filetests — 2026-12-09

Continue from 9cf1aae7b631d334a043f119498622b545cc4546 (deduplicated object and SMT catalog). Existing ZenoFCIS draft #197 is research-only, not a Wasmtime PR. Do not duplicate or submit speculative PRs.

## Pins and executable evidence
- ZenoFCIS main d490124fd4bdff63bc2130d4129adfa181eff3f5 unchanged. Rechecked both 2.7 machine-code WIP branches are ancestors (behind=0). Rechecked machine-search and compiler-verifier jobs in run 48169217295, both success, and guarded contexts run 48272982968, success. No new machine search this run; use the prior bounded grammar receipt. Unrelated main CI failures security-hotspots/adopter-acceptance, miri cancelled.
- Filetests run https://github.com/TheDarkLightX/ZenoFCIS/actions/runs/48335651128, workflow commit 3a7f562280686b3c9d08769c4885951dc6e49087, job 148415830502 completed success at 2026-12-09 15:25 UTC. Wasmtime checkout 1c1d240c14b4751b1eb0574163919a8745177428; source blob 99e810e179372981c63fa48affb650023b5fb467. Rust 1.98.0. Builds baseline and patched using locked cargo.
- Artifact https://github.com/TheDarkLightX/ZenoFCIS/actions/runs/48335651128/artifacts/16300817116 downloaded and independently audited locally: 7214 bytes, 24 entries, CRC pass, SHA256 d7ca73d5bd50dfb80c7608370b8cf2da7e6c29d9b7c562d89cdd0d354a06a521 exact match. Candidate patch SHA256 da069609abbf7239c3a660112f9817679d58182adde7abc9fbaf4275a4ab6fcd.
- Baseline/patched focused runtime/interpreter filetest 1/1 exit 0 each; upstream x64 226 filetests exit 0 each; upstream runtests 424 filetests exit 0 each. Both baseline codegen files intentionally fail on missing andl (exit 1, two failures); both patched codegen files pass (exit 0). Counts are filetests reported by clif-util, not individual native calls. Locally checked all 50 unique run directives against independent bit-by-bit CTZ oracle, including CTZ(0)=64 and high-bit inputs, all expected values match. No independent rebuild or compiler execution this run.
- Exact tested rule:
```
(rule tier1_ctz_eq_one_guarded 7 (emit_cmp (IntCC.Equal) count @ (ctz $I64 x) (u64_from_iconst 1))
      (if-let _ (is_sinkable_inst count))
      (CondResult.CC (x64_cmpl_mi_sxb (x64_andl_mi_sxb x 3) 2) (CC.Z)))
```
- Codegen filechecks test mnemonics only (not precise immediates or absence of extra instructions); previous independently audited object matrix supplies stronger but bounded evidence. No throughput or real application reachability claim.

## Fresh source and next diagnostic
Wasmtime current main 9234802edc8eb05cfc74aa854cdb12cc02ca2367, 12 commits ahead of measurement pin; x64 inst.isle exact same blob. VeriISLE explorer changed, so no assumption previous verifier results transfer to latest. Read current VeriISLE README: named rule verification seeds at rule root; x64 coverage explicitly incomplete. Current lower.isle routes scalar icmp via lower_cond_bool/emit_cmp; is_nonzero_cmp routes compares for branches via emit_cmp. is_sinkable_inst in machinst/isle.rs matches InputSourceInst::UniqueUse. No new assumptions. Need formal guarded-rule verification separate from previous mid-end proof.

Committed exact guarded rule, one-immediate mutant and existing upstream positive control diagnostic at 0057a25fccaf6cc2b30e17a090673b63e143c61b, fresh upstream pin above; run https://github.com/TheDarkLightX/ZenoFCIS/actions/runs/48408275592 observed in_progress. No result claimed. Explicit proof gate rejects missing stats, no applicable cases, expansion errors, unknown, or mutant not refuted. Workflow success alone is not proof. If root helper lacks specs, investigate actual supported rule-chain roots and specs; do not add unjustified axioms or remove guard in production. Prepare focused patch/filetests for human review if formal limitations remain; no upstream-facing PR until review/contributor eligibility and adequate evidence. TheDarkLightX/wasmtime repo lookup returned 404; not established whether an accessible fork exists elsewhere. No main change or merge.
