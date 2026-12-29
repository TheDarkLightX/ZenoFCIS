# CTZ focused qualification: 2026-12-18 Boston / 2026-12-19 UTC

CI [50391150418](https://github.com/TheDarkLightX/ZenoFCIS/actions/runs/50391150418) succeeded at workflow head dfacb1c0a3fbe469c1d4dd1813f5ee10c5df9037, artifact 17268341740, upstream b25ce2f3ccc08e9ac16ced4c70dd222f3cea07a7, harness bd2182490b3728940f583f261e720ef8ab5dd08b. Independent downloaded ZIP SHA-256 matches API: 6df8f0b4ead92a3c7f11e7370b09897ccb099e56cac12b1efe29c283f8df0a26. All 62 unique archive members pass ZIP CRC.

Compared against prior independently audited artifact SHA-256 3cafabf6d3512470cbcac30fdca6910eb6d3a94c91b17ffa4eae4b0552629eb6. The four ELF objects are byte-identical; independently extracted .text matches both archives' binary files.

| Object | .text bytes | .text SHA-256 |
|---|---:|---|
| baseline-generic | 35 | a0abd4b427b75bba04822e0d187d4b8d0491d3e3a7d04699861d7dc5168a729b |
| patched-generic | 18 | df09c6733527cb2349fcc0e43a647217e7a8e63c9d75cdde312d493d921e253d |
| baseline-bmi1 | 26 | 86ba46af6759a32e0ff0365127f07d70da0efbaf8771a9af4b0d523addbb69cd |
| patched-bmi1 | 19 | 5f81210d7d5b069c4dd88d8ed95e078f256204ea079c7d6af5ac28830cc8b2b7 |

The candidate patch equals the independently constructed expected rebase in the artifact. Relative to the previous review patch, only the first diff index and hunk offsets differ. New SHA-256 fb9211eed3296d549e88ed1edef7098e8bd1a37f139d298fe781208891468175. Preserved patch: [ctz-extend-review-qualified-b25ce2f.patch](ctz-extend-review-qualified-b25ce2f.patch). Prior SHA-256 c51aaead51f8f39d57ceed2b58753ca9499e7de49ee4f37e0130465304c4e0b4.

Both baseline precise-output tests fail as intended (exit 1); both patched precise-output tests and baseline/patched runtime files pass (exit 0). Runtime fixture has 66 declared expectations. All 22 regression log files report one test each; workflow success confirms zero exits, including baseline and patched APX 32bit/add/helpers/unary and arithmetic/bitops. APX checks are compile tests only.

Current upstream 2a313e97cb1fd08cbd78af0f75acbe448a0e5c61 differs from the qualified pin only in .github/workflows/actions.lock and .github/workflows/approved-contributors.yml (approved-contributors v0.6); independently retrieved lower.isle and inst.isle blob hashes are unchanged (751aabeec52cafed96c027a9db3aaf122d975b8d and 8138d3b741ad089c842889745bd0b17e8f9e6582). No recompile justified for this change alone.

Scope: independent archive and machine-byte identity, not a new native execution, synthesis, SMT solve, local build or throughput measurement. Prior exact-body SMT result remains applicable to those identical bodies, not full compiler refinement/ABI/flags. Exact VeriISLE remains coverage-blocked. No APX hardware execution claimed. No main branch mutation or upstream submission. Fork lookup returned 404, approval allowlist inaccessible, no author introduction issues returned. Personal review and contributor approval remain necessary. Keep existing catalog entries and draft #197; do not duplicate experiments.
