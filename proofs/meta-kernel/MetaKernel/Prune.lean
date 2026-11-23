/-
A pruning certificate depends on the question.

Port of the owner's `lean-meta-replay/Prune.lean` (Lean 4.19.0) to Lean 4.32.0. Differences from the
original are listed in `PORT.md`. Costs are mathematical integers, not machine arithmetic.
-/
import Std

universe u

namespace Preservation

-- A finite candidate family can be represented by List membership. The
-- theorems below also work for infinite families if minima are attained.
def Optimal {α : Type u} (score : α → Int) (P : α → Prop) (a : α) : Prop :=
  P a ∧ ∀ x, P x → score a ≤ score x

def WeakCertificate {α : Type u} (score : α → Int) (C R : α → Prop) : Prop :=
  ∀ x, C x → ¬ R x → ∃ y, R y ∧ score y ≤ score x

def StrictCertificate {α : Type u} (score : α → Int) (C R : α → Prop) : Prop :=
  ∀ x, C x → ¬ R x → ∃ y, R y ∧ score y < score x

/-- Reading: for a retained family inside the original family and under a weak certificate, an
    optimum of the retained family is an optimum of the original family. -/
theorem retained_optimum_is_valid {α : Type u} {score : α → Int}
    {C R : α → Prop} (subset : ∀ x, R x → C x)
    (cert : WeakCertificate score C R)
    {a : α} (ha : Optimal score R a) : Optimal score C a := by
  rcases ha with ⟨haR, hmin⟩
  refine ⟨subset a haR, ?_⟩
  intro x hx
  classical
  by_cases h : R x
  · exact hmin x h
  · rcases cert x hx h with ⟨y, hy, hle⟩
    exact Int.le_trans (hmin y hy) hle

/-- Reading: for a retained family inside the original family and under a weak certificate, a
    retained optimum and any original optimum have the same score. -/
theorem recorded_optimum_values_agree {α : Type u} {score : α → Int}
    {C R : α → Prop} (subset : ∀ x, R x → C x)
    (cert : WeakCertificate score C R)
    {a b : α} (aOptimal : Optimal score R a) (bOptimal : Optimal score C b) :
    score a = score b := by
  have ha := retained_optimum_is_valid subset cert aOptimal
  exact Int.le_antisymm (ha.2 b bOptimal.1) (bOptimal.2 a ha.1)

/-- Reading: for a retained family inside the original family and under a strict certificate, the
    retained family and the original family have exactly the same optima. -/
theorem strict_preserves_all_ties {α : Type u} {score : α → Int}
    {C R : α → Prop} (subset : ∀ x, R x → C x)
    (strict : StrictCertificate score C R) (a : α) :
    Optimal score R a ↔ Optimal score C a := by
  constructor
  · intro ha
    apply retained_optimum_is_valid subset _ ha
    intro x hx hdrop
    rcases strict x hx hdrop with ⟨y, hy, hlt⟩
    exact ⟨y, hy, Int.le_of_lt hlt⟩
  · intro ha
    classical
    have hr : R a := by
      apply Classical.byContradiction
      intro hdrop
      rcases strict a ha.1 hdrop with ⟨y, hy, hlt⟩
      exact (Int.not_lt.mpr (ha.2 y (subset y hy))) hlt
    exact ⟨hr, fun x hx => ha.2 x (subset x hx)⟩

-- A direct all-ties criterion is available when the
-- declared global minimum is known; strict pairwise domination is
-- one easy way to prove the exclusion of ties.
/-- Reading: for a retained family inside the original family, and given one original optimum that
    was retained, the retained family has exactly the original optima if and only if every dropped
    candidate scores strictly above that optimum. -/
theorem preserving_ties_exact_criterion {α : Type u} {score : α → Int}
    {C R : α → Prop} (subset : ∀ x, R x → C x)
    {a : α} (aOptimal : Optimal score C a) (aKept : R a) :
    (∀ x, Optimal score R x ↔ Optimal score C x) ↔
    (∀ x, C x → ¬R x → score a < score x) := by
  constructor
  · intro equiv x hx hdrop
    have hle := aOptimal.2 x hx
    apply Classical.byContradiction
    intro hn
    have eqv : score x = score a :=
      Int.le_antisymm (Int.not_lt.mp hn) hle
    have xOptimal : Optimal score C x := ⟨hx, by
      intro y hy
      rw [eqv]
      exact aOptimal.2 y hy⟩
    exact hdrop ((equiv x).mpr xOptimal).1
  · intro h x
    apply strict_preserves_all_ties subset _ x
    intro y hy hd
    exact ⟨a, aKept, h y hy hd⟩

/-- Reading: a nonempty list has a member whose score is least among the members. -/
theorem nonempty_list_has_optimum {α : Type u} (score : α → Int)
    (members : List α) (hne : members ≠ []) :
    ∃ a, Optimal score (fun x => x ∈ members) a := by
  induction members with
  | nil => exact False.elim (hne rfl)
  | cons a rest ih =>
    by_cases hempty : rest = []
    · subst rest
      exact ⟨a, by simp [Optimal]⟩
    · rcases ih hempty with ⟨b, hb, hopt⟩
      by_cases hle : score a ≤ score b
      · refine ⟨a, by simp, ?_⟩
        intro x hx
        rcases List.mem_cons.mp hx with rfl | hr
        · exact Int.le_refl _
        · exact Int.le_trans hle (hopt x hr)
      · refine ⟨b, List.mem_cons_of_mem _ hb, ?_⟩
        intro x hx
        rcases List.mem_cons.mp hx with rfl | hr
        · exact Int.le_of_lt (Int.not_le.mp hle)
        · exact hopt x hr

/-- Reading: for a nonempty retained list inside the original list and under a weak certificate,
    some retained member is an optimum of both the retained list and the original list. -/
theorem finite_replay_one_optimum {α : Type u} (score : α → Int)
    (all kept : List α) (hne : kept ≠ [])
    (subset : ∀ x, x ∈ kept → x ∈ all)
    (cert : WeakCertificate score (fun x => x ∈ all) (fun x => x ∈ kept)) :
    ∃ a, Optimal score (fun x => x ∈ kept) a ∧ Optimal score (fun x => x ∈ all) a := by
  rcases nonempty_list_has_optimum score kept hne with ⟨a, ha⟩
  exact ⟨a, ha, retained_optimum_is_valid subset cert ha⟩

-- When the implementation literally filters the original ordered list,
-- removing no minimizing occurrence preserves both order and multiplicities.
/-- Reading: if a filter keeps every occurrence whose score is `m`, then the occurrences scoring `m`
    in the filtered list are those of the original list, in the same order and number. -/
theorem preserve_ordered_minimizers {α : Type u} (score : α → Int)
    (m : Int) (keep : α → Bool) (xs : List α)
    (cover : ∀ x, x ∈ xs → score x = m → keep x = true) :
    (xs.filter keep).filter (fun x => score x == m) =
      xs.filter (fun x => score x == m) := by
  induction xs with
  | nil => rfl
  | cons a rest ih =>
    have htail : ∀ x, x ∈ rest → score x = m → keep x = true := by
      intro x hx h
      exact cover x (List.mem_cons_of_mem _ hx) h
    have e := ih htail
    by_cases heq : score a = m
    · have ka := cover a List.mem_cons_self heq
      have hb : (fun x => score x == m) a = true := beq_iff_eq.mpr heq
      rw [List.filter_cons_of_pos ka,
        @List.filter_cons_of_pos _ (fun x => score x == m) a _ hb,
        @List.filter_cons_of_pos _ (fun x => score x == m) a _ hb, e]
    · have hb : ¬ (fun x => score x == m) a = true := fun h => heq (beq_iff_eq.mp h)
      cases ka : keep a
      · rw [List.filter_cons_of_neg (by rw [ka]; exact Bool.false_ne_true),
          @List.filter_cons_of_neg _ (fun x => score x == m) a _ hb, e]
      · rw [List.filter_cons_of_pos ka,
          @List.filter_cons_of_neg _ (fun x => score x == m) a _ hb,
          @List.filter_cons_of_neg _ (fun x => score x == m) a _ hb, e]

def tiedScore (_ : Bool) : Int := 0
def allBool (_ : Bool) : Prop := True
def keepTrue (b : Bool) : Prop := b = true

/-- Reading: keeping only `true` out of two candidates of equal score is a valid weak certificate. -/
theorem equality_is_valid_for_one : WeakCertificate tiedScore allBool keepTrue := by
  intro x _ _
  exact ⟨true, rfl, Int.le_refl _⟩

/-- Reading: in that example `false` is an optimum of the original family and is not an optimum of
    the retained family, so a weak certificate does not keep every optimum. -/
theorem equality_does_not_keep_every_optimum :
    Optimal tiedScore allBool false ∧ ¬ Optimal tiedScore keepTrue false := by
  exact ⟨⟨trivial, fun _ _ => Int.le_refl _⟩, fun h => Bool.noConfusion h.1⟩

def optimalFlags (xs : List Bool) : List Bool := xs.filter (fun b => tiedScore b == 0)
example : optimalFlags [false, true] = [false, true] := by decide
example : optimalFlags [true] = [true] := by decide
example : (optimalFlags [false, true]).length = 2 ∧ (optimalFlags [true]).length = 1 := by decide

#print axioms retained_optimum_is_valid
#print axioms recorded_optimum_values_agree
#print axioms nonempty_list_has_optimum
#print axioms finite_replay_one_optimum
#print axioms strict_preserves_all_ties
#print axioms preserving_ties_exact_criterion
#print axioms equality_is_valid_for_one
#print axioms equality_does_not_keep_every_optimum
#print axioms preserve_ordered_minimizers

end Preservation
