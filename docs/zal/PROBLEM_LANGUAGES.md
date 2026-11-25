# Problem languages in 2.8

An issuer pins the finite problem and its executable inputs. A proposer supplies typed words over the issued operators and literals. The standalone checker takes the pinned issue, the submitted language bytes and a candidate. The issuer trusts the installed checker and the issue's pinned evaluator. Table verification runs that evaluator on the original. For cards the named family judge decides the constructed program. For readings the ladder supplies parsing, normalization and singleton evaluation.

## What the check decides

Run `python3 -I -B integrations/zal/language_verdict/__main__.py KIND --issue I --language L --candidate C`. Omit `--candidate` for admission. Each kind reads the pinned issue files and returns one `zal/language-verdict/2` document carrying the input digests and check evidence. The issue and language digests bind the input bytes. The candidate digest binds canonical JSON, with a null digest for an absent or null candidate. The check runs independently of the session ledger.

| Kind | Statement checked | Positive status |
|---|---|---|
| `admission` | The language bytes satisfy the pinned profile: ordered grammar, signatures, allowed operators, literals and issue allocations. An issue without tasks can return `admitted`. | `admitted` |
| `scalar` | One candidate term, identified by its rank in the issued grammar, matches the verified original outputs on every issued row. A refutation reports `candidate-term-refuted` with the lowest failing row and both observations. | `qualified` |
| `card` | At least one proposed design, reconstructed from exact ranks, projections, literal operands and encoder tables, replays on its issued bindings under the named family judge, whose module name and file digest the verdict prints. Every instance must return `Found` with completed coverage. | `card-qualified` |
| `reading` | The named definition's generated statement parses to the same normal form on all seven ladder rungs and agrees with strict evaluation on the issued carrier rows. | `reading-checked` |

A failed term returns `candidate-term-refuted` and its first mismatching row. An open candidate or ordinary refusal returns `no-verdict`. An interrupted check returns `incomplete`. Standalone verdicts exit 0 for a positive statement, 2 for a refutation, refusal or interruption, and 3 for a trusted disagreement. The separate `--claim` door returns `not-offered` at exit 2. [Verdict CLI](../../integrations/zal/language_verdict/cli.py)

For integer success the reading checker requires a sole output occurrence in a required equality with an output-independent right side. On faults every output occurrence must be guarded by definedness. The checker replaces the equality with its output-free residual and tests the opposite definedness on each issued tuple. Boolean readings check both outputs and both definedness values. Reported arithmetic guards come from the parsed implication into definedness. The finite scope is the product of the issued argument carriers for that word. [Reading checker](../../integrations/zal/language_verdict/reading.py)

## Run an issued task

Run these commands at the repository root. The issuer supplies the files and the native worker. The optimized fixture identifies itself as `zeno-fcis 2.7.0`.

```sh
python3 -B integrations/zal/language_revise.py plan --issue issue.json
python3 -B integrations/zal/language_revise.py open --issue issue.json --plan-sha256 PLAN_SHA --session session
python3 -B integrations/zal/language_revise.py packet --session session --revision 0
python3 -B integrations/zal/language_revise.py candidate --session session --revision 0 --id first --file language.json
python3 -B integrations/zal/language_revise.py render --session session --language LANGUAGE_SHA --rung plain
```

Use the planner's `plan_sha256` and the candidate reply's `language_key`. The ledger stores the isolated child's verdict bytes and projects them for first publication and exact retry. Readback of task results verifies the issue, original submission, candidate, admission and stored task decisions. An exact retry uses the same attempt ID, prior revision and submission bytes. Full feedback gets scalar labels from verified task verdicts. Adapter failures record their reason and retain the checked prefix, with `not-run` for the untouched tasks. Full submission exits 0 when admission and every task succeed, 2 on an ordinary refusal, refutation or stop, and 3 on a trusted disagreement. A successful packet read exits 0. [Session ledger](../../integrations/zal/language_revise.py)

In the verdict arm feedback is one `recorded` per task. In the blind arm feedback is empty. Both arms return `recorded` and exit 0 on a recorded candidate or render, including a language with an admission or adapter refusal. Session protocol errors such as a stale revision or an unknown language retain their own dispositions. Full render reports actual admission and the checked adapter outcomes. It returns intact word decisions with all seven rungs and a separate view of the selected rung. Zero definitions give `reading_status: not-run` and exit 2. The full render exit also accounts for the adapter's outcome.

A `zal/language-issue/2` pins the question, adapter, base, profile, limits, tests, manifest, arms and worker. Each populated learn issue must pin the executable. Plan, open and every standalone kind verify **every** scalar table before accepting the issue. The verifier checks the original ABI with `loop meaning` under the pinned worker's domain ceiling. When the issued input domain matches the native domain, it compares the worker's `zeno-fcis/loop-meaning/1` key with a digest of the ordered table. The native format hashes the ABI, signed-i128 output frames, ordered blocks and tuple count. On a narrower issued integer domain it calls `loop evaluate --original-values` for each issued input. Input and output sorts must match the original ABI. The verdict records the worker, original, table, method and row count. An issuer can generate a table from a draft with `language_table.py derive --issue I --task T --out TABLE`, then pin the resulting bytes in the task. [Table verifier](../../integrations/zal/language_verdict/original.py) · [Native key format](../../crates/zeno-fcis-cli/src/loop_doors_command.rs) · [Table CLI](../../integrations/zal/language_table.py)

A joint issue stages its pinned inputs and passes the named joint request admission. The three binding roles are development, held-out and replay-held-out. Replay must cover the held-out bindings. The checker rebuilds one canonical card per design, invokes the family judge and checks the returned binding lists. The plan's identity includes the effective base card, endpoint predicates and bounds, axes, typed projections, decoder skeleton, binding sets, budgets and selection settings. Each issued encoder table replaces its designated slot before judging, so that slot's template value drops out of the key. Display IDs and transport paths may vary for the same problem. [Joint admission](../../integrations/zal/shift_joint.py) · [Card checker](../../integrations/zal/language_verdict/joint.py)

The language file has schema `zal/problem-language/1`. It retains the base grammar and adds definitions with an identifier, argument sorts, result sort and indexed body. For example, a unary integer word for triple has body `["add",["add",["arg",0],["arg",0]],["arg",0]]`. Arithmetic checks every intermediate. The reading carrier derives from issued port values; a missing carrier or one over the issue's allocation leaves that reading open. [Definitions and admission](../../integrations/zal/problem_language.py)

The session phases are `development`, `incomplete` and `sealed`. A committed incomplete phase retains its revision and original reason if the issue or result rows become unavailable. The response identifies the unavailable evidence separately.

## Opt-in Boolean vocabulary synthesis

`language_synthesis.py` is a newly admitted, opt-in 2.8 tool. It accepts only
the two pinned four-port Boolean templates, `copy_sync` and `selector`. Run it
from the repository root.

```sh
python3 -I -B integrations/zal/language_synthesis.py choose --family selector
python3 -I -B integrations/zal/language_synthesis.py derive --family copy_sync --family selector
```

**Exact at surface cut 12.** At the default bounds, either template alone
selects the same XOR word. The issued templates enumerate their issuers'
complete key spaces. The word makes all 20/20 `copy_sync` keys and all
140/140 `selector` keys surface-expressible, which accounts for the 10/10
held-out surface result in each family. The replay checked agreement between
the issuer, the truth-vector fold, and the standalone verifier.
**Bounded (2.8 ceilings).** Native learning stopped at the work ceiling in
every measured arm.

The word bounds are pinned constants confirmed by `derive`. The optional
`--body-cap` and `--formal-cap` flags can only tighten them. Adding a family
requires a code change. The `zal/problem-language-selection/2` receipt's
`input_sha256` binds the template paths and byte digests, effective caps,
base language, empty-or-singleton library shape, versioned ranking
objective, the inline launcher digest and the versioned module manifest.
`inputs.launcher_sha256` hashes the exact UTF-8 text the child runs via `-c`.
The versioned `inputs.module_manifest` maps paths relative to
`integrations/zal` to SHA-256 digests of the source bytes the
worker compiled, including the bootstrap and synthesizer. The synthesized
language is in the receipt's `language` field. [Synthesis command](../../integrations/zal/language_synthesis.py)

The worker reads only its supplied templates as synthesis inputs. An audit hook
refuses file opens, directory listings, process creation, ctypes and sockets
during synthesizer module initialization and scoring. Kernel limits refuse new
processes and descriptors on unprivileged Linux. The guard checks for accidental
reads. Code that reads on purpose is outside its scope, as are preloaded
dependency initialization, file metadata, and path changes. The interpreter and
standard library are also outside the guard and the receipt's source binding.

## Claims refused in 2.8

| Requested claim | Reason for the release decision |
|---|---|
| `joint design attribution` | A replay verifies the executable card on its bindings. Earlier encoder labels disagreed with executed branches. No registered held-out benefit supports publishing a design attribution. |
| `certified-empty` | In the Fable review a missing production allowed the generator and its chart to agree on a false exclusion. A search without a qualifying witness cannot issue an exhaustive negative in 2.8. |
| `general integer readings` | The checked relation is restricted to singleton calls and the parsed output-equality fragment. |
| `scalar credit` | In the reviewed controls a changed shared-declaration printer awarded credit to a program the release gate refused. |
| `transfer scoring` | Different IDs for one executable produced a spurious cross-family gain. At the round-8 review of `9d84c515`, the archived five-arm comparison and both joint fixtures scored transfer-not-demonstrated. |
| `automatic completion` | The bounded Boolean proposer produced a witness on eight development inputs. Matched held-out controls have yet to show a benefit. |

Each command accepts `--claim` followed by one of these exact names and returns exit 2 with the named reason. The standalone check, the session ledger and the table command share one refusal table. The claim table names the retired operations and their reasons. [Release policy](../../integrations/zal/language_verdict/claims.py) · [Release regressions](../../integrations/zal/test_language_offer.py)

## Allocations and external profiles

Every issue supplies positive integer limits with unit, basis, reason and evidence. The planner checks their form and the bounds imposed by the pinned worker. The caller chooses the work, cells, rows, expansion, roots, attempts and call budget for the question. A parser refusal or incomplete run leaves the obligation open. The following quantitative limits also apply to the tools used by PLG.

| Limit | Basis and scope |
|---|---|
| Native learner work, storage, examples and ingress | The pinned `zeno-fcis loop learn --help` defines maxima of 2,000,000 work, 1,000,000 cells, 4,096 tuples and meanings, 10,000 conflict subsets and 65,536 document bytes. The native spec validator rejects more than 64 examples. The interface only accepts reductions in search allocations. At `9d84c515` reduced Boolean copy qualified at 1,614,118 work and 542,208 cells on 16 assignments. These measurements size that fixture only. [Learner API](../../crates/zeno-fcis-loop-doors/src/learn.rs) |
| Scalar syntax and width | PLG must produce a declaration accepted by the installed parser. Its ABI admits eight ports or formals, 32-byte names, 12 surface nodes, 20 operators including definitions, 32 literals and 256 expanded nodes. The pinned expression profile bounds text at 8,192 bytes, parse trees at 512 nodes and returned depth at 128. Hole syntax permits 16 dimensions, 16 choices per hole and range width 65,536. PLG emits closed words without holes. These are external worker acceptance conditions. Signed-i128 is the arithmetic representation. [Expression profile](../../crates/zeno-fcis-loop-doors/src/expr.rs) · [PLG syntax](../../integrations/zal/problem_language.py) |
| Task output table | Each scalar task's pinned table carries at most the native worker's 4,096-tuple ingress maximum, the ceiling `loop learn --help` advertises for meanings and rows. The canonical byte bound includes the longest task identifier, the document frame, the separators and 4,096 minimum signed-i128 values. [Table command](../../integrations/zal/language_table.py) |
| Parser and transport depth | The pre-descent guard counts three descents to an atom plus four per nested printed negation. 47 fit under 192 and 48 exceed it. That measurement in `expr.rs` names rustc 1.97.1. The round-9 suite ran rustc 1.87.0 on 1 and 2 MiB test threads, with peak stack unmeasured. At `9d84c515` depth 123 qualified with 245 nodes, and each depth from 124 through 128 reached the contained JSON boundary. The JSON envelope follows serde_json's depth 128. The session event envelope adds four levels. [Transport](../../integrations/zal/language_revise.py) |
| Worker and supervisor | The versioned finite-data and group-resources contracts prescribe 64 MiB memory, 25 CPU seconds, 16 MiB file size, 64 open files and 64 group tasks. At `9d84c515` the pinned optimized worker's 41,216,969-byte text section fit at 64 MiB and the worker exited on signal 11 before printing at 32 MiB. The supervisor defines a 1 MiB output buffer, 16 staged entries and highest CPU index 8,191. The native loop supervisor's 25-second bound includes 20 seconds for the session and five for startup, grace and teardown. That five-second allowance has no measured least-sufficient value. An issued `check_calls` allocation counts native and standalone calls per invocation. A standalone call charges one decision and any native calls it makes to verify the issue. An optional legacy `deadline` enables a watchdog, shared with children. The pinned native binary also enforces its own process safeguards. The historical trial is refused in 2.8. [Containment policies](../../crates/zeno-fcis-cli/src/containment_policy.rs) · [Supervisor](../../crates/zeno-fcis-cli/src/checker_process.rs) |
| Ladder | Defaults of 2,000 characters, 400 tokens, 1,024 nodes and 250,000 chart items have no numerical derivation; they are kept because all 105 shipped parses fit, reaching 434 characters, 97 tokens, 45 expanded nodes and 2,803 items. Depth 80 leaves a measured frame margin on the tested Python callers. [Measurements and overrides](ladder/LIMITS.md) |
| Joint and machine profiles | The registered product or conditioned join implements one or two axes. One diagnostic witness is the smallest positive sample. Each issue supplies positive fold, probe, replay, row and work allowances. The bounded-machine parser defines 64 KiB source, eight states, eight events, 96 statements, integer magnitude 32,767, 64 values per variable, 4,096 configurations, 16,384 tuples and 64 within/trace steps. Those are constraints of the external machine judge. [Family judge](../../integrations/zal/shift_family.py) · [Machine profile](../../integrations/zal/behavior2.py) |
| Common notation | The external notation validator admits 16,000 characters per string, 2,000,000 bytes per document, 512 term nodes, depth 64, 2,048 edges and 128 primitives. JSON containers add at most two levels per term level, and the document byte allowance bounds the number of JSON nodes. [Notation profile](../../integrations/zal/zal_notation/core.py) |

At `9d84c515` the binary regression used six choices, six slices, twelve probes and 24 whole-card opportunities. Its 1,022 work allowance included 24 uncounted extra operations per source row. The current fixture counts three five-node projections, one literal, three body operations and the two nodes around the hole. Eight rows give 830 + 8 × 21 = 998 work. The two-hole and grid fixtures measure the largest filled template and generated decoder. For each additional node they add one step per issued machine row to the search and replay budgets. Review measurements, transport limits and external profiles each have their own scope. [Executable regression fixtures](../../integrations/zal/test_language_universes.py)

The ordinary regression carries the inherited depth and root ceilings and budgets calls from the maximum fixture task, attempt, row and reading counts. Boundary tests exercise exactly the issued work and one additional call. The pinned worker retains its own watchdog. [Fixture settings](../../integrations/zal/language_test_support.py)

SHA-256 pins occupy 64 hexadecimal digits. The archived commitment format uses a 64-digit hexadecimal nonce, filled by 32 random bytes. The seven rungs and the signed 128-bit arithmetic domain are fixed by their respective formats. [Issue loader](../../integrations/zal/language_verdict/issue.py) · [Reading profiles](ladder/README.md)

An interruption returns `incomplete` with exit 2. The caller can repeat an interrupted
`open` with the same plan and session path, or an interrupted `candidate` with the same
attempt ID, revision and bytes. Completed task verdicts are replayed before the producer
continues. A reservation consumes one attempt across its exact retries.

## Finite gates

The independent scalar enumerator builds typed syntax by size and child-size compositions. An independent evaluator supplies the expected first mismatch. Every generated rank goes through the standalone checker, including expansion refusals. The tests also check the first unissued rank of each grammar. The addition fixture has 102 ranks on four input pairs, with 20 qualifying and the first at rank 24. Other fixtures cover binary subtraction with reversed formals, Boolean identity and negation, an increment word with a literal, mixed Bool/Int ports, and a three-node expansion boundary. [Rank and card universes](../../integrations/zal/test_language_universes.py)

For the PLG stay, literal, flip, identity, binary-word, two-hole and grid-predecessor fixtures the oracle enumerates every rank tuple and every encoder map. It supplies its own projected expressions, fills the decoder using the flat fixture semantics, constructs the encoder and compares the complete canonical card bytes and judge input files. One family invocation then supplies the per-binding decisions for that exact card. A separate session comparison checks all returned encoder maps against the flat search. These finite checks depend on the installed family judge.

An independent isolated interpreter observes modules loaded from repository paths after successful dispatch. The gate checks exact sets for learn admission, scalar and reading, and joint admission, card and reading. Learn admission, scalar and reading load 8, 9 and 10 repository modules. Joint admission, card and reading load 47, 47 and 49. The verdict's names and SHA-256 values are compared with the observer's files, including dependencies under `tools/`. [Import and publication controls](../../integrations/zal/test_language_publication.py) · [Production fault driver](../../tools/check_language_verdict_defects.py)

## Earlier measurements

These are historical results. In the round-8 review of `9d84c515`, fresh qualification required the original executable or whole card. The additional paths that review found could disagree with those originals — credit, exhaustive negatives, feedback and scorer provenance — are refused in 2.8 and their code is deleted.

| Fixture at `9d84c515` | Observation and scope |
|---|---|
| Scalar development | The first translation packet supplied both labels. The first proposal exhausted the cut and the revised `x+2` witness qualified at rank 2. A separate `5x` repair qualified at rank 2. Direct projection of `c` over 0..3 passed, and `c+0` refused. Native replay accepted the two nested-double candidates. One needed argument 2 beyond the two-row reading allocation. |
| Whole cards | The independent 24-design enumeration gave four wins at rank 3 and four at rank 5. In the two-hole control, four of 16 designs won on C=1,2, all at ranks (2,1), and all four passed C=3. All four base wins survived each of six collision-prone input names. At `9d84c515` all three unchanged joint archives replayed at exit 0. The ten shared-win rows contained 40 agreeing replays. Four of eight charged probe instances in one generated row refuted. |
| Scalar copy | On 16 assignments through size seven, flat enumeration and the truth-vector fold agreed. Full base had 22,140 roots and no solution. Full supplied had 60,460 roots and its first solution at 16,284. Reduced base had 4,556 roots and no solution. Reduced supplied had 22,140 roots with the first at 7,788. Full supplied native search stopped after 1,999,951 work. Reduced supplied qualified with 1,614,118 work and 542,208 cells. |
| Selection and scoring | With one permitted submission each of the five arms submitted once. Random skipped bank preparation. Greedy omitted 285 roots and 467 observations from the booked cost. Opposite first verdicts produced the same next verdict-only library. The archived 80-row M5 comparison contained 49 raw wins over all arms. Its unversioned score was refused at exit 3 at `9d84c515`. The pair, singleton and greedy-gap experiments were not run in round 9. |
| Readings | On the all-success two-tuple identity control the evaluator agreed on 336 points. The solver returned 14 unsatisfiable disagreement queries, and its 14 offset counterexamples reproduced. The two-row triple shortened from 926 to 103 characters in the controlled-English and plain readings. |
| Historical builds | The round-9 builder ran 108 PLG tests at `e85fc4a8` and 20 standalone joint tests at `bc79f3f6`. The review ran all 128 at `9d84c515` and compared 60 source-copy pairs. The trial inventory grew from 613 paths at `ba67c729` and `1f44f878` to 618 at `9d84c515`. The historical scorer bound 85 Python/data paths. The delivery checkout held zero of 46 registered executable originals and zero of 46 program documents. |

The review of `1f44f878` exercised two false-award controls. At `9d84c515` a versioned archive under the false-award edit refused its scorer digest at exit 3, and restoring the scorer recovered replay at exit 0. The credit-refused program separately qualified against its original. A changed shared declaration printer nevertheless awarded the same program credit. These controls motivated the current release's refusal of credit and transfer scoring. [Regression fixtures](../../integrations/zal/test_language_revise.py)

## Optional scalar census

`language_revise.py measure --issue ISSUE --language LANGUAGE --task TASK --census-engine ENGINE --census-bytes BYTES`
runs an installed private ADP stage-1 analyzer offline. The issue must name a scalar
learn task and allow full feedback. The byte allowance goes to the analyzer's
preflight. It reports the covered rank prefix, behaviour vectors by surface size,
the number of in-domain programs and classes, and the first target rank for each
size. Redundancy is the exact programs/classes ratio. Empty denominators have no
ratio. The standalone check replays the first reported witness across all sizes.

The measure uses its own invocation. It carries no qualification authority and
writes no session state.
