/-
Rules for a checked meta-loop: questions, outcomes and one-way moves.

Port of the owner's `lean-meta-rules/MetaRules.lean` (Lean 4.19.0) to Lean 4.32.0, followed by the
label statements the gate needs. Differences from the original are listed in `PORT.md`.
-/
import Std

namespace MetaRules

universe u v a b

/-- A declared domain, with two different predicates for an exact answer
    and an admissible bound. A bound does not, in general, solve the question. -/
structure Question (I : Type u) where
  Answer : Type v
  Bound : Type v
  admits : I → Prop
  exact : I → Answer → Prop
  bounded : I → Bound → Prop

/-- A checked result at an admitted input. Unknown conveys no evidence. -/
inductive Outcome {I : Type u} (q : Question I) (i : I) where
  | exact (admitted : q.admits i) (answer : q.Answer) (checked : q.exact i answer)
  | bounded (admitted : q.admits i) (bound : q.Bound) (checked : q.bounded i bound)
  | unknown (reason : String)

/-- A solver may change the question's encoding, but it can claim to solve the
    original only by transporting answers back to its unchanged predicate. -/
structure Move {I : Type u} {J : Type a} (source : Question.{u,v} I)
    (target : Question.{a,b} J) where
  guard : I → Prop
  encode : I → J
  decode : (i : I) → target.Answer → source.Answer
  admitted : ∀ i, source.admits i → guard i → target.admits (encode i)
  sound : ∀ i, source.admits i → guard i → ∀ x,
    target.exact (encode i) x → source.exact i (decode i x)

namespace Move

variable {I : Type u} {J : Type a} {K : Type b}
variable {q : Question I} {r : Question J} {s : Question K}

def thenMove (first : Move q r) (next : Move r s) : Move q s where
  guard i := first.guard i ∧ next.guard (first.encode i)
  encode i := next.encode (first.encode i)
  decode i x := first.decode i (next.decode (first.encode i) x)
  admitted i h g := next.admitted _ (first.admitted i h g.1) g.2
  sound i h g x p := first.sound i h g.1 _ (next.sound _ (first.admitted i h g.1) g.2 x p)

def applyExact (m : Move q r) (i : I) (h : q.admits i) (g : m.guard i)
    (p : Outcome r (m.encode i)) : Outcome q i :=
  match p with
  | .exact _ answer checked => .exact h (m.decode i answer) (m.sound i h g answer checked)
  | .bounded .. => .unknown "bound transport was not certified"
  | .unknown reason => .unknown reason

/-- Bounds are transportable only with a separate explicit proof. -/
structure BoundBridge (m : Move q r) where
  decodeBound : I → r.Bound → q.Bound
  preserves : ∀ i, q.admits i → m.guard i → ∀ b,
    r.bounded (m.encode i) b → q.bounded i (decodeBound i b)

def applyWithBounds (m : Move q r) (bridge : BoundBridge m) (i : I)
    (h : q.admits i) (g : m.guard i) (p : Outcome r (m.encode i)) : Outcome q i :=
  match p with
  | .exact _ answer checked => .exact h (m.decode i answer) (m.sound i h g answer checked)
  | .bounded _ b checked => .bounded h (bridge.decodeBound i b) (bridge.preserves i h g b checked)
  | .unknown reason => .unknown reason

def run (m : Move q r) (i : I) [Decidable (q.admits i)] [Decidable (m.guard i)]
    (solve : Unit → Outcome r (m.encode i)) : Outcome q i :=
  if h : q.admits i then
    if g : m.guard i then m.applyExact i h g (solve ()) else .unknown "guard not met"
  else .unknown "out of domain"

/-- Freezing keeps the whole checked composition. It adds no axioms and does not
    change either of the two caller-pinned specifications. -/
def freeze (first : Move q r) (next : Move r s) : Move q s :=
  first.thenMove next

/-- Reading: if the source admits the input, the first guard holds on that input, and the next
    guard holds on the first encoded input, then an Exact answer accepted by the last judge for
    the twice-encoded input decodes through both moves to an Exact answer accepted by the source judge. -/
theorem frozen_sound (first : Move q r) (next : Move r s) (i : I)
    (h : q.admits i) (g : (freeze first next).guard i) (answer : s.Answer)
    (p : s.exact ((freeze first next).encode i) answer) :
    q.exact i ((freeze first next).decode i answer) :=
  (freeze first next).sound i h g answer p

/-- Reading: the exact-only runner turns a checked bound into Unknown; it never turns it into an answer. -/
theorem bounded_does_not_upgrade (m : Move q r) (i : I) (h : q.admits i)
    (g : m.guard i) (h' : r.admits (m.encode i)) (b : r.Bound)
    (p : r.bounded (m.encode i) b) :
    m.applyExact i h g (.bounded h' b p) = .unknown "bound transport was not certified" :=
  rfl

end Move

/-- Three genuinely distinct cases at the boundary: domain failure, an
    unmet optimization guard, and a checked exact outcome. -/
def unitQuestion : Question Nat where
  Answer := Nat
  Bound := Nat
  admits i := 0 < i
  exact i ans := ans = i
  bounded i b := i ≤ b

def unitMove : Move unitQuestion unitQuestion where
  guard i := i ≤ 2
  encode i := i
  decode _ x := x
  admitted _ h _ := h
  sound _ _ _ _ h := h

instance (i : Nat) : Decidable (unitQuestion.admits i) :=
  inferInstanceAs (Decidable (0 < i))
instance (i : Nat) : Decidable (unitMove.guard i) :=
  inferInstanceAs (Decidable (i ≤ 2))

example : unitMove.run 0 (fun _ => .unknown "unused") = .unknown "out of domain" := rfl
example : unitMove.run 3 (fun _ => .unknown "unused") = .unknown "guard not met" := rfl
example : unitMove.run 1 (fun _ => .exact (by decide) (1 : Nat) rfl) = .exact (by decide) (1 : Nat) rfl := rfl
example : unitMove.run 1 (fun _ => .bounded (by decide) (2 : Nat) (by change 1 ≤ 2; decide)) =
    .unknown "bound transport was not certified" := rfl
example : unitMove.run 1 (fun _ => .unknown "timeout") = .unknown "timeout" := rfl

def unitBoundBridge : Move.BoundBridge unitMove where
  decodeBound _ x := x
  preserves _ _ _ _ h := h

example : unitMove.applyWithBounds unitBoundBridge 1 (by decide) (by decide)
    (.bounded (by decide) (2 : Nat) (by change 1 ≤ 2; decide)) =
    .bounded (by decide) (2 : Nat) (by change 1 ≤ 2; decide) := rfl

/-! ## Added for the gate: what a transport may do to a result's standing -/

/-- The standing of an outcome. `MetaRules` has three: an exact answer, a bound, and no evidence. -/
inductive Standing where
  | exact | bounded | unknown
  deriving DecidableEq, Repr

def Outcome.standing {I : Type u} {q : Question I} {i : I} : Outcome q i → Standing
  | .exact .. => .exact
  | .bounded .. => .bounded
  | .unknown _ => .unknown

namespace Move

variable {I : Type u} {J : Type a}
variable {q : Question I} {r : Question J}

/-- Reading: the exact-only runner returns Exact when it was given Exact, and Unknown otherwise. -/
theorem applyExact_standing (m : Move q r) (i : I) (h : q.admits i) (g : m.guard i)
    (p : Outcome r (m.encode i)) :
    (m.applyExact i h g p).standing = (if p.standing = .exact then .exact else .unknown) := by
  cases p <;> rfl

/-- Reading: with a bound bridge the runner returns exactly the standing it was given. -/
theorem applyWithBounds_standing (m : Move q r) (bridge : BoundBridge m) (i : I)
    (h : q.admits i) (g : m.guard i) (p : Outcome r (m.encode i)) :
    (m.applyWithBounds bridge i h g p).standing = p.standing := by
  cases p <;> rfl

/-- Reading: whatever the solver returns, `run` yields an exact outcome only when the input is
    admitted, the guard holds and the solver's own outcome was exact. -/
theorem run_exact_only_from_exact (m : Move q r) (i : I) [Decidable (q.admits i)]
    [Decidable (m.guard i)] (solve : Unit → Outcome r (m.encode i))
    (h : (m.run i solve).standing = .exact) :
    q.admits i ∧ m.guard i ∧ (solve ()).standing = .exact := by
  unfold run at h
  by_cases ha : q.admits i
  · by_cases hg : m.guard i
    · simp only [ha, hg, dite_true] at h
      rw [applyExact_standing] at h
      by_cases hs : (solve ()).standing = .exact
      · exact ⟨ha, hg, hs⟩
      · simp [hs] at h
    · simp [ha, hg, Outcome.standing] at h
  · simp [ha, Outcome.standing] at h

end Move

/-- Reading: a bound is not an answer: there is a question, an admitted input and a checked bound
    that is not an exact answer. -/
theorem bound_is_not_an_answer :
    ∃ (i : Nat) (b : Nat), unitQuestion.admits i ∧ unitQuestion.bounded i b ∧
      ¬ unitQuestion.exact i b :=
  ⟨1, 2, by decide, by change 1 ≤ 2; decide, by change ¬ (2 = 1); decide⟩

end MetaRules

#print axioms MetaRules.Move.frozen_sound
#print axioms MetaRules.Move.bounded_does_not_upgrade
#print axioms MetaRules.Move.applyExact_standing
#print axioms MetaRules.Move.applyWithBounds_standing
#print axioms MetaRules.Move.run_exact_only_from_exact
#print axioms MetaRules.bound_is_not_an_answer
