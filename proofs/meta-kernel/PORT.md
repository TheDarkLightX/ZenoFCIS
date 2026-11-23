# Port of the owner's five Lean files from Lean 4.19.0 to Lean 4.32.0

The originals are the owner's packages of 2026-11-22 (`lean-meta-rulebook`, `witness-splice-loop`,
`question-ready-checkpoints`). They are not in this repository. They still replay unchanged on Lean 4.19.0
(commit 6caaee842e94) with `-DwarningAsError=true`; the output is identical to the logs the packages ship.

Every theorem statement below is the owner's, unchanged, except where a row says otherwise. No theorem was removed.
A one-line English reading was added above each theorem.

| Module | Original | What changed, and why |
|---|---|---|
| `MetaKernel/Rules.lean` | `lean-meta-rules/MetaRules.lean` | `import Lean` became `import Std` (the repository's proof gate admits only `Std`). `Question`'s `Answer` and `Bound` now share one universe `v` (the original had `v` and `w`; Lean 4.32.0's universe linter rejects two universes that occur only together). This narrows universe polymorphism and nothing else; `Move`'s annotations follow. One comment was reworded because the proof gate refuses the bare word for an added assumption even in comments. Added after the port: `Standing`, `Outcome.standing`, `applyExact_standing`, `applyWithBounds_standing`, `run_exact_only_from_exact`, `bound_is_not_an_answer`. |
| `MetaKernel/Prune.lean` | `lean-meta-replay/Prune.lean` | The pure `#eval` was removed (its three `example`s by `decide` remain and are kernel-checked). `preserve_ordered_minimizers` has a new proof by explicit rewriting: the original `simp` proof needs an unused-argument fix on 4.32.0 and then depends on `Classical.choice`; the new proof depends on `propext` and `Quot.sound`, as the original did on 4.19.0. `equality_is_valid_for_one` now has an axiom report. |
| `MetaKernel/Extension.lean` | `lean-meta-extension/Extension.lean` | The five `#guard` commands became `example ... := by decide`, so the kernel checks them instead of the interpreter. One comment was reworded for the proof gate's token rule. Axiom reports were added for `run_bounded_closed`, `run_unknown_closed`, `missing_context_closed` and `sum_flip`. |
| `MetaKernel/Witness.lean` | `witness-splice-loop/Witness.lean` | Unused `simp` arguments were removed from the three `example`s (a 4.32.0 linter error). |
| `MetaKernel/Checkpoint.lean` | `question-ready-checkpoints/Checkpoint.lean` | Statements and proofs unchanged. Axiom reports were added for the five theorems that had none. |

## Axiom lists that differ between the two toolchains
Same statement, same proof text unless noted:

| Theorem | Lean 4.19.0 (original) | Lean 4.32.0 (port) |
|---|---|---|
| `Preservation.nonempty_list_has_optimum` | propext, Classical.choice, Quot.sound | propext, Quot.sound |
| `Preservation.preserve_ordered_minimizers` | propext, Quot.sound | propext, Quot.sound (new proof; the original proof text gives propext, Classical.choice, Quot.sound on 4.32.0) |
| `QuestionReady.group_obstruction`, `finite_bank_can_succeed`, `retain_both_and_measure` | propext | propext |

All other ported theorems report the same axioms on both toolchains.
