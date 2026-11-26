/-
Witness splice: when an old counterexample is still a counterexample.

Port of the owner's `witness-splice-loop/Witness.lean` (Lean 4.19.0) to Lean 4.32.0. Differences
from the original are listed in `PORT.md`. The general statements are in `MetaKernel/Reuse.lean`.
-/
import Std
namespace WitnessSplice

structure Scope (W : Type) where
  legal : W → Prop
  residual : W → Int

def Distinguishes {W : Type} (s : Scope W) (w : W) : Prop :=
  s.legal w ∧ s.residual w ≠ 0

/-- Reading: a witness that was legal with a nonzero residual stays one after a revision if it is
    still legal and its residual is unchanged. Enough evidence to reuse an exact witness, not to
    translate a whole class. -/
theorem reuse {W : Type} {old new : Scope W} {w : W}
    (negative : Distinguishes old w)
    (legalNow : new.legal w)
    (preservedResidual : new.residual w = old.residual w) :
    Distinguishes new w := by
  exact ⟨legalNow, preservedResidual ▸ negative.2⟩

/-- A repair remains a refutation only for the destination scope, and only
    has the claimed edit optimum when the quantified cost obligation holds. -/
structure Nearest {W : Type} (s : Scope W) (dist : W → Nat) where
  w : W
  refutes : Distinguishes s w
  minimal : ∀ w', Distinguishes s w' → dist w ≤ dist w'

def old : Scope Bool := ⟨fun _ => True, fun b => if b then 1 else 0⟩
def changedScore : Scope Bool := ⟨fun _ => True, fun _ => 0⟩
def changedLegal : Scope Bool := ⟨fun b => b = false, old.residual⟩
example : Distinguishes old true := by simp [Distinguishes, old]
example : ¬ Distinguishes changedScore true := by simp [Distinguishes, changedScore]
example : ¬ Distinguishes changedLegal true := by simp [Distinguishes, changedLegal]
#print axioms reuse

end WitnessSplice
