DONE

> Note, 2026-11-17 (2.8): the judge's default changed to repair mode with K = 4. What this report says about the
> default describes the judge before that change; `--witness-mode first` keeps those bytes. See
> `integrations/zal/SHIFT_WITNESSES.md`, "Default mode".

Quality assurance on our own open-source tool, run offline. Completed within the caller’s 150-minute allocation. Scope: the witness-mode tool change; fresh-card experiments remain with the lead.

## Interface

- `run.py shift-check CARD --budget-work B --out DIR` and explicit `--witness-mode first`: identical legacy results, rows, witnesses and evidence bytes.
- `--witness-mode random --witness-seed S`: one uniformly selected distinct failing input per failed obligation. S is an integer; zero and negative seeds work. No failure count or input-prefix certificate is emitted.
- `--witness-mode first-k --witnesses K`: K smallest distinct failing inputs per obligation in source-domain enumeration order, plus exact `evidence.failure_counts` for applicable obligations, including zeros. K is any positive integer; there is no selection cap. Tests include K = 2**100 and K greater than the full input domain.
- `--replay OLD/evidence.json`: repeat the original mode, seed/K and verification allowance. Replay recomputes the entire evidence card and refuses `witness-mode mismatch`, `witness-seed mismatch` or `witnesses mismatch` by name. Tampered witnesses, implementation identity or allowance refuse `shift evidence replay mismatch`. Cards and `--candidates SCOPE` both work.
- Python: `shift_check.check(document, base=..., budget_work=B, witness_mode=MODE, witness_seed=S, witnesses=K)`. MODE is first, random or first-k. Supply only the parameter relevant to that mode. `check_path`, `candidates`, `replay(document, evidence, ...)` and `replay_path` expose the matching policy options. Irrelevant parameters and nonpositive/bool K refuse.

Random selection uses the stated deterministic PRNG `sha256-counter-be256-rejection/1`. For obligation o, block c is SHA256(UTF8(canonical([S,o])) || NUL || ASCII(c)), starting at c=0, interpreted unsigned big-endian. For F failing inputs, reject blocks >= floor(2**256/F)*F and select rank block mod F. Every rank has the same number of accepted blocks under the pseudorandom-stream model. Multiple failing target answers at one input count once; its first failing answer is the representative. Fixed vectors, a forced rejection, 256 deterministic seeds and the biased-selector defect check qualify this implementation.

Opt-in modes set `rows` to an empty list: legacy rows reveal the entire failure set. Their evidence records `witness_policy` with mode, seed/PRNG or K, and the actual loaded implementation identity. Missing policy means first. First evidence deliberately retains the historical 3f856596 semantics compatibility identity to preserve every byte; source-drift checks still verify actual loaded files. Opt-in evidence additionally pins their actual source closure.

Interrupted verification preserves the judge’s verdict. Random feedback is withheld when enumeration is incomplete; a prefix sample cannot be called uniform over the full domain. First-k retains the smallest established witnesses and reports a null full-domain count. `coverage.completed` distinguishes this case. No partial count is presented as exact.

## Differential qualification

- All **24** shipped shift cards and candidate manifests: raw exit code, stdout, stderr, result.json and evidence.json match frozen **3f856596** for absent and explicit first. The direct differential performs no path or metadata normalization. A committed portable golden additionally replaces only the repository root path before hashing.
- Outcome split: **10 Found, 8 Refuted, 1 Unknown, 5 admission refusals**. All six exit-2 cases are covered; one is Unknown rather than a refusal.
- **1,074 test-fixture invocations**, including dynamically generated model/export endpoints, candidate lists, refusals and every exercised work boundary. **4,297 API mode comparisons** and **96 CLI mode comparisons** agree. Random seeds 0/-7 and first-k K=1/12 run across the corpus; the full-domain control additionally uses K=4097.
- The comparison removes only selected failure/witness fields, diagnostic row traces, and explicit policy/count/size/reporting-meter metadata. Every remaining judgment, coverage and verification-work field matches, including child candidate statuses, retained incumbents, scope, claims and unresolved obligations.
- Generated controls exhaust all 16 failure subsets of a four-input domain, plant exact counts at all five production failure sites, deduplicate multiple failing answers, sweep verification work boundaries, and cover an entire 4,096-input domain.

[Full differential data](/home/trevormoc/zf-builds/sol-28-zal-witness-modes-1/logs/differential.json); [test log](/home/trevormoc/zf-builds/sol-28-zal-witness-modes-1/logs/differential.log); [measurement summary](/home/trevormoc/zf-builds/sol-28-zal-witness-modes-1/logs/measurements.json).

## Extra work and output bounds

The original first-mode judge already enumerates every input and target answer. No additional predicate, encoder, decoder or endpoint enumeration is needed. Selection adds invocation-owned bookkeeping and rank selection. First has zero additional charge.

Each opt-in reporting meter charges one slot per visited input and possible obligation, plus one final-selection slot per possible obligation. The five named failure sites are encoder, decoder, C1, C2 and nonvacuity: **witness_work = 5 * (visited_inputs + 1)** for each evaluated card. This fixed-shape charge avoids disclosing failure counts in random mode. Slots include deduplication, storage/counting and rank selection; they are logical work units, not CPU instructions.

`coverage.work` remains verification work under `--budget-work`; `coverage.witness_work` bills feedback; `coverage.total_work` includes both. Reporting work does not consume the verification allowance, which preserves identical verdicts at tight budgets. Candidate lists sum both meters; admission-refused/unreached children have zero reporting work.

Across the 19 admitted shipped invocations, first uses **428,010 verification units**. Each opt-in mode adds **14,925 reporting units**, totaling **442,935**. The five refused cards produce the same admission refusal before evaluation. Measurements below use the caller’s QA allowance of 1,000,000 verification units per CLI invocation, with manifests retaining their own per-candidate allowances. Byte sizes include the CLI file’s trailing newline.

| Fixture under examples/ | Verification work | Random extra | First-k extra | First-k K=12 result bytes |
|---|---:|---:|---:|---:|
| shifts/T1.json | 34 | 15 | 15 | 3,993 |
| shifts/T2.json | 55 | 15 | 15 | 3,945 |
| shifts/T3.json | 28 | 15 | 15 | 3,950 |
| shifts/T4.json | 24 | 20 | 20 | 10,003 |
| shifts/decision/degree5-control.json | 310 | 15 | 15 | 4,006 |
| shifts/decision/euler4.json | 8,986 | 325 | 325 | 3,752 |
| shifts/degree4.json | 4,317 | 325 | 325 | 3,474 |
| shifts/degree5-exact.json | 183 | 15 | 15 | 3,726 |
| shifts/degree5-no.json | 183 | 15 | 15 | 3,414 |
| shifts/euler4.json | 5,350 | 325 | 325 | 3,483 |
| shifts/identity.json | 24 | 15 | 15 | 3,590 |
| shifts/review/c2_broken_decoder.json | 28 | 15 | 15 | 3,740 |
| shifts/review/corrupted_evidence_candidates.json | 34 | 20 | 20 | 11,560 |
| shifts/review/let_blowup_candidates.json | 146 | 30 | 30 | 11,465 |
| shifts/review/let_blowup_shift.json | 138 | 15 | 15 | 3,982 |
| shifts/review/shift_2500.json | 17,502 | 12,505 | 12,505 | 3,661 |
| shifts/signed-isqrt/z2_symmetry_bad_decoder.json | 129,857 | 310 | 310 | 6,253 |
| shifts/signed-isqrt/z2_symmetry_candidates.json | 130,650 | 620 | 620 | 18,749 |
| shifts/signed-isqrt/z2_symmetry_shift.json | 130,161 | 310 | 310 | 3,785 |

The named **witness_output.entry_bound** is `applicable_obligations * min(K, source_inputs)`. `entries` and `canonical_bytes` measure the selected witness list. The existing shared **zal_notation.core.MAX_BYTES = 2,000,000** bounds each canonical JSON document; oversize transport refuses instead of silently truncating K. A file adds its one newline framing byte.

The full-domain negative control has 4,096 distinct decoder-failing inputs. With K=4,097: **4,096 witnesses**, named entry bound **20,480**, witness-list size **433,067 bytes**, and complete canonical result **869,718 bytes**. Verification uses **36,866** units; reporting adds **20,485**, totaling **57,351** in both opt-in modes. These are measured logical costs and sizes, not a wall-clock speed claim.

## Tests and planted defects

- Final integrated differential: **100 tests pass** after production restoration. The run includes the 63 original shift/check/review/work/value checks, extended review, problem cards and all new mode/replay/generated controls.
- Additional JSON boundary qualification: **9 tests pass**, including exact-number readers, planted lexemes, MCP refusal and the complete JSON-reader inventory. Only Python checks were selected.
- Each feature’s tests failed before its implementation: [random/compatibility red](/home/trevormoc/zf-builds/sol-28-zal-witness-modes-1/logs/part1-red.log), [first-k red](/home/trevormoc/zf-builds/sol-28-zal-witness-modes-1/logs/part2-red.log), [replay red](/home/trevormoc/zf-builds/sol-28-zal-witness-modes-1/logs/part3-red.log). Feature commits contain their tests.

| Production defect | Named test | Result |
|---|---|---|
| random-always-first | `test_shift_witness.RandomWitnessTests.test_random_is_deterministic_and_does_not_always_take_first` | Compiled; assertion failed; exact bytes restored; test passed |
| first-k-count-plus-one | `test_shift_witness.FirstKWitnessTests.test_first_k_counts_distinct_inputs_and_has_no_hidden_k_cap` | Compiled; assertion failed; exact bytes restored; test passed |
| first-one-extra-byte | `test_shift_witness.FirstCompatibilityTests.test_first_bytes_match_3f856596` | Compiled; assertion failed; exact bytes restored; test passed |
| replay-accepts-mode-mismatch | `test_shift_witness.ReplayWitnessTests.test_replay_refuses_mode_mismatch_by_name` | Compiled; assertion failed; exact bytes restored; test passed |

The replay mutant demonstrably accepts a mismatched request: its log includes `ValueError not raised`. The first-mode mutant adds one punctuation byte to the emitted scope. All mutations were made in production source before fresh test imports; none was a synthetic substitute implementation.

[Defect summary](/home/trevormoc/zf-builds/sol-28-zal-witness-modes-1/logs/final-defects/summary.json); [source/test manifest](/home/trevormoc/zf-builds/sol-28-zal-witness-modes-1/logs/final-defects/manifest.json); [JSON boundary log](/home/trevormoc/zf-builds/sol-28-zal-witness-modes-1/logs/json-boundary.log). Each defect’s mutated and restored logs are beside the summary.

The first broad driver attempt had three test-instrumentation failures: supplemental runs incremented a cache observer, and two invalid new-option requests had no legacy counterpart. The driver now isolates that observer only for supplemental repetitions and compares valid legacy requests. The focused checks and final full run pass. The initial full-domain fixture also exceeded the existing inputs × answers profile; the corrected singleton-answer fixture reaches all 4,096 inputs. Those earlier failures are preserved and are not counted as passing qualification.

## Negative memory and provenance

[logs/negative-memory.jsonl](/home/trevormoc/zf-builds/sol-28-zal-witness-modes-1/logs/negative-memory.jsonl) contains **14 records: 7 scoped failures and 7 soft lessons**, with append-only resolved statuses. Records follow `/home/trevormoc/.claude/skills/negative-memory/SKILL.md` and were admitted through its nm.py helper with NM_STORE pointing only at this lane’s log. Mutant records pin production/test hashes, exact named commands, quoted assertion verdicts and evidence logs; soft records include representation, blocking condition, missing premise and concrete revisit triggers. No family is pruned from one witness.

Production commits: `cc33edcf` (first compatibility and random), `ff420ce9` (first-k), `7b1e95c0` (replay). The qualification commit adds generated/full-domain tests, replayable differential/defect drivers, shared machine-policy constants and this report. The previous repository REPORT.md is retained; this report is mirrored at the lane root as REPORT.md.

All verdicts come from the production shift judge. Feedback state and meters are exclusive invocation scratch; endpoint inputs and bound policy remain unchanged, and selected results retain no cache alias. No network, sub-agents, pushes, native builds or owner questions were used. Python jobs ran serially at CPU 14, nice 19, with python3 -B under prlimit --as=12884901888. QA preflights enforce the 6 GiB free-disk stop line. Final source hashes are checked against both the differential and restoration manifests.

From the lane root, reproduce the baseline and final checks:

```sh
git -C repo show 3f856596:integrations/zal/shift_check.py > tmp/baseline/shift_check.py
TMPDIR="$PWD/tmp" prlimit --as=12884901888 nice -n 19 python3 -B repo/tools/qualify_shift_witness.py \
  --baseline-source tmp/baseline/shift_check.py --out logs/replayed-differential.json
TMPDIR="$PWD/tmp" prlimit --as=12884901888 nice -n 19 python3 -B repo/tools/check_shift_witness_defects.py \
  --out logs/replayed-defects
```

Qualification finished 2026-11-15 23:54:28 UTC. All results are finite checked on the declared domains.
