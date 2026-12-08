# CTZ feature-isolation result and raw instruction follow-up — 2026-12-08

## Pinned state
- ZenoFCIS main d490124fd4bdff63bc2130d4129adfa181eff3f5; Wasmtime main 5fdd7a904a8bc40d1e37aec6f2bf7c7a532d70ea.
- Both 2.7 machine-code WIP branches are ancestors of main (zero ahead); contract-guided algorithms research is 25 commits ahead on its divergent branch, changes limited to examples/contract-guided-algorithms.
- Existing research draft #197 records actual bounded bitselect synthesis (511 proposals, two 13-byte candidates, no global optimum), independent verification and compiler A/B. CTZ remains independently derived, not a native synthesis result.
- Machine qualification run 47452086118: checker-controls, rv64i-execution, registered-isa-kernels successful. Native log includes matched non-CET baseline controls, some slower/larger candidates, a search-route umin and proposal-route signed saturating add; the latter was 31 B in that CI log, not a reproduced 27 B result.

## Executed verifier diagnostic
Run https://github.com/TheDarkLightX/ZenoFCIS/actions/runs/47980457018 job 147188224983, completed success as a diagnostic only. Log timestamps 2026-12-08 03:40–03:41 UTC. Artifact 16132795684, API-reported archive SHA256 96276f533f8a3a931f62508e95d3332a08837f0866f83cf98c3b09718d40e4db (not independently downloaded this run).

| Mode | Verified | Failed | Expansion errors | Unknown |
|---|---:|---:|---:|---:|
| upstream iadd_base_case_32_or_64_lea |130|0|0|0|
| add_reuse |0|1|0|0|
| ctz_reuse |0|1|0|0|
| fused_bsf |0|0|1|0|
| fused_tzcnt |0|0|1|0|
| mutant_bsf |0|0|1|0|
| mutant_tzcnt |0|0|1|0|

Each fused or mutant mode reaches an expansion error: no spec for x64_or_break_deps. Removing the feature predicate for diagnostics exposed the next unsupported wrapper, not a proof. Neither mutant was semantically rejected. Producer reuse is still not discharged by the standalone verification model.

## Follow-up
Commit c23c8cad002cd073c8d084665da1ae37833f960e adds a separate raw-instruction diagnostic: https://github.com/TheDarkLightX/ZenoFCIS/actions/runs/48026971560 (observed in_progress; no result yet).
Pinned inst.isle lines 2198–2227 select x64_orl_mi_raw for the exact 32-bit immediates 65536 and 32768; lines 3217–3220 select x64_tzcntl_a for I32. is_imm32 extracts a u32. The diagnostic calls these directly instead of their wrappers, retains the original BSF raw helper, keeps the positive control and wrong sentinel controls, and introduces no new verifier axiom. TZCNT feature guard remains intentionally omitted ONLY for this diagnostic; not deployable generic lowering. A pass requires nonzero applicable instances, all verified, no unknowns/errors, and an actual mutant counterexample. If raw helpers also lack specifications, record that rather than declaring a proof or suppressing the error. Even a positive result would not establish producer reuse, live flags, feature legality or multi-use cost.

Resume by checking run 48026971560 and its artifact, not by creating a duplicate workflow. No main or upstream branch changes. No new upstream PR.
