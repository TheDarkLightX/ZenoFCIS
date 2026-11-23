/-
Retained-summary admission.

A retained summary `σ` of a world answers a new question `q` exactly when `q` factors through `σ`.
Otherwise two worlds have the same summary and different answers. The finite form is a checker:
`collision?` either returns such a pair or certifies the lookup table `table`.
-/
import Std

namespace MetaKernel.Summary

universe u v w

variable {W : Type u} {S : Type v} {A : Type w}

/-- The question is answerable from the summary: a partial decoder returns the answer on every
    summary that some world attains. -/
def Factors (σ : W → S) (q : W → A) : Prop :=
  ∃ f : S → Option A, ∀ wd, f (σ wd) = some (q wd)

/-- Two worlds with the same summary and different answers. -/
def Collision (σ : W → S) (q : W → A) : Prop :=
  ∃ w₁ w₂, σ w₁ = σ w₂ ∧ q w₁ ≠ q w₂

/-- Reading: if two worlds have the same summary and different answers, no decoder answers the
    question from the summary. -/
theorem collision_blocks {σ : W → S} {q : W → A} (h : Collision σ q) : ¬ Factors σ q := by
  obtain ⟨w₁, w₂, hs, hq⟩ := h
  rintro ⟨f, hf⟩
  have h₁ := hf w₁
  have h₂ := hf w₂
  rw [hs, h₂] at h₁
  exact hq (Option.some.inj h₁).symm

/-- Reading: a question is answerable from a summary if and only if worlds with equal summaries
    have equal answers. -/
theorem factors_iff_respects (σ : W → S) (q : W → A) :
    Factors σ q ↔ ∀ w₁ w₂, σ w₁ = σ w₂ → q w₁ = q w₂ := by
  constructor
  · rintro ⟨f, hf⟩ w₁ w₂ hs
    have h₁ := hf w₁
    rw [hs, hf w₂] at h₁
    exact (Option.some.inj h₁).symm
  · intro h
    classical
    refine ⟨fun s => if hs : ∃ wd, σ wd = s then some (q (Classical.choose hs)) else none, ?_⟩
    intro wd
    have hs : ∃ w', σ w' = σ wd := ⟨wd, rfl⟩
    show (if hs : ∃ w', σ w' = σ wd then some (q (Classical.choose hs)) else none) = some (q wd)
    rw [dif_pos hs, h _ _ (Classical.choose_spec hs)]

/-- Reading: a question is not answerable from a summary if and only if two worlds have the same
    summary and different answers. -/
theorem not_factors_iff_collision (σ : W → S) (q : W → A) :
    ¬ Factors σ q ↔ Collision σ q := by
  constructor
  · intro hn
    apply Classical.byContradiction
    intro hc
    apply hn
    rw [factors_iff_respects]
    intro w₁ w₂ hs
    apply Classical.byContradiction
    intro hq
    exact hc ⟨w₁, w₂, hs, hq⟩
  · exact collision_blocks

/-! ## The finite form: a checker with its certificate -/

section Finite
variable [DecidableEq S] [DecidableEq A]

/-- The lookup table read off a finite list of worlds: the answer of the first world with that
    summary. -/
def table (σ : W → S) (q : W → A) (ws : List W) (s : S) : Option A :=
  (ws.find? (fun wd => decide (σ wd = s))).map q

/-- `w₂` has the summary of `w₁` and a different answer. -/
def clash (σ : W → S) (q : W → A) (w₁ w₂ : W) : Bool :=
  decide (σ w₂ = σ w₁) && !decide (q w₂ = q w₁)

/-- Search a finite list of worlds for a same-summary, different-answer pair. -/
def collision? (σ : W → S) (q : W → A) : List W → Option (W × W)
  | [] => none
  | w₁ :: rest =>
    match rest.find? (clash σ q w₁) with
    | some w₂ => some (w₁, w₂)
    | none => collision? σ q rest

/-- Reading: `clash` is true exactly when the second world has the summary of the first and a
    different answer. -/
theorem clash_iff (σ : W → S) (q : W → A) (w₁ w₂ : W) :
    clash σ q w₁ w₂ = true ↔ σ w₂ = σ w₁ ∧ q w₂ ≠ q w₁ := by
  simp [clash]

/-- Reading: a pair returned by the search is in the list, has equal summaries and has different
    answers. -/
theorem collision?_sound (σ : W → S) (q : W → A) :
    ∀ (ws : List W) (w₁ w₂ : W), collision? σ q ws = some (w₁, w₂) →
      w₁ ∈ ws ∧ w₂ ∈ ws ∧ σ w₁ = σ w₂ ∧ q w₁ ≠ q w₂ := by
  intro ws
  induction ws with
  | nil => intro w₁ w₂ h; simp [collision?] at h
  | cons a rest ih =>
    intro w₁ w₂ h
    unfold collision? at h
    split at h
    · rename_i b hb
      have hpair := Option.some.inj h
      have h1 : a = w₁ := congrArg Prod.fst hpair
      have h2 : b = w₂ := congrArg Prod.snd hpair
      subst h1 h2
      have hc := (clash_iff σ q a b).mp (List.find?_some hb)
      exact ⟨List.mem_cons_self, List.mem_cons_of_mem _ (List.mem_of_find?_eq_some hb),
        hc.1.symm, fun e => hc.2 e.symm⟩
    · obtain ⟨m₁, m₂, hs, hq⟩ := ih w₁ w₂ h
      exact ⟨List.mem_cons_of_mem _ m₁, List.mem_cons_of_mem _ m₂, hs, hq⟩

/-- Reading: if the search returns nothing, any two worlds of the list with equal summaries have
    equal answers. -/
theorem collision?_complete (σ : W → S) (q : W → A) :
    ∀ (ws : List W), collision? σ q ws = none →
      ∀ w₁, w₁ ∈ ws → ∀ w₂, w₂ ∈ ws → σ w₁ = σ w₂ → q w₁ = q w₂ := by
  intro ws
  induction ws with
  | nil => intro _ w₁ h₁; exact absurd h₁ (by simp)
  | cons a rest ih =>
    intro h
    unfold collision? at h
    split at h
    · exact absurd h (by simp)
    · rename_i hnone
      have hrest : ∀ b, b ∈ rest → σ b = σ a → q b = q a := by
        intro b hb hs
        have hcl := List.find?_eq_none.mp hnone b hb
        apply Decidable.byContradiction
        intro hq
        exact hcl ((clash_iff σ q a b).mpr ⟨hs, hq⟩)
      intro w₁ h₁ w₂ h₂ hs
      rcases List.mem_cons.mp h₁ with e₁ | m₁ <;> rcases List.mem_cons.mp h₂ with e₂ | m₂
      · rw [e₁, e₂]
      · rw [e₁] at hs ⊢; exact (hrest w₂ m₂ hs.symm).symm
      · rw [e₂] at hs ⊢; exact hrest w₁ m₁ hs
      · exact ih h w₁ m₁ w₂ m₂ hs

/-- Reading: if the search returns nothing, the lookup table returns the right answer on the
    summary of every world of the list. -/
theorem table_answers (σ : W → S) (q : W → A) (ws : List W)
    (h : collision? σ q ws = none) : ∀ wd, wd ∈ ws → table σ q ws (σ wd) = some (q wd) := by
  intro wd hw
  unfold table
  cases hf : ws.find? (fun x => decide (σ x = σ wd)) with
  | none =>
    have := List.find?_eq_none.mp hf wd hw
    exact absurd (by simp) this
  | some b =>
    have hb : σ b = σ wd := by simpa using List.find?_some hf
    have hq := collision?_complete σ q ws h b (List.mem_of_find?_eq_some hf) wd hw hb
    simp [hq]

/-- Reading (admission, finite form): on a finite list of worlds, a decoder answering the question
    from the summary exists if and only if the search finds no same-summary, different-answer
    pair. -/
theorem finite_admission (σ : W → S) (q : W → A) (ws : List W) :
    (∃ f : S → Option A, ∀ wd, wd ∈ ws → f (σ wd) = some (q wd)) ↔ collision? σ q ws = none := by
  constructor
  · rintro ⟨f, hf⟩
    cases hc : collision? σ q ws with
    | none => rfl
    | some pr =>
      obtain ⟨w₁, w₂⟩ := pr
      obtain ⟨m₁, m₂, hs, hq⟩ := collision?_sound σ q ws w₁ w₂ hc
      have h₁ := hf w₁ m₁
      rw [hs, hf w₂ m₂] at h₁
      exact absurd (Option.some.inj h₁).symm hq
  · intro h
    exact ⟨table σ q ws, table_answers σ q ws h⟩

end Finite

/-! ## A probe that covers every value of an omitted coordinate

A summary that omits a coordinate puts candidates that differ in it into one class. A run-time
probe evaluates some members of each class. The two statements below say what a probe that covers
every value of every omitted coordinate does and does not refute. -/

section Probe
variable {V : Type v}

/-- The probed members cover a coordinate on a class: every member of the class has its value of
    that coordinate in common with some probed member. -/
def Covers (coord : W → V) (members probes : List W) : Prop :=
  ∀ w, w ∈ members → ∃ p, p ∈ probes ∧ coord p = coord w

/-- Reading: when the answers on a class depend on one omitted coordinate only, and the probed
    members cover every value of that coordinate and all give one answer, then every member of the
    class gives that answer. So a class with two different answers is refuted by such a probe. -/
theorem value_cover_refutes_one_coordinate {coord : W → V} {q : W → A} {members probes : List W}
    (g : V → A) (depends : ∀ w, w ∈ members → q w = g (coord w))
    (probed : ∀ p, p ∈ probes → p ∈ members)
    (cover : Covers coord members probes) (a : A) (agree : ∀ p, p ∈ probes → q p = a) :
    ∀ w, w ∈ members → q w = a := by
  intro w hw
  obtain ⟨p, hp, hc⟩ := cover w hw
  rw [depends w hw, ← hc, ← depends p (probed p hp)]
  exact agree p hp

/-- Reading: covering every value of every coordinate does not refute a joint dependence: three
    probed members cover both values of both coordinates and agree, and a fourth member of the
    class answers differently. -/
theorem value_cover_misses_joint_dependence :
    ∃ (members probes : List (Bool × Bool)) (q : Bool × Bool → Bool),
      (∀ p, p ∈ probes → p ∈ members) ∧
        Covers Prod.fst members probes ∧ Covers Prod.snd members probes ∧
        (∀ p, p ∈ probes → q p = false) ∧ ∃ w, w ∈ members ∧ q w = true := by
  refine ⟨[(false, false), (false, true), (true, false), (true, true)],
    [(false, false), (false, true), (true, false)], fun w => w.1 && w.2, ?_, ?_, ?_, ?_, ?_⟩
  · decide
  · unfold Covers; decide
  · unfold Covers; decide
  · decide
  · exact ⟨(true, true), by decide, rfl⟩

end Probe

#print axioms value_cover_refutes_one_coordinate
#print axioms value_cover_misses_joint_dependence
#print axioms collision_blocks
#print axioms factors_iff_respects
#print axioms not_factors_iff_collision
#print axioms clash_iff
#print axioms collision?_sound
#print axioms collision?_complete
#print axioms table_answers
#print axioms finite_admission

end MetaKernel.Summary
