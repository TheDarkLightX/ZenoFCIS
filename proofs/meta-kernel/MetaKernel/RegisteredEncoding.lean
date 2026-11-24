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

#print axioms reflection_keeps_scores

end MetaKernel.RegisteredEncoding
