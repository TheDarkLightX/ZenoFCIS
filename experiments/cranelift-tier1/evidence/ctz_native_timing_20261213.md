# CTZ timing follow-up — 2026-12-13

Append evidence to catalog entry x64.ctz.i16.uextend.i64.sinkable; do not duplicate candidate or alter frozen patch. Previous handoff 8446ecd01106865491bd85f7e5c7411004ab368c remains valid. ZenoFCIS main d490124fd4bdff63bc2130d4129adfa181eff3f5; WIP machine-code tips 3267216ee68bed6eeb541ef5e20dc3fa1e599b98 and 47470843f69a8cfe5b8555818170d0a77da01955 both behind=0. CI 48169217295 machine-search/compiler-verifier, 48272982968 contexts, 48924653430 filetests all successful. Wasmtime main b3e41b606e082e98c8de485942a5543ed6800c8c; lower.isle and inst.isle hashes 5225cec6ccc444f0a86c269ef08c4c55e610ee83 and f939b7a7a813b715d79c29e67984d88bb27c68ea unchanged. Patch blob ec107e203ec67a898e67c518d5288ad7f13dc3cd. Fork still returns 404; search returned no repositories.

## Fresh executable timing
Source: exact CI archive https://github.com/TheDarkLightX/ZenoFCIS/actions/runs/48924653430/artifacts/16595820908 SHA256 dd07038508e8b674ccc57b07b5b884d5c1464e03e244a9afdcaa3c9090af7971, Wasmtime pin 50ae669864713e650ddbb64466907d3cfe6ce435. All four extracted ELF .text bodies match archived bytes; readelf reports no relocations. Page-aligned mappings made RX after loading; no machine instructions changed. Same indirect call site per mode, independent input LCG vs return-dependent input chain. One pinned virtualized Intel Xeon Platinum 8573C (BMI1), GCC 14.2.0. Two mapping orders, 32 paired 3M-call samples per combination per order; alternating AB/BA and 100k-call warmup per sample. 512 timed samples, 1,536,000,000 calls. Checksums agreed for all pairs, not 1.536B independent correctness comparisons. No exclusions. Thread CPU time and monotonic wall time both measured.

| Mode | Feature | Mapping order | Base median ns/call | Patched median ns/call | Median paired ratio patched/base | Ratio Q1–Q3 | Faster pairs |
|---|---|---:|---:|---:|---:|---:|---:|
| independent | generic | 0 | 2.254 | 2.274 | 1.032 | .966–1.147 | 11/32 |
| independent | generic | 1 | 2.215 | 2.243 | 1.010 | .935–1.058 | 14/32 |
| independent | BMI1 | 0 | 2.223 | 2.194 | .979 | .912–1.061 | 18/32 |
| independent | BMI1 | 1 | 2.201 | 2.242 | .987 | .944–1.025 | 18/32 |
| dependent | generic | 0 | 3.032 | 2.302 | .756 | .678–.819 | 32/32 |
| dependent | generic | 1 | 3.000 | 2.216 | .748 | .694–.776 | 31/32 |
| dependent | BMI1 | 0 | 2.591 | 2.241 | .863 | .822–.899 | 31/32 |
| dependent | BMI1 | 1 | 2.584 | 2.295 | .873 | .803–.939 | 28/32 |

Wall time paired medians agree within .001 of CPU-time ratios. Dependent call-loop time lower by 24.4–25.2% generic and 12.7–13.7% BMI1, repeat direction retained; independent calls inconclusive (all four ratio IQRs cross 1). No claim of isolated instruction latency/throughput, universal performance, or whole-application speedup: loop, input generation, call/return/frame and virtual host effects included. Generic timing on BMI1 host is not evidence for an older non-BMI1 CPU. No application buffer execution, exact VeriISLE proof, fresh Zeno synthesis, or local compiler build. Previous +2-byte path caveat remains. Existing code-size case remains primary contribution argument.

## Reproduction
Place exact archive beside ctz_native_timing.c and ctz_native_timing.py, run python3 ctz_native_timing.py on Linux x86-64 BMI1 with gcc/binutils. This recreates CSV and JSON; timings are not expected to be bitwise identical. Executed source SHA256 C 3f2acdea0e8c39940607abd62794bf310f05d8839bac8a40799a668045fdd41d, Python 396a9782105e998eefcfed862e37a0cb0c0ee3cd21485be62d018b295bdd87e3. Original raw CSV SHA256 a494b68309525b9dd525cd6d9a21c463d15947b50cb6f5498c73475d802c446d; JSON 6c4ddcf8081560495188d5a0d15cd1fae3aa961feffdb544bc6f964efef92c57; source+CSV+JSON ZIP eeed1e836c7c58b17492f1912e1f272ed9f58f9e3d11580df02bc895ae4f4439 delivered in conversation. No upstream PR or merge. Next: accessible Wasmtime fork, personal contributor review, then recheck patch against current upstream before focused draft. Do not keep repeating identical timing runs absent a new question.
