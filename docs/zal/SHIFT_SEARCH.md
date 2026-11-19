# Per-case shift search and case provenance

This is offline quality assurance of our own open-source tool. Two 2.8 additions let a caller search a declared
space of decoders for a [family of finite state machine shifts](SHIFT_FAMILIES.md) while the existing
[shift judge](FINITE_SHIFTS.md) decides every input:

- **witness mode `cases`** in the judge: per-case provenance over the judge's complete failure set;
- **`shift_family.py search`**: a per-case decoder search that judges one combined card per piece, folds the
  judge's per-case verdicts under four algebras and replays one whole card per distinct function before reporting
  any Found. Round 2 (also 2.8) adds slot holes for record-valued cases, per-case constants, `search --plan`,
  dead cases that no piece can repair, and a separate replay budget.

The command line is the supported interface. Python helpers are internal. For encoder lookup tables and a decoder
grammar together, see [joint encoder–decoder search](SHIFT_JOINT_SEARCH.md). For the full workflow, see
[shift synthesis](SHIFT_SYNTHESIS.md).

A pass is reported as **finite checked at C in {…}** for the replayed decoders and the listed values only. Nothing is
claimed for other values of C, for other grammars, for runtime utility or for optimality outside the grammar.

## User story

A person, or a model proposing on their behalf, has a family card whose decoder needs a different rule on different
kinds of input: for the withdrawal family, one rule when the source pause is 0, one when it is 1 and one when it is
larger. They declare the decoder's skeleton with one hole per case, a small grammar of pieces, the values of C and
the budgets, each with its reason. The tool says whether some decoder in that space passes, how many do, how many
distinct functions they compute, which are smallest, and which are best for size and verification work. It replays
one whole card per distinct function through the unchanged family judge, and stores each piece that failed on a
case, at a value of C, as a checker-decided negative.

When a case's answer is a record with several fields that each need their own rule (for seat holds, `held` and
`sold`), they declare one slot per field and one grammar per slot, and the search still judges only as many cards as
the largest slot grammar has pieces. When a piece needs a value that differs per case (a class representative),
they declare it once as a per-case constant. Before spending any judge call they can run `search --plan` to see the
piece and card counts and the allowances the request needs. When a proposed case split cannot work at all, because
the encoder or a copied field already fails on some case, the search can stop at the first card that shows it and
name the obligation.

## Witness mode `cases`

```sh
python3 -B integrations/zal/run.py shift-check CARD --budget-work B --out DIR \
  --witness-mode cases --cases SPLIT.json
python3 -B integrations/zal/shift_family.py check FAMILY --development D --held-out H \
  --budget-work B --machine-row-allowance R --out DIR --witness-mode cases --cases SPLIT.json
```

The case split is a `zal/shift-case-split/1` object:

```json
{"schema": "zal/shift-case-split/1", "cases": ["0", "1", "2"],
 "program": {"schema": "zal/finite-expression/1", "expression": ["let", "p", ["get", ["get", ["var", "x"],
   ["const", "variables"]], ["const", "pause"]], ["if", ["eq", ["var", "p"], ["const", 0]], ["const", "0"],
   ["if", ["eq", ["var", "p"], ["const", 1]], ["const", "1"], ["const", "2"]]]]},
 "semantic_bound": {"steps": 16, "reason": "Loop-free: 16 terms, each visited at most once."}}
```

- `program` is a finite expression over `x` alone. `cases` is a nonempty list of distinct strings or integers.
- The decoded-output digests hash the canonical array of per-input outputs one element at a time, giving the same
  digest as before wherever that array fits the exchange bound; the bound applies only to the exchanged result, so
  a case with many inputs no longer refuses an exchangeable result.
- `fields` (optional, round 2) lists output paths of the decoded answer, such as `[["variables", "held"],
  ["variables", "sold"]]`, none a prefix of another. Each case entry then also carries `fields`: per declared field
  the `count` and `first` witness of failing inputs whose decoded answer differs from the source answer at or below
  that field, `outside` (a difference at no declared field), `unattributed` (a decoder fault with no decoded value),
  `source_answers_not_one` (inputs with no or several source answers, never attributed) and `decoded_sha256` per
  field. Without `fields` the report is byte for byte the round-1 report.
  In a family, the program may name the family parameters; they are substituted per instance, like the encoder's.
- The judge decides exactly as in every other mode. Verdict, `shift_obligations`, `result`, verification `work`,
  coverage and the first witness of each obligation equal first mode's on the same card (tested on every shipped
  card and on the withdrawal pilot's control cards). `failure_counts` equal first-k's with a complete K.
- `evidence.case_report` (`zal/shift-case-report/1`) gives, for each declared case:
  - `inputs`, the number of source inputs of that case, and `failing_inputs`, the distinct failing ones;
  - `failures[o]` for each applicable obligation `o` (the required ones, `encoder`, and `decoder` when declared):
    the exact `count` of distinct failing inputs and the `first` failing input's witness, in the judge's order;
  - `work`, the verification work the judge's own meter charged for the inputs of that case;
  - `decoded_sha256`, a digest of the decoder's outputs (or faults) on the inputs of that case.
  `shared_work` is the work spent before the first input (endpoint interpretation). `shared_work` plus every case's
  `work` is the run's verification `work`; the judge checks this before it reports.
- **Output bound.** One entry per declared case and applicable obligation, each with one count and at most one
  witness: `case_output.entry_bound` = cases x applicable obligations. `case_output` also records the entries, the
  witnesses listed and the canonical bytes. A result above the 2,000,000-byte exchange bound is refused by name,
  never truncated. In the withdrawal family at C = 21, the all-zero decoder's complete first-k listing is refused
  (`serialized data budget exceeded`), while the same card in mode `cases` returns: 3 cases x 5 obligations.
- The case expression runs after verification on a reporting meter whose allowance is the caller's `--budget-work`;
  its steps and the digest slots are `witness_work`, never verification work. A case expression that faults, or that
  returns a value outside `cases`, withholds the report by name (`case-expression-fault`,
  `case-outside-declared-set`) and leaves the verdict unchanged. An incomplete verification reports the first
  witnesses it established, with no counts or work.
- The case split is part of `witness_policy`, so `--replay` recomputes the same report and refuses a different split
  (`case split mismatch`).

## `shift_family.py search`

```sh
python3 -B integrations/zal/shift_family.py search REQUEST.json --out DIR
python3 -B integrations/zal/shift_family.py search REQUEST.json --plan     # judges nothing, writes nothing
```

Run the CLI with `python3 -B`, not `python3 -I`: isolated mode drops the script's folder from the import path, so
`param_templates` and the other sibling modules are not found. An extract of the tree for a separate run needs
`integrations/zal` and `tools/trace_game` (the judge imports `resource_policy` from there).

The request is a `zal/shift-search-request/2` object; every number in it carries its reason
(`examples/shift-search/withdrawal-pause/request.json` is the withdrawal first use, `examples/shift-search/counter/`
a small QA fixture with one hole per case, `examples/shift-search/pair/` a QA fixture with two slots). A round-1
`zal/shift-search-request/1` is refused with the reason: it has no `replay_budget_work`, so its replays would run
under `budget_work` at values the search never judged.

| Field | Meaning |
|---|---|
| `base` | A family card (path and SHA-256) with source, target, encoder, strength, required obligations and one semantic bound for every card of the search. It declares no decoder. |
| `decoder` | The interface (`g: D x Y' -> Y`), the skeleton (a finite expression with one `["hole", CASE]` per case, or with `slots` one `["hole", CASE, SLOT]` per case and slot), the list of cases and, optionally, the list of `slots`. |
| `grammar` | Leaves and guards (text and finite expression each), form rules (`distinct-branches`, `no-repeated-enclosing-guard`) and `size_bound` with `nodes` and its `reason`. With slots, either one grammar for every slot or `{"slots": {SLOT: grammar, ...}}`, one per slot. |
| `case_constants` | Optional: `{"NAME": {CASE: value, ...}, ..., "reason": TEXT}`, one value per case for each name, read by the leaf `["case-const", "NAME"]` in pieces and guards. |
| `dead_case_stop` | Optional: `{"enabled": true or false, "reason": TEXT}`; see [dead cases](#dead-cases-that-no-piece-can-repair). |
| `values` | Development, held-out and replay-held-out value files (`zal/shift-family-values/1`). |
| `budget_work`, `machine_row_allowance` | The per-instance verification allowance of the search's judge calls and the row allowance, each `{value, reason}`. |
| `replay_budget_work` | The per-instance verification ceiling for whole-design replays and negative confirmations, `{value, reason}`. |
| `card_allowance`, `replay_allowance` | The most combined cards and replays the caller allows, each `{value, reason}`. |

Pieces may read `x`, `z` and every let-name the skeleton binds on the way to all of their slot's holes, for example
`["var", "q"]` for the target pause in the withdrawal request. A grammar item that reads any other name is refused
before any judge call (`reads a name not bound at its holes`).

The command, in order:

0. **Snapshots the value files** once for judging (`values/` in the output folder, digests in `value_sets`).
   Every probe and replay packet must match the selected family digest and the parent’s value-set digests and
   ordered bindings. The parent checks the original bytes again before writing the verdict.
1. **Compiles the expressions and checks factorisation before any judge call.** Planning uses the same checks. Each case (and slot) has exactly one hole and there
   is no other. For each slot, the smallest subterm holding every hole of that slot (its dispatch) is a tree of
   conditionals whose branches are holes or further conditionals. Every guard reads only `x` and let-names bound, on
   the way to that tree, to loop-free expressions over `x`. So at any input every evaluation of a dispatch selects the
   hole of that input's case, and a piece can change the decoder's output only on its own case. The case expression
   for mode `cases` is derived from that same dispatch, not supplied separately; with slots every dispatch must
   derive the same one. When a dispatch sits at an output field, reached from the root only through let bodies and
   record fields, the split also declares that field (`fields`), and the judge reports differences per field. Every
   required obligation must be in the judge's per-input set (C1, C2, nonvacuity); an obligation that relates two
   inputs would make factorisation unsound and is refused.
2. **Enumerates each slot's grammar**: every `leaf | if guard then piece else piece` within the size bound under the
   declared form rules, ordered by (size, text). It refuses, while enumerating, once a count passes
   `card_allowance`; `search --plan` reports the counts. A grammar with no piece within its bound is refused by name
   (`admits no piece`).
3. **Judges the combined cards**: card i puts piece i of each slot's grammar in every (case, slot), with each case's
   constants substituted; a slot with fewer pieces repeats its first piece, whose own verdict came from card 0. So
   the search judges max over slots of the grammar count, not their product. Each card is judged by
   `shift_family.check_path` in mode `cases` at every development and held-out value.
4. **Decides each piece on each case (and slot) from the judge's report**:
   - wrong by a decoder-independent obligation: a failing input of the case on the encoder, on C2 or nonvacuity (an
     empty target answer set), or, with declared fields and one source answer per input, a decoded answer that
     differs at no slot field; every card of the product fails there, whatever fills the case;
   - wrong: with slots, a failing input of the case whose decoded answer differs at this slot's field; with one hole
     per case, any failing input of the case;
   - correct: every instance completed with a completed case report, no such failing input (with slots, also no
     decoder fault that hides the fields) and no unresolved obligation of the judge's own (such as `vacuous:C2` on a
     completed enumeration: a claim with no exercised instance at that value holds on every card, so no decoder of
     the product is Found there);
   - otherwise unresolved.
5. **Blocks** (status Unknown, and the packet publishes no fold: `evaluation` is null) on any unresolved piece, on
   an unresolved obligation of the judge's (`judge-unresolved: vacuous:C2 at {"C":4}`), on shared work that differs
   between cards, on a missing work measurement (`budget-not-measured-for-every-piece`: a card the budget stopped
   leaves its pieces' work unmeasured at that value, even when they are wrong elsewhere) and on a
   **budget that could bind**: for each judged value, the shared work plus the largest work of any piece on each case
   must not exceed `budget_work`. This is measured from the judge's per-case work, so it covers every card of the
   whole product at the judged values. With slots the judge reports work per case, not per slot, so the check uses an
   upper bound (below). A probe that stops during verification yields Unknown with the interrupted card and binding pairs under
   `frontier.budget_stops`. A completed probe may expose a dead case, which makes the product cost check unnecessary.
6. **Folds**, when nothing blocks:
   - exists (Boolean): every case (and slot) has a correct piece and no case is dead; otherwise replay a decisive native receipt for a dead case, or one receipt per piece of an empty factor. A
     matching Refuted receipt must reproduce its scoped witness by independently replaying the entire concrete
     card instantiated at that listed binding. `refutation` names the first confirmed binding,
     obligation and witness, and `refutations.jsonl` marks the confirmed rows. An unavailable confirmation or an insufficient work cap yields Unknown. A mismatched
     family, concrete card, value binding or replay receipt yields a refusal.
   - syntactic count (counting): the product of the per-factor correct counts. Its unit is **labelled grammar
     choices** (`syntactic_count_unit`): two leaf texts with the same expression count twice.
     `decoder_expression_count` counts distinct expanded decoder expressions instead;
   - distinct-function count: the product of the per-factor numbers of distinct output digests (per case, or with
     slots per slot field). A digest covers the decoded outputs on the target answers reached at every judged
     binding, so two pieces that agree there count once even if they differ on a target answer no judged input
     reaches; distinct digests are taken as distinct vectors (the SHA-256 collision assumption);
   - smallest (tropical): skeleton nodes plus each factor's least piece size, with every decoder attaining it;
   - Pareto over (decoder nodes, verification work at the largest judged value): per-case fronts, their Minkowski
     sum and one more filter. This is exact because both coordinates are sums over the cases. With slots it is not
     reported (`pareto: null`): work is a sum over cases but the judge does not split a case's work by slot.
7. **Replays one decoder per distinct function.** The chosen decoders (smallest and Pareto) are grouped by their
   vector of per-factor output digests at the judged values; the first of each group is replayed as a whole card
   through the unchanged `shift_family.check_path` (first-k, K = 1) at the development and replay-held-out values,
   under `replay_budget_work`. The replay-held-out values must include every held-out value (refused at admission
   otherwise: `replay values must cover every judged value`), so every judged value is replayed. The others are listed in `not_replayed` with status "same function at the judged
   values; not replayed" and are never reported Found: equality of digests holds only at the judged values, never at
   a replay-only value. `replay_counts` gives how many were chosen, replayed and not replayed; more groups than
   `replay_allowance` block (`replay-allowance-below-distinct-functions`). Found is reported only when every replay
   is Found at every judged value and every replay-only value and, with one hole per case, its work equals the
   factorised prediction at every judged value (a replay-only value has no prediction); otherwise the result is
   blocked (`replay-disagrees`).
8. **Writes** `result.json` (`zal/shift-search-result/2`), `pieces.json` (`zal/shift-search-pieces/2`, per slot, with
   the case constants), `case-split.json`, every card and judge artifact, and `refutations.jsonl`: one
   `zal/shift-search-refutation/2` record (kind `counterexample`) per wrong piece, case, slot and value, with its
   `cause` (decoder-dependent or decoder-independent, the obligation, the field and the witness), scoped to that case,
   slot, binding, request, base, skeleton, case split and case constants, with the failing counts, the first
   witnesses and the path of the judge's evidence card. Each is decided by the judge and can be rechecked by
   replaying that evidence card. `result.json` lists piece texts and sizes next to ids, and for each dead case the
   obligation, field, binding, witness and card that killed it.

Exit codes: 0 Found, 1 Refuted (none in this grammar), 2 Unknown (blocked) or refusal.

## Slot holes

A record-valued case, such as a seat-holds class whose decoder must set both `held` and `sold`, used to need a
record-valued grammar: every pair of field pieces was one piece, so the cards were the product of the field
grammars (1,465 for the pilot's seats split, against 65 per field). With slots the decoder declares
`"slots": ["held", "sold"]`, the skeleton puts a dispatch with holes `["hole", CASE, "held"]` at
`variables.held` and one with `["hole", CASE, "sold"]` at `variables.sold`, and each slot has its own grammar.

The judge's case report then carries, per case, a `fields` entry (witness mode `cases` with the split's `fields`):
for each declared field the failing inputs whose decoded answer differs from the source answer at or below that
field, `outside` for differences at no declared field, `unattributed` for decoder faults with no decoded value, the
number of inputs with no or several source answers, and a digest of the decoded values at each field. With C1
required, the inputs with a difference or an unattributed fault are exactly the judge's C1 and decoder failures of the
case; the report checks this before it is returned.

Admission requires C1 (strength exact or sound-for-yes), a loop-free skeleton
and loop-free pieces. The base semantic bound must cover the largest
expanded decoder's node count. The search refuses by name, after the first card, a source whose judge report shows
an input with no or several source answers (`source-not-one-answer-per-input`).

**Why slot attribution works.** The following argument uses the judge's
finite verdicts and these checked hypotheses:

- (H1) every required obligation is decided per input (step 1), and C1 is required;
- (H2) the source relation has exactly one answer y(x) per input x (the judge's `source_answers_not_one` is 0 at
  every judged value);
- (H3) each slot's dispatch sits at its own output field P_s, reached from the root only through let bodies and
  record fields, the fields are distinct and none is a prefix of another, and every hole lies in a dispatch;
- (H4) every dispatch derives the same case expression, whose guards read only x (step 1);
- (H5) pieces read only x, z and skeleton let-names bound on the way to their holes, and those let values hold no
  hole (by H3: no hole lies in a let value);
- (H6) the base semantic bound covers the largest decoder's node count, and every term is loop-free.

Claim: for any choice of pieces π(k, s), at any judged input x of case k and target answer z, the decoder passes C1
and the decoder obligation if and only if the encoder, C2 and nonvacuity pass at x, the decoded answer agrees with
y(x) outside every slot field, and for each slot s the value of π(k, s) at (x, z) equals y(x) at P_s.

Proof. By H4 every dispatch selects the hole of case k at x. By H3 and the evaluator's semantics (a record evaluates
each field once, a let evaluates its value once, a conditional only its taken branch), the decoded answer d is the
skeleton's record with the value v_s of π(k, s) at each P_s; by H5, v_s depends only on π(k, s), x and z, and every
part of d outside the slot fields is computed by hole-free skeleton terms, the same for every card. By H6 no
combination exceeds the step bound, and when every v_s equals y(x) at P_s and the rest agrees, d equals y(x), a
source value, so no size bound is exceeded either. The judge's field report compares d with y(x) path by path: records
key by key (an extra or missing key is a difference at that record), every other value by its canonical form, so the
set of differences is empty exactly when d and y(x) have the same canonical form (tested on 4,000 random value pairs).
A difference at or below P_s involves only v_s; any other difference involves only the fixed part. By H1 and H2, C1
at (x, z) passes exactly when d equals y(x), and then d is in the source universe, so the decoder obligation passes
too. So a piece judged on its card with no difference at its field, at every input of its case and every judged
value, has that property on every card of the product; a difference at its field on its card is a difference on every
card; and a difference outside every slot field, or a failure on the encoder, C2 or nonvacuity, is the same on every
card. Hence the per-(case, slot) verdicts fold exactly, at the judged values. A decoder fault with no decoded value
hides which slot faulted, so it leaves the slots of that case unresolved (the search blocks) unless another input
already decided them. ∎

What breaks without each hypothesis, each a planted production defect caught by its test
(`tools/check_shift_search_defects.py`): judging a slot wrong on another slot's field
(`slot-wrong-on-another-slot-field`); judging a slot correct while a field outside the slots differs
(`slot-correct-while-an-outside-field-differs`); attributing differences with a source that has several or no
answers per input (`slot-attribution-with-a-multi-answer-source`); counting a difference at the wrong field
(`field-difference-attributed-to-another-field`).

**Budget with slots.** A case's work on a card is a fixed part plus one part per slot (each piece is visited once
per decoding, one work unit per visited term), and each part is at most that case's largest work on any judged card.
So every product card's work at a judged value is at most the shared work plus, per case, the number of slots times
that largest work. The search checks this upper bound; it can refuse a budget that a finer split would accept, never
the reverse.

## Per-case constants

A piece that needs a value that differs per case, such as the class representative r in the delta leaf
d = u + (w - r), reads `["case-const", "r"]`; the request declares `case_constants: {"r": {"0": 0, "1": 1, ...},
"reason": ...}`, and the search substitutes each hole's own case value as `["const", value]` when it builds the
cards (one node, the same as the constant it becomes). The skeleton may not read a case constant. Before this, the
pilot bound `r0` by a skeleton let over the class dispatch, which added 17 nodes to every decoder of a 4-case split.

## `search --plan`

`search REQUEST --plan` admits the request, enumerates each slot's grammar, derives the case split and prints a
`zal/shift-search-plan/1` object, with no judge call and no output folder: the piece counts and counts by size per
slot, the number of cards, the skeleton nodes, the smallest and largest possible decoder sizes, the case split with
its fields, and the allowances the request needs: `card_allowance` (the cards), the semantic bound (the larger of the
encoder and the largest decoder), `machine_row_allowance` (the larger declared input-tuple count of the template
endpoints at each listed value), `replay_allowance` (at least 1; with C1 and one source answer per input every
correct decoder computes the source answer at the judged values, so exactly 1), and `budget_work` and
`replay_budget_work`, which are not known before judging.

## Dead cases that no piece can repair

A failing input of a case on an obligation that does not depend on the decoder fails in every card of the product:
the encoder, C2 or nonvacuity with an empty target answer set, or (with C1 required, declared fields and one source answer per
input) a decoded answer that differs from the source answer at a field outside every slot, such as a field the
skeleton copies from the target answer. The search names such a case dead in every run, with the obligation, field,
binding, witness and card that decided it.

With `dead_case_stop: {"enabled": true, "reason": ...}` the search also stops after the first card that shows a dead
case. A replay-confirmed dead case makes every fold decided (exists false, count 0, no smallest decoder,
no Pareto point and no positive replay). The pieces of the dead case that were not judged are listed as "wrong by a
decoder-independent obligation" (`inferred_wrong`), citing that card and witness; the pieces of the other cases that
were not judged are counted as `not_judged`, and their counts cover the judged cards only. Without the option every
card is judged and only the label is added. On the case-split pilot's four dead splits the stop takes one card each,
and the dead cases, their obligations and every inferred verdict equal the full runs' (tested against the pilot's
frozen phase D results).

## Budgets and the values each check covers

- `budget_work` bounds every combined card's judge call at the development and held-out values. The budget-could-bind
  check covers exactly those values (`budget.judged.values`, with its rule in `budget.judged.check`).
- `replay_budget_work` caps each design replay at the development and replay-held-out values and each negative
  confirmation at a judged binding. A confirmation reproduces the probe receipt within this cap. When the cap is
  lower than the recorded probe allowance, the checker compares the receipt’s other fields against a fresh check
  under the lower allowance. A receipt whose recorded verification work exceeds the cap stops confirmation before a native replay and yields Unknown. `budget.confirmation` gives the cap and its reason. `judge_calls` gives confirmation
  attempts, native replay calls, measured verification work and confirmed witnesses separately from design replays.
- At replay-only values (`budget.replay.values_never_judged_in_search`, such as C = 21), each design replay has its
  own judge run. A replay stopped by the cap is Unknown.

## First use: the withdrawal pause decoder

The request reproduces the ADP pilot's grammar (leaves `p`, `q`, `C`, `0`, `1`, `p-1`; guards `x.event == tick`
and `q == k` for k in {0, 1, 2}; S = 10, 126 pieces, the same table as the pilot's), on the admissible-domain judge
of this revision. Development {1, 2}, held-out {3, 4}, replay {1, 2, 3, 4, 21}.

Run on 2026-11-17 at commit `e68c836e` (CPU 15, nice 19), output 48 MB. The later judge edit only stops passing an absent case split as a keyword, so callers keep their earlier call shape; it changes no verdict, count or work, and these results are reused with that recorded difference (the evidence files carry the `e68c836e` identities):

| | Pilot (declared-domain judge, `a2e2eb1c`, in-process route) | This command (admissible-domain judge) |
|---|---|---|
| Correct pieces per case (0, 1, 2) | 6, 30, 3 | 6, 30, 3 (case 2: 30 correct on development alone) |
| Syntactic count | 540 | 540 |
| Distinct functions | 1 | 1 (1 per case) |
| Smallest | 61 nodes, 12 decoders | 61 nodes, the same 12 decoders |
| Pareto set (nodes, work at C = 4) | {(61, 331,922)} | {(61, 82,468)}, the same 12 decoders |
| Replays at C in {1, 2, 3, 4, 21} | 12 of 12 Found | 12 of 12 Found; work equals the prediction at C = 1 to 4 |
| Judge calls | 126 cards (504 instances) + 1 calibration, 12 replays | 126 cards (504 instances), 12 replays (60 instances) |
| Wall time | 1,926.7 s + 352.8 s replays | 697.2 s judging + 121.9 s replays = 820.5 s |

- The work figures differ because this revision's judge covers the admissible states only (804 source inputs at
  C = 4 rather than 3,600); the verdicts, counts and chosen decoders are the same.
- No piece was unresolved. The largest work of any product card was 85,436 at C = 4, under the budget of 1,907,282,
  so the budget could not bind.
- 1,179 per-case refutations were written.
- Scope: the 12 replayed decoders are finite checked at C in {1, 2, 3, 4, 21}; the folds are over this grammar at
  C in {1, 2, 3, 4}.

## Round 2 first uses

Run on 2026-11-18 at commit `ab633fb3` (CPU 16, nice 19), one at a time, against the case-split pilot's phase D runs
of round 1 on the same templates, value files and budgets. The requests were converted from the pilot's requests:
slot holes and case constants replace the pilot's record grammar and skeleton lets; `-stop` adds `dead_case_stop`.

| Request | Judge calls (phase D) | Seconds (phase D) | Outcome | Smallest decoder (phase D) |
|---|---|---|---|---|
| seats pair, slot holes and case constants | 65 cards + 1 replay (1,465 + 6) | 105.5 (1,449.5) | Found | 104 nodes, 6 decoders (137, 6) |
| retry-ac, case constants | 65 + 1 (65 + 24) | 67.7 (65.5) | Found | 85 nodes, 24 decoders (102, 24) |
| rate_limit-ac, case constants | 65 + 1 (65 + 24) | 50.5 (47.4) | Found | 85 nodes, 24 decoders (102, 24) |
| retry-guard, stop | 1 (65) | 0.9 (35.8) | Refuted: case 0 dead, encoder at N = 4 | none |
| wallet-guard, stop | 1 (65) | 0.9 (35.5) | Refuted: case 1 dead, C1 outside every slot at P = 4 | none |
| seats single held, stop | 1 (65) | 1.4 (58.6) | Refuted: cases 0 to 2 dead, encoder at P = 5 | none |
| seats single sold, stop | 1 (65) | 1.5 (58.4) | Refuted: cases 0 to 2 dead, encoder at P = 5 | none |

- The seats decoders are phase D's six smallest record decoders field by field, and include the in-process phase C
  pieces; the decoder size equals phase C's 104 nodes, and its replay work at P = 4 and P = 63 (6,160 and 926,245)
  equals phase C's replays of its own card.
- retry and rate_limit: correct pieces per case, syntactic counts (14,256 and 17,424) and refutations (786 and 770)
  equal phase D's; the Pareto work at P = 7 falls from 4,983 to 4,503 and from 1,885 to 1,685 without the skeleton let.
- Without the stop, each dead split judges all 65 cards and gives phase D's correct lists exactly, with the same dead
  cases named.
- The shipped withdrawal request: every count, decoder and the Pareto point of round 1, with 1 replay instead of 12.
- Scope: each Found's replayed decoder is finite checked at P in {4, 5, 6, 7, 63} (withdrawal: C in {1, 2, 3, 4, 21});
  the folds are over the grammar at the judged values.

## Review fixes (2026-11-18)

An independent review of round 1 (`5dadac51`) graded soundness D. Each finding has a test that failed on `5dadac51`
(`test_shift_search_soundness.py`) and a planted production defect that the test catches:

| Finding | Fix |
|---|---|
| 1. A Refuted diagonal with `vacuous:C2` made the other case correct; search reported Found where no whole card is | The judge's unresolved obligations make a piece unresolved; replay values must cover every judged value; a blocked packet publishes no fold |
| 2. A value file edited between cards changed the count, not the scope | One snapshot per search; every packet checked against it |
| 3. A budget that stopped a card was reported as unable to bind | Every (value, case, card) needs a work measurement before the product budget is certified |
| 4. Mode `cases` refused an exchangeable result on its private digest input | The digest input is hashed incrementally |
| 5. An empty grammar crashed with exit 1 | Refused by name before judging |
| 6. The syntactic count counted labels | The unit is named; `decoder_expression_count` counts expressions |

A whole-decoder census (25 whole cards of the counter under `sound-for-no`, four distinct functions) now guards the
decoded-output digest, whose loss the earlier tests did not catch.

## What this does not claim

- No claim for any C outside the listed values; there is no cutoff theorem for these families.
- No claim outside the declared grammar and skeleton; "none in this grammar" is not "none".
- The count of distinct functions is over the judged domain only. A decoder listed as not replayed computes the same
  function as a replayed one at the judged values only; nothing is claimed for it at a replay-only value.
- With `dead_case_stop`, the counts of the cases that were not dead cover the judged cards only.
- With slots no Pareto set is reported, and the budget check uses an upper bound.
- Work is the judge's verification work, a cost measure, not runtime.

## Prior art

The method is published; what is new here is the setting (an exact finite shift judge's complete per-input failure
set, used as provenance, with mandatory whole-card replay).
- Per-case search with a given case split: EUSolver (Alur, Radhakrishna and Udupa, TACAS 2017) with its predicates
  given, and STUN (Alur, Černý and Radhakrishna, CAV 2015), which require point-wise (separable) specifications.
- The exactness condition, an independent join of version spaces: Lau, Wolfman, Domingos and Weld, Machine Learning
  53, 2003, Theorem 2.
- One search space under several evaluation algebras: algebraic dynamic programming (Giegerich, Meyer and Steffen,
  Science of Computer Programming 51, 2004) and Bellman's GAP (Sauthoff, Möhl, Janssen and Giegerich,
  Bioinformatics 29, 2013); the Pareto product (Saule and Giegerich, Algorithms for Molecular Biology 10, 2015).
- Smallest and Pareto over syntactic objectives on a grammar: QSyGuS (Hu and D'Antoni, CAV 2018).
- The failure set as provenance, and exists, count and smallest as its homomorphic images: provenance semirings and
  why-provenance (Green, Karvounarakis and Tannen, PODS 2007).
- The empty-class rule: Baril, Couceiro and Lagerkvist, Discrete Applied Mathematics 2026, Example 7. Counting
  distinct outputs rather than syntax: observational equivalence as in TRANSIT (Udupa et al., PLDI 2013).
