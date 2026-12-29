# Hashbrown CLIF roundtrip audit — 2026-12-07

Resume existing draft #197; do not submit upstream or merge. ZenoFCIS main d490124fd4bdff63bc2130d4129adfa181eff3f5; Wasmtime 26f6ca575e955db17e8fe574fad5ac5be5fcb326; prior fully successful machine-code qualification run 47452086118 at 377a95c8476f (all three jobs succeeded; compare to current main shows only CI workflow and site files changed). Both 2.7 machine-code WIP branches are ancestors of main; contract-guided branch has 25 unique commits.

Run 47740686723, head 778a7f0213327df5b43cfe419df91182fff2f51b, failed at application recompile, not Rust workload execution. Artifact 16031714040 SHA256 df6b0e659b690279c3386f581509d34a49d95a0d29bfd1c1eca564c78a199dd0 independently matched. Both clif-util builds succeeded. All 18 input hashes checked locally; all 36 printed byte buffers independently parsed; all 22 successful emitted files matched recorded hashes and sizes. Seven pairs exited 101 after byte emission, panic in extname.rs:204:58. Do not qualify those from partial stdout.

The frontend dumps global symbols as raw userextnameN references, but function declarations use concrete uX:Y identifiers. At pinned upstream reader/src/parser.rs, parse_external_name accepts raw indexes without adding names to predeclared_external_names; concrete uX:Y names are allocated/deduplicated there. The CLI disasm.rs renders relocations using function params, triggering out-of-range panic; in-range raw global indexes can silently alias unrelated function identities. Eleven of 18 inputs contain raw global references, not just the seven failing inputs. Missing original global identity table prevents a faithful linking experiment. No compiler correctness bug in the CTZ rule inferred.

| Case | Diagnostic baseline bytes | Candidate bytes | Status |
|---|---:|---:|---|
| find_inner | 664 | 664 | exit 101 both |
| fix_insert_index | 280 | 272 | exit 101 both |
| find_insert_index_in_group | 336 | 336 | exit 101 both |
| find_or_find_insert_index_inner | 928 | 920 | exit 0 both, global identity unresolved |
| erase | 390 | 387 | exit 0 both, no raw global refs |
| next_impl | 312 | 312 | exit 0 both, no raw global refs |

All 12 no-CTZ controls printed byte-identical buffers (four pairs exit 101); only five control pairs have no raw global references. Diagnostic six-function total 2910 -> 2891 bytes (-19); not a qualified aggregate. The two symbol-clean successful positive pairs total 702 -> 699 bytes; cost only, not runtime or proof.

Correction ddcc15b914b4893c4517ad390307d81ac29c3e16, queued run 47790843967: normalize only raw global-symbol references into a reserved distinct namespace u4294967295:N, with collision guard, preserve repeated references and original pre-normalization inputs, record mappings, hashes, relocation and trap records, require successful CLI exits and byte/reloc/trap equality for no-CTZ controls. Local Python normalization executed on all 18 archived inputs; all references accounted for, no namespace collisions. This is a size-only symbolic reconstruction, not recovery of original module symbols or a linkable artifact. New compiler run not yet confirmed complete. Compare clean input outputs with previous artifact and inspect metadata when complete. Whole application patched performance and producer-linked VeriISLE remain open; CTZ itself was not discovered using ZenoFCIS search. No duplicate PR, no main mutation.

Links: https://github.com/TheDarkLightX/ZenoFCIS/actions/runs/47740686723/artifacts/16031714040 ; https://github.com/TheDarkLightX/ZenoFCIS/actions/runs/47790843967
