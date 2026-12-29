# Guarded CTZ==1: live-register and memory qualification (2026-12-10)

## Source and CI pins
- ZenoFCIS main d490124fd4bdff63bc2130d4129adfa181eff3f5 and Wasmtime main b66d03eaff7fe193a764e0755aa0451dc69a24de reconfirmed. x64 inst.isle blob 99e810e179372981c63fa48affb650023b5fb467.
- WIP machine-code and ZAL machine-code branches are ancestors of main (1387/1386 commits ahead, zero behind respectively). Prior machine-code qualification run 47452086118 all three jobs reconfirmed successful. No fresh synthesis required for this context test.
- Existing PR #197 is an open research draft, bitselect title, head research/tier1-bitselect-x64-20261123; not an upstream CTZ PR.

## Completed experiment
Workflow source commit 029cb598eae01f91191925068c796aede316413f, run https://github.com/TheDarkLightX/ZenoFCIS/actions/runs/48463984794 job 148871167703 success. Exact guarded emit_cmp rule; baseline/patched 5 contexts x 2 opt levels x 2 BMI1 configurations. 40 objects, 20 pairs, 8 smaller/12 equal-size/0 larger; sum ELF symbol bytes 684 -> 624 across artificial matrix (not an application footprint). 5,642,880 native checks in CI, 24 full-width boundary checks. Artifact https://github.com/TheDarkLightX/ZenoFCIS/actions/runs/48463984794/artifacts/16362343073; zip SHA256 67025702b6d1cbb2e123e3a90a954698b8a24ae6a567b1273203d0f4194f77ab independently matched.

Per context, repeated at both opt levels:
| Context | generic before -> after | BMI1 before -> after |
|---|---:|---:|
| liveinput | 38 -> 30 | 30 -> 30 |
| loaded | 37 -> 26 | 29 -> 26 |
| loaded_live | 41 -> 33 | 33 -> 33 |
| loaded_shared | 41 -> 41 | 33 -> 33 |
| CTZ==2 control | 34 -> 34 | 26 -> 26 |

## Independent local replay
Recomputed all 40 object SHA256 and ELF symbol sizes using local nm, extracted .text with objcopy, relinked all 40 objects with local gcc (did not use archived shared objects). Native execution against bit-by-bit CTZ oracle: 8,194,640 comparisons, zero mismatches. Per object: all low 16-bit patterns under three upper 48-bit patterns, 8192 fresh random 64-bit inputs, zero/all-ones and each single-bit input. Loaded cases use actual i64 memory; liveinput/loaded_live compare modular x+predicate; loaded_shared compare 2*ctz+predicate. Both configurations executed on BMI1-capable host.

For each of 24 loaded objects, accessible bytes 1 through 7 before a PROT_NONE page must fault; 168/168 expected faults, and 24/24 valid 8-byte boundary calls return expected result. Fork children isolate faults. Compiled volatile uint32_t load mutant faults with 1..3 accessible bytes but survives 4..7, demonstrating discriminator sensitivity. Not exhaustive over all memory layouts, trap metadata or scheduling. No full compiler refinement proof.
8 equal-size pairs (control and loaded_shared) have identical .text; 4 equal-size BMI1 pairs (liveinput and loaded_live) have changed .text; do NOT claim all unchanged size pairs are byte-identical.
Replay script SHA256 c1157c89ffb94c20b5c31be416662b7d2484d7b81e5cf2b14e35bbd99a9e1c2d; local JSON receipt SHA256 07c4f0b5bdde9e3c34ca9e0b4dd7e55668849f7c75c43620846ccf9cef195035. Files attached to run report, not committed as source in this checkpoint.

## Reachability-driven prioritization
Re-downloaded https://github.com/TheDarkLightX/ZenoFCIS/actions/runs/47790843967/artifacts/16047446304, SHA256 78f25d4b1fded2c42137e8458602f5bfa17d60a46d2e624f0a971476971fccf0. Matched all 200 prior corpus records by file hash (archive paths may differ from original runner paths). Textual use scan: all ten CTZ producers have exactly one direct textual use, uextend (nine i64, one i32); no direct CTZ==1. Six occurrences in hashbrown functions, four in leaf/probe corpus including synthetic controls. Not dynamic frequency or general proof of reachability. The archived A/B for the **different** narrow CTZ extension-only rule recorded 3/6 hashbrown functions smaller, 3 equal size, 2910 -> 2891 bytes for those six. This is archived data, not new compiler execution, and the extension-only rule has an outstanding producer upper-bit transport proof. Do not attribute those gains to CTZ==1. Use-shape receipt SHA256 ee1548e8c4bdb05364ef5744a46310cf4eafdcce7c44e996eb74a7cc5952c17d.

Decision: keep the qualified guarded CTZ==1 experiment as a catalog entry, no upstream submission yet. Prefer next work on corpus-observed narrow CTZ+uextend rather than more synthetic CTZ==1 cases. Consider a fused unique-use producer/extension approach (avoid assuming arbitrary upper bits), verify with existing specs where possible; reject if cost regresses or proof requires unjustified axioms. Existing exact guarded CTZ==1 VeriISLE GprMem32 expansion gap remains unresolved; no throughput claim and no fresh ZenoFCIS search in this qualification run. Main branches untouched.
