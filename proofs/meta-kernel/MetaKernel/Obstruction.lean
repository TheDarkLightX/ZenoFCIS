/-
The indistinguishable-group obstruction and its constructive converse.

`QuestionReady.group_obstruction` says a blocked indistinguishable group defeats every policy. Here it
is relativised to the tests that are available and the actions that were kept, and the converse is
proved for finite lists: when no group is blocked, a policy is built. So a blocked group is the only
obstruction.
-/
import MetaKernel.Checkpoint

namespace MetaKernel.Obstruction
open QuestionReady

/-- Reading: a policy that asks only available tests returns the same action under two observation
    functions that agree on the available tests. -/
theorem run_congr_allowed {T A : Type} {tests : T → Prop} {kept : A → Prop}
    (p : Policy T A) (h : p.allowed tests kept) {f g : T → Bool}
    (agree : ∀ t, tests t → f t = g t) : p.run f = p.run g := by
  induction p with
  | finish a => rfl
  | ask t left right ihl ihr =>
    change tests t ∧ left.allowed tests kept ∧ right.allowed tests kept at h
    simp only [Policy.run, agree t h.1, ihl h.2.1, ihr h.2.2]

/-- Reading: if every world of a group gives the same outcome as a reference on every available
    test, and every kept action fails to be safe in some world of the group, then no policy that asks only
    available tests and returns only kept actions is safe in every world of the group. -/
theorem group_obstruction_allowed {W T A : Type} {obs : W → T → Bool}
    {safe : W → A → Prop} {tests : T → Prop} {kept : A → Prop}
    {group : W → Prop} {reference : W}
    (same : ∀ wd, group wd → ∀ t, tests t → obs wd t = obs reference t)
    (blocked : ∀ a, kept a → ∃ wd, group wd ∧ ¬ safe wd a) :
    ¬ ∃ p : Policy T A, p.allowed tests kept ∧ ∀ wd, group wd → safe wd (p.run (obs wd)) := by
  rintro ⟨p, allowed, succeeds⟩
  obtain ⟨wd, inGroup, notSafe⟩ :=
    blocked (p.run (obs reference)) (run_returns_saved p allowed (obs reference))
  have eq := run_congr_allowed p allowed (same wd inGroup)
  exact notSafe (eq ▸ succeeds wd inGroup)

/-- Reading: the ask-everything policy asks only the listed tests and returns only selector values. -/
theorem observeAll_allowed {T A : Type} {tests : T → Prop} {kept : A → Prop} :
    ∀ (ts : List T) (finish : List Bool → A), (∀ t, t ∈ ts → tests t) →
      (∀ v, kept (finish v)) → (observeAll ts finish).allowed tests kept := by
  intro ts
  induction ts with
  | nil => intro finish _ hk; exact hk []
  | cons t rest ih =>
    intro finish ht hk
    exact ⟨ht t (by simp),
      ih _ (fun t' h' => ht t' (List.mem_cons_of_mem _ h')) (fun v => hk (false :: v)),
      ih _ (fun t' h' => ht t' (List.mem_cons_of_mem _ h')) (fun v => hk (true :: v))⟩

section Finite
variable {W T A : Type}

/-- Action `a` is safe in every listed world whose outcome vector is `v`. -/
def classSafe (obs : W → T → Bool) (safe : W → A → Bool) (worlds : List W) (tests : List T)
    (v : List Bool) (a : A) : Bool :=
  worlds.all (fun wd => !decide (tests.map (obs wd) = v) || safe wd a)

/-- The selector of the constructed policy: the first kept action that is safe for the whole
    class of worlds with outcome vector `v`, or `a₀` when there is none. -/
def selector (obs : W → T → Bool) (safe : W → A → Bool) (worlds : List W) (tests : List T)
    (kept : List A) (a₀ : A) (v : List Bool) : A :=
  (kept.find? (classSafe obs safe worlds tests v)).getD a₀

/-- Reading: `classSafe` is true exactly when the action is safe in every listed world whose
    outcome vector is the given one. -/
theorem classSafe_iff (obs : W → T → Bool) (safe : W → A → Bool) (worlds : List W)
    (tests : List T) (v : List Bool) (a : A) :
    classSafe obs safe worlds tests v a = true ↔
      ∀ wd, wd ∈ worlds → tests.map (obs wd) = v → safe wd a = true := by
  simp only [classSafe, List.all_eq_true, Bool.or_eq_true, Bool.not_eq_true',
    decide_eq_false_iff_not]
  constructor
  · intro h wd hw hv
    rcases h wd hw with hn | hs
    · exact absurd hv hn
    · exact hs
  · intro h wd hw
    by_cases hv : tests.map (obs wd) = v
    · exact Or.inr (h wd hw hv)
    · exact Or.inl hv

/-- Reading (the characterisation): for finite lists of worlds, available tests and kept actions,
    a policy that asks only available tests, returns only kept actions and is safe in every listed
    world exists if and only if some action is kept and, for every listed world, one kept action is
    safe in all listed worlds that give the same outcome on every available test. The kept-action
    list must be nonempty even when no worlds are listed. -/
theorem policy_exists_iff_no_blocked_group (obs : W → T → Bool) (safe : W → A → Bool)
    (worlds : List W) (tests : List T) (kept : List A) :
    (∃ p : Policy T A, p.allowed (fun t => t ∈ tests) (fun a => a ∈ kept) ∧
        ∀ wd, wd ∈ worlds → safe wd (p.run (obs wd)) = true) ↔
    (kept ≠ [] ∧ ∀ w₀, w₀ ∈ worlds → ∃ a, a ∈ kept ∧
        ∀ wd, wd ∈ worlds → (∀ t, t ∈ tests → obs wd t = obs w₀ t) → safe wd a = true) := by
  constructor
  · rintro ⟨p, allowed, succeeds⟩
    refine ⟨List.ne_nil_of_mem (run_returns_saved p allowed (fun _ => false)), ?_⟩
    intro w₀ _
    refine ⟨p.run (obs w₀), run_returns_saved p allowed (obs w₀), ?_⟩
    intro wd hw agree
    rw [← run_congr_allowed p allowed agree]
    exact succeeds wd hw
  · rintro ⟨hne, hclass⟩
    cases hk : kept with
    | nil => exact absurd hk hne
    | cons a₀ restKept =>
      rw [← hk]
      have ha₀ : a₀ ∈ kept := by rw [hk]; simp
      refine ⟨observeAll tests (selector obs safe worlds tests kept a₀), ?_, ?_⟩
      · apply observeAll_allowed tests _ (fun t ht => ht)
        intro v
        unfold selector
        cases hf : kept.find? (classSafe obs safe worlds tests v) with
        | none => exact ha₀
        | some a => exact List.mem_of_find?_eq_some hf
      · intro wd hw
        rw [observeAll_correct]
        obtain ⟨a, hak, hsafe⟩ := hclass wd hw
        have hcs : classSafe obs safe worlds tests (tests.map (obs wd)) a = true := by
          rw [classSafe_iff]
          intro w' hw' hv
          exact hsafe w' hw' (fun t ht => List.map_inj_left.mp hv t ht)
        unfold selector
        cases hf : kept.find? (classSafe obs safe worlds tests (tests.map (obs wd))) with
        | none => exact absurd hcs (List.find?_eq_none.mp hf a hak)
        | some a' =>
          exact (classSafe_iff obs safe worlds tests _ a').mp (List.find?_some hf) wd hw rfl

/-- Reading (the witness of impossibility): when some action is kept, no such policy exists if and
    only if some listed world's class is blocked: every kept action fails to be safe in a listed world
    that gives the same outcome on every available test. -/
theorem no_policy_iff_blocked_group (obs : W → T → Bool) (safe : W → A → Bool)
    (worlds : List W) (tests : List T) (kept : List A) (hne : kept ≠ []) :
    (¬ ∃ p : Policy T A, p.allowed (fun t => t ∈ tests) (fun a => a ∈ kept) ∧
        ∀ wd, wd ∈ worlds → safe wd (p.run (obs wd)) = true) ↔
    (∃ w₀, w₀ ∈ worlds ∧ ∀ a, a ∈ kept → ∃ wd, wd ∈ worlds ∧
        (∀ t, t ∈ tests → obs wd t = obs w₀ t) ∧ safe wd a = false) := by
  rw [policy_exists_iff_no_blocked_group]
  constructor
  · intro hn
    apply Classical.byContradiction
    intro hno
    apply hn
    refine ⟨hne, ?_⟩
    intro w₀ hw₀
    apply Classical.byContradiction
    intro hna
    apply hno
    refine ⟨w₀, hw₀, ?_⟩
    intro a hak
    apply Classical.byContradiction
    intro hnw
    apply hna
    refine ⟨a, hak, ?_⟩
    intro wd hw agree
    cases hs : safe wd a with
    | true => rfl
    | false => exact absurd ⟨wd, hw, agree, hs⟩ hnw
  · rintro ⟨w₀, hw₀, hblocked⟩ ⟨_, hclass⟩
    obtain ⟨a, hak, hsafe⟩ := hclass w₀ hw₀
    obtain ⟨wd, hw, agree, hfalse⟩ := hblocked a hak
    rw [hsafe wd hw agree] at hfalse
    exact Bool.noConfusion hfalse

end Finite

#print axioms run_congr_allowed
#print axioms group_obstruction_allowed
#print axioms observeAll_allowed
#print axioms classSafe_iff
#print axioms policy_exists_iff_no_blocked_group
#print axioms no_policy_iff_blocked_group

end MetaKernel.Obstruction
