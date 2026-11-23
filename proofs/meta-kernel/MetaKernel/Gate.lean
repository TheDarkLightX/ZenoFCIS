/-
The admission gate's rulebook.

A proposed meta move declares nine things. `gate` decides it by six rules, in a fixed order, and
names the first rule that refuses. Four rules are exact: each has a table and a theorem that the
table admits exactly the sound cases of a stated meaning (`admits_iff_sound`, `labelAdmits_iff`,
`reuseAdmits_iff`, and for transports `existenceTransportAdmits_iff`). Two are refusals by
definition, each backed by a counterexample theorem: unchecked evidence supports nothing, and a
bound is not an answer. A transport serves the existence question only; every other question over
a transport is refused (default deny). In particular the count question, which counts minimizing
occurrences, is not kept by any transport (`count_is_not_sound_over_a_one_to_one_transport`); the
number of accepted witnesses, which a one-to-one transport keeps (`acceptedCountTransportAdmits_iff`),
is a different quantity and no question word names it.
-/
import MetaKernel.QuestionKinds
import MetaKernel.Family
import MetaKernel.Reuse
import MetaKernel.Transport
import MetaKernel.ExactTransport

namespace MetaKernel.Gate
open MetaKernel CheckedMeta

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

/-! ## Rule: labels never convert, and a non-exact label needs its own bridge -/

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

/-- Evidence labelled `evidence` supports a claim labelled `claim`: for every transport (with a
    bridge for the evidence's label when one is declared), a target answer of the evidence's label
    yields a source answer of the claim's label. -/
def LabelSound (evidence claim : Label) (bridge : Bool) : Prop :=
  ∀ (I J : Type) (source : Graded I) (target : Graded J) (m : GradedMove source target),
    (bridge = true → Nonempty (Bridge m evidence)) →
    ∀ (i : I) (a : target.Ans evidence), target.ok evidence (m.encode i) a →
      ∃ a' : source.Ans claim, source.ok claim i a'

def labelAdmits (evidence claim : Label) (bridge : Bool) : Bool :=
  decide (evidence = claim) && (decide (evidence = .exact) || bridge)

/-- Reading: evidence of one label supports a claim of another label in no case, supports an Exact
    claim from Exact evidence always, and supports a claim of the same non-exact label exactly
    when a bridge for that label is declared. -/
theorem labelAdmits_iff (evidence claim : Label) (bridge : Bool) :
    labelAdmits evidence claim bridge = true ↔ LabelSound evidence claim bridge := by
  constructor
  · intro h I J source target m hb i a ha
    simp only [labelAdmits, Bool.and_eq_true, Bool.or_eq_true, decide_eq_true_eq] at h
    obtain ⟨heq, hor⟩ := h
    subst heq
    rcases hor with hex | hbr
    · subst hex
      exact ⟨m.decode i a, m.sound i a ha⟩
    · obtain ⟨br⟩ := hb hbr
      exact ⟨br.decode i a, br.preserves i a ha⟩
  · intro hs
    by_cases heq : evidence = claim
    · subst heq
      by_cases hex : evidence = .exact
      · simp [labelAdmits, hex]
      · cases bridge with
        | true => simp [labelAdmits]
        | false =>
          exfalso
          let target : Graded Unit := ⟨fun _ => Unit, fun l _ _ => l = evidence⟩
          let source : Graded Unit := ⟨fun _ => Unit, fun _ _ _ => False⟩
          let m : GradedMove source target :=
            ⟨id, fun _ a => a, fun _ _ (h : Label.exact = evidence) => hex h.symm⟩
          obtain ⟨_, hfalse⟩ := hs Unit Unit source target m (fun h => Bool.noConfusion h) () ()
            (rfl : evidence = evidence)
          exact hfalse
    · exfalso
      let target : Graded Unit := ⟨fun _ => Unit, fun l _ _ => l = evidence⟩
      let source : Graded Unit := ⟨fun _ => Unit, fun l _ _ => l ≠ claim⟩
      let m : GradedMove source target :=
        ⟨id, fun _ a => a, fun _ _ (h : Label.exact = evidence) => fun hc => heq (h.symm.trans hc)⟩
      have br : Nonempty (Bridge m evidence) := ⟨⟨fun _ a => a, fun _ _ _ => heq⟩⟩
      obtain ⟨_, hne⟩ := hs Unit Unit source target m (fun _ => br) () ()
        (rfl : evidence = evidence)
      exact hne rfl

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
  | .positive, .twoWay => ∀ (p q : Problem), Transport.TwoWay p q →
      (∃ wit, q.Judge wit) → ∃ wit, p.Judge wit
  | .negative, .twoWay => ∀ (p q : Problem), Transport.TwoWay p q →
      (¬ ∃ wit, q.Judge wit) → ¬ ∃ wit, p.Judge wit
  | .positive, .oneToOne => ∀ (p q : Problem), Transport.OneToOne p q →
      (∃ wit, q.Judge wit) → ∃ wit, p.Judge wit
  | .negative, .oneToOne => ∀ (p q : Problem), Transport.OneToOne p q →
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
  · exact ⟨fun _ _ h => h, fun _ => rfl⟩
  · constructor
    · intro h
      exact absurd h (by decide)
    · intro hs
      exfalso
      exact hs Transport.yes Transport.no Transport.yesToNo (fun ⟨_, h⟩ => h) ⟨(), trivial⟩
  · exact ⟨fun _ _ _ s h => Transport.twoWay_absence s h, fun _ => rfl⟩
  · exact ⟨fun _ _ _ s h => Transport.twoWay_absence s.toTwoWay h, fun _ => rfl⟩

/-- What each kind of transport promises about the number of accepted witnesses: a duplicate-free
    list of exactly the accepted target witnesses decodes to a duplicate-free list of exactly the
    accepted source witnesses. This is not the count question, which counts minimizing occurrences
    by score; the gate does not use this table (fix round 2). -/
def AcceptedCountTransportSound : TransportKind → Prop
  | .none => ∀ (p : Problem) (ws : List p.Witness), ws.Nodup → (∀ wit, wit ∈ ws ↔ p.Judge wit) →
      (ws.map id).Nodup ∧ ∀ wit, wit ∈ ws.map id ↔ p.Judge wit
  | .oneWay => ∀ (p q : Problem) (s : Shift p q) (ws : List q.Witness), ws.Nodup →
      (∀ wit, wit ∈ ws ↔ q.Judge wit) →
      (ws.map s.decode).Nodup ∧ ∀ wit, wit ∈ ws.map s.decode ↔ p.Judge wit
  | .twoWay => ∀ (p q : Problem) (s : Transport.TwoWay p q) (ws : List q.Witness), ws.Nodup →
      (∀ wit, wit ∈ ws ↔ q.Judge wit) →
      (ws.map s.toShift.decode).Nodup ∧ ∀ wit, wit ∈ ws.map s.toShift.decode ↔ p.Judge wit
  | .oneToOne => ∀ (p q : Problem) (s : Transport.OneToOne p q) (ws : List q.Witness), ws.Nodup →
      (∀ wit, wit ∈ ws ↔ q.Judge wit) →
      (ws.map s.toTwoWay.toShift.decode).Nodup ∧
        ∀ wit, wit ∈ ws.map s.toTwoWay.toShift.decode ↔ p.Judge wit

def acceptedCountTransportAdmits : TransportKind → Bool
  | .none => true
  | .oneToOne => true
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

/-- A transport serves the existence question only. Every other question kind over a transport is
    refused, because no theorem of this library licenses it; for the count question there is a
    counterexample (`count_is_not_sound_over_a_one_to_one_transport`). An exact transport is
    declared by its exact-replay certificate with no transport
    (`ExactTransport.exact_transport_sound`). -/
def transportAdmits (q : QuestionKind) (pol : Polarity) (tr : TransportKind) : Bool :=
  match tr with
  | .none => true
  | _ => decide (q = .existence) && existenceTransportAdmits pol tr

/-- Two accepted witnesses mapped to themselves: a one-to-one transport of `Transport.two`. -/
def twoIdentity : Transport.OneToOne Transport.two Transport.two :=
  ⟨⟨⟨id, fun _ h => h⟩, id, fun _ h => h⟩, fun _ _ _ _ h => h, fun w h => ⟨w, h, rfl⟩⟩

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

/-- Reading: the gate refuses the count question over every transport, whatever the polarity. -/
theorem count_over_a_transport_is_refused (pol : Polarity) (tr : TransportKind)
    (h : tr ≠ .none) : transportAdmits .count pol tr = false := by
  cases tr
  · exact absurd rfl h
  all_goals rfl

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

def gate (m : Move) : Verdict :=
  if m.evidence = .unchecked then .uncheckedEvidence
  else if labelAdmits m.evidence m.claim m.bridge = false then .labelRefused
  else if reuseAdmits m.scope = false then .scopeChanged
  else if transportAdmits m.question m.polarity m.transport = false then .transportRefused
  else if ¬ (m.claim = .exact ∨ m.question = .bound) then .claimIsNotAnAnswer
  else if admits m.question m.certificate m.shape = false then .certificateDoesNotServe
  else .admitted

/-- Reading: the gate admits a move if and only if its evidence is not Unchecked and each of the
    five other rules passes. -/
theorem gate_iff (m : Move) :
    gate m = .admitted ↔
      (m.evidence ≠ .unchecked ∧ labelAdmits m.evidence m.claim m.bridge = true ∧
        reuseAdmits m.scope = true ∧ transportAdmits m.question m.polarity m.transport = true ∧
        (m.claim = .exact ∨ m.question = .bound) ∧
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
    simp [h1, h2, h3, h4, h5, h6]

/-- Reading: for every move the gate admits, the label rule, the scope rule and the certificate
    rule each hold in their stated meaning, the claim is Exact or the question is a bound, and if
    the move uses a transport then the question is existence and the existence rule holds for that
    transport. -/
theorem gate_sound (m : Move) (h : gate m = .admitted) :
    LabelSound m.evidence m.claim m.bridge ∧ ReuseSound m.scope ∧
      Sound m.question m.certificate m.shape ∧ (m.claim = .exact ∨ m.question = .bound) ∧
      (m.transport ≠ .none →
        m.question = .existence ∧ ExistenceTransportSound m.polarity m.transport) := by
  obtain ⟨_, h2, h3, h4, h5, h6⟩ := (gate_iff m).mp h
  refine ⟨(labelAdmits_iff _ _ _).mp h2, (reuseAdmits_iff _).mp h3,
    (admits_iff_sound _ _ _).mp h6, h5, ?_⟩
  intro hne
  have served : m.question = .existence ∧ existenceTransportAdmits m.polarity m.transport = true := by
    unfold transportAdmits at h4
    cases htr : m.transport with
    | none => exact absurd htr hne
    | oneWay =>
      rw [htr] at h4
      simpa only [Bool.and_eq_true, decide_eq_true_eq] using h4
    | twoWay =>
      rw [htr] at h4
      simpa only [Bool.and_eq_true, decide_eq_true_eq] using h4
    | oneToOne =>
      rw [htr] at h4
      simpa only [Bool.and_eq_true, decide_eq_true_eq] using h4
  exact ⟨served.1, (existenceTransportAdmits_iff _ _).mp served.2⟩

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

/-- Reading: no move whose claim is a different label from its evidence is admitted, so a bound
    never becomes an exact answer and an estimate never becomes a bound. -/
theorem label_never_changes (m : Move) (h : gate m = .admitted) : m.claim = m.evidence := by
  have h2 := ((gate_iff m).mp h).2.1
  simp only [labelAdmits, Bool.and_eq_true, decide_eq_true_eq] at h2
  exact h2.1.symm

#print axioms labelAdmits_iff
#print axioms reuseAdmits_iff
#print axioms existenceTransportAdmits_iff
#print axioms acceptedCountTransportAdmits_iff
#print axioms count_is_not_sound_over_a_one_to_one_transport
#print axioms count_over_a_transport_is_refused
#print axioms gate_iff
#print axioms gate_sound
#print axioms weak_for_all_ties_is_refused
#print axioms unchecked_evidence_is_refused
#print axioms label_never_changes

end MetaKernel.Gate
