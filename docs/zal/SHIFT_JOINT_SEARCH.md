# Joint encoder–decoder search

This is offline quality assurance of our own open-source tool. `shift_family.py search` also accepts
`zal/shift-joint-search-request/1`: it searches encoder lookup tables and a decoder grammar together, for a
[family of finite state machine shifts](SHIFT_FAMILIES.md), while the unchanged [shift judge](FINITE_SHIFTS.md)
(`shift_family.check_path`, witness mode `cases`) decides every input. It builds on the
[per-case decoder search](SHIFT_SEARCH.md) and keeps its rules: no fold is published while any judged cell is
unresolved, and nothing is reported Found before a whole-card replay is Found at every judged binding.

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
| `encoder_axes` | One or two `{from, to, image}`: the source variable, the encoder field `variables.to` it replaces, and the distinct integer images. |
| `decoder` | `{interface, skeleton, menus}`: the skeleton holds `["shared", ID]`; `menus[ID]` is a list of `{text, expression}`. Every occurrence of an ID takes the same entry. |
| `values` | `development`, `held_out`, `replay_held_out` value files. J is development plus held-out; R is the replay-only bindings. Replays cover every held-out binding. |
| `cost_binding` | One binding of J, at which Pareto work is measured. |
| `budget_work`, `replay_budget_work` | Per-instance verification allowances for the probes and the replays. |
| `machine_row_allowance` | The judge's row allowance. |
| `card_allowance` | Probe cards: decoders × image tuples. |
| `fold_allowance` | Conditioned slices: decoders (one axis), or decoders × whole first-axis maps (two axes). |
| `replay_allowance` | Selected designs to replay; more is a named block. |
| `replay_selection` | `smallest-and-pareto` or `all-survivors`. |

Each table has one integer entry per declared source value of `from` at the bindings of J. The base encoder's field
`variables.to` is replaced by a lazy tree of `if x.variables.from == k then leaf_k else …` tests, ending in the
constant `"no-table-entry"`, which no target admits. An input whose key has no entry (a value first declared at a
replay-only binding) is therefore an encoder failure, never a silent mapping. The tree's shape never depends on the
leaves, so every evaluation path, and its verification work, is the same on probes and on mixed tables.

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
  nonvacuity, and one clean probe shows that some input has a source answer (C2).
- `budget-could-bind`: at some binding, the shared work plus, per cell, the largest work under any local choice
  exceeds `budget_work` (this conservative bound covers untested combinations).
- `cell-work-not-measured`, `shared-work-differs-between-probes`, `native-report-check-failed`.
- `replay-allowance-below-selected-designs`, `replay-disagrees`: a replay that is not Found, or whose measured work
  differs from the predicted sum, at a binding of J.

A replay refuted only at a replay-only binding is listed with its own counterexample and gets no expanded scope; the
folds at J stand. Only a replayed design that is Found at every binding of J ∪ R gets the scope "finite checked at …
J ∪ R"; survivors that were not replayed keep the folds' scope.

## Outputs

`result.json` (`zal/shift-joint-search-result/1`), `decoders.jsonl`, `case-split.json`, `cells.jsonl` (every probe's
native cell records), `negatives.jsonl` (`zal/shift-joint-negative/1`: one counterexample per refuted local choice,
cell and binding, with the first witness and the native evidence file), and the judge's own `runs/` and `replays/`.
`search --plan` admits the request and reports the counts and allowances without judging.

## What this does not claim

- Nothing outside the listed bindings, the declared grammar and the declared images.
- One-step transfer on every invariant-admissible state, as the judge checks; not trace equivalence.
- The packed route of DESIGN.md (one probe per branch-local menu index) is not built; every decoder is probed whole.
- No pair negative memory: a negative here is already scoped to one table entry with one decoder, which is where
  Crucible PR #75's pair rules would plug in.

## Prior art

The one-axis product is the independent join of version spaces (Lau et al. 2003, Definition 3, Theorem 2) and
EUSolver's point-wise specifications; conditioning on the shared decoder and the first-axis map is FAQ-style
variable elimination (Abo Khamis et al. 2016); the folds are algebraic dynamic programming products, with
Baril et al. (2026, Example 7) for why an empty fibre leaves no argmin.
