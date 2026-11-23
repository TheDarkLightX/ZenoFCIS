/-
The admission gate's rulebook.

A proposed meta move declares nine things. `gate` decides it by six rules, in a fixed order, and
names the first rule that refuses. Four rules are exact: each has a table and a theorem that the
table admits exactly the sound cases of a stated meaning (`admits_iff_sound`, `labelAdmits_iff`,
`reuseAdmits_iff`, and for transports `existenceTransportAdmits_iff`). Two are refusals by
definition, each backed by a counterexample theorem: unchecked evidence supports nothing, and a
bound is not an answer. An unscored transport serves existence only. A score-keeping transport
serves the additional questions licensed by `scoredTransport_sound`. Count refers to minimizing
occurrences. A plain one-to-one transport keeps only the number of accepted witnesses
(`acceptedCountTransportAdmits_iff`).
-/
import MetaKernel.QuestionKinds
import MetaKernel.Family
import MetaKernel.Reuse
import MetaKernel.Transport
import MetaKernel.ExactTransport

namespace MetaKernel.Gate
open MetaKernel CheckedMeta Preservation

/-- The four result labels (owner-approved 2026-11-22). -/
inductive Label where
  | exact | bounded | estimated | unchecked
  deriving DecidableEq, Repr

/-- How the scope of the earlier evidence relates to the scope it is used in. -/
inductive ScopeRelation where
  /-- Every field the judge reads on the evidence is unchanged. -/
  | same
  /-- The scope changed and the evidence was checked again in the new scope. -/
  | revalidated
  /-- The scope changed and nothing was checked again. -/
  | changed
  deriving DecidableEq, Repr

/-- What is carried back through a transport: a witness, or an absence of witnesses. -/
inductive Polarity where
  | positive | negative
  deriving DecidableEq, Repr

/-- Whether the move changes representation, and what proof it has. -/
inductive TransportKind where
  /-- No transport. This is also the word for an exact transport
      (`MetaKernel.ExactTransport.Exact`): a change of representation that reproduces the scored
      candidate list itself is declared by its exact-replay certificate, not as a transport. -/
  | none
  /-- A decoder with a proof from the target judge to the source judge, and no claim about order,
      number or score. -/
  | oneWay
  /-- A one-way transport plus a map of witnesses the other way that the target judge accepts. -/
  | twoWay
  /-- A two-way transport whose decoder is one-to-one on accepted target witnesses and onto the
      accepted source witnesses. -/
  | oneToOne
  /-- Two-way, with equal scores along the decoder and along the encoder on accepted witnesses. -/
  | twoWayKeepsScores
  /-- One-to-one, with equal scores along the decoder on accepted target witnesses. -/
  | oneToOneKeepsScores
  deriving DecidableEq, Repr

/-- The family of candidates a question is asked over. The decision table is the same for every
    family (`Family.admits_iff_sound_in_family`), so the verdict does not depend on this word; it
    fixes what the certificate words are about. -/
inductive FamilyKind where
  /-- Every candidate of the original list. -/
  | allCandidates
  /-- The candidates optimal, among the original list, in every selected model
      (`Family.isCommon`). -/
  | optimalInEveryModel
  /-- The candidates whose regret is within budget in every world (`Family.withinBudget`). -/
  | withinBudgetInEveryWorld
  deriving DecidableEq, Repr

/-! ## Rule: Exact may supply a zero-gap bound. Non-exact evidence needs its own bridge. -/

/-- A question with one answer predicate for each label. -/
structure Graded (I : Type) where
  Ans : Label → Type
  ok : (l : Label) → I → Ans l → Prop

/-- A transport between two such questions. It always carries exact answers back. -/
structure GradedMove {I J : Type} (source : Graded I) (target : Graded J) where
  encode : I → J
  decode : (i : I) → target.Ans .exact → source.Ans .exact
  sound : ∀ i a, target.ok .exact (encode i) a → source.ok .exact i (decode i a)

/-- A separate proof that answers of one label are carried back as answers of that label. -/
structure Bridge {I J : Type} {source : Graded I} {target : Graded J}
    (m : GradedMove source target) (l : Label) where
  decode : (i : I) → target.Ans l → source.Ans l
  preserves : ∀ i a, target.ok l (m.encode i) a → source.ok l i (decode i a)

/-- A bound made from an exact answer, with an explicit gap. -/
structure BoundFromExact (A : Type) where
  answer : A
  gap : Nat

/-- A claim has either an answer accepted by its own judge or, for a Bounded claim, a checked
    exact answer packaged as a bound with gap zero. -/
def ClaimHolds {I : Type} (q : Graded I) (claim : Label) (i : I) : Prop :=
  (∃ a : q.Ans claim, q.ok claim i a) ∨
    (claim = .bounded ∧ ∃ b : BoundFromExact (q.Ans .exact), b.gap = 0 ∧ q.ok .exact i b.answer)

/-- Reading: a checked target exact answer decodes to a checked source exact answer and
    certifies a Bounded claim with gap zero. -/
theorem exact_as_zero_gap_bound {I J : Type} {source : Graded I} {target : Graded J}
    (m : GradedMove source target) (i : I) (a : target.Ans .exact)
    (ha : target.ok .exact (m.encode i) a) :
    ∃ b : BoundFromExact (source.Ans .exact), b.gap = 0 ∧ source.ok .exact i b.answer :=
  ⟨⟨m.decode i a, 0⟩, rfl, m.sound i a ha⟩

/-- Reading: when the Exact judge checks optimality, the exact-answer branch of a Bounded
    claim gives a checked singleton score interval and preserves the bound question. -/
theorem exact_branch_of_optimum_claim_is_numeric {I : Type} (q : Graded I) (i : I)
    (score : q.Ans .exact → Int) (xs : List (q.Ans .exact))
    (sound : ∀ a, q.ok .exact i a → Optimal score (· ∈ xs) a)
    (branch : ∃ b : BoundFromExact (q.Ans .exact), b.gap = 0 ∧ q.ok .exact i b.answer) :
    ∃ b : BoundFromExact (q.Ans .exact), b.gap = 0 ∧ q.ok .exact i b.answer ∧
      ExactTransport.NumericBound score xs (score b.answer) (score b.answer) ∧
      ExactTransport.PreservedAlong .bound score score id xs [b.answer] := by
  obtain ⟨b, gap, check⟩ := branch
  exact ⟨b, gap, check, ExactTransport.exact_optimum_numeric_bound score xs b.answer (sound _ check)⟩

/-- Evidence labelled `evidence` supports a claim labelled `claim`: for every transport (with a
    bridge for the evidence's label when one is declared), a target answer of the evidence's label
    yields a checked claim on the source. -/
def LabelSound (evidence claim : Label) (bridge : Bool) : Prop :=
  ∀ (I J : Type) (source : Graded I) (target : Graded J) (m : GradedMove source target),
    (bridge = true → Nonempty (Bridge m evidence)) →
    ∀ (i : I) (a : target.Ans evidence), target.ok evidence (m.encode i) a →
      ClaimHolds source claim i

def labelAdmits (evidence claim : Label) (bridge : Bool) : Bool :=
  decide (evidence = .exact ∧ claim = .bounded) ||
    (decide (evidence = claim) && (decide (evidence = .exact) || bridge))

/-- Reading: Exact supports Exact or a zero-gap Bounded claim. A non-exact label can support a
    claim of its own label with a bridge. Every other conversion is refused. -/
theorem labelAdmits_iff (evidence claim : Label) (bridge : Bool) :
    labelAdmits evidence claim bridge = true ↔ LabelSound evidence claim bridge := by
  constructor
  · intro h I J source target m hb i a ha
    simp only [labelAdmits, Bool.or_eq_true, Bool.and_eq_true, decide_eq_true_eq] at h
    rcases h with ⟨rfl, rfl⟩ | ⟨rfl, hex | hbr⟩
    · exact Or.inr ⟨rfl, exact_as_zero_gap_bound m i a ha⟩
    · subst hex
      exact Or.inl ⟨m.decode i a, m.sound i a ha⟩
    · obtain ⟨br⟩ := hb hbr
      exact Or.inl ⟨br.decode i a, br.preserves i a ha⟩
  · intro hs
    by_cases down : evidence = .exact ∧ claim = .bounded
    · simp [labelAdmits, down]
    by_cases heq : evidence = claim
    · subst heq
      by_cases hex : evidence = .exact
      · simp [labelAdmits, hex]
      · cases bridge with
        | true => simp [labelAdmits, down]
        | false =>
          exfalso
          let target : Graded Unit := ⟨fun _ => Unit, fun l _ _ => l = evidence⟩
          let source : Graded Unit := ⟨fun _ => Unit, fun _ _ _ => False⟩
          let m : GradedMove source target :=
            ⟨id, fun _ a => a, fun _ _ (h : Label.exact = evidence) => hex h.symm⟩
          rcases hs Unit Unit source target m (fun h => Bool.noConfusion h) () ()
            (rfl : evidence = evidence) with ⟨_, hfalse⟩ | ⟨_, _, _, hfalse⟩ <;> exact hfalse
    · exfalso
      let target : Graded Unit := ⟨fun _ => Unit, fun l _ _ => l = evidence⟩
      let source : Graded Unit :=
        ⟨fun _ => Unit, fun l _ _ => l ≠ claim ∧ (claim = .bounded → l ≠ .exact)⟩
      have ev : evidence ≠ claim ∧ (claim = .bounded → evidence ≠ .exact) :=
        ⟨heq, fun hb hx => down ⟨hx, hb⟩⟩
      let m : GradedMove source target :=
        ⟨id, fun _ a => a, fun _ _ (h : Label.exact = evidence) => h.symm ▸ ev⟩
      have br : Nonempty (Bridge m evidence) := ⟨⟨fun _ a => a, fun _ _ _ => ev⟩⟩
      rcases hs Unit Unit source target m (fun _ => br) () ()
        (rfl : evidence = evidence)
        with ⟨_, hne, _⟩ | ⟨hb, _, _, _, hne⟩
      · exact hne rfl
      · exact hne hb rfl

/-! ## Rule: earlier evidence is reused only in the same scope or after a new check -/

/-- What each scope relation promises about evidence. For `revalidated` nothing is carried over:
    the check made again in the new scope is itself the evidence there, so the statement is true
    by its own premise. -/
def ReuseSound : ScopeRelation → Prop
  | .same => ∀ (W V P F : Type) (scope : P → Reuse.Scope W V) (footprint : P → F) (wit : W),
      (∀ p p', footprint p = footprint p' →
        ((scope p).legal wit → (scope p').legal wit) ∧
        (scope p').verdict wit = (scope p).verdict wit) →
      ∀ (marks : V → Prop) (old new : P), footprint old = footprint new →
        Reuse.Holds marks (scope old) wit → Reuse.Holds marks (scope new) wit
  | .revalidated => ∀ (W V : Type) (marks : V → Prop) (old new : Reuse.Scope W V) (wit : W),
      Reuse.Holds marks old wit → Reuse.Holds marks new wit → Reuse.Holds marks new wit
  | .changed => ∀ (W V : Type) (marks : V → Prop) (old new : Reuse.Scope W V) (wit : W),
      Reuse.Holds marks old wit → Reuse.Holds marks new wit

def reuseAdmits : ScopeRelation → Bool
  | .changed => false
  | _ => true

/-- Reading: evidence carries over when the footprint is the same, and it does not carry over to a
    changed scope with nothing checked again. A check made again in the new scope is admitted
    because it is itself the evidence there; nothing carries over in that case. -/
theorem reuseAdmits_iff (r : ScopeRelation) : reuseAdmits r = true ↔ ReuseSound r := by
  cases r
  · exact ⟨fun _ W V P F scope footprint wit reads marks old new same ev =>
      Reuse.reuse_of_footprint scope footprint wit reads marks same ev, fun _ => rfl⟩
  · exact ⟨fun _ _ _ _ _ _ _ _ h => h, fun _ => rfl⟩
  · constructor
    · intro h
      exact absurd h (by decide)
    · intro hs
      exfalso
      obtain ⟨hold, _, hnew⟩ := Reuse.legality_alone_is_not_enough
      exact hnew (hs Bool Int Reuse.nonzero Reuse.before Reuse.scoreChanged true hold)

/-! ## Rule: what a transport carries back -/

/-- What each kind of transport promises about the existence of witnesses. -/
def ExistenceTransportSound : Polarity → TransportKind → Prop
  | .positive, .none => ∀ p : Problem, (∃ wit, p.Judge wit) → ∃ wit, p.Judge wit
  | .negative, .none => ∀ p : Problem, (¬ ∃ wit, p.Judge wit) → ¬ ∃ wit, p.Judge wit
  | .positive, .oneWay => ∀ (p q : Problem), Shift p q →
      (∃ wit, q.Judge wit) → ∃ wit, p.Judge wit
  | .negative, .oneWay => ∀ (p q : Problem), Shift p q →
      (¬ ∃ wit, q.Judge wit) → ¬ ∃ wit, p.Judge wit
  | .positive, .twoWay | .positive, .twoWayKeepsScores => ∀ (p q : Problem), Transport.TwoWay p q →
      (∃ wit, q.Judge wit) → ∃ wit, p.Judge wit
  | .negative, .twoWay | .negative, .twoWayKeepsScores => ∀ (p q : Problem), Transport.TwoWay p q →
      (¬ ∃ wit, q.Judge wit) → ¬ ∃ wit, p.Judge wit
  | .positive, .oneToOne | .positive, .oneToOneKeepsScores => ∀ (p q : Problem), Transport.OneToOne p q →
      (∃ wit, q.Judge wit) → ∃ wit, p.Judge wit
  | .negative, .oneToOne | .negative, .oneToOneKeepsScores => ∀ (p q : Problem), Transport.OneToOne p q →
      (¬ ∃ wit, q.Judge wit) → ¬ ∃ wit, p.Judge wit

def existenceTransportAdmits : Polarity → TransportKind → Bool
  | .negative, .oneWay => false
  | _, _ => true

/-- Reading: a one-way transport carries a witness back and does not carry an absence back; a
    two-way or a one-to-one transport carries both; with no transport there is nothing to carry. -/
theorem existenceTransportAdmits_iff (pol : Polarity) (tr : TransportKind) :
    existenceTransportAdmits pol tr = true ↔ ExistenceTransportSound pol tr := by
  cases pol <;> cases tr
  · exact ⟨fun _ _ h => h, fun _ => rfl⟩
  · exact ⟨fun _ _ _ s h => Transport.positive_transport s h, fun _ => rfl⟩
  · exact ⟨fun _ _ _ s h => Transport.positive_transport s.toShift h, fun _ => rfl⟩
  · exact ⟨fun _ _ _ s h => Transport.positive_transport s.toTwoWay.toShift h, fun _ => rfl⟩
  · exact ⟨fun _ _ _ s h => Transport.positive_transport s.toShift h, fun _ => rfl⟩
  · exact ⟨fun _ _ _ s h => Transport.positive_transport s.toTwoWay.toShift h, fun _ => rfl⟩
  · exact ⟨fun _ _ h => h, fun _ => rfl⟩
  · constructor
    · intro h
      exact absurd h (by decide)
    · intro hs
      exfalso
      exact hs Transport.yes Transport.no Transport.yesToNo (fun ⟨_, h⟩ => h) ⟨(), trivial⟩
  · exact ⟨fun _ _ _ s h => Transport.twoWay_absence s h, fun _ => rfl⟩
  · exact ⟨fun _ _ _ s h => Transport.twoWay_absence s.toTwoWay h, fun _ => rfl⟩
  · exact ⟨fun _ _ _ s h => Transport.twoWay_absence s h, fun _ => rfl⟩
  · exact ⟨fun _ _ _ s h => Transport.twoWay_absence s.toTwoWay h, fun _ => rfl⟩

/-- What each kind of transport promises about the number of accepted witnesses: a duplicate-free
    list of exactly the accepted target witnesses decodes to a duplicate-free list of exactly the
    accepted source witnesses. This is not the count question, which counts minimizing occurrences
    by score. This separate table forgets any score checks on the transport. -/
def AcceptedCountTransportSound : TransportKind → Prop
  | .none => ∀ (p : Problem) (ws : List p.Witness), ws.Nodup → (∀ wit, wit ∈ ws ↔ p.Judge wit) →
      (ws.map id).Nodup ∧ ∀ wit, wit ∈ ws.map id ↔ p.Judge wit
  | .oneWay => ∀ (p q : Problem) (s : Shift p q) (ws : List q.Witness), ws.Nodup →
      (∀ wit, wit ∈ ws ↔ q.Judge wit) →
      (ws.map s.decode).Nodup ∧ ∀ wit, wit ∈ ws.map s.decode ↔ p.Judge wit
  | .twoWay | .twoWayKeepsScores =>
    ∀ (p q : Problem) (s : Transport.TwoWay p q) (ws : List q.Witness), ws.Nodup →
      (∀ wit, wit ∈ ws ↔ q.Judge wit) →
      (ws.map s.toShift.decode).Nodup ∧ ∀ wit, wit ∈ ws.map s.toShift.decode ↔ p.Judge wit
  | .oneToOne | .oneToOneKeepsScores =>
    ∀ (p q : Problem) (s : Transport.OneToOne p q) (ws : List q.Witness), ws.Nodup →
      (∀ wit, wit ∈ ws ↔ q.Judge wit) →
      (ws.map s.toTwoWay.toShift.decode).Nodup ∧
        ∀ wit, wit ∈ ws.map s.toTwoWay.toShift.decode ↔ p.Judge wit

def acceptedCountTransportAdmits : TransportKind → Bool
  | .none => true
  | .oneToOne => true
  | .oneToOneKeepsScores => true
  | _ => false

/-- Reading: only a one-to-one transport (or no transport) keeps the number of accepted witnesses; a
    one-way or a two-way transport does not. (The number of accepted witnesses, not the count of
    minimizing occurrences that the count question asks for.) -/
theorem acceptedCountTransportAdmits_iff (tr : TransportKind) :
    acceptedCountTransportAdmits tr = true ↔ AcceptedCountTransportSound tr := by
  cases tr
  · refine ⟨fun _ p ws nodup all => ?_, fun _ => rfl⟩
    rw [List.map_id]
    exact ⟨nodup, all⟩
  · constructor
    · intro h
      exact absurd h (by decide)
    · intro hs
      exfalso
      obtain ⟨p, q, s, ws, nodup, all, notNodup⟩ := Transport.two_way_does_not_keep_the_count
      exact notNodup (hs p q s.toShift ws nodup all).1
  · constructor
    · intro h
      exact absurd h (by decide)
    · intro hs
      exfalso
      obtain ⟨p, q, s, ws, nodup, all, notNodup⟩ := Transport.two_way_does_not_keep_the_count
      exact notNodup (hs p q s ws nodup all).1
  · refine ⟨fun _ p q s ws nodup all => ?_, fun _ => rfl⟩
    have h := Transport.oneToOne_count s ws nodup all
    exact ⟨h.1, h.2.1⟩
  · constructor
    · intro h
      exact absurd h (by decide)
    · intro hs
      exfalso
      obtain ⟨p, q, s, ws, nodup, all, notNodup⟩ := Transport.two_way_does_not_keep_the_count
      exact notNodup (hs p q s ws nodup all).1
  · refine ⟨fun _ p q s ws nodup all => ?_, fun _ => rfl⟩
    have h := Transport.oneToOne_count s ws nodup all
    exact ⟨h.1, h.2.1⟩

/-! ## Scored transport of the entire accepted family -/

/-- The score check behind the additional transport word. -/
def KeepsScores {p q : Problem} (s : Shift p q)
    (score : p.Witness → Int) (score' : q.Witness → Int) : Prop :=
  ∀ y, q.Judge y → score' y = score (s.decode y)

/-- Reading: with duplicate-free enumerations of the accepted witnesses, a one-to-one decoder
    that keeps every accepted target score carries one optimum, all ties, count, existence and
    bound. Order and first-witness identity require further evidence. -/
theorem one_to_one_keeps_scores_sound {p q : Problem} (s : Transport.OneToOne p q)
    (score : p.Witness → Int) (score' : q.Witness → Int)
    (xs : List p.Witness) (ys : List q.Witness) (nx : xs.Nodup) (ny : ys.Nodup)
    (allX : ∀ x, x ∈ xs ↔ p.Judge x) (allY : ∀ y, y ∈ ys ↔ q.Judge y)
    (keeps : KeepsScores s.toTwoWay.toShift score score')
    (kind : QuestionKind) (orderFree : kind ≠ .orderedMinimizers ∧ kind ≠ .witnessIdentity) :
    ExactTransport.PreservedAlong kind score score' s.toTwoWay.toShift.decode xs ys := by
  classical
  obtain ⟨nodup, members, _⟩ := Transport.oneToOne_count s ys ny allY
  have permutation : (ys.map s.toTwoWay.toShift.decode).Perm xs := by
    apply List.perm_iff_count.mpr
    intro x
    rw [nodup.count, nx.count]
    have same : x ∈ ys.map s.toTwoWay.toShift.decode ↔ x ∈ xs :=
      (members x).trans (allX x).symm
    simp only [same]
  exact ExactTransport.perm_transport_sound
    ⟨permutation, fun y hy => keeps y ((allY y).mp hy)⟩ kind orderFree

/-- Reading: a two-way transport with equal scores along both maps on accepted witnesses carries
    one optimum and bound when the target is scored before decoding. -/
theorem two_way_keeps_scores_sound {p q : Problem} (s : Transport.TwoWay p q)
    (score : p.Witness → Int) (score' : q.Witness → Int)
    (xs : List p.Witness) (ys : List q.Witness)
    (allX : ∀ x, x ∈ xs ↔ p.Judge x) (allY : ∀ y, y ∈ ys ↔ q.Judge y)
    (keeps : KeepsScores s.toShift score score')
    (encodeKeeps : ∀ x, p.Judge x → score' (s.encode x) = score x) :
    ExactTransport.PreservedAlong .oneOptimum score score' s.toShift.decode xs ys ∧
    ExactTransport.PreservedAlong .bound score score' s.toShift.decode xs ys := by
  have encoded x (hx : x ∈ xs) : s.encode x ∈ ys :=
    (allY _).mpr (s.complete x ((allX x).mp hx))
  have decoded y (hy : y ∈ ys) : s.toShift.decode y ∈ xs :=
    (allX _).mpr (s.toShift.preserves y ((allY y).mp hy))
  refine ⟨⟨?_, ?_⟩, ⟨?_, ?_⟩⟩
  · rintro y ⟨hy, best⟩
    refine ⟨decoded y hy, fun x hx => ?_⟩
    rw [← keeps y ((allY y).mp hy), ← encodeKeeps x ((allX x).mp hx)]
    exact best _ (encoded x hx)
  · intro hxs hys
    cases xs with
    | nil => exact hxs rfl
    | cons x rest =>
      have hmem := encoded x List.mem_cons_self
      rw [hys] at hmem
      exact List.not_mem_nil hmem
  · intro b lower x hx
    rw [← encodeKeeps x ((allX x).mp hx)]
    exact lower _ (encoded x hx)
  · rintro b ⟨y, hy, upper⟩
    refine ⟨_, decoded y hy, ?_⟩
    rw [← keeps y ((allY y).mp hy)]
    exact upper

/-- Reading: when both lists enumerate their accepted witnesses, a two-way transport keeps
    existence in both directions. -/
theorem two_way_enumerations_preserve_existence {p q : Problem} (s : Transport.TwoWay p q)
    (score : p.Witness → Int) (score' : q.Witness → Int)
    (xs : List p.Witness) (ys : List q.Witness)
    (allX : ∀ x, x ∈ xs ↔ p.Judge x) (allY : ∀ y, y ∈ ys ↔ q.Judge y) :
    ExactTransport.PreservedAlong .existence score score' s.toShift.decode xs ys := by
  have enumerates {α : Type} (ws : List α) (judge : α → Prop)
      (all : ∀ w, w ∈ ws ↔ judge w) : ws ≠ [] ↔ ∃ w, judge w := by
    constructor
    · intro h
      obtain ⟨w, hw⟩ := ws.exists_mem_of_ne_nil h
      exact ⟨w, (all w).mp hw⟩
    · rintro ⟨w, hw⟩ rfl
      exact List.not_mem_nil ((all w).mpr hw)
  exact (enumerates ys q.Judge allY).trans
    (Iff.trans ⟨Transport.positive_transport s.toShift,
      fun ⟨x, hx⟩ => ⟨s.encode x, s.complete x hx⟩⟩ (enumerates xs p.Judge allX).symm)

def ScoredTransportSound (kind : QuestionKind) : TransportKind → Prop
  | .twoWayKeepsScores => ∀ (p q : Problem) (s : Transport.TwoWay p q)
      (score : p.Witness → Int) (score' : q.Witness → Int)
      (xs : List p.Witness) (ys zs : List q.Witness),
      (∀ x, x ∈ xs ↔ p.Judge x) → (∀ y, y ∈ ys ↔ q.Judge y) →
      KeepsScores s.toShift score score' →
      (∀ x, p.Judge x → score' (s.encode x) = score x) →
      Preserved kind score' ys zs →
      ExactTransport.PreservedAlong kind score score' s.toShift.decode xs zs
  | .oneToOneKeepsScores => ∀ (p q : Problem) (s : Transport.OneToOne p q)
      (score : p.Witness → Int) (score' : q.Witness → Int)
      (xs : List p.Witness) (ys zs : List q.Witness), xs.Nodup → ys.Nodup →
      (∀ x, x ∈ xs ↔ p.Judge x) → (∀ y, y ∈ ys ↔ q.Judge y) →
      KeepsScores s.toTwoWay.toShift score score' →
      Preserved kind score' ys zs →
      ExactTransport.PreservedAlong kind score score' s.toTwoWay.toShift.decode xs zs
  | _ => False

def scoredTransportAdmits : QuestionKind → TransportKind → Bool
  | .oneOptimum, .twoWayKeepsScores | .bound, .twoWayKeepsScores
  | .existence, .twoWayKeepsScores => true
  | .oneOptimum, .oneToOneKeepsScores | .allTies, .oneToOneKeepsScores
  | .count, .oneToOneKeepsScores | .bound, .oneToOneKeepsScores
  | .existence, .oneToOneKeepsScores => true
  | _, _ => false

/-- Reading: for each score question enabled by the transport table, score keeping on the full
    judged lists followed by question-preserving target pruning preserves the question along
    the decoder. -/
theorem scoredTransport_sound (q : QuestionKind) (tr : TransportKind)
    (h : scoredTransportAdmits q tr = true) : ScoredTransportSound q tr := by
  cases tr <;> cases q <;> simp only [scoredTransportAdmits] at h <;> try contradiction
  all_goals
    first
    | exact fun _ _ s score score' xs ys _ allX allY keeps enc pruned =>
        ExactTransport.preservedAlong_prune .oneOptimum
          (two_way_keeps_scores_sound s score score' xs ys allX allY keeps enc).1 pruned
    | exact fun _ _ s score score' xs ys _ allX allY keeps enc pruned =>
        ExactTransport.preservedAlong_prune .bound
          (two_way_keeps_scores_sound s score score' xs ys allX allY keeps enc).2 pruned
    | exact fun _ _ s score score' xs ys _ allX allY _ _ pruned =>
        ExactTransport.preservedAlong_prune .existence
          (two_way_enumerations_preserve_existence s score score' xs ys allX allY) pruned
    | exact fun _ _ s score score' xs ys _ nx ny allX allY keeps pruned =>
        ExactTransport.preservedAlong_prune _
          (one_to_one_keeps_scores_sound s score score' xs ys nx ny allX allY keeps _ (by decide)) pruned

/-- An exact transport that reproduces the whole scored list uses exact-replay with no transport. -/
def transportAdmits (q : QuestionKind) (pol : Polarity) (tr : TransportKind) : Bool :=
  match tr with
  | .none => true
  | _ => (decide (q = .existence) && existenceTransportAdmits pol tr) || scoredTransportAdmits q tr

/-- Two accepted witnesses mapped to themselves: a one-to-one transport of `Transport.two`. -/
def twoIdentity : Transport.OneToOne Transport.two Transport.two :=
  ⟨⟨⟨id, fun _ h => h⟩, id, fun _ h => h⟩, fun _ _ _ _ h => h, fun w h => ⟨w, h, rfl⟩⟩

example : ExactTransport.PreservedAlong .count Preservation.tiedScore Preservation.tiedScore
    twoIdentity.toTwoWay.toShift.decode [false, true] [true, false] := by
  apply one_to_one_keeps_scores_sound twoIdentity
  · exact (by decide : ([false, true] : List Bool).Nodup)
  · exact (by decide : ([true, false] : List Bool).Nodup)
  · intro w
    cases w
    · exact ⟨fun _ => trivial, fun _ => List.mem_cons_self⟩
    · exact ⟨fun _ => trivial, fun _ => List.mem_cons_of_mem _ List.mem_cons_self⟩
  · intro w
    cases w
    · exact ⟨fun _ => trivial, fun _ => List.mem_cons_of_mem _ List.mem_cons_self⟩
    · exact ⟨fun _ => trivial, fun _ => List.mem_cons_self⟩
  · intro _ _
    rfl
  · decide

/-- Reading: equal decoded scores alone do not preserve an optimum or a bound over a two-way transport.
    A source witness scoring zero may be missing even though the target witness decodes with
    its score of one intact. -/
theorem two_way_decode_scores_alone_do_not_keep_a_bound :
    ∃ (p q : Problem) (s : Transport.TwoWay p q) (score : p.Witness → Int)
      (score' : q.Witness → Int) (xs : List p.Witness) (ys : List q.Witness),
      (∀ x, x ∈ xs ↔ p.Judge x) ∧ (∀ y, y ∈ ys ↔ q.Judge y) ∧
      KeepsScores s.toShift score score' ∧
      ¬ ExactTransport.PreservedAlong .oneOptimum score score' s.toShift.decode xs ys ∧
      ¬ ExactTransport.PreservedAlong .bound score score' s.toShift.decode xs ys := by
  let s : Transport.TwoWay Transport.two Transport.one :=
    ⟨⟨fun _ => true, fun _ _ => trivial⟩, fun _ => (), fun _ _ => trivial⟩
  refine ⟨Transport.two, Transport.one, s, fun b : Bool => if b then 1 else 0,
    fun _ => 1, [false, true], [()], ?_, ?_, ?_, ?_, ?_⟩
  · intro w
    cases w
    · exact ⟨fun _ => trivial, fun _ => List.mem_cons_self⟩
    · exact ⟨fun _ => trivial, fun _ => List.mem_cons_of_mem _ List.mem_cons_self⟩
  · intro w
    cases w
    exact ⟨fun _ => trivial, fun _ => List.mem_cons_self⟩
  · intro _ _
    rfl
  · intro optimum
    have h := optimum.1 () ⟨List.mem_cons_self, fun _ _ => Int.le_refl _⟩
    have impossible : (1 : Int) ≤ 0 := h.2 false (by simp)
    exact absurd impossible (by decide)
  · intro bound
    have lower : ∀ y : Unit, y ∈ [()] → (1 : Int) ≤ 1 := fun _ _ => Int.le_refl _
    have impossible : (1 : Int) ≤ 0 := bound.1 1 lower false (by simp)
    exact absurd impossible (by decide)

/-- Reading: even with both maps keeping scores on all accepted witnesses, a two-way transport
    can miss a tied source optimum and change the count. Two tied source witnesses can encode
    to one witness that decodes to only one of them. -/
theorem two_way_keeps_scores_does_not_keep_all_ties_or_count :
    ¬ ScoredTransportSound .allTies .twoWayKeepsScores ∧
    ¬ ScoredTransportSound .count .twoWayKeepsScores := by
  let s : Transport.TwoWay Transport.two Transport.one :=
    ⟨⟨fun _ => true, fun _ _ => trivial⟩, fun _ => (), fun _ _ => trivial⟩
  have allX : ∀ x, x ∈ [false, true] ↔ Transport.two.Judge x := by
    intro x
    cases x <;> exact ⟨fun _ => trivial, fun _ => by simp⟩
  have allY : ∀ y, y ∈ [()] ↔ Transport.one.Judge y := by
    intro y
    cases y
    exact ⟨fun _ => trivial, fun _ => List.mem_cons_self⟩
  constructor
  · intro h
    have ties := h Transport.two Transport.one s (fun _ => 0) (fun _ => 0) [false, true] [()] [()]
      allX allY (fun _ _ => rfl) (fun _ _ => rfl) (fun _ => Iff.rfl)
    obtain ⟨_, _, decoded⟩ := (ties false).mp ⟨by simp, fun _ _ => Int.le_refl _⟩
    exact Bool.noConfusion (show true = false from decoded)
  · intro h
    have count := h Transport.two Transport.one s (fun _ => 0) (fun _ => 0) [false, true] [()] [()]
      allX allY (fun _ _ => rfl) (fun _ _ => rfl) rfl
    have impossible : (1 : Nat) = 2 := count
    exact absurd impossible (by decide)

/-- Reading: a one-to-one transport does not keep the count of minimizing occurrences. Source and
    target accept the same two witnesses and the decoder is the identity; with source scores 0 and
    1 and target scores 0 and 0, the target, answering with its own score, has two minimizing
    occurrences and the source has one. -/
theorem count_is_not_sound_over_a_one_to_one_transport :
    ∃ (p q : Problem) (s : Transport.OneToOne p q) (score : p.Witness → Int)
      (score' : q.Witness → Int) (xs : List p.Witness) (ys : List q.Witness),
      xs.Nodup ∧ (∀ w, w ∈ xs ↔ p.Judge w) ∧ ys.Nodup ∧ (∀ w, w ∈ ys ↔ q.Judge w) ∧
      ¬ ExactTransport.PreservedAlong .count score score' s.toTwoWay.toShift.decode xs ys := by
  refine ⟨Transport.two, Transport.two, twoIdentity, fun b : Bool => if b then 1 else 0,
    fun _ => 0, [false, true], [false, true], ?_, ?_, ?_, ?_, ?_⟩
  · exact List.nodup_cons.mpr ⟨by simp, List.nodup_cons.mpr ⟨by simp, List.nodup_nil⟩⟩
  · intro w
    cases w <;> exact ⟨fun _ => trivial, fun _ => by simp⟩
  · exact List.nodup_cons.mpr ⟨by simp, List.nodup_cons.mpr ⟨by simp, List.nodup_nil⟩⟩
  · intro w
    cases w <;> exact ⟨fun _ => trivial, fun _ => by simp⟩
  · show ¬ ((minimizers (fun _ => (0 : Int)) [false, true]).length =
      (minimizers (fun b : Bool => if b then (1 : Int) else 0) [false, true]).length)
    decide

/-- Reading: the gate refuses a transported count unless it has a one-to-one score-keeping
    transport, whatever the polarity. -/
theorem count_over_a_transport_is_refused (pol : Polarity) (tr : TransportKind)
    (h : tr ≠ .none) (hs : tr ≠ .oneToOneKeepsScores) :
    transportAdmits .count pol tr = false := by
  cases tr
  · exact absurd rfl h
  all_goals first | rfl | exact absurd rfl hs

/-! ## The gate -/

/-- What a proposed meta move declares. -/
structure Move where
  question : QuestionKind
  certificate : CertificateKind
  shape : Shape
  evidence : Label
  claim : Label
  bridge : Bool
  scope : ScopeRelation
  polarity : Polarity
  transport : TransportKind
  deriving DecidableEq, Repr

/-- The gate's answer: admitted, or the first rule that refuses. -/
inductive Verdict where
  | admitted
  | uncheckedEvidence
  | labelRefused
  | scopeChanged
  | transportRefused
  | claimIsNotAnAnswer
  | certificateDoesNotServe
  deriving DecidableEq, Repr

/-- A bound question can use a non-exact answer of its own label where that label is modelled.
    The score-keeping rules have no Estimated predicate. -/
abbrev ClaimAnswers (m : Move) : Prop :=
  (m.claim = .exact ∨ m.question = .bound) ∧
    (m.claim = .estimated → m.transport ≠ .twoWayKeepsScores ∧ m.transport ≠ .oneToOneKeepsScores)

def gate (m : Move) : Verdict :=
  if m.evidence = .unchecked then .uncheckedEvidence
  else if labelAdmits m.evidence m.claim m.bridge = false then .labelRefused
  else if reuseAdmits m.scope = false then .scopeChanged
  else if transportAdmits m.question m.polarity m.transport = false then .transportRefused
  else if ¬ ClaimAnswers m then .claimIsNotAnAnswer
  else if admits m.question m.certificate m.shape = false then .certificateDoesNotServe
  else .admitted

/-- Reading: the gate admits a move if and only if its evidence is not Unchecked and each of the
    five other rules passes. -/
theorem gate_iff (m : Move) :
    gate m = .admitted ↔
      (m.evidence ≠ .unchecked ∧ labelAdmits m.evidence m.claim m.bridge = true ∧
        reuseAdmits m.scope = true ∧ transportAdmits m.question m.polarity m.transport = true ∧
        ClaimAnswers m ∧
        admits m.question m.certificate m.shape = true) := by
  unfold gate
  constructor
  · intro h
    split at h
    · exact absurd h (by decide)
    · rename_i h1
      split at h
      · exact absurd h (by decide)
      · rename_i h2
        split at h
        · exact absurd h (by decide)
        · rename_i h3
          split at h
          · exact absurd h (by decide)
          · rename_i h4
            split at h
            · exact absurd h (by decide)
            · rename_i h5
              split at h
              · exact absurd h (by decide)
              · rename_i h6
                exact ⟨h1, by simpa using h2, by simpa using h3, by simpa using h4,
                  Decidable.of_not_not h5, by simpa using h6⟩
  · rintro ⟨h1, h2, h3, h4, h5, h6⟩
    have answer : ¬ ¬ ClaimAnswers m := fun refused => refused h5
    simp only [if_neg h1, h2, h3, h4, h6, Bool.true_eq_false, if_false, if_neg answer]

/-- Reading: for every move the gate admits, the label rule, the scope rule and the certificate
    rule each hold in their stated meaning, the claim answers the question, and if
    the move uses a transport then either the existence rule holds or the score question is
    preserved along the decoder. -/
theorem gate_sound (m : Move) (h : gate m = .admitted) :
    LabelSound m.evidence m.claim m.bridge ∧ ReuseSound m.scope ∧
      Sound m.question m.certificate m.shape ∧ ClaimAnswers m ∧
      (m.transport ≠ .none →
        (m.question = .existence ∧ ExistenceTransportSound m.polarity m.transport) ∨
          ScoredTransportSound m.question m.transport) := by
  obtain ⟨_, h2, h3, h4, h5, h6⟩ := (gate_iff m).mp h
  refine ⟨(labelAdmits_iff _ _ _).mp h2, (reuseAdmits_iff _).mp h3,
    (admits_iff_sound _ _ _).mp h6, h5, ?_⟩
  intro hne
  have served : ((decide (m.question = .existence) && existenceTransportAdmits m.polarity m.transport) ||
      scoredTransportAdmits m.question m.transport) = true := by
    cases htr : m.transport <;> first
    | exact absurd htr hne
    | simpa only [htr, transportAdmits] using h4
  simp only [Bool.or_eq_true, Bool.and_eq_true, decide_eq_true_eq] at served
  rcases served with ⟨hq, ht⟩ | scored
  · exact Or.inl ⟨hq, (existenceTransportAdmits_iff _ _).mp ht⟩
  · exact Or.inr (scoredTransport_sound _ _ scored)

/-- Reading: a weak certificate offered for an all-ties question is refused, whatever else the
    move declares. -/
theorem weak_for_all_ties_is_refused (m : Move) (hq : m.question = .allTies)
    (hc : m.certificate = .weak) : gate m ≠ .admitted := by
  intro h
  have h6 := ((gate_iff m).mp h).2.2.2.2.2
  rw [hq, hc] at h6
  cases hs : m.shape <;> rw [hs] at h6 <;> exact absurd h6 (by decide)

/-- Reading: no move with Unchecked evidence is admitted. -/
theorem unchecked_evidence_is_refused (m : Move) (he : m.evidence = .unchecked) :
    gate m = .uncheckedEvidence := by
  unfold gate
  simp [he]

/-- Reading: an admitted label stays the same except when Exact supplies a Bounded claim for a
    bound question. Estimated stays separate, and Bounded never supplies Exact. -/
theorem label_only_changes_downward (m : Move) (h : gate m = .admitted) :
    m.claim = m.evidence ∨ (m.evidence = .exact ∧ m.claim = .bounded ∧ m.question = .bound) := by
  have h2 := ((gate_iff m).mp h).2.1
  simp only [labelAdmits, Bool.or_eq_true, Bool.and_eq_true, decide_eq_true_eq] at h2
  rcases h2 with ⟨he, hc⟩ | ⟨same, _⟩
  · have onlyBound := ((gate_iff m).mp h).2.2.2.2.1.1
    rw [hc] at onlyBound
    exact Or.inr ⟨he, hc, onlyBound.resolve_left (by decide)⟩
  · exact Or.inl same.symm

#print axioms exact_as_zero_gap_bound
#print axioms exact_branch_of_optimum_claim_is_numeric
#print axioms labelAdmits_iff
#print axioms reuseAdmits_iff
#print axioms existenceTransportAdmits_iff
#print axioms acceptedCountTransportAdmits_iff
#print axioms one_to_one_keeps_scores_sound
#print axioms two_way_keeps_scores_sound
#print axioms two_way_enumerations_preserve_existence
#print axioms scoredTransport_sound
#print axioms two_way_decode_scores_alone_do_not_keep_a_bound
#print axioms two_way_keeps_scores_does_not_keep_all_ties_or_count
#print axioms count_is_not_sound_over_a_one_to_one_transport
#print axioms count_over_a_transport_is_refused
#print axioms gate_iff
#print axioms gate_sound
#print axioms weak_for_all_ties_is_refused
#print axioms unchecked_evidence_is_refused
#print axioms label_only_changes_downward

end MetaKernel.Gate
