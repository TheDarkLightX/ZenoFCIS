/-
Reuse of earlier evidence after a revision, with its scope.

Generalises the owner's `WitnessSplice.reuse` from an integer residual to any observation of the
judge, and from two scopes to a family of problem versions with a footprint. The limits are
theorems too: neither premise alone is enough, one witness does not translate a class, one
counterexample does not reject a family, and an impossibility prunes only inside its class.
-/
import MetaKernel.Witness

namespace MetaKernel.Reuse

universe u v w x

/-- One version of a problem, as its judge sees a witness: whether the witness is legal, and what
    the judge observes on it. -/
structure Scope (W : Type u) (V : Type v) where
  legal : W → Prop
  verdict : W → V

variable {W : Type u} {V : Type v}

/-- `w` is evidence in scope `s`: it is legal there and the judge's observation on it is marked.
    For a counterexample, `marks` holds of the refuting observations. -/
def Holds (marks : V → Prop) (s : Scope W V) (w : W) : Prop :=
  s.legal w ∧ marks (s.verdict w)

/-- Reading: evidence stays evidence after a revision if the witness is still legal and the judge's
    observation on that witness is unchanged. -/
theorem reuse (marks : V → Prop) {old new : Scope W V} {w : W}
    (evidence : Holds marks old w) (legalNow : new.legal w)
    (sameVerdict : new.verdict w = old.verdict w) : Holds marks new w :=
  ⟨legalNow, sameVerdict ▸ evidence.2⟩

/-- Reading: if legality and the judge's observation of one witness depend only on a footprint of
    the problem version, evidence carries over between any two versions with the same footprint. -/
theorem reuse_of_footprint {P : Type w} {F : Type x} (scope : P → Scope W V)
    (footprint : P → F) (wit : W)
    (reads : ∀ p p', footprint p = footprint p' →
      ((scope p).legal wit → (scope p').legal wit) ∧
      (scope p').verdict wit = (scope p).verdict wit)
    (marks : V → Prop) {old new : P} (sameFootprint : footprint old = footprint new)
    (evidence : Holds marks (scope old) wit) : Holds marks (scope new) wit :=
  reuse marks evidence ((reads old new sameFootprint).1 evidence.1)
    (reads old new sameFootprint).2

/-- The owner's scope, with its integer residual as the observation. -/
def ofSplice {W₀ : Type} (s : WitnessSplice.Scope W₀) : Scope W₀ Int := ⟨s.legal, s.residual⟩

/-- Reading: the owner's `Distinguishes` is `Holds` with "the residual is not zero" as the mark. -/
theorem distinguishes_iff_holds {W₀ : Type} (s : WitnessSplice.Scope W₀) (wit : W₀) :
    WitnessSplice.Distinguishes s wit ↔ Holds (fun r : Int => r ≠ 0) (ofSplice s) wit :=
  Iff.rfl

/-- Reading: the owner's `WitnessSplice.reuse` is the integer-residual instance of `reuse`. -/
theorem splice_reuse_is_instance {W₀ : Type} {old new : WitnessSplice.Scope W₀} {wit : W₀}
    (negative : WitnessSplice.Distinguishes old wit) (legalNow : new.legal wit)
    (preservedResidual : new.residual wit = old.residual wit) :
    WitnessSplice.Distinguishes new wit :=
  reuse (fun r : Int => r ≠ 0) (old := ofSplice old) (new := ofSplice new) negative legalNow
    preservedResidual

/-! ## Scope: what reuse does not give -/

def before : Scope Bool Int := ⟨fun _ => True, fun b => if b then 1 else 0⟩
def scoreChanged : Scope Bool Int := ⟨fun _ => True, fun _ => 0⟩
def legalityChanged : Scope Bool Int := ⟨fun b => b = false, before.verdict⟩
def nonzero (r : Int) : Prop := r ≠ 0

/-- Reading: legality alone is not enough: a witness can stay legal and stop being evidence when
    the judge's observation changes. -/
theorem legality_alone_is_not_enough :
    Holds nonzero before true ∧ scoreChanged.legal true ∧ ¬ Holds nonzero scoreChanged true :=
  ⟨⟨trivial, by show (1 : Int) ≠ 0; decide⟩, trivial, fun h => h.2 rfl⟩

/-- Reading: an unchanged observation alone is not enough: a witness can keep its observation and
    stop being evidence when it stops being legal. -/
theorem same_verdict_alone_is_not_enough :
    Holds nonzero before true ∧ legalityChanged.verdict true = before.verdict true ∧
      ¬ Holds nonzero legalityChanged true :=
  ⟨⟨trivial, by show (1 : Int) ≠ 0; decide⟩, rfl, fun h => Bool.noConfusion h.1⟩

/-- Reading: evidence in an old version, with nothing checked in the new version, does not make
    evidence in the new version. -/
theorem changed_scope_without_recheck_is_unsound :
    ∃ (old new : Scope Bool Int) (wit : Bool), Holds nonzero old wit ∧ ¬ Holds nonzero new wit :=
  ⟨before, scoreChanged, true, ⟨trivial, by show (1 : Int) ≠ 0; decide⟩, fun h => h.2 rfl⟩

def twoWitnesses : Scope Bool Int := ⟨fun _ => True, fun _ => 1⟩
def oneWitnessLeft : Scope Bool Int := ⟨fun _ => True, fun b => if b then 1 else 0⟩

/-- Reading: reusing one witness does not translate a class: both premises can hold for one
    witness while another old witness is no longer evidence. -/
theorem one_witness_does_not_translate_a_class :
    Holds nonzero twoWitnesses true ∧ Holds nonzero twoWitnesses false ∧
      oneWitnessLeft.legal true ∧ oneWitnessLeft.verdict true = twoWitnesses.verdict true ∧
      ¬ Holds nonzero oneWitnessLeft false :=
  ⟨⟨trivial, by show (1 : Int) ≠ 0; decide⟩, ⟨trivial, by show (1 : Int) ≠ 0; decide⟩, trivial, rfl,
    fun h => h.2 rfl⟩

/-- Reading: one counterexample does not reject a family: a family can hold a refuted candidate
    and a candidate that no witness refutes. -/
theorem one_counterexample_does_not_reject_a_family :
    ∃ (refutes : Bool → Unit → Prop) (family : Bool → Prop),
      family true ∧ family false ∧ refutes true () ∧ ¬ ∃ wit, refutes false wit :=
  ⟨fun p _ => p = true, fun _ => True, trivial, trivial, rfl,
    fun ⟨_, h⟩ => Bool.noConfusion h⟩

/-- Reading: an impossibility for a class rules out every candidate in the class. -/
theorem impossibility_prunes_in_scope {C : Type u} (inClass valid : C → Prop)
    (impossible : ∀ p, inClass p → ¬ valid p) {p : C} (hp : inClass p) : ¬ valid p :=
  impossible p hp

/-- Reading: an impossibility for a class says nothing outside the class: a candidate outside it
    can be valid. -/
theorem impossibility_does_not_prune_outside_scope :
    ∃ (inClass valid : Bool → Prop),
      (∀ p, inClass p → ¬ valid p) ∧ ¬ inClass true ∧ valid true :=
  ⟨fun p => p = false, fun p => p = true,
    fun _ hp hv => Bool.noConfusion (hp.symm.trans hv), fun h => Bool.noConfusion h, rfl⟩

/-- Reading: a witness that is still a counterexample and lies at distance zero is a nearest
    counterexample. -/
theorem reused_witness_is_nearest {W₀ : Type} (s : WitnessSplice.Scope W₀) (dist : W₀ → Nat)
    (wit : W₀)
    (refutes : WitnessSplice.Distinguishes s wit) (zero : dist wit = 0) :
    ∃ n : WitnessSplice.Nearest s dist, n.w = wit :=
  ⟨⟨wit, refutes, fun _ _ => by rw [zero]; exact Nat.zero_le _⟩, rfl⟩

#print axioms reuse
#print axioms reuse_of_footprint
#print axioms distinguishes_iff_holds
#print axioms splice_reuse_is_instance
#print axioms legality_alone_is_not_enough
#print axioms same_verdict_alone_is_not_enough
#print axioms changed_scope_without_recheck_is_unsound
#print axioms one_witness_does_not_translate_a_class
#print axioms one_counterexample_does_not_reject_a_family
#print axioms impossibility_prunes_in_scope
#print axioms impossibility_does_not_prune_outside_scope
#print axioms reused_witness_is_nearest

end MetaKernel.Reuse
