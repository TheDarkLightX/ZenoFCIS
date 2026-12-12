# Narrow CTZ: AMD direct/indirect and matched-target follow-up — 2026-12-01

## Pins
Zeno main 4160086fb9d19f3ebe25047e69b1caa467aa74fd; experimental parent 9c0bbdbd33fe670aaa5b5ca7bc3c3db4e10800ca (draft #197); Wasmtime main 5c38fd3a19463a98f048327d74779b28159d6081. CTZ preimage blobs unchanged: lower.isle e9c6c6f27681b7d6489c66d1048dcf4c963f0f3f and ctz.clif 3a3b1e441eeb2064780f25d56fbd6ee1e5fd0d71. Independent profile, pinned baseline and isolated ISLE jobs on run 46571426352 rechecked successful. CTZ discovery remains independent enumeration, not native palette synthesis.

Prior Intel replay ZIP SHA256 7c951558baea94310bb83f6d4492ff4ef9bdf6e1e92a2dd80274c528bc6696ee; 20/20 manifest entries checked. Original compiler objects from CI 46571419161 SHA256 baseline 3550094d89d1ea47d419f7b87f6fe2acd817fb9ce38b2babbb16b2e4ab4f798b and candidate d93a6fd73de64a2e873e51db4261f0b186961ff161bb2aac5285e2af1cd467fb. New conversation archive ctz-amd-dispatch-20261201.zip SHA256 7a715b3d37936348c8037937ce9026530d91bf4012d10e8a9ed254fd7f8b22f0 includes both objects, exact source, raw CSV, summaries, host details, receipts, extraction script and replay commands. No new compiler build.

## Executed AMD replay
AMD EPYC 9V74 virtualized host, GCC 14.2.0, CPUs 1/2, both link orders, 64-byte section alignment, 48 randomized paired blocks/context, 65536 calls/variant. 6144 pairs total. All aggregate checksums match bit-loop oracle. 16/16 linked body byte checks and 8/8 paired direct loop byte checks (mask only rel32 call displacement and equal mod64 alignment) passed.

| Dispatch | positive | negative | inconclusive | i16 wrapper median reduction |
|---|---:|---:|---:|---:|
| Direct | 35 | 4 | 25 | 0.57–1.65% |
| Indirect | 29 | 23 | 12 | -29.32–22.80% |

Direct wrapper-only contexts 28/0/4; all 32 wrapper medians positive (i8 0.43–1.72%). Four negative direct intervals are bitmap cases. Indirect wrapper-only 17/14/1; i8 -28.98–22.91%. i16 large regression reproduces in both timing-order strata in 3/4 CPU/link groups (approx -29% median across distributions). Timing includes array traversal and calls; no causal conclusion.

## Executed matched-target diagnostic
Extracted actual trailing8/trailing16 object bodies (35/34 baseline, 22/21 candidate bytes). Only .eh_frame relocation sections, no code relocations. Within each pair install both variants at the same virtual address and invoke through the same indirect callsite. Alternate RW and RX, never RWX, verify installed bytes, warm two complete loops before timing third. Four offsets modulo 64, two CPUs, four distributions, two widths, 24 randomized pairs/context, 1536 pairs, 65536 calls/variant. All warmup and timed aggregate checksums match oracle.

| Width | Offset mod64 | median reduction range | positive/negative/inconclusive |
|---|---:|---:|---|
| 8 | 0 | -0.69–0.01% | 0/0/8 |
| 8 | 16 | -0.01–0.01% | 0/0/8 |
| 8 | 32 | 10.00–10.01% | 8/0/0 |
| 8 | 48 | -0.01–0.02% | 0/0/8 |
| 16 | 0 | 0–0.04% | 3/0/5 |
| 16 | 16 | 0–0.04% | 2/0/6 |
| 16 | 32 | 11.12–11.14% | 8/0/0 |
| 16 | 48 | 0.01–0.04% | 4/0/4 |

Total 25/0/39. At offset 32 baseline wrappers extend across a 64-byte boundary; candidates fit. This is consistent with a layout/dispatch hypothesis, not proof of a cause. Dynamic code replacement, different callsite layout and extra warmups are confounds. All intervals descriptive bootstrap, not multiplicity adjusted; frequency and host contention uncontrolled. No universal throughput claim; preserve previous negative evidence.

## Decision
Current upstream meta/src/shared/settings.rs explicitly defines speed_and_size as like speed but also size-reduction transformations, not a strict size-only setting. A guard using this flag needs qualification, not assumed performance safety. No modified lowering or compiler build in this run. Next experiment: fixed ordinary linked addresses/callsite and alignment sweep without code replacement, including bitmap cases, or narrowly qualify size-oriented guard with exact unchanged speed path and new filetests. Keep existing draft, no upstream outreach or review request. Contributor approval and human review remain prior external gates.

Replay from archive: sha256sum -c SHA256SUMS; objcopy --prefix-symbols=b_ baseline-opt2.o b.o and --prefix-symbols=c_ candidate-opt2.o c.o; set .text.subsection alignment=64 on both copies; gcc -O2 -fno-ipa-cp -fno-ipa-sra direct.c b64.o c64.o -o direct-bc (reverse link order for direct-cb). Run verify_direct.py and verify_loops.py. On CPUs 1/2 run both orders with last arg direct and without, then summarize.py per directory. Run extract_wrappers.py, gcc -O2 -fno-ipa-cp -fno-ipa-sra matched.c -o matched; taskset -c CPU ./matched CPU > matched-results/cpu-CPU.csv 2> matched-results/cpu-CPU.txt; python3 summarize_matched.py. Raw timing is host-specific.
