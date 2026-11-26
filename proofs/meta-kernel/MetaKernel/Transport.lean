/-
One-way shift transport and composition, and which decoders are valid.

Unifies `CheckedMeta.Shift` with `MetaRules.Move`, states what a one-way shift carries
(a positive witness, never an absence), what a two-way shift adds (existence in both directions),
what neither gives (witness identity and count), and replaces the instance-only
`mutant_identity_rejected` by statements about decoders in general.
-/
import MetaKernel.Rules
import MetaKernel.Extension

namespace MetaKernel.Transport
open MetaRules CheckedMeta

/-- A problem seen as a question with a single input. Its exact answers are the witnesses that
    the problem's own judge accepts. -/
def questionOf (p : Problem) : Question Unit where
  Answer := p.Witness
  Bound := Unit
  admits _ := True
  exact _ wit := p.Judge wit
  bounded _ _ := True

/-- A shift seen as a move between the two questions. -/
def moveOf {p q : Problem} (s : Shift p q) : Move (questionOf p) (questionOf q) where
  guard _ := True
  encode _ := ()
  decode _ wit := s.decode wit
  admitted _ _ _ := trivial
  sound _ _ _ wit h := s.preserves wit h

section Laws
variable {p q r t : Problem}

/-- Reading: composing two shifts and then viewing the result as a move decodes exactly as
    composing the two moves. -/
theorem moveOf_compose_decode (x : Shift p q) (y : Shift q r) (wit : r.Witness) :
    (moveOf (compose x y)).decode () wit = ((moveOf x).thenMove (moveOf y)).decode () wit :=
  rfl

/-- Reading: composition of shifts is associative. -/
theorem compose_assoc (x : Shift p q) (y : Shift q r) (z : Shift r t) :
    compose (compose x y) z = compose x (compose y z) :=
  rfl

/-- Reading: the identity shift is a left unit of composition. -/
theorem identity_compose (x : Shift p q) : compose (identity p) x = x :=
  rfl

/-- Reading: the identity shift is a right unit of composition. -/
theorem compose_identity (x : Shift p q) : compose x (identity q) = x :=
  rfl

/-- Reading: a shift carries a positive answer back: if the target problem has an accepted
    witness, so has the source problem. -/
theorem positive_transport (s : Shift p q) (h : ∃ wit, q.Judge wit) : ∃ wit, p.Judge wit :=
  let ⟨wit, hw⟩ := h
  ⟨s.decode wit, s.preserves wit hw⟩

/-- Reading: a certificate for the last problem of a composition decodes to a witness that the
    first problem's own judge accepts. -/
theorem composed_transport (x : Shift p q) (y : Shift q r) (c : Certified r) :
    p.Judge (x.decode (y.decode c.witness)) :=
  (decodeCert (compose x y) c).valid

end Laws

/-! ## One-way: what a shift does not carry -/

def yes : Problem := ⟨Unit, fun _ => True, fun _ => isTrue trivial⟩
def no : Problem := ⟨Unit, fun _ => False, fun _ => isFalse id⟩
def yesToNo : Shift yes no := ⟨id, fun _ h => h.elim⟩

/-- Reading: a shift does not carry an absence back: a shift can exist from a problem that has a
    witness to a problem that has none. -/
theorem absence_does_not_transport :
    ∃ (p q : Problem) (_ : Shift p q), (∃ wit, p.Judge wit) ∧ ¬ ∃ wit, q.Judge wit :=
  ⟨yes, no, yesToNo, ⟨(), trivial⟩, fun ⟨_, h⟩ => h⟩

/-- Reading: a run that returns no certificate is not a refutation: it can return none on a
    refused proposal while the source problem has a witness. -/
theorem no_certificate_is_not_a_refutation :
    ∃ (p q : Problem) (s : Shift p q) (trial : Trial q.Witness),
      run s trial = none ∧ ∃ wit, p.Judge wit :=
  ⟨yes, no, yesToNo, .proposal (), rfl, ⟨(), trivial⟩⟩

/-- Reading: Unknown is not a refutation: validation of Unknown returns nothing for a problem that
    has a witness. -/
theorem unknown_is_not_a_refutation :
    ∃ p : Problem, validate p .unknown = none ∧ ∃ wit, p.Judge wit :=
  ⟨yes, rfl, ⟨(), trivial⟩⟩

/-- A shift together with a map of witnesses the other way that the target judge accepts. -/
structure TwoWay (p q : Problem) where
  toShift : Shift p q
  encode : p.Witness → q.Witness
  complete : ∀ wit, p.Judge wit → q.Judge (encode wit)

section TwoWayLaws
variable {p q r : Problem}

/-- Reading: under a two-way shift the source problem has a witness if and only if the target
    problem has one. -/
theorem twoWay_existence (s : TwoWay p q) : (∃ wit, p.Judge wit) ↔ ∃ wit, q.Judge wit :=
  ⟨fun ⟨wit, h⟩ => ⟨s.encode wit, s.complete wit h⟩, positive_transport s.toShift⟩

/-- Reading: under a two-way shift an absence is carried back: if the target problem has no
    witness, the source problem has none. -/
theorem twoWay_absence (s : TwoWay p q) (h : ¬ ∃ wit, q.Judge wit) : ¬ ∃ wit, p.Judge wit :=
  fun hp => h ((twoWay_existence s).mp hp)

/-- Two-way shifts compose. -/
def TwoWay.comp (x : TwoWay p q) (y : TwoWay q r) : TwoWay p r :=
  ⟨compose x.toShift y.toShift, fun wit => y.encode (x.encode wit),
    fun wit h => y.complete _ (x.complete wit h)⟩

end TwoWayLaws

/-- The zero-padding shift is two-way: a selection is encoded by not taking the dummy slot. -/
def padZeroTwoWay (vs : List Nat) (t : Nat) : TwoWay (subset vs t) (subset (0 :: vs) t) where
  toShift := padZero vs t
  encode wit := .cons false wit
  complete wit h := by
    change score wit = t at h
    change score (.cons false wit : Pick (0 :: vs)) = t
    simpa [score] using h

/-- Reading: the zero-padding two-way shift has two distinct accepted target witnesses with the
    same decoded value. This exhibits a decoder that fails injectivity on the accepted witnesses. -/
theorem two_way_does_not_preserve_identity :
    ∃ w₁ w₂ : Pick [0, 4, 5], w₁ ≠ w₂ ∧
      (subset [0, 4, 5] 4).Judge w₁ ∧ (subset [0, 4, 5] 4).Judge w₂ ∧
      (padZeroTwoWay [4, 5] 4).toShift.decode w₁ = (padZeroTwoWay [4, 5] 4).toShift.decode w₂ :=
  ⟨.cons true w4, .cons false w4, (by intro h; cases h),
    (by change score (.cons true w4 : Pick [0, 4, 5]) = 4; decide),
    (by change score (.cons false w4 : Pick [0, 4, 5]) = 4; decide), rfl⟩

/-- Reading (count): if a duplicate-free list holds exactly the accepted target witnesses, the
    decoder is one-to-one on accepted target witnesses and every accepted source witness is
    decoded from one, then the decoded list is duplicate-free, holds exactly the accepted source
    witnesses and has the same length. -/
theorem count_transport {p q : Problem} (s : Shift p q) (ws : List q.Witness)
    (nodup : ws.Nodup) (all : ∀ wit, wit ∈ ws ↔ q.Judge wit)
    (inj : ∀ a b, q.Judge a → q.Judge b → s.decode a = s.decode b → a = b)
    (surj : ∀ wit, p.Judge wit → ∃ wit', q.Judge wit' ∧ s.decode wit' = wit) :
    (ws.map s.decode).Nodup ∧ (∀ wit, wit ∈ ws.map s.decode ↔ p.Judge wit) ∧
      (ws.map s.decode).length = ws.length := by
  refine ⟨?_, ?_, List.length_map _⟩
  · unfold List.Nodup
    rw [List.pairwise_map]
    exact List.Pairwise.imp_of_mem
      (fun ha hb hne heq => hne (inj _ _ ((all _).mp ha) ((all _).mp hb) heq)) nodup
  · intro wit
    rw [List.mem_map]
    constructor
    · rintro ⟨wit', hmem, rfl⟩
      exact s.preserves wit' ((all wit').mp hmem)
    · intro h
      obtain ⟨wit', hj, hd⟩ := surj wit h
      exact ⟨wit', (all wit').mpr hj, hd⟩

/-- A two-way transport whose decoder is one-to-one on accepted target witnesses and onto the
    accepted source witnesses. -/
structure OneToOne (p q : Problem) where
  toTwoWay : TwoWay p q
  injective : ∀ a b, q.Judge a → q.Judge b →
    toTwoWay.toShift.decode a = toTwoWay.toShift.decode b → a = b
  onto : ∀ wit, p.Judge wit → ∃ wit', q.Judge wit' ∧ toTwoWay.toShift.decode wit' = wit

/-- Reading (count over a one-to-one transport): a duplicate-free list of exactly the accepted
    target witnesses decodes to a duplicate-free list of exactly the accepted source witnesses, of
    the same length. -/
theorem oneToOne_count {p q : Problem} (s : OneToOne p q) (ws : List q.Witness)
    (nodup : ws.Nodup) (all : ∀ wit, wit ∈ ws ↔ q.Judge wit) :
    (ws.map s.toTwoWay.toShift.decode).Nodup ∧
      (∀ wit, wit ∈ ws.map s.toTwoWay.toShift.decode ↔ p.Judge wit) ∧
      (ws.map s.toTwoWay.toShift.decode).length = ws.length :=
  count_transport s.toTwoWay.toShift ws nodup all s.injective s.onto

def one : Problem := ⟨Unit, fun _ => True, fun _ => isTrue trivial⟩
def two : Problem := ⟨Bool, fun _ => True, fun _ => isTrue trivial⟩
def twoToOne : TwoWay one two := ⟨⟨fun _ => (), fun _ _ => trivial⟩, fun _ => true, fun _ _ => trivial⟩

/-- Reading: a two-way transport does not keep the count: two accepted target witnesses can decode
    to one accepted source witness, so the decoded list repeats it. -/
theorem two_way_does_not_keep_the_count :
    ∃ (p q : Problem) (s : TwoWay p q) (ws : List q.Witness),
      ws.Nodup ∧ (∀ wit, wit ∈ ws ↔ q.Judge wit) ∧ ¬ (ws.map s.toShift.decode).Nodup := by
  refine ⟨one, two, twoToOne, ([false, true] : List Bool), ?_, ?_, ?_⟩
  · show ([false, true] : List Bool).Nodup
    decide
  · have every : ∀ b : Bool, b ∈ ([false, true] : List Bool) ↔ True := by
      intro b
      cases b <;> simp
    exact every
  · show ¬ (([false, true] : List Bool).map (fun _ : Bool => ())).Nodup
    decide

/-! ## Which decoders are valid -/

/-- A decoder is valid when it carries every accepted target witness to an accepted source
    witness. This is the `preserves` field of a `Shift`. -/
def ValidDecoder (p q : Problem) (d : q.Witness → p.Witness) : Prop :=
  ∀ wit, q.Judge wit → p.Judge (d wit)

/-- `wit` shows that `d` is not valid: the target judge accepts it and the source judge refuses
    its image. -/
def refutesDecoder (p q : Problem) (d : q.Witness → p.Witness) (wit : q.Witness) : Bool :=
  @decide (q.Judge wit) (q.decideJudge wit) && !@decide (p.Judge (d wit)) (p.decideJudge (d wit))

/-- Reading: `refutesDecoder` is true exactly when the target judge accepts the witness and the
    source judge refuses its decoded image. -/
theorem refutesDecoder_iff (p q : Problem) (d : q.Witness → p.Witness) (wit : q.Witness) :
    refutesDecoder p q d wit = true ↔ q.Judge wit ∧ ¬ p.Judge (d wit) := by
  simp [refutesDecoder]

/-- Reading: over a list holding every accepted target witness, a decoder is valid if and only if
    the search finds no accepted target witness with a refused image. -/
theorem decoder_valid_iff_no_counterexample (p q : Problem) (d : q.Witness → p.Witness)
    (ws : List q.Witness) (complete : ∀ wit, q.Judge wit → wit ∈ ws) :
    ValidDecoder p q d ↔ ws.find? (refutesDecoder p q d) = none := by
  constructor
  · intro hv
    rw [List.find?_eq_none]
    intro wit _ hr
    obtain ⟨hj, hn⟩ := (refutesDecoder_iff p q d wit).mp hr
    exact hn (hv wit hj)
  · intro hnone wit hj
    have hnr := List.find?_eq_none.mp hnone wit (complete wit hj)
    cases hd : p.decideJudge (d wit) with
    | isTrue h => exact h
    | isFalse h => exact absurd ((refutesDecoder_iff p q d wit).mpr ⟨hj, h⟩) hnr

/-- Reading: over such a list, a decoder is invalid if and only if some listed target witness is
    accepted while its image is refused. -/
theorem decoder_invalid_iff_counterexample (p q : Problem) (d : q.Witness → p.Witness)
    (ws : List q.Witness) (complete : ∀ wit, q.Judge wit → wit ∈ ws) :
    ¬ ValidDecoder p q d ↔ ∃ wit, wit ∈ ws ∧ q.Judge wit ∧ ¬ p.Judge (d wit) := by
  constructor
  · intro hn
    cases hf : ws.find? (refutesDecoder p q d) with
    | none => exact absurd ((decoder_valid_iff_no_counterexample p q d ws complete).mpr hf) hn
    | some wit =>
      have := (refutesDecoder_iff p q d wit).mp (List.find?_some hf)
      exact ⟨wit, List.mem_of_find?_eq_some hf, this.1, this.2⟩
  · rintro ⟨wit, _, hj, hnj⟩ hv
    exact hnj (hv wit hj)

/-- Reading (the general form of `CheckedMeta.mutant_identity_rejected`): for the complement shift
    on any list with sum `total` and any target `t ≤ total`, the identity is a valid decoder if and
    only if every selection summing to `total - t` has `total = 2 * t`. -/
theorem identity_decoder_valid_iff (vs : List Nat) (t : Nat) (h : t ≤ vs.sum) :
    ValidDecoder (subset vs t) (subset vs (vs.sum - t)) id ↔
    (∀ wit : Pick vs, score wit = vs.sum - t → vs.sum = 2 * t) := by
  constructor
  · intro hv wit hw
    have : score (id wit) = t := hv wit hw
    simp only [id] at this
    omega
  · intro hv wit hw
    have hw' : score wit = vs.sum - t := hw
    have := hv wit hw'
    show score (id wit) = t
    simp only [id]
    omega

/-- Reading: for the complement shift on a list with sum `total` and a target `t ≤ total`, the
    identity decoder is invalid whenever some selection sums to `total - t` and `total ≠ 2 * t`. -/
theorem identity_decoder_rejected (vs : List Nat) (t : Nat) (h : t ≤ vs.sum)
    (wit : Pick vs) (hw : score wit = vs.sum - t) (hne : vs.sum ≠ 2 * t) :
    ¬ ValidDecoder (subset vs t) (subset vs (vs.sum - t)) id :=
  fun hv => hne ((identity_decoder_valid_iff vs t h).mp hv wit hw)

/-- Reading: the instance `CheckedMeta.mutant_identity_rejected` follows from the general
    statement, with the list [4, 5], target 5 and the selection that takes only the 4. -/
theorem mutant_identity_rejected_from_general :
    ¬ ∀ wit : Pick [4, 5], score wit = ([4, 5] : List Nat).sum - 5 → score (id wit) = 5 :=
  identity_decoder_rejected [4, 5] 5 (by decide) w4 (by decide) (by decide)

/-- Reading: the complement decoder is valid for every list and every target up to the sum of
    the list. -/
theorem flip_decoder_valid (vs : List Nat) (t : Nat) (h : t ≤ vs.sum) :
    ValidDecoder (subset vs t) (subset vs (vs.sum - t)) flip :=
  (complement vs t h).preserves

#print axioms moveOf_compose_decode
#print axioms compose_assoc
#print axioms identity_compose
#print axioms compose_identity
#print axioms positive_transport
#print axioms composed_transport
#print axioms absence_does_not_transport
#print axioms no_certificate_is_not_a_refutation
#print axioms unknown_is_not_a_refutation
#print axioms twoWay_existence
#print axioms twoWay_absence
#print axioms two_way_does_not_preserve_identity
#print axioms count_transport
#print axioms oneToOne_count
#print axioms two_way_does_not_keep_the_count
#print axioms refutesDecoder_iff
#print axioms decoder_valid_iff_no_counterexample
#print axioms decoder_invalid_iff_counterexample
#print axioms identity_decoder_valid_iff
#print axioms identity_decoder_rejected
#print axioms mutant_identity_rejected_from_general
#print axioms flip_decoder_valid

end MetaKernel.Transport
