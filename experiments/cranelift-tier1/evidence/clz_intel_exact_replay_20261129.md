# CLZ exact compiler-object replay on Intel — 2026-11-29

Resume draft #197, research/tier1-bitselect-x64-20261123, previous head 0129d42911d7c6ca1bf21a41af9f01cd1a7be815. ZenoFCIS main 4160086fb9d19f3ebe25047e69b1caa467aa74fd, Wasmtime main and pinned compiler b738a89287bb78e51c06ac9624014bbda3c1429f. The original 2.7 machine-code branch at 3267216ee68bed6eeb541ef5e20dc3fa1e599b98 and ZAL integration at 47470843f69a8cfe5b8555818170d0a77da01955 retain the bounded palette / separate decoder / SMT / artifact workflow. Current experiment is not a new native ZenoFCIS BSR synthesis or a new VeriISLE proof.

## Executed experiment

Source bundle clz-zero-density-replay-20261128.zip independently matched SHA256 7e0963ab71c55e74d7a5c10320708ab44d6c756d4b9970c9665a6edc779e398e; objects.json SHA256 edf6cbf2c462e4e8380314e8615ecd4061493cc4bc4944c3ca63f4fb849b1f3e; replay_density.py SHA256 fa830b2f1927cb41eb67bfab4584f85698760dd99e5a271bc1eeb89c8048ade1. Ran the unmodified replay script four times, two library load orders on each of logical CPUs 0 and 2, on one KVM Intel Xeon Platinum 8573C, family 6 model 207. CPU supports LZCNT; compiler objects explicitly disable it. Not evidence about all Intel CPUs or actual legacy non-LZCNT hardware.

Each process independently checks SHA256 of 24 fallback objects, decodes instruction bytes/count and checks body digest, relinks and checks native return values. 768 randomized measurement blocks per pass, 3,072 total; 524,288 CLZ operations per timed variant per block. 3,072 individual oracle warmup calls and 294,912 timed calls checked via aggregate return sums; no mismatch. Four passes use deterministic inputs, 0, 1/16, 1/2, 1 input-zero probabilities, both widths, both optimization levels, independent and dependent modes. Actual BSR operand zero rates are separately recorded. Timings are elapsed wall clock with descriptive 95% paired bootstrap intervals, unadjusted for multiplicity, one virtualized host.

## Results

Positive percent is slower. Across width, optimization level, zero-density contexts (16 per candidate), independent-input narrow XOR had positive medians in all four passes in 15/16 contexts and reversed CMOV in 16/16. All four intervals excluded zero in the slower direction for 7/16 and 8/16 respectively. No independent-input context was reliably faster in all four passes. Dependent inputs had no context with all four intervals excluding zero in either direction. Ranges below are arithmetic means of the four paired medians per context, then min/max across eight settings per width.

| Candidate | i32 independent | i64 independent | i32 dependent | i64 dependent |
|---|---:|---:|---:|---:|
| Narrow XOR | +8.95 to +14.08% | +9.26 to +14.45% | -0.95 to +2.50% | -2.41 to +2.47% |
| Reversed CMOV | +10.11 to +15.80% | +9.56 to +15.76% | -1.64 to +0.99% | -2.23 to +2.20% |

Example i64 independent speed, no zeros: narrow XOR +13.04%, +12.04%, +19.76%, +12.95% in four passes. Baseline vs XOR 194 vs 163 emitted bytes, swap 164. Actual BSR destination already tied to loaded source in all three objects; the earlier hand-assembled untied-register dependency hypothesis does not explain this result on its own. No causal microarchitectural claim.

## Decision and next experiment

Reject both CLZ XOR variants for unconditional generic speed optimization; AMD gains from prior experiments do not transfer to this Intel host. No whole-module text saving was previously measured, so a size-only variant is not automatically justified either. Keep the mathematical and byte-size evidence as negative profitability knowledge. Prior conditional inductive SMT obligations apply to the same objects, not rerun; no full ISA/ABI/VeriISLE refinement claimed. No upstream submission or main mutation. Do not repeat the same benchmark as the next research step: either qualify a materially different dependency/flag scheduling candidate or pivot to a more promising narrow integer lowering, using actual compiler-emitted code across CPU contexts.

## Replay bundle and receipt identities

clz-intel-exact-replay-20261129.zip SHA256 ec04c7ab2aceddca8e1481c87401da225f01f677b0dc5f764d72cbc2a5d89b7f (session attachment; contains unchanged replay script, 48 archived objects, patches, CPU metadata, four raw receipts, deduplicated catalog of 10 fallback body hashes and 64 paired context comparisons).
intel-catalog.json SHA256 52a66d0f88a5687bdcc1baf7d2562a113661c1c796be294e5d1d8dd9ebbeca42.
Raw receipts:
- CPU 0 baseline-xor-swap: a79664d003b7ec15750d56fee4c2986fc041aae13b03e125d77ce449242f5021
- CPU 0 swap-xor-baseline: b635e33c2c2ff148e2ba565199a08341c96327d912a4d42eb8a2912590334bb5
- CPU 2 baseline-xor-swap: a374347b953d931321956f401c3b1e3eb580822d17b3714030501f2f129f9c94
- CPU 2 swap-xor-baseline: c55533a4d0e93da75ff69c0fe8221d9f1fa756a6f7cda7b5b491a90d68429957

Reproduce with the prior archive and `taskset -c <allowed-cpu> python3 replay_density.py <directory> baseline xor swap`, then reversed order. Preserve receipts before repeating with a different CPU. Prior proof checkpoint c6c81d51eb438deccd3a980064fc97ee7314d861.
