# Extension-only CTZ: static layout timing and soundness follow-up, 2026-12-03

Continuation of draft #197; previous qualified compiler evidence at 84cb989b0c3d4fbf5fb3462336d4a8e473793cd7. Zeno main freshly resolved to 4160086fb9d19f3ebe25047e69b1caa467aa74fd; upstream main 7e00d84d73b31a68b27c619f57a4377028650c73 has the same inst.isle (8a9eeb4820fac7dee2ede4ffb852085beeb05d15) and lower.isle (e9c6c6f27681b7d6489c66d1048dcf4c963f0f3f) blobs. No new upstream build on current main. Previous compiler CI 46968831687 qualify success; synthesis CI 46571426352 all three jobs success.

## Executed independent timing

Original compiler artifact archive SHA256 ecb0b3b4b445a19f943828a167e3a8ab7c4b4c8ebc4a7e4b638af7719641fe38, upstream build e7238f7011619a4832794f36db8ff685ffc7eff8. 64 original affected object hashes and text bytes checked; 32 context pairs deduplicate into 16 body pairs including contract keys. Static assembly uses exact extracted bytes. Tested offsets 0, 32, 48 modulo 64, both symbol orders, direct and indirect calls, uniform and half-zero inputs with random upper bits. AMD EPYC 9V74 virtualized host, single allowed CPU, 24 randomized paired blocks per context, 16,384 calls per timed variant, 5 warmups. All 192 linked symbol size/address-modulo/body hashes matched. No aggregate oracle checksum failures. C harness invokes relabeled bodies with raw uint64 arguments/returns: observed zero upper result bits for these concrete i32-return bodies, not a general ABI contract.

384 contexts, 9,216 paired blocks. Descriptive percentile bootstrap intervals (1000 resamples, no multiple-comparison correction):

| Dispatch | Fixture | Faster | Slower | Inconclusive |
|---|---|---:|---:|---:|
| Direct | CTZ |62|0|34|
| Direct | Multiuse |72|17|7|
| Indirect | CTZ |28|12|56|
| Indirect | Multiuse |13|6|77|
| Total | |175|35|174|

Direct CTZ context medians candidate/baseline 0.9598–1.0198; direct multiuse 0.9223–1.0269. Indirect context medians 0.6691–1.3074. Worst indirect i8->i32 non-BMI1 CTZ offset32 candidate-first, uniform: 1.3074 median (descriptive interval 1.2927–1.3160). Best indirect context i16->i64 BMI1 multiuse offset48 candidate-first, half zero: 0.6691. Timing cannot isolate intrinsic sequence costs from symbol placement, callsites, register allocation, virtualization and frequency; no universal speed claim. Existing 10.52% aggregate byte saving of affected fixtures stands, not application size. No new SMT/refinement proof in this experiment. Replay archive retained in run conversation as ctz-extension-timing-20261203.zip, SHA256 cd4f27c6c0b9e6d7c9fce46767f159140cb266097988126f62c81fb5ede843ac; includes Python driver, C harness, exact bodies/contract mapping, all CSVs, linked identity receipts, host/tool metadata, summary and manifest. Requires original artifact archive (CI run 46968831687, artifact 15653649493).

## Compiler soundness checkpoint

Experimental branch commit 4ffc4c251f118ce02780d453880945397898d370 expands existing A/B script to add a dominating CTZ across blocks, arbitrary-value phi negative control, and 20 CTZ results stored before an opaque SysV call and consumed afterwards. Callback mutates input memory and clobbers caller-saved GPRs; native oracle checks return, stores and callback effects; correlated memory inputs, not Cartesian exhaustion. Requires actual stack traffic in pressure fixtures as a screening signal, not proof that a particular CTZ value spilled. CI run 47075656356 observed in progress; no claimed new compiler result. On next run inspect logs and emitted objects, confirm actual CTZ spill/reload paths and any adverse correctness/size cases before promotion. Keep earlier negative timing evidence. No new native Zeno synthesis attribution for this candidate, no full VeriISLE proof, no upstream PR, no main/release mutation. Human review and upstream contributor approval remain unconfirmed.
