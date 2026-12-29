# CTZ narrow extension: corrected hashbrown A/B, 2026-12-07

Resume existing experimental PR #197 (its title/body describe the earlier bitselect investigation; CTZ is a separate candidate on the same research branch). Do not submit upstream yet.

## Pins and executable evidence

- Wasmtime: 26f6ca575e955db17e8fe574fad5ac5be5fcb326; x64 inst.isle blob 99e810e179372981c63fa48affb650023b5fb467.
- ZenoFCIS current main: d490124fd4bdff63bc2130d4129adfa181eff3f5. Successful machine code qualification at 377a95c8476f6a0db36a048c1c5c877b97f5f6e6, run 47452086118, all three jobs successful; subsequent changes to machine-code workflow comments only, plus site files. Both 2.7 machine-code WIP branches are ancestors; contract-guided branch has 25 unmerged commits.
- Experiment: ddcc15b914b4893c4517ad390307d81ac29c3e16; successful run [47790843967](https://github.com/TheDarkLightX/ZenoFCIS/actions/runs/47790843967), job 146532386645.
- Hashbrown f5c588ae047169f30474a541668cc1a57cab2650; Rust frontend unpatched; A/B clif-util compiled separately, both compiler and regalloc checker enabled.
- [Artifact 16047446304](https://github.com/TheDarkLightX/ZenoFCIS/actions/runs/47790843967/artifacts/16047446304), ZIP SHA256 78f25d4b1fded2c42137e8458602f5bfa17d60a46d2e624f0a971476971fccf0 (independently matched after download).
- Compiler hashes: baseline 9ddcc12d1b5994ce5ffbcd8cf613d41b315bf55d6fe8d84fddf3433fc5a980a0; candidate 06ba2907257e98c3c4808935eadcbdcece7ce3489e0f73a6d0ea9cb5725db995.

## Results

All 36 compilations exit successfully. Each of the 12 negative-control pairs has identical bytes, exact relocation records and exact trap records. Six actual hashbrown application CLIFs with direct i16 CTZ + uextend.i64:
 
| Function | Before | After |
|---|---:|---:|
| find_inner | 664 | 664 |
| fix_insert_index | 280 | 272 |
| find_insert_index_in_group | 336 | 336 |
| find_or_find_insert_index_inner | 928 | 920 |
| erase | 390 | 387 |
| next_impl | 312 | 312 |
| Total | 2910 | 2891 |

19 bytes (0.653%) smaller across selected affected functions; three smaller, three same size, none larger. All six affected buffers differ, including equal-size cases. These are raw compiler buffers including padding/data/unresolved relocation fields, not linked executable size or runtime speed.

## Independent archive audit executed 2026-12-07

Downloaded archive, checked digest and ZIP CRCs, verified all 200 original optimized CLIF hashes, 18 pairs of original/normalized inputs (only enabling verifier and regalloc checker and reconstructing symbolic global references), and 36 binary hashes and lengths against both compiler output .byte records and compilations.json. Deduplication by SHA256 yields 24 distinct buffers. For all 194 reported relocation records: in bounds, four zero placeholder bytes, preceding expected call opcode or RIP-relative MOV encoding. For all 74 trap records: in bounds and expected UD2 or DIV encoding. All 18 pairs preserve multisets of relocation kinds, symbolic targets, and addends, and trap kinds ignoring offsets. Exact metadata may shift in affected code. No claim of semantic equivalence from multiset equality, no arbitrary instruction-stream proof; archive disassembly can truncate at embedded data, so do not treat it as complete. The synthetic names u4294967295:N do not reconstruct original linking identities. The evidence is a deduplicated buffer catalog, not a certified library of whole functions.

## Resume

The functional launch gate remains satisfied from the earlier bounded search and machine-code qualification. The actual CTZ rule was independently derived, not a native ZenoFCIS discovery. Keep all prior adverse timing data. Next priority is a producer-linked VeriISLE refinement that establishes upper-bit cleanliness without blanket assumptions, or a smaller rule with a fully verified contract; subsequently build both backends for end-to-end workload testing with original linking identities. Do not call application size or speed qualified from these buffers. No main mutation or upstream submission.
