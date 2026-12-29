# Independent raw timing audit — 2026-12-13

Existing catalog entry x64.ctz.i16.uextend.i64.sinkable; no new candidate or patch change. Parent timing checkpoint b8087b66822e325962648ee78f17f0f0f10b86e5. Rechecked main pins d490124fd4bdff63bc2130d4129adfa181eff3f5 (ZenoFCIS) and b3e41b606e082e98c8de485942a5543ed6800c8c (Wasmtime), both machine-code WIP branches behind=0, CI runs 48169217295, 48272982968, 48924653430 successful. Frozen patch blob ec107e203ec67a898e67c518d5288ad7f13dc3cd, upstream lowering blobs unchanged. Fork lookup 404, installed repository search empty.

## Raw-data sensitivity analysis (not a new native execution)
Read the previously delivered ZIP ctz-native-timing-evidence.zip, SHA256 eeed1e836c7c58b17492f1912e1f272ed9f58f9e3d11580df02bc895ae4f4439; compiler archive SHA256 dd07038508e8b674ccc57b07b5b884d5c1464e03e244a9afdcaa3c9090af7971. All four member SHA256 values match the parent checkpoint. The actual C and Python Git blob hashes computed from archive bytes (6fcb076d88f8e3f0312a085f6c6404fe38030eb6 and 5b5b2b681d88dab857946116dd2b9fbb83336ba6) match both files fetched at the parent pin. Raw CSV SHA256 a494b68309525b9dd525cd6d9a21c463d15947b50cb6f5498c73475d802c446d. 512 rows, 1,536,000,000 timed calls, 256 two-member pairs; each pair contained one baseline and one patched row with equal checksums. This is a raw-data audit, not independent correctness comparisons of every timed call.

Median paired CPU-time ratio patched/baseline, stratified by observed execution order (16 pairs each) and, separately, pairs with no recorded voluntary or involuntary context switches:

| Mapping | Mode | Target | Baseline first | Patched first | No switches | No-switch pairs |
|---|---|---|---:|---:|---:|---:|
| 0 | Independent | Generic | 1.0304 | 1.0702 | 1.0310 | 31 |
| 0 | Independent | BMI1 | 1.0079 | 0.9545 | 0.9981 | 28 |
| 0 | Dependent | Generic | 0.7560 | 0.7589 | 0.7560 | 32 |
| 0 | Dependent | BMI1 | 0.8663 | 0.8614 | 0.8604 | 29 |
| 1 | Independent | Generic | 0.9944 | 1.0215 | 1.0096 | 32 |
| 1 | Independent | BMI1 | 0.9849 | 0.9957 | 0.9859 | 29 |
| 1 | Dependent | Generic | 0.7559 | 0.7480 | 0.7480 | 30 |
| 1 | Dependent | BMI1 | 0.8286 | 0.9007 | 0.8520 | 28 |

Dependent-chain direction survives both order strata and switch-free sensitivity analysis; BMI1 mapping 1 is order-sensitive in magnitude. Independent-call performance remains inconclusive. This retrospective stratification is descriptive, not a preregistered inferential test or a replacement for the original all-sample summary. No new hardware runs, fresh synthesis, compiler build, or application execution; no isolated instruction-throughput or full VeriISLE proof. Previous two-byte path regression remains. No upstream submission; personal review and accessible fork remain outstanding.

Reproduce from raw CSV in archive: group by (layout, mode, feature, pair), keep row order within each pair, require distinct patched flags and equal checksums, compute patched cpu_ns / baseline cpu_ns, take median within each (layout, mode, feature, first-row patched flag) stratum; separately take median for pairs where both rows have zero voluntary_switches and involuntary_switches. All ratios above rounded to four decimal places.
