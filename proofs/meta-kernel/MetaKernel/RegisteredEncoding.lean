import MetaKernel.Gate

namespace MetaKernel.RegisteredEncoding
open MetaKernel CheckedMeta

abbrev integerProblem (accept : Int → Bool) : Problem :=
  ⟨Int, fun x => accept x = true, fun _ => inferInstance⟩

/-- Reading: for any integer-witness family and integer objective, reflecting both by negation
    gives a bijection of accepted witnesses. Both maps are negation and both keep scores. The
    family can be the accepted predicate produced by any of the registered family tests. -/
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
    witness decodes by negation to a source witness with the same score, the decoded target
    list is a permutation of the source list. -/
theorem reflected_coverage (score score' : Int → Int) (xs ys : List Int)
    (nx : xs.Nodup) (ny : ys.Nodup)
    (checked : ∀ y ∈ ys, -y ∈ xs ∧ score' y = score (-y))
    (hsize : ys.length = xs.length) :
    (ys.map (fun y => -y)).Perm xs := by
  let decoded := ys.map (fun y => -y)
  have nd : decoded.Nodup :=
    ny.map (fun y => -y) (fun _ _ hne heq => hne (Int.neg_inj.mp heq))
  have subset : decoded ⊆ xs := by
    intro x hx
    obtain ⟨y, hy, rfl⟩ := List.mem_map.mp hx
    exact (checked y hy).1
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

abbrev listedIntegerProblem (xs : List Int) : Problem :=
  ⟨Int, fun x => x ∈ xs, fun _ => inferInstance⟩

/-- Reading: the Exact source and accepted target lists, distinct IDs, checked decoded source
    membership and score equality, and matching counts license the order-free scored answers.
    Evaluate the target at its own scores, then decode with integer negation. Existence is
    preserved in both directions. -/
theorem checked_reflection_keeps_scores (score score' : Int → Int) (xs ys : List Int)
    (nx : xs.Nodup) (ny : ys.Nodup)
    (checked : ∀ y ∈ ys, -y ∈ xs ∧ score' y = score (-y))
    (hsize : ys.length = xs.length)
    (kind : QuestionKind) (orderFree : kind ≠ .orderedMinimizers ∧ kind ≠ .witnessIdentity) :
    ExactTransport.PreservedAlong kind score score' (fun y => -y) xs ys := by
  have perm := reflected_coverage score score' xs ys nx ny checked hsize
  have complete : ∀ x ∈ xs, -x ∈ ys := by
    intro x hx
    obtain ⟨y, hy, h⟩ := List.mem_map.mp (perm.mem_iff.mpr hx)
    rw [← h, Int.neg_neg]
    exact hy
  let transport : Transport.OneToOne (listedIntegerProblem xs) (listedIntegerProblem ys) :=
    { toTwoWay :=
        { toShift := ⟨fun y => -y, fun y hy => (checked y hy).1⟩
          encode := fun x => -x
          complete := complete }
      injective := fun _ _ _ _ h => Int.neg_inj.mp h
      onto := fun x hx => ⟨-x, complete x hx, Int.neg_neg x⟩ }
  exact Gate.one_to_one_keeps_scores_sound transport score score' xs ys nx ny
    (fun _ => Iff.rfl) (fun _ => Iff.rfl) (fun y hy => (checked y hy).2) kind orderFree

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
