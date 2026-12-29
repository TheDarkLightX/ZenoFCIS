# Focused CTZ qualification — 2026-12-18 UTC

Existing catalog key: x64.ctz.i16.uextend.i64.sinkable. Append evidence only; no new sequence or duplicate candidate.
- ZenoFCIS main d490124fd4bdff63bc2130d4129adfa181eff3f5. WIP tips 3267216ee68bed6eeb541ef5e20dc3fa1e599b98 and 47470843f69a8cfe5b8555818170d0a77da01955 both ancestors (behind_by=0 when main is head). Launch CI 47452086118, 48169217295, 48272982968: all relevant jobs success. Earlier bitselect bounded synthesis evidence separate; CTZ analytically derived.
- Wasmtime main 56813a9f2bd150a3928ca92e0329098b3ccc245a; lower.isle blob c25e80cf1571aebf61f8bb54b009f10b01e380c9, inst.isle d997d5b4cc2f8eeed8df5eb03080a977f424b052. Harness bd2182490b3728940f583f261e720ef8ab5dd08b, workflow head 017650205b61c1c7340589fcf28579d17cc8251f. Workflow reviewed, checks regalloc, exact bytes, frozen/adapted patch and baseline rejection.
- [CI 50216540764](https://github.com/TheDarkLightX/ZenoFCIS/actions/runs/50216540764), job 154873542632 success. [Artifact 17191415959](https://github.com/TheDarkLightX/ZenoFCIS/actions/runs/50216540764/artifacts/17191415959) downloaded, independently hashed SHA256 3cafabf6d3512470cbcac30fdca6910eb6d3a94c91b17ffa4eae4b0552629eb6 (matches GitHub), all 48 entries CRC clean.
- All four ELF objects, exact candidate patch, and CLIF fixtures byte-identical to artifact 17075913989. Patch SHA256 c51aaead51f8f39d57ceed2b58753ca9499e7de49ee4f37e0130465304c4e0b4. GNU objcopy independently extracted .text matching archived .bin and previous artifact. Only five archive members changed: baseline-bmi1.log, baseline-build.log, baseline-generic.log, patched-build.log, upstream-pin.txt.

| Fixture | .text bytes | .text SHA256 |
|---|---:|---|
| baseline generic | 35 | a0abd4b427b75bba04822e0d187d4b8d0491d3e3a7d04699861d7dc5168a729b |
| patched generic | 18 | df09c6733527cb2349fcc0e43a647217e7a8e63c9d75cdde312d493d921e253d |
| baseline BMI1 | 26 | 86ba46af6759a32e0ff0365127f07d70da0efbaf8771a9af4b0d523addbb69cd |
| patched BMI1 | 19 | 5f81210d7d5b069c4dd88d8ed95e078f256204ea079c7d6af5ac28830cc8b2b7 |

Exit records baseline generic/BMI1/run = 1/1/0 (expected compile text rejection); patched = 0/0/0. Ten regression logs each report one test. 66 runtime expectation lines. Cost is whole emitted function bytes including frame/return, not CLIF cost or throughput. Previous exact-fixture SMT recipe in ctz-physical-register-proof-20261217.md remains applicable to identical bodies; not re-executed. No new independent native execution, SMT, synthesis, throughput or full compiler A/B performed locally. Exact VeriISLE refinement remains coverage-blocked, no claim on arbitrary ABI/flag/memory effects. Prior individual path +2 B caveat and unexecuted application buffers unchanged.

Draft PR #197 remains experimental, not upstream. Fork lookup TheDarkLightX/wasmtime returned 404. Current pinned docs/contributing.md requires personal Zulip engagement without AI-generated text, current AI policy requires personal review before requesting review. Proposed PR #15713 still open. No evidence of personal approval. Avoid redundant qualification at unchanged pins; preserve exact four-file patch for human review. No main or upstream writes.
