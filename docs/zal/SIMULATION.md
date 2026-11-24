# Finite trace simulation

`run.py simulate-check ABSTRACT.zal CONCRETE.zal --map MAP.json --budget-work N
--out NEW_DIR` interprets both profile-1/2 sources. MCP `zal_simulate_check` takes
abstract, concrete, map and budget_work paths/allowance. It is read only and has
no acceptance authority. Results are finite checked on the declared domain.

A `zal/simulation-map/1` has state_map, letters, macros, observe, semantic_bounds
and required. Optional id, abstract_sha256 and concrete_sha256 pin the proposal.
All source bytes and checker semantics are recorded. Proposed outcomes or
successors are unknown fields and refuse. Profile 3/effects refuse by name.

state_map is a list in concrete configuration order (states then variable tuples),
with abstract `{state, variables}` records, or `{program, semantic_bound}` using
the finite expression variable c. Variables may be omitted for a variable-free
configuration. Missing or invalid images of reached configurations refute the
map. Genesis must map to genesis. Unreached configurations are not claimed.

letters covers every concrete `{event, context}` once. Its rows are
`{concrete: LETTER, image: ABSTRACT_LETTER | "tau" | {macro: ID, position: K}}`.
A macro is `{id, abstract: LETTER, sequences: [[CONCRETE_LETTER, ...], ...]}`.
Words must be nonempty, distinct and prefix free. The letter map gives each
letter's macro and zero-based position; an ambiguous role refuses. Multiple
words sharing a prefix are tracked together until their next letter selects one.

observe is a nonempty subset of class/reason. C1 checks mapped outcomes and
successor images. Accepted tau steps and accepted intermediate macro letters
have no projected output and must preserve the abstract image; a final macro
letter emits its named abstract letter. Rejected internal letters do not advance
a macro or count as tau transitions. Declared macro projection must be defined
on every reached accepted history, at every requested strength. An out-of-order
accepted macro letter refutes C1 when requested, otherwise it is a projection
fault; remaining claims are blocked rather than reported checked. Thus C2-only
checks cannot silently omit configurations reached through an undefined prefix.
A different accepted macro letter in the middle is refuted; an ordinary mapped letter may interleave and is checked at
the current image. Product phases are part of reachability, so admitting a second
debit while credit is pending cannot disappear into a state-only quotient.

semantic_bounds has macro and tau `{steps, reason}` entries, each nonnegative
and at most the existing finite-FSM MAX_TRACE. A word longer than its macro bound
or an accepted tau run longer than its bound is Refuted, with
semantic-bound-exceeded. Every reached tau cycle is Refuted as divergence. No
fairness or other liveness claim follows. Source admission, configurations and
raw step tuples share the caller's `--budget-work` meter. Exhaustion is Unknown
(exit 2), with actual work spent. There is no fixed configuration/tuple ceiling.
Raw decisions reuse SP2's metered interpreter row iterator;
they do not inherit the smaller finite-relation exchange-table row allowance.

required is a nonempty subset of C1, C2, nonvacuity. C2 checks each enabled
(accepting) abstract letter at every reached product configuration: it must be
realised by accepted silent steps followed by one matching accepted visible
step. Nonvacuity rules out concrete deadlock where an abstract letter is enabled.
An obligation with no cases is reported vacuous, yielding Unknown without a
refutation. Verification budget exhaustion is Unknown; an earlier refutation
remains Refuted with incomplete coverage. Witnesses include the concrete trace,
its abstract trace/image and the final concrete/mapped configuration. An invalid
macro prefix names the point where projection is undefined.

`--candidates LIST.json` replaces --map for `zal/simulation-candidates/1`, with
id/path/budget_work entries. One meter bounds the invocation. Unreached entries
are NotEvaluated; candidate refusals remain Unknown. A Found incumbent remains
Found with unresolved alternatives, exact aggregate work, completion and tagged
exclusions/witnesses. The list claims no ranking, cost optimum or emptiness.

examples/simulation/ has a two-account transfer over balances 0..3, realised by
debit then credit with a pending control state, and a second-debit countercontrol.
The independent QA oracle uses mathematical reference tables and transitive
closure for silent cycles; it shares no production parser or checker code.
