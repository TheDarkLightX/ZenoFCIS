# Changelog

All notable Rust API and packaging changes are recorded here. Canonical
protocol compatibility is governed separately by the identifiers and versions
embedded in ZenoFCIS values.

## 2.8.0 - 2026-11-30

- All workspace packages are version 2.8.0. The release has open
  requirements: the [2.7 gap register](docs/FACTORY_GAPS_27.md) states each
  open row's current boundary and the evidence it still needs. The entries
  that begin "Not qualified" state what this release does not qualify.
- **Breaking change for stores and adopted contracts:** as in 2.7.0, a store
  records its contract identity, which ends with the evaluator digest, and
  that digest covers the release version in the workspace and crate
  manifests. A 2.8.0 build therefore refuses a store created by a 2.7.0
  build of the same contract with `OtherRelease`, and writes nothing. Keep
  using such a store with the 2.7.0 build that created it, or start a new
  store with the 2.8.0 build in a new, empty file. A contract adopted with
  2.7.0 refuses to generate until `zeno-fcis contract refresh-receipts DIR`
  runs once. Stores created by 2.4.0 applications remain upgradable. The
  release-independent evaluator identity of
  [docs/EVALUATOR_IDENTITY_V2_28.md](docs/EVALUATOR_IDENTITY_V2_28.md) is a
  design with an inactive prototype; it is not used by 2.8.0.

- **Parser compatibility:** 2.8 retains the 32-level semantic expansion limit
  for the extended project grammar. Sources that use constructs such as maps,
  tables, summaries, `choose` or `u128` receive ZENO-E0207 when they exceed
  the limit. Eligible core-grammar project sources can use the iterative
  parser. Write associative Boolean chains flat to reduce source nesting,
  for example `(a && b && c)`.

- Opt-in ZAL Boolean vocabulary synthesis accepts only the pinned `copy_sync` and `selector` families.
  At cut 12, XOR makes all 20/20 copy keys and 140/140 selector keys surface-expressible (Exact).
  Native learning stopped at the work ceiling in every measured arm (Bounded, 2.8 ceilings).
  The receipt binds template paths and digests, effective caps, base language, library shape, synthesizer source
  digest and ranking objective. The receipt, now `zal/problem-language-selection/2`, also binds a manifest of
  the 18 repository sources the worker compiled.
  See [Problem languages](docs/zal/PROBLEM_LANGUAGES.md#opt-in-boolean-vocabulary-synthesis).

- Select `check --expand --require-stable` for Büchi and GR(1) table-game
  answers. Invalid declarations exit 1. A missing `stable` law or a formula
  that expands to anything other than literal `true` exits 2 with
  `unstable-table-game` and omits the expansion. Add `--show-unstable` for
  provisional output with a warning and exit 0. Ordinary expansion continues
  to accept valid declarations regardless of law names.
- Standalone arena certificate replay exits 1 for certified unrealizability
  and 2 for a false certificate. Arena solve exits 0 on completion with a
  checked certificate.
- Add a symbolic withdrawal-pause example for inductive Lean export over
  admitted `i128` capacities, conditional on exact genesis and runtime
  conformance. Direct Lean kernel evidence is available. Qualified CLI
  evidence for this fixture is Unchecked.

- Lowering and resource preflight share the Verus-verified helper-frontier walk.
  The walk preserves source order on certified derivations and uses the full
  node-count budget when valid pending work needs it, even with shared children.
  The SQLite catalog re-seal refreshes the helper-frontier source bindings and
  includes the authorized repair of catalog drift that predated this change.
  On arbitrary input, the walk refuses as cyclic scaffolding before counting a
  further visit, and it checks each name and helper child range it visits.
  These are Bounded, native tests (the malformed census variants, the cycle
  test and X1, the repeated-edge test), not clauses of the verified theorem.
  The parser gate now repeats three recorded statement weakenings on every run
  and requires each clause's control to verify once its clause is removed.

- Contract judge slicing is experimental and requires `--slicing` or
  `ZENO_FCIS_SLICING=1`. Full evaluation is the default. The receipt records
  the requested and executed modes and the stages of unsigned proposal scans.
  Witness replay checks emitted witnesses. The re-review's mixed implication
  with the `command-root` omission and its lift-suppression control demonstrate
  that a faulty slice can omit witnesses without triggering replay.

- ZAL per-case shift search, round 2 (`zal/shift-search-request/2`, result, refutation and pieces `/2`; a request
  `/1` is refused with the reason). Slot holes `["hole", CASE, SLOT]` with one grammar per slot judge max over slots
  of the grammar count cards instead of their product, from a new per-field report in witness mode `cases`
  (declared output `fields`); slot attribution needs C1 and one source answer per input, which the judge's report
  decides, and its proof is in `docs/zal/SHIFT_SEARCH.md`. Per-case constants `["case-const", NAME]`.
  `search --plan` reports counts, cards, sizes and allowances without judging. Dead cases (a failing input on the
  encoder, C2, nonvacuity or a field outside every slot) are named with their obligation, and `dead_case_stop` ends
  the search at the first one. One replay per distinct function at the judged values; the other chosen decoders are
  listed as not replayed, never Found. `replay_budget_work` bounds the replays, and the result says which values each
  budget check covers. Results give piece texts next to ids. A piece that reads a name unbound at its holes is refused.
  `shift_family.py check --witness-mode first` names the mode and suggests `first-k --witnesses 1` when a result
  exceeds the exchange limit. The non-first shift identity changes (first mode, value and review checkers do not;
  `docs/zal/FINITE_SHIFTS.md`).
- ZAL per-case shift search, soundness fixes from an independent review of round 1: a judge-unresolved obligation
  (such as `vacuous:C2`) makes a piece unresolved, so search no longer reports Found where no whole card is; replay
  values must cover every judged value; a blocked packet publishes no fold; value files are snapshotted once per
  search and every packet is checked against the snapshot; the product budget is certified only with a work
  measurement for every value, case and card; mode `cases` hashes its digest input incrementally, so a case with
  many inputs no longer refuses an exchangeable result; an empty grammar is refused by name; the syntactic count
  names its unit (labelled grammar choices) beside a count of distinct decoder expressions.
- ZAL per-case shift search, versioned change of the shift judge. Witness mode `cases` takes a case expression over
  `x` and reports, per case and obligation, the exact failing-input count, the first witness, the case's verification
  work and a digest of the decoder's outputs, bounded by cases x obligations, so complete attribution no longer
  meets the 2,000,000-byte exchange bound. `shift_family.py search` (`zal/shift-search-request/1`) judges max(a_k)
  combined cards in that mode, folds exists, count, smallest and the Pareto set over size and work, counts distinct
  functions, blocks on any unresolved piece, treats an empty case as none in this grammar, refuses a budget that could
  bind, checks the dispatch and per-input obligations syntactically, replays the chosen whole cards before any Found
  and writes per-case refutations as checker-decided negatives. Existing modes keep their verdicts, obligations,
  witnesses and bytes except the checker identities: shift_first, every non-first mode and the value checker change
  (old and new values in `docs/zal/FINITE_SHIFTS.md`); regenerate older shift evidence. First use on the withdrawal
  pause decoder: see `docs/zal/SHIFT_SEARCH.md`. Prior art: EUSolver, STUN, Lau et al. 2003, ADP and Bellman's GAP,
  QSyGuS, why-provenance.
- ZAL withdrawal shift families now work through the parser's largest admitted pause C=21.
  The original template remains; a separate guarded template prevents `pay` underflow on invariant-invalid
  pre-states. Reachable checks and complete diff witnesses show the two machines differ only outside reachable
  states at C=1,2,3,4,21. Explicit development/held-out controls find identity and refute planted wrong-only-at-k
  decoders exactly at k, including 21. A proposed fixed three-value pause target with a 58-node decoder is finite
  checked at those same values; runtime utility remains unmeasured. See `docs/zal/SHIFT_FAMILIES.md`.
- ZAL shift judge, versioned machine capacity: optional `--machine-row-allowance` admits `zal-model` decision rows
  directly, fail-closed at the caller allowance and the parser's `MAX_TUPLES` ceiling. No-allowance capacity,
  problem-card limits and all shipped nonidentity output bytes are preserved. `shift_family.py` requires an explicit
  allowance for every instance, with no default. The checker now binds actual source bytes in first mode too;
  both first and repair/reasons identities change. Old shift evidence carrying either prior identity no longer
  replays, and prior reason-store rows are out of scope (`judge_build`); regenerate evidence and dependent value
  records. The historical golden and both frozen-baseline drivers compare every nonidentity byte, with explicit
  identity-only projections. Details and replay boundaries are in `docs/zal/FINITE_SHIFTS.md`.

- ZAL shift judge, behaviour change: with no `--witness-mode`, `run.py shift-check` (cards and `--candidates`) and
  `shift_check.check`, `check_path` and `candidates` run repair mode with K = 4. The owner decided this on
  2026-11-17 after the held-out live test H1e ("Repair mode shouldbe the default. It seems to work well."); K = 4
  is the K registered and measured in H1d and H1e. `--witness-mode first` keeps its bytes, golden and semantics
  identity at that default-mode revision (the later capacity revision above refreshes it). Repair mode without `--witnesses` takes K = 4; first-k and first-k-last still require K. A replay with no
  mode replays the policy recorded in the evidence, so first-mode evidence recorded under the old default still
  replays. Review, value checking and the reason differential name first mode; the MCP tool `zal_shift_check`
  follows the default. Fibre mode and first-k-last stay opt-in. The evidence-card format, the first-mode identity
  and first-mode bytes were unchanged at that revision. As with any edit of the judge's sources, the non-first build identities
  change: non-first evidence recorded at `e6adc0b3` no longer replays under the new build, and reason-store rows
  recorded under the `e6adc0b3` judge build are out of scope (`judge_build`). The review and value checker
  identities change too, since those callers now name first mode; a review workspace saved under the earlier
  review build is refused on load (`review workspace snapshot mismatch`: its stored freshness `current` is
  recomputed as `stale`).
- Machine-code replay contracts, found by an independent review from a second model family: `realize --replay` of a
  record that leaves lengths undecided now ends `inconclusive` (it reported `replayed`), and lists those lengths as
  `undecided`; a portfolio proof that covers them with other records still replays. A `search` proof must claim a
  complete search at its own cost, and its replay fails when the search checks a cheaper program (it reported
  `inconclusive`). After a proof that stops the race (`stop_at_proof`, the default) it checks no further reported
  program, so `best_cost` stays the proof's.
- Machine-code `realize` records use encoding 2, with finite-width selectors and byte costs, sparse checker
  transfers, packed Boolean examples for lane-wise register palettes, and a checked zero-state cost bound.
  Replay keeps the original encoding for records without the field and recomputes the new exclusions.
  Tests compare both encodings with unpruned enumeration on small x86 and RV64 palettes, including mixed byte
  sizes, scratch dependencies and flag reads. Registered before it was built, it proved S9 minimal (nothing below
  20 bytes) and settled S10 and the 105-form comparator step on one process, all replayed; the search loops took
  3.9, 16.6 and 16.3 s and the whole commands 44.3, 19.4 and 18.9 s, including lock waits;
  the comparator's length 4 had stayed undecided for 1,800 s with encoding 1. The zero-state bound uses each
  problem profile's own semantics, and packing is used only when it needs no more examples than the default seeds.
- Machine-code `statesearch` checks a retained successor against the examples as soon as it is generated and sends
  a matching program to the checker immediately. Exhausted sample searches keep their layer counts and digests.
  Eligible RV64 `or`/`andi`/`slli`/`srli` palettes can use a bit-origin quotient with a transport distance bound.
  Its versioned domain field selects replay that derives the transfers and distances again from the problem;
  records without the field retain the sample search. Candidates still require the independent checker.
  Registered before it was built (design round 2) and measured on the frozen build: the RV64 byte reversal gets a
  56-byte program (the library had 60, and now holds it) proved minimal, with replay, in 2.6 s; six held-out bit permutations were each
  decided in under 1 s; and the RV64 zero-byte detector is proved minimal (nothing below 48 bytes) in 286 s, replay
  173 s.
- Machine-code sessions can mine bounded sequence rewrites from checked programs
  and library kernels. A rule needs independent equality checking on every
  modelled register and flag, and its proof replays before reuse. With
  `portfolio --rewrites` the race tries these rules on an incumbent (off by
  default; unmeasured on real problems); each resulting program still needs the
  ordinary checker. A repeated-copy test improves from 7 to 4 bytes.
- Machine-code sessions retain bounded, validated counterexample states and can
  seed another session with the same entry layout. With `portfolio --share-examples`
  the race shares its checker witnesses with realize and state search through the
  session; it is off by default, because in a registered measurement sharing slowed
  the state search. Proof records retain their own examples and replay without the
  store.
- Machine-code realize retains settled exclusion leaves across interrupted runs.
  Partial records can combine at sufficient byte bounds; replay checks every
  original query and the complete cheaper-space coverage. Only encoding-2 records
  are reused; an older record still replays directly. Per-box byte lower
  bounds can exclude space without constructing a solver query.
- Checked representation macros expand to the exact original canonical program through
  `transform check/replay --macro-package`. Bounded discovery supplies three ordered entries.
  On the sixteen development programs, surface nodes plus definitions fell from 504 to 444;
  all 2,128 tuples matched at every budget through 108,420 comparisons. The ten invalid
  controls and receipt mutations were refused, and 100,000 generated packages completed
  without a panic or partial checked result. The ZAL adapter displays and binds entry digests;
  it does not decide equivalence. The example library includes originals, packages and receipts.
- Machine-code `statesearch` proves that nothing cheaper exists by exhausting machine states on examples instead
  of instruction strings (profile-2 palettes that read no flag), and races as a fourth method; its exhausted record
  at the best cost is a `state` proof that `portfolio-replay` re-establishes by exploring again. It settled the x86
  byte reversal (below 54 bytes, 0.5 s) and packed 16-bit subtraction (below 41 bytes, 26 s), which `realize` had
  left undecided after 1,800 s. Proposed by an independent designer and measured against a registered prediction.
  A layer past `STATE_LIMIT` states (2,000,000 by default) stops a search inconclusive; `statesearch --replay` without `--max-states` explores
  up to the record's own largest layer (it had defaulted to 250,000). Replay of a state record, directly or in a
  proof, first checks every field and that each example is an entry state of the target, so a malformed record
  fails instead of raising or, in a proof without a deadline, passing as unsettled; a completed layer that differs
  from the record's fails even when a limit then stops the exploration (found by an independent review). Each
  instruction is now stepped once per example instead of once per kept register.
- In the machine-code race, `realize` reads the session's best cost (seeded from the session's incumbent) whenever it
  picks its next question, and asks only what could beat it: for the instruction objective one length at a time, for
  the byte objective below the best byte count; a question already running is not cancelled. On the full subtractor this gave a replayed minimality proof in 74 s, against 402 s
  before and 464 s for `realize` alone.
- The machine-code portfolio's race is search, stochastic search, `realize` and the state search. Split search left it: in a held-out
  study of 14 problems (42 runs) it was never the only finder of a best program nor the source of a proof before the
  race ended (full removal comparisons were not run); the `split-search` command remains. `realize` asks a length
  whose query ran out of solver time again with `SOLVER_GROWTH` times the time (2 by default); the instruction objective skips settled lengths and
  the byte objective retried a whole bounded record (it now retries only the open boxes). Each worker reports its checked programs, its `realize` records
  and its summary as length-prefixed JSON frames on its own pipe, which the race reads without ever blocking (an
  incomplete frame at end of file is listed in `interrupted`); the file polling is gone. Each race worker
  is a plain subprocess (`machine_code.race_worker`) in its own session and process group, instead of a
  `multiprocessing` process: the best cost and the stop flag are files only the race writes, so no lock is shared
  (a synchronized value and event could leave the race blocked behind a dead worker; found by an independent
  review). A worker that outlives its stop gets SIGTERM, then SIGKILL, to its whole group, and one finalization
  rule, on every path, attempts SIGKILL on every original group, also of a worker that has exited, before any worker
  is reaped, reports a denied signal after every worker's cleanup has been attempted, and reaps only confirmed exits
  (a process that left its group is not reached, and SIGKILL can stay pending); a worker not exited `REAP_MS` (5,000 ms by default) after SIGKILL is listed in
  `unreaped`, and nothing joins it at interpreter exit (Python's `multiprocessing` would have).
  A checked program cheaper than an assembled proof withdraws it (`contradicted`). Workers start inside the race's
  shutdown guard. `found` carries the session's verdict, the worker's time
  of each report and the race's time once it had handled it, after its check if one ran (programs handled after the deadline are recorded
  unchecked: the race starts no new check of a worker's report after its deadline, though a check already running
  may finish later); `events` and `proof_seconds` use the race's clock, so a
  proof is never dated before a report it needs (it could be, when reports arrived out of order; found by an
  independent review). `realize_records` and `state_records` keep every delivered record. At a proof or the deadline the
  workers are asked to stop at their next check and given one check's solver time; a worker still running is
  terminated (`terminated`), and any worker that did not report done, alive or not, is named in `truncated`
  (`reports` is `complete` only when every worker reported done). A `realize` record keeps the solver time its queries had (`solver_ms`).
  Replay checks the decision-bearing fields of every record with exact types first (informational fields such as
  times are not certified), nested examples (with the problem's own argument counts and
  regions, words of at most 20 digits) and canonical lowercase code hex included (a length labelled `false` or `0.0` had let a fabricated record replay; found by an independent
  review) and has one rule for every outcome: `failed` when
  something established contradicts the claim, including a decoded cost that differs even when the solver did not
  answer, otherwise `inconclusive` when a check, query or search ran out of time, otherwise `replayed`; a malformed or
  unbound record or proof fails instead of raising. `realize` accepts skipped lengths without a bound
  for either objective. `index` reports `query-unresolved` when the check against the query itself was inconclusive,
  and lists candidates whose specification check was inconclusive as unresolved, not refuted.
- The machine-code portfolio has one schedule and a replayable proof. The methods race, one process each, and are
  never stopped and restarted; `--schedule`, the time-slice schedule, the closing `realize` stage and `--workers`
  are removed, and so is restarting search below a better program (a search that reaches a program's length has
  already exhausted every shorter one). Workers send checked programs, `realize` records and summaries to the
  session, and the session sends back only its best cost. A
  `nothing_cheaper` result now carries its `proof`: the `realize` records that together cover every cheaper length,
  or a complete search. `portfolio --proof-out FILE` writes it and `portfolio-replay` re-establishes it (both keep the
  `RECORD_BYTES` limit of `realize` records, 8 MiB by default, as do `statesearch --out` and `--replay`; a proof over 64 KiB had been written but
  refused by `portfolio-replay`, found by an independent review); `realize`
  replay takes a record with skipped lengths as one part of such a proof (`partial`). The result lists each
  improvement of the session's best (`events`), and `--seed` sets the stochastic chain's seed.
- The concrete filters of search, split search and `realize` refute a candidate only for what the checker would
  also reject: a static refusal by the checker's own admission, or different results. A failure of the concrete
  evaluator refutes nothing and leaves the candidate to the checker; before, it filtered the candidate out, which
  could make an exhausted search claim minimality wrongly. Found by an independent review.
- `index` names what it found: `in-palette`, `specification-only` (a checked kernel for the specification whose
  bytes the query's checker refuses), `query-unresolved` or `no-hit`, with both checker verdicts and the palette and length each was given
  on every hit; before, both kinds were `hit`. Palette preparation is kept for the last problem in a process, so
  search, split search's streams and `realize`'s rules prepare once.
- Machine-code costs are caller-adjustable, with no ceilings: the solver time
  of a check, the deadline of a search or `realize` run, and its round, group,
  worker, candidate, checker and retained-counterexample counts take any
  positive integer (`realize --workers` at most the processors the process may
  use). A checker timeout
  is inconclusive, never a pass; a stopped search can return a checked
  incumbent without claiming minimality. The 2.7 ceilings
  (60,000 ms per check, 5,000 ms per session check, 300,000 ms on budget
  profiles) and the search limits of 16 instructions and 32 palette entries were
  never measured and are removed; every checker refuses a non-positive time
  with `TimeoutMustBePositive`, which replaces `TimeoutMustBe1To60000Ms` and
  `TimeoutOutsideSolverBudget`, and `SearchLengthBeyondSearchLimit` and
  `SearchPaletteBeyondSearchLimit` no longer occur. `search --retained` sets
  the retained counterexamples. The measurements behind the defaults are in
  [Caller-adjustable costs](docs/MACHINE_CODE_SYNTHESIS_27.md#caller-adjustable-costs).
- Machine-code search reports `unresolved_checks` and `complete` (exhausted with no inconclusive check), and the
  portfolio takes minimality from search only when `complete` is set; before, an inconclusive check could still
  end in a minimality claim. The concrete filters of search and split search, and the stochastic scorer, now use
  the problem's own decoder limits, so a budget program longer than 16 instructions is no longer filtered out
  (it could make an exhausted search claim minimality wrongly). A `realize` record with skipped lengths reports
  `partial`, and the rules statement keeps its cost bound in the conclusion over shorter lengths, so earlier
  `realize` records with that statement no longer replay. The portfolio result names `best_from`. Found by an
  independent review.
- Machine-code `index` looks a problem up among checked library kernels by behaviour (a hit is the checker's
  verdict for the problem's specification), and `portfolio` runs the index and the synthesis methods on one
  session, claiming nothing cheaper only from `realize` or an exhausted search. `realize` can skip lengths already settled for the same problem; such a record does not
  replay as covering them. See [Component index and portfolio](docs/MACHINE_CODE_SYNTHESIS_27.md#component-index-and-portfolio).
- A profile-4 verification's recorded `interface.clobbers` lists every admitted
  register except the declared results; before, it left out both result
  registers even when a kernel declared one result or none (found by an
  independent review). The interface is still a record, not a composition rule.
- Add machine-code [budget profiles](docs/MACHINE_CODE_SYNTHESIS_27.md#budget-profiles-no-fixed-instruction-count),
  `zeno-fcis/machine-problem/1-budget`, `2-budget` and `3-budget`: profiles 1
  to 3 with the same targets, instruction models and checkers but no fixed
  16-instruction limit. Checking is bounded by the solver time the caller
  grants, and a timeout is inconclusive, never
  a pass. Hard bounds on untrusted input, set from the 2.8 measurements: 1,024
  body instructions, 10,244 code bytes, 4,096 distinct subterms and depth 256
  per expression, 1,024 palette entries.
  Budget-profile verifications name their profile in `scope.profile`; refusal
  reasons carry no numbers. Profiles 1 to 3 keep their meaning, limits,
  reason codes and verification output; their receipts bind the changed
  checker sources, so artifacts and sessions from the earlier checker are
  refused by `replay` and `resume`, as after any checker change. A session
  refuses a submission it has no room for before writing anything, and
  `library add` refuses an entry larger than the 64 KiB file bound.
  The calling-convention gate, the native harnesses, the decoder fuzzer and
  the planted-defect controls cover the budget profiles.
- Machine-code `replay` and `library add` accept the same solver time as
  `library check` (now any positive time; see the first entry), and
  `second-solver` gives cvc5 the same time as Z3. The body-instruction and
  expression limits are each defined once, in `tools/machine_code/model.py` (the
  decoders keep their own body limit, tested equal), with no value changed.
  Search and split search now keep the seed states plus the 64 most recent
  counterexample states by default, as the session filter does; this changes only how
  many candidates reach the checker.
- Add a base-only Haskell decision-program adapter and `synth run`, `discover`
  and `verify` support for `--target haskell`. Generated source evaluates every
  node in order, checks i128 arithmetic, and reports the first failing node.
  The offline GHC differential gate covers the door and selector fixtures,
  integer boundaries and three planted faults; missing GHC is a skip, never
  passing conformance. Emission grants no evidence or runtime authority.
- Add the experimental [catalogue workbench](docs/CATALOGUE_WORKBENCH_28.md)
  (`tools/catalogue_workbench/`): ZAL-routed bounded composition search for
  four registered finite goals, independent whole-domain checking, pruning
  certificates, a three-arm search-guidance comparison and replayable
  receipts. It runs on the in-tree ZAL frontend instead of a vendored copy.
  Routing results on the registered sources and the evaluation workload are
  unchanged; the in-tree frontend applies ZAL's own JSON number policy, so a
  source with negative zero, a decimal that does not round-trip or a number
  over 4,300 characters is now refused. Receipts bind the in-tree source
  identity, and neither finite nor comparison receipts are exported after a
  core, adapter or ZAL source change.
- Add a unified catalogue index over goals, composition operators, recipe
  examples, algorithm families, machine-code kernels, idioms and palettes.
  The index stores no verdict: each listing reruns the kernels' machine
  checks and the fixed examples, verifies that recorded slow checks still
  match the exact bytes they ran on, and states the basis of every evidence
  item. Stale or failing evidence is shown as such and never counts toward
  the coverage of a declared 75-problem algorithm syllabus. Read-only MCP
  tools expose the index, coverage, ZAL-derived filtering, single-entry
  rechecks and bounded search. Nothing in the index grants authority.
- Grow the checked libraries: Hacker's Delight problems of the Brahma
  benchmark and RV64I versions of earlier x86-only problems in the
  register-kernel library; 50 exhaustively checked algorithm families with
  mutants; 133 solver-checked machine-word idioms, 18 of them negative
  controls; and 10 family palettes with measured search effectiveness.
- Add seven register kernels for techniques from Sean Eron Anderson's
  [Bit Twiddling Hacks](https://graphics.stanford.edu/~seander/bithacks.html),
  which brings the register-kernel library to 121 entries (65 x86-64,
  56 RV64I): the low byte of a word in reverse bit order, on x86-64 by
  multiplication ('Reverse the bits in a byte with 4 operations (64-bit
  multiply, no division)') and on RV64I by swapping bit fields ('Reverse an
  N-bit quantity in parallel in 5 * lg(N) operations'); a 0/1 test for a
  byte above 126 on both targets ('Determine if a word has a byte greater
  than n'); a 0/1 test for an ASCII digit byte on x86-64 ('Determine if a
  word has a byte between m and n'); and sign extension from the bit picked
  by the lowest set bit of a mask on both targets ('Sign extending from a
  variable bit-width'), so a width w is passed as 2^(w-1). Only the page
  and its section titles are cited: each specification states the
  function, and the summaries are our own. All seven are generated
  proposals. Each rechecks at its recorded cost, cvc5 1.3.3 confirms the
  verdict, the calling-convention obligations A-01 to A-07 hold, and the
  four x86-64 kernels agree natively on 512 gate vectors and in
  `library check --native`. The three RV64I kernels are checked under the
  RV64I model only; they were not executed, because the admitting host has
  no RV64I emulator. No entry claims to be minimal, new or fast.
- Not added from the same page: rounding up to a power of two, the integer
  base-2 logarithm, reversing a whole 64-bit word and Morton interleaving,
  whose smallest statements of the function found exceed the 64-node
  specification limit; and the trailing-zero count, whose shortest
  constructions found take 23 instructions on x86-64, whose profile has no
  `tzcnt` or `bsf`, and 25 on RV64I, over the 16-instruction limit. Two
  more are added only in part. Sign extension takes the width as a mask:
  the specification language shifts only by constants, and the smallest
  statement with the width as a count found builds 2^(w-1) as a product
  over the bits of w-1 and takes 117 nodes. The digit test is x86-64 only:
  the RV64I profile has no `LUI` or multiply, and the shortest RV64I
  construction found takes 17 instructions. The multiply form of the byte
  reversal is x86-64 only, because the RV64I profile has no multiply.
- `library check` now also lists dominated entries. An entry is dominated
  when another entry with the same contract (problems syntactically equal
  apart from the search settings) costs no more in bytes and in
  instructions and less in at least one. The list only reports: the
  status, the exit code and the library are unchanged. It names
  `saturating-add-x86` (dominated by `saturating-add-sbb-x86`) and
  `signed-saturating-add-x86` (dominated by the `-adc` and `-sbb`
  variants), and makes no minimality claim for any entry.
- Add a paired timing recorder with calibration controls for x86 kernels
  (`tools/machine_qualification/record.py`). It supplies rows to the frozen
  paired-ratio analysis of 2.7, interleaves a byte-identical null control and
  a planted slowdown with the kernels, and withholds every kernel
  classification, in its summary and in every saved per-comparison report,
  in a mode whose controls do not pass.
- Grade every verified catalogue entry from its own evidence, from 0 (not
  established) to 4 (assured). A check counts toward level 3 only after it
  caught planted or known-wrong cases in the same run: one planted wrong
  kernel per checker profile and instruction set, mutants, negative-control
  idioms or refuted plans. Level 4 needs a second method that executes the
  claim with separately written code: native execution for x86-64 kernels and
  a 64-bit vector test of both sides for idioms. Goals stop at level 3: every
  listing now runs an unpruned scan of every typed plan against separately
  written specifications, which makes their reference independent, but it
  runs the same evaluator. A counterexample in a plugin goal's larger
  experiment refutes it, and a goal whose check qualified no plan is not
  established. The summary lists the unmet criteria that hold entries back,
  most frequent first. Kernel calling-convention obligations and native runs
  join the bound check record. Evidence items name the check that produced
  them, and paired timing, an observation of speed, no longer decides a
  recheck status; a native run attempted during a recheck replaces the
  recorded run, which stays only on a host that cannot run the kernel.
  Kernels and idioms mark the independent-reference criterion not
  applicable, since their claim is their own specification, and an
  unreadable idiom file counts as a negative control that was not caught.
  Only the entry's own check, or a refutation by any check,
  decides whether it counts toward syllabus coverage, so a native run that
  cannot execute on a host without a compiler leaves coverage unchanged.
- Add a defect log with root causes, escape causes, containment, process
  changes and guarding tests; `cli.py defects` validates it, including that
  every guard exists, is collected by its runner and is not skipped
  unconditionally, and lists the records guarded only by tests that skip
  under a condition (the browser tests skip without Playwright). Acceptance
  runs it, and a seventh MCP tool, `catalogue_defects`, reads it. Its 49
  records include 13 defects found by an independent review of the grades,
  the log and the readings, 2 more found while fixing them, and 8 found by a
  review of the merged branch; each of those 23 is fixed and guarded by a
  test shown to fail on it.
- Add ontology readings to ZAL (`zal_notation.ontology_readings`): Precise
  English that parses back to the identical document, a plain reading with
  reasons, per-individual drawings, description-logic formulas and closed
  question templates. The workbench uses them to let a person state a
  request by answering questions, read it plainly or as a drawing, and edit
  it in Precise English; the bound frontend still parses and classifies
  every statement before a search. A late response never replaces what a
  person is typing, and the catalogue is rechecked only when it is shown.
- Fix `realize --rules` refusing a solvable problem: the recheck of each
  solver candidate applied all four search rules, although the constraints
  encode three, so a candidate that fit the examples so far but lost a
  required input stopped the run with "rule constraints admitted a candidate
  the enumerator prunes". The recheck now applies the duplicate, order and
  dead rules, and the checker's counterexample refines the query as in plain
  mode. Plain `realize` was not affected; no record was wrong.
- Fix `realize --replay` refusing records that `realize --out` wrote: a
  partitioned record carries a query hash and examples for every subspace
  and could outgrow the 64 KiB JSON input limit. A record file now has its
  own limit of 8 MiB (8,388,608 bytes), which both options apply. `--out`
  refuses a larger record with `RecordTooLarge` and exit 65 and writes
  nothing; `--replay` refuses a larger file with the same reason. A problem
  and every other JSON document that `realize` reads keep the 64 KiB limit.
- The machine-code workflow now runs the second-solver test and the cvc5
  test of the 256-bit tests on the pinned cvc5 1.3.3 under `python3 -B` and
  `python3 -O -B`. It installs cvc5 as the formal-tools workflow does (the
  same archive, the digest in `release/formal-tools-linux-x86_64.sha256` and
  the version line). Before, it never set `ZENO_FCIS_CVC5`, so both tests
  skipped and the workflow reported them as passed. A registry test refuses
  a workflow that runs either test another way or without the pinned cvc5.
- The `machine-code-synthesis` and `catalogue-workbench` acceptance
  scenarios declare cvc5 1.3.3, named by `ZENO_FCIS_CVC5`, as a host
  prerequisite. An inventory on a host without it blocks them instead of
  passing them with their cvc5 checks skipped. `machine-code-synthesis` now
  also runs the second-solver test under `python3 -O -B`.
- Not qualified: native RV64I execution, timing beyond the host, load,
  compiler and call ABI of a recorded campaign, optimality beyond each
  stated scope, a second method for families, recipes and goals, and
  admission of any catalogue entry. Palette minimality statements are
  exhaustive search results under the footprint pruning rules, which are
  argued exact and tested only on small grammars; they are not proofs.
- ZAL user-input JSON is checked against an allowlist schema before any other
  code reads it. One iterative validator (`integrations/zal/input_schema.py`)
  checks the shared workspace, ladder context and theory, trace, contract
  policy as coverage, lift and the loop read it, idioms, capture workspace,
  observation profiles, app and effect-app bindings and the browser POST
  bodies. It admits only declared keys and JSON types, and it refuses lone
  surrogates and non-finite numbers. Each route keeps its own refusal type and
  exit. A non-recursive format's nesting bound is its schema's depth. The two
  free-form fields take measured walker limits: workspace evidence 496 levels,
  ladder `choice` 991 levels (CPython 3.12.3). Coverage now exits 65 before
  `--out` exists for a native `contract-invalid` policy. A refused `loop init`
  leaves no workspace. `server.py` refuses an unreadable workspace with
  exit 2, and a refused POST body gets a 400 response.
  `tools/zal_route_fuzz.py` fuzzes every registered route.

### Known limitations

- Requirements-only `loop question` needs a positive `--max-domain`. Zero
  is refused with exit 1. A positive allowance smaller than the declared
  input domain stops the search inconclusively with exit 2.
- The optional vendored relational ladder adapter,
  `integrations/zal/relational_profile/vendor/ladder_adapter.py`, which
  `run.py` does not expose, has no refusal handler. Any ladder refusal,
  including an empty `{}` context or a deeply nested context file, exits 1
  with a traceback and writes no output. The adapter stays byte-identical
  to its pinned upstream capsule in 2.8. The next ZAL release adds the
  handler with a capsule re-pin.

## 2.7.0 - 2026-10-31

- All workspace packages are version 2.7.0. The release has open
  requirements: the [gap register](docs/FACTORY_GAPS_27.md) states each open
  row's current boundary and the evidence it still needs, and the
  [continuation guide](docs/DEVELOPMENT_27.md) gives the commands to
  reproduce and continue it. The entries that begin "Not qualified" state
  what this release does not qualify.
- Add experimental Python [ZAL observation contracts](docs/zal/OBSERVATION_CONTRACTS.md):
  partial-observation safety through the existing arena checker, bounded
  service and abstract event costs, complete finite paired-history comparisons,
  source-bound replay, and generated arena, belief, and counterexample diagrams.
  This adds developer tooling; native Authority and shell qualification are
  unchanged.
- **Breaking change for stores and adopted contracts:** a store records its
  contract identity, which ends with the evaluator digest, and that digest
  covers the release version in the workspace and crate manifests. A 2.7.0
  build therefore refuses a store created by a 2.6.0 build of the same
  contract for `state`, `--audit` and `--upgrade` alike, and writes nothing.
  The refusal is named `OtherRelease`: the identities differ only in the
  evaluator. Every other identity mismatch is still refused with `Identity`.
  Migration steps:
  - Keep using such a store with the 2.6.0 build that created it, or start a
    new store with the 2.7.0 build in a new, empty file. Upgrading 2.6.0
    stores is not supported.
  - A contract adopted with 2.6.0 refuses to generate and names the remedy:
    run `zeno-fcis contract refresh-receipts DIR` once. It checks every
    adoption again and changes only the checker identity in each receipt.
    Then rebuild the application from the refreshed directory.

  Stores created by 2.4.0 applications remain upgradable.
  `tools/check_contract_upgrade_26.py` checks both refusals against artifacts
  made by the 2.6.0 CLI built from tag `v2.6.0`. Until the release-independent
  evaluator identity of gap row F27-31 exists (targeted at 2.8), every release
  changes every contract identity and transform receipt in this way.

- Add experimental [machine-code synthesis](docs/MACHINE_CODE_SYNTHESIS_27.md)
  for straight-line x86-64 and RV64I kernels over 64-bit words. An LLM or
  another proposer supplies raw machine bytes, or a bounded search walks the
  problem's instruction palette. A separate byte decoder and a full-word SMT
  check decide the declared property for every admitted input and entry
  state, and each counterexample is replayed concretely. Emission writes the
  bytes, a relocatable ELF object and assembly, and replay checks them again.
  Profile 1 covers register words modulo 2^64. Profile 2 adds the CF, ZF, SF
  and OF flags, carries, comparisons, selects, sign-extended immediates, up to
  six inputs and two results. Profile 3 adds declared memory regions on both
  targets. Arithmetic contracts name the meaning (modular, checked or
  saturating) before a problem exists, and ZAL word-kernel profiles 1 and 2
  state a kernel in controlled English and lower it to a problem.
- Search skips candidates that footprint rules classify as never needed
  (duplicates, reorderings, lost inputs and dead instructions), stops at the
  incumbent's cost bound and offers a split search for two-result kernels. The
  rules are designed so that, when no solver answer is unknown, an exhausted
  search reports the same optimum as full enumeration (which `--no-prune`
  restores); this was checked by enumeration on eighteen small cases under the
  registered instruction models, not proved in general. `realize` asks the
  solver whether any admitted program below a cost bound exists in the
  palette, in one query per length or in partitioned and adaptive subspaces,
  and `--replay` re-establishes the whole record. `--rules`, off by default,
  adds the duplicate, reordering and dead-instruction rules as selector
  constraints; the lost-input rule is not encoded. A "no program" answer holds
  for the stated palette, machine model and bound only; a test compares
  `realize` with exhaustive enumeration on every test and library problem
  small enough to enumerate. Exact specialization and per-result slices are
  checked like any other kernel.
- Add a checked kernel library. `library check` rechecks every entry with the
  current checker at its recorded cost and rebuilds its object; `--native`
  also runs each x86 entry against its reference on edge and pseudo-random
  vectors, and `library bench` times x86 register-kernel entries against GCC
  `-O2` code on the measuring machine only; memory and 256-bit entries are not
  timed. The library holds register and memory kernels for both targets, plus
  four 256-bit kernels over four-limb regions (add, subtract, unsigned and
  signed less-than) that were proposed rather than searched. Its entries
  include seven LLM-proposed x86-64 kernels, each checked at its recorded
  cost: signed saturating add and signed saturating subtract, each at 22 bytes
  and 6 instructions and at 25 bytes and 5 instructions; unsigned
  difference-or-zero at 11 bytes and 3 instructions; an exact zero-byte mask
  at 30 bytes and 7 instructions; and packed unsigned 16-bit addition across
  four lanes, each lane modulo 2^16 with no carry between lanes, at 42 bytes
  and 9 instructions. The packed addition is the known construction of Warren,
  *Hacker's Delight*, 2nd edition (2013), section 2-18 ("Multibyte Add,
  Subtract, Absolute Value").
- `second-solver` gives the query of each library `equivalent` verdict to the
  pinned cvc5 1.3.3, and counts the verdict as confirmed only when cvc5 also
  answers unsat. Both solvers read the same formula, so this does not check
  the instruction models, the encoding or the pruning rules. A
  calling-convention gate checks kernels as leaf functions against
  obligations A-01 to A-07, each at its stated evidence level, and a native
  trampoline harness checks x86 kernels for preserved registers, stack,
  return address and control state. Planted-defect campaigns cover the
  checkers and the search pruning, and a seeded differential fuzzer covers
  the machine-code decoders. `tools/machine_qualification/performance.py`
  analyses supplied paired measurements under a frozen plan; it measures
  nothing itself.
- Not qualified for machine code: the full-state frame, fault and
  ISA-refinement obligations; active CET and LP64D; loaded-code and
  source/artifact correspondence; qualified embedded execution and measured
  performance comparisons; and application integration. The RV64I instruction
  models were generated, not derived from vendor specifications. A
  machine-code CI job compares the RV64I forms with GNU `as` and runs them
  under QEMU user mode, which is evidence about the emulator rather than
  RISC-V hardware; RV64I library entries report `native: not-run`. A check
  against the Sail RISC-V model is future work.
  Optimality claims are relative to a palette and the stated model.

- The named Python readers of outside ZAL JSON keep each number's exact
  decimal value or refuse it with a named reason, through one policy
  (`integrations/zal/json_numbers.py`). It covers the generic reader, the
  semantic and finite libraries, ladder contexts, command inputs, traces, MCP
  and browser requests, the local agent transport and the learn, binding,
  strategy, ladder-statement and idiom readers. Some readers in the optional
  category and relational profiles still use plain number parsing and are
  listed as open in `integrations/zal/test_json_numbers.py`. Contract policy
  JSON admits integers within i128 only, as the Rust reader does. A test fails
  on any unlisted `json.load(s)` call. The Rust readers of ZAL JSON are
  targeted at 2.8.
- Add the optional ZAL relational profile for finite C2 and C2mod formulas.
  It keeps a 32-file capsule of its Haskell backend, bound to the upstream
  revision. `qualify.py` runs an equivalent of the omitted upstream harness
  on the current files: it builds the worker with GHC 9.4.7, checks exact
  counts and supplied-model evaluations against an independent oracle and
  comparisons against independent enumeration, and runs malformed-input,
  forged-response, interruption, compiled-mutant and replay controls. An
  independent review of the comparison procedure, the upstream
  ladder-adapter suite, the FCIS bridge vectors and the Lean arithmetic check
  remain open.
- Add optional ZAL packages: a meaning and story package with typed notation
  and Lenses on retained abstractions; a bounded finite semantic library;
  explained ontology classification, with controlled-English rules, premise
  explanations and six read-only operations in the ZAL MCP bridge and the
  ontology CLI; an optional category Lens host; the finite-FSM3 authoring
  profile; explicit app input bindings; and a finite eligibility synthesis
  pilot. Classification does not certify behavioural relations or
  application lowering, and native app provenance admits finite-FSM2 models
  only. The
  [ontology-to-arithmetic handoff](docs/ONTOLOGY_ARITHMETIC_HANDOFF.md) turns
  DeFi classifications into source-bound U256 and I256 requirements and
  verification tasks; it changes no production arithmetic.

- Add default-off full-width values: `Value2`, codec2 and Schema2 with `U256`
  and `I256` leaves (features `value-profile-2` and `schema-profile-2`), with
  source-bound native tests. Verus proofs of the actual Rust bodies, under
  stated assumptions, cover the shared limb comparator, construction, views
  and numeric order, the public constants, conversions, checked addition,
  subtraction and negation, `try_i128`, and the unsigned and signed multiply
  and divide methods, including the 512- and 768-bit wrappers and the
  unsigned `mul_div` family. See
  [full-width numeric foundations](docs/NUMERIC_256_FOUNDATIONS_27.md). The
  square-root family, the raw 512-bit word views, Schema2 refinement and
  full-width programs, laws, Authority, synthesis and applications remain
  open. Compiler and erasure correspondence is assumed.
- Integrate checked parsing: syntax certificates whose Rust checker has
  Verus soundness contracts (acceptance implies a complete grammar derivation
  with ordered full token coverage), a proved correspondence between
  diagnostic-free lexing and the original source tokens, resource preflight
  and iterative scalar parsing. The parser proof gate checks the native
  configuration of every bound Rust source before preparing proof tools. The
  version 1 language and public AST APIs are unchanged. Refinement from the
  parser to the native checker remains open.

- Add experimental [runtime assembly](docs/RUNTIME_ASSEMBLY.md):
  `zeno-fcis assemble` builds reviewed scalar examples, such as task-status,
  from a closed, source-bound manifest, runs their journeys and packages the
  result failure-atomically. It is not a general application framework. Add an opt-in
  `TrustedDispatcher` that dispatches the exact retained bytes of approved
  pending intents, a [runtime refinement pilot](docs/RUNTIME_REFINEMENT.md)
  checked by `contract refine-check`, and native worker isolation source with
  explicit host checks. The worker's runtime pins are described in its empty
  launch environment, and its development-host gate passed on one Linux
  x86-64 host; that is not installed-release qualification. ZenoUI source
  adds grouped command forms and fixed-table bindings; neither is qualified
  in a complete generated application.
- Add `zeno-fcis contract postconditions`, an opt-in prototype that checks a
  proposed postcondition on the contract's committed decisions and against
  supplied faulty policies.
- `guide` lists 41 cards; the twelve commands that had none now have cards
  with exact commands, limits, verdicts and exit codes, and a test fails when
  a leaf command has neither a card nor a stated exclusion.
- `tools/binding_register.py` lists every tracked source binding with the
  producer that rewrites it or the reason it has none, and fails on an
  unlisted binding, an entry that matches none or a missing producer. Five
  producers rewrite stale pins with `--write` and report them with `--check`.
- `tools/atdd.py run --keep-going` records a pass, fail and blocked inventory
  with one receipt per scenario, bound to the commit and tree; `--shard I/N`
  and `--resume RUN_DIR` split and continue a run. Scenarios declare their
  host prerequisites, such as the pinned solvers, Node.js 22, bubblewrap,
  GNU binutils and the installed Lean toolchains, and a missing one makes the
  scenario `blocked`, never `pass`.
- Contract lemmas, formula probes and the postcondition screen now work on a
  contract whose text holds 4294967295; they previously refused with "has no
  free law ID". `explain --code` refuses an unregistered diagnostic code with
  exit 64 instead of exiting 0. Several refusals now name the field, flag,
  file or variable involved.
- Add fuzz targets with differential oracles for codec2 envelopes, Schema2
  envelopes and worker channel frames. CI builds them but does not yet run
  them for a bounded time.
- Add designs, without implementation, for a purity check of generated
  applications, application backup and restore, and a
  [ZAL application bridge](docs/zal/APPLICATION_BRIDGE.md). Add research
  prototypes for finite-local compositional safety checking and bounded
  abstract-machine search, and a
  [feasibility standard](docs/RESEARCH_FEASIBILITY.md) for algorithm claims.
  None of these is a production feature.

- Not qualified in 2.7.0: the open P0 rows of the gap register are
  native-checker refinement (F27-01), worker isolation and installed routing
  (F27-02), durable effect authority, publication and fencing (F27-03),
  current-program subjects across consumers (F27-04), release, platform and
  evidence closure (F27-17), which closes only with the release commit's
  recorded evidence, and released 2.6.0 compatibility (F27-23), whose
  documented break is described above. Every P1 and P2 row is open except
  F27-24 (bindings) and F27-29 (command cards). In particular, the purity
  step that generated application READMEs describe still refuses (F27-30),
  generated applications have no verified backup and restore (F27-28), and
  payload-carrying variants have no contract form (F27-27). Browser and TCP
  qualification of generated applications remain separate gates.

## 2.6.0 - 2026-10-24

- All workspace packages are version 2.6.0. The planned 2.5.1 work is
  included; there is no separate 2.5.1 release.
- **Breaking change:** a 2.6.0 build refuses a store created by a 2.5.0
  build of the same contract, because the store records the evaluator
  identity and 2.6.0 changes the evaluator; nothing is written. Keep such a
  store on its 2.5.0 build or start a new store. Stores created by 2.4.0
  applications remain upgradable.
- Admit unsigned 128-bit multiplication and floor or ceiling division, checked
  casts between `U128` and `I128`, payload-free sum types as typed numeric
  decision inputs, and laws scoped `on reject:REASON_ID`. These change the
  meaning of verified specifications, and the evaluator identity is
  regenerated: transform receipts recorded by 2.5.0 no longer replay until
  `zeno-fcis contract refresh-receipts DIR` checks each adoption again.
- Add keyed collections: key types, maps, named entries and summaries in
  `.zeno` (project-spec format 5), `contract collections DIR`, and paged
  replay that restores a long history with bounded memory. See
  [keyed collections](docs/COLLECTIONS.md).
- Add the `shell-effects` feature of the generated withdrawal-queue
  application: `shell_effects::Effects` commits, recovers after a lost reply
  and delivers outbox records against real storage, a deterministic world
  that injects faults, or a recorded run. See
  [shell effects](docs/SHELL_EFFECTS.md).
- Add `contract two-run`, `contract distribution` and `contract risk`,
  contract tables expanded while the file is parsed (`check --expand`), and
  table games with fairness.
- Symbolic review encodes guarded observations whose values have different
  kinds. Unsupported encodings and exhaustion of the 63-split limit leave
  review and lemma questions UNKNOWN, exit 2.
- Value decoding caps nesting at 1,024 levels, the catalog's value-depth
  ceiling, even when `ValueLimits::max_depth` is larger
  (`ValueLimits::effective_max_depth`). Each collection's initial reservation
  is bounded by the remaining wire bytes and the remaining node budget. The
  default depth limit stays 64 and the canonical encoding is unchanged.
- **Breaking change for scripts:** verdict commands follow the shared
  [exit contract](docs/CLI_REFERENCE.md#exit-codes): a refutation exits 1 and
  an undecided result exits 2. Scripts relying on exit 0 for a refutation must
  change.
- Add `zeno-fcis guide list` and `zeno-fcis guide show NAME`: 29 cards with
  exact commands, outputs and limits.

- Add `zeno-fcis new --contract project.zeno --app`: an explicit pinned UI
  build, checked core, SQLite shell effects and authenticated ingress server
  with embedded static assets and a source-bound app manifest.
- Add durable UI previews and original-key recovery, checked journeys for
  withdrawal queue, inventory reservation and the wide counter, and an
  expanded ingress fault corpus including time, disk-full and I/O responses.
- Authenticate browser sign-in before mounting commands; hold credentials
  only in private transport memory and check empty/wrong-credential refusals.
- Add [Build an app with ZenoFCIS](docs/BUILD_AN_APP.md). Browser, TCP and
  release qualification remain separate gates.

- Add `construct --family priority-collection --requirement BUNDLE
  --owner-approval FILE --layout T|I --out DIR` and a
  [construction guide](docs/CONSTRUCTION.md). The command uses frozen meaning,
  bounded typed sketches and exhaustive native refinement; it retains candidates,
  counterexamples and receipts. Unsupported families refuse by name. Scope is
  capacity two with three identities, two priorities and two lifetime insertions;
  no correctness claim for arbitrary capacities or applications is made.
- Add `contract refine-check`, the pure representation-refinement API and the
  reservation example. Results distinguish full finite refinement, the first
  counterexample and inconclusive checking. Reports confer no application,
  migration, publication or resource authority.

- Restore upgrades of contracts adopted with the released ZenoFCIS 2.4.0 CLI.
  Retained policies, receipts and store history are checked with the copied
  released evaluator. Genesis and non-genesis version 1 stores upgrade to
  version 2 while preserving pending delivery IDs. The upgrade checks the current state laws, and all
  subsequent decisions use the current evaluator. Compatibility covers the
  2.4.0 release only; edited superseded versions still refuse.

## 2.5.0 - 2026-10-18

- **Breaking change:** 2.4-adopted contracts, their i64 transform receipts,
  and stores created by 2.4 applications are incompatible with the 2.5 integer
  encoding. Use the 2.4.0 CLI and matching 2.4 runtime, or re-adopt the original
  pre-adoption contract with a newly checked 2.5 candidate and receipt and
  start a new store. Re-adoption does not migrate existing stores.
  Compatibility for the 2.4.0 release is restored in 2.6.

- **Tested and finite checked:** extend loop doors, exact transform checks,
  replay and point evaluation to the main signed 128-bit arithmetic route.
- **Tested:** add explicit POSIX/systemd containment selection and CPU-time
  stage budgets with independent FINISH checks. Sub-resolution POSIX requests
  stop inconclusive before START, preserving intake and durable accounting.
- **Tested and finite checked:** add signed fused floor, units, scales and
  bounded rounded chains, preserving final-fit refusals and prefix rounding.
- **Proved in reviewed Verus profiles:** repair arithmetic quotient/remainder
  and projection proofs, extend assembly terms with signed floor, and update
  the retained verification workspace for 128-bit scalars. The pinned Verus
  profiles are run on the release source as part of release qualification.
  This is no whole-application theorem.
- ZenoDEX Spot: for any group of accounts and any number of operations, rounding gains stay below one atom per asset per account. This is kernel-checked in Lean for the pool's contract model. The Rust implementation is checked against that contract exhaustively on bounded domains and by replay. A machine-checked refinement from the Rust code to the model, and a no-profitable-round-trip theorem, are planned for 2.5.1.
- **Tested:** bind each knowledge invocation to an immutable bounded snapshot;
  knowledge and strategy proposals retain no decision or publication authority.
- **Tested tooling:** improve bounded qualification scheduling and source-policy
  handling. No release-wide speedup is established.
- Code is LLM-generated or synthesized. Under extreme concurrent filesystem
  I/O a contained capture may stop inconclusive and fails closed. Systemd paths
  need a host with a user manager. Packaging, signing and publication are
  separate gates; this entry records the release changes.

## 2.4.0 - 2026-10-15

- Add checked scalar multiplication, floor/ceiling division, fused mul-div and
  exact product comparisons to authored rules, with explicit arithmetic profiles
  and refusal boundaries. Existing narrow and fused operations remain distinct.
- Inline four closed evaluator adapters. Earlier paired measurements on one
  serial workload showed lower instruction and elapsed costs; no release-wide
  performance claim is made.
- Add the Spot arithmetic proof pilot for fee splits, bounded exact-in swaps,
  liquidity burns and closed graph bounds. Its scope is arithmetic, not business
  acceptance, authorization or arbitrary histories.
- Add structured usage-knowledge reasoning, evidence-bound advisory records and
  optional loop replanning. Knowledge proposals cannot authorize programs or
  replace exact checking and replay.
- Add bounded search diagnostics and reference-enabled learn/split completion
  through complete capture, exact checking and receipt replay. Unsupported
  references and exhausted budgets remain unqualified.

- Add requirements-only version-space questions to `loop question
  --specification`: propose distinct full-domain meanings, minimax answer
  partitions and minimum conflicts relative to a finite sketch, without an
  existing core. A single meaning is reported as checked only after the
  library law evaluator checks every requirement and `transform check`
  receipts replay. Owner tuple answers and stop use the existing ZAL terminal
  channel; model suggestions remain advisory. Budget stops are inconclusive
  (exit 2), expose no count or candidate and spend no attempt. No intent
  beyond the declared grammar/domain or optimal conversation is claimed.
- Freeze the sketch meanings search's joint pivot, initial spaces and hole
  order. Charge terminal assignments or disjoint pruned subtrees separately
  from internal visits and class-value work. Partial class construction
  cannot establish an empty space. This changes proposal traversal and
  accounting; it claims no runtime improvement.
- Add `loop capture open|packet|candidate|status`: contained Python-function
  reference acquisition over a declared finite domain and example-only proposals.
  `captured-exact` requires the existing `transform check` and receipt replay
  against the complete frozen observed table; `examples-equivalent` is only an
  intermediate proposal. Pre-decision budget stops spend no candidate attempt;
  decided refutations are charged before advisory feedback. Add paired
  `zal/fcis-loop/1` capture acts and five example-only `zal_capture_*` MCP tools;
  provisioning and private status stay owner-side. Unsupported containment is
  refused. Future executable equivalence assumes a pure deterministic reference;
  no live model, arbitrary native format, adoption or release qualification is
  claimed.

<!-- BEGIN bounded strategy knowledge engine -->
- Add bounded stratified Datalog, queries, public-schema consistency checks and
  type-directed plan proposals under the existing `loop strategy`. Load user-supplied knowledge through explicit external `--kb PATH` values,
  which take precedence over `ZENO_FCIS_KB`. Without `--kb`, load the
  environment variable as an OS-separated path list; with neither configured,
  use the neutral compiled example. Reuse the closed type algebra,
  keep plan results advisory, and refuse every other `.kb` file in source and
  release packages. Add example-only paired ZAL acts and independent controls.
  No private knowledge, evidence-derived recommendations, executable primitive,
  program acceptance or owner-answer authority is included.
<!-- END bounded strategy knowledge engine -->

<!-- BEGIN typed strategy algebra and modes -->
- Extend the existing `loop strategy` with typed case composition, conditional
  weak-fault diagnosis and questions that distinguish finite readings only
  when they change an answer. Share closed, budgeted plan type checking and
  trace conformance with `loop pipeline` and strategy selection. Split
  programs require existing full-domain transform check and receipt replay;
  other outcomes remain proposals. Add the named learn-corpus interface, both
  ZAL surfaces, existing owner-gate routing and independent reference controls.
  No direct owner-answer path, interpretation completeness, actual-fault,
  performance or release qualification is claimed.
<!-- END typed strategy algebra and modes -->

- Add `loop pipeline`, `loop strategy` and `loop rules`: guarded completion,
  repair and optimization; fixed-grammar strategy selection frozen before
  distinct evaluation tasks; and concrete rewrite discovery with target-domain
  and whole-program rechecks. These are proposers. Qualification requires the
  existing `transform check` and matched receipt replay over the complete
  declared finite domain. Budget stops are inconclusive and spend no attempt.
  Add both `zal/fcis-loop/1` surfaces, workspace routing, independent table and
  grammar references, planted-fault controls and acceptance scenarios. No
  optimality, universal rewrite, model-quality, owner-intent or deployment
  claim is made; strategy gate-work figures are conservative pair allowances.

- Add `loop learn --spec FILE` for the fixed checked vocabulary: bottom-up
  expression enumeration, smallest vocabulary-cost representatives, minimax
  questions and minimum example conflicts. Counts, uniqueness, partitions and
  outside-vocabulary results remain bounded proposals. The existing library
  evaluator checks the lowered program against every provided or confirmed
  example; incomplete search/checking is `inconclusive` (exit 2) with no count,
  program or attempt. Add learn acts in both `zal/fcis-loop/1` surfaces and
  owner-only terminal confirmation. No multiplication, supplied primitives,
  noise-based acceptance, hidden-reference equivalence, adoption or optimum
  beyond the declared vocabulary cost is claimed.

- Add the specification-gap judge to `contract review --gaps` (packet
  `zeno-fcis/contract-review/3`). Over the whole declared domain it proposes
  every decision a contract of the same schema could make without deliveries
  and asks the library's law evaluator which the declared laws admit: tuples
  the laws determine, how many classes, reject reasons and successors they
  leave open, each law's activation, whether they admit a core that rejects
  everything, and which mutants the Authority refuses on at least one input
  where they differ (caught) or never refuses there (admitted). `--gaps-laws`
  checks proposed laws against the contract's decisions before measuring them,
  and the repeat measure is bounded by `--max-work` too. The
  extended mutant catalog `zeno-fcis/contract-review-mutants/2` keeps every
  version 1 mutant and its number and adds `negate-guard`, `drop-case`,
  `flip-class` and `perturb-successor`. Without `--gaps` the review packet is
  unchanged, version 2.
- Add `contract profile` (valid, reachable and Moore-minimal states, memory
  bits and behaviour on pre-states that break a state law), `contract lemma`
  (candidate state invariants judged by induction over the declared domain,
  with the first counterexample to induction and a shortest trace when false),
  `contract scenario` (runs of decision examples under `# scenario NAME`
  headers, replayed through the contract, every mutant and the
  reject-everything core, crediting kills only when every scenario passes on
  the contract) and `contract probe` (`explain`, `reachable`, `count`,
  `implies`, `decisions`, `depends`). Every judge is advisory and binds the
  contract to the library Authority as an application does. Every judge except
  `scenario` and `probe explain` enumerates the declared domain and is
  inconclusive (exit 2) over `--max-tuples`, as `review --gaps` is over
  `--max-work`, never a pass. A judge's malformed input exits 65. See
  [contract judges](docs/CONTRACT_JUDGES.md).
- Check the judges on all 77 core-component instances and four variants
  against a separately written reference, `tools/contract_judges_reference.py`,
  which recomputes the profile, the admissible counts, activation and
  reject-everything verdict, lemma verdicts, scenario verdicts and three probes,
  but not mutant classifications; with recorded known answers and fault
  controls routed through each comparison (`tools/check_contract_judges.py`;
  ATDD `specification-gaps` and `core-profile`). This is bounded evidence about
  those subjects, not a proof about other contracts.
- Add the composed-domain profile to `contract check-composition`: manifest
  `zeno-fcis/checked-composition/3`. Every participating component decides each
  request in merge order on one pre-state, with inputs bound from the request
  and earlier components' pre-state; a Reject or any refusal ends the step with
  no change, and the first CommittedFailure commits the successors up to and
  including its own. The checker plans `local`, `assume` and `couple`
  obligations with exact sizes, and the decision and formula tables the check
  builds, refuses a plan over budget before evaluating anything
  (`evaluated: 0`), and checks a plan within budget exhaustively,
  without enumerating the global product. Verdicts are `proved`, `violated`
  with the first witness, or `refused`. The claim rests on these finite checks
  and an induction argument stated in the guide; it is not machine-checked.
  A component may own no state: `/3` binds its state read-only and requires
  every committing decision to leave it unchanged, while `/1` and `/2` keep
  refusing such a leaf, and a contract with no state field at all has no route
  through the contract compiler. Results and receipts have schemas
  `zeno-fcis/composed-domain-result/1` and `zeno-fcis/composed-domain-receipt/1`;
  `--replay` carries the receipt's verdict (`replayed-violated` and
  `replayed-refused` exit 1); `--joint-table` prints the joint step on every
  reachable pair, and `JointComposition` exposes it as a library API.
  `--aggregate` and
  `--write-aggregate` are refused for `/3`. See
  [composed-domain composition](docs/COMPOSED_DOMAIN_COMPOSITION.md).
- Check the profile against a separately written reference,
  `tools/composition_domain_reference.py`, and a fresh-seed run of random
  compositions of the declared core-component instances
  (`tools/composition_domain_soundness.py`), which compares every verdict with
  a breadth-first oracle over the reachable product and the joint step on
  every reachable pair; ATDD `composed-domain-*`. This is evidence over the
  generated cases and fixtures, not a proof about other compositions.

- Build a macOS executable for Apple silicon (`aarch64-apple-darwin`, minimum
  macOS 11.0) on GitHub's macOS 15 arm64 image beside the Linux x86_64 one. The
  release workflow installs each host's archive as the installation guide
  documents and uses it (`tools/check_installed_cli.py`), merges both hosts into
  one manifest, checksum list and bundle (`rc_package.py merge-hosts` and
  `downloads-list`), and checks the set against its source commit by content
  (`tools/check_release_custody.py`). CI adds macOS Clippy and portable tests.
  On macOS the contained checker runtime and `synth verify` execution exit 2
  without running; the executable is ad-hoc signed only, not notarized.
  Document the Linux executable's glibc 2.39 floor.
- The SQLite shell sets `synchronous=EXTRA` instead of `FULL` on every
  platform, so each commit also syncs its rollback-journal deletion. On Apple
  platforms it also turns on `fullfsync`, so SQLite's file syncs use
  `F_FULLFSYNC`. Durability against power loss still depends on the drive.
- Add the OCaml scalar consumer to the acceptance portfolio
  (`ocaml-scalar-consumer`), with the Ubuntu 24.04 OCaml 4.14.1 packages pinned
  by version and installed-file hash.
- Extend the library evaluator with signed/unsigned 128-bit values and whole
  declared compound values. Numeric graphs have a 4,096-node/64-output cap;
  legacy upgrade equivalence refuses programs above its 256-node budget.
  Add the original zUSD characterization corpus and CLI capacity regressions.
- Contain parallel checker workers under the caller's CPU policy and runtime
  ceiling. Failed offline runs publish no receipt; durable loop stage receipts
  remain replay-checked history. Add physical containment and mutation controls.
- Preserve JSON layout and escaped key spellings when adopting a decision
  program; support compact and CRLF rule files without rewriting existing bytes.
- Add six closed composed application profiles with independent references,
  complete finite corpora, durable journeys and planted law violations.
  Final combined qualification and publication remain pending.
- Add `zeno-fcis-program-search` (2.4.0): an untrusted, deterministic search
  for smaller programs that behave like a given finite decision program, by
  don't-care resubstitution, top-down synthesis, decision-list folding and
  decision-diagram resynthesis, under explicit budgets. It proposes; `transform
  check` decides. Add the `search_program` example driver,
  `tools/measure_program_search.py` and an independent table reference for
  tests and controls.
- Add the bounded loop's doors (2.4.0): `loop candidate --expressions`,
  `loop sketch`, `loop family` and `loop transfer`, with the untrusted
  `zeno-fcis-loop-doors` crate (the loop expression language with holes and
  family parameters, lowering, inverse semantics, failing regions, repair
  sites and repairs, sketch completion searching over meanings, family fits
  and transfer), and `loop meaning`, which keys a program by its observation
  on every declared input (equal keys exactly when `transform check` finds
  two programs equivalent, within its limits). The loop workspace answers a
  refuted program written another way from memory. Add `loop question`,
  `loop teach-back` and `loop decompose`, and route the loop workspace's
  laws, invariants (with counterexamples to induction as feedback),
  scenarios and probes to the contract judges. Their results hold over the
  contract's declared finite domain only. A question's answer becomes laws
  checked by the gaps judge; an answer's reject reason has no law form, so
  only the question door applies it and the gaps judge does not see it.
  `loop decompose` steps 1 to 3 are the door's own evaluation of the
  components' tables and claim no composition; with `--compose`, the
  composition checker's joint step is compared with the core on every
  declared input, and its `proved` obligation check says only that the
  generated composition is well formed and stays in its domains. The doors
  propose; every program a session door reports accepted, completed or
  "checked repair" has passed `transform check` and its receipt replay.
  Family results hold on the checked instances only. Add ZAL's loop profile
  `zal/fcis-loop/1` in `integrations/zal` (both surfaces, the shared loop
  workspace, the owner's `terminal.py loop` commands and five `zal_loop_*`
  MCP tools with no answer tool), `tools/loop_doors_reference.py` (an
  independent reference for regions, unrealizable claims, teach-back and
  question counts, rule meaning keys and interface counterexamples),
  `tools/loop_doors_controls.py` and
  `tools/loop_judges_controls.py`. Add a
  care-masked top-down entry to `zeno-fcis-program-search` for these doors.


The component catalog’s declared laws do not fully specify its decisions. Finite-domain contract-judge runs across all 77 supported instances (107,518 input tuples) found 0 decisions uniquely determined by those laws; in every instance the laws also admitted a core that rejects every request. All 77 declared state laws were inductive over their respective finite domains. These invariant checks establish bounded state preservation, while acceptance conditions and rejection reasons still require additional specification and behavior examples. Mutant results cover only the finite mutation catalog, and these advisory checks provide neither a general proof nor release qualification.

## 2.3.0 - 2026-10-13

V2.2 and V2.3 development is consolidated into one source version for the
stable 2.3.0 release. This section records source changes; final acceptance,
platform qualification and publication are not claimed. See the
[release notes](docs/RELEASE_NOTES.md) for the supported scopes and boundaries.

### Breaking changes since 1.1.0

- The crate root and prelude use the checked program API. V1 data and evidence
  tools move to `zeno_fcis::legacy`; value variants become constructors such
  as `Value::boolean(true)`. `PublicationOutcome` replaces
  `TransitionDecision`.
- The library owns decision and law evaluation, metering and publication.
  Native transition callbacks, application law engines, caller-built meters
  and public candidate sealing leave the normal API. The SQLite shell
  accepts library publications and does not migrate older databases implicitly.
- Generated Cargo applications bind to the matching ZenoFCIS source tree;
  an installed CLI needs `new --source`. Evaluator/source identities are
  refreshed, so earlier source-bound artifacts are not interchangeable.
- `prove --backend lean` returns `UnsupportedMode`. Solver and Verus evidence
  does not become Lean kernel-checked evidence.
- `loop` and `transform check --offline-parallel` need Linux cgroup v2,
  memory/pids controllers and a systemd user manager. Unavailable containment
  gives an inconclusive result. Serial checks and ordinary library use do
  not require that runtime.

### Library, contracts and stores

- `bind_catalog`, `bind_program`, `Program::publish`, genesis and replay use
  the mandatory checked route over original state, command and supplied
  context. The library checks every applicable declared law before issuing
  a private, non-`Clone` committing publication.
- Signed/unsigned 128-bit library values and whole declared compound values
  use checked numeric evaluation. Nested field selection and numeric CLI
  authoring/lineage upgrades remain unsupported. CLI contracts support 4,096
  nodes, 64 inputs and 64 outputs with checked i64 expressions; transform,
  optimizer and loop receipts retain the 256-node/16-output bound.
- `zeno-fcis-contract` holds the compiler's functional core and the
  checked-composition API. `contract diff` uses the store's comparisons for
  successors and renames. `contract adopt` preserves JSON layout, escaped
  key spellings, compact files and CRLF files.
- `migration/2` adds checked expression splits, total injective payload maps
  and explicit drops of unread state fields. Forward simulation and later
  generation/upgrade/audit replay recheck admission. Existing migration/1
  carry, rename, default and table splits remain available.
- Schema-10 lineages replay history and retain chained upgrades and original
  delivery identities. Delivery uses consuming tokens; transport is at
  least once and needs receiver idempotency for one effect.
- The store uses `synchronous=EXTRA` everywhere and `fullfsync` for SQLite
  file syncs on Apple. Hardware must honour requested syncs. Crash-injection
  hooks are disabled by default behind a dedicated test feature.

### Checking and search

- Contained checker children have a 64 MiB memory cap, zero swap, 64 tasks
  and bounded inherited CPU policy. Offline failures publish no receipt.
- Loop sessions use `checked-i64-v1` by default, scaled work ceilings and
  `zeno-fcis/checker-work/4`; earlier policy sessions must be reopened.
  Repeatable `--seed` proposals are ordinary checked attempts without a
  model call. Equivalent review mutants can be exported as programs.
- Canonical encoding uses fixed 16-byte words, preallocated output and bulk
  byte append; legacy numeric projection reserves output space. No
  release-wide performance improvement is asserted.
- `transform check-certificates` and `replay-certificates` require a complete
  pinned Carcara-checked Alethe certificate for every difference query in
  the supported eager checked-i64 Boolean/linear-integer fragment. The
  runtime/query refinement covers ordered outputs and failures with a
  nonbinding Step limit. These receipts grant no adoption or publication
  authority.
- `contract check-composition MANIFEST [--aggregate DIR | --write-aggregate DIR]
  [--receipt FILE | --replay FILE]` checks finite leaves, StateFacts,
  interface implications and a generated aggregate without enumerating the
  joint product. Its safety proof is over the abstract evaluator specification;
  the enumeration, validator, interval/meter checks and actual-decision link
  remain a tested trusted base. Conditional histories require checked
  genesis and stated outer assumptions. There is no runtime capability or
  liveness, fairness, trace, delivery, asynchronous/shared-write coupling theorem.

### Templates and integrations

- Six added templates cover account lockout, orders, inventory, compliance,
  withdrawal queues and treasury controls. Ten finite component families
  have 77 closed parameter instances checked over 107,518 raw transition
  inputs; 17 planted law mutants each produced one law-refusal finding.
  Certificate issuance/replay and accompanying tamper qualification passed.
  Six coupled applications checked 373,056 finite input tuples and passed
  180 native tests, including 53 named fault controls; separate warehouse
  reviews found five law refusals and a distinct destination/outbox mismatch.
  Replay supports only the declared finite scope; overlapping counts are
  not additive and establish no formal family theorem.
- The finite Tau import/export kit requires query-by-query SMT agreement.
  Local native checks covered 262,144 allowance inputs and 20,480 spend inputs.
  Separate Tau/SMT runs corroborated 150 allowance and 373 spend positive
  queries, and rejected 10 and six planted controls respectively, with no
  disagreement or incomplete verdict. Results are attested per query, with
  no whole-domain Tau, authentication or publication-authority claim.
  The OCaml consumer drives generated Rust applications;
  Rust retains decisions, laws and storage. ZAL remains an optional finite-model
  authoring prototype outside the released API.
- Local Linux preparation passed 148 SQLite tests with zero ignored tests
  and an OCaml run with 24 native negative cases and two overflow controls.
  Compliance-gateway synthesis conformance checked 2,880 inputs for each of
  Rust, Python and JavaScript; conformance is bound to the exact source/target.

### Assurance and release scope

- Installed positive Verus inventories record 1,161 whole-crate obligations
  for the shared execution closure, 1,282 for checker, 1,325 for scalar query,
  and 1,188 for checked assembly (27 restricted obligations, zero selected
  Exec bodies). Shared dependencies overlap; these counts do not add up to
  independent proofs or completed qualification gates.
- Scalar query qualification passed 43 native tests and two targeted fault
  controls, with no whole-negative qualification claim. Full acceptance and
  hosted results remain separate from the local observations above.
- The release plan targets Linux x86_64 GNU with glibc 2.39 and Apple-silicon
  macOS (`aarch64-apple-darwin`, minimum-version metadata 11.0). Support depends
  on completed matching host/install/custody qualification; configured jobs
  do not establish qualified hosts or published binaries. No Windows or
  Intel macOS binary is planned, and Linux-only features remain limited.
- Stable publication, download/signature verification and active 2.3.x
  security support are not claimed here. The post-publication policy targets
  2.3.x; `SECURITY.md` states the current policy.
- Supplied principals, authorization, time and context are unauthenticated
  application inputs. Verus relies on specifications, translation/erasure,
  vstd/Z3, compiler, allocation and platform assumptions. SQLite, the OS,
  hardware and external receivers remain trusted; crash/parity tests do not
  establish a whole-shell or end-to-end theorem.

## 2.3.0-rc.1 - 2026-10-10

Published Linux x86-64 release candidate. It packages the available checked
application path and the ten closed finite component families. It does not
complete the original stable V2.2/V2.3 scope. Cargo/internal dependency
versions and npm root metadata are coherent; external dependency identities are
unchanged. Evaluator identities and finite runtime bindings are refreshed for
the candidate source. See [candidate scope and source
provenance](docs/RELEASE_CANDIDATES.md) for installation and assurance limits.

### Changes included in the candidate

- Migration admission now checks freshly compiled target claims on the mapped
  current state and rechecks them during history replay. Records with claims
  use format 2 and bind the exact evaluated claim programs and review; empty
  claim sets retain format 1. Refused multihop upgrades write nothing.
- Historical reports use the original audited genesis and committing inputs,
  with each version's checked schema labels. Migrations at zero commits or
  after the last commit are replayed by the existing store audit. A journal
  with different stored inputs now refuses even when it could reach the same
  state; historical reports grant no publication or delivery capability.

- Connect generated applications to the reference relay with
  `deliver DATABASE --relay CONFIG.json`. The bounded worker sends original
  delivery IDs and canonical payloads by HTTP or queue append, and the
  application's typed lifecycle acknowledges only after success. Crashes
  leave entries pending for retry; transport is at least once and receiver
  idempotency is required for one effect. Add `operational-journey`, which
  runs a real generated spend-approval application through creation,
  submissions, relay crash/restart, a live rule change, a data migration,
  and replay of all three contract segments. It checks refused changes
  leave files unchanged and compares retained delivery IDs and payloads.

- Add an operational command line to applications built with `zeno-fcis new
  --contract`: `init`, `submit`, `decide` (a dry run), `state`, `history`,
  `pending`, `deliver` and `version`, each with `--format human|json` and
  exit codes 0, 1, 2, 3 and 64. Commands and context fields are written by
  name and checked against their declared domains by the decision-examples
  grammar; a reject or a refused input writes nothing. Every command opens
  the store through the contract lineage. `deliver --to FILE` appends each
  pending delivery to a file as one JSON line, synchronized to disk before
  the store acknowledges it, and keeps one line per delivery ID; the file is
  the one implementation of the application's `Destination` trait, the
  extension point for other transports. `history` reads a submission
  journal beside the store and checks it against the store's audited original
  contract identities and inputs. `submit` holds an
  exclusive lock on the journal across reading the store's head and
  committing, and removes its line again when the commit does not happen,
  so two submissions at once can no longer leave a journal line for a
  commit that lost the race; `history` reads under a shared lock and
  refuses a journal whose commit numbers do not strictly increase.
  `submit` creates the missing journal of a store at genesis, such as one
  an interrupted `init` left, and refuses the missing journal of a store
  with commits, naming the remedies: restore it, or create it empty and
  accept that `history` refuses those commits. A
  `deliver` that fails part way through names the deliveries it already
  sent and acknowledged. Generated package and
  binary names now include the contract version, such as
  `spend-approval-v1`, so builds of two versions share no library build;
  the replay keys `--decide` derives change with the name. The forms
  without a command, including `--decide`, are unchanged.

- Add a delivery relay protocol to the SQLite shell. In the new
  `v2::relay` module, `V2SqliteShell::export_pending` lists every pending
  delivery in commit order, after replaying each owning commit, and writes
  nothing; `relay::export_line` writes one as a line of JSON
  (`zeno-fcis/relay-export/1`) with the delivery ID, channel, destination,
  payload, the payload's SHA-256 and its place in commit order. An
  acknowledgment from outside the process goes through the typed lifecycle:
  `relay::acknowledge` calls the new `V2SqliteShell::pending_by_id`,
  `Pending::relayed` and `Delivered::acknowledge`. It is bound to the
  delivery ID and the payload's SHA-256, and three new `v2::Error` variants
  name its refusals: `UnknownDelivery`, `PayloadMismatch` and
  `AlreadyAcknowledged`. A refusal changes no delivery and no commit.
  Existing delivery calls behave as before. Two standard-library scripts
  use the protocol: `tools/relay.py`, the reference relay, sends each
  delivery by HTTP POST with the delivery ID as the idempotency key, or
  appends it to a queue file, retries with bounded backoff and then
  acknowledges it; `tools/relay_receiver.py` is an idempotent test
  receiver that can fail or time out on request. Transport is at least
  once, every attempt carries the same delivery ID and payload, and a
  receiver that honours idempotency keys sees each effect once. The
  withdrawal-queue template's application gains `--payouts`,
  `--relay-export` and `--relay-acknowledge`, and the app journey check
  delivers its two payouts through the real store and the relay to the
  test receiver, exactly once each, across injected crashes after the
  export, after a send and after an acknowledgment, a receiver failure and
  a receiver timeout. The relay follows no HTTP redirect, since urllib
  would resend a redirected POST as a GET without its body; a 3xx answer is
  a final refusal and the delivery stays pending. A queue append does not
  merge a cut line with the next one, and a queue consumer skips any line
  that is not complete JSON. An acknowledgment through `Pending::relayed`
  rests on the relay's report of its call, not on the types. The relay's
  `--timeout` limits a whole HTTP call, not each socket read: a receiver
  that answers a byte at a time is cut off at the deadline and the delivery
  stays pending (the test receiver's `--hang-mode drip` checks this), and
  `--command-timeout` kills a store command that hangs. The relay reads no
  proxy settings. No dependency was added.
- Add data-migrating upgrades (G2). `zeno-fcis contract evolve <app> --to
  <contract> --migration m.json` takes a layout change, or a rule change, as
  a data migration: `m.json`, schema `zeno-fcis/migration/1`, gives every new
  state field an old field's value (carried or renamed), a default, or a
  value from a total table over an old field (a split), and drops no old
  field. It is admitted only by forward simulation, which the new
  `v2::migration` module of the SQLite shell runs and the CLI compiles from
  the shell's own source: over every state of the old contract's declared
  domain on which its state laws hold and every command and context, the new
  Authority's publication over the migrated state must give the old one's
  technical refusal or decision class and reason, the same deliveries, and
  a successor equal to the migrated old successor, the old genesis state
  must map to one the new genesis laws admit, and every new state law must
  hold on every migrated state (observation `new-state-laws`, so a state a
  behaviour change kept cannot be migrated into one the new laws forbid). A domain above 2^20 tuples, the
  review's cap, is refused as inconclusive; no solver evidence is accepted.
  The migration is kept as `v2/evolutions/N/migration.json` and bound in the
  rules entry (`kind`, `migration_sha256`); every generation simulates it
  again. `--shortcut` adds a migration from an earlier version, admitted only
  when it agrees with the composed route of consecutive migrations on every
  state checked. Without `--migration`, a `rename` evolves as the exact rename
  tier. A superseded version whose schema a migration or rename changed keeps
  `v2/schema_v{k}.zcve`, and the current source declares `STATE_STEPS`;
  a lineage without either generates byte for byte as before. The shell gains
  `v2::Step::Migration` and `v2::Step::Rename` and two upgrade kinds,
  `migration` (magic `ZFCISV2-MIGRATION`) and `rename` (magic
  `ZFCISV2-RENAME`), which move the head's state to the new layout; an
  upgrade records one hop per such step and one per run of other steps. The
  migration record binds the SHA-256 of the migration's canonical encoding,
  the simulation's counts, the observations compared and the migrated
  state's root; the row stores the encoding and the state. Audits re-run the
  simulation, once per lineage value, and re-derive the state; a lineage
  that declares another step refuses the store as
  `upgrade::Unsupported::Migration`. A store's checkpoint saved before a hop
  at the same head now opens as `Error::Checkpoint`, since the chain is
  compared before the root. The classifier's `rename`, `layout-change` and
  rule-change texts and paths now say G2's paths exist. A generated
  application's `--upgrade` report gains `migration`.
  `tools/check_contract_migrate.py` and the `data-migration-upgrade`
  acceptance scenario migrate live spend-approval stores, deliver a pending
  payment with its original ID, keep committing, rename at any state, and
  show every refusal. A refusal of a given migration file names the file
  given with `--migration` or `--shortcut`, not the path it would be kept
  at, and a migrated state without an encoding under the new framing is
  reported as such rather than as a field without a value.
- Add rule changes for live stores (G14.1). `zeno-fcis contract evolve
  <app> --to <contract>` classifies the change with the `contract diff`
  classifier and refuses any kind but `rule-change`, naming it. For a rule
  change it records the classifier's plain-language account as the owner's
  review in `v2/evolutions/N/review.txt`, keeps the replaced contract and its
  adoptions under `v2/evolutions/N/`, writes the new rules with an
  `evolutions` entry binding the replaced policy's and the review's SHA-256,
  and regenerates the whole lineage. Generation regenerates every replaced
  contract, numbers the lineage from 1, recomputes each review and refuses an
  edited one; a contract that never evolved is generated byte for byte as
  before. The SQLite shell gains a third upgrade kind, `behaviour-change`
  (magic `ZFCISV2-BEHAVIOUR`), taken whenever the lineage, bound with the new
  `v2::Lineage::bind_steps` and `v2::Step`, declares a behaviour change
  between the two versions: every state law of the new contract and every
  inductive claim the lineage declares for it must hold on the store's
  state, evaluated by the library's law evaluator through the core's genesis
  framing (`v2::behaviour`), with no program comparison. Genesis exactness,
  law 990, is not evaluated and the record lists it as such. The record binds
  the law and claim IDs that held and the review digests, the upgrade row
  stores the review texts, and an audit evaluates the laws again at the
  recorded state. A failing law or claim refuses with nothing written
  (`upgrade::Refusal::Behaviour`); a lineage that declares other reviews for
  the step refuses the store as `upgrade::Unsupported::Reviews`. After the
  upgrade every law holds on every later committed state because the
  Authority checks it at each commit, and each claim whose induction step
  holds holds from the upgrade on; facts that rest only on reachability from
  the new contract's genesis do not carry over. `v2::Lineage::audit_read_only`
  audits a store at any version without writing, and a generated
  application's `--audit` now uses it, so it no longer saves a checkpoint.
  Its `--upgrade` report gains `behaviour`. `tools/check_contract_evolve.py`
  and the `rule-change-upgrade` acceptance scenario run the study's escrow
  dispute-window change, 14 to 30 days, on a store with committed history.
  The classifier's `rule-change` admission text and its
  `g14.1-behaviour-change` path now say the path exists. `v2::Lineage::receipts`
  is replaced by `v2::Lineage::steps`, since a step need not be an adoption;
  `v2::Lineage::bind` still binds a lineage of adoptions alone.
- Fix `zeno-fcis loop`, whose resume could run checker work without
  charging it. `resume`, `candidate` and `run` first resume the session,
  which replays its checked incumbent and stored counterexamples. The
  replay's work reservation reached the ledger only after the replay
  finished, so an interruption during the replay left the session's
  allowance unchanged, and repeated interruptions repeated checker work for
  free. A `run` refused for its `--script` or `--hosted-config` after the
  replay also left it uncharged. The reservation is now written to the
  ledger before any replay work runs, and the replay can start only after
  that write succeeded; an interrupted replay stays charged. Every resume
  still reserves and pays for its own replay and never reuses an earlier
  one; when the remaining session work cannot cover it, the command exits 2
  with `resume-inconclusive` (`insufficient-replay-allowance`) and writes
  nothing. The ledger format is unchanged, and an uninterrupted session
  writes the same ledger and report as before. This concerns work
  accounting only: the loop still installs no memory caps and does not
  cancel process trees.
- Fix store upgrade admission and audit. A `program-successor` upgrade was
  admitted when the two contracts' policies differed only in the decision
  program and Step limit, with nothing else required: a successor with a
  Step limit of zero, or with a program that decides differently on some
  input, was admitted at any state, and the audit took the receipt digests
  from the store's own record. Now `v2::upgrade::Successor::establish`
  constructs a successor only when the shell itself establishes all five
  premises from the two bound catalogs: the policy comparison; law 991
  declared as a decision-conformance law on every decision and required, in
  both; both Step limits covering every program and law node; no law
  observing Step usage; and the two decision programs equal on every input
  tuple. The last is the new pure `v2::equivalence::compare`, the predicate
  of `zeno-fcis transform check` at the full Step budget: every tuple of the
  ordered product of the declared input domains runs through the library
  evaluator, with checked domain sizing and an odometer instead of a list of
  tuples, up to a cap the lineage carries, 100,000,000 tuples by default or
  another value through `Lineage::bind_with_cap`. A CLI test compiles the
  module and checks that it gives the same verdict as the transform checker
  on its known answers, the benchmark cases, planted defects and the
  withdrawal-queue adoption, which it compares on 1,296,000 input tuples.
  When a premise is missing the upgrade takes the genesis route, and a
  refusal, which writes nothing, now names the missing premise:
  `upgrade::Refusal::Genesis` carries `missing` and `refusal`. The audit
  establishes all five premises again from the auditing lineage and requires
  the recorded receipt digests to be that lineage's, value for value. An
  open that fails either check ends with the new `Error::Succession`, which
  carries `upgrade::Unsupported::Receipts` or the missing premise and says
  the store may be intact, instead of `Error::History`. The
  digests are provenance: the shell replays no receipt. The record's
  admission is now the premises byte `0x1f`, the number of tuples compared
  and the digests, and `UpgradeReceipt::premises` returns that evidence;
  2.1 was never released, so there is no compatibility path. The
  application's upgrade report lists the five premises and
  `programs_equal_on_input_tuples`. Every process that upgrades a store, or
  fully opens one holding a program-successor record, compares the two
  programs once: a bound `Lineage` keeps each pair's outcome in memory
  (`Lineage::comparisons` counts its enumerations), and programs with
  identical instructions and roots are equal without enumeration. No
  comparison runs while a write transaction is open: the needed pairs are
  established from plain reads first, the transaction only looks them up,
  and a pair that another connection's change made necessary in between is
  established before a retry, bounded by the number of versions, beyond
  which `Error::Unsettled` is returned with nothing written. Generated
  application manifests optimise `zeno-fcis-synthesis` in dev builds, with
  overflow checks and debug assertions still on. For the withdrawal queue
  one comparison takes about 3 seconds in a release build and about 4 in a
  debug build.
- Add `zeno-fcis contract diff OLD NEW [--format human|json]` (G8). It
  generates both contracts as `generate contract` does and decides exactly
  one kind of change, the first that holds in a fixed order: `identical`
  (byte-identical canonical policies), `program-successor` (only the decision
  program and its Step limit differ, the comparison the SQLite shell makes
  for an F6.1 upgrade), `rename` (only project, type, field or variant names
  differ), `layout-change` (the state layout differs, every other type and
  channel does not), `rule-change` (the schema and channels are the same; the
  laws, cases, reasons or genesis state are not) and `unrelated`. Its
  plain-language summary names every changed type, field, variant, channel,
  reason, law, case, genesis value, program and limit, lists differences
  outside the contract as notes, and states the admission path the kind
  needs and whether it exists today: only the F6.1 upgrade admits a store at
  any state; a rule change names both G2's forward simulation and G14.1's
  behaviour-change upgrade. It decides only the structural kind and runs no
  decision, so it never shows that a change preserves decisions. The JSON document has the versioned schema
  `zeno-fcis/contract-diff/1` and is the same for the same contracts wherever
  they are. `contract adopt` now classifies the change from the superseded
  version to the new one and refuses, before any write, every kind but a
  program successor, naming the kind. The CLI's unit tests compile the
  shell's upgrade and equivalence modules from their own source and check, on
  every planted pair of `tests/fixtures/contract-diff/pairs.json` and both
  adoptions, in both directions, that the shell's policy comparison
  (`upgrade::program_successor`, premise 1) accepts exactly the pairs the
  classifier calls identical or program successors, and that every pair the
  shell's Tier A admission admits is a program successor. The converse does not hold: Tier A also needs
  law 991, both Step premises and the two programs' equivalence, which the
  classifier does not check. The eight templates' generated contracts are
  byte-identical.
- `tools/check_compile_fail.py` checks why each misuse example of the SQLite
  shell's delivery lifecycle fails, on the pinned stable toolchain without
  `RUSTC_BOOTSTRAP`. It compiles every example from the doc comments rustdoc
  runs, after confirming they are the blocks rustdoc lists, and reads rustc's
  JSON diagnostics: each misuse must fail with exactly one error carrying the
  code its fence and prose state, and its paired example must compile. Planted
  controls in `tools/test_check_compile_fail.py` show that a misuse failing for
  another reason, failing with an extra error, or compiling is refused. The
  ATDD SQLite scenario and the strict SQLite history workflow run both; the
  `RUSTC_BOOTSTRAP` instruction in `docs/V2_SQLITE_STAGE.md` is replaced.
- The SQLite shell's delivery is now a typed lifecycle of consuming tokens,
  `Pending` → `Delivered` → acknowledged. `V2SqliteShell::next_pending`
  issues the oldest pending entry as a `v2::Pending` token, `Pending::deliver`
  hands it to the library memory destination and returns a `v2::Delivered`
  token, and `Delivered::acknowledge` marks the entry acknowledged. Only the
  store makes a token, and each token holds the exclusive borrow of the
  handle that issued it. Acknowledging an undelivered entry, acknowledging
  twice, reusing a consumed token, making a token outside the crate, taking a
  second token from a handle while one is live, and keeping a token past its
  handle therefore do not compile; rustdoc `compile_fail` examples on
  `Pending` and `Delivered` show each, beside a compiling example written the
  same way apart from the misuse. The run-time checks are those of the calls
  they replace: the store is audited and the owning commit replayed before a
  token is issued and again before an acknowledgment, which compares the hash
  the destination reported with the stored one. Two handles on one file still
  issue their own tokens. The record that was `v2::Pending` is now
  `v2::Delivery`, plain data that grants nothing. `acknowledge(delivery_id,
  observed)`, `deliver_next_memory` and `deliver_next_memory_unacknowledged`
  are removed, with no shim; deliver every pending entry with
  `while let Some(pending) = shell.next_pending()? { pending.deliver(&mut destination)?.acknowledge()?; }`.
  The eight templates, the contract application's session and `--deliver`,
  and the oracle's current journey copies (`normal.rs`) use the tokens; its
  frozen `original/` snapshots, which nothing in the repository builds, keep
  their old text. Delivery IDs, commit order, acknowledged state and every
  stored row are unchanged.
  The stores `--deliver` writes, before and after an upgrade, and the
  prepared-counter journey's store are byte-identical. The other journeys no
  longer repeat a saved acknowledgment after reopening their store, since a
  token cannot outlive its handle, so their stores differ only in the SQLite
  header's two change counters; replaying that one statement reproduces the
  old bytes.
  `docs/V2_SQLITE_STAGE.md` states what the types enforce, what stays a
  run-time check, and how G9's relay will use the API.
- Add `zeno-fcis contract check-symbolic` and `transform check --symbolic`
  for domains too large to enumerate (`docs/SYMBOLIC_CHECKS.md`). They run
  the pinned CVC5 and Z3 through the formal-tools adapter, one query per
  committing case and state law, or per case of the original program.
  `check-symbolic` takes an optional strengthening file
  (`zeno-fcis/strengthening/1`), assumed on every pre-state and checked on
  every successor and on genesis, and writes a `zeno-fcis/symbolic-check/1`
  report. A counterexample counts only after it replays through the library
  evaluators and the bound Authority (Checked, exit 1). A solver-only
  "holds" is attested by CVC5, corroborated by Z3, not proved: CVC5's proof is
  not checked, and the command exits 2. `unknown`, timeouts, unsupported
  constructs, solver disagreements without a replayed model, and planted
  controls that are not refuted are inconclusive (exit 2). Where the domain
  fits the enumeration cap, `check-symbolic` also enumerates it, and
  enumeration decides (Proved, exit 0); `transform check --symbolic` refuses
  such a domain. On the app study's escrow (more than 2^128 tuples), funds
  conservation with the strengthening "a Created escrow has paid nothing out"
  holds on all 9 committing cases, attested by CVC5 and corroborated by Z3;
  without the strengthening it is refuted on the Fund case with a replayed
  counterexample. The symbolic transform receipt
  (`zeno-fcis/transform-symbolic-receipt/1`) is refused by `transform
  replay`, `contract adopt`, `contract refresh-receipts` and generation.
  `transform check` without `--symbolic` is unchanged; `describe transform`
  now declares its optional tool execution and files.
- `contract review` no longer lists a declared range in full unless the
  domain fits its tuple cap: the domain's values come from a bounded API that
  checks the size before allocating. A domain with an empty position beside a
  wide range is now an empty input set without listing the wide range. This
  is meant to preserve behaviour: review packets are byte-identical to the
  previous build's on the 8 templates and the 3 contract fixtures. The bug it
  removes made `contract check-symbolic` request 32.8 GB for the escrow's time
  range before this release; a regression test now runs that check under a
  1 GiB address-space limit.
- `zeno-fcis-formal-tools` adds `SmtSession`, `ScriptAnswer` and `ScriptRun`:
  a CVC5 or Z3 admitted once with the same hash, version and private-copy
  checks as `execute_tool`, running caller-built SMT-LIB scripts through the
  same two-run protocol. It classifies answers without replaying them.
- `zeno-fcis new` now binds every Cargo application it writes, from
  `--contract` and from the `durable-counter`, `prepared-counter` and example
  templates, to a ZenoFCIS source tree. Before, a generated application
  resolved its exact version pins to the crates published under the same
  versions, which are a different release, and failed to build; only
  `tools/check_generated_application.py` knew the binding. `new` appends a
  `[patch.crates-io]` section with a path entry for every ZenoFCIS package
  the application needs, directly or through other ZenoFCIS packages, copies
  the tree's `Cargo.lock`, and copies its `rust-toolchain.toml`. The tree is
  the one the new `--source TREE` option names, else the tree the CLI was
  built from while it still exists; it must be a Cargo workspace whose
  members provide every needed package at the CLI's version. Without a tree
  `new` exits 2 and names `--source`; with a tree that cannot bind the
  application it exits 1; either way it writes no file. A CLI built with
  `ZENO_FCIS_BUILD_TREE` set records that path instead, or none when it is
  empty. `tools/rc_package.py build` builds the release binaries with it
  empty, so they hold no build directory; with an installed binary, pass
  `--source <extracted source tree>`. The generated README lists
  `cargo test --offline` and `cargo run --offline -- NEW_DATABASE_PATH`.
  `tools/check_generated_application.py`, `tools/check_contract_upgrade.py`
  and `site/build.py` now check the binding `new` wrote instead of writing
  one; the site then leaves it out, since its own workspace resolves the
  applications' pins. The template READMEs give the same steps.
- Fix contracts the generator accepted but the library refused. Each
  channel's idempotency domain now covers every `idempotency_ordinal` the
  rules use on it, where it was fixed at 0, so a nonzero ordinal no longer
  fails the catalog binding. The Effect limit is now the most deliveries any
  case makes, at least 1, where it was fixed at 1, so a case with two
  deliveries no longer has every decision refused at run time. Generation
  refuses a case whose deliveries are not in increasing ordinal order, and a
  contract with a committed-failure case but no `CommittedFailureEffects`
  law, naming the case: framework law 908 would refuse every committed
  failure. It also refuses framework law ID 0, which the library refuses.
  When the library's catalog still refuses a contract, the error
  names the case delivery, law or channel without which the library admits
  it, beside the library's own error, found by binding the contract again
  without each; the library's error types are unchanged. The eight
  templates' generated contracts are byte-identical. The app study's
  original escrow, whose split pays out in two deliveries with idempotency
  ordinals 0 and 1, is a CLI test fixture and builds and runs its 23
  examples.
- Add `zeno-fcis contract export-program [DIR] --out FILE`: the contract's
  current decision program, in the canonical encoding `optimize`,
  `transform` and `loop` read, written to a new file. After an adoption it
  is the adopted candidate. The output is a function of the contract's files.
  `v2/policy.zcve` is a whole policy, which those commands refuse, so the
  optimization journey needed a script that parsed generated Rust.
- An application built from a contract can now keep deciding on an existing
  store: `--decide DATABASE_PATH` on a store at this build's version
  continues the session from the store's state, with a replay key of its own
  for each commit; without a file it starts at genesis as before. A store at
  another version is refused and left as it was. `--decide` is an aid for
  acceptance tests and maintenance, not an operational interface, which is
  planned for 2.2.
- Add `tools/check_app_journey.py` and the ATDD scenario `app-journey`, with
  the app study's escrow and spend-approval contracts as CLI test fixtures.
  In new directories outside the repository, and with the command lines
  alone:
  - `zeno-fcis new` builds the escrow, whose split pays out in two
    deliveries with idempotency ordinals 0 and 1, and the commands its
    README lists, run exactly as written, build it, check its 23 examples
    and run its session;
  - `contract export-program`, `optimize`, `transform replay` and
    `contract adopt` make the spend-approval contract's version 2;
  - a version 1 store with four commits and a pending payment upgrades as a
    program successor at commit 4 and delivers the payment under its
    original identifier, after which the version 1 build refuses the store;
  - a version 1 store at commit 2 upgrades and keeps committing under
    version 2 with `--decide`, and its audit replays both segments;
  - a CLI built as the release build builds it holds no path of the
    checkout and refuses `new` without `--source`; the same build without
    the variable, the control, holds it.
- Add `docs/CONTRACT_RULES.md`, the reference for `v2/policy.json`: every
  key, leaf bindings, expressions with `choose` and `div_floor`, the law
  kinds and the scopes five of them require, framework laws 908, 909, 990
  and 991, `idempotency_ordinal`, roots, full post-states and reasons. A test
  checks its tables against the keys, leaves, classes, operators, functions
  and law kinds the generator reads. The CLI reference recommends release
  builds for review, transform and optimize, which the app study measured
  4.7 to 7.5 times faster on reviews; documents that `contract adopt`
  renders the whole rules file again; and `generate contract --help` now
  lists `v2/schema.zcve` among the files it writes. The generated
  application's `bundles` count is documented as the committed decisions,
  without genesis.
- `contract review` reports refusals, in packet schema
  `zeno-fcis/contract-review/2`. Each refusal names its class (law, domain,
  arithmetic, meter, input or other) and, when a law refused, the law the
  library's own law diagnostics report. For each refused input, the
  library's law evaluator runs the contract's law programs on the pre-state
  as a genesis state and decides whether it satisfies every state law: each
  law that applies at genesis and to every committing decision. A law
  refusal on a pre-state that satisfies every state law is a finding: the
  review exits 1 with status `law-refusal` and names the law, the number of
  inputs, the first of them and the case the decision program selects for
  it. Refusals on pre-states the state laws exclude are counted apart, and
  refused rows name the state law they break. The summary counts refusals
  by class and by pre-state. The review still does not decide reachability:
  a pre-state that satisfies every state law may be unreachable. The
  app-building study's planted bug in its spend-approval contract (the CFO
  check moved from tier 1 to tier 2), which the review passed with no
  finding, is now a finding: law 500 refuses 16 inputs. The unchanged
  contract, now a test fixture, and the eight templates review with no
  finding. Mutants still compare refusals as the library reports them, not
  by law.
- One decision-examples grammar. `contract-app/src/examples.rs`, which
  `new --contract` copies into every application, parses the examples in
  the application, and `contract review` compiles the same file. Both now
  accept inputs split over several `|` sections, a delivery written as its
  payload alone when the contract declares one channel, and indented
  comment lines, and both refuse every other line with the same message.
  Generated applications used to refuse all three, although the review
  accepted them. Every number is checked against
  its declared domain while parsing, the successor state's included. The
  grammar is documented in `docs/CLI_REFERENCE.md`. Every template's
  examples parse to the same examples as before.
- The SQLite v2 shell's errors display as one line saying what happened and
  what to do, instead of `V2 SQLite refinement refused: Identity` and the
  like. `Debug` keeps the variant names. Applications built from a contract
  print `store:`, that message and, in parentheses, the error's `Debug` form,
  which starts with the variant name, for example `store: upgrade refused:
  the store already runs this contract version, so there is nothing to
  upgrade (Upgrade(SameContract))`.

- Repair the V2 CI failures found on pull request 119. Every job that runs a
  repository tool with `cargo --offline` first fetches the root, verification
  and resolved-purity lockfiles through one shared action. The verus workflow
  no longer reads the step-only `runner` context in job-level `env`, which made
  GitHub reject the file, and the static workflow check now rejects any
  context GitHub does not allow at its key. Miri interprets the synthesis
  example through `miri run`, and its coverage check requires a row for every
  example. The inventory-reservation bindings are regenerated through their
  derivative test after the simplification changed the evaluator sources. The
  candidate fuzz target admits its bundle through `decode_commit_bundle`. The
  QEMU demo lock records the codec's `sha2` dependency at the root-lock
  versions, the kernel handles the non-exhaustive `MiniDecision`, and the
  soft-float guest selects sha2's portable backend.
- Narrow the packaged release check, deliberately. Published crates still
  build from their archives alone: every library, binary, example and build
  script at `sources/<crate>-<version>/`. Packaged tests are no longer
  standalone. They compile from the published archives laid out as in the
  repository, plus the repository files the manifest pins, copied from the
  commit: nine from `verification/` and, in 2.1, the benchmark artifacts under
  `docs/benchmarks/` that the CLI's checker, optimizer and loop tests include.
  Every file a test target reads outside its own package must equal
  `release/packaged-test-inputs.json` (target, path, SHA-256). Any such read by
  a non-test target fails. The whole-repository source archive runs every test.
  Two frozen, pinned references force this: the `#[cfg(test)]` `#[path]`
  include in `crates/zeno-fcis-synthesis/src/finite/execution_v2/mod.rs` and
  the `verification/verus/` includes in
  `crates/zeno-fcis-synthesis/tests/v2_evaluator_identity.rs`. Open item:
  restore standalone packaged tests when the verified sources next change, at
  the identity regeneration planned for 2.1.0.
- Skip one test under Miri, deliberately:
  `legal_leaf_above_default_payload_remains_constructible_and_encodable`
  scans 64 MiB values byte by byte and does not finish under Miri. It is skipped
  only in the values group through `.github/miri-exclusions.json`, which must
  equal the workflow's skips, name exactly one test, and name the native job
  that still runs it (`ci`, `rust`). The calls it makes still run under Miri at
  small sizes.
- Fix the SQLite v2 shell's exact-schema check, which skipped objects whose
  names matched `LIKE 'sqlite_%'`. In `LIKE`, `_` matches any character and
  ASCII case is ignored, so a user trigger named, for example, `sqlitex`
  passed the check. Such a trigger could mark every new delivery
  acknowledged while audits still passed. `open`, `audit`, live operations
  and initialization now compare every `sqlite_master` object with no name
  filter. A regression test plants triggers named `sqlitex`, `SQLiteX` and
  `sqlite1`. An independent review of V2.1 found the defect.
- Improve `zeno-fcis optimize` (F4.1, from the 2026-10-05 e-graph literature
  review). Every e-class now keeps an exact table over the inputs it depends
  on, its minimal support, whenever that support's domains have at most 2^16
  tuples, so classes of large domains merge by exact equality (poison
  included) instead of only within domains of at most 64 tuples; classes
  beyond the cap or the per-search table budget keep the conservative interval
  guard. Completion buckets candidates by sample values (every tuple up to
  1,024 tuples) and confirms each by its table before adding it. A new
  `cut-rewrite` phase rewrites Boolean classes over cuts of up to three leaves
  with a built-in table of minimum circuits, with and without `Eq`, that a
  test regenerates and checks entry by entry. Strategies gain an optional
  `profile` (`functional-bool-v1` or `checked-i64-v1`): no instruction outside
  it is proposed or extracted, and every candidate passes its gate; `optimize`
  gains `--profile`. Strategies also gain `limits.max_work`, a deterministic
  work budget in millions of steps that stands in for time. Without
  `--strategy`, `optimize` now runs a fixed portfolio
  (`zeno-fcis/optimize-portfolio/1`) of three strategies, each ending with
  merging and cut rewriting under its own size and work budgets, with one
  incumbent across them; the report tags phases and candidates with their run
  and adds per-run statistics. `--with-candidate FILE` (up to 8) supplies
  programs to fuse into the search: each is checked against the original
  first, and only an accepted one is added, unpinned, with its roots merged
  with the original's when the original can never fail or when their exact
  tables agree. The loop's strategy grammar admits `profile` and `max_work`,
  its engine phase table lists `cut-rewrite`, and the engine seam now passes
  the request's profile and the session's checked replacement, so the
  engine's candidates stay within the profile (a strategy naming another
  profile is `strategy-unavailable`) and must beat the replacement.
  Measured, every result accepted by the checker with a replaying receipt:
  withdrawal-queue controller 46 to 35 instructions, current decision graph
  100 to 88, kernel unchanged at 7; Boolean seeds 59 to 58 (B07 6 to 5),
  integer seeds 47 to 45 (I04 7 to 5); the published 100-case corpus, added
  under `docs/benchmarks/published-corpus/` as calibration data with its
  generator and provenance, 514 to 508. `docs/benchmarks/measure_optimizer.py`
  reproduces the figures. Two e-graph changes cut search time without
  changing any result: rebuild repairs each dirty class once per pass, and
  unions keep class lists sorted without re-sorting. These are bounded,
  checked results, not minimality claims; `Cargo.lock` and the verified core
  are unchanged.
- Add `zeno-fcis optimize --program P [--strategy FILE] [--candidate-out OUT]
  [--receipt OUT] [--max-input-tuples N]`: an in-house e-graph optimizer
  (union-find, hash-consing, congruence rebuild; no new dependency) that
  proposes smaller equivalent finite scalar programs, and the transform checker
  that judges every one of them in-process over the full declared domain. The
  optimizer is an untrusted proposer: a candidate is reported as accepted only
  with the checker's receipt, which `transform replay` reproduces. Classes
  carry exact signatures with trap poison for domains of at most 64 tuples
  and conservative interval bounds otherwise; classes merge only when their
  signatures and trap behavior agree, every `Add` or `Sub` that may overflow
  is kept, and arithmetic is rewritten only by constant folding that never
  folds a possible trap. Strategies are small versioned JSON documents in a
  closed grammar (phases `boolean`, `semantic-merge`, `select`, `fold`,
  `share`; bounded rounds, node, class and rewrite limits; extractor `tree` or
  `dag-greedy`); unknown keys are refused and no user-supplied code runs. The
  fixed default strategy, version 1, reaches the recorded 7-node
  withdrawal-queue Boolean kernel from 16 nodes, a 46-node retained
  controller from 69 (the recorded hand candidate has 60) and a 100-node
  current decision graph from 106 over all 1,296,000 tuples, and on the
  sixteen Boolean benchmark seeds matches or beats every recorded candidate
  while leaving minimal originals unchanged. The report states the termination
  bounds: phases and rounds run, e-node and class counts, and any limit hit.
  Exit codes follow `transform`: improved 0, no checked improvement or a
  domain above the cap 2, refusals 1, I/O failure 3. Nothing is adopted into
  an application; the result is a bounded search, not a minimality claim.
  Pure code in the CLI crate; `Cargo.lock` and the verified core are unchanged.
- Add `zeno-fcis loop open|candidate|run|resume|encode`: the bounded adaptive
  optimization loop of `docs/neurosymbolic-loop`. A frozen canonical request
  binds the original, its domain and ABI, the profile (`functional-bool-v1`
  or `checked-i64-v1`), the cost objective, the limits, the disabled provider
  policy and the checker identity. Proposers (a deterministic local rewriter,
  a scripted fake provider, agent-supplied candidates through the MCP tools
  `transform_request`, `transform_candidate` and `transform_replay`, and a
  hosted adapter that is disabled with a zero allowance) only produce data;
  every candidate is judged by `transform check` on the whole domain, and only
  a complete equivalence that lowers (nodes, bytes) within the original's
  bounds replaces the incumbent. Attempts, model calls and checks are reserved
  in a hash-chained ledger before work and never refunded; resume re-admits
  the request, verifies the ledger against its head and replays the incumbent,
  returning no trusted incumbent on any failure. Strategy proposals in the
  optimizer's grammar are admitted as data and run by the checked e-graph
  optimizer. Its bytes re-enter the loop's admission and check, and its own
  verdict is only provenance. The loop core is pure code in the CLI crate;
  `Cargo.lock` and the verified core are unchanged. No convergence,
  optimality or neural benefit is claimed.
  `docs/benchmarks/run_neural_loop_protocol.py` runs the available arms of the
  preregistered protocol, including the two e-graph arms, and reports every
  result.
- Add `zeno-fcis contract review <app-dir> [--out PACKET.json] [--max-tuples N]`,
  an advisory review of an application's contract. It binds the generated
  contract to the library Authority as the application does and writes a
  canonical packet, schema `zeno-fcis/contract-review/1`, byte-identical on
  repeat: every input of a domain of at most `--max-tuples` tuples (default
  2^20), or a documented boundary set of a larger one, each with the
  library's class, reason, successor digest and outbox digest or refusal;
  the agreement of those decisions with `tests/decision-examples.txt`; and
  a fixed, versioned catalog of rule mutants (comparison flips, constants
  moved by one, dropped guard conjuncts, swapped adjacent cases, changed
  reasons, dropped deliveries), each regenerated and bound through the
  library, then distinguished by a witness written as a proposed decision
  example, refused by the generator or the library, equivalent over a fully
  enumerated domain, or not distinguished within the boundary set. The
  review grants no authority and changes no application file; a decision
  that contradicts an owner example exits 1. The review is pure code in the
  CLI crate; `Cargo.lock` and the verified core are unchanged.
- Add `zeno-fcis contract adopt DIR --candidate C --receipt R --usage
  preserved|new-version`: a checked candidate decision program becomes the
  application's next contract version. The rules file records the adoption
  (candidate and receipt SHA-256, claimed usage, and the SHA-256 of the
  superseded version's policy) in an `adoptions` list, the candidate and
  receipt are kept under `v2/adoptions/N/`, and the generator replays every
  receipt, in order, against the program it re-derives from the
  declarations, rules and earlier adoptions before it emits the last
  candidate as the descriptor's program. `preserved` is accepted only when
  the receipt reports equal Step usage on every input. Superseded versions
  are emitted beside the current one (`src/v2_contract_vN.rs`,
  `v2/policy_vN.zcve`) and kept exactly: generation refuses any later edit
  that would change one, an adoption that leaves the program unchanged, and
  a lineage that would repeat a version. Every generated contract states
  `VERSION` and offers `with_lineage`, the checked catalogs of all its
  versions; a contract with adoptions also states `ADOPTION_RECEIPTS` and
  passes them with the catalogs. The eight templates, which have no
  adoptions, are byte-identical. The withdrawal-queue 106-to-100 node
  candidate is adopted as version 2 in a committed fixture. A refusal writes
  nothing, and running an interrupted adoption again finishes it.
- Add `zeno-fcis contract refresh-receipts DIR`: after a change of the
  transform checker's semantics version, every adoption is checked again
  under its receipt's limits and each receipt rebound to the current
  checker. It refuses, writing nothing, when anything but the checker
  identity would change, and every new receipt must replay.
- Add checked contract upgrades to the SQLite v2 shell. Schema v10 adds a
  `v2_upgrades` table of chained records. `v2::Lineage::bind(catalogs,
  receipts)` binds an application's lineage, and `Lineage::open` returns
  typed handles: a v9 store, which only `migrate`s; a current v10 store; or a
  superseded one, which can be audited, read, or upgraded with
  `Superseded::upgrade`, which consumes it and returns the current handle.
  After a full audit the pure `v2::upgrade::decide` requires equal canonical
  state schema bytes and differing identities, and admits the state in one
  of two record kinds. A `program-successor` is admitted at any state only
  when the shell establishes all five premises of the plan's program
  succession, under which the two versions reach the same states (see the
  entry on upgrade admission above). A
  `genesis-admission` covers other contracts and needs the new contract's
  genesis evaluation to admit the current state, which law 990 confines to
  the declared genesis state. Each segment replays under the Authority that
  published it; `open` keeps working for stores that never upgraded. Pending
  deliveries keep their certificate-bound IDs and order across an upgrade.
  A v9 store is refused until the explicit migration, which adds the table
  after a complete audit; every other mismatch refuses and writes nothing,
  and no open creates a missing file. `Snapshot::upgrades` counts the
  records. Applications built from a contract gain `--audit` at any version,
  `--upgrade`, `--deliver`, `--migrate` and `--decide`. The `zeno-fcis`
  binary does not open stores.
- Add `zeno-fcis transform check --original P --candidate C [--receipt OUT]`
  and `zeno-fcis transform replay --receipt R --original P --candidate C`.
  Both programs must pass the library importer's full admission and have the
  same input and output ABI. Each tuple of the declared input domain then
  runs through the library's verified metered evaluator at a full Step
  budget that no admitted program can exhaust. `check` reports one of three
  outcomes:
  - an equivalence, only when every tuple gives identical outputs or
    identical failures and the declared Step limit never binds. It writes a
    canonical receipt binding both programs, the domain, the limits, the
    counts, the Step usage and the checker identity: the checker's semantics
    version, `zeno-fcis/transform-check/1`, which committed known answers
    pin, and the library's evaluator digest. A new crate version or a
    refactor of the checker changes no receipt. Step usage is always
    reported, never compared;
  - the first differing tuple as a counterexample, with no receipt;
  - inconclusive, when the domain exceeds the cap (default 10^8 tuples) or
    the Step limit binds.

  `replay` re-runs the check and accepts only a byte-identical receipt. A
  receipt proves equivalence only over the declared domain, under eager
  semantics. It grants no application or publication authority. The checker
  is pure code in the CLI crate; `Cargo.lock` and the verified core are
  unchanged.
- Add `zeno-fcis generate contract <dir> [--check]`. An application's
  `project.zeno` and reviewed `v2/policy.json` generate `v2/schema.zcve`,
  `src/v2_contract.rs` and `v2/policy.zcve`. Generation is pure functions in
  the CLI crate, which already depends on everything it needs, so
  `Cargo.lock`, part of the approved evaluator source closure, is unchanged;
  the command itself only reads and writes files. The policy bytes come from
  `v2_authority::policy_bytes`, and the library's catalog binding, including
  its exact canonical-schema check, must accept them before anything is
  written. All eight templates regenerate byte for byte. This replaces
  `tools/check_template_contracts_v2.py`, its test, and the ignored
  `emit_library_policy_artifacts` test; a non-ignored test recomputes every
  template's policy bytes from its compiled source. Every generated contract
  states its genesis state as `GENESIS`. An invalid contract writes nothing;
  for the rules the generator checks itself, the error names the file and
  entry at fault.
- Add `zeno-fcis new DIR --contract CONTRACT`: an application built from
  `project.zeno`, `v2/policy.json` and optional decision examples alone, with
  source shared by every such application and no decision or law code; its
  tests check each example against the library Authority and run the
  examples as one SQLite session from genesis. `examples/dual-approval` is
  the first such contract.
- Share the V2 genesis and transition outcome/publication types while retaining
  the invoked kind through evaluation, publication and replay contracts.
  The SQLite adapter refuses genuine publications used for the wrong invocation
  with `Error::InvocationKind`, before a refresh or checkpoint write; foreign
  identity precedence and correct-kind bundle ordering are retained. Separate
  `Genesis*` wrappers are retired. Final combined qualification remains pending.
- Bound V2 core completion to one mandatory library-owned Authority → Publication
  → SQLite v2 route for the existing eight templates, preserving their legal
  inputs, successful behavior, laws and refusal-accounting protections. Application
  decision/law callbacks and caller-built publication capabilities cannot
  substitute for that route. Final combined qualification remains pending.
- Approve the staged core simplification: a generated evaluator digest checked
  against the approved sources by required gates;
  removal of History and pair export/import with identity/replay protection
  retained on the surviving shell; one scalar/record decoder and driver;
  generic account declarations; one value model; one tagged artifact shape.
  These are staged changes to implement and qualify, not a completed release.
- Record intentional API/identity changes, malformed-account refusal classes,
  regenerated Step limits and the account-lockout assurance delta separately.
  Generic graph execution and boundary replay do not establish
  the former all-timestamps rule-correspondence theorem. Preserve certificate-bound
  delivery identity, including repeated state and equal-payload transactions.
- Move the 12-type compound executor and full-width U128 zUSD to V2.1 as a new
  supported profile. Keep wide successful cases and their full domains; baseline
  local recovery is refs/simplify/baseline at tree
  94bac799b44859b158e50377313b7e0ef6c1bc51 (not yet published remotely).
  Historical parser/schema/private-oracle
  evidence is not end-to-end authoritative execution qualification.
- Use explicit ADR0004 triage: close only entries required by the route and
  withdraw the remainder with reasons. Implemented protections remain intact.
  Move QEMU, portable sources/mirrors, archive/privacy scans, private-oracle
  qualification and package/version polish to release engineering. Applicable
  release gates still apply before shipping. Verus/Z3 results retain their
  stated trusted base and do not become Lean KernelChecked evidence.
- Implement the staged simplification S1-S5 on one source tree: a generated
  evaluator digest; History and the pair export/import API removed, with
  prepared-counter on `V2SqliteShell`; one scalar/record decoder and driver;
  account rules declared on the generic path; one value model; one tagged
  outcome shape that retains the invoked kind; admission performed once and
  carried by the `BoundCore` type invariant; shared helpers in `util.rs`.
  - The whole-core Verus harness (`verification/verus/authority_v2.rs`, pinned
    flags) reports 835 verified, 0 errors. Its 468 Exec functions each have
    zero `requires` and at least one `ensures`; there is no `admit`, `assume`
    or `external_body`. The baseline reported 1338 verified and 625 Exec
    functions; the figures are not additive across units, and the decrease
    comes from removed code, not from dropped checks. Native tests: 134
    passed. Strict Clippy, no-std and no-default-features builds pass.
  - These are implementation checkpoints. Full mutation-control runs of the
    16 proof gates on the final source, the pre-commit ATDD run, independent
    review and exact-head CI remain open; see the plan's
    "Intake and current qualification".
- Record the mutation controls retired or replaced by the simplification in
  `verification/verus/simplification-retired-controls.json`: seven retired
  (each names the removed fault class, for example the four `law_delivery_*`
  copies that no longer exist without `law_bridge`) and three replaced or
  added (`reject_replay_comparison`, `wrong_unsigned_value`, and the Root
  selector/effect-lane controls moved from the composition gate to the laws
  gate). Anchor matching in `tools/check_finite_execution.py` and
  `tools/check_catalog_v2.py` compares tokens, so whitespace may differ, and
  still requires exactly one match; anchors were re-pointed to the simplified
  sources. Retired controls remain restorable from `refs/simplify/baseline`.
- Format the workspace with `cargo fmt --all`. Formatting pushed `seal`
  (`execution_v2/authority/outcome.rs`) and `prepare`
  (`execution_v2/authority/publication.rs`) over the solver's resource limit;
  they gained two and four proof assertions respectively. No `rlimit` was
  raised: the core's only two resource-limit attributes
  (`decision.rs` 30, `authority/spec.rs` 20) are unchanged from the baseline.
- The purity checker's compiler-tool context (which decides whether a
  `#[rustfmt::...]` attribute resolves to the compiler tool) no longer refuses
  because an enclosing manifest has a `[[bin]]` table: a binary target adds no
  dependency or rename. Every other unread manifest form, including
  `[dependencies]`, `[lib]`, `[patch]` and `[replace]`, still refuses.
  Test: `compiler_tool_context_accepts_a_binary_target_but_not_a_rustfmt_dependency`.
- Run the umbrella crate's API custody fixtures. The files in
  `crates/zeno-fcis/tests/ui` were never compiled by any test, tool or
  workflow. `tools/check_api_refusals.py` now builds `zeno-fcis` with all
  features and compiles each fixture: the two positive routes must compile, and
  each of the 30 refusals must fail with its expected first error code (retired
  names, private fields, missing `Clone`, non-exhaustive `Resource`, rejected
  callback, raw value, raw pre-state and supplied identity). Two fixtures were
  added for paths through `zeno_fcis::legacy`: the re-exported receipt crate
  still hides the candidate sealer (E0603), and the legacy core has no budget.
  The check runs in the `production-authority` acceptance scenario.
- Delete `crates/zeno-fcis-shell-sqlite/src/tests/{destination,transaction}_tests.rs`.
  The crate no longer included them, and they are byte-identical to the copies
  the private kernel-law oracle compiles and runs, so no assertion is lost.
- Retire the native zUSD mount from packaging. The `mount-zenodex-zusd`
  binary target is removed from `release/package-set.toml` and its source
  from `zeno-fcis-adapter-zenodex`; `.github/workflows/mounted-zenodex.yml`
  is deleted. The adapter crate states that native zUSD authoring is retired
  and that a checked full-width zUSD profile is planned for V2.1. The
  original pinned assertions remain executable in the private kernel-law
  oracle.
- `test-data/v1-compatibility/baseline.json` is now a V2 migration pin. It pins
  the V1 consumer after its documented V2 migration and the V2 foundational
  protocol sources with their embedded wire tests. The migration changes:
  - the prelude import, which moves to `legacy`;
  - `Value::Bool` becomes `Value::boolean`;
  - caller-side budgets become `zero_limits()` (the library owns the meter);
  - `TransitionDecision` becomes `PublicationOutcome`.

  The table in `docs/V2_PROGRAM_API_MIGRATION.md` lists them. V2 intentionally
  changes the V1.0 foundational sources (ADR 0004); the V1.0 pins remain in git
  history at `02694c2`. The acceptance scenario compiles and runs the migrated
  consumer against the locked graph. This is not universal downstream source
  compatibility.
- Re-synchronize the kernel-laws oracle's template copies (`normal.rs`,
  `v2_contract.rs` for six templates) with the simplified templates by
  three-way merge, keeping the oracle's intentional 9xx law ids (for example
  909 where the template binds 509). The oracle policy files are regenerated
  by the ignored test `policy_artifacts::emit_oracle_policy_artifacts` in
  `verification/kernel-laws/src/oracle/templates/mod.rs`.
- Regenerate the six finite template synthesis manifests against the
  simplified synthesizer. Relative to the tree before regeneration only the
  `certificate` field changed; programs, vectors and emitted source are
  byte-identical, and the Rust, Python and JavaScript replays passed.
- ATDD: test filters that named retired native tests now run the retained
  assertions in the kernel-laws oracle through a `historical_oracle` helper in
  `tools/atdd.py`; two broken documentation links are fixed; the
  `execution_v2/continuation/tests.rs` imports no longer depend on one
  harness's module path.

- Invocation admission now validates the pre-state against the authority's
  own schema and validation limits before issuing a witness that permits
  program execution. Command/context and later artifact checks remain.
- The browser API is now version 2: bounded scalar requests and replies,
  private Wasm memory, and a 64-request session limit with reset. The raw
  pointer and allocate/free interface is removed; modules and loader must be
  deployed together. Compiled-module tests check exports, boundary handling,
  capacity, and reset. Existing application decisions and canonical formats
  are unchanged. The site states each law's actual decision scope.

- Every example application template declares each law's scope in
  `project.zeno`, exactly as its `profile.rs` binds the law: `on commit,
  genesis` for the state invariant; `on accept`, `on failure`, or `on
  commit` for the action laws; and `on reject` for the counters' rejection
  law. The framework laws without a formula stay in `profile.rs`:
  `reject_publishes_nothing` (509) in the six templates other than the
  counters, and `no_committed_failures` (508) in inventory-reservation and
  withdrawal-queue. In agent-treasury-guard, law 508 has a formula and
  declares `on failure`.
  - Each `authority()` runs `LawManifest::check_declared_scopes` on its
    manifest and returns the mismatches before it builds the authority.
  - Each template has a test that the shipped manifest passes the check,
    and that a manifest with one law's scope, or its genesis applicability,
    changed is reported as `Scope` or `Genesis`. The `check_step_assumptions`
    tests stay.
  - Every template's semantic program hash changed, and so did its source
    identity. The decisions, the decision examples, the demonstrations'
    summaries, and the site's replay did not.

- `LawManifest::check_declared_scopes(&ProjectSpec)` checks that a law
  manifest enforces each law exactly on the decisions `project.zeno` declares
  for it, and at genesis exactly when the declaration says `, genesis`.
  - It reports every `ScopeMismatch`: a declared law the manifest does not
    define, a different scope, or a different genesis applicability. A law
    without a declared scope is not compared.
  - An application that runs it before building its authority can rely on
    elaboration's check of an inductive claim's groups for a claim whose
    laws all declare their scopes (assumption (c) in
    docs/INDUCTIVE_CLAIMS.md).
  - zeno-fcis-laws now depends on zeno-fcis-spec, which depends only on
    zeno-fcis-codec. The root, site, and external-consumer lockfiles each gain
    that one edge, and the laws crate still builds for wasm32 without `std`.

- Declare the decisions a law is enforced on in `project.zeno`:
  `law ID name on any|accept|reject|failure|commit[, genesis] = FORMULA;`.
  - `LawDecl::applicability` returns the declared `LawScope` and genesis
    flag, which mirror the law manifest's `DecisionScope` and
    `GenesisApplicability`.
  - A declared scope is part of the canonical project. A law without one keeps
    its bytes; the pinned semantic hash of a project without scopes is
    unchanged, and so is every shipped project's `check` output.
  - Elaboration refuses an inductive claim that assumes a law on decisions its
    declared scope does not cover. `LawManifest::check_step_assumptions` stays
    required: a declared scope states what the manifest should enforce, not
    that it does.

- The demo site stays at its top after the demonstration decided on load: a
  timeline entry scrolls into view only when the viewer caused it, by a
  button or a demonstration they started. `site/tests/deploy_check.py`
  loads the served page in a viewport-sized frame and requires a scroll
  position of 0 and the banner inside the viewport once the load-time
  demonstration is decided. It also drops a stray second definition of
  `check_harness`, left behind on 2026-09-25, which had shadowed the real
  one and made the harness assertions no-ops while the page checks stayed
  live; the assertions run again, and a control shows them catching a
  changed demonstration.
- `site/build.py` runs `cargo +1.97.1 fetch --locked` in the workspace
  before its offline cargo commands, as `tools/check_generated_application.py`
  does, so that the Pages workflow builds on a fresh runner with no registry
  cache; the site's lock names the same external packages as the reviewed
  workspace lock, which the lock check requires.
- The demo site opens in a working state. The section that is open when the
  page loads runs its README's demonstration at once, in the browser, and
  labels the result in its status ("decided in this browser when the page
  loaded"), so the first view shows the judge at work; the other sections
  reset to their genesis when opened. `site/tests/deploy_check.py` requires
  that of the served page: the label, the request count, and one timeline
  entry per decision carrying the gate's decision.
- The demo site runs every example application: order-fulfillment,
  inventory-reservation, compliance-gateway, withdrawal-queue, and
  agent-treasury-guard join account-lockout, each as a demo crate that names
  its application's types, genesis, and request mapping in the README's
  words; a page description with its state fields, context and command
  forms, the README's demonstration with a note per step, and the
  demonstration's end in the gate's fields; a section of the page with the
  README's own scoped wording of what is checked and at what strength; and
  an examples reader that reaches each example's state from genesis. The
  treasury guard's section shows the scripted agent as a proposer, with a
  button per proposal, including the ones the guard refuses; the withdrawal
  queue's section says how to raise the alarm and tick. Each section loads
  its module only when it is opened. `site/tests/replay.mjs` replays every
  example it can reach from genesis (all but withdrawal-queue's example 20
  and agent-treasury-guard's example 23, whose states no sequence of
  requests reaches; it names them) and every demonstration against the
  gate's summaries, and `site/tests/deploy_check.py` runs all six
  demonstrations through the served artifact.
- The demo site has one shape for every example. `site/common/` holds what
  every module shares: the step over the library's `AuthorizedShellState`,
  following each template's `invoke`; the JSON report, with every value
  named as `project.zeno` names it and every law as the manifest does; the
  reader of the page's request, which refuses a field no command reads; and
  the C ABI, defined once, exported by every module that links the crate, and
  the only code that handles raw pointers. A demo crate now names its
  application's types, its exact genesis, and its request mapping, and
  exports `demo_reset`. On the page, `panel.js` builds every example's
  forms, timeline, laws, state, and outbox from `templates/<template>.js`,
  the example's description in the README's words, loaded when its section
  opens; `tests/replay.mjs` replays any template's examples, each from a
  state that `tests/templates/<template>.mjs` reaches from genesis, and its
  demonstration against the gate's summary; the harness and
  `site/tests/deploy_check.py` take a list of templates and require the page
  to fetch only the open section's module. `site/build.py` takes `--only`
  and `--stage` so that a long build can be split.
- The demo site is ready for GitHub Pages. `.github/workflows/pages.yml`
  builds `site/public` with `site/build.py` on a push to `main` or a manual
  run, and deploys it with `actions/deploy-pages` when the ref is `main`;
  every action is pinned by commit. The page's scripts are `.js` modules,
  which `site/package.json` marks as ES modules for Node; the page fetches
  its module relative to its own script; and each template's README is
  linked on GitHub rather than copied into the artifact.
  `site/tests/deploy_check.py` serves the exact artifact from a subpath
  (`/ZenoFCIS/`) on a server that serves nothing at the root and checks it in
  headless Chrome: a harness runs the README's demonstration through the
  served module and its results must match the gate's summary, and the page
  itself must render its genesis. `tools/check_assurance.py` allows
  `pages: write` and `id-token: write` in `pages.yml` only, the two scopes
  the deploy action needs; its self-test shows any other write scope, and
  those scopes in another workflow, still refused. Nothing is published:
  merging to `main` is the owner's decision.
- Add twelve decision examples to three application templates, for rules and
  rule precedences that a blind review of the first 72 examples against the
  READMEs found untested. `compliance-gateway` (now 28): a reinstatement by a
  non-reviewer of an account with no strikes, decided by rule 1, and three
  pairs of hold rules that apply together, each decided by priority.
  `withdrawal-queue` (now 26): a deposit that fills the vault to its
  capacity, and a request that breaks both the caller rule and the lane
  rule, decided by rule 1. `agent-treasury-guard` (now 30): `below_reserve`
  and `slippage_too_wide` on a sell, a price from the future, an unapproved
  model with a stale price, a slippage and a reserve breach together, and a
  failure whose refund is the held amount, not the command's amount field.
  Each template's conformance test runs them through the application. The
  review also noted that no withdrawal-queue example ticks in must-serve
  with nothing due; that vault is unreachable, and the conformance test's
  assertion that must-serve is reached only with a pending lane and no pause
  is now a named test, which also requires every tick from such a vault to
  pay, and the README says so. The agent-treasury-guard README's
  `SwapFailed` row now says the refund is the held `pending_amount`, as law
  508 states and the new example shows; it said "refunds `amount`", which
  reads as the command's field. An AI agent wrote the examples from the
  README rules; review of these twelve by the project's owner is pending,
  and the acceptance of the earlier examples stands.
- `IdempotentDestination`, `MemoryDestination`, and `DeliveryCollision` move,
  unchanged, from `zeno-fcis-shell-sqlite` to `zeno-fcis-shell`, the pure
  reference model, where the in-memory destination needs only `alloc`. The
  `std::error::Error` impl of `DeliveryCollision` is behind `zeno-fcis-shell`'s
  `std` feature, which `zeno-fcis-shell-sqlite` enables. `zeno-fcis-shell-sqlite`
  re-exports the three at their previous paths, so existing code and type
  identities are unchanged, which a test checks by passing a value built
  through the `zeno_fcis_shell_sqlite` path to a function that takes
  `zeno_fcis_shell::MemoryDestination`.
- Every application template puts its SQLite shell behind a `sqlite` feature,
  on by default: `zeno-fcis-shell-sqlite` is optional, and `Shell`, `create`,
  `invoke`, `journey` (with `prepare` in `prepared-counter`), and the
  demonstration binary, which declares `required-features`, need it. The core
  builds without it: the generated bindings, the program, the law checker, the
  profile, the delivery adapter, whose destination wraps the pure
  `MemoryDestination`, and `authority()`, so the `Authority` type is the same
  with and without the shell. `tools/check_generated_application.py` now also
  runs `cargo clippy --lib --no-default-features --target wasm32-unknown-unknown
  -- -D warnings` on every generated application, and the `adopter-acceptance`
  and `release-candidate` workflows install that target. Each template's
  `Cargo.toml`, `src/lib.rs`, and `src/delivery.rs` changed, so its source
  hash, and the program, checker, and policy hashes derived from it, changed;
  the semantic program hash of each `project.zeno` did not.
- A demo site under `site/`, a workspace of its own like `verification/`: a
  `cdylib` for `wasm32-unknown-unknown` that runs the account-lockout
  application's authority, program, and law checker over the library's
  in-memory reference shell, with the application written by `zeno-fcis new`
  at build time; a static page; a headless replay, `site/tests/replay.mjs`, of
  the template's decision examples and README demonstration; and
  `site/build.py`, which builds and tests everything and requires two builds
  of the module to be identical. Nothing is published.
- The `account-lockout` template declares the range of each of its integer
  types in `project.zeno` (`Attempts in 0..=2`, `UnixTime in
  0..=4102444800`, and `LockDeadline in 0..=4102445700`), and its `build.rs`
  no longer binds them. It adds claim 600, `lock_state_stays_consistent`:
  law 500's formula over the account before a decision, assuming laws 501
  and 502 on accepts and law 503 on committed failures. With the declared
  ranges, CVC5 1.3.3 answers `unsat` for the induction step, which is
  attested, not independently checked, and Z3 4.16.0 agrees. Without them,
  CVC5 finds a login near the top of the i128 range, after which
  `last_seen + 900` overflows and the invariant has no value, and Z3 a
  failed login from `failed_attempts` 3, from which law 503 constrains only
  `last_seen`; the schema admits neither.
  - `tests/claims.rs` checks that the claim restates law 500 exactly, that
    the manifest enforces each assumed law where the claim assumes it and
    refuses a law assumed outside its scope, that the law checker's observer
    reads every field the invariant reads and gives it its stated value on a
    grid of 129 admitted accounts across every boundary it compares, that
    the invariant holds on the exact genesis, and that the declared ranges
    are the generated schema's bounds and agree with the program's
    constants. `tests/conformance.rs` evaluates the invariant before and
    after each of the 295 committed decisions in its grid and the 12
    committed examples. `tests/laws.rs` adds decisions that only a formula
    refuses. The law checker observes the account through one
    `state_observations`, which the tests share.
  - Twelve planted defects, in the observer, the laws, the ranges, the
    program, and the checker, each failed a named test; the two weakened
    laws and the widened `Attempts` range were also refuted by `prove`.
  - Declaring the ranges and the claim changes the template's canonical
    project bytes and semantic program hash; the program, the schema's
    bounds, and the demonstration summary are unchanged.

- Declare the inclusive range of an `int` type in `project.zeno`:
  `type ID int name in MIN..=MAX;`.
  - Schema lowering takes a declared range as the type's `I128` bounds, so
    `build.rs` needs no binding for it. A binding that states other bounds is
    refused as `SchemaLoweringError::IncompatiblePrimitive`.
  - Inductive steps assume the declared range of every observed path of that
    type, and replay refuses a model outside it. Soundness rests on the
    authority checking every command, context, and state against its schema,
    whose bounds for that type are the declared range.
  - `declared_domain` and `StepHypotheses::domains` now return
    `DeclaredDomain`, either variant values or a range. Both were added since
    1.1.0 and have not been released.
  - A project that declares no range keeps its canonical bytes and semantic
    hash.

- The commit authority checks the command and context of every invocation,
  and the initial state at genesis, against its own catalog's schema.
  - Before, it compared only the schema hash each envelope recorded. An
    envelope's constructor accepts any `CommitmentHasher`, so a caller's own
    hasher could record the catalog's schema hash for a value validated
    against a looser schema, with an out-of-range integer or an undeclared
    variant.
  - Committed states were not affected: the pre-state and post-state of
    every transition were already validated against the catalog's schema.
    The templates' programs and law checkers also convert their inputs to
    typed values, which refuse such values.
  - A refused input is `AuthorityError::Mismatch(AuthorityField::Schema)`,
    and honest inputs are unaffected.
  - ADR 0003 now lists the check, and assumption (g) of the inductive-claims
    argument rests on the authority instead of on each application's
    conversions.

- Add the `agent-treasury-guard` application template for
  `zeno-fcis new --template`. An AI agent proposes swaps for a treasury; the
  proposal is only a command, and the decision is the guard. Whatever the
  agent proposes, the treasury commits at most its daily budget, keeps its
  reserve, stays within the slippage bound against the oracle price, and has
  at most one swap outstanding. Only an approved model identity, carried in
  the context, may propose. Accepted swaps leave through the outbox as
  requests shaped after ZenoDEX's `SwapIntent`, numbered by their proposal
  tick, and a settlement or failure naming another intent is rejected as
  stale. A failure refunds the swap and commits as a failure; it does not
  restore the budget.
  - A hand-written adapter computes the guard's facts with checked
    arithmetic; a core that `zeno-fcis synth` selected from a sketch with
    three holes, and checked on all 6,144 fact tuples, decides which rule
    applies first. The gate replays the core in Rust, Python, and JavaScript
    against an independent restatement of the rules.
  - `project.zeno` carries two inductive claims for `zeno-fcis prove`.
    Claim 600 states law 500's invariant over the treasury before a
    decision: the reserve, a non-negative base, a day's committed value
    between 0 and the budget, and the swap bookkeeping. It assumes laws 501
    and 502 on every commit, 503 to 507 on accepts, and 508 on committed
    failures, the scopes the manifest enforces them on. Claim 601 states the
    budget's part from the clock, the day accounting, the proposal's debit
    and limits, and the refund. CVC5 1.3.3 answers `unsat` for both steps
    (attested; `prove` exits 2), and Z3 4.16.0 answers `unsat` too, recorded
    as `blocked: UnsupportedEvidence`. Stating claim 600 found six
    transitions the draft's formulas admitted and the README's rules
    forbid: a buy of 0, a buy into the reserve, a proposal over the budget,
    a sell of more base than held, a sell at a negative price, and a
    settlement from a negative held minimum. Laws 505 and 507 now state the
    positive amount, the floors, the budget, and the positive price, and
    law 500 the non-negative held minimum. `tests/claims.rs` checks that
    claim 600 restates law 500, that the law checker's own observer reads
    every field the invariants read and gives each its stated value on all
    105,840 admitted treasuries at a tick, that both hold on the exact
    genesis, and that the manifest enforces each assumed law where the
    claim assumes it.
  - Every law formula is substantive with resolved paths. The template ships
    30 decision examples, a conformance test that decides 25,094 inputs over
    a scaled finite domain and evaluates both invariants before and after
    each of its 4,596 committed decisions, including a search of every state
    one day can reach that shows no sequence of proposals commits more than
    the budget, direct law-checker tests with one decision per law that
    breaks only that law and the six counterexamples each refused by the
    law that now states its rule, a lifecycle test, a determinism probe over
    864 inputs, and clean purity results. The gate, the release packager,
    and the ATDD scenarios cover it with the other examples. The first 24
    decision examples were reviewed and accepted by the project's owner on
    2026-09-24; the six added since await review.

- Add the `withdrawal-queue` application template: a vault with two
  withdrawal lanes whose keeper tick runs a controller step that
  `zeno-fcis synth` selected from a sketch of a fair policy, checking every
  hole assignment against the tick rules on all 384 inputs. The table that
  step defines ships with the vault's contract in OrbitSynthesis's canonical
  format, with the contract's SHA-256 pin. OrbitSynthesis's checker accepted
  it for every sequence of requests and alarms, with no fairness assumption:
  an alarm can delay a withdrawal but never freeze it, and a due lane is
  paid within 8 ticks. Two rejected strategies ship with it, a fixed
  priority and one that defers to alarms in must-serve; the checker rejects
  each with a counterexample cycle.
  - The law checker's refinement check ties each concrete tick to the model:
    the contract's transition table must allow the output the decision made
    and give the plant state it left, and the certified strategy's row must
    select that output and next memory. The checker reads neither the
    synthesized step nor, for the contract check, any strategy row.
  - `tests/controller.rs` re-checks the shipped JSON with an independent
    Rust implementation of the decision procedure, requires the synthesized
    step to equal the certified table on every input, the Rust tables to
    equal the JSON, and both to equal a restatement of the README's rules,
    and computes the 8-tick response bound. `tests/conformance.rs` explores
    420 reachable vaults and 3,360 decisions against a reference model
    written in words, and checks the bound on the running application.
  - Two inductive claims for `zeno-fcis prove` state that the action laws
    alone keep the vault solvent and within capacity, law 500's invariant,
    and the pause within the controller's range, for every integer. Stating
    them showed where the formulas under-described the tick, so the laws now
    state the deposit's capacity, positive amounts, an amount leaving a lane
    exactly when the lane is emptied, and when must-serve is set. CVC5
    attests both steps; `tests/claims.rs` checks the observer, the exact
    genesis, and the law manifest.
  - `tools/check_generated_application.py` replays the synthesis in Rust,
    Python, and JavaScript against an independent oracle, and runs
    OrbitSynthesis's checker on the shipped files when `ORBIT_SYNTHESIS_ROOT`
    names a checkout, otherwise reporting that the check did not run.

- Add the `compliance-gateway` application template for
  `zeno-fcis new --template`: an expert system's transfer-screening rule
  base, `rules.txt`, becomes the synthesis contract, and `zeno-fcis synth`
  selects a decision program that is checked against it on all 720 inputs.
  Every decision names the rule that fired: a blocked transfer is a committed
  failure under that rule's reason, with a strike on record and an alert
  through the outbox; a held transfer queues a review ticket naming the rule;
  three strikes freeze the account until a reviewer reinstates it. The rule
  base is checked over all 720 inputs for consistency (no two rules of one
  priority match the same transfer), totality, and liveness (every rule
  decides some transfer); a rule base that fails a check fails `cargo build`
  and is refused again when the authority is built, so the application never
  decides under it. The law checker evaluates the rule base itself against
  every decision, independently of the synthesized step. An inductive
  claim states that the strikes stay within their bounds under every change
  laws 501 to 503 admit, with each enumerated field bounded to its declared
  variants. CVC5 attests the induction step. `tests/claims.rs` checks the
  base case, the law checker's observer, and the law manifest, and the
  conformance test evaluates the invariant before and after every committed
  decision. `tools/check_synthesis.py`
  replays the synthesis in Rust, Python, and JavaScript against a separate
  Python evaluation of the same rule base. The template also carries the
  rule base as a Tau Language specification with a local check script; it
  needs IDNI's binary and is not part of any gate. The first 24 decision
  examples were reviewed and accepted by the project's owner on 2026-09-24;
  the four added since await review.

- Give `zeno-fcis prove` a system model: inductive claims.
  `claim ID name BACKEND inductive assume [...] accept [...] failure [...] = INVARIANT;`
  states an invariant over `pre.` state paths and names the laws its induction
  step may assume, grouped by the committing decisions they are enforced on.
  - `export_inductive_smt` exports the step. Each assumed law, and the
    invariant before the step, is asserted as defined and true on its own, and
    the invariant after the step, rewritten from `pre.` to `post.` by
    `invariant_at`, as not defined-and-true. Laws assumed only on accepts or
    only on committed failures are guarded by a decision kind.
  - Results have the new scope `InductiveStepOverLaws`. Counterexamples are
    replayed: every assumed law and the invariant before the step must
    evaluate to true on the model.
  - Applications check the rest of the argument: `evaluate_invariant` on the
    exact genesis state, and `LawManifest::check_step_assumptions` against the
    law manifest. For the durable-counter template's
    `counters_never_negative`, CVC5 answers `unsat` (attested) from its action
    laws alone, and `tests/induction.rs` runs the application's checks
    through the law checker's own observer. Adding the claim changes that
    template's policy identity.
  - A pinned test requires CVC5 and Z3 to agree with exhaustive replay on
    eight inductive steps; it runs in the formal-tools workflow and in the
    gate evidence.
  - Each observed enumerated or bool value is asserted to be one of its
    declared values (`declared_domain`), which admission guarantees, and
    replay refuses a model outside them. Action laws written as
    `command == X -> ...` otherwise leave an undeclared command unconstrained.
    With this, CVC5 answers `unsat` (attested) for the compliance-gateway
    strikes invariant, from its own laws.
  - See `docs/INDUCTIVE_CLAIMS.md`, including its limits: the step cannot yet
    assume integer ranges, which live in `build.rs`, and there is no Lean
    export for it.
- Report a replayed counterexample at which a claim has no value as
  `undefined`, with the reason: an overflow, a division by zero, or an
  inexact exact division. `prove` used to report `ModelReplayFailed` whenever
  a claim's arithmetic could overflow somewhere in the i128 range, although
  the solver's model was right. Evaluation is strict, so the claim does not
  hold there. A guard such as `pre.x <= 3 -> pre.x + 1 <= 4` does not protect
  the arithmetic after it, and the reason is now visible.

- Add three application templates for `zeno-fcis new --template`:
  - `account-lockout`: failed logins committed as failures, time as a context
    input instead of a clock read, administrator unlocks, and security alerts;
  - `order-fulfillment`: a hand-written state machine that sends idempotent
    payment and shipping requests. A repeated or late callback is rejected
    because the order has moved on, and payment callbacks name the attempt
    they answer, so one about an older attempt is rejected as stale;
  - `inventory-reservation`: a decision core synthesized and verified on all
    432 inputs, commands with quantities, and a conservation law.

  Every law formula in their `project.zeno` files can constrain some
  transition and reads only declared fields:
  `check --require-substantive --require-resolved-paths` passes. Laws without
  a formula are registered in `profile.rs` instead of as placeholder formulas:
  the rejection law, which holds by construction, and inventory's law that no
  failure is committed, which its law checker enforces. Each template ships
  decision examples, a conformance test through the running application,
  direct law-checker tests, a lifecycle test, a determinism probe, and clean
  purity results. During development, every defect planted in a template's
  program or law checker failed a named test. The decision examples were
  reviewed and accepted by the project's owner on 2026-09-24.
  - `tools/check_generated_application.py` and the release packager build and
    test each as an isolated package and compare its demonstration summary.
    `tools/check_synthesis.py` replays the inventory synthesis in Rust, Python,
    and JavaScript against an independent oracle.
  - `new` now chooses template files through exhaustive matches, and a test
    requires every application template to emit exactly the files in its
    directory.

- Refuse escaped library keys in the purity manifest check. Cargo decodes
  Unicode escapes in quoted keys, so an escaped `path` could select source
  outside `src/` while the check reported the unused default root as confined.
  Unsupported escaped keys now prevent confinement with a stated reason.

- Add determinism checks for hand-written decision code.
  - `CatalogCommitAuthority::execute_probed` executes one invocation 2 to 64
    times, each on its own copy of the admitted values. It returns the first
    decision only if every execution produced identical canonical bytes, and
    otherwise withholds it with `ProbeError::Diverged` or
    `ProbeError::FailedAfterDecision`.
  - `zeno-fcis purity <PATH>...` parses Rust source and reports clocks,
    environment reads, randomness, hash-map iteration, shared state, raw
    addresses, unsafe code, and other ambient effects, with `use` aliases and
    macro arguments resolved. A crate directory is also checked for
    confinement. What the check cannot read never leaves a result clean. An
    unreadable directory, a symbolic link to source, or a directory with no
    Rust source makes the result `unreadable`. Only a library-only package
    can be confined: a binary target, a manifest form the check does not
    recognize, `include!`, or a `#[path]` attribute prevents it.
  - The durable-counter template gains `tests/determinism.rs`, which probes
    all 64 admitted inputs and compares their digests across three
    changed-environment child processes. Planted controls show that the probe
    and the child processes catch changes the conformance tests miss.
  - docs/DETERMINISM.md explains what each check establishes.
  - The project's owner accepted the durable-counter decision examples on
    2026-09-23.

- Correct two claim boundaries found by an independent review of 1102d81.
  First, synthesis guarantees the selected program as the interpreter runs it.
  `synth run` reports emitted source as `runtime_conformance: not-run`, and
  emitted Rust, Python, or JavaScript carries the guarantee only once
  `synth verify` passes for that exact source and target. Second, the README
  and architecture guide now separate untrusted proposers from trusted
  components: the pinned Lean kernel and runtime, a solver's unrechecked
  `unsat` answer, the search's enumeration for a "no solution" result, and a
  project's law engine.

- Explain in the README how exhaustive verification differs from correctness
  by construction, and why both are proofs. The synthesis section now shows
  what each approach trusts, what a bug in the builder does, and what each can
  cover. It also separates the guarantee for a selected program, which does
  not trust the search, from a "no solution" result, which does. It names the
  full synthesis limits (65,536 inputs, 4,096 possible outputs, 16 fields on
  each side of a contract, 1,000,000 candidates) and the four things the
  guarantee depends on, including a checker that is tested but not formally
  proven.

- Explain in the README why ZenoFCIS separates deciding from acting, how
  untrusted proposers and small deterministic judges divide the work, what
  that gives developers, LLMs, and agents, and what synthesized code is
  guaranteed to do: it is correct by exhaustive verification against its
  contract, not correct by construction, within four stated limits. The
  architecture guide gains a matching section. Design record 0003 now says the
  authority runs the program itself; only re-authorization re-executes and
  compares.

- Check the time budget before the first process start as well, so an
  exhausted budget starts nothing, in the formal-tools adapter and the
  synthesis runner. The gate evidence recorder also compares the source with
  the start after every gate and stops at the first change; a change made and
  reverted between two checks is still not detected.

- Fix two regressions found by an independent review of 562926d. The busy
  executable retry in the formal-tools adapter and the synthesis runner no
  longer outlives the caller's time budget: no attempt starts after it ends,
  and the result is `Timeout` (a 1 ms budget took 259 ms before). The gate
  evidence recorder now checks the commit, tree, and tracked files after all
  collection, immediately before writing, and new tests show that a late
  change writes nothing. The durable-counter examples' header now states that
  their author had seen the model artifacts and that a second reviewer
  accepted them against the README alone.

- Add `tools/record_gate_evidence.py`, which runs the local gates for the
  committed revision and writes a revision-stamped JSON record: tool
  versions, each command's exit code and test counts, the pinned CVC5, Z3 and
  Lean checks when their executables are supplied, and an inventory of every
  ignored test and what runs it. The formal-tools workflow also runs the new
  pinned solver-route differential.

- Connect the durable-counter template's finite model to the executed
  application. The generated application's new `tests/conformance.rs` runs all
  64 admitted inputs through admission, the authority, the Rust adapter, and
  the law checker, and requires the decision, reason, new state, and
  notification to equal the synthesized program's output read through a
  declared table. It also checks schema admission against the finite input
  domain, genesis, reachability of every admitted state, and twelve examples
  drafted from the README (`tests/decision-examples.txt`). Their author had
  seen the model artifacts, a second reviewer checked them against the README
  alone, and the project's owner accepted them on 2026-09-23. Swapping two same-type adapter bindings fails these tests.

- Retry a process start a bounded number of times, about 250 ms in total, when
  its executable is busy (`ETXTBSY`), in the formal-tools process adapter
  and the synthesis runner. A child forked by another thread while a private
  executable copy is written briefly inherits the write descriptor; this made
  two tests fail intermittently with "Text file busy". Every other error, and
  a file that stays busy, still fails closed.

- Correct overstated claims found by an independent review of 521b768. The
  zUSD record's outcome and reason-order findings are scoped, with the
  reviewer's guarded-deposit counterexample kept as a test, and design record
  0003 now states the scope, assumptions, and trusted base of every
  classification.

- Make the system-property checkers honor their stated contracts. The
  exhaustive checker decides totality on every admitted input before any
  property result. `system_verdict` refuses solver models with the wrong
  number of values or values outside the declared domains, and replays
  domain-only models, whose scripts now also request the proposed outputs
  (`SystemAnswer::Sat { input, output }`; `parse_system_answer` takes the
  output count). A bounded differential compares the exhaustive and solver
  routes on 80 cases, and eleven planted-defect controls each fail a named
  test. The three regressions come from an independent review of 521b768.

- Add kernel law harnesses in a separate `verification/` workspace. Four laws
  (budget charges, reason choice, canonical decoding, and patch overlap) each
  have one predicate, checked exhaustively over a small stated domain and at
  random under bolero 0.13.4. Planted bugs for each law are detected. bolero and
  its dependencies are pinned in `verification/Cargo.lock` and never enter the
  published crates' lockfile. A `kernel-laws` workflow runs the harnesses and
  `cargo deny` on their dependencies.

- Report law and claim paths that name no declared type or field. Add
  `resolve_path`, `law_paths`, `claim_paths` and `PathResolution` to
  `zeno-fcis-spec`. `zeno-fcis check` warns about each unresolved path, adds
  an `unresolved_paths` object to JSON output, and accepts
  `--require-resolved-paths`. Elaboration, canonical bytes and default exit
  codes are unchanged. The CLI tutorial's `check` transcript now shows the
  current JSON output and substance warnings.

- Close effect spellings that the static assurance check missed in semantic
  crates: standard I/O; grouped, glob and aliased `std` imports;
  `thread_local!`; atomics and cells written without generic arguments, such
  as `AtomicU64::new` and `RefCell::new`; and hash-ordered collections. The
  self-test now also requires that safe witnesses such as `WorkspaceCell` and
  `BTreeMap` pass. No semantic crate needed a change.

- Record what `.zeno` v1 and the `finite-i64/1` IR can state about the
  single-vault zUSD lane. A `.zeno` v1 attempt states the lane's 32 fields,
  46 reasons, invariants, conservation laws, and a guarded deposit law that
  matches four native outcomes. Characterization tests pin what v1 cannot
  state directly: the reason code a rejection carries, products beyond i128,
  literals beyond u64, a leading parenthesized scalar, and field paths the
  schema does not declare. The record scopes its reason-order findings to how
  a program records failures, after an independent review of 521b768.

- Add design records under `docs/adr/`: the meaning-first assurance review,
  the principles for the V2 assurance program, a five-level vocabulary for
  the epistemic status of evidence that classifies the V1.1 status and
  witness types, and a ledger of breaking changes deferred to V2.
  Documentation only.

- Reserve the `zeno-fcis` commitment-domain namespace. Add
  `is_reserved_domain_name`, `DomainPrefix::try_new_project` and
  `StateDomainBinding::try_new_project`, which reject names that would share a
  domain with library identities such as candidate IDs. The V1 constructors
  are unchanged. The zUSD mount computes its patch precondition through the
  shared `hash_precondition_value` helper, with byte-identical results.

- Check properties against an exact finite transition program.
  `check_system_property` enumerates every admitted input and runs a
  domain-only control that reports properties the output domains already
  imply. `export_system_smt` exports totality, property and domain-only
  obligations that include the transition relation. `system_verdict` accepts
  a solver model only after the interpreter reproduces it. Pinned CVC5 runs
  must agree with the exhaustive check on the durable-counter program.

- Classify every `.zeno` law and claim by substance: `constant-true`,
  `constant-false`, `ignores-transition` or `may-constrain-transition`.
  `zeno-fcis check` warns about formulas that cannot constrain any
  transition, adds a `substance` object to JSON output, and accepts
  `--require-substantive`. Classification is diagnostic: it changes no
  canonical bytes, program identity, existing field or default exit code.
- Add `ObligationScope` to exported formal obligations. `zeno-fcis prove`
  now states that current obligations contain no system model: accepted
  results hold for every bounded observation assignment, and counterexamples
  may be unreachable.

## 2.2.0-rc.1 - 2026-10-10

Published Linux x86-64 release candidate, built from a separate V2.2 source
revision with three closed finite component families. It does not complete
the original stable V2.2/V2.3 scope. Its changes are not itemized separately
here; see [candidate scope and source provenance](docs/RELEASE_CANDIDATES.md).

## 1.1.0 - 2026-09-13

- Add independently checked finite exit plans, bounded canonical plan import,
  structured completion CLI discovery and exact replay files for agents.
- Add owned ordered preparation with whole-operation resource reservations,
  chunk rollback and exact invocation/root/version checks before exposing output.
- Add the generated prepared-counter application with independent authorization,
  full publication-size admission, atomic state/outbox publication and recovery.
- Qualify both generated applications and an unchanged V1.0 consumer against actual
  crate archives; preserve the foundational protocol and wire-test source baseline.
- Reject unknown fields in Boolean synthesis domains, matching the existing closed
  JSON schema instead of silently ignoring malformed input.
- Retain Lean 4.30.0, Rust 1.97.1 and the existing external Cargo dependencies.

See [V1.1 release notes](docs/V1_1_RELEASE_NOTES.md) for the exact scope and limits.

## 1.0.0 - 2026-09-12

First stable Cargo API release. See [V1 release notes](docs/V1_RELEASE_NOTES.md)
for developer workflows, compatibility and assurance limits.

- Add concrete finite-contract synthesis with Rust, Python and JavaScript target
  conformance; keep proposal, checking, emission and application authority separate.
- Reduce redundant canonical decoding, composition hashing, finite evaluation,
  outbox encoding and parallel binding allocation with retained comparison evidence.
- Promote all 36 public package versions together without upgrading Lean or
  any external Rust dependency version. Patch the developer-tool Hono dependency
  to 4.13.5, the first version fixing three newly reported moderate advisories.
- Reject pending SQLite entries absent from the approved bundle, including
  row substitution between validation reads.
- Reject Python adapter primitive coercions and isolate synthesis runner source
  creation against pre-existing files and symlinks.
- Avoid a nested Cargo build lock deadlock in the QEMU capture runner and
  regenerate the real V1 framebuffer and serial transcript.

- Use `test-projects` and `test-data` folders and a private
  `zeno-fcis-generated-code-tests` crate. Rename `ReplayFixture` to
  `DecisionMismatchRecord`, with the previous public name retained as an alias.
- Replace the optional `imbl` ordered map with `OrderedMap` using the existing
  pinned `rpds` dependency, removing the unsound `bitmaps` dependency. Preserve
  thread-safe shared snapshots, canonical output, and the old type/feature names
  as compatibility aliases. Add branching-snapshot differential checks.
- Show dependency-check failures in CI output and retain both checker logs on
  failure, while keeping the existing advisory policy.
- Qualify the generated durable application using a CLI built from actual crate
  archives and internal dependencies resolved only from those archives; retain
  `PACKAGED-APPLICATION.json` in release evidence.
- Admit both packaged and generated-consumer dependency graphs against the
  reviewed external lock and exact local manifest/version allowlists, rejecting
  cached dependency drift and fallback to checkout sources.
- Preserve release staging paths containing spaces through encoded Cargo
  compiler arguments, remove inherited compiler overrides, and retain explicit
  argument evidence without allowing documentation warnings to be suppressed.
- Check renamed internal dependencies by actual package identity and recheck
  the clean source commit before retaining release manifests.
- Add parser-derived `describe [COMMAND...]` JSON for agents, including command
  effects, argument defaults/choices, and bounded failure recovery guidance.
- Add optional JSON generation and drift results, bounded artifact comparisons,
  and explicit artifact-read errors while preserving read-only checks.
- Implement the standard `core::error::Error` trait for eight foundational
  errors, enabling normal downstream `?` propagation without requiring `std`.
- Align workspace, generated application, external consumer, and fuzz metadata
  with the documented minimum Rust version, 1.97.1; retain existing dependencies.
- Return versioned JSON for CLI project-read failures when requested, including
  JSON graph input errors, and classify tool timeouts as execution failure (3).
- Bound CLI project-file reads before UTF-8 interpretation or parsing. Oversized
  files now return input-acquisition failure (3); in-memory parser diagnostics
  and accepted source programs are unchanged.
- Refresh quickstart commands and the complete generated-application journey,
  and report the actual error when the admitted-executable regression fails.
- Move owned footprint buffers into sealed transitions, avoiding deep clones
  while preserving normalization, reason precedence, resource bindings, and
  rejection behavior.
- Stream exact commitment preimages through the existing approved SHA-256
  providers, removing the framing buffer while preserving canonical hashes
  and a default allocating path for existing custom hashers.
- Repair overflowing persistent-map benchmark fixtures, compare all existing
  backends, and add allocating-versus-streaming commitment benchmarks with
  permanent fixture smoke checks.
- Add checked `.zeno` record/sum lowering with explicit scalar bounds and
  precise rejection of incompatible schema bindings.
- Add the development `durable-counter` CLI template and an isolated consumer
  gate covering runtime laws, nominal authorization, SQLite restart, exact
  replay, and idempotent notification delivery.
- Add generated `begin_bound_transition` for complete shell-owned invocation
  bindings and support empty generated reason, effect, and channel enums.
- Fix nested Lean temporal variable capture and add a relational/temporal
  translation corpus. Lean remains pinned at 4.30.0; the corpus can reuse an
  existing executable without installing or copying its runtime.

### Added

- a deterministic, prompt-minimized Exploitability-Potential Index scanner with
  decomposable hotspot scores, category-specific reviewer cards, candidate
  multi-stage review routes, hostile self-tests, exact baseline drift
  detection, and a read-only CI gate;
- an evidence-first LLM security playbook, dated primary-source standards
  snapshot, exploit-chain proof obligations, Chain Feasibility Index, and a
  machine-readable review-report schema;
- a closed ATDD scenario proving that repository text remains inert while
  hotspot ranking and the exact source inventory stay reproducible.

### Changed

- the LLM cybersecurity prompt now guides bounded models from threat modeling
  through hotspot triage, isolated scanners, current advisory/tactic lookup,
  finding proof, zero-day chain analysis, mitigation, and adversarial re-review;
- release assurance now retains hotspot model/inventory identities, review
  scope, chains, and residual-risk decisions without treating a low score or
  clean scan as a security certificate.

## 1.0.0-rc.3 - 2026-07-30

Authoring and composition usability candidate before stable V1.

### Added

- versioned bounded `.zeno` parsing, canonical typed project ASTs, accumulated
  diagnostics, builders, relational logic, and explicit finite/unbounded
  temporal modes in the pure `zeno-fcis-spec` crate;
- deterministic CVC5 1.3.3, Z3 4.16.0, and Lean 4.30.0 exporters and
  fail-closed process adapters in `zeno-fcis-formal-tools`;
- the `zeno-fcis` CLI for templates, checking, generation/drift, graphs,
  explanations, formal tools, and backend diagnosis;
- the executable Mini Determinator private-workspace, get/put, return,
  canonical join, conflict, rollback, budget, and replay reference;
- twenty-six RC3 BDD/ATDD scenarios, tutorials, official formal-tool checksum
  workflow, and a 36-crate public package inventory.

### Compatibility and limits

- existing protocol IDs and canonical formats are unchanged;
- `.zeno` is non-authoritative authoring input and only the lowered AST has
  canonical identity;
- finite temporal checks, generated views, and tool agreement do not grant
  production authority;
- the Mini Determinator is a semantic model. Its isolated QEMU kernel is a demonstration and carries no production OS or hardware claim.

## 1.0.0-rc.2 - 2026-07-29

Second public release candidate for the reusable ZenoFCIS core library family.

### Changed

- Catalog format 3 requires every effect and channel to bind explicit reviewed
  `OperationSemantics`, including canonical asset-scoped value-flow sets.
- Verified project laws now derive non-waivable economic families and
  committing-decision coverage from the exact catalog. Custom value relations
  require one exact registered claim with independently retained evidence.
- `CommitPlan` is explicitly non-executable committed evidence. Every effect
  definition is constructor-fixed to `CommitEffectSemantics::EvidenceOnly`,
  project catalogs reject value-moving effects, and external value movement
  must use a durable value-classified outbox channel.
- Production authority now names and binds the concrete outbox-delivery
  interpreter through `BoundDeliveryInterpreter`.
- Release-candidate packaging now uses the version-neutral
  `tools/rc_package.py` entry point and current-version-derived artifact names.
- RC2 now freezes its reusable product surface explicitly and binds nine
  human-readable BDD scenarios to a closed executable ATDD registry.
- Optional deterministic coding-agent guardrails pin Node `22.23.1` and
  Probity `1.10.0`; hostile command and transcript mutations are permanent
  acceptance evidence and AI-judged TDD is not enabled.

### Release-candidate limits

- no arbitrary downstream project receives production authorization merely by
  using the library;
- the authenticated sparse tree and included SQLite deployment remain bounded
  reference surfaces unless separately qualified;
- concrete formal-tool adapters and project proof artifacts remain
  project-owned;
- signing, hosted provenance, crates.io publication, and independent exact-head
  review remain owner or external actions.

## 1.0.0-rc.1 - 2026-07-29

First public release candidate for the reusable ZenoFCIS core library family.

### Included

- immutable values, canonical ZCVE/1 encoding, deterministic budgets, and the
  `Accept | Reject | CommittedFailure` decision algebra;
- preconditioned canonical patches, closed effect and outbox plans, receipts,
  candidate sealing, and nominal production commit authorization;
- project profiles, schemas, catalogs, generated typed transitions, relational
  laws, and fixed-size composable domain machines;
- proof-carrying composition with complete static footprint evidence and
  deterministic-parallel authorization;
- tool-neutral evidence, refinement, synthesis, and checked-backend protocols;
- strict invocation-bound decision reconstruction, derived refinement cases,
  canonical exhaustive-domain manifests, independently verified coverage, and
  content-addressed promotion reports;
- reference authenticated state, persistent collections, SQLite publication,
  mounted-runtime adapters, secret handling, and side/covert-channel policy;
- 33 publishable crates, a diagnostic ZenoDEX mount binary, complete public API
  rustdoc pages, examples, checksums, package/source archives, CycloneDX SBOM
  generation, and provenance inputs. The reproducible offline rustdoc archive
  explicitly excludes Rustdoc `1.97.1`'s nondeterministic global-search index.
- candidate-derived outbox delivery identities shared byte-for-byte by the
  reference and SQLite shells, with SQLite schema v3 rejecting old
  authorization-derived identities pending explicit migration.
- policy-bound, law-verified nominal genesis authorization; one-time pure and
  SQLite shell creation; strict receipt, bundle, and authorization decoding;
  and SQLite schema v5 full-history reauthorization with exact
  authorization/bundle/receipt/replay/outbox set reconstruction. Schema v4 and
  earlier stores are rejected pending explicit migration.
- canonical sparse-proof and authenticated-plan decoding with explicit resource
  limits, exact round-trip admission, and non-authoritative decoded plan values;
- retained-evidence projector qualification, required per-transition projection
  relations, nominal candidate-bound authenticated commits, and a production-facing
  authenticated publication port.
- a checked V1 release runbook, declared code ownership, and read-only
  reproducible package assembly for immutable `v1.0.0-rc.*` tags.

### Release-candidate limits

- no arbitrary downstream project receives production authorization merely by
  using the library;
- the authenticated sparse tree remains a bounded reference implementation;
- SQLite qualification is limited to the documented reference deployment;
- concrete Lean, SMT, CVC5, Kani, Flux, or private checker adapters and proof
  artifacts remain project-owned;
- concurrent execution and effect interpretation remain external shell work;
- final independent exact-head review and release attestation remain required
  before `1.0.0`.
