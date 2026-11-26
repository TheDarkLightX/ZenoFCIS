# Port of five Lean files from Lean 4.19.0 to Lean 4.32.0

The original files come from the packages `lean-meta-rulebook`, `witness-splice-loop` and
`question-ready-checkpoints` of 2026-11-22. They are not in this repository. They still replay unchanged on
Lean 4.19.0 (commit 6caaee842e94) with `-DwarningAsError=true`; the output is identical to the logs the packages
ship.

Every ported theorem statement is the original statement, unchanged, except where a row says otherwise. No
theorem was removed. Each theorem now has an English reading in the doc comment above it; where the original
had a doc comment, the reading replaces or extends it.

The repository's proof gate refuses any Lean warning. It also refuses some words anywhere in a proof source,
comments included, among them `axiom`, `unsafe` and `#eval`.

| Module | Original | What changed, and why |
|---|---|---|
| `MetaKernel/Rules.lean` | `lean-meta-rules/MetaRules.lean` | `import Lean` became `import Std` (the proof gate admits only `Std` and the library's own modules). `Question`'s `Answer` and `Bound` now share one universe `v` (the original had `v` and `w`). Lean 4.32.0's universe linter warns when two universes occur only together, and the gate refuses the warning. This narrows universe polymorphism and nothing else; `Move`'s universe annotations follow. One comment was reworded to avoid the word `axiom`. Added after the port: `Standing`, `Outcome.standing`, `applyExact_standing`, `applyWithBounds_standing`, `run_exact_only_from_exact`, `bound_is_not_an_answer`. |
| `MetaKernel/Prune.lean` | `lean-meta-replay/Prune.lean` | The pure `#eval` was removed, because the gate refuses `#eval`. The three `example`s that check the same values by `decide` remain and are kernel-checked. `preserve_ordered_minimizers` has a new proof by explicit rewriting. On 4.32.0 the original `simp` proof has an unused `simp` argument, which the linter warns about; with that argument removed, the proof depends on `Classical.choice`. The new proof depends on `propext` and `Quot.sound`, as the original did on 4.19.0. `equality_is_valid_for_one` now has an axiom report. |
| `MetaKernel/Extension.lean` | `lean-meta-extension/Extension.lean` | The five `#guard` commands became `example ... := by decide`, so the kernel checks them instead of the interpreter. One comment was reworded to avoid the word `unsafe`. Axiom reports were added for `run_bounded_closed`, `run_unknown_closed`, `missing_context_closed` and `sum_flip`. |
| `MetaKernel/Witness.lean` | `witness-splice-loop/Witness.lean` | Unused `simp` arguments were removed from the three `example`s (a linter warning on 4.32.0). |
| `MetaKernel/Checkpoint.lean` | `question-ready-checkpoints/Checkpoint.lean` | Statements and proofs unchanged. Axiom reports were added for the five theorems that had none. |

## Axiom lists that differ between the two toolchains
Same statement, same proof text unless noted:

| Theorem | Lean 4.19.0 (original) | Lean 4.32.0 (port) |
|---|---|---|
| `Preservation.nonempty_list_has_optimum` | propext, Classical.choice, Quot.sound | propext, Quot.sound |
| `Preservation.preserve_ordered_minimizers` | propext, Quot.sound | propext, Quot.sound (new proof; the original proof text gives propext, Classical.choice, Quot.sound on 4.32.0) |

All other ported theorems report the same axioms on both toolchains. For the ten theorems that had no axiom
report in the originals, the 4.19.0 list comes from the original file with `#print axioms` lines added.
