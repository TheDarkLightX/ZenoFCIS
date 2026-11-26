import MetaKernel.Gate

namespace MetaKernel.RegisteredEncoding
open MetaKernel CheckedMeta

abbrev integerProblem (accept : Int → Bool) : Problem :=
  ⟨Int, fun x => accept x = true, fun _ => inferInstance⟩

/-- Reading: for any integer-witness family and integer objective, reflecting both by negation
    gives a bijection of accepted witnesses. Both maps are negation and both keep scores. -/
theorem reflection_keeps_scores (accept : Int → Bool) (score : Int → Int) :
    ∃ s : Transport.OneToOne (integerProblem accept) (integerProblem (fun y => accept (-y))),
      s.toTwoWay.toShift.decode = (fun y : Int => -y) ∧
      s.toTwoWay.encode = (fun x : Int => -x) ∧
      Gate.KeepsScores s.toTwoWay.toShift score (fun y => score (-y)) ∧
      (∀ x : Int, accept x = true → score (-(s.toTwoWay.encode x)) = score x) := by
  let transport : Transport.OneToOne (integerProblem accept) (integerProblem (fun y => accept (-y))) :=
    { toTwoWay :=
        { toShift := ⟨fun y => -y, fun _ h => h⟩
          encode := fun x => -x
          complete := fun x h => show accept (-(-x)) = true by simpa using h }
      injective := by
        intro a b _ _ h
        change -a = -b at h
        exact Int.neg_inj.mp h
      onto := by
        intro x h
        exact ⟨-x, by change accept (-(-x)) = true; simpa using h, Int.neg_neg x⟩ }
  refine ⟨transport, rfl, rfl, fun _ _ => rfl, fun x _ => ?_⟩
  change score (-(-x)) = score x
  rw [Int.neg_neg]

example : (integerProblem (fun y => (-y) == 7)).Judge (-7) := rfl

/-- Reading: for duplicate-free source and target lists of the same length, if every target
    witness decodes by negation to a source witness, the decoded target list is a permutation
    of the source list. -/
theorem reflected_coverage (xs ys : List Int)
    (nx : xs.Nodup) (ny : ys.Nodup)
    (membership : ∀ y ∈ ys, -y ∈ xs)
    (hsize : ys.length = xs.length) :
    (ys.map (fun y => -y)).Perm xs := by
  let decoded := ys.map (fun y => -y)
  have nd : decoded.Nodup :=
    ny.map (fun y => -y) (fun _ _ hne heq => hne (Int.neg_inj.mp heq))
  have subset : decoded ⊆ xs := by
    intro x hx
    obtain ⟨y, hy, rfl⟩ := List.mem_map.mp hx
    exact membership y hy
  let kept := xs.filter (fun x => decide (x ∈ decoded))
  have sublist : List.Sublist kept xs := List.filter_sublist
  have perm : decoded.Perm kept := by
    apply List.perm_iff_count.mpr
    intro x
    rw [nd.count, (sublist.nodup nx).count]
    have same : x ∈ decoded ↔ x ∈ kept := by
      simp only [kept, List.mem_filter, decide_eq_true_eq]
      exact ⟨fun h => ⟨subset h, h⟩, And.right⟩
    simp only [same]
  have length : decoded.length = xs.length := by simpa [decoded] using hsize
  have full : kept = xs := sublist.eq_of_length (perm.length_eq.symm.trans length)
  simpa only [full] using perm

/-- Reading: let the source and target lists of integers be duplicate-free and of equal length,
    and let every target witness, negated, be a source witness with the same score. Then for every
    question kind except ordered minimizers and witness identity, the target list, scored by its
    own score and decoded by negation, answers the question about the source list. This includes
    existence in both directions, also for empty lists. For the count, `reflected_coverage` gives
    the decoded permutation, and score-preserving permutation transport keeps the number of
    minimizing occurrences. -/
theorem checked_reflection_keeps_scores (score score' : Int → Int) (xs ys : List Int)
    (nx : xs.Nodup) (ny : ys.Nodup)
    (checked : ∀ y ∈ ys, -y ∈ xs ∧ score' y = score (-y))
    (hsize : ys.length = xs.length)
    (kind : QuestionKind) (orderFree : kind ≠ .orderedMinimizers ∧ kind ≠ .witnessIdentity) :
    ExactTransport.PreservedAlong kind score score' (fun y => -y) xs ys := by
  have perm := reflected_coverage xs ys nx ny (fun y hy => (checked y hy).1) hsize
  exact ExactTransport.perm_transport_sound ⟨perm, fun y hy => (checked y hy).2⟩ kind orderFree

example : ExactTransport.PreservedAlong .bound id (fun y : Int => -y) (fun y => -y)
    [0, 1] [-1, 0] := by
  apply checked_reflection_keeps_scores
  · decide
  · decide
  · intro y hy
    simp at hy
    rcases hy with rfl | rfl <;> decide
  · rfl
  · decide

-- An empty target passes the point checks vacuously and cannot cover a nonempty source.
example : ([0] : List Int).Nodup ∧ ([] : List Int).Nodup ∧
    (∀ y ∈ ([] : List Int), -y ∈ ([0] : List Int) ∧ (0 : Int) = 0) ∧
    ¬ (([] : List Int).map (fun y => -y)).Perm [0] := by
  simp

#print axioms reflection_keeps_scores
#print axioms reflected_coverage
#print axioms checked_reflection_keeps_scores

end MetaKernel.RegisteredEncoding
