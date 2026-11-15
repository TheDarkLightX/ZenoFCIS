# ZAL follow-up lane A2

Started 2026-11-15 05:08:02 UTC. Caller allocation 300 minutes; expiry 10:08:02 UTC.
Base 01b19b58. Offline, Python only, low priority, serial, no agents or pushes.
Finite verdicts are finite checked on the declared domain. No owner acceptance.

| Item | Status | Evidence |
|---|---|---|
| 1 | DONE | 36 affected tests; A2-01 decoder-skip control caught and restored. |
| 2 | DONE | 40 affected tests; A2-02 acceptance omission caught and restored. |
| 3 | DONE | Verified source/target admission and named review refusals; both admission controls caught/restored. |
| 4 | DONE | 58 affected tests; A2-04 runtime value-bound omission caught/restored. |
| 5 | DONE | Shared list meter and exact model/export row work; 3 controls caught/restored. |
| 6 | DONE | 2,500/4,096-case serialization and reasoned structure bounds; control caught/restored. |
| 7 | DONE | 32 measured bounds (157,030 work); true graph/product reasons; control caught/restored. |
| 8 | DONE | 95 affected tests; A2-08 partial-sum overflow defect caught/restored. |
| 9 | DONE | 72 affected checks; A2-09 cache omission caught/restored; measured 89.45%/86.87% work reductions. |
| 10 | DONE | Gemini sign-symmetry cards; 73 affected checks; A2-10 C1 omission caught/restored. |
| 11 | DONE | Decision/witness forms; 77 affected tests; A2-11 and both SP15 controls caught/restored. |
| 12 | DONE | SP19 CLI/MCP, full raw profile and strength-safe projection; 4 controls caught/restored. |
| 13 | DONE | Both machine lenses through 16,384 raw tuples; 3 independent/profile controls caught/restored. |
| 14 | DONE | Scoped native replay/import and pending KB exporter; 89 checks and 4 controls caught/restored. |
| 15 | DONE | Paired templates/finite bindings and stable aliases; 42 checks and 2 controls caught/restored. |
| 16 | DONE | Hygienic generated binders; 44 checks (one native diagnostic skip), seven-rung collision control caught/restored. |
| 17 | DONE | Read corrections/limitations; bounded scope note, three before/after gates, optimum overclaim control caught/restored. |
| 18 | DONE | Design note only: weighted sums/list folds, 14 rung readings and parse-back plan; refusal boundary controls caught/restored. |

Checks and production-defect controls are logged in logs/. Each control restores
production bytes in finally and checks the SHA-256 before a restored rerun.
The disk stop line is 6 GiB free. Initial free space: approximately 12 GiB.

## Item 1: decoder declarations

Decoder optional for C2-only cards; C1 requires one. Every declared decoder is
evaluated on every valid target answer at every strength. Semantic faults and
outputs outside the declared source universe are decoder failures; C1 separately
checks membership in the source relation. checked_parts records attempted inputs,
attempted answers and decoder declaration/completion. Existing T3 now correctly
names decoder. The independent oracle follows that intentional label change.
Before: 32 existing tests pass; four new regressions fail on the old code.
After: 36 tests pass (item01-after.log). A2-01 restores the old C2 skip; its named
regression fails, production bytes restore exactly, and the restored check passes.
No cost, optimum or unbounded claim. Outputs own their snapshots; counters are
invocation scratch and do not escape through mutable caller aliases.

## Item 2: functional answer relations

Functional existence claims require an explicit accepting_output program and
semantic bound on each functional endpoint. Filtered outcomes, not all function
returns, form the answer set. Faults/non-Booleans refuse; full records compare
canonically. Model and regenerated export endpoints are both exercised. Each
requested claim records its tested case count; a zero-case C1 or C2 is vacuous,
returning Unknown unless another obligation is refuted. Complete enumeration
is retained as completed even when the logical claim is vacuous. No change to
the meaning of nonvacuity or total transfer. Before regressions fail; after 40
checks pass. A2-02 ignores acceptance filtering; the directional test catches it,
then exact bytes restore and pass. Export predicates explicitly use their
existing lowercase outcome class, preserving existing export outputs.

## Item 3: unconditional statement admission

Both endpoint paths, headers and SHA-256 values are verified before the first
work charge. Paths are checked for symlinks before normalization. Exports pin
their model and all six artifacts of the existing factory format; interpretation
still independently regenerates and compares those artifacts. Every list entry
is admitted before evaluating any candidate; source kind, version and accepting
predicate must match. Only verified identities appear in stopped cards, and
source snapshots are rechecked before returning. Admission snapshots are local,
read-only in use and supply no passing verdict. Candidate files name refusals.
Regression copies preserve Gemini's bad digests while using local fixture paths.
Before the new tests reproduce failures; 55 checks pass after, including value
checks affected by the statement adapter. A2-03 substitutes source admission for
target admission; the zero-budget regression catches it and exact restoration
passes. The factory's export-file set is checked against its named format.

## Item 4: candidate faults and retained membership

Every intermediate expression result counts JSON occurrences (including aliases)
against named MAX_VALUE_NODES, imported from the finite relation-entry profile.
Depth reuses the notation nesting profile. Value-size faults are semantic Faults
at the current input, including values later compared down to a scalar. Runtime
canonicalization errors also become Faults. The blowup encoder is Refuted; its
list retains valid-incumbent Found. Following endpoint/scope admission, a refused
candidate is Unknown with its reason and consumed work, and cannot erase another
Found. Invalid endpoint/scope admission still refuses the list, as item 3 requires.
Three new regressions fail before; 58 affected checks pass after. A2-04 removes
the value guard; its named test catches the wrong fault and restoration passes.

## Item 5: list evidence and work

One Work meter owns the invocation total. Serial Allowance views delegate each
charge to it and bound a candidate by min(its allowance, remaining invocation
work). A zero remainder yields NotEvaluated, with verified endpoint identity and
zero work. A zero candidate allowance while invocation work remains yields
Unknown. List cards are constructed from the whole scope: completion is the
conjunction of child completion, work is the exact total, exclusions contain each
Refuted candidate with digest and witnesses, and every summary witness names its
candidate and digest. Found membership survives incomplete coverage; optimality
is unresolved when any candidate is unresolved. No cost ranking or emptiness
claim. Meter/views never escape; result snapshots are owned. Before regressions
fail; 61 affected tests pass after. Budget boundaries (0, exact incumbent cost,
one step into the next candidate, full scope) and all-Refuted lists are checked.
A2-05 copies first-candidate completion; the corrupted-evidence regression catches
it, then production bytes restore and the assertion passes.

## Item 6: exchange structure policy

MAX_JSON_NODES derives from MAX_BYTES: each JSON occurrence needs at least one
byte, so valid exchange-sized JSON cannot hit a smaller unrelated node cap.
MAX_JSON_DEPTH derives from two JSON containers per existing notation term level.
Both are explicit caller parameters of canonical(), with strict positive-integer
admission. The byte allowance and unrelated string/number policies are unchanged.
CLI result.json/evidence.json and stdout agree on the 2,500-instance review card;
all 4,096 instances serialize as well. The old 50k-node normalizer refusal now
asserts successful normalization, and the formerly refused combined SVG sources
round-trip exactly. The internal-reader inventory follows the renamed evaluator
helper without widening numeric admission. One initial test run overlapped a
control after its command yielded a session; that qualification is discarded.
The serial broad run passes 82/83 checks; its sole error was a new test treating
the normalizer packet as a string. After fixing that test API, all six affected
focused checks pass. The other 77 checks are reused from the serial broad run,
with no intervening production changes. Serial A2-06 restores the old 50k cap,
its CLI assertion fails, production bytes restore, and the restored check passes.

## Item 7: fixture measurements and graph subsets

Every shipped problem predicate is measured on its entire D x Y. Exact maxima:
connected-degree4 33, degree-only4 11, degree-only5-two-cases 17, empty-at-one 7,
only-zero 3, prob_2500 3, trails4 783, trails5-two-cases 104, zero-or-one 1.
Every ordinary identity shift uses one visit. Review division/value-size controls
record their measured fault prefix; T3 and C2's two-step countercontrol retain
intentional bounded failure. Reasons name the actual fixture. The measurement
driver records all 22 ordinary/fault measurements, command and Linux machine in
item07-measurements.json; two intentional two-step bounds are documented.
Only matching old pins are refreshed, preserving intentionally wrong digests.
Graph pairs stream under semantic/work meters; no all-graphs cap applies to an
individual graph. A huge vertex count faults before bulk allocation, a six-vertex
subset is admitted, and enumerating all 32,768 six-vertex graphs still refuses by
D x Y. The product cap counts predicate decisions, not just instance rows.
65 affected checks pass after; A2-07 restores the all-graphs cap inside graph
execution, the six-vertex assertion fails, then exact restoration passes.

## Item 8: F8 to F10

Finite table/problem/value readers check original paths before normalization,
including export model sources. The independent oracle compares canonical JSON
(including nested bool/int distinctions) and charges each graph pair/search visit
like the interpreter; its trail truth is separately compared with edge-subset DP.
All 64 four-vertex graphs agree at their exact semantic bound and fault one visit
below it. sum checks each partial integer total; range(a,b) is empty for a>=b.
MCP requests use core.loads, rejecting duplicate keys while preserving existing
named numeric refusals and keeping the server alive for the next request.
95 affected checks pass, including shared/MCP and numeric-reader qualification.
A2-08 removes the partial-sum check; the overflow assertion catches it, exact
production bytes restore, and the restored test passes.

## Item 9: expression friction and invocation cache

gt/ge are typed integer comparisons; and/or are eager variadic Booleans, including
empty identities. Digest mismatch names expected and actual bytes. `id` is the
consistent key across schemas, optional on legacy shift cards/manifests so their
absence preserves outputs. Complete tables cache under verified kind, version,
semantics, syntax and accepting predicate, for one invocation only. Frozen
relations and canonical metadata avoid retained mutable aliases; fresh problem
identity metadata uses each admitted reference. Refused/stopped tables never
enter the cache. Tests count exactly two interpretations for ten Euler candidates
and four across two separate invocations. Shared budgets still charge each lookup.
72 affected checks pass; the one budget test was updated for the intentional work
saving on subsequent candidates. A2-09 disables reuse, its named assertion catches
20 rather than two interpretations, then bytes restore and pass.

Ten candidates, serial Linux/Python measurement, same verified statements and maps:

| Example | Work before | Work after | Reduction | Seconds before / after |
|---|---:|---:|---:|---:|
| Euler4 | 53,500 | 7,024 | 86.87% | 0.415 / 0.288 |
| signed-isqrt-30 | 1,301,610 | 137,298 | 89.45% | 3.718 / 0.668 |

Logs item09-*-cache-{before,after}.json retain the measured fields. The 88%
prediction holds for signed-isqrt, not Euler4. Timings are observations of these
runs only, with no uncertainty or general speed claim. All verdicts are Found,
finite checked on the declared domain; no optimum is claimed.

## Item 10: Gemini's sign symmetry

Added signed-isqrt/ witness-search source, unsigned target, exact/nonvacuous
sign-restoring shift, sign-forgetting control and two-candidate list. README
credits them "proposed by Gemini in review". All 61 source inputs reconstruct the
independent Python integer square root with the original sign. Bad decoding is
Refuted at x=-30,z=5,decoded=5 for C1; the list retains sign-restoring-decoder and
records the exclusion. Measured source/target predicate maxima are 35 and 15;
map maximum is seven visits. The measurement tool accepts a directory and covers
all source inputs x target answer values for nontrivial maps. Existing examples
retain their bytes. 73 affected checks pass. A2-10 omits C1 membership checking;
the bad-decoder assertion fails, then exact production restoration passes.

## Item 11: total decision form

Problem cards accept explicit decision (d uses x only, answers exactly false/true)
or witness-search (phi uses x,y, legacy default). The decision relation is y=d(x),
including false answers; faults/non-Booleans refute interpretation. Exact decision
Euler transfer is Found with nonvacuity despite negative graphs; ignoring
connectivity on five vertices is refuted for C1. Original witness examples and
empty-set meaning remain. README documents each example's form. New bounds are
measured over the entire declared domain. File verdicts bind their verified raw
source digest; in-memory verdicts bind canonical admitted statements. Faulted rows
are not called known no-answer rows, and coverage states completion explicitly.
77 affected checks pass. A2-11 drops false decisions and its assertion catches it;
both existing SP15 controls also catch their defects with the new match branch.
All restore exact production bytes and pass afterward. Cost/optimality remain
unclaimed; Unknown is separate from semantic failure.

## Item 12: SP19 finite trace simulation

Added immutable interpreter tables for profiles 1/2, changed alphabet maps,
bounded expression/table state maps, silent steps, prefix-free macro words and
product-phase exploration. C1 checks observations and images; C2 computes weak
realisations; nonvacuity checks deadlock. Tau cycles and semantic L/K failures
refute; B stops are Unknown with exact work and complete/partial coverage.
Candidates share one meter, retain Found, tag all exclusions/witnesses and mark
unreached entries NotEvaluated. Each witness replays its concrete and abstract
image, and identifies undefined macro projection rather than inventing a trace.
Source bytes/checker identities are pinned; the input schema has no outcome rows.
The new shared list-card builder only formats owned evidence, with no meter or
verdict authority. Table/graph scratch stays local; Source/Step/Table values are
immutable and result cards own their snapshots.

Initial checks exposed the profile-1 attribute assumption and a test alphabet
reuse, then a duplicate-letter admission check comparing strings with integer
keys. All were fixed before qualification. 93 combined checks pass. After adding
native negative agreement, examples and explicit internal-reader inventory,
43 surface checks pass, including the full simulation suite. Unchanged shift
checks are reused from the 93-check run. Pinned 2.7.0 native refinement agrees on
identity and a changed successor; no build was run. An independent oracle agrees
on ledger, second-debit, wrong-credit, bounded tau, changed image and divergence
controls. All budget boundaries of small valid and missing-image maps are tested.
A2-12 C1 omission, C2 omission and ignored tau-cycle controls each fail their named
assertion, restore bytes exactly and pass. Examples include the requested 0..3
ledger and second-debit control; SIMULATION.md states the concrete projection
semantics and supported input profile. No release-wide, fairness or unbounded
claim. No SP4 native input-map implementation is implied.

## Item 13: SP20 machine lenses

Added a source-retaining machine lens profile, separate from the legacy Mealy
layout. SP2 table generation now accepts the invocation meter; the shared machine
adapter regenerates through that generator and validates prepared handles against
source bytes/model revision. The four symmetry obligations accept an optional
meter without changing legacy behavior. Automorphism views check generator
obligations, compute representatives/actions/words, independently audit orbits by
union-find, and restore every source row. Trivial groups explicitly report no
reduction. Execution views enumerate all prefixes through D, retain frontier rows,
and independently check count, unique paths, replay and folded restoration.
Altered representative rows refuse restoration. Candidate lists share construction
and check work, retain Found and expose complete tagged evidence. CLI, MCP and
abstraction-library routes use the new checker; explicit B is required for this
profile. Restoration owns frontier-row snapshots. Internal JSON reader inventory
names only canonical tool-generated values, not outside readers.

67 existing checks pass before. The broad 136-check run passes 132, skips its
unconfigured native test, and exposes three wrapper/isolation failures: explicit
None was confused with an omitted default, and an isolated copy omitted the new
fixed host closure. A sentinel preserves existing default/None semantics; the
copy includes the fixed closure. All 80 focused checks then pass, including fresh
pinned native positive/negative refinement after the metered adapter change.
The 2,000 mirrored-machine and value/input symmetry checks passed in the broad
run and are reused on the reviewed wrapper-only difference. Thirteen final
machine checks pass after adding branching/receipt fields; the reader audit then
passes after removing an obsolete inventory entry. A2-13 disables independent
tree count and orbit count checks: each named constructor-omission/count test
fails, exact production bytes restore and tests pass. No Haskell/Cargo/Lean build,
unbounded tree, minimum-orbit result or new legacy port semantics is claimed.


## Item 14: ZAL NM2 and NM4

Replaced program hash/refuted-dictionary shortcuts with exact submitted-AST,
active hard-record scope checks and fresh native replay in an isolated session.
Original SHA, problem revision, source closure/native binary, checked-i128
profile, declared domains and exact candidate/sketch scope must match. Replayed
counterexamples apply to one completion; complete-space certificates apply to
one exact sketch. Inconclusive, refused or changed replay falls through. A fresh
session never overwrites the existing incumbent. Reports include all considered
records, replay details, scope match, exclusions and budget-stop non-authority.
Invariant/rule display reuse requires current scope plus a fresh native verdict.
Cross-workspace imports verify their original transcript/journal snapshot on
reuse. Source drift invalidates imported provenance. No arbitrary proposed table
is admitted. KB export writes a native descriptor and SHA-pinned Layer state;
shared field names match the skill. Hard artifacts remain pending outputs with
no certified facts and no pruning permission. The native ZAL certifier adapters
are outside this Python-only item. Soft/reopened advice still only orders recall.

Before: 56/57 pass; the failure is the simulation addition missing from the old
MCP prefix assertion. Added 29 checks then fixed two test expectations (fresh
judging replaces unsafe hash reuse; native KB needs its descriptor). All 86 pass.
Added import/proposer and exporter-path controls; final 38 checks pass, including
numeric-reader inventory and fresh pinned native import/replay/KB loading.
The pinned full workspace checker passes, reparsing 222 statements; its MCP
ordering assertion was updated for the actual simulation-tool insertion.
A2-14 wrong replay verdict, soft-record scope labeling and authority-granting
export mutations fail their named tests, restore byte for byte and pass. No
native work saving is claimed: this release requires a full native replay.
N1-N4 and bounded T1-T5 gates cover soft, budget, changed scope, exact family,
unknown replay/incumbent retention and measurement non-authority. Scope remains
finite checked on the declared domain.


## Item 15: SP17 template declaration, ZAL part

Added immutable profile-2 scalar templates with `param C in LO..;`, paired
English, owned expression nodes and complete-token substitution. Uppercase
parameter namespace stays distinct from concrete mutable/observed names.
Parameters work in integer scalar declarations, guards, invariants, requirements
and updates; they cannot be updated or primed. Temporal deadlines stay literal;
template game objectives refuse by name. Source/statement/expression/resource
allowances reuse the concrete profile with stated reasons. The lower-endpoint
instance is admitted during parsing, and every requested binding is parsed anew.
No unbound template can enter a verification checker. Render reads both surfaces;
`instantiate --param C=N --out NEW` emits a concrete source with verification
explicitly not run. The template is unbounded syntax, with no larger-instance or
Lean claim. Examples and a wrong-only-at-five control are documented.

Before: 29 existing tests pass (one unconfigured native skip); an initial command
also named a nonexistent test module and was corrected before implementation.
After: 41 checks pass, including configured pinned native conversion and numeric
reader inventory. Four smaller instances agree in the tool's comparison; C=5
supplies a differing input. The A2-15 lower-bound omission fails its named test,
restores production bytes and passes, repeated on final source. No Lean/native
family commands or obligations were built, as required by the ZAL-only scope.


## Item 16: ladder fresh names

Uniqueness expansion, capture-renaming, implicit binders and question alignment
now avoid the complete declared namespace, including unused functions,
predicates, definitions, domains and formal parameters. Names occurring in call
nodes and domains also join the local avoidance set. The standalone substitution
API keeps an immutable default, with a reserved set propagated recursively.
The reported w collision is covered with w/w1/w2/w3 declarations: expansion uses
w4, every rung parses to the same normalized meaning, and finite fixtures agree.

Before: 31 existing checks pass. A broad temporal run was interrupted after it
reached unavailable diagnostic-binary cases and the large exhaustive/random
section; it is not a pass. New fixture errors (missing function noun, then a new
unused domain absent from fixture tables) were corrected. The completed scoped
run passes 44 tests with one explicitly unconfigured native-temporal fixture skip.
It includes 105 example rungs, 217 finite table evaluations, 1,344 primed-definition
comparisons, 4,284 Greek/rung valuations, 192 alias cases and 70 mutants/490 rung
controls. Temporal parser goldens/refusals/uniqueness pass without the diagnostic
binary; no native temporal or random/exhaustive-suite completion is claimed.
A2-16 removing declared-symbol reservation fails the collision assertion,
restores exact production bytes and passes. Existing goldens remain unchanged.


## Item 17: lane A corrections and limitations

Read and reconciled the report's correction, validation, ownership, limits and
out-of-lane sections. FOLLOWUP_SCOPE.md records what is carried forward and
which local additions do not imply their unlisted native/release counterparts.
No further catalogue item was opened. Explicit finite codomains, vacuity,
measurement scope, interrupted validation, native diagnostic exclusions and the
machine-code-only limit audit retain their original qualification. Three scope
gates pass before and after (cost claim refusal, unsupported theory, unfinished
problem checking). A2-17 changes finite validity's default optimality to Optimal:
the existing T5 assertion fails, exact production bytes restore, then pass.
This is a scope note and regression gate, with no new checker or build.


## Item 18: collections design only

COLLECTIONS_DESIGN.md proposes finite filtered sums, immutable ordered lists,
map, index and fold types, with separate mathematical integer and checked native
interpretations. It gives all seven readings for weighted count and comparator
network correctness, explicit definitions for sortedness/value preservation,
empty/duplicate/negative inputs, overflow/order/width obligations, binder hygiene,
new-profile migration and independent parse-back/oracle/control plans. Unbounded
integer-list claims remain proof obligations; no zero-one theorem or example
network result is asserted. No parser constructor, evaluator or theory was built.

Two before gates pass (note-presence gate skipped until written); five final
boundary/fresh-name checks pass. Current parser refuses every proposed sum/list/
fold and short reading. A2-18 temporarily admits proposed sum text as an unchecked
constant equality: the refusal assertion fails, exact source bytes restore, and
the assertion passes. The note is prominently proposed and not implemented.


## Final qualification correction: item 5 model/export work

Independent row accounting found that shift_check did not pass the shared meter
into the table generator introduced later for machine lenses. Model rows and
export rows could therefore disappear from reported work. The new two-state
constant-acceptance control counts 12 units independently (preparation, generated
rows, relation rows, predicate visits, cache lookup and mapping visits), and
sweeps every smaller allowance for Unknown. A three-candidate control checks
12/6/0 work, Found/Found/NotEvaluated, retained selection, empty exclusions and
incomplete aggregate coverage. Both tests fail before the correction; 68 combined
shift/problem/table checks pass after it. Added A2-05 production controls for
both missing meter delegation and uncharged export rows; all three A2-05 controls
fail their named tests, restore exact bytes and pass. Ordinary table-generation
outputs and problem-card fixture work are unchanged.


## Final source-pin qualification

Category capsule check reports nine stale bindings; its reviewed producer updates
four pin-bearing files. The arithmetic contract inventory remains current at
55 files, so its revision label is not rewritten. The requirement projection
is stale because the MCP and notation source identities changed; the existing
oracle regenerates it. Both source checks and the exact oracle projection then
pass. Offline arithmetic qualification completes 2,304 selector cases with no
failures, explicitly leaving native, formal and universal refinement open.
The design artifact gate now requires the note and both complete seven-rung
sets; it cannot silently skip a missing delivered file.


## Final combined run and item 12 projection correction

The 504-test combined run completes: 503 pass and one QA diagnostic assertion
fails. Admission now reports source schema-header mismatch before digest
mismatch for a replaced `{}` file; the stale acceptance-block test is corrected
in the final QA follow-up. The 2,000 mirrored-machine differential completes;
its result is included in those passing checks. No unfinished run is counted.

A new C2-only control reaches a concrete deadlock through an accepted out-of-order
macro letter. Previously the projection discarded that branch and returned
Found. Every declared macro projection now must be defined on reached accepted
histories, even without C1. An undefined projection is named `projection` when C1
is absent; other requested claims are blocked rather than checked. With C1 it
retains the existing C1 witness and blocks claims whose coverage depended on that
projection. The witness records the invalid letter, undefined position, abstract
prefix and final concrete state. A separately defined C2-only map still gets
Found where C1 fails, so undeclared C1 is not silently imposed. A list retains
that Found and excludes the invalid projection with tagged witnesses.

The new projection assertion fails before the fix. After it, 38 simulation,
route and machine-lens checks pass. After strengthening blocked-status evidence,
all 17 simulation checks pass, including pinned native positive/negative agreement,
independent oracle agreement and every work boundary of the new negative map.
A temporary test-variable collision was corrected before that final pass. All
four A2-12 controls fail their named assertions, restore exact bytes and pass.


## Final item 15 template canonicalization correction

A comment containing an internal alias name could change the alias chosen for
a parameter, so a rendered template did not parse back to the same retained
value. The new equality/English parse-back test fails before the correction.
Alias avoidance now uses only actual source statements, with comments removed.
All 42 template/profile-2/conversion/reader checks pass, including pinned native
conversion. Both A2-15 controls (comment-sensitive alias and omitted lower bound)
fail their named assertions, restore bytes exactly and pass. Concrete machine
semantics and existing comment-free template renderings are unchanged.


## Final item 14 audit-reason correction

A superseded hard record previously replaced a concrete problem-version mismatch
with the less specific record-not-active label. A new N2 assertion fails on that
field. The precheck now preserves the actual scope/semantics/bound mismatch; an
otherwise matching inactive record still reports record-not-active. Neither
starts replay or prunes. All 89 negative-memory/workspace checks pass, including
pinned native import/replay and KB descriptor loading. All four A2-14 controls
fail their named assertions, restore exact bytes and pass. Pruning and incumbent
semantics are unchanged by this diagnostic correction.


## Final admission QA and scoped pin checks

Updated the stale review assertion to require the named source schema-header
refusal for `{}` and a separate named source digest refusal for a still-valid
JSON statement with changed bytes. Acceptance remains blocked in both cases.
All 28 affected review/admission/identity/category-pin/handoff-pin checks pass.
Both A2-03 controls (source header omitted, target admission omitted) fail their
named assertions, restore exact bytes and pass.

A wider 47-test pin-producer invocation passes 45 and exposes two unrelated
ArithmeticProofSources failures from ten stale Verus arithmetic source pins.
The five referenced Rust/Cargo files and both proof-pin manifests are byte-identical
to supplied base 01b19b58 (`final-preexisting-proof-pin-diff.log`, exit 0).
They are not changed or qualified by this Python ZAL lane. The required category
capsule and 55-file arithmetic handoff inventories are current, and the offline
handoff qualification remains checked-requested-lanes with native/formal open.


## Final machine-profile limit correction: items 12 and 13

The shared adapter inherited SP2's 4,096-row relation exchange cap even though
its declared machine profile allows 16,384 raw step tuples. Two new assertions
fail before the correction: a full 16,384-row raw table and an 8,192-row source
used by simulation/execution lenses. SP2 now exposes one metered decision-row
iterator with an explicit positive allowance capped at the existing MAX_TUPLES.
SP2 packaging keeps its original smaller allowance and schema validation. Raw
machine tools use MAX_TUPLES and retain source revalidation and complete row
count checks. There is one interpreter implementation, not a parallel table oracle.
All 43 affected raw-profile/lens/simulation/work-meter/table checks pass, including
fresh pinned native agreement. The full raw profile checks all rows and their
reject frames; oversized source tuples and invalid caller allowances refuse.
No public relation limit was raised and no raw decision is truncated.

The A2-13 exchange-cap regression control fails its named assertion, restores
exact bytes and passes; both independent tree/orbit controls also pass their
caught/restored gates. The inherited SP7/NM1 mutation anchors were updated for
the metered call and canonical scope comparison, without changing production.


## Final qualification and completion

Finished 2026-11-15 08:30:34 UTC, within the caller's
300-minute allocation (12152 elapsed seconds).
All 18 numbered items are DONE in their requested local scope; each has its own
implementation/design commit and a caught/restored production-defect control.
Later qualification corrections are retained as separate commits.

- `final-combined-current.log`: **509 tests pass** on the final source. The one
  excluded 2,000-mirrored-machine case passed in the completed 504-test run;
  its test, parser, symmetry and resource-policy sources are unchanged from that
  run, checked by `final-mirror-source-reuse2.log`. No interrupted suite is counted.
- `final-all-controls-current/summary.json`: **72 defects caught**, every restored
  named check passes, all production hashes match the final tree, and all 18 A2
  control groups are present. The first two final preflights caught stale mutation
  anchors and made no production edits; the metered/canonical anchors were fixed.
- `qualified-native-workspace.log`: pinned 2.7.0 full journey passes, including
  **222 transcript re-parses**. Native simulation/lens agreement also passes in
  the current combined suite. No build or Lean invocation was made.
- `final-fixture-bounds.json`: **32 bounds** remeasured, **157,030 work**. The
  deliberately smaller/faulting controls keep their stated negative purpose.
- `qualified-category.log`, `qualified-arithmetic-pin.log`,
  `qualified-projection.log`: current source bindings/projection. The arithmetic
  handoff's **2,304 selector cases** pass with native, formal and universal
  schema refinement explicitly open. The numeric-limit audit passes for its
  stated machine-code scope only.
- Two unrelated ArithmeticProofSources test failures remain from **10 baseline
  stale proof pins**; all referenced Rust/Cargo bytes and proof manifests are
  identical to 01b19b58. This lane neither changes nor claims those proofs.
- Final controls and source audit are serial, low priority and offline. No
  sub-agents, network, pushes or external owner actions were used. The preflight
  confirms free disk remains above the **6 GiB** stop line. Detailed closing
  hashes, final revision and disk state are in `logs/FINAL-AUDIT.json`.

All verdicts are finite checked on the declared domain. Cost optimality,
unlisted family correctness, native KB certifier adapters and collections-theory
implementation are not claimed. Item 18 is a design note only. Root REPORT.md is
an identical mirror of this committed report.
