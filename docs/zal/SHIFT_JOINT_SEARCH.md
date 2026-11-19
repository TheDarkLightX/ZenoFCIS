# Joint encoder–decoder search

The supported interface is `python3 -B integrations/zal/shift_joint.py search REQUEST` with
`--plan` or `--out NEW_DIRECTORY`. Python helpers are internal.
`zal/shift-joint-search-request/1` searches encoder lookup tables and a decoder grammar together, for a
[family of finite state machine shifts](SHIFT_FAMILIES.md), while the [shift judge](FINITE_SHIFTS.md)
(`shift_family.check_path`, witness mode `cases`) decides every input. It builds on the
[per-case decoder search](SHIFT_SEARCH.md) and keeps its rules: no fold is published while any judged cell is
unresolved, and nothing is reported Found before a whole-card replay is Found at every judged and replay-only binding for that design.

A pass is reported as **finite checked at (A, B) in {…}** for the replayed designs and the listed bindings only.
Nothing is claimed for other bindings, other grammars, runtime utility or optimality outside the grammar.

## User story

A person, or a model proposing on their behalf, has a source family and a smaller target, and suspects that a
shift exists but knows neither the encoding nor the decoding. They name the encoder fields to search (for the dual
counter, which target delay and backlog each source value should map to), a decoder skeleton whose open places are
shared holes with small menus (for example "decrement if positive" or "reset to the parameter"), the bindings, and
every allowance with its reason. The tool says whether some design in that space passes at the judged bindings,
how many syntactic designs, joint functions and composed functions there are, which designs are smallest and which
are best for size and measured verification work, replays the selected designs as whole cards, and stores every
refuted local choice (a table entry with a decoder) as a checker-decided negative.

## The request

`zal/shift-joint-search-request/1` has these fields; every allowance is `{value, reason}`:

| Field | Meaning |
|---|---|
| `base` | A pinned family card without a decoder (`{path, sha256}`). Its strength must give C1 and its required list must include nonvacuity. Its semantic bound must cover the encoder with its lookup trees and the largest decoder (`--plan` reports both). |
| `encoder_axes` | One or two axes, the arities of the independent and conditioned joins, each `{from, to, image}`: the source variable, the encoder field `variables.to` it replaces, and the distinct integer images. |
| `decoder` | `{interface, skeleton, menus}`: the skeleton holds `["shared", ID]`; `menus[ID]` is a list of `{text, expression}`. Every occurrence of an ID takes the same entry. |
| `values` | `development`, `held_out`, `replay_held_out` value files. J is development plus held-out; R is the replay-only bindings. Replays cover every held-out binding. |
| `cost_binding` | One typed binding of J, at which Pareto work is measured. Each parameter must pass the family integer binding validator. The search matches the canonical binding to J. |
| `budget_work`, `replay_budget_work` | Per-instance verification allowances for the probes and for whole-design replays and negative confirmations, respectively. |
| `machine_row_allowance` | The judge's row allowance. |
| `card_allowance` | Probe cards: decoders × image tuples in whole-decoder mode, or largest branch menu product × image tuples in packed mode. A refusal names the required count and declared allowance. |
| `fold_allowance` | Conditioned slices: decoders (one axis), or decoders × whole first-axis maps (two axes). |
| `replay_allowance` | Selected designs to replay; more is a named block. |
| `replay_selection` | `smallest-and-pareto` or `all-survivors`. |
| `probe_packing` | Optional: `whole-decoder` (the default) or `branches`, the packed route below. |

Each table has one integer entry per declared source value of `from` at the bindings of J. The base encoder's field
`variables.to` is replaced by a lazy tree of `if x.variables.from == k then leaf_k else …` tests, ending in the
constant `"no-table-entry"`, which no target admits. An input whose key has no entry (a value first declared at a
replay-only binding) is therefore an encoder failure, never a silent mapping. For a fixed key, lookup takes the same branches through the selected leaf. Search checks shared verification work at runtime (`shared-work-differs-between-probes`) and compares predicted with measured work on each selected replay.

The decoder grammar G is the product of the menus, filled into the skeleton and deduplicated by emitted AST. Menu
entries and the skeleton must be loop-free, may read `x` and `z` (or `z` alone) and the names bound at every
occurrence of their hole, and may use the family parameters through `["param", NAME]`.

## How it searches

For each decoder g and each image value (one axis) or pair (two axes), one **uniform probe** fills every leaf of the
tree with that value and is judged in witness mode `cases`, at every binding of J, with a case split by the key (one
axis) or by the label `(a - a0) · |keys_b| + (b - b0)` (two axes). Keys with no input at a binding are zero-input
cases there. For each cell the judge reports its inputs, its exact failing inputs, the first witness of each
obligation and its verification work.

A cell passes at a binding when the report is complete, coverage completed, and it has no failing input. Every
obligation is decided for one input at a time, and an input of key v reads the same leaf on a mixed table as on the
probe of that leaf's value, so:

- **One axis.** `A_v(g)` is the set of images whose cell v passes at every binding of J. The good tables for g are
  exactly `∏_v A_v(g)`.
- **Two axes.** For each g and each whole first-axis map u, `B_b` is the set of second-axis images r for which every
  cell (a, b) passes on (g, u[a], r). The good second-axis maps for (g, u) are exactly `∏_b B_b`. The same u[a]
  serves a whole row and the same r a whole column.

An encoder, C2 or nonvacuity failure eliminates only its own local choice (that decoder and that image); another
image for the same key can still pass, so no key is ever marked dead across images.

### The packed route

With `probe_packing: branches`, one probe per branch-local menu index replaces one probe per decoder. It is
admitted only when the smallest subterm holding every shared hole is a dispatch of lazy conditionals whose guards
hold no hole. The branch is determined by the source input and the listed
family parameters. The split retains the source-derived `let` bindings the
guards use. Family instantiation binds each parameter in the split and the
decoder at the same listed value.
A guard that depends on the target answer needs whole-decoder mode. Each
shared hole must occur in exactly one branch, and the menus must form the
admitted decoder product. The case split is then by (cell, branch). Probe i
fills every branch with its i-th local choice (a shorter
branch repeats its first). Only the selected branch can affect an input's result and cost, so a whole decoder's cell
passes when each of its branch cells passes on the probe of that branch's own choice, and its work is their sum. A
branch choice judged on several probes (a fixed branch is judged on every probe) must give identical records, or the
search blocks. For the dual counter this is 16 probes per image pair instead of 256, and both routes write the same
`whole-cells.jsonl`. On three 16-design grammars at C in {1, 2}, both routes produced byte-identical whole-cell ledgers. The whole and packed routes used eight and four probe cards respectively. Winner counts were 1, 0 and 1, including the guard that reads C.

## Folds

- **Exists** and **syntactic count**: the sum over slices of the product of the allowed-set sizes, with every key of
  the table.
- **Per-binding counts** on the active tables: at each binding alone, with the keys that have no input there
  projected away.
- **Joint functions**: the union of the surviving tables across all decoder slices, projected onto the keys that
  have an input somewhere in J. With C1, equal tables decode equally, so aliases of the decoder collapse.
- **Composed functions**: one if any design passes (every passing composition returns the source answer), else zero.
- **Smallest**: encoder nodes plus decoder nodes; at fixed g every table has the same size. All ties are kept.
- **Pareto** over (size, work at the cost binding): work is the probes' shared work plus the sum of the chosen cells'
  work; ties are kept.
- **Negative control**: `split_decoder_unsound_count`, PR #73's deliberately unsound count, recomputed from the
  native cells: the product over cells of the locally passing (decoder, image) choices.

## Blocks and checks

Before any fold, the search checks the judge's packets: the card and value-set digests, the case split, the case
labels, the applicable obligations (the required ones plus encoder and decoder), that the case inputs add up to the
visited and source inputs, that shared and case work add up to the verification work, that each case has the same
inputs on every probe, and that the shared work is the same on every probe. Each failure is a named block.

- `unresolved-cells`: a withheld, partial or budget-stopped report leaves a cell undecided.
- `vacuous-at-binding`: no probe at that binding was judged without a vacuous claim. A probe whose every input fails
  the encoder is vacuous, but its cells are still decided; an assembly of passing cells is non-vacuous for C1 and
  nonvacuity, and one clean probe shows that some input has a source answer (C2). This block is conservative, not
  load-bearing for a positive answer: with C1 and nonvacuity required, a passing input has a target answer and
  decodes into a nonempty source answer set, so its probe has no vacuous claim. The block therefore fires only at a
  binding where no input passes on any probe; there every design is natively Refuted, and the block reports Unknown
  where the folds alone would report Refuted with count zero (fixture `stay/vacuous`).
- `budget-could-bind`: at some binding, the shared work plus, per cell, the largest work under any local choice
  exceeds `budget_work` (this conservative bound covers untested combinations).
- `cell-work-not-measured`, `shared-work-differs-between-probes`, `native-report-check-failed`.
- `replay-allowance-below-selected-designs` means the selected set exceeds the caller's replay allowance.
- `replay-disagrees` means a selected replay failed or its measured work differed from the prediction at a binding of J.
- `refutation-replay-disagrees`: the empty fold lacks a concrete witness
  confirmed by an independent whole-card replay at a listed binding.

A replay with an Unknown or Refuted at a replay-only binding records the exact binding and verdict and gets no
expanded scope. The folds at J stand. Only a replayed design that is Found at every binding of J ∪ R gets the
scope "finite checked at … J ∪ R". See [the walkthrough and replay commands](SHIFT_SYNTHESIS.md).

If a native report fails a consistency check, `blocked` names the count and
`native-report-checks.jsonl` lists every distinct reason.

## Outputs

`result.json` (`zal/shift-joint-search-result/1`), `decoders.jsonl`, `case-split.json`, `cells.jsonl` (every probe's
native cell records), `negatives.jsonl` (`zal/shift-joint-negative/1`: one counterexample per refuted local choice,
cell and binding, with the first witness and the native evidence file), and the judge's own `runs/` and `replays/`.
`Refuted` requires both an empty fold and a `refutation` containing a
binding in J, a case, a witness and its matching whole-card receipt. The kernel regenerates every uniform probe from the admitted grammar, replays its native case report at every judged binding and checks every cited whole-cell verdict and cost. For each decoder it checks that each possible first-axis map has an empty column (one axis requires an empty key). Missing evidence or a compatible assignment gives Unknown. The headline receipt identifies one concrete counterexample. The parent matches every probe and
design replay to the exact emitted family and its ordered snapshot bindings
before using the child packet. Before publication it also checks the emitted
family files and staged values. A displaced confirmation receipt refuses the
request. Each negative confirmation uses the replay
ceiling in `budget.confirmation`, and `judge_calls` reports its count and work
beside the design replays.
`search --plan` compiles the encoder, decoder skeleton, menu expressions, supplied machine acceptance
predicates and referenced problem-card predicates. It checks required acceptance predicates and duplicate
obligations, then reports the counts and allowances without judging.

## First use (2026-11-18)

All runs were on one CPU at nice 19. Every count below is folded from the judge's own cell verdicts; every listed
design was replayed as a whole card. These timings precede the verdict kernel.
In the eight-survivor selection control, smallest-and-Pareto replayed four designs across 12 instances.
All-survivors replayed eight across 24.

| Search | Probes (instances) | Result | Replays | Seconds (probes + replays) |
|---|---:|---|---|---:|
| Withdrawal, 81-map control: J = {2, 3}, one decoder | 3 (6) | one design, pause map (0, 1, 2, 2); all 81 native whole cards agree at each binding | 1, Found, work equal | 8.0 + 2.5 |
| Withdrawal wide: J = {2, 3, 4, 5, 6, 8, 21}, two decoders | 6 (42) | one design: the #64 decoder with p -> min(p, 2); the zero mutant has no passing image at any key | 1, finite checked at C in {2, 3, 4, 5, 6, 8, 21} | 108.5 + 16.3 |
| Dual counter, whole decoders: J = {(2, 3), (3, 3)}, 256 decoders | 1,536 (3,072) | 4 designs (4 at each binding), 4 joint functions, 1 composed function | 4, finite checked at (A, B) in {(2, 2), (2, 3), (3, 3)} | 741.5 + 2.3 |
| Dual counter, packed | 96 (192) | identical folds; 49,152 whole cells equal to the whole-decoder run | the same 4 | 47.5 + 2.2 |
| Shared-decoder contradiction: J = {1, 2} | 4 (8) | none in this grammar; all 8 native whole cards Refuted | none | 0.65 |

The dual counter's four designs all decode tick by decrementing each positive source counter and reset to the
parameters; they map delay 0 to 0 and every positive delay to 1, backlog 0 and 1 independently to 0 or 1, and every
larger backlog to 2. The deliberately unsound split count of PR #73, recomputed from the native cells, is
198,135,565,516,800 at (2, 3) and 570,630,428,688,384,000 at (3, 3).

## What this does not claim

- Nothing outside the listed bindings, the declared grammar and the declared images.
- One-step transfer on every invariant-admissible state, as the judge checks; not trace equivalence.
- `negatives.jsonl` records the native witnesses for refuted local choices in this request. Search has no cross-request negative memory.

## Prior art

The one-axis product is the independent join of version spaces (Lau et al. 2003, Definition 3, Theorem 2) and
EUSolver's point-wise specifications; conditioning on the shared decoder and the first-axis map is FAQ-style
variable elimination (Abo Khamis et al. 2016); the folds are algebraic dynamic programming products, with
Baril et al. (2026, Example 7) for why an empty fibre leaves no argmin.
