# Narrow CTZ: static linked alignment sweep — 2026-12-02

## Pinned inputs and scope

Zeno main 4160086fb9d19f3ebe25047e69b1caa467aa74fd; experimental parent 505e7e819a39feb9b7e7fe283c31cb35bdea0445 (draft #197); Wasmtime main 5c38fd3a19463a98f048327d74779b28159d6081. Re-fetched lower.isle and ctz.clif at upstream pin: blob SHA e9c6c6f27681b7d6489c66d1048dcf4c963f0f3f and 3a3b1e441eeb2064780f25d56fbd6ee1e5fd0d71, unchanged from qualified patch preimages. CI 46571426352 independent-profile, pinned-cranelift-baseline and isolated-isle-mid-end-patch jobs rechecked successful. CTZ candidate itself remains independent bounded enumeration rather than native Zeno machine synthesis.

Source archive ctz-amd-dispatch-20261201.zip SHA256 7a715b3d37936348c8037937ce9026530d91bf4012d10e8a9ed254fd7f8b22f0, all 29 manifest entries independently checked. Same compiler objects from CI 46571419161: baseline 3550094d89d1ea47d419f7b87f6fe2acd817fb9ce38b2babbb16b2e4ab4f798b, candidate d93a6fd73de64a2e873e51db4261f0b186961ff161bb2aac5285e2af1cd467fb. No new compiler build. Original objects have .eh_frame relocations only; extracted exact code bytes statically linked into non-PIE binaries, no runtime code replacement and no unwind metadata copied. Code body identity and symbol size/offset checks passed 64/64; direct timed inner loop pairs matched after masking only rel32 call displacement and checking equal loop alignment modulo 64 (32/32).

## Executed experiment

AMD EPYC 9V74 virtualized host, GCC 14.2.0, CPU 1, four offsets modulo 128 (0,16,32,48) for both variants, two reversed symbol orders, two dispatch modes, two widths, wrappers and bitmap traversal, four input distributions, 24 randomized pairs/context, four initial warmup pairs/context. 256 contexts, 6144 timed paired blocks, 65536 calls/variant; all timed and warmup aggregate checksums match bit-loop oracle. No per-call exhaustive testing or new SMT proof claimed. Static targets at distinct addresses within each pair; same offset not same address. Descriptive 95% bootstrap intervals, not adjusted for multiple comparisons; uncontrolled frequency/host contention. No application-level claim.

| Dispatch | workload | positive | negative | inconclusive | median elapsed-time reduction range |
|---|---|---:|---:|---:|---:|
| direct | wrappers | 27 | 30 | 7 | -2.966 to +2.490% |
| direct | bitmap | 6 | 12 | 46 | -14.290 to +12.490% |
| indirect | wrappers | 35 | 26 | 3 | -49.952 to +33.199% |
| indirect | bitmap | 15 | 18 | 31 | -47.759 to +30.004% |

All 16 direct wrapper comparisons at offset 32 were negative (median elapsed-time increases 0.523–2.966%), despite the previous dynamic same-address diagnostic favoring this offset. All eight indirect i8 wrapper comparisons at offset 48 were negative, roughly 49.79–49.95% elapsed-time increases across both symbol orders and all distributions. Direct wrappers at offset 0: 14/0/2; at 16: 13/0/3; at 48: 0/14/2. This rejects the generalization that offset 32 ensures a speed win, not the earlier same-address result itself. Different dispatch/addresses, runtime replacement and warmup differences are confounds; mechanism not proved.

## Decision and durable replay

Do not submit unconditional speed optimization. Correctness and previously measured compiler-emitted size improvements unchanged, but size-oriented setting is not a strict speed guarantee. Keep all adverse results; future work can compare a genuinely distinct candidate or an explicitly qualified policy guard, not repeat identical sweep. Human review and upstream contributor approval remain prerequisites. No lowering/main/upstream mutation or upstream PR.

Conversation artifact ctz-static-alignment-20261202.zip SHA256 4ebe90961407e7d2e0be42a140e1cc2e0e4adbe16db17f129dd35cbb81a702e6 contains original objects, benchmark C, exact assembly generation script, generated assembly for eight binaries, body and loop identity receipts, host description, all 16 raw CSVs, 256-context summary, manifest, and replay.sh. Run sha256sum -c SHA256SUMS, then sh replay.sh 1 (choose available CPU). Build script uses readelf -rW to reject code relocations, objdump -d --disassemble=SYMBOL to extract bodies, .balign 128 followed by .fill OFFSET,1,0x90 before each symbol, .byte exact extracted body, .size and .note.GNU-stack. GCC -O2 -fno-ipa-cp -fno-ipa-sra -no-pie. Bench derived from preceding direct.c with BLOCKS=24. For offsets 0/16/32/48, both bc/cb orders and direct/indirect, taskset -c CPU ./oOFFSET-ORDER (100+OFFSET) [direct]. The direct loop verifier masks call displacement only. Retain exact raw timings rather than infer universal speed.
