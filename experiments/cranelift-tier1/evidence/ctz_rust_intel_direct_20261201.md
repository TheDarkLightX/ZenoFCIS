# Narrow CTZ: Intel direct-call follow-up and upstream contributor gate — 2026-12-01

## Pins and evidence
- Existing draft #197 head b081ca04aa04d932d9b0239795dea5eee6b946b4; main 4160086fb9d19f3ebe25047e69b1caa467aa74fd. Historical 2.7 machine-code WIP 3267216ee68bed6eeb541ef5e20dc3fa1e599b98 and ZAL adapter 47470843f69a8cfe5b8555818170d0a77da01955 inspected; the machine profile is modular word functions, not unrestricted x86.
- Wasmtime main b7995370631fc925a072b02ef291f7db2501dc35, original lower.isle and ctz.clif blobs unchanged: e9c6c6f27681b7d6489c66d1048dcf4c963f0f3f and 3a3b1e441eeb2064780f25d56fbd6ee1e5fd0d71.
- GitHub jobs 46571419161 (downstream), 46571426352 (all three independent profile/baseline/ISLE jobs) and 46344145178 (regression) rechecked successful. CTZ itself was independent enumeration, not native Zeno palette search.
- Prior replay ZIP ctz-rust-timing-20261201.zip SHA256 91fde034dbc155225355a9e272101bc660a4c060dbbd8c0e8a6695758623d112; all manifest entries checked. New conversation replay ZIP ctz-rust-intel-direct-20261201.zip SHA256 7c951558baea94310bb83f6d4492ff4ef9bdf6e1e92a2dd80274c528bc6696ee. Original baseline/candidate object SHA256 3550094d89d1ea47d419f7b87f6fe2acd817fb9ce38b2babbb16b2e4ab4f798b and d93a6fd73de64a2e873e51db4261f0b186961ff161bb2aac5285e2af1cd467fb.
 
## Executed results
Intel Xeon Platinum 8573C virtualized host, GCC 14.2.0, logical CPUs 1 and 2, both link orders, 64-byte alignment, 48 randomized paired blocks and 4 warmups per context, 65536 calls per variant. 3072 timed pairs per dispatch mode, 6144 total. All aggregate checksums matched bit-loop oracle; no new per-call proof. All 16 linked bodies byte-identical to original compiler objects; eight direct loop pairs byte-identical after masking only the rel32 call displacement and identical loop alignment modulo 64. New replay includes C source, verification scripts, raw CSV, summaries, original object files and hashes.

| Dispatch | Positive interval | Negative interval | Inconclusive | i16 wrapper median reduction |
|---|---:|---:|---:|---:|
| Direct | 40 | 1 | 23 | 27.83–50.19% |
| Indirect | 46 | 1 | 17 | 33.41–34.12% |

All 32 wrapper contexts in each mode favor candidate. Bitmap contexts mixed: one direct i8 bitmap single-set and one indirect i16 bitmap single-set negative. Descriptive bootstrap intervals not multiplicity-adjusted. No frequency/contended host control. Timing includes calls, accumulation and array traversal. Different processor from prior AMD experiment, so these results do NOT isolate the cause of AMD's prior aligned i16 wrapper slowdown. Repeat both call modes on AMD, and investigate size-only guard as a separate compiler experiment. Preserve negative evidence; do not claim universal speed or full VeriISLE proof.

## Upstream policy gate (newly enforced)
Wasmtime main commit b7995370631fc925a072b02ef291f7db2501dc35, PR #15498, removes dry-run from approved-contributors workflow. Pinned contributing.md says unknown contributors' PRs are automatically closed; users must discuss goals in Zulip in their own words (no AI-generated text), and an inviting maintainer can /vouch on a PR. Allowlist status not accessible through connector; no inference about TheDarkLightX eligibility. The prior human-review policy also still applies. No outreach or upstream PR until human review and appropriate maintainer engagement. Continue experiments in existing branch.
- https://github.com/bytecodealliance/wasmtime/commit/b7995370631fc925a072b02ef291f7db2501dc35
- https://github.com/bytecodealliance/wasmtime/blob/b7995370631fc925a072b02ef291f7db2501dc35/docs/contributing.md
- https://github.com/bytecodealliance/governance/blob/main/AI_TOOL_POLICY.md

## Replay
From new archive: sha256sum -c SHA256SUMS; prefix symbols with objcopy --prefix-symbols=b_ baseline-opt2.o b.o and --prefix-symbols=c_ candidate-opt2.o c.o; set .text.subsection alignment to 64 in b64.o/c64.o; gcc -O2 -fno-ipa-cp -fno-ipa-sra direct.c b64.o c64.o -o direct-bc (reverse order for direct-cb). Run verify_direct.py and verify_loops.py. For each available CPU and link order run taskset -c CPU ./direct-ORDER CPU direct and again without last argument for indirect control, storing in corresponding direct/ and indirect/ CSVs. Run summarize.py within each directory. Exact source and commands in archive. No main mutation or upstream review request.
