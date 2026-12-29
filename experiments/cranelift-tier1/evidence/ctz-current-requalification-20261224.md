# CTZ generic-only current-source checkpoint — 2026-12-24

Current ZenoFCIS main: d490124fd4bdff63bc2130d4129adfa181eff3f5.
Current Wasmtime main: 2984ebe33cde25d67ea118063785fd101690c13b.
Research head inspected: ed8199f83edef7075319b35b1192647b1d0270fb; existing draft #197.
Patch Git blob: 7a173d786b986b40954a028d6a03eb3add842ca8.

## Completed requalification
[Run 51499828910](https://github.com/TheDarkLightX/ZenoFCIS/actions/runs/51499828910).
Native job 159155459759 passed: 20 configurations, 2,621,440 native comparisons, 6 generic configurations smaller, 4 generic unchanged, all 10 BMI1 configurations byte-identical. Generic speed and speed_and_size sizes (actual .text): direct 35->18, pair 60->33, pressure 87->72. Live-input and shared-count unchanged. No throughput result; not exhaustive over all physical register states or multiple operands. Artifact 17731319676, archive SHA256 b18b713684552fe5da7651fc48ca1fd0738eeca7efa47a32d276ad17c62818b0 (GitHub metadata, not independently downloaded here).

Exact-rule job 159155460057 failed closed: upstream positive control 130/130 applicable passed, zero unknown/errors. Both upstream candidate and mutant had zero applicable expansions and missing has_bmi1 spec. Both supplemental candidate and mutant had zero applicable expansions and missing x64_or_break_deps spec. No solver counterexample and no proof. Artifact 17732764192, archive SHA256 e2ef5e02e391e2c14954806fbae640435c6e48fd2295b3bf758f85e4f9646800 (GitHub metadata). Prior independent result-only SMT/exhaustive native evidence remains distinct.

## Source diagnosis
Pinned inst.isle blob 8138d3b741ad089c842889745bd0b17e8f9e6582, lines 2328–2364: x64_or calls emit_ret_gpr(x64_or_break_deps(...)); the wrapper dispatches on APX, widths and register shape. For I32 immediate 65536 the raw OR rule uses x64_or_mi32_raw, with a u32 immediate from is_imm32 (line 1339). The immediate does not fit signed i8. This is a source-derived alternative to test, not a proven compiler equivalence. A diagnostic explicit raw OR expression can avoid the generic wrapper; retain sinkability and has_bmi1 guards, and require negative control and nonzero applicable expansions. Do not add a circular spec that simply asserts the desired result or claim arbitrary wrapper/flag semantics. If raw OR/BSF specs are absent, document the boundary and use authoritative semantics before attempting proof. APX coverage must be separated; generic/BMI1 tested configurations do not establish all APX cases. Any changed production candidate must undergo fresh compilation, code size/byte identity and native qualification before adoption.

## Readiness and continuation
Historical machine-code CI run 47452086118 still successful: bounded proposal/search, independent decoder/flag/counterexample checks, second solver, emission and receipt replay. Main README inspected; machine WIP and proof-carrying composition branch tips are ancestors (0 ahead); contract-guided branch 25 ahead. Broader main CI not all green (security-hotspots failure). No new Zeno synthesis or fresh independent local replay this run. Wasmtime fork lookup 404 and personal introduction/vouch and human review still required under pinned docs/contributing.md. No upstream submission or main modification. Existing draft #197 is the canonical continuation; no duplicate PR.
