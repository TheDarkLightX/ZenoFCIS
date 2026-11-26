/-
Questions over a family of candidates.

Some questions are not about every candidate but about the candidates that pass a test fixed by the
original list: the candidates optimal in every selected cost model, or the candidates within
budget in every world. The seven question kinds, the four certificate kinds and the two shapes
keep their meanings, read over the family: a dropped candidate matters only if it is in the
family, and a retained one stands for it only if it is in the family too. The decision table
gives a uniform guarantee over all family predicates (`admits_iff_sound_in_family`).

This settles how a rule restriction is declared. A filter that drops no common optimum is a strict
certificate with a literal filter over the family of common optima. It is not an exact replay
(the retained list is not the original list), and it is not strict model by model.
-/
import MetaKernel.QuestionKinds

namespace MetaKernel.Family
open MetaKernel Preservation

section General
variable {α : Type}

/-- What each certificate kind asserts about the original list `xs` and the retained list `ys`
    when the question is asked over the candidates that pass `fam`. With the test that passes
    every candidate this is `Cert`. -/
def CertIn (c : CertificateKind) (score : α → Int) (fam : α → Bool) (xs ys : List α) : Prop :=
  match c with
  | .weak => (∀ x, x ∈ ys → x ∈ xs) ∧
      ∀ x, x ∈ xs → ¬ x ∈ ys → fam x = true → ∃ y, y ∈ ys ∧ fam y = true ∧ score y ≤ score x
  | .strict => (∀ x, x ∈ ys → x ∈ xs) ∧
      ∀ x, x ∈ xs → ¬ x ∈ ys → fam x = true → ∃ y, y ∈ ys ∧ fam y = true ∧ score y < score x
  | .exactReplay => ys = xs
  | .fullEnumeration => ∀ x, x ∈ ys ↔ x ∈ xs

/-- The retained list answers a question of kind `q` about the family: the answer over the
    retained family members is the answer over the original family members. -/
def PreservedIn (q : QuestionKind) (score : α → Int) (fam : α → Bool) (xs ys : List α) : Prop :=
  Preserved q score (xs.filter fam) (ys.filter fam)

end General

/-- A combination is sound over families when, for every candidate type, score, family test,
    original list and retained list, the certificate and the shape imply that the question's
    answer over the family is preserved. -/
def SoundIn (q : QuestionKind) (c : CertificateKind) (s : Shape) : Prop :=
  ∀ (α : Type) (score : α → Int) (fam : α → Bool) (xs ys : List α),
    CertIn c score fam xs ys → ShapeOK s xs ys → PreservedIn q score fam xs ys

section Lemmas
variable {α : Type}

/-- Reading: filtering by two tests gives the same list in either order. -/
theorem family_filter_comm (fam keep : α → Bool) (xs : List α) :
    (xs.filter keep).filter fam = (xs.filter fam).filter keep := by
  rw [List.filter_filter, List.filter_filter]
  apply List.filter_congr
  intro x _
  exact Bool.and_comm _ _

/-- Reading: a certificate over a family is that certificate between the two lists of family
    members. -/
theorem cert_of_certIn (c : CertificateKind) {score : α → Int} {fam : α → Bool} {xs ys : List α}
    (h : CertIn c score fam xs ys) : Cert c score (xs.filter fam) (ys.filter fam) := by
  cases c
  case weak =>
    refine ⟨fun x hx => ?_, fun x hx hd => ?_⟩
    · have hm := List.mem_filter.mp hx
      exact List.mem_filter.mpr ⟨h.1 x hm.1, hm.2⟩
    · have hm := List.mem_filter.mp hx
      obtain ⟨y, hy, hfy, hle⟩ := h.2 x hm.1 (fun hin => hd (List.mem_filter.mpr ⟨hin, hm.2⟩)) hm.2
      exact ⟨y, List.mem_filter.mpr ⟨hy, hfy⟩, hle⟩
  case strict =>
    refine ⟨fun x hx => ?_, fun x hx hd => ?_⟩
    · have hm := List.mem_filter.mp hx
      exact List.mem_filter.mpr ⟨h.1 x hm.1, hm.2⟩
    · have hm := List.mem_filter.mp hx
      obtain ⟨y, hy, hfy, hlt⟩ := h.2 x hm.1 (fun hin => hd (List.mem_filter.mpr ⟨hin, hm.2⟩)) hm.2
      exact ⟨y, List.mem_filter.mpr ⟨hy, hfy⟩, hlt⟩
  case exactReplay =>
    have e : ys = xs := h
    show ys.filter fam = xs.filter fam
    rw [e]
  case fullEnumeration =>
    intro x
    rw [List.mem_filter, List.mem_filter, h x]

/-- Reading: a literal filter of the original list gives a literal filter between the two lists of
    family members. -/
theorem shape_of_family (s : Shape) (fam : α → Bool) {xs ys : List α} (h : ShapeOK s xs ys) :
    ShapeOK s (xs.filter fam) (ys.filter fam) := by
  cases s
  · trivial
  · obtain ⟨keep, rfl⟩ := h
    exact ⟨keep, family_filter_comm fam keep xs⟩

/-- Reading: the test that passes every candidate leaves a list unchanged. -/
theorem filter_all (xs : List α) : xs.filter (fun _ => true) = xs :=
  List.filter_eq_self.mpr (fun _ _ => rfl)

/-- Reading: with the test that passes every candidate, a certificate is a certificate over the
    family. -/
theorem certIn_of_cert (c : CertificateKind) {score : α → Int} {xs ys : List α}
    (h : Cert c score xs ys) : CertIn c score (fun _ => true) xs ys := by
  cases c
  case weak =>
    exact ⟨h.1, fun x hx hd _ => let ⟨y, hy, hle⟩ := h.2 x hx hd; ⟨y, hy, rfl, hle⟩⟩
  case strict =>
    exact ⟨h.1, fun x hx hd _ => let ⟨y, hy, hlt⟩ := h.2 x hx hd; ⟨y, hy, rfl, hlt⟩⟩
  case exactReplay => exact h
  case fullEnumeration => exact h

end Lemmas

/-- Reading: every combination that the table admits is sound over every family. -/
theorem sound_in_family (q : QuestionKind) (c : CertificateKind) (s : Shape)
    (h : admits q c s = true) : SoundIn q c s :=
  fun α score fam _ _ hc hs =>
    sound_of_admits q c s h α score _ _ (cert_of_certIn c hc) (shape_of_family s fam hs)

/-- Reading: the table admits a combination exactly when it preserves the answer for every
    candidate type, score, family predicate and original and retained list satisfying the
    certificate and shape. A refused combination can still preserve the answer on a particular
    family, for example when the family is always empty. -/
theorem admits_iff_sound_in_family (q : QuestionKind) (c : CertificateKind) (s : Shape) :
    admits q c s = true ↔ SoundIn q c s := by
  constructor
  · exact sound_in_family q c s
  · intro hs
    apply (admits_iff_sound q c s).mpr
    intro α score xs ys hc hsh
    have := hs α score (fun _ => true) xs ys (certIn_of_cert c hc) hsh
    unfold PreservedIn at this
    rw [filter_all, filter_all] at this
    exact this

/-- Reading: a strict certificate with a literal filter is admitted for every question kind. -/
theorem strict_filter_admitted (q : QuestionKind) : admits q .strict .literalFilter = true := by
  cases q <;> rfl

section Restriction
variable {α : Type}

/-- Reading (the generalised literal-filter rule): a filter that drops no member of the family is a
    strict certificate over the family, whatever the score. -/
theorem filter_is_strict (score : α → Int) (fam keep : α → Bool) (xs : List α)
    (keeps : ∀ x, x ∈ xs → fam x = true → keep x = true) :
    CertIn .strict score fam xs (xs.filter keep) :=
  ⟨fun _ hx => (List.mem_filter.mp hx).1,
    fun x hx hd hf => absurd (List.mem_filter.mpr ⟨hx, keeps x hx hf⟩) hd⟩

/-- Reading: a filter that drops no member of the family answers every kind of question about the
    family: one optimum, all ties, ordered minimizers, count, witness identity, existence and
    bound. -/
theorem filter_serves_every_question (score : α → Int) (fam keep : α → Bool) (xs : List α)
    (keeps : ∀ x, x ∈ xs → fam x = true → keep x = true) (q : QuestionKind) :
    PreservedIn q score fam xs (xs.filter keep) :=
  sound_in_family q .strict .literalFilter (strict_filter_admitted q) α score fam xs _
    (filter_is_strict score fam keep xs keeps) ⟨keep, rfl⟩

/-- Reading (exact criterion, order and multiplicity): the kept family members are the family
    members, in the same order and number, if and only if the filter keeps every family member. -/
theorem family_ordered_criterion (fam keep : α → Bool) (xs : List α) :
    (xs.filter keep).filter fam = xs.filter fam ↔
      ∀ x, x ∈ xs → fam x = true → keep x = true := by
  rw [family_filter_comm, List.filter_eq_self]
  constructor
  · intro h x hx hf
    exact h x (List.mem_filter.mpr ⟨hx, hf⟩)
  · intro h x hx
    have := List.mem_filter.mp hx
    exact h x this.1 this.2

/-- Reading (exact criterion, count): the number of kept family members is the number of family
    members if and only if the filter keeps every family member. No further premise is needed,
    because the family test does not change when candidates are dropped. -/
theorem family_count_criterion (fam keep : α → Bool) (xs : List α) :
    ((xs.filter keep).filter fam).length = (xs.filter fam).length ↔
      ∀ x, x ∈ xs → fam x = true → keep x = true := by
  constructor
  · intro h
    rw [family_filter_comm] at h
    have e : (xs.filter fam).filter keep = xs.filter fam := (List.filter_sublist).eq_of_length h
    rw [← family_filter_comm] at e
    exact (family_ordered_criterion fam keep xs).mp e
  · intro h
    rw [(family_ordered_criterion fam keep xs).mpr h]

end Restriction

/-! ## The family of common optima -/

section Common
variable {α M : Type}

/-- `a` is optimal among `xs` in every selected model. The optimum of each model is taken over the
    original list, so the test does not change when candidates are dropped. -/
def isCommon (scores : M → α → Int) (selected : List M) (xs : List α) (a : α) : Bool :=
  selected.all (fun m => isMin (scores m) xs a)

/-- The common optima of `xs`, in the order and number in which they occur. -/
def commons (scores : M → α → Int) (selected : List M) (xs : List α) : List α :=
  xs.filter (isCommon scores selected xs)

/-- Reading: `isCommon` is true exactly when the candidate scores no more than every member in
    every selected model. -/
theorem isCommon_iff (scores : M → α → Int) (selected : List M) (xs : List α) (a : α) :
    isCommon scores selected xs a = true ↔
      ∀ m, m ∈ selected → ∀ x, x ∈ xs → scores m a ≤ scores m x := by
  simp only [isCommon, List.all_eq_true, isMin_iff]

/-- Reading (how a rule restriction is declared): a filter that drops no common optimum is a strict
    certificate over the family of common optima. -/
theorem restriction_is_strict (scores : M → α → Int) (selected : List M) (keep : α → Bool)
    (xs : List α)
    (keeps : ∀ x, x ∈ xs → isCommon scores selected xs x = true → keep x = true) :
    CertIn .strict (fun _ => 0) (isCommon scores selected xs) xs (xs.filter keep) :=
  filter_is_strict _ _ keep xs keeps

/-- Reading: with each model's optimum evaluated on the original list, keeping every common
    optimum preserves the ordered list of common optima, their count, the first of them,
    whether one exists, and the set of them. Any retained common optimum serves one optimum.
    The score in this statement is the constant zero, so its bound answers concern that
    constant only. -/
theorem restriction_serves_every_question (scores : M → α → Int) (selected : List M)
    (keep : α → Bool) (xs : List α)
    (keeps : ∀ x, x ∈ xs → isCommon scores selected xs x = true → keep x = true)
    (q : QuestionKind) :
    PreservedIn q (fun _ => 0) (isCommon scores selected xs) xs (xs.filter keep) :=
  filter_serves_every_question _ _ keep xs keeps q

/-- Reading (exact criterion): the kept common optima are the common optima, in the same order and
    number, if and only if the filter keeps every common optimum. -/
theorem common_ordered_criterion (scores : M → α → Int) (selected : List M) (keep : α → Bool)
    (xs : List α) :
    (xs.filter keep).filter (isCommon scores selected xs) = commons scores selected xs ↔
      ∀ x, x ∈ xs → isCommon scores selected xs x = true → keep x = true :=
  family_ordered_criterion _ keep xs

/-- Reading (exact criterion): the number of kept common optima is the number of common optima if
    and only if the filter keeps every common optimum. -/
theorem common_count_criterion (scores : M → α → Int) (selected : List M) (keep : α → Bool)
    (xs : List α) :
    ((xs.filter keep).filter (isCommon scores selected xs)).length =
        (commons scores selected xs).length ↔
      ∀ x, x ∈ xs → isCommon scores selected xs x = true → keep x = true :=
  family_count_criterion _ keep xs

end Common

/-! ## What a rule restriction is not -/

/-- Two models over two candidates: each candidate is the optimum of one model. -/
def opposed (m a : Bool) : Int := if a = m then 0 else 1

/-- Reading: a rule restriction is not an exact replay: a filter that drops no common optimum can
    return a list that is not the original list. -/
theorem restriction_is_not_exact_replay :
    (∀ x, x ∈ [false, true] → isCommon opposed [false, true] [false, true] x = true →
        (fun _ : Bool => false) x = true) ∧
      ¬ CertIn .exactReplay (fun _ => 0) (isCommon opposed [false, true] [false, true])
        [false, true] ([false, true].filter (fun _ => false)) := by
  refine ⟨by decide, ?_⟩
  intro h
  exact absurd (show ([false, true].filter (fun _ : Bool => false)) = [false, true] from h)
    (by decide)

/-- Reading: a rule restriction is not strict model by model: the same filter drops the optimum of
    a selected model with no retained candidate that is better in that model. -/
theorem restriction_is_not_strict_in_each_model :
    CertIn .strict (fun _ => 0) (isCommon opposed [false, true] [false, true])
        [false, true] ([false, true].filter (fun _ => false)) ∧
      ¬ Cert .strict (opposed false) [false, true] ([false, true].filter (fun _ => false)) := by
  refine ⟨filter_is_strict _ _ _ _ (by decide), ?_⟩
  intro h
  obtain ⟨y, hy, _⟩ := h.2 false (by simp) (by simp)
  exact absurd hy (by simp)

/-- Three candidates: the first is the optimum of one model, the second of the other, the third of
    neither. -/
def split (m : Bool) (a : Nat) : Int :=
  if (a = 0 ∧ m = false) ∨ (a = 1 ∧ m = true) then 0 else 1

/-- Reading: the optimum of each model must be taken over the original list. A filter can keep
    every common optimum (here there is none) and leave a candidate that is optimal in every model
    among the kept candidates only. -/
theorem own_optima_of_the_kept_list_are_not_enough :
    (∀ x, x ∈ [0, 1, 2] → isCommon split [false, true] [0, 1, 2] x = true →
        (fun a : Nat => decide (a = 2)) x = true) ∧
      commons split [false, true] ([0, 1, 2].filter (fun a : Nat => decide (a = 2))) ≠
        commons split [false, true] [0, 1, 2] := by
  refine ⟨by decide, by decide⟩

/-! ## The family of candidates within budget in every world -/

section Budget
variable {α W : Type}

/-- The candidate's regret is within the budget of every listed world. A zero budget selects
    optimal completions when regret is measured from the least eligible cost in each world. -/
def withinBudget (regret : W → α → Int) (budget : W → Int) (worlds : List W) (a : α) : Bool :=
  worlds.all (fun w => decide (regret w a ≤ budget w))

/-- Reading: `withinBudget` is true exactly when the regret is at most the budget in every listed
    world. -/
theorem withinBudget_iff (regret : W → α → Int) (budget : W → Int) (worlds : List W) (a : α) :
    withinBudget regret budget worlds a = true ↔ ∀ w, w ∈ worlds → regret w a ≤ budget w := by
  simp only [withinBudget, List.all_eq_true, decide_eq_true_eq]

/-- Reading (the per-world question): for any integer objective and any question kind, a literal
    filter that keeps every candidate within budget in all listed worlds preserves the answer on
    that family. For robust prefixes the gate minimizes `score(p) = -Int(credit(p))`, the negated
    checked credit of prefix `p`. If each world's regret is measured from that world's least
    eligible cost and every budget is a checked zero, existence is presence of a checked prefix
    with an optimal completion in each world. The prefix can be empty, and the completions may
    differ by world. -/
theorem budget_restriction_serves_every_question (score : α → Int) (regret : W → α → Int)
    (budget : W → Int) (worlds : List W) (keep : α → Bool) (xs : List α)
    (keeps : ∀ x, x ∈ xs → withinBudget regret budget worlds x = true → keep x = true)
    (q : QuestionKind) :
    PreservedIn q score (withinBudget regret budget worlds) xs (xs.filter keep) :=
  filter_serves_every_question score _ keep xs keeps q

/-- Reading: comparing only the smaller regret with a shared budget is not the per-world test: a
    candidate with regrets 0 and 3 passes that comparison for budget 2 and exceeds the budget in
    one of the two worlds. -/
theorem shared_budget_is_not_the_per_world_test :
    ∃ (regret : Bool → Unit → Int),
      min (regret false ()) (regret true ()) ≤ 2 ∧
        withinBudget regret (fun _ => 2) [false, true] () = false :=
  ⟨fun w _ => if w then 3 else 0, by decide, by decide⟩

end Budget

#print axioms family_filter_comm
#print axioms cert_of_certIn
#print axioms shape_of_family
#print axioms filter_all
#print axioms certIn_of_cert
#print axioms sound_in_family
#print axioms admits_iff_sound_in_family
#print axioms strict_filter_admitted
#print axioms filter_is_strict
#print axioms filter_serves_every_question
#print axioms family_ordered_criterion
#print axioms family_count_criterion
#print axioms isCommon_iff
#print axioms restriction_is_strict
#print axioms restriction_serves_every_question
#print axioms common_ordered_criterion
#print axioms common_count_criterion
#print axioms restriction_is_not_exact_replay
#print axioms restriction_is_not_strict_in_each_model
#print axioms own_optima_of_the_kept_list_are_not_enough
#print axioms withinBudget_iff
#print axioms budget_restriction_serves_every_question
#print axioms shared_budget_is_not_the_per_world_test

end MetaKernel.Family
