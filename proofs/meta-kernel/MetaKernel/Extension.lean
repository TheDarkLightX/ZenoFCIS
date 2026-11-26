/-
A checked extension with an unchanged judge.

Port of `lean-meta-extension/Extension.lean` (Lean 4.19.0) to Lean 4.32.0. Differences
from the original are listed in `PORT.md`: the five `#guard` commands are kernel-checked `example`s.
-/
import Std

namespace CheckedMeta

/-- The judge is owned by the problem author, not by an extension. -/
structure Problem where
  Witness : Type
  Judge : Witness → Prop
  decideJudge : (w : Witness) → Decidable (Judge w)

structure Certified (p : Problem) where
  witness : p.Witness
  valid : p.Judge witness

inductive Trial (W : Type) where
  | proposal (w : W)
  | bounded (lower upper : Nat)
  | unknown

def validate (p : Problem) : Trial p.Witness → Option (Certified p)
  | .proposal w => match p.decideJudge w with
    | .isTrue h => some ⟨w, h⟩
    | .isFalse _ => none
  | .bounded _ _ => none
  | .unknown => none

/-- A registered clause cannot supply a new judge for either boundary. -/
structure Shift (src dst : Problem) where
  decode : dst.Witness → src.Witness
  preserves : ∀ w, dst.Judge w → src.Judge (decode w)

def decodeCert {p q : Problem} (s : Shift p q) (c : Certified q) : Certified p :=
  ⟨s.decode c.witness, s.preserves _ c.valid⟩

def compose {p q r : Problem} (x : Shift p q) (y : Shift q r) : Shift p r :=
  ⟨fun w => x.decode (y.decode w),
   fun w h => x.preserves _ (y.preserves w h)⟩

def identity (p : Problem) : Shift p p := ⟨id, fun _ h => h⟩

/-- Unknown or a bounded claim stays uncertified; absence of a witness is not NO. -/
def run {p q : Problem} (s : Shift p q) (r : Trial q.Witness) : Option (Certified p) :=
  (validate q r).map (decodeCert s)

def guardedRun {p q : Problem} (enabled : Option (Shift p q))
    (r : Trial q.Witness) : Option (Certified p) :=
  enabled.bind (fun s => run s r)

/-- Reading: any certificate that `run` returns carries a witness that the source problem's own
    judge accepts. -/
theorem run_sound {p q : Problem} {s : Shift p q} {r : Trial q.Witness}
    {c : Certified p} (_ : run s r = some c) : p.Judge c.witness := c.valid

/-- Reading: `run` returns no certificate for a bounded claim. -/
theorem run_bounded_closed {p q : Problem} (s : Shift p q) (l u : Nat) :
    run s (.bounded l u) = none := rfl

/-- Reading: `run` returns no certificate for Unknown. -/
theorem run_unknown_closed {p q : Problem} (s : Shift p q) :
    run s .unknown = none := rfl

/-- Reading: with no enabled shift, `guardedRun` returns no certificate. -/
theorem missing_context_closed {p q : Problem} (r : Trial q.Witness) :
    guardedRun (p := p) none r = none := rfl

/-- An exact Boolean index-selection witness. Length is part of its type. -/
inductive Pick : List Nat → Type
  | nil : Pick []
  | cons {v : Nat} {vs : List Nat} (take : Bool) (rest : Pick vs) : Pick (v :: vs)

def score : {vs : List Nat} → Pick vs → Nat
  | _, .nil => 0
  | v :: _, .cons b w => (if b then v else 0) + score w

def flip : {vs : List Nat} → Pick vs → Pick vs
  | _, .nil => .nil
  | _, .cons b w => .cons (!b) (flip w)

/-- Reading: the scores of a selection and of its complement add up to the sum of the list. -/
theorem sum_flip {vs : List Nat} (w : Pick vs) :
    score (flip w) + score w = vs.sum := by
  induction w with
  | nil => rfl
  | @cons v vs b w ih =>
    cases b <;> simp [score, flip, List.sum_cons] <;> omega

def subset (vs : List Nat) (target : Nat) : Problem where
  Witness := Pick vs
  Judge := fun w => score w = target
  decideJudge := fun _ => inferInstance

def complement (vs : List Nat) (t : Nat) (h : t ≤ vs.sum) :
    Shift (subset vs t) (subset vs (vs.sum - t)) := by
  refine ⟨flip, ?_⟩
  intro w hw
  change score w = vs.sum - t at hw
  change score (flip w) = t
  have e := sum_flip w
  omega

/-- Reading: for a list with sum `total` and a target `t ≤ total`, a selection summing to `t`
    exists if and only if one summing to `total - t` exists. Equivalence is stronger than required
    for lifting positive witnesses. -/
theorem complement_preserves_existence (vs : List Nat) (t : Nat) (h : t ≤ vs.sum) :
    (∃ w : Pick vs, score w = t) ↔
      (∃ w : Pick vs, score w = vs.sum - t) := by
  constructor
  · rintro ⟨w, hw⟩
    refine ⟨flip w, ?_⟩
    have e := sum_flip w
    omega
  · rintro ⟨w, hw⟩
    refine ⟨flip w, ?_⟩
    have e := sum_flip w
    omega

/-- Representation adapter: a dummy zero-priced slot is forgotten on decoding.
It preserves feasible existence, not witness counts. -/
def forgetZero {vs : List Nat} : Pick (0 :: vs) → Pick vs
  | .cons _ w => w

def padZero (vs : List Nat) (t : Nat) :
    Shift (subset vs t) (subset (0 :: vs) t) := by
  refine ⟨forgetZero, ?_⟩
  intro w h
  cases w with
  | cons b w =>
    change score (.cons b w : Pick (0 :: vs)) = t at h
    change score w = t
    cases b <;> simpa [score] using h

def registeredMacro (vs : List Nat) (t : Nat) :
    Option (Shift (subset vs t) (subset (0 :: vs) (vs.sum - t))) :=
  if h : t ≤ vs.sum then
    some (compose (complement vs t h) (padZero vs (vs.sum - t)))
  else none

-- Complement from target 4 (only index 0) to target 5 (only index 1).
def w4 : Pick [4, 5] := .cons true (.cons false .nil)
def w5 : Pick [4, 5] := .cons false (.cons true .nil)

example : (guardedRun (registeredMacro [4, 5] 5) (.proposal (.cons true w4))).isSome = true := by decide
example : (guardedRun (registeredMacro [4, 5] 5) (.proposal (.cons true w5))).isSome = false := by decide
example : (guardedRun (registeredMacro [4, 5] 5) (.bounded 5 5)).isSome = false := by decide
example : (guardedRun (registeredMacro [4, 5] 5) .unknown).isSome = false := by decide
example : (guardedRun (registeredMacro [4, 5] 10) (.proposal (.cons false (.cons false (.cons false .nil))))).isSome = false := by decide

-- The representation would not be safe for a count-or-identity judge.
example : (Pick.cons true w4 : Pick [0, 4, 5]) ≠ .cons false w4 := by
  intro h
  cases h

example : forgetZero (.cons true w4 : Pick [0, 4, 5]) =
    forgetZero (.cons false w4 : Pick [0, 4, 5]) := rfl

/-- Reading (an instance, for the list [4, 5] and target 5 only): the identity decoder does not
    carry every selection summing to 4 to a selection summing to 5. The general statement is
    `MetaKernel.Transport.identity_decoder_valid_iff`. -/
theorem mutant_identity_rejected :
    ¬ ∀ w : Pick [4, 5], score w = ([4, 5] : List Nat).sum - 5 → score (id w) = 5 := by
  intro h
  have e := h w4 (by decide)
  change 4 = 5 at e
  omega

#print axioms run_sound
#print axioms run_bounded_closed
#print axioms run_unknown_closed
#print axioms missing_context_closed
#print axioms sum_flip
#print axioms complement_preserves_existence
#print axioms mutant_identity_rejected
end CheckedMeta
