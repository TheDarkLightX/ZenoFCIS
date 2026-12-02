# ZenoFCIS release notes

## 2.8.0

ZenoFCIS 2.8.0 extends machine-code synthesis with budget profiles,
state-space minimality searches and one replayable portfolio race, adds an
experimental catalogue workbench with a checked catalogue index, and changes
the ZAL shift judge: repair mode is the default and per-case shift search is
new. Much of it is experimental. The [2.7 gap register](FACTORY_GAPS_27.md)
still records the open requirements, and [Not in 2.8](#not-in-28) names the
main ones. The [changelog](../CHANGELOG.md) lists every change.

People author the semantic layer: the requirements, design decisions and
semantic contracts, in plain language or ZAL, chosen from proposals and
reviewed. Much of the formal specification, code and documentation below that
layer is LLM-generated; the specification's meaning comes from the people who
review it, in a loop they oversee. Parts called synthesized are produced by
ZenoFCIS's own program synthesis, such as machine-code kernels found by the
bounded searches; the kernel library records whether each entry was proposed
or searched. Each part is checked by the judges, tests and proofs named in
its section, and each claim below is stated at the strength its evidence
supports.

The published CLI has Linux x86_64 GNU and Apple-silicon macOS downloads,
listed in one signed `DOWNLOADS.sha256`. No Windows executable is published
for 2.8.0; the 2.6.0 Windows download keeps its 2.6.0 scope. See
[installation](INSTALLATION.md) for checksums and scope.

### 2.8 highlights

- **Machine-code budget profiles.** `zeno-fcis/machine-problem/1-budget`,
  `2-budget` and `3-budget` keep the targets, instruction models and checkers
  of profiles 1 to 3 without the fixed 16-instruction limit. Checking is
  bounded by the solver time the caller grants, and a timeout is
  inconclusive, never a pass. Hard bounds on untrusted input, such as 1,024
  body instructions, are set from 2.8 measurements. Solver times, deadlines
  and search counts are caller-adjustable with no ceilings; the 2.7 ceilings
  were never measured and are removed. See
  [budget profiles](MACHINE_CODE_SYNTHESIS_27.md#budget-profiles-no-fixed-instruction-count).
- **Minimality searches with replayable proofs.** `statesearch` proves that no
  cheaper program exists by exhausting machine states on examples instead of
  instruction strings, for profile-2 palettes that read no flag. It settled
  the x86 byte reversal (no program below 54 bytes) and packed 16-bit
  subtraction (none below 41 bytes), which `realize` had left undecided after
  1,800 s. The portfolio
  races search, stochastic search, `realize` and the state search on one
  session; a `nothing_cheaper` result carries its proof, which
  `portfolio-replay` re-establishes. As in 2.7, a "no program" answer holds
  for that palette and machine model only.
- **A larger kernel library.** The register-kernel library has 121 entries
  (65 x86-64, 56 RV64I), including Hacker's Delight problems of the Brahma
  benchmark and seven generated proposals for techniques from Sean Eron
  Anderson's *Bit Twiddling Hacks*. Each of the seven rechecks at its
  recorded cost and cvc5 1.3.3 confirms its verdict; the three RV64I kernels
  among them are checked under the RV64I model only and were not executed.
  The library makes no minimality claim for any entry.
- **Catalogue workbench (experimental).** ZAL-routed bounded composition
  search for four registered finite goals, with independent whole-domain
  checking, pruning certificates and replayable receipts. A catalogue index
  over goals, operators, recipe examples, 50 algorithm families, kernels, 133
  machine-word idioms and 10 palettes stores no verdict: each listing reruns
  the kernels' machine checks and fixed examples and verifies that recorded
  slow checks still match the bytes they ran on. Stale or failing evidence
  never counts toward the coverage of the declared 75-problem syllabus.
  Entries are graded 0 to 4 from their own evidence; goals stop at level 3.
  See the [catalogue workbench](CATALOGUE_WORKBENCH_28.md).
- **ZAL shift judge.** With no `--witness-mode`, the shift check runs repair
  mode with K = 4; first mode stays available with `--witness-mode first`.
  Per-case shift search (`zal/shift-search-request/2`) judges slot holes and
  per-case constants, names dead cases with their obligation and replays the
  chosen whole cards before any Found. Withdrawal shift families now reach
  the parser's largest admitted pause, C = 21. See
  [shift search](zal/SHIFT_SEARCH.md).
- **Other additions.**
  - Opt-in ZAL Boolean vocabulary synthesis for two pinned families: at cut
    12, all 20 copy keys and 140 selector keys are surface-expressible
    (Exact); native learning stopped at its work ceiling in every measured
    arm (Bounded). See
    [problem languages](zal/PROBLEM_LANGUAGES.md#opt-in-boolean-vocabulary-synthesis).
  - Checked representation macros: `transform check` and `transform replay`
    accept `--macro-package`, which expands to the exact original canonical
    program.
  - `synth run`, `discover` and `verify` support `--target haskell`.
  - Lowering and resource preflight share one Verus-verified helper-frontier
    walk. Its refusals on arbitrary input are checked by native tests
    (Bounded), not by the verified theorem.
  - ZAL user-input JSON is checked against an allowlist schema before any
    other code reads it.
  - A symbolic withdrawal-pause example exports inductive Lean statements
    over admitted `i128` capacities, conditional on exact genesis and runtime
    conformance; direct Lean kernel evidence is available, and qualified CLI
    evidence for this fixture is Unchecked.
  - Contract judge slicing is experimental and opt-in (`--slicing`); full
    evaluation stays the default, and a re-review showed that a faulty slice
    can omit witnesses without triggering replay.

### Upgrading from 2.7.0

**Security fix.** 2.8.0 bundles the SQLite in `libsqlite3-sys` 0.39.1
(through `rusqlite` 0.41.1), which fixes RUSTSEC-2026-0459
(CVE-2026-119375). Before SQLite 3.54.0, opening a database together with a
`-wal` file of a different page size could return uninitialized memory. Only
store files that a less trusted party could write exposed a process. Earlier
releases carry the affected SQLite, so do not open stores from untrusted
sources with them.

**Breaking change for stores and adopted contracts.** A store's contract
identity ends with the evaluator digest, and the digest covers the release
version. A 2.8.0 build therefore refuses a store created by a 2.7.0 build of
the same contract with the named refusal `OtherRelease`, and writes nothing.
Keep such a store on its 2.7.0 build or start a new store. Contracts adopted
with 2.7.0 refuse to generate until `zeno-fcis contract refresh-receipts DIR`
runs once. Stores created by 2.4.0 applications remain upgradable. The
release-independent evaluator identity is a
[design with an inactive prototype](EVALUATOR_IDENTITY_V2_28.md) in 2.8.0, so
every release still has this effect.

Checker changes also retire earlier evidence:

- Machine-code receipts bind the changed checker sources, so artifacts and
  sessions from the 2.7 checker are refused by `replay` and `resume`. The
  reason `TimeoutMustBePositive` replaces `TimeoutMustBe1To60000Ms` and
  `TimeoutOutsideSolverBudget`; `SearchLengthBeyondSearchLimit` and
  `SearchPaletteBeyondSearchLimit` no longer occur; and `realize` records
  with the 2.7 rules statement no longer replay.
- ZAL shift evidence recorded under an earlier judge build no longer
  replays; regenerate it and the value records that depend on it. A
  `zal/shift-search-request/1` request is refused with the reason, and a
  review workspace saved under the earlier review build is refused on load.
- 2.8 keeps the 32-level semantic expansion limit for the extended project
  grammar: sources that use maps, tables, summaries, `choose` or `u128`
  receive ZENO-E0207 beyond it. Write associative Boolean chains flat, for
  example `(a && b && c)`.

### Not in 2.8

The P0 rows of the 2.7 gap register stay open: native-checker refinement,
worker isolation and installed routing, durable effect authority,
publication and fencing, current-program subjects across consumers, release,
platform and evidence closure, and released 2.6.0 compatibility. Also not in
2.8.0: the release-independent evaluator identity; the Rust readers of ZAL
JSON; native RV64I execution; timing beyond the host, load, compiler and
call ABI of a recorded campaign; optimality beyond each stated scope; a
second method for catalogue families, recipes and goals, and admission of
any catalogue entry; Schema2 refinement and full-width applications; the
purity step in generated applications and verified backup and restore, which
remain designs; and a Windows executable. Palette minimality statements in the catalogue are
exhaustive search results under footprint pruning rules that are argued
exact and tested only on small grammars; they are not proofs. The
[changelog's known limitations](../CHANGELOG.md) list two more: a
requirements-only `loop question` needs a positive `--max-domain`, and the
optional vendored relational ladder adapter has no refusal handler.

Known limitation (CI): the four Miri jobs for the `zeno-fcis-spec` and
`zeno-fcis-backend` crates do not finish within GitHub's 240-minute job
limit, as in 2.6.0 and 2.7.0, so Miri has not completed for these two
crates. The finer split planned in the 2.7.0 notes is not in 2.8. Both
crates forbid unsafe code, the same tests pass in the normal CI job, and
every other Miri job passes. Two tests, one that builds 65,537 catalog
definitions and one that builds 65,537 completion states, are now skipped
under Miri and still run natively.

## 2.7.0

ZenoFCIS 2.7.0 adds checked machine-code synthesis, default-off full-width
numbers with proofs of their Rust arithmetic (other than square roots, under
stated assumptions), checked parsing, and new ZAL tools for meaning, numbers
and relational reasoning. Much of it is experimental. The
[gap register](FACTORY_GAPS_27.md) records thirty-one 2.7 requirements;
twenty-nine remain open, and [Not in 2.7](#not-in-27) names the main ones. The
[changelog](../CHANGELOG.md) lists every change.

People author the semantic layer: the requirements, design decisions and
semantic contracts, in plain language or ZAL, chosen from proposals and
reviewed. Much of the formal specification, code and documentation below that
layer is LLM-generated; the specification's meaning comes from the people who
review it, in a loop they oversee. Parts called synthesized are produced by
ZenoFCIS's own program synthesis, such as machine-code kernels found by the
bounded search; the kernel library records whether each entry was proposed
or searched. Each part is checked by the judges, tests and proofs named in
its section, and each claim below is stated at the strength its evidence
supports.

The published CLI has Linux x86_64 GNU and Apple-silicon macOS downloads,
listed in one signed `DOWNLOADS.sha256`. No Windows executable is published
for 2.7.0; the 2.6.0 Windows download keeps its 2.6.0 scope. See
[installation](INSTALLATION.md) for checksums and scope.

### 2.7 highlights

- **Machine-code synthesis.** For straight-line x86-64 and RV64I kernels over
  64-bit words, an LLM or another proposer supplies raw bytes, or a bounded
  search walks a declared instruction palette. A separate decoder and a
  full-word SMT check decide the declared property for every admitted input,
  and each counterexample is replayed concretely. Three profiles cover register words,
  flags and comparisons, and declared memory regions. Search skips
  candidates that footprint rules classify as never needed (checked on
  eighteen small cases, not proved in general); `realize` asks whether
  any cheaper program exists in the palette, and its "no program" answers
  hold for that palette and machine model only. A checked library keeps each
  kernel with its problem, bytes and cost and rechecks every entry. An
  optional second solver can confirm `equivalent` verdicts on the same formula
  as the first, so it does not check the instruction models or the encoding. A
  calling-convention gate checks kernels as leaf functions at stated evidence
  levels. The entries include seven LLM-proposed x86-64 kernels: signed
  saturating add and subtract, each at 22 bytes and 6 instructions or 25 bytes
  and 5 instructions, unsigned difference-or-zero at 11 bytes and 3
  instructions, an exact zero-byte mask at 30 bytes and 7 instructions, and
  packed unsigned 16-bit addition across four lanes at 42 bytes and 9
  instructions, the known construction of Warren, *Hacker's Delight*, 2nd
  edition (2013), section 2-18. See
  [machine-code synthesis](MACHINE_CODE_SYNTHESIS_27.md).
- **Full-width numbers.** Default-off `Value2`, codec2 and Schema2 carry
  `U256` and `I256` values. Verus proofs of the actual Rust bodies, under
  stated assumptions, cover comparison, construction, constants, conversions,
  checked addition, subtraction and negation, and the multiply and divide
  methods. Square roots, Schema2 refinement and full-width programs and
  applications remain open. See
  [full-width numeric foundations](NUMERIC_256_FOUNDATIONS_27.md).
- **Checked parsing.** Syntax certificates are accepted by a checker with
  Verus soundness contracts, and diagnostic-free lexing is proved to keep the
  original source tokens. Refinement from the parser to the native checker
  remains open.
- **ZAL.** The Python readers of outside ZAL JSON that the
  [changelog](../CHANGELOG.md) names keep every number's exact value or refuse
  it with a named reason; some readers in the optional category and relational
  profiles still use plain number parsing. Explained ontology classification,
  a finite semantic library, notation and Lenses, word-kernel profiles that
  lower controlled English to machine-code problems, and observation contracts
  are added. The optional relational profile's current files are compared with
  an independent oracle by `qualify.py`; an independent review of that
  comparison remains open. See [ZAL](zal/README.md).
- **Tools for agents and release checks.** `zeno-fcis guide list` has 41
  cards. A binding register lists every tracked source binding with the
  producer that rewrites it or the reason it has none. With `--keep-going` or
  `--resume`, the acceptance runner records a pass, fail and blocked inventory
  with one receipt per scenario, and a missing declared host prerequisite
  blocks a scenario instead of passing it.

### Upgrading from 2.6.0

**Breaking change for stores and adopted contracts.** A store's contract
identity ends with the evaluator digest, and the digest covers the release
version. A 2.7.0 build therefore refuses a store created by a 2.6.0 build of
the same contract with the named refusal `OtherRelease`, and writes nothing.
Keep such a store on its 2.6.0 build or start a new store. Contracts adopted
with 2.6.0 refuse to generate until `zeno-fcis contract refresh-receipts DIR`
runs once. Stores created by 2.4.0 applications remain upgradable. Until the
release-independent evaluator identity planned for 2.8 exists, every release
has this effect.

### Not in 2.7

The open P0 rows are native-checker refinement, worker isolation and
installed routing, durable effect authority, publication and fencing,
current-program subjects across consumers, release, platform and evidence
closure (which closes only with the release commit's recorded evidence), and
released 2.6.0 compatibility (see the break above). Also open:
machine-code frame, fault and ISA-refinement obligations, embedded execution,
performance comparisons and application integration; RV64I execution on
hardware; Schema2 refinement and full-width applications; the purity step in
generated applications; verified backup and restore; payload-carrying
variants in contracts; the Rust readers of ZAL JSON, planned for 2.8; and a
Windows executable.

## 2.6.0

ZenoFCIS 2.6.0 turns a checked contract into a running application and widens
what the contract judges can ask. The planned 2.5.1 work is included; there is
no separate 2.5.1 release.

People author the semantic layer: the requirements, design decisions and
semantic contracts, in plain language or ZAL, chosen from proposals and
reviewed. Much of the formal specification, code and documentation below that
layer is LLM-generated; the specification's meaning comes from the people who
review it, in a loop they oversee. Parts called synthesized
are produced by ZenoFCIS's own program synthesis, such as the shipped Rust
controllers from `synth` and the ZenoUI front ends. Other files are generated
by tools, such as contract sources, evaluator identities, lockfiles and
fixtures. Each part is checked by the judges, tests and proofs named in its
section, and each claim below is stated at the strength its evidence supports.

The published CLI has Linux x86_64, Windows x64 and Apple-silicon macOS
downloads. The Mac download includes a launcher fix with its own source pin;
the signed `v2.6.0` tag is unchanged. Windows does not support `synth verify`
in this release. See [installation](INSTALLATION.md) for checksums and scope.

### Highlights

- **Applications from contracts.** `zeno-fcis new DIR --contract project.zeno --app`
  builds the checked core, SQLite shell effects, an authenticated ingress
  server and a synthesized ZenoUI front end, with a source-bound app manifest.
  A generated application serves, commits, delivers outbox records, refuses
  unauthenticated requests and keeps its state across restarts. See
  [Build an app with ZenoFCIS](BUILD_AN_APP.md).
- **Keyed collections.** Contracts can hold maps with summaries, for example
  token balances and supply, checked by data independence over every
  admissible view of the named entries. Long histories restore by paged replay
  with bounded memory, and tampered, truncated, reordered or rolled-back
  exports are refused. The abstract reduction is proved in Lean for any map
  size and run length, conditional on premises the checker is designed to
  establish; the pure framing and write-back functions are proved in Verus;
  the production checker's correspondence to the Lean premises is tested, not
  proved. See [keyed collections](COLLECTIONS.md).
- **Shell effects.** A shell that commits publications, recovers from a lost
  reply and delivers outbox records runs unchanged against real storage, a
  deterministic faulty world or a recorded run. The abstract
  effect-reservation protocol is proved in Verus: at most one receiver effect
  per key under atomic deduplication, reservation coverage, retry refusal,
  first-veto rollback and replayed admission evidence. The production
  handlers' conformance is tested, not proved. See
  [shell effects](SHELL_EFFECTS.md) and [shell simulation](SHELL_SIMULATION.md).
- **New questions for contracts.** Two-run properties (does swapping two
  requests, or changing a private value, change what others see), exact
  distribution laws over uniform random bits, quantitative risk counts and
  reward extremes, recursive contract tables and table games with fairness,
  construction of a component from frozen requirements, and representation
  refinement. See [two-run properties](TWO_RUN_PROPERTIES.md),
  [distribution laws](DISTRIBUTION_LAWS.md),
  [quantitative risk](QUANTITATIVE_RISK.md),
  [contract tables](CONTRACT_TABLES.md), [table games](TABLE_GAMES.md) and
  [construction](CONSTRUCTION.md).
- **Arithmetic.** Unsigned 128-bit multiplication and division and checked
  casts are admitted. The scalar arithmetic is proved in Verus to meet an
  integer specification. The six shipped synthesized Rust controllers are
  proved, by translation validation with a trusted grammar decoder, to compute
  what the verified evaluator computes (metered refusals excluded); later
  `synth` output is covered only when it passes the same validation.
  Applications generated with `new --contract` run the verified evaluator.
  Python and JavaScript emission is tested, not proved.
- **ZenoDEX Spot linked to its program.** A Verus proof shows that each
  accepting branch of Spot's compiled decision program meets the integer step
  contract used by its Lean round-trip theorems, for every input in the
  declared domains. The proof runs on the library's evaluator specification;
  the executable evaluator's conformance rests on the library's own Verus
  gates. This proof has not had an independent review grade.
- **ZAL.** Behaviour written in ZAL now covers integer transitions, effects
  signatures, lowering and refinement checks, coverage, and why-not and
  what-if explanations. The temporal ladder is an experimental presentation and
  lowering profile. The withdrawal pilot's bounded claim is checked
  exhaustively over finite histories, and its unbounded claim is
  kernel-checked in Lean under the stated fairness. See [ZAL](zal/README.md).
- **Symbolic review.** Above the exhaustive cap, law checking needs two
  agreeing pinned solvers and replays every counterexample natively; it now
  covers guarded observations whose values have different kinds, for laws
  produced by the compiler.
- **Agent-facing contracts.** Every verdict command follows one
  [exit contract](CLI_REFERENCE.md#exit-codes), and 29 guide cards state exact
  commands, outputs and limits (`zeno-fcis guide list`).
- **Laws found by mutation testing.** Release testing used evolutionary
  mutation testing to search for edits that change documented behaviour yet
  pass review. The order-book example and seven demonstration examples gained
  laws for the gaps it found; each example's own documented results are
  unchanged.

### Verified specification changes

Three intended extensions change the meaning of verified specifications:
unsigned 128-bit multiplication and division with checked casts; enum values
without payloads as decision inputs; and laws scoped to one rejection reason.
Every literal requires and ensures clause is unchanged. The evaluator identity
is regenerated by its producer accordingly.

### Upgrading from 2.5.0

**Breaking change for stores.** A store records the evaluator identity, and
2.6.0 changes the evaluator. A 2.6.0 build therefore refuses a store created
by a 2.5.0 build of the same contract ("belongs to a different contract"),
for `--audit` and `--upgrade` alike, and writes nothing. Keep such a store on
the 2.5.0 build that created it, or start a new store under 2.6.0. Upgrading
2.5.0 stores is planned for a later release. Stores created by 2.4.0
applications remain upgradable, as described below.

Contracts adopted under 2.5.0 refuse to generate until
`zeno-fcis contract refresh-receipts DIR` runs once. It checks every adoption
again with the current checker and refuses, writing nothing, if anything but
the checker identity in a receipt would change. Scripts that relied on exit 0
for a refutation must follow the [exit contract](CLI_REFERENCE.md#exit-codes).

### Not in 2.6

Production refinement of the effect handlers, collection checking at
realistic widths, one atomic transaction across the pool, the zUSD vault and
the oracle, and the judges' economic mount of native zUSD (256-bit and ordered
state) are planned for 2.7. Plans change; a planned item is a direction, not a
promise. The sections below give each feature's exact scope and evidence.

## Symbolic review scope

Symbolic contract review supports guarded observations whose active and
default values have different kinds. Its scope is compiler-produced laws,
including the compiler's conversion of unsigned delivery counts to signed
integers before typed comparisons (SCOPE-001). An arbitrary hand-built law
instruction array can disagree with native evaluation when it compares a raw
unsigned count with a signed literal. The bounded checks and solver results
do not establish a general symbolic-to-native refinement theorem.

Unsupported encodings and exhaustion of the 63-split limit leave review and
lemma questions UNKNOWN, exit 2. An invalid lemma formula still exits 65.
The account-lockout app-factory route remains unqualified pending performance
validation. See [symbolic checks](SYMBOLIC_CHECKS.md) for evidence boundaries.

## Verdict exit codes

Verdict commands now follow the [shared exit contract](CLI_REFERENCE.md#exit-codes).
Negative yes/no `contract probe` answers, question disagreements, wrong or
refused teach-back rules, unequal `loop meaning` results, requirements-only
`no-completion`, trace-game counterexamples and exhausted controller classes,
ZAL `diff` differences and `why-not` failures now exit 1. `counterexample`
also exits 1 when its replay refutes the claim. Vacuous teach-back rules,
unresolved requirements-only and learning questions, incomparable ZAL diffs,
unfinished or unsupported ZAL checks, and replayed UNKNOWN game diagnostics
exit 2. Existing usage and input-error codes are retained.

Scripts relying on exit 0 for a refutation must change. Read the packet for
its declared domain and evidence scope; the underlying decisions, witnesses
and verification obligations are unchanged. Loop source fingerprints refresh
when their exit adapters change; older source-bound reports need regeneration.
Background: IEEE and The Open Group, *POSIX.1-2024*, Shell Command Language,
2024, defines shell exit status conventions; this release consistently maps
the existing finite verdicts into that interface.

## The app factory

`zeno-fcis new DIR --contract project.zeno --app` combines the checked core,
SQLite shell effects, authenticated Rust ingress and a ZenoUI front end
synthesized from its descriptor. The explicit offline Python build checks the finite UI
domain and binds tools and output assets into an app manifest. The browser
retains an unresolved request's original bytes and key for recovery after
restart. See [Build an app with ZenoFCIS](BUILD_AN_APP.md) for the journey,
formal model, deployment configuration and scope.

Browser users sign in through a credential form before commands appear.
The credential remains in private transport memory, outside assets, URLs
and browser storage. Every state, preview and command request authenticates
again; reload requires sign-in before original-key recovery. Empty and wrong
credentials leave a visible refusal and offer no commands.

Withdrawal, inventory and wide-counter fixtures exercise HTTP, durable
publication, refusal and original-key replay. The wide counter has an empty
outbox. The socket-free transport supplies no TCP or browser evidence;
host checks and release acceptance remain separate.

### Indexed branch proposals

The program-search library adds an opt-in indexed branch proposer, disabled
by default. `zeno-fcis optimize --indexed-branches` tries it after the ordinary
search and retains the better checked result. It proposes; the exact check
accepts. Index memory and work consume the existing budgets; a budget stop
provides no candidate. The bounded fragment is not a program optimality claim.

## Restored 2.4.0 adoption upgrades

Upgrades of contracts adopted with the released ZenoFCIS 2.4.0 CLI are
restored. Generation rechecks the unchanged declarations, canonical policies
and retained receipts. The copied released evaluator verifies the original
store history, including non-genesis states and pending deliveries. An
explicit version 1 to version 2 upgrade checks the current state laws and
carries the store forward without changing pending delivery IDs. Every later decision uses the current
evaluator.

This compatibility route covers the 2.4.0 release only. Keep its retained
policies, receipts and digests unchanged; an edited superseded version still
refuses. The replay of retained 2.4.0 receipts runs outside the shared
equivalence checker and its Verus proof; it is tested, not proved, and a
source guard pins it to released-receipt replay. See [contract adoption and store upgrades](CLI_REFERENCE.md#contract-adoption-and-store-upgrades).

## 2.5.0

Code is LLM-generated or synthesized;
acceptance depends on the stated check, domain and assumptions. The
[installation guide](INSTALLATION.md) describes how to verify the
[published Linux assets](https://github.com/TheDarkLightX/ZenoFCIS/releases/tag/v2.5.0).

## The 2.5 breaking change

ZenoFCIS 2.5 changed the integer encoding. Contracts adopted with ZenoFCIS
2.4.x, their i64 transform receipts, and stores created by 2.4 applications
are incompatible with 2.5. Use the ZenoFCIS 2.4.0 CLI and matching 2.4
runtime for those applications and stores.

To start a separate 2.5 lineage, return to the original pre-adoption
declarations and rules, check the candidate with the 2.5 CLI, and use
`contract adopt` under 2.5 with the new receipt. Start a new store;
re-adoption does not migrate a 2.4 store. Keep the retained policies,
digests and receipts unchanged. The 2.4.0 compatibility route above restores
upgrades in 2.6.

## Optimizer, contract review and templates

The optimizer now distinguishes an unsupported instruction from a completed
search that found no improvement. It names the instruction and suggests the
next step. A search stopped by its limits reports `inconclusive` unless a
checked improvement was already found. CLI help and the agent guide explain
when to optimize, check a supplied replacement, or use a resumable loop.
Structured command discovery exposes the same workflow guidance to MCP agents.
The limit flag includes runs stopped before their first phase. Resumed sessions
label completed historical settlements separately from incomplete checks;
retaining a settlement does not mean it was freshly replayed. A dropped
historical counterexample is marked unreplayed. Requirement questions no longer
copy a rejecting branch's state updates onto an Accept alternative, and mark
unsupported answer classes explicitly. False proposed laws count toward their
applicability totals, so a false law is not mistaken for an inactive one.

`contract review --gaps` now considers each reason only in its declared
Reject or CommittedFailure class. The durable-counter and prepared-counter
templates replace an always-true rejection law with their actual rejection
conditions, so new projects pass `check --require-substantive`.

Two small Verus harness obligations cover the production status classifier
and class-specific decision enumeration. They do not prove the whole search,
compiler or review command. Template behavior is checked over the complete
finite input domains, separately from those proofs.

## Arithmetic loops

**Tested and finite checked.** Arithmetic expressions now reach the normal
loop doors, exact full-domain transform checks, receipt replay and point
evaluation through the signed 128-bit route. Proposers still supply no
acceptance or publication authority. A finite check establishes agreement
only over its complete declared domain; a stopped check is inconclusive.

## Containment and CPU budgets

**Tested.** The portable POSIX containment route has explicit backend
selection alongside the systemd route. Supported profiles and prerequisites
are described in the [CLI reference](CLI_REFERENCE.md). Backend selection does
not silently substitute a weaker backend when the selected one is unavailable.
Linux runtime checks establish the observed containment behavior; the backend
name alone does not qualify another operating system or arbitrary executable.

Stage limits measure CPU time, with conservative FINISH uncertainty and a
separate wall backstop. POSIX requests below the counter's FINISH uncertainty
are refused before START: at HZ=100, 18 and 19 ms refuse, while 20 ms is
admissible subject to the unchanged FINISH checks. An unreplayed session has
no trusted incumbent; its inconclusive report preserves durable charges and
has an empty current-invocation attempts list. Systemd's counter policy and
hard resource caps are unchanged.

**Known limits.** Under extreme concurrent filesystem I/O a contained capture
may stop inconclusive; it fails closed. Host-dependent systemd paths need a
host with a user manager. A refusal is no verdict and grants no authority.
On a shared host, another local user can create the POSIX backend's fixed
evidence directory, `/tmp/zeno-fcis-containment-<uid>`, first; contained
commands are then refused until it is removed, which fails closed. If the
caller is killed during a contained POSIX run, the guardian can exit with
code 101 instead of its refusal code after cleanup; only the exit code
differs. Both remain known issues.

## Arithmetic and specifications

**Tested and finite checked.** The main scalar route uses checked signed
128-bit arithmetic, including the signed minimum. Explicit signed fused floor
division preserves the exact product until the final fit check. Units and
scales are checked before erasure; explicit target scales and bounded rounded
chains retain prefix rounding and refusal semantics. The quantity-enabled
route caps dependent chains at 16 steps; historical policy/2 compatibility
remains separately checked. Native regression, independent arithmetic and
semantic mutation controls cover their declared cases, not every program.

**Proved in the reviewed proof profiles.** The arithmetic repair restores the
signed-floor quotient/remainder argument and division projection, extends the
assembly term proof with the signed-floor operation, and brings the retained
verification workspace into line with 128-bit scalars. These are Verus proofs
under their reviewed specifications, pinned verifier, solver, translation and
erasure assumptions. The pinned Verus profiles are run on the release source
as part of release qualification.
They are distinct from Lean kernel-checked results and from solver-attested
queries, and do not prove the whole compiler, runtime or application shell.

## Spot pool

ZenoDEX Spot: for any group of accounts and any number of operations, rounding gains stay below one atom per asset per account. This is kernel-checked in Lean for the pool's contract model. The Rust implementation is checked against that contract exhaustively on bounded domains and by replay. A machine-checked refinement from the Rust code to the model, and a no-profitable-round-trip theorem, remain future work.

The Lean Spot theorems for the rational contract model are classical because core `Rat` operations in Lean 4.30 depend on `Classical.choice`.

## Knowledge snapshots

**Tested.** A knowledge invocation freezes the selected external files into a
bounded snapshot, binds their bytes to its identity and refuses inconsistent
or incomplete acquisition. Configuration precedence remains explicit, and
retries cannot silently change the invocation's knowledge. Retrieved facts
and proposed plans remain advisory; a snapshot does not authenticate facts,
establish owner intent or authorize a decision.

## Qualification tools

**Tested tooling.** Qualification tools add
bounded worker scheduling, deterministic source identities and separate
source policies for approved test-only changes. Offline replay and planted
controls check those tools within their stated scope. These changes are
intended to shorten qualification; no end-to-end speedup has been measured
for this release. A missing, timed-out or stale check never counts as a pass.

The checked program API and private publication boundary remain in force.
Canonical formats keep their own versioned identifiers. Tests, finite checks,
solver-attested results, kernel-checked theorems and proofs under a tool's
trusted base describe different evidence; none alone establishes release,
deployment or external-effect authority.

---

## Historical 2.4.0 source and qualification

The 2.4.0 notes below describe the changes recorded
in the [changelog](../CHANGELOG.md#240---2026-10-15). Final source qualification,
hosted checks, packaging, signing and publication remain separate gates; these
notes do not claim those gates have passed. Published downloads must be checked
against their signed checksum list as the [installation guide](INSTALLATION.md)
describes.

## Arithmetic and execution

- Authored rules gain checked scalar multiplication, floor/ceiling division,
  fused mul-div and exact product comparisons, with explicit arithmetic
  profiles and refusal boundaries. Narrow and fused operations remain distinct.
- The Spot arithmetic pilot covers fee splits, bounded exact-in swaps,
  liquidity burns and closed graph bounds. It does not establish business
  acceptance, authorization or correctness of arbitrary histories.
- Four closed evaluator adapters are inlined. Earlier paired measurements on
  one serial workload do not establish a release-wide performance improvement.
- Parallel checker containment follows the caller's CPU policy and runtime
  ceiling. Failed offline runs publish no receipt; retained loop receipts
  remain replay-checked history.

## Search, dialogue and knowledge

- `zeno-fcis-program-search` proposes smaller finite decision programs under
  explicit budgets. `transform check` and matched receipt replay decide
  equivalence; the search itself supplies no adoption or publication authority.
- The bounded loop adds expression candidates, sketch completion, family fits,
  transfer, meaning keys, teach-back and decomposition. `loop pipeline`,
  `loop strategy` and `loop rules` add guarded completion, repair, strategy
  selection and rewrite proposals. Family claims hold only on checked instances.
- `loop question --specification` searches finite sketch meanings without an
  existing core. Counts, minimax partitions and conflicts are relative to that
  grammar and domain. A budget stop is inconclusive and spends no attempt.
- `loop learn --spec FILE` searches the declared checked vocabulary. Native
  reference completion and `loop capture` require complete finite capture,
  exact checking and receipt replay. Example agreement alone is a proposal;
  unsupported containment and incomplete work remain unqualified.
- Structured usage knowledge, bounded stratified Datalog and typed strategy
  plans remain advisory. Explicit `--kb PATH` values override `ZENO_FCIS_KB`;
  without `--kb`, that environment variable supplies an OS-separated path
  list. With neither configured, the neutral compiled example is used. Private
  knowledge and evidence remain outside source and release packages.

## Contract judges and composition

- `contract review --gaps`, `profile`, `lemma`, `scenario` and `probe` expose
  specification ambiguity, state behavior and counterexamples over declared
  finite domains. Malformed inputs and exhausted budgets cannot become passes.
- `contract check-composition` adds the composed-domain `/3` profile: merge-order
  joint steps and bounded local, assumption and coupling obligations. The
  induction argument is documented, not machine-checked.
- `loop decompose --compose` compares the composition checker's joint step
  with the core over every declared input. This no-outbox profile refuses
  source channels or deliveries with `compose-core-deliveries-unsupported`.
  Bounds obligations alone do not establish behavioral equivalence.

The component catalog’s declared laws do not fully specify its decisions. Finite-domain contract-judge runs across all 77 supported instances (107,518 input tuples) found 0 decisions uniquely determined by those laws; in every instance the laws also admitted a core that rejects every request. All 77 declared state laws were inductive over their respective finite domains. These invariant checks establish bounded state preservation, while acceptance conditions and rejection reasons still require additional specification and behavior examples. Mutant results cover only the finite mutation catalog, and these advisory checks provide neither a general proof nor release qualification.

## Platforms, storage and compatibility

- The release set requires Linux x86_64 GNU (glibc 2.39 or later) and Apple
  silicon macOS executables, each with its own build, custody and installed
  binary checks. Linux containment and `synth verify` execution remain
  unavailable on macOS (exit 2); the macOS binary is ad-hoc signed, not notarized.
- SQLite uses `synchronous=EXTRA`; Apple builds also use `fullfsync`. Durability
  against power loss still depends on the drive. The OCaml scalar consumer
  joins the acceptance portfolio.
- The checked program and private publication boundary introduced in 2.3.0
  remains the supported V2 route. Canonical protocol identifiers are versioned
  independently. Historical fixtures and qualification counts below keep
  their original subjects and are not 2.4.0 qualification evidence.

## Historical 2.3.0 source and qualification

ZenoFCIS 2.3.0 introduced the first stable V2 source line. It combines the
V2.2 and V2.3 source line into one version, with no separate stable 2.2.0
release. V2 deliberately changes the 1.1.0 API. These
notes describe the release's source changes and locally observed checks. They
do not themselves claim final acceptance or hosted platform qualification;
each published artifact's qualification belongs to its release workflow run,
and the signed `DOWNLOADS.sha256` lists the published assets. The earlier
prereleases retain their [candidate records](RELEASE_CANDIDATES.md).

An application declares its original schema, decision program, reasons,
channels and laws as data. The library admits the inputs, computes the
decision and resource use, checks every applicable declared law, and issues
a private publication capability only for a committing outcome. Applications
cannot replace this route with decision or law callbacks, caller-reported
usage or caller-built publications. Specification, search and evidence tools
grant no publication authority.

### Library and contract specification

- The crate root and prelude use the checked program API. `bind_catalog` and
  `bind_program` admit declarations; `Program::publish` evaluates original
  state, command and supplied context with a library-owned eight-resource
  meter. Genesis and publication replay use the same checked route. See the
  [API migration guide](V2_PROGRAM_API_MIGRATION.md).
- `generate contract` binds the schema, Rust declarations and encoded policy
  before writing them. `new --contract` generates an operational application
  bound to a matching ZenoFCIS source tree. The compiler's functional core
  is in `zeno-fcis-contract`; its supported API is `checked_composition` and
  `ContractError`.
- `contract review` compares supplied decision examples with exhaustive
  decisions within its tuple cap, or a documented boundary set for larger
  domains. Mutant witnesses and law-refusal findings are advisory.
  `contract draft` records labels and their provenance as supplied assumptions.
- `contract diff` uses the store's comparison functions for program
  successors and renames. A structural classification does not establish
  behavioural equivalence. `contract adopt` preserves JSON layout and
  escaped key spellings, including compact and CRLF rule files.
- Library numeric descriptors support checked signed and unsigned 128-bit
  arithmetic and whole declared compound values. Nested field selection and
  a numeric CLI specification or lineage-upgrade route are unsupported. CLI
  contracts support up to 4,096 nodes, 64 inputs and 64 outputs with checked
  signed 64-bit expressions. See [wide values](WIDE_VALUE_EXECUTION.md).

### Durable stores and migrations

The schema-10 SQLite store checks identity, freshness and the complete
database schema inside a transaction. Opening a lineage replays its history;
upgrades are recorded as chained, replayable steps. An unexpected schema
object, including a user trigger, is refused.

Program successors require the store to re-establish all five admission
premises, including exhaustive program comparison. Data migrations require
forward simulation over every law-satisfying old state within the declared
domain cap. Rule changes require the new state laws and declared inductive
claims to hold on the current state. Migration checks run again during
generation, upgrade and audit.

`migration/2` adds closed-expression field splits through the checked
evaluator, total injective payload maps, and explicit drops of state fields
the old contract never reads. Forward simulation must confirm the mapping.
The existing carry, rename, default and table-split forms remain available.

Generated applications provide `init`, `submit`, `decide`, `state`,
`history`, `pending`, `deliver` and `version`. Delivery preserves original
IDs and canonical payloads across upgrades. Its consuming-token lifecycle
enforces acknowledgement order; external transport is at least once and
needs receiver idempotency for one effect. A worker's success report is
trusted shell input. Crash-injection hooks are disabled by default behind a
dedicated test feature.

The store sets `synchronous=EXTRA` on every platform to sync the
rollback-journal deletion at commit. Apple builds also enable `fullfsync`
for SQLite file syncs. Power-loss durability still depends on the drive
honouring the requested syncs.

### Equivalence and bounded search

`transform check` compares outputs and exact failure classes on every tuple
of the declared finite domain under eager semantics. `transform replay`
reproduces the receipt. `optimize` and `loop` propose candidates; acceptance
requires the checker result. Search establishes no optimality or convergence.

Loop sessions default to `checked-i64-v1`, scale work ceilings with the
original program, and use `zeno-fcis/checker-work/4`. Earlier work-policy
sessions must be reopened. Repeatable `loop run --seed` inputs are ordinary
checked proposals with no model call. Equivalent review mutants can be
exported with `contract review --mutant-programs`.

`loop` and `transform check --offline-parallel` require Linux cgroup v2,
memory and pids controllers, and a running systemd user manager. Checker
children have a 64 MiB memory cap, zero swap, 64 tasks and bounded inherited
CPU policy. Operational failure is inconclusive; a failed offline run writes
no receipt. Serial checks, replay and ordinary library use do not require
this runtime.

Canonical serialization uses fixed 16-byte words, reserves its encoded size
and appends byte slices in bulk; legacy numeric projection reserves output
space. No release-wide speedup is asserted. `transform`, `optimize` and
`loop` retain their 256-node and 16-output bound. Enumeration defaults to
10^8 tuples; contract review and migration admission default to 2^20.

### Certificates, composition and integrations

`transform check-certificates` and `replay-certificates` support declared
domains beyond enumeration for quantifier-free Boolean and linear integer
reasoning over eager checked-i64 programs. Every difference query needs a
complete Alethe certificate accepted by the pinned Carcara checker. The
scalar query refinement covers eager node evaluation, ordered outputs and
refusals, Boolean encoding and a nonbinding Step limit under its named
trusted base. Certificate receipts grant no adoption or publication
authority; adoption still needs the exhaustive transform receipt.

Solver-only symbolic results and inductive claim steps are attested by
their tools. Counterexamples count only after runtime replay. The normal
CLI's `prove --backend lean` returns `UnsupportedMode`; these results do
not become Lean kernel-checked evidence. See
[symbolic checks](SYMBOLIC_CHECKS.md) and
[inductive claims](INDUCTIVE_CLAIMS.md).

`contract check-composition` checks finite leaves and interface implications
without enumerating the joint product, and validates a generated aggregate
against those leaves. The safety theorem is over the abstract evaluator
specification. Exhaustive local/StateFact/interface tables, assumption
discharge, aggregate validation, interval and meter checks, and the link to
actual Authority decisions form its tested trusted base. The validator's
Rust implementation is not proved. A command selects one leaf, with peer
views from the same pre-state. Conditional histories require checked genesis
and the stated outer assumptions; outer guarantees discharge nothing.
There is no composed publication capability or theorem of liveness,
fairness, traces, delivery, continuous dynamics, asynchronous or shared-write
coupling.

Six added application templates cover account lockout, order fulfillment,
inventory reservation, compliance, withdrawal queues and treasury controls.
Local checks of ten finite component families covered 77 closed parameter
instances and 107,518 raw transition inputs. Each of 17 planted law mutants
produced one law-refusal finding. Certificate issuance and replay passed for
all ten families; the accompanying tamper qualification passed. A stored
certificate identifies evidence; replay supports only its declared closed
finite scope.

Six coupled applications passed full-domain checks over 373,056 configured
input tuples and 180 unignored, unfiltered native tests. Those tests include
53 named fault controls. Separate warehouse reviews found five law refusals
and caught a destination substitution through complete outbox comparison.
Finite checks, native tests and certificate replays overlap; these totals
are not additive and establish no formal family theorem.

The optional [Tau kit](TAU_KIT.md) requires paired SMT agreement for each
exported query and refuses incomplete or disagreeing runs. Agreement is
attested, with no whole-domain Tau or kernel-proof inference. Local native
checks covered 262,144 allowance-ledger inputs and 20,480 spend-approval
inputs. Separate Tau/SMT runs corroborated 150 positive allowance queries
and rejected 10 planted controls (160 pairs), then corroborated 373 positive
spend queries and rejected six controls (379 pairs). Every positive Tau `T`
was paired with SMT `unsat`, and every control `F` with SMT `sat`; neither
run reported disagreement, `UNKNOWN` or failure. These query results grant
no authority and do not authenticate supplied authorization or context.

The OCaml consumer is a client of the generated Rust application; Rust retains
decisions, laws and storage. ZAL remains an optional finite-model specification
prototype, outside the released API; supplied labels and scripted review
are not human approval or authenticated authorization.

### Observed assurance scope

Installed Verus profiles currently record the following positive inventory
snapshots. Whole-crate counts include shared dependencies; rows and
whole/restricted counts must not be summed as independent proofs. Remaining
qualification gates and their controls are separate from these inventories.

| Profile scope | Whole-crate snapshot | Selected scope |
| --- | ---: | --- |
| Shared execution dependency closure | 1,161 | Selected bodies vary by profile |
| Checker | 1,282 | 688 selected Exec bodies |
| Scalar query | 1,325 | 688 selected Exec bodies |
| Checked assembly | 1,188 | 27 restricted obligations; zero selected Exec bodies |

The scalar query qualification passed 43 native tests and two targeted fault
controls. Those controls do not claim whole-negative qualification. Local
Linux preparation checks passed 148 SQLite tests with zero ignored tests;
the OCaml consumer passed 24 native negative cases and two overflow controls.
A local compliance-gateway synthesis replay checked 2,880 inputs for each of
Rust, Python and JavaScript. Emitted-source conformance applies only to the
exact artifact and target verified by `synth verify`.

These observations do not establish final acceptance or hosted results.
Verus relies on the reviewed specifications, translation and erasure,
pinned vstd/Z3, Rust compilers, allocation and platform assumptions. The
production SQLite shell, operating system, hardware and external receivers
remain trusted. Crash and parity checks are tests, with no whole-shell or
end-to-end theorem. No check establishes that supplied laws, labels or
examples capture human intent. Supplied principals, authorization, time and
context are application inputs; ZenoFCIS does not authenticate them.

### Platforms and upgrading

The initial 2.5.0 publication was Linux-only. The platform information in
this historical section describes that release; see [installation](INSTALLATION.md)
for the current 2.6.0 downloads.

The release process publishes a binary for each of these targets only after
its platform qualification, installation and release-custody checks pass:

| Target | Requirements and qualification boundary |
| --- | --- |
| Linux x86_64 GNU | glibc 2.39 floor; qualification belongs to the completed matching Linux host run |
| macOS on Apple silicon | `aarch64-apple-darwin`; minimum-version metadata is macOS 11.0; qualification belongs to the completed macOS 15 arm64 run, not every macOS version |

The 2.5.0 release did not include a Windows or Intel macOS binary. Its
Linux-only containment and emitted-code execution for `synth verify` were not
qualified on macOS. A configured workflow or minimum-version field does not establish
a qualified host, published executable, notarization or verified download
signature. Follow the [installation guide](INSTALLATION.md) and the actual
release record for available assets and their verification.

Source and generated applications use Rust `1.97.1` and a matching source
tree; an installed CLI needs `new --source`. V2.3 identities are refreshed
and source-bound. Retain matching source and binary records instead of
assuming earlier candidate receipts or stores are interchangeable.

From 1.1.0, the checked API replaces native transition callbacks,
caller-built meters, application law engines and public candidate sealing.
V1 data/evidence tools are under `zeno_fcis::legacy`; `Value::Bool(true)`
becomes `Value::boolean(true)` and `TransitionDecision` becomes
`PublicationOutcome`. Older databases are not migrated implicitly. See the
[migration guide](V2_PROGRAM_API_MIGRATION.md) for the exact source changes.

The security policy supports the 2.3.x line and supersedes 1.1.x and 1.0.x;
candidates are unsupported. [`SECURITY.md`](../SECURITY.md) states the policy
and the private reporting route.
