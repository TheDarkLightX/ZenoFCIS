/-
Checkpoints and questions must fit each other.

Port of `question-ready-checkpoints/Checkpoint.lean` (Lean 4.19.0) to Lean 4.32.0; the
statements and proofs are unchanged. The characterisation is in `MetaKernel/Obstruction.lean`.
-/
import Std

namespace QuestionReady

/-- The grammar of deterministic policies. Later choices can depend on earlier outcomes. -/
inductive Policy (Test Action : Type)
  | finish (a : Action)
  | ask (t : Test) (ifFalse ifTrue : Policy Test Action)

def Policy.run {Test Action : Type} (obs : Test → Bool) : Policy Test Action → Action
  | .finish a => a
  | .ask t p q => if obs t then q.run obs else p.run obs

def Policy.allowed {Test Action : Type} (tests : Test → Prop)
    (kept : Action → Prop) : Policy Test Action → Prop
  | .finish a => kept a
  | .ask t p q => tests t ∧ p.allowed tests kept ∧ q.allowed tests kept

/-- Reading: a policy returns the same action under two observation functions that agree on every
    test. -/
theorem same_observations_same_output {T A : Type} (p : Policy T A) {f g : T → Bool}
    (h : ∀ t, f t = g t) : p.run f = p.run g := by
  induction p with
  | finish x => rfl
  | ask t left right ihL ihR => simp [Policy.run, h t, ihL, ihR]

/- As an illustration, three worlds can have the same observations and safe action sets
   `{a,b}`, `{b,c}` and `{a,c}`. Every pair has a common safe action. The whole group has none. -/
/-- Reading: if every world of a group agrees with a reference on every test, and every action is
    not safe in some world of the group, then every policy returns, in some world of the group, an
    action that is not safe there. -/
theorem group_obstruction {W T A : Type} {obs : W → T → Bool}
    {safe : W → A → Prop} {group : W → Prop} {reference : W}
    (same : ∀ w, group w → ∀ t, obs w t = obs reference t)
    (blocked : ∀ a, ∃ w, group w ∧ ¬ safe w a) :
    ¬ ∃ p : Policy T A, ∀ w, group w → safe w (p.run (obs w)) := by
  rintro ⟨p, succeeds⟩
  obtain ⟨w, inGroup, notSafe⟩ := blocked (p.run (obs reference))
  have eq := same_observations_same_output p (same w inGroup)
  exact notSafe (eq ▸ succeeds w inGroup)

/-- Reading: a policy whose tests are all available and whose leaves are all kept returns a kept
    action. -/
theorem run_returns_saved {T A : Type} {tests : T → Prop} {kept : A → Prop}
    (p : Policy T A) (h : p.allowed tests kept) (obs : T → Bool) :
    kept (p.run obs) := by
  induction p with
  | finish a => exact h
  | ask t left right ihl ihr =>
    change tests t ∧ left.allowed tests kept ∧ right.allowed tests kept at h
    simp only [Policy.run]
    split
    · exact ihr h.2.2
    · exact ihl h.2.1

/-- A fully observed finite outcome class is sufficient if a checked selector
    exists for each attainable transcript. This is a baseline, not an
    assertion that observing all tests is optimal. -/
def observeAll {T A : Type} (tests : List T) (finish : List Bool → A) :
    Policy T A :=
  match tests with
  | [] => .finish (finish [])
  | t :: rest =>
    .ask t (observeAll rest (fun xs => finish (false :: xs)))
           (observeAll rest (fun xs => finish (true :: xs)))

/-- Reading: the ask-everything policy returns the selector applied to the vector of outcomes. -/
theorem observeAll_correct {T A : Type} (tests : List T)
    (finish : List Bool → A) (obs : T → Bool) :
    (observeAll tests finish).run obs = finish (tests.map obs) := by
  induction tests generalizing finish with
  | nil => rfl
  | cons t rest ih =>
    simp only [observeAll, Policy.run, List.map_cons]
    split
    · rename_i h
      have b : obs t = true := h
      simpa [b] using ih (fun xs => finish (true :: xs))
    · rename_i h
      have b : obs t = false := by
        cases e : obs t <;> simp_all
      simpa [b] using ih (fun xs => finish (false :: xs))

/-- Reading: if a selector on the outcome vector of a finite list of tests is safe in every world,
    a policy that is safe in every world exists. -/
theorem finite_bank_can_succeed {W T A : Type} {obs : W → T → Bool}
    {safe : W → A → Prop} (tests : List T) (finish : List Bool → A)
    (certificate : ∀ w, safe w (finish (tests.map (obs w)))) :
    ∃ p : Policy T A, ∀ w, safe w (p.run (obs w)) := by
  refine ⟨observeAll tests finish, ?_⟩
  intro w
  rw [observeAll_correct]
  exact certificate w

/-- Two worlds have different exact recovery branches; the test reveals which.
    The two Boolean arguments are whether each branch was saved. -/
def saved (left right : Bool) (a : Bool) : Prop :=
  (if a then right else left) = true

def feasible (left right observe : Bool) : Prop :=
  ∃ p : Policy Unit Bool,
    p.allowed (fun _ => observe = true) (saved left right) ∧
    ∀ w : Bool, p.run (fun _ => w) = w

/-- Reading: with both branches saved and the test available, a correct policy exists: one that
    asks only available tests, returns only saved branches and returns each world's own branch. -/
theorem retain_both_and_measure : feasible true true true := by
  refine ⟨.ask () (.finish false) (.finish true), ?_, ?_⟩
  · simp [Policy.allowed, saved]
  · intro w
    cases w <;> rfl

/-- Reading: with only the left branch saved, no policy is correct, whether or not the test is
    available. -/
theorem retaining_only_left_cannot_work (observe : Bool) : ¬ feasible true false observe := by
  rintro ⟨p, a, b⟩
  have kept := run_returns_saved p a (fun _ => true)
  rw [b true] at kept
  simp [saved] at kept

/-- Reading: with only the right branch saved, no policy is correct, whether or not the test is
    available. -/
theorem retaining_only_right_cannot_work (observe : Bool) : ¬ feasible false true observe := by
  rintro ⟨p, a, b⟩
  have kept := run_returns_saved p a (fun _ => false)
  rw [b false] at kept
  simp [saved] at kept

/-- Reading: with both branches saved and no test available, no policy is correct. -/
theorem no_measurement_even_with_both : ¬ feasible true true false := by
  rintro ⟨p, a, b⟩
  cases p with
  | finish x =>
    have h0 := b false
    have h1 := b true
    change x = false at h0
    change x = true at h1
    rw [h0] at h1
    contradiction
  | ask t p q =>
    change false = true ∧ _ at a
    exact Bool.noConfusion a.1

#print axioms same_observations_same_output
#print axioms group_obstruction
#print axioms run_returns_saved
#print axioms observeAll_correct
#print axioms finite_bank_can_succeed
#print axioms retain_both_and_measure
#print axioms retaining_only_left_cannot_work
#print axioms retaining_only_right_cannot_work
#print axioms no_measurement_even_with_both
end QuestionReady
