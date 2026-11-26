/-
Question-kind-indexed pruning soundness.

A pruning move answers a question on a retained list `ys` instead of the original list `xs`. Whether
that is sound depends on the kind of question, the kind of certificate, and whether the retained
list is a literal filter of the original. `admits` is the decision table; `admits_iff_sound` proves
that it admits exactly the sound combinations, with a concrete counterexample behind each refusal.

The kinds are the shared vocabulary of the admission gate. Scores are mathematical integers.
-/
import MetaKernel.Prune

namespace MetaKernel
open Preservation

/-- The seven question kinds of the shared vocabulary. -/
inductive QuestionKind where
  | oneOptimum | allTies | orderedMinimizers | count | witnessIdentity | existence | bound
  deriving DecidableEq, Repr

/-- The four certificate kinds of the shared vocabulary. -/
inductive CertificateKind where
  | weak | strict | exactReplay | fullEnumeration
  deriving DecidableEq, Repr

/-- What is known about how the retained list was made from the original list. -/
inductive Shape where
  /-- Only membership is known: the retained list may be reordered or change multiplicities. -/
  | setLevel
  /-- The retained list is the original list filtered by a test on candidates. -/
  | literalFilter
  deriving DecidableEq, Repr

section Definitions
variable {α : Type}

/-- `a` scores no more than every member of `xs` (a decidable test). -/
def isMin (score : α → Int) (xs : List α) (a : α) : Bool :=
  xs.all (fun x => decide (score a ≤ score x))

/-- The minimizing occurrences of `xs`, in the order and number in which they occur. -/
def minimizers (score : α → Int) (xs : List α) : List α :=
  xs.filter (isMin score xs)

/-- What each certificate kind asserts about the original list `xs` and the retained list `ys`. -/
def Cert (c : CertificateKind) (score : α → Int) (xs ys : List α) : Prop :=
  match c with
  | .weak => (∀ x, x ∈ ys → x ∈ xs) ∧
      WeakCertificate score (fun x => x ∈ xs) (fun x => x ∈ ys)
  | .strict => (∀ x, x ∈ ys → x ∈ xs) ∧
      StrictCertificate score (fun x => x ∈ xs) (fun x => x ∈ ys)
  | .exactReplay => ys = xs
  | .fullEnumeration => ∀ x, x ∈ ys ↔ x ∈ xs

/-- What each shape asserts. -/
def ShapeOK (s : Shape) (xs ys : List α) : Prop :=
  match s with
  | .setLevel => True
  | .literalFilter => ∃ keep : α → Bool, ys = xs.filter keep

/-- What it means for the retained list `ys` to answer a question of kind `q` about `xs`. -/
def Preserved (q : QuestionKind) (score : α → Int) (xs ys : List α) : Prop :=
  match q with
  | .oneOptimum =>
      (∀ a, Optimal score (fun x => x ∈ ys) a → Optimal score (fun x => x ∈ xs) a) ∧
      (xs ≠ [] → ys ≠ [])
  | .allTies => ∀ a, Optimal score (fun x => x ∈ ys) a ↔ Optimal score (fun x => x ∈ xs) a
  | .orderedMinimizers => minimizers score ys = minimizers score xs
  | .count => (minimizers score ys).length = (minimizers score xs).length
  | .witnessIdentity => (minimizers score ys).head? = (minimizers score xs).head?
  | .existence => (ys ≠ [] ↔ xs ≠ [])
  | .bound =>
      (∀ b : Int, (∀ y, y ∈ ys → b ≤ score y) → ∀ x, x ∈ xs → b ≤ score x) ∧
      (∀ b : Int, (∃ y, y ∈ ys ∧ score y ≤ b) → ∃ x, x ∈ xs ∧ score x ≤ b)

end Definitions

/-- A combination is sound when, for every candidate type, score, original list and retained list,
    the certificate and the shape together imply that the question's answer is preserved. -/
def Sound (q : QuestionKind) (c : CertificateKind) (s : Shape) : Prop :=
  ∀ (α : Type) (score : α → Int) (xs ys : List α),
    Cert c score xs ys → ShapeOK s xs ys → Preserved q score xs ys

/-- The decision table of the admission gate. -/
def admits : QuestionKind → CertificateKind → Shape → Bool
  | .oneOptimum, _, _ => true
  | .existence, _, _ => true
  | .bound, _, _ => true
  | .allTies, .weak, _ => false
  | .allTies, _, _ => true
  | _, .exactReplay, _ => true
  | _, .weak, _ => false
  | _, _, .literalFilter => true
  | _, _, .setLevel => false

section Lemmas
variable {α : Type} {score : α → Int} {xs ys : List α}

/-- Reading: `isMin` is true exactly when `a` scores no more than every member. -/
theorem isMin_iff (score : α → Int) (xs : List α) (a : α) :
    isMin score xs a = true ↔ ∀ x, x ∈ xs → score a ≤ score x := by
  simp [isMin]

/-- Reading: the members of `minimizers` are exactly the optima of the list. -/
theorem mem_minimizers (score : α → Int) (xs : List α) (a : α) :
    a ∈ minimizers score xs ↔ Optimal score (fun x => x ∈ xs) a := by
  unfold minimizers Optimal
  rw [List.mem_filter, isMin_iff]

/-- Reading: a list with no minimizing occurrence is empty. -/
theorem eq_nil_of_minimizers_eq_nil (score : α → Int) (xs : List α)
    (h : minimizers score xs = []) : xs = [] := by
  cases xs with
  | nil => rfl
  | cons x rest =>
    obtain ⟨a, ha⟩ := nonempty_list_has_optimum score (x :: rest) (by simp)
    have hmem := (mem_minimizers score (x :: rest) a).mpr ha
    rw [h] at hmem
    exact absurd hmem (by simp)

/-- Reading: a strict certificate is a weak certificate. -/
theorem weak_of_strict (h : Cert .strict score xs ys) : Cert .weak score xs ys :=
  ⟨h.1, fun x hx hd => let ⟨y, hy, hlt⟩ := h.2 x hx hd; ⟨y, hy, Int.le_of_lt hlt⟩⟩

/-- Reading: a full enumeration is a strict certificate because every original member value
    is kept, regardless of the order or number of its occurrences. -/
theorem strict_of_full (h : Cert .fullEnumeration score xs ys) : Cert .strict score xs ys :=
  ⟨fun x hx => (h x).mp hx, fun x hx hd => absurd ((h x).mpr hx) hd⟩

/-- Reading: an exact replay is a full enumeration. -/
theorem full_of_replay (h : Cert .exactReplay score xs ys) :
    Cert .fullEnumeration score xs ys := by
  have e : ys = xs := h
  intro x
  rw [e]

/-- Reading: every certificate kind implies the weak certificate. -/
theorem weak_of_any (c : CertificateKind) (h : Cert c score xs ys) : Cert .weak score xs ys := by
  cases c with
  | weak => exact h
  | strict => exact weak_of_strict h
  | fullEnumeration => exact weak_of_strict (strict_of_full h)
  | exactReplay => exact weak_of_strict (strict_of_full (full_of_replay h))

/-- Reading: under a weak certificate, every retained optimum is an original optimum, and the
    retained list is nonempty whenever the original list is. -/
theorem weak_oneOptimum (h : Cert .weak score xs ys) : Preserved .oneOptimum score xs ys := by
  obtain ⟨hsub, hw⟩ := h
  refine ⟨fun a ha => retained_optimum_is_valid hsub hw ha, ?_⟩
  intro hne hys
  cases xs with
  | nil => exact hne rfl
  | cons x rest =>
    subst hys
    obtain ⟨y, hy, _⟩ := hw x (by simp) (by simp)
    exact absurd hy (by simp)

/-- Reading: under a weak certificate, the retained list is nonempty exactly when the original is. -/
theorem weak_existence (h : Cert .weak score xs ys) : Preserved .existence score xs ys := by
  refine ⟨?_, (weak_oneOptimum h).2⟩
  intro hys hxs
  cases ys with
  | nil => exact hys rfl
  | cons y rest =>
    have hy := h.1 y (by simp)
    rw [hxs] at hy
    exact absurd hy (by simp)

/-- Reading: under a weak certificate, every lower bound on the retained scores is a lower bound on
    the original scores, and whenever a retained candidate scores at most some value, an original
    candidate scores at most that value. -/
theorem weak_bound (h : Cert .weak score xs ys) : Preserved .bound score xs ys := by
  obtain ⟨hsub, hw⟩ := h
  refine ⟨?_, ?_⟩
  · intro b hb x hx
    classical
    by_cases hin : x ∈ ys
    · exact hb x hin
    · obtain ⟨y, hy, hle⟩ := hw x hx hin
      exact Int.le_trans (hb y hy) hle
  · rintro b ⟨y, hy, hle⟩
    exact ⟨y, hsub y hy, hle⟩

/-- Reading: under a strict certificate, the retained and original lists have the same optima. -/
theorem strict_allTies (h : Cert .strict score xs ys) : Preserved .allTies score xs ys :=
  fun a => strict_preserves_all_ties h.1 h.2 a

/-- Reading: once some minimizing occurrence is kept, being a minimizer of the filtered list and
    being a minimizer of the original list are the same test on the filtered list. -/
theorem isMin_filter_of_kept (score : α → Int) (keep : α → Bool) (xs : List α) {a : α}
    (ha : a ∈ xs) (hmin : isMin score xs a = true) (hk : keep a = true)
    (x : α) (_hx : x ∈ xs.filter keep) :
    isMin score (xs.filter keep) x = isMin score xs x := by
  rw [Bool.eq_iff_iff, isMin_iff, isMin_iff]
  constructor
  · intro h z hz
    have hxa : score x ≤ score a := h a (List.mem_filter.mpr ⟨ha, hk⟩)
    exact Int.le_trans hxa ((isMin_iff score xs a).mp hmin z hz)
  · intro h z hz
    exact h z (List.mem_filter.mp hz).1

/-- Reading: if a filter keeps some minimizing occurrence, the minimizers of the filtered list are
    the kept minimizers of the original list, in order. -/
theorem minimizers_filter (score : α → Int) (keep : α → Bool) (xs : List α)
    (h : ∃ a, a ∈ xs ∧ isMin score xs a = true ∧ keep a = true) :
    minimizers score (xs.filter keep) = (minimizers score xs).filter keep := by
  obtain ⟨a, ha, hmin, hk⟩ := h
  unfold minimizers
  rw [List.filter_congr (isMin_filter_of_kept score keep xs ha hmin hk)]
  rw [List.filter_filter, List.filter_filter]
  apply List.filter_congr
  intro x _
  exact Bool.and_comm _ _

/-- Reading (exact criterion, order and multiplicity): a literal filter leaves the ordered list of
    minimizing occurrences unchanged if and only if it keeps every minimizing occurrence. -/
theorem ordered_exact_criterion (score : α → Int) (keep : α → Bool) (xs : List α) :
    minimizers score (xs.filter keep) = minimizers score xs ↔
      ∀ x, x ∈ xs → isMin score xs x = true → keep x = true := by
  constructor
  · intro h x hx hmin
    have hmem : x ∈ minimizers score xs := List.mem_filter.mpr ⟨hx, hmin⟩
    rw [← h] at hmem
    exact (List.mem_filter.mp (List.mem_filter.mp hmem).1).2
  · intro h
    cases hxs : xs with
    | nil => rfl
    | cons x rest =>
      rw [← hxs]
      obtain ⟨a, ha⟩ := nonempty_list_has_optimum score xs (by rw [hxs]; simp)
      have hmin : isMin score xs a = true := (isMin_iff score xs a).mpr ha.2
      rw [minimizers_filter score keep xs ⟨a, ha.1, hmin, h a ha.1 hmin⟩]
      apply List.filter_eq_self.mpr
      intro y hy
      have := List.mem_filter.mp hy
      exact h y this.1 this.2

/-- Reading (exact criterion, count): if a literal filter keeps some minimizing occurrence, it
    leaves the number of minimizing occurrences unchanged if and only if it keeps all of them. -/
theorem count_exact_criterion (score : α → Int) (keep : α → Bool) (xs : List α)
    (hkept : ∃ a, a ∈ xs ∧ isMin score xs a = true ∧ keep a = true) :
    (minimizers score (xs.filter keep)).length = (minimizers score xs).length ↔
      ∀ x, x ∈ xs → isMin score xs x = true → keep x = true := by
  constructor
  · intro h
    rw [minimizers_filter score keep xs hkept] at h
    have e : (minimizers score xs).filter keep = minimizers score xs :=
      (List.filter_sublist).eq_of_length h
    intro x hx hmin
    have hmem : x ∈ minimizers score xs := List.mem_filter.mpr ⟨hx, hmin⟩
    rw [← e] at hmem
    exact (List.mem_filter.mp hmem).2
  · intro h
    rw [(ordered_exact_criterion score keep xs).mpr h]

/-- Reading: the premise of `count_exact_criterion` is needed: a filter can drop the only minimizing
    occurrence and still leave the number of minimizing occurrences unchanged. -/
theorem count_criterion_needs_kept_optimum :
    ∃ (score : Bool → Int) (keep : Bool → Bool) (xs : List Bool),
      (minimizers score (xs.filter keep)).length = (minimizers score xs).length ∧
      ¬ ∀ x, x ∈ xs → isMin score xs x = true → keep x = true := by
  refine ⟨fun b => if b then 1 else 0, id, [false, true], by decide, ?_⟩
  intro h
  exact absurd (h false (by decide) (by decide)) (by decide)

/-- Reading (exact criterion, witness identity): a literal filter preserves the optional value
    returned by `head?` on the minimizers exactly when the filter keeps that value whenever it
    exists. Distinguishing physical occurrences of equal values requires occurrence IDs. -/
theorem identity_exact_criterion (score : α → Int) (keep : α → Bool) (xs : List α) :
    (minimizers score (xs.filter keep)).head? = (minimizers score xs).head? ↔
      ∀ a, (minimizers score xs).head? = some a → keep a = true := by
  cases hm : minimizers score xs with
  | nil =>
    have hxs := eq_nil_of_minimizers_eq_nil score xs hm
    subst hxs
    simp [minimizers]
  | cons a rest =>
    have hamem : a ∈ minimizers score xs := by rw [hm]; simp
    have ha := List.mem_filter.mp hamem
    cases hk : keep a with
    | true =>
      rw [minimizers_filter score keep xs ⟨a, ha.1, ha.2, hk⟩, hm]
      simp [hk]
    | false =>
      constructor
      · intro h
        have hhead : (minimizers score (xs.filter keep)).head? = some a := by rw [h]; rfl
        have hmem : a ∈ minimizers score (xs.filter keep) := List.mem_of_mem_head? hhead
        have := (List.mem_filter.mp (List.mem_filter.mp hmem).1).2
        rw [hk] at this
        exact absurd this (by decide)
      · intro h
        have := h a rfl
        rw [hk] at this
        exact absurd this (by decide)

/-- Reading: for a literal filter, the strict certificate holds if and only if the filter keeps
    every minimizing occurrence. -/
theorem strict_filter_iff (score : α → Int) (keep : α → Bool) (xs : List α) :
    StrictCertificate score (fun x => x ∈ xs) (fun x => x ∈ xs.filter keep) ↔
      ∀ x, x ∈ xs → isMin score xs x = true → keep x = true := by
  constructor
  · intro hs x hx hmin
    cases hk : keep x with
    | true => rfl
    | false =>
      have hdrop : ¬ x ∈ xs.filter keep := by
        intro hmem
        have := (List.mem_filter.mp hmem).2
        rw [hk] at this
        exact absurd this (by decide)
      obtain ⟨y, hy, hlt⟩ := hs x hx hdrop
      have hle := (isMin_iff score xs x).mp hmin y (List.mem_filter.mp hy).1
      exact absurd hlt (Int.not_lt.mpr hle)
  · intro h x hx hdrop
    obtain ⟨a, ha⟩ := nonempty_list_has_optimum score xs (List.ne_nil_of_mem hx)
    have hmin : isMin score xs a = true := (isMin_iff score xs a).mpr ha.2
    have hka := h a ha.1 hmin
    refine ⟨a, List.mem_filter.mpr ⟨ha.1, hka⟩, ?_⟩
    have hle : score a ≤ score x := ha.2 x hx
    rcases Int.lt_or_eq_of_le hle with hlt | heq
    · exact hlt
    · have hxmin : isMin score xs x = true := by
        rw [isMin_iff]
        intro z hz
        rw [← heq]
        exact ha.2 z hz
      exact absurd (List.mem_filter.mpr ⟨hx, h x hx hxmin⟩) hdrop

/-- Reading: under a strict certificate and a literal filter, the ordered list of minimizing
    occurrences is unchanged. -/
theorem strict_filter_ordered (h : Cert .strict score xs ys)
    (hs : ShapeOK .literalFilter xs ys) : minimizers score ys = minimizers score xs := by
  obtain ⟨keep, rfl⟩ := hs
  exact (ordered_exact_criterion score keep xs).mpr ((strict_filter_iff score keep xs).mp h.2)

/-- Reading: for every certificate kind and shape that the table admits for the ordered-minimizers
    question, the ordered list of minimizing occurrences is unchanged. -/
theorem ordered_of_admits (c : CertificateKind) (s : Shape)
    (h : admits .orderedMinimizers c s = true) (hc : Cert c score xs ys)
    (hs : ShapeOK s xs ys) : minimizers score ys = minimizers score xs := by
  cases c <;> cases s
  case weak.setLevel => exact absurd h (by decide)
  case weak.literalFilter => exact absurd h (by decide)
  case strict.setLevel => exact absurd h (by decide)
  case strict.literalFilter => exact strict_filter_ordered hc hs
  case exactReplay.setLevel => have e : ys = xs := hc; rw [e]
  case exactReplay.literalFilter => have e : ys = xs := hc; rw [e]
  case fullEnumeration.setLevel => exact absurd h (by decide)
  case fullEnumeration.literalFilter => exact strict_filter_ordered (strict_of_full hc) hs

end Lemmas

/-! ## Counterexamples behind each refusal (all on `Bool` with equal scores) -/

/-- Reading: keeping `[true]` out of `[false, true]` at equal scores is a weak certificate. -/
theorem e1_weak : Cert .weak tiedScore [false, true] [true] :=
  ⟨by intro x; cases x <;> simp, fun _ _ _ => ⟨true, by simp, Int.le_refl _⟩⟩

/-- Reading: that retained list has either shape; it is the original filtered by the identity test. -/
theorem e1_shape (s : Shape) : ShapeOK s [false, true] [true] := by
  cases s
  · trivial
  · exact ⟨id, rfl⟩

/-- Reading: reordering `[false, true]` to `[true, false]` is a full enumeration. -/
theorem e2_full : Cert .fullEnumeration tiedScore [false, true] [true, false] := by
  intro x; cases x <;> simp

/-- Reading: listing `true` twice instead of once is a full enumeration. -/
theorem e3_full : Cert .fullEnumeration tiedScore [true] [true, true] := by
  intro x; cases x <;> simp

/-- Reading: in that example the retained list does not have the original optima: `false` is lost. -/
theorem e1_not_allTies : ¬ Preserved .allTies tiedScore [false, true] [true] := by
  intro h
  have hopt : Optimal tiedScore (fun x => x ∈ [false, true]) false :=
    ⟨by simp, fun _ _ => Int.le_refl _⟩
  have := ((h false).mpr hopt).1
  exact absurd this (by simp)

/-- Reading: in that example the ordered list of minimizing occurrences changes. -/
theorem e1_not_ordered : ¬ Preserved .orderedMinimizers tiedScore [false, true] [true] := by
  intro h
  exact absurd (show minimizers tiedScore [true] = minimizers tiedScore [false, true] from h)
    (by decide)

/-- Reading: in that example the number of minimizing occurrences changes from 2 to 1. -/
theorem e1_not_count : ¬ Preserved .count tiedScore [false, true] [true] := by
  intro h
  exact absurd (show (minimizers tiedScore [true]).length =
    (minimizers tiedScore [false, true]).length from h) (by decide)

/-- Reading: in that example the first minimizing value changes from `false` to `true`. -/
theorem e1_not_identity : ¬ Preserved .witnessIdentity tiedScore [false, true] [true] := by
  intro h
  exact absurd (show (minimizers tiedScore [true]).head? =
    (minimizers tiedScore [false, true]).head? from h) (by decide)

/-- Reading: after the reordering the ordered list of minimizing occurrences changes. -/
theorem e2_not_ordered : ¬ Preserved .orderedMinimizers tiedScore [false, true] [true, false] := by
  intro h
  exact absurd (show minimizers tiedScore [true, false] = minimizers tiedScore [false, true] from h)
    (by decide)

/-- Reading: after the reordering the first minimizing value changes. -/
theorem e2_not_identity : ¬ Preserved .witnessIdentity tiedScore [false, true] [true, false] := by
  intro h
  exact absurd (show (minimizers tiedScore [true, false]).head? =
    (minimizers tiedScore [false, true]).head? from h) (by decide)

/-- Reading: after the duplication the number of minimizing occurrences changes from 1 to 2. -/
theorem e3_not_count : ¬ Preserved .count tiedScore [true] [true, true] := by
  intro h
  exact absurd (show (minimizers tiedScore [true, true]).length =
    (minimizers tiedScore [true]).length from h) (by decide)

/-! ## The table is exact -/

/-- Reading: every combination that the table admits is sound. -/
theorem sound_of_admits (q : QuestionKind) (c : CertificateKind) (s : Shape)
    (h : admits q c s = true) : Sound q c s := by
  intro α score xs ys hc hs
  cases q
  case oneOptimum => exact weak_oneOptimum (weak_of_any c hc)
  case existence => exact weak_existence (weak_of_any c hc)
  case bound => exact weak_bound (weak_of_any c hc)
  case allTies =>
    cases c
    case weak => exact absurd h (by cases s <;> decide)
    case strict => exact strict_allTies hc
    case exactReplay => exact strict_allTies (strict_of_full (full_of_replay hc))
    case fullEnumeration => exact strict_allTies (strict_of_full hc)
  case orderedMinimizers => exact ordered_of_admits c s h hc hs
  case count =>
    have h' : admits .orderedMinimizers c s = true := by
      cases c <;> cases s <;> first | rfl | exact absurd h (by decide)
    exact congrArg List.length (ordered_of_admits c s h' hc hs)
  case witnessIdentity =>
    have h' : admits .orderedMinimizers c s = true := by
      cases c <;> cases s <;> first | rfl | exact absurd h (by decide)
    exact congrArg List.head? (ordered_of_admits c s h' hc hs)

/-- Reading: every combination that the table refuses is unsound: some candidate type, score,
    original list and retained list satisfy the certificate and the shape and change the answer. -/
theorem not_sound_of_refuses (q : QuestionKind) (c : CertificateKind) (s : Shape)
    (h : admits q c s = false) : ¬ Sound q c s := by
  intro hs
  cases q <;> cases c <;> cases s <;> first
    | exact absurd h (by decide)
    | exact e1_not_allTies (hs Bool tiedScore _ _ e1_weak (e1_shape _))
    | exact e1_not_ordered (hs Bool tiedScore _ _ e1_weak (e1_shape _))
    | exact e1_not_count (hs Bool tiedScore _ _ e1_weak (e1_shape _))
    | exact e1_not_identity (hs Bool tiedScore _ _ e1_weak (e1_shape _))
    | exact e2_not_ordered (hs Bool tiedScore _ _ (strict_of_full e2_full) trivial)
    | exact e2_not_ordered (hs Bool tiedScore _ _ e2_full trivial)
    | exact e2_not_identity (hs Bool tiedScore _ _ (strict_of_full e2_full) trivial)
    | exact e2_not_identity (hs Bool tiedScore _ _ e2_full trivial)
    | exact e3_not_count (hs Bool tiedScore _ _ (strict_of_full e3_full) trivial)
    | exact e3_not_count (hs Bool tiedScore _ _ e3_full trivial)

/-- Reading: the table admits a combination of question kind, certificate kind and shape if and
    only if that combination is sound. -/
theorem admits_iff_sound (q : QuestionKind) (c : CertificateKind) (s : Shape) :
    admits q c s = true ↔ Sound q c s := by
  constructor
  · exact sound_of_admits q c s
  · intro hs
    cases h : admits q c s with
    | true => rfl
    | false => exact absurd hs (not_sound_of_refuses q c s h)

#print axioms isMin_iff
#print axioms mem_minimizers
#print axioms eq_nil_of_minimizers_eq_nil
#print axioms weak_of_strict
#print axioms strict_of_full
#print axioms full_of_replay
#print axioms weak_of_any
#print axioms weak_oneOptimum
#print axioms weak_existence
#print axioms weak_bound
#print axioms strict_allTies
#print axioms isMin_filter_of_kept
#print axioms minimizers_filter
#print axioms ordered_exact_criterion
#print axioms count_exact_criterion
#print axioms count_criterion_needs_kept_optimum
#print axioms identity_exact_criterion
#print axioms strict_filter_iff
#print axioms strict_filter_ordered
#print axioms ordered_of_admits
#print axioms e1_weak
#print axioms e1_shape
#print axioms e2_full
#print axioms e3_full
#print axioms e1_not_allTies
#print axioms e1_not_ordered
#print axioms e1_not_count
#print axioms e1_not_identity
#print axioms e2_not_ordered
#print axioms e2_not_identity
#print axioms e3_not_count
#print axioms sound_of_admits
#print axioms not_sound_of_refuses
#print axioms admits_iff_sound

end MetaKernel
