DONE

> Note, 2026-11-17 (2.8): the judge's default changed to repair mode with K = 4; fibre mode stays opt-in. What this
> report says about the default describes the judge before that change. See `integrations/zal/SHIFT_WITNESSES.md`,
> "Default mode".

Quality assurance on our own open-source tool, run offline. Base: `0e5c285e`.
Feature commit: `74f9f64f`; qualification, documentation and their checks are
committed locally on `lead/2.8-zal-fibre-feedback-20261115`. Started
2026-11-15 23:59:56 UTC; completed within the caller's 150-minute allocation
(expiry 2026-11-16 02:29:56 UTC). No network, sub-agents, pushes, native builds
or owner questions. Verdicts are finite checked on the declared domains.

## Interface

Use `--witness-mode fibres` on `run.py shift-check CARD --budget-work B --out DIR`
or on `--candidates SCOPE`. The same mode is available through `check`,
`check_path`, `candidates`, `replay` and `replay_path`. No seed or K applies;
irrelevant parameters refuse by name. A mode fits the stage-1 design: feedback
selection, billing and replay already share its policy boundary.

`evidence.fibre_report` gives every encoded target input's size, current target
answer set, number of failing source inputs, class and repair information.
Fixable entries list all acceptable target answers. Conflicting entries list an
inclusion-minimal conflicting subset, with each input's complete acceptable
target-answer set. Empty fibres are present. Totals count fibres and failing
inputs by class. Unknown entries and full-domain counts use null, with a reason.

The mode retains the legacy first witness per failed obligation, omits diagnostic
rows, and includes the stage-1 per-obligation `failure_counts` from first-k K=1.
For multiple current witness answers, a source input fails once if any current
answer is unusable; an empty current answer set also fails it. These per-fibre
diagnostic counts are independent of the requested obligations; `failure_counts`
retains the judge's original obligation semantics.

Decision forms, including false answers, witness-search forms and the judge's
finite model/export relations are supported. Both declared decoder interfaces
work. A missing decoder refuses `fibres witness-mode requires a decoder`;
an unsupported form names its endpoint and form, for example
`fibres witness-mode unsupported source form: optimization`.
[Complete interface and billing definitions](/home/trevormoc/zf-builds/sol-28-zal-fibre-feedback-1/repo/integrations/zal/SHIFT_FIBRES.md).

## Definitions and tests

For F(y) = {x : encode(x) = y}, define
A(x) = {z in the whole finite target answer universe : decode(x,z) is acceptable
for source input x}. The x argument is used only by a decoder declaring it.
Bounded decoder faults and outputs outside the source universe are unusable.
The target's current answer set does not limit the alternatives considered.

- **Fixable:** the intersection of A(x) over F(y) is nonempty. The report lists
  that exact intersection. `test_empty_intersection_is_conflicting_and_fixable_answers_are_exact`
  checks both classes and exact answers against independently planted sets.
- **Conflicting:** the intersection is empty. Ordered deletion removes an input
  whenever the remaining intersection stays empty. The test
  `test_conflicting_subsets_are_minimal_by_deletion_including_size_three` checks
  the empty intersection and a nonempty intersection after removing **each**
  retained input. Every proper subset omits such an input and has an intersection
  at least as large, establishing inclusion minimality. Minimum cardinality is
  not claimed.
- **Generated family:** 36 answer permutations, current-answer choices and
  member orders. Its known fibres include redundant constraints, conflicts of
  sizes two and three, fixable fibres and an empty fibre. Additional controls
  cover a singleton empty acceptable set, Boolean decisions, Boolean/integer
  distinctions, x-dependent decoding, alternative decoder faults, multiple and
  empty current answer sets, and encoder faults.
- **Incomplete enumeration:** no class or exact size comes from an unfinished
  encoder partition. Once membership is complete, all verification rows of a
  fibre must have finished. The every-budget-boundary test
  `test_no_fibre_is_classified_from_partial_membership_or_partial_rows` checks
  both gates and a run with completed fibres alongside an unknown last fibre.
  Before endpoint tables finish, their report is explicitly unavailable. Class
  totals count classified fibres; unresolved fibres remain in the unknown class.

Classification is relative to the fixed decoder and target answer universe.
For individually realizable members, a conflicting merge requires an encoder
change; target-only repair cannot work. A singleton with no usable target answer
also exposes an obstruction in the decoder/universe, which splitting cannot cure.
The certificate reveals that case without changing the requested definitions.
[Definition, boundary, ownership and replay tests](/home/trevormoc/zf-builds/sol-28-zal-fibre-feedback-1/repo/integrations/zal/test_shift_fibres.py).

## Differential and replay

- All **24 shipped shift cards and manifests**: raw CLI exit code, stdout,
  stderr, result.json and evidence.json for absent and explicit first match
  frozen stage 1, with no path or metadata normalization. The historical
  3f856596 portable byte golden also passes.
- Outcome split remains **10 Found, 8 Refuted, 1 Unknown, 5 admission refusals**.
- **1,288 fixture invocations:** default and explicit first bytes match stage 1;
  **1,201** admitted comparisons match every remaining judgment/coverage/work
  field and all stage-1 counts, **52** match admission refusals, and **35** lack
  decoders and receive the named opt-in reporting refusal.
- Final integrated qualification: **117 tests pass**. Separately, **9 Python
  JSON boundary tests pass**, including the two new internal-reader inventory
  entries. The numeric-limit check passes. No browser or native tests ran.
- Card and candidate-scope replay reproduce the complete report. Mode mismatch
  refuses `witness-mode mismatch`; modified reports refuse
  `shift evidence replay mismatch`. The worked example's standalone CLI replay
  also reproduces both API artifact files byte for byte.

The differential strips only feedback fields, diagnostic traces, reporting
meters and explicit feedback metadata. It separately compares first-k K=1 counts
against stage 1, recursively through candidate lists. All verdicts come from
the production judge.
[Differential data](/home/trevormoc/zf-builds/sol-28-zal-fibre-feedback-1/logs/differential.json),
[117-test log](/home/trevormoc/zf-builds/sol-28-zal-fibre-feedback-1/logs/differential.log),
[JSON boundary log](/home/trevormoc/zf-builds/sol-28-zal-fibre-feedback-1/logs/json-boundary.log).

## Charged work and output bounds

The stage-1 reporting meter bills

```
witness_work = 5 * (visited_inputs + 1)
             + partition + answers + intersection + deletion + output
```

The five terms are recorded in `fibre_report.work`: target-input and visited-row
partition slots; one membership slot plus every actual decoder term visit per
evaluated input/alternative pair; finite answer-set bitmask intersections;
one deletion trial per conflicting member; and one emitted fibre slot.
Only completed fibres trigger alternative decoder execution. Reporting never
uses the verification allowance. `coverage.work` remains verification work;
`total_work = work + witness_work`. Lists sum their children; unreached or
admission-refused children have zero reporting charge.

Across the 19 admitted shipped invocations: **428,010 verification units**,
**39,239 reporting units**, **467,249 total**. Reporting comprises the unchanged
stage-1 selection charge **14,925** plus **24,314** new units: partition **5,804**,
answers **12,448**, intersections **3,078**, deletion **142**, output **2,842**.
Every measured fixture is checked against the formula. Units are logical work,
not CPU instructions or a wall-clock speed claim. QA CLI allowance: 1,000,000
verification units; manifests retain their own per-candidate allowances.

| Fixture under examples/shifts/ | Verification | Reporting | Result file bytes | Report canonical bytes |
|---|---:|---:|---:|---:|
| T1.json | 34 | 31 | 4,722 | 697 |
| T2.json | 55 | 31 | 4,869 | 692 |
| T3.json | 28 | 41 | 4,791 | 786 |
| T4.json | 24 | 36 | 12,803 | per candidate |
| decision/degree5-control.json | 310 | 31 | 4,958 | 720 |
| decision/euler4.json | 8,986 | 837 | 15,137 | 11,143 |
| degree4.json | 4,317 | 845 | 15,162 | 11,446 |
| degree5-exact.json | 183 | 32 | 4,724 | 765 |
| degree5-no.json | 183 | 32 | 4,412 | 765 |
| euler4.json | 5,350 | 845 | 15,171 | 11,446 |
| identity.json | 24 | 31 | 4,515 | 693 |
| review/c2_broken_decoder.json | 28 | 41 | 4,582 | 786 |
| review/corrupted_evidence_candidates.json | 34 | 36 | 13,745 | per candidate |
| review/let_blowup_candidates.json | 146 | 52 | 14,271 | per candidate |
| review/let_blowup_shift.json | 138 | 21 | 4,764 | 695 |
| review/shift_2500.json | 17,502 | 27,505 | 413,188 | 409,274 |
| signed-isqrt/z2_symmetry_bad_decoder.json | 129,857 | 1,346 | 11,080 | 6,831 |
| signed-isqrt/z2_symmetry_candidates.json | 130,650 | 4,396 | 36,557 | per candidate |
| signed-isqrt/z2_symmetry_shift.json | 130,161 | 3,050 | 9,425 | 5,398 |

`fibre_output` names and measures fibre entries (bound T), conflicting-subset
inputs (bound N), fixable answer entries (bound T*M), and certificate answer
entries (bound N*M), for N source inputs, T target inputs and M target answers.
`canonical_bytes` measures the whole fibre report. The existing shared
`zal_notation.core.MAX_BYTES = 2,000,000` bounds each report and complete result
or evidence document. Oversize output refuses by name; no fibre, answer list or
certificate is silently truncated. Tests exercise report, complete-result and
candidate-scope refusal independently. CLI files add one newline byte.

The full-profile control reports all **4,096 fibres**, all conflicting with
singleton certificates. Its report is **870,618 bytes**, complete canonical
result **874,652 bytes**; verification **36,866**, reporting **49,157**, total
**86,023**. The largest shipped result is **413,188 file bytes** and its report
is **409,274 canonical bytes**. [Measurements](/home/trevormoc/zf-builds/sol-28-zal-fibre-feedback-1/logs/measurements.json).

## Planted production defects

Each mutation was applied to production code, compiled before testing, imported
fresh by its named test, and restored in finally. The failing run had assertion
failures rather than syntax/import errors. Every restored test passed and its
source bytes matched the pre-mutation SHA-256 exactly.

| Defect | Named test | Compiled / caught / restored / retest |
|---|---|---|
| empty-intersection-called-fixable | `test_shift_fibres.FibreDefinitionTests.test_empty_intersection_is_conflicting_and_fixable_answers_are_exact` | yes / yes / exact / pass |
| conflict-certificate-not-minimal | `test_shift_fibres.FibreDefinitionTests.test_conflicting_subsets_are_minimal_by_deletion_including_size_three` | yes / yes / exact / pass |
| classify-partial-fibre-table | `test_shift_fibres.FibreBoundaryTests.test_no_fibre_is_classified_from_partial_membership_or_partial_rows` | yes / yes / exact / pass |
| first-mode-one-output-byte | `test_shift_witness.FirstCompatibilityTests.test_first_bytes_match_3f856596` | yes / yes / exact / pass |
| fibres-replay-mode-mismatch-accepted | `test_shift_fibres.FibreBoundaryTests.test_cli_replay_and_candidate_scope_reproduce_reports_and_refuse_mode_mismatch` | yes / yes / exact / pass |

[Defect results and exact hashes](/home/trevormoc/zf-builds/sol-28-zal-fibre-feedback-1/logs/defects/summary.json);
[Source/test manifest](/home/trevormoc/zf-builds/sol-28-zal-fibre-feedback-1/logs/defects/manifest.json).

## Worked example: wrong merges and a wrong target answer

The generated source has ten inputs; the encoder makes fibres of sizes
3, 4, 2, 1 and 0. The decoder is the identity on target answers {0,1,2},
and the target currently returns 0 everywhere. The production judge returns
**Refuted** with four C1-failing inputs. Its fibre report contains:

```json
[
{"encoded":0,"size":3,"failing_inputs":1,"classification":"conflicting",
 "minimal_conflicting_subset":[
   {"input":0,"acceptable_target_answers":[0]},
   {"input":1,"acceptable_target_answers":[1]}]},
{"encoded":1,"size":4,"failing_inputs":1,"classification":"conflicting",
 "minimal_conflicting_subset":[
   {"input":3,"acceptable_target_answers":[0,1]},
   {"input":4,"acceptable_target_answers":[1,2]},
   {"input":5,"acceptable_target_answers":[0,2]}]},
{"encoded":2,"size":2,"failing_inputs":2,"classification":"fixable",
 "acceptable_target_answers":[2]},
{"encoded":3,"size":1,"failing_inputs":0,"classification":"fixable",
 "acceptable_target_answers":[0]},
{"encoded":4,"size":0,"failing_inputs":0,"classification":"fixable",
 "acceptable_target_answers":[0,1,2]}
]
```

These excerpts omit repeated fields, including the current answer 0.
For encoded value 2, propose target answer **2**: it works for both source
inputs without an encoder change. Values 0 and 1 cannot be repaired by changing
their target answers: their certificates have empty intersections, so propose
encoder changes that separate those constraints. In the triple, every pair
still shares an answer; a pair-only diagnostic would miss the obstruction.
The empty fibre imposes no constraint on the target answer.

Totals: **3 fixable fibres, 2 conflicting; 2 failing inputs in each class**.
Verification uses **3,488** units; reporting **170** = 55 selection + 15 partition
+ 60 answers + 28 intersections + 7 deletion + 5 output. The report is
**1,416 canonical bytes**.
[Standalone generated card](/home/trevormoc/zf-builds/sol-28-zal-fibre-feedback-1/logs/worked-example/card.json);
[Complete report and judge evidence](/home/trevormoc/zf-builds/sol-28-zal-fibre-feedback-1/logs/worked-example-cli/evidence.json).

## Negative memory, ownership and qualification history

[logs/negative-memory.jsonl](/home/trevormoc/zf-builds/sol-28-zal-fibre-feedback-1/logs/negative-memory.jsonl) contains
**17 records: 5 scoped failures, 1 source-pinned counterexample, 11 soft lessons**,
plus 15 append-only resolution events. They were admitted and updated through
`~/.claude/skills/negative-memory/nm.py` using this lane's NM_STORE. Records pin
production/log hashes, exact commands and verdicts; qualification manifests pin
the test hashes. Soft records
include the attempted representation, missing premise and revisit triggers.
No family is pruned from one witness. No remote mirror was contacted.

Relations and compiled programs remain immutable. Completion counters,
partition tables, masks, feedback and meters are exclusive invocation scratch.
The reporting evaluator receives owned environment snapshots. Returned report
values are freshly decoded, and parent replay evidence gets its own child-report
snapshot. Ownership tests check caller inputs, independent invocations and
parent/child snapshots. Production source hashes match the final differential
and every defect-restoration manifest.

Tests failed before feature implementation. The initial control predicate
exceeded a generic helper bound; it now uses its exact expression-node count.
A new ownership test caught and fixed a candidate/parent alias. The injected
transport test was corrected for the bound's own emitted decimal digits. One
initial negative inventory run overlapped a read-only measurement script; that
run was discarded and repeated serially. All final qualification jobs ran
serially on inherited CPU 14, nice 19, Python -B under
`prlimit --as=12884901888`. Disk preflights enforce the 6 GiB free-space stop.

The initial generated worked card retained output-relative paths and correctly
refused standalone replay. The qualifier now resolves its output directory.
Fresh artifact-phase checks and CLI replay pass; status, claims, work and the
complete fibre report match the original. The 117-test differential is reused
on identical production/test inputs; its exact executed qualifier is retained.
Only this post-test artifact-path fix and the separately checked reader
inventory/documentation changed afterward.
[Source-bound evidence-reuse review](/home/trevormoc/zf-builds/sol-28-zal-fibre-feedback-1/logs/qualification-source-review.json);
[Focused artifact-path check](/home/trevormoc/zf-builds/sol-28-zal-fibre-feedback-1/logs/worked-example-path.log).

## Reproduce offline

From this lane root, create frozen stage-1 sources, then run each command to
completion before the next Python job. Use fresh output names if rerunning.

```sh
mkdir -p tmp/stage1
git -C repo show 0e5c285e:integrations/zal/shift_check.py > tmp/stage1/shift_check.py
git -C repo show 0e5c285e:integrations/zal/shift_witness.py > tmp/stage1/shift_witness.py
TMPDIR="$PWD/tmp" prlimit --as=12884901888 nice -n 19 python3 -B \
  repo/tools/qualify_shift_fibres.py --baseline "$PWD/tmp/stage1" \
  --out "$PWD/logs/replayed-differential.json"
TMPDIR="$PWD/tmp" prlimit --as=12884901888 nice -n 19 python3 -B \
  repo/tools/check_shift_fibre_defects.py --out "$PWD/logs/replayed-defects"
```

This report is mirrored in `repo/FIBRE_FEEDBACK_REPORT.md`; earlier stage reports
are retained. All requested feature, differential, replay, work, output-bound
and planted-defect checks are complete within the finite declared scope.
