# Inductive claims

The mathematical induction argument and original regression ledger below are
retained. Public `evaluate_invariant`, callback observers, and caller-reported
law verdicts have been retired. Their original executable implementations and
template tests live only in the nonpublished verification oracle. Normal V2
authority must bind complete declarations and have the library check genesis,
schemas, and every applicable law; a model diagnostic cannot authorize a
transition. `invariant_at` remains a pure specification transformation.

## Purpose

Every other claim is proved over observations that nothing constrains. Such a
proof holds for every system alike and says nothing about a particular
application (see [law and claim substance](CLAIM_SUBSTANCE.md)). A property
over the full integer range of an application's state therefore had no proof
route, and neither did any property of an LLM-generated program.

An inductive claim uses the application's laws as its model of how the state
can change. The authority refuses every decision that breaks a law enforced on
it, so the laws enforced on accepts and on committed failures bound every
transition the application can commit, whether its program is LLM-generated or
synthesized. An invariant whose induction step holds relative to those laws
holds on every state the application commits, provided the application checks
the base case and observes every value the invariant reads.

A solver's `unsat` for the step is Attested, not Proved: its proof text is not
independently checked. See [design record 0003](adr/0003-epistemic-status.md).

## Syntax

```text
claim ID name BACKEND inductive [assume [LAW, ...]] [accept [LAW, ...]] [failure [LAW, ...]] = INVARIANT;
```

- `INVARIANT` is a relational formula that reads only `pre.` state paths, which
  here stand for "the state".
- The three groups are optional, but must name at least one law in total, and
  must appear in the order shown. Each law is named once, and must be declared
  in the project:
  - `assume` lists laws enforced on every committing decision;
  - `accept` lists laws enforced on accepts;
  - `failure` lists laws enforced on committed failures.
- `BACKEND` is `cvc5`, `z3`, `lean`, or `all`. Lean supports the restricted
  linear fragment described below.

The groups follow the decision scopes in the law manifest. A state invariant
is usually scoped to every committing decision, an action law to accepts, and
a failure law to committed failures. Every template uses this pattern.

The claim and its three groups are part of the canonical project bytes. A
project without inductive claims encodes exactly as before.

Example, from the durable-counter template:

```text
claim 600 counters_never_negative all inductive accept [501] failure [502] = pre.100.110 >= 0 && pre.100.111 >= 0;
```

## What is checked, and where

The argument has three parts. The SMT route checks only the first, through
normal export and private data-only replay. Parts two and three describe the
original reference contract preserved privately; their callback APIs are no
longer normal application interfaces.

1. **The step**, exported to SMT by `export_inductive_smt`. It asks for an
   assignment to every observed `pre.`, `post.`, `command.`, and `context.`
   value, each within the i128 range, together with a decision kind (1 for an
   accept, 2 for a committed failure) when the claim names per-kind laws. The
   assignment must make each of these true:
   - every law in `assume`;
   - every law in `accept` when the kind is 1, and every law in `failure` when
     the kind is 2;
   - the invariant over `pre.`;
   - the invariant restated over `post.` (`invariant_at`), *not* true.

   Each observed value whose type is enumerated, bool, or an `int` with a
   declared range is also asserted to lie in its declared domain
   (`declared_domain`): its variants' IDs, 0 and 1, or the range. The
   authority refuses anything else, so this excludes only inputs the
   application never decides. An `int` without a declared range gets its
   bounds from `build.rs`, which `project.zeno` does not see, so the step
   assumes only the i128 range for it.

   An unsatisfiable answer means that no transition the assumed laws admit,
   over declared values, leaves the invariant.
2. **The base case and the observer**, checked by the application.
   `evaluate_invariant` must return `EvalOutcome::True` on the exact genesis
   state, as the law checker's own observer sees it. That observer must also
   read every path the invariant reads (`claim_paths`), so that the invariant
   has a value on every state the application commits. It is not enough to
   build a complete observation by hand for the test.
3. **The assumptions**, checked by the application.
   `LawManifest::check_step_assumptions` must accept the claim's three groups,
   mapped to the manifest's identifiers. It refuses a law the manifest does
   not define, and a law whose scope does not cover every decision of the kind
   the claim assumes it on. Assuming an accept-only law in `assume` is refused,
   for example.

   A law may also declare its scope in `project.zeno` (`law 501 name on
   accept = ...`). Elaboration then refuses a claim that assumes that law on
   decisions its declared scope does not cover, before any solver runs. A
   declared scope says what the manifest should enforce, and
   `LawManifest::check_declared_scopes` checks that it does. If the
   application runs that check before building its authority, and every law
   a claim assumes declares its scope, elaboration's check establishes what
   `check_step_assumptions` checks. Otherwise the application must run
   `check_step_assumptions`. Every template declares its law scopes, runs
   `check_declared_scopes` in `authority()`, and keeps its
   `check_step_assumptions` test.

The durable-counter template's `tests/induction.rs` runs all of these checks
against a real shell, its law checker's observer, and its manifest. Its law
checker observes the state before and after a decision through one function,
`state_observations`, so assumption (f) holds by construction.

## Why it is sound

Suppose all of the following hold:
- (a) the step is unsatisfiable;
- (b) the base case passes;
- (c) the assumption check passes; or every law the claim assumes declares
  its scope, and the application checks its manifest against the declared
  scopes before building its authority;
- (d) the authority enforces its manifest: a decision commits only if every
  law whose scope covers its kind is reported satisfied;
- (e) the application's law checker reports a formula law satisfied only when
  the formula evaluates to true on the transition's observations, which is how
  every template's checker works;
- (f) the application observes the state before and after a step through the
  same projection paths;
- (h) that observer reads every path the invariant reads, on every state the
  application commits, and evaluating the invariant on an observed state stays
  within the evaluation limits. Otherwise the invariant has no value on some
  committed state. A partial observer could pass the base case and the
  assumption check, and still give `MissingProjection` later.
- (g) the law checker observes an enumerated field as its variant ID, a bool
  as 0 or 1, and an integer as its value, and every value it observes is
  admissible under the authority's schema. That schema refuses undeclared
  variants and integers outside their bounds, and a ranged `int` type's bounds
  are its declared range, because schema lowering takes them from
  `project.zeno` and refuses a binding that states others. The authority
  checks admissibility itself, against its own catalog's schema:
  - the pre-state, command and context when it admits an invocation, before
    the decision program executes;
  - the initial state at genesis;
  - the pre-state and post-state of every transition before it can commit.

  The templates' conformance tests, which read fields by numeric ID, check
  the observation binding.

Then every state the application commits, as its law checker observes it,
satisfies the invariant. The argument is by induction over the committed
history:
- genesis satisfies it, by (b), (f), and (h);
- a rejection leaves the state unchanged;
- an accept, or a committed failure, satisfies every law assumed for its kind,
  by (c), (d), and (e). Its pre-state satisfies the invariant by the induction
  hypothesis, so its post-state does too, by (a).

**Arithmetic.** Evaluation is strict. An overflow, a division by zero, or an
inexact exact division anywhere in a formula makes the formula have no value,
and the law checker then does not report the law satisfied. So on a committed
transition, every assumed law was defined and true. The step therefore asserts
each law as "defined and true" on its own, and asserts that the invariant over
`post.` is not "defined and true". An undefined subterm is never hidden inside
a larger implication.

## Results

| Result | Meaning |
| --- | --- |
| `ProposedUnsat` (CVC5) | The step holds, attested by the solver's `unsat`. Its proof text is not checked. As for every solver result, `prove` exits 2. |
| `Blocked(UnsupportedEvidence)` (Z3) | Z3 answered `unsat`. Z3 gives no proof object, so it is not retained as evidence. |
| `KernelChecked` (Lean) | The restricted fragment's step and conditional finite-history theorem passed the pinned kernel and exact axiom admission. `prove` exits 0. Runtime premises still apply. |
| `Refuted` | A replayed transition satisfies the assumed laws and leaves the invariant. |
| `Undefined(reason)` | A replayed transition satisfies the assumed laws, and the invariant over `post.` has no value there. |

A counterexample is replayed through private closed model diagnostics before it is
reported. The model is confirmed only when all of these hold:
- every observed value is present, and within its declared domain;
- every law assumed for the model's decision kind evaluates to true;
- the invariant over `pre.` evaluates to true;
- the invariant over `post.` does not.

Any other model is `ModelReplayFailed`, never a verdict. The retained
`counterexample.json` includes `zeno_decision_kind` when the step is split.

A counterexample to induction may start in a state the application never
reaches. The scope line says so, and the remedy is to strengthen the invariant
or assume more laws.

## Worked examples

From the tests and from checks on scratch copies with the pinned CVC5 1.3.3
and Z3 4.16.0, all run on 2026-09-24:

- A counter whose accept law is `post == pre + amount` and whose every-commit
  law bounds `0 <= amount <= 2`:
  - for `pre >= 0`, CVC5 answers `unsat` (attested).
  - `pre <= 9` is refuted at 9 + 1 = 10. Adding the bound law `post <= 9` to
    `assume` makes it provable.
  - `pre * pre >= 0` is `undefined (overflow)` near √(i128::MAX). The
    invariant itself overflows there, although it holds wherever it is
    defined.
- The same counter with a committed-failure law `post == 0`: for `pre >= 0`,
  with `accept [401] failure [403]`, CVC5 answers `unsat` (attested). Without the `failure` group, a
  committed failure is unconstrained, and the counterexample carries
  `zeno_decision_kind 2`.
- The durable counter: for `counters_never_negative`, CVC5 answers `unsat`
  (attested) from its action laws alone. `pre.count <= 3` is refuted at 3 + 1 = 4, which shows the cap
  comes from the bound law and the program's capacity check, not from the
  action laws.
- The account-lockout template's lock invariant, the formula of its law 500,
  assumes only its action laws: 501 and 502 on accepts, 503 on committed
  failures. Before declared domains, the first counterexample was an
  "accept" with command 0: the action laws never state that an accept is a
  login or an unlock, because admission guarantees it. Declared domains
  exclude it without changing the laws. Before declared ranges, the
  remaining counterexamples started at times near the top of the i128
  range, where `last_seen + 900` overflows and the invariant has no value,
  or at `failed_attempts = 3`, from which law 503 constrains only
  `last_seen`. With `Attempts in 0..=2`, `UnixTime in 0..=4102444800`, and
  `LockDeadline in 0..=4102445700` declared in `project.zeno`, CVC5 answers
  `unsat` (attested) from the same laws, and Z3 agrees. Widening `Attempts`
  to `0..=3` brings the second counterexample back. The template ships the
  claim as its claim 600, with `tests/claims.rs` for the application's
  checks; its `build.rs` binds no integer.
- The compliance-gateway template's strikes invariant, `0 <= strikes <= 3`,
  with `accept [501, 502] failure [503]`, gave the same command-0
  counterexample before declared domains. With them, CVC5 answers `unsat`
  (attested) from the gateway's own laws. The template ships this as its
  claim 600, with `tests/claims.rs` for the application's checks.
- The withdrawal-queue template's solvency invariant, the formula of its law
  500, assumed on every commit its conservation, authorization, and tick laws,
  which its law checker enforces on every committing decision because the
  application never commits a failure. The draft's formulas under-described
  the program, and CVC5 refuted the step four times, each with a transition
  the README's rules forbid: a deposit from 4 to 5, a deposit of −1, a tick
  from a pause outside the schema's range that set must-serve, and a tick
  that emptied a lane while keeping its amount. Each was a rule the Rust part
  of the law checker enforced but no formula stated. With the deposit's
  capacity, positive amounts, the must-serve rule, and the lane-and-amount
  coupling stated as laws, CVC5 answers `unsat` (attested). The pause's range,
  `0 <= pause <= 2`, was attested from the tick law on the first run. The
  template ships both as claims 600 and 601, with `tests/claims.rs`.

## Lean induction for the linear fragment

`prove --backend lean` exports a relational inductive claim and every assumed
law when they use integer or Boolean projections, integer constants,
addition, subtraction, unary minus, multiplication by a constant, comparisons,
and Boolean connectives. The export preserves i128 ranges, declared domains,
strict checked-arithmetic definedness, and the law groups for each decision
kind. The standalone source uses only Lean's core library.

Every formula in this fragment is decidable. The proof normalizes its Boolean
connectives with constructive decidability before asking `omega` for an
arithmetic proof of contradiction. It checks symbolic integer bounds without
enumerating states. This is not a complete decision procedure: a proof search
failure or resource limit gives no checked evidence.

The generated `StateInv` describes the invariant. `Admitted` describes the model's
committing steps, and `step_preserves` proves that each keeps `StateInv`.
`Step` also permits an unchanged state for rejection or technical refusal.
`history_holds` proves the invariant for every finite `Chain Step g h`,
**conditional on `StateInv g`**. The project has no concrete genesis value, so
the exporter emits no `genesis_holds` theorem and invents no initial state.

The application's exact-genesis checks remain premises:
`the_invariant_holds_on_the_exact_genesis_state` for the durable counter and
`the_invariant_holds_on_the_exact_genesis_account` for account lockout, in
the retained original reference regressions. Normal template conformance also
checks `genuine_genesis_requires_the_complete_original_initial_state`.
The history theorem additionally assumes that the runtime refuses a post-state
outside its declared domains, a rejection or refusal changes no state and
commits nothing, and the exporter's projections match the runtime's law
checker. The retained `the_declared_ranges_are_the_schemas_bounds`,
`schema_admission_enforces_the_declared_bounds`, and
`the_law_checker_observes_every_field_the_invariant_reads` regressions check
the original domain and observer bindings. The normal durable-counter
`both_capacity_boundaries_reject_without_publication` checks unchanged state
and publication counts for its two capacity rejections. No single regression
establishes all three premises for every possible runtime invocation.
Every assumed law must also be enforced on the decisions its group names.

The evidence level is **kernel checked, for this fragment, under these
premises**, only when the pinned runtime and exact configured axiom report
are admitted. The report may contain only `propext` and `Quot.sound`;
any other axiom is refused by name, even if the manifest allows it. This
excludes `Classical.choice` and native-evaluation axioms transitively.
The generated source, project identity, resolved-law identity,
runtime inventory, and run record bind that evidence to its inputs.
The CLI's ignored `pinned_lean_kernel_checks_both_inductive_pilots_through_prove`
test exercises both pilots; running ordinary tests alone does not run it.

### A symbolic withdrawal pause

The [withdrawal pause example](../examples/inductive-claims/withdrawal-pause/project.zeno)
uses one claim over the state fields `C` and `pause`. The exact genesis
premise is `1 <= C && pause == C`. Each committing step preserves `C`,
decrements a positive `pause`, and leaves a zero `pause` unchanged.

```bash
zeno-fcis prove examples/inductive-claims/withdrawal-pause/project.zeno \
  --claim 600 --backend lean --tools /path/to/tools.json
```

Lean 4.30.0 kernel-checked the theorem emitted by the production exporter
for every admitted `i128` capacity, conditional on the application's exact
genesis and runtime conformance. Qualified `prove --backend lean` evidence
for this fixture is Unchecked. The theorem covers finite histories of
arbitrary length starting in any state satisfying
`1 <= C && 0 <= pause && pause <= C`. The natural-number family theorem
is tier B. The CLI qualification test checks the invariant's symbolic
meaning and admitted countdown and zero-stutter witnesses at both ends of
the capacity range, from 1 through `i128::MAX`.

Division, remainder, products of two nonconstant terms, sums, quantifiers,
host predicates, text, bytes, and temporal claims remain refused by this
exporter. A proof does not give external evidence runtime publication authority.

## Limits

- **Only declared ranges.** The step assumes the ranges `project.zeno`
  declares (`type ID int name in MIN..=MAX;`). An `int` whose bounds live only
  in `build.rs` is any i128 to the step, so an invariant whose proof needs its
  range must declare the range, get it from an assumed law, or strengthen
  itself with it.
- **Scopes are not in `.zeno`.** The claim states which decisions each law is
  assumed on, and the application confirms it against its manifest.
- **Restricted Lean fragment.** Only the fragment above has Lean export;
  SMT solver results remain Attested at most.
- **Named predicates** make replay impossible, and are refused at replay, as
  for other claims.

## Controls

Each check below was removed in a working tree, and the named test failed. The
edits were reverted; none is committed.

| Check removed | Detected by |
| --- | --- |
| Replay confirms undefined models (always `ModelReplayFailed` instead) | `replay_confirms_models_where_strict_evaluation_has_no_value` |
| Replay requires every assumed law to hold | `inductive_replay_confirms_only_transitions_the_laws_admit` |
| Replay requires the invariant over `pre.` to hold | `inductive_replay_confirms_only_transitions_the_laws_admit` |
| Replay uses the model's decision kind | `a_split_step_uses_each_decision_kinds_own_laws` |
| Per-kind laws are guarded by the decision kind in the export | `a_split_step_uses_each_decision_kinds_own_laws` |
| The export asserts every assumed law | `the_inductive_step_asserts_each_law_and_the_invariant_separately` |
| `invariant_at` rewrites `pre.` to `post.` | `the_invariant_is_restated_over_the_post_state_and_nothing_else` |
| Elaboration refuses non-`pre.` paths in the invariant | `elaboration_refuses_inductive_claims_it_cannot_ground` |
| Elaboration refuses undeclared laws | `elaboration_refuses_inductive_claims_it_cannot_ground` |
| The groups are part of the canonical bytes | `inductive_claims_keep_their_assumed_laws_in_the_canonical_project` |
| The manifest check refuses accept-only laws in `assume` | `step_assumptions_must_be_enforced_on_the_decisions_they_are_assumed_on` |
| Inductive invariants are classified by `invariant_substance` | `an_invariant_that_reads_state_is_substantive` |
| The export asserts declared domains | `declared_domains_bound_enumerated_and_bool_observations` |
| Replay refuses values outside a declared domain | `declared_domains_bound_enumerated_and_bool_observations` |
| `declared_domain` reads variants, bools, and declared ranges, and nothing else | `declared_domains_come_from_variants_bools_and_declared_ranges` |
| Model values down to `i128::MIN` are parsed, so a counterexample there is replayed | `model_values_span_the_whole_i128_range` |
| In the durable counter, the law checker's observer reads every field the invariant reads (planted by observing `failures` under another path) | `the_law_checker_observes_every_field_the_invariant_reads`, `the_invariant_holds_on_the_exact_genesis_state` |
| In account-lockout, the law checker's observer reads every field the invariant reads (planted by observing `last_seen` under another path) | `the_law_checker_observes_every_field_the_invariant_reads`, `the_invariant_holds_on_the_exact_genesis_account`, and every test that commits a decision, in the template's tests |
| In account-lockout, a declared range is the range the program and the schema use (planted by widening `Attempts` to `0..=3`, and `UnixTime` by one second) | `the_declared_ranges_are_the_schemas_bounds` and `schema_admission_enforces_the_declared_bounds`, in the template's tests; `prove` also refutes claim 600 from `failed_attempts = 3` |
| The authority validates the command and context at admission (removed for both, or for either one) | `admission_checks_the_command_and_context_against_its_own_schema`, in `zeno-fcis-authority` |
| The authority validates the initial state at genesis | `genesis_is_checked_against_its_own_schema`, in `zeno-fcis-authority` |
| A declared range is part of the canonical bytes (dropped, stored without its upper bound, or its tag given to an unranged type) | `a_declared_range_is_part_of_the_canonical_project` |
| `declared_domain` returns a declared range, and a range contains exactly its bounds | `declared_domains_come_from_variants_bools_and_declared_ranges` |
| The parser refuses `..`, a reversed range, and a range on a type other than `int` | `type_ranges_are_inclusive_and_declared_only_on_ints` |
| Lowering takes a declared range as the binding, and refuses a binding that contradicts it | `a_declared_range_is_the_binding_of_its_int`, in `zeno-fcis-bootstrap` |
| The export asserts a declared range | `declared_ranges_bound_integer_observations` |
| Replay refuses a value outside a declared range | `declared_ranges_bound_integer_observations` |
| Elaboration refuses a law assumed outside its declared scope (the check removed, or `on commit` taken as covering either kind) | `inductive_groups_are_checked_against_declared_law_scopes` |
| A declared law scope, and its genesis flag, are part of the canonical bytes, and an unscoped law keeps its bytes | `law_scopes_parse_and_are_part_of_the_canonical_project`, `a_declared_range_is_part_of_the_canonical_project` |
| The manifest check compares each declared scope, its genesis flag, and the law's existence | `a_manifest_must_enforce_the_scopes_its_project_declares`, in `zeno-fcis-laws` |

Separately, the regression
`admission_checks_pre_state_under_the_authoritys_validation_limits` in
`zeno-fcis-authority` checks that an otherwise schema-admissible state over
the authority's node limit is refused before an invocation witness is issued.
This is an ordinary regression test, not a recorded mutation control.

The pinned test `pinned_inductive_steps_agree_with_exhaustive_replay` checks
the SMT encoding itself. For each claim, CVC5 and Z3 must agree with an
exhaustive replay of every transition in a finite box that holds every
transition the assumed laws and declared domains admit. It uses:
- eight claims over a box that the assumed laws bound;
- two claims over declared variant and bool domains;
- two claims over a declared integer range, each checked again with the
  range removed, where one of them holds only because of the range.

The claims cover:
- a step that holds;
- a refuted step;
- a step that is undefined only;
- a step with both kinds of counterexample;
- a split step with a missing failure group.

The test runs in the formal-tools workflow and in `tools/record_gate_evidence.py`.

## Explicit nonclaims

- A result for the step alone says nothing about the application. The base
  case, the observer check, and the assumption check must also pass in the
  application's own tests.
- An SMT result rests on the solver's unchecked `unsat` and on the SMT encoding.
  The pinned differential test checks the encoding only on its collection.
- An invariant with an attested step is only as meaningful as the laws it
  assumes. Laws that
  under-describe the program give counterexamples, and laws that
  over-describe it refuse decisions at run time.
