/-
Exact transport: when a change of representation reproduces the scored candidate list.

A one-way or two-way transport carries witnesses and promises nothing about order, number or
score. An exact transport is stronger: decoding the target list gives the source list itself, and
every score is kept. Then every question kind is served, which is the meaning of the exact-replay
certificate carried along a decoder and a recomputed score. If only the order is lost (the decoded
list is a rearrangement of the source list), count, all ties, one optimum, existence and bound are
still served, and ordered minimizers and witness identity are not.

The last part models a chart over (geometry cell, machine state) and shows that a closed class
table, which is what a state-merge certificate replays, gives an exact transport with the identity
decoder: the ordered word list does not depend on the state component, and every word keeps its
score.
-/
import MetaKernel.QuestionKinds

namespace MetaKernel.ExactTransport
open MetaKernel Preservation

section General
variable {α β : Type}

/-- What it means for the target list `ys`, scored by `score'`, to answer a question of kind `q`
    about the source list `xs`, scored by `score`, through the decoder `d`. -/
def PreservedAlong (q : QuestionKind) (score : α → Int) (score' : β → Int) (d : β → α)
    (xs : List α) (ys : List β) : Prop :=
  match q with
  | .oneOptimum =>
      (∀ b, Optimal score' (fun y => y ∈ ys) b → Optimal score (fun x => x ∈ xs) (d b)) ∧
      (xs ≠ [] → ys ≠ [])
  | .allTies => ∀ a, Optimal score (fun x => x ∈ xs) a ↔
      ∃ b, Optimal score' (fun y => y ∈ ys) b ∧ d b = a
  | .orderedMinimizers => (minimizers score' ys).map d = minimizers score xs
  | .count => (minimizers score' ys).length = (minimizers score xs).length
  | .witnessIdentity => (minimizers score' ys).head?.map d = (minimizers score xs).head?
  | .existence => (ys ≠ [] ↔ xs ≠ [])
  | .bound =>
      (∀ b : Int, (∀ y, y ∈ ys → b ≤ score' y) → ∀ x, x ∈ xs → b ≤ score x) ∧
      (∀ b : Int, (∃ y, y ∈ ys ∧ score' y ≤ b) → ∃ x, x ∈ xs ∧ score x ≤ b)

/-- A lower bound holds for every candidate and an upper bound is attained or bettered. -/
def NumericBound (score : α → Int) (xs : List α) (lower upper : Int) : Prop :=
  (∀ x, x ∈ xs → lower ≤ score x) ∧ (∃ x, x ∈ xs ∧ score x ≤ upper)

/-- Reading: an exact optimum certifies the interval [score a, score a], and its singleton
    preserves the bound question about the full list. -/
theorem exact_optimum_numeric_bound (score : α → Int) (xs : List α) (a : α)
    (ha : Optimal score (· ∈ xs) a) :
    NumericBound score xs (score a) (score a) ∧
      PreservedAlong .bound score score id xs [a] := by
  refine ⟨⟨ha.2, ⟨a, ha.1, Int.le_refl _⟩⟩, ?_, ?_⟩
  · intro lower h x hx
    exact Int.le_trans (h a List.mem_cons_self) (ha.2 x hx)
  · rintro upper ⟨y, hy, hle⟩
    have same : y = a := List.mem_singleton.mp hy
    subst y
    exact ⟨a, ha.1, hle⟩

-- Remark: the Exact branch of a zero-gap Bounded claim supplies the premise above
-- when its Exact judge checks optimality.

/-- Reading: if the full target answers a question along a decoder, pruning that preserves the
    same question on the target also preserves it along the decoder. -/
theorem preservedAlong_prune (q : QuestionKind) {score : α → Int} {score' : β → Int}
    {d : β → α} {xs : List α} {ys zs : List β}
    (full : PreservedAlong q score score' d xs ys) (pruned : Preserved q score' ys zs) :
    PreservedAlong q score score' d xs zs := by
  cases q
  case oneOptimum =>
    exact ⟨fun y hy => full.1 y (pruned.1 y hy), fun h => pruned.2 (full.2 h)⟩
  case allTies =>
    intro a
    exact (full a).trans
      ⟨fun ⟨y, hy, h⟩ => ⟨y, (pruned y).mpr hy, h⟩,
       fun ⟨y, hy, h⟩ => ⟨y, (pruned y).mp hy, h⟩⟩
  case orderedMinimizers =>
    exact (congrArg (List.map d) pruned).trans full
  case count =>
    exact pruned.trans full
  case witnessIdentity =>
    exact (congrArg (Option.map d) pruned).trans full
  case existence =>
    exact pruned.trans full
  case bound =>
    exact ⟨fun b lower => full.1 b (pruned.1 b lower),
      fun b upper => full.2 b (pruned.2 b upper)⟩

/-- An exact transport: decoding the target list gives the source list itself (same members, same
    order, same number of occurrences), and the decoder keeps every score. -/
def Exact (score : α → Int) (score' : β → Int) (d : β → α) (xs : List α) (ys : List β) : Prop :=
  ys.map d = xs ∧ ∀ y, y ∈ ys → score' y = score (d y)

/-- A transport that is exact up to order: the decoded target list is a rearrangement of the
    source list, and the decoder keeps every score. -/
def UpToOrder (score : α → Int) (score' : β → Int) (d : β → α) (xs : List α) (ys : List β) :
    Prop :=
  (ys.map d).Perm xs ∧ ∀ y, y ∈ ys → score' y = score (d y)

/-- Reading: when the decoder keeps every score, decoding the minimizing occurrences of the target
    list gives the minimizing occurrences of the decoded list, in order. -/
theorem minimizers_map (score : α → Int) (score' : β → Int) (d : β → α) (ys : List β)
    (keeps : ∀ y, y ∈ ys → score' y = score (d y)) :
    (minimizers score' ys).map d = minimizers score (ys.map d) := by
  unfold minimizers
  rw [List.filter_map]
  congr 1
  apply List.filter_congr
  intro y hy
  rw [Bool.eq_iff_iff]
  show isMin score' ys y = true ↔ isMin score (ys.map d) (d y) = true
  rw [isMin_iff, isMin_iff]
  constructor
  · intro h x hx
    obtain ⟨z, hz, rfl⟩ := List.mem_map.mp hx
    rw [← keeps y hy, ← keeps z hz]
    exact h z hz
  · intro h z hz
    rw [keeps y hy, keeps z hz]
    exact h (d z) (List.mem_map.mpr ⟨z, hz, rfl⟩)

/-- Reading: when the decoder keeps every score, the target list answers every kind of question
    about its own decoded list. -/
theorem preserved_along_map (score : α → Int) (score' : β → Int) (d : β → α) (ys : List β)
    (keeps : ∀ y, y ∈ ys → score' y = score (d y)) (q : QuestionKind) :
    PreservedAlong q score score' d (ys.map d) ys := by
  have hmin := minimizers_map score score' d ys keeps
  have opt : ∀ b, Optimal score' (fun y => y ∈ ys) b →
      Optimal score (fun x => x ∈ ys.map d) (d b) := by
    intro b hb
    apply (mem_minimizers score (ys.map d) (d b)).mp
    rw [← hmin]
    exact List.mem_map.mpr ⟨b, (mem_minimizers score' ys b).mpr hb, rfl⟩
  cases q
  case oneOptimum =>
    refine ⟨opt, ?_⟩
    intro hne hys
    rw [hys] at hne
    exact hne rfl
  case allTies =>
    intro a
    constructor
    · intro ha
      have hmem := (mem_minimizers score (ys.map d) a).mpr ha
      rw [← hmin] at hmem
      obtain ⟨b, hb, rfl⟩ := List.mem_map.mp hmem
      exact ⟨b, (mem_minimizers score' ys b).mp hb, rfl⟩
    · rintro ⟨b, hb, rfl⟩
      exact opt b hb
  case orderedMinimizers => exact hmin
  case count =>
    show (minimizers score' ys).length = (minimizers score (ys.map d)).length
    rw [← hmin, List.length_map]
  case witnessIdentity =>
    show (minimizers score' ys).head?.map d = (minimizers score (ys.map d)).head?
    rw [← hmin, List.head?_map]
  case existence =>
    show ys ≠ [] ↔ ys.map d ≠ []
    constructor
    · intro h hm
      exact h (List.map_eq_nil_iff.mp hm)
    · intro h hys
      rw [hys] at h
      exact h rfl
  case bound =>
    refine ⟨?_, ?_⟩
    · intro b hb x hx
      obtain ⟨y, hy, rfl⟩ := List.mem_map.mp hx
      rw [← keeps y hy]
      exact hb y hy
    · rintro b ⟨y, hy, hle⟩
      exact ⟨d y, List.mem_map.mpr ⟨y, hy, rfl⟩, by rw [← keeps y hy]; exact hle⟩

/-- Reading (the rule): under an exact transport the target list answers every kind of question
    about the source list: one optimum, all ties, ordered minimizers, count, witness identity,
    existence and bound. -/
theorem exact_transport_sound {score : α → Int} {score' : β → Int} {d : β → α}
    {xs : List α} {ys : List β} (h : Exact score score' d xs ys) (q : QuestionKind) :
    PreservedAlong q score score' d xs ys := by
  obtain ⟨hlist, keeps⟩ := h
  rw [← hlist]
  exact preserved_along_map score score' d ys keeps q

/-- Reading: two rearrangements of one list have the same minimizing-occurrence test. -/
theorem isMin_perm (score : α → Int) {l₁ l₂ : List α} (h : l₁.Perm l₂) (a : α) :
    isMin score l₁ a = isMin score l₂ a := by
  rw [Bool.eq_iff_iff, isMin_iff, isMin_iff]
  exact ⟨fun hmin x hx => hmin x (h.mem_iff.mpr hx), fun hmin x hx => hmin x (h.mem_iff.mp hx)⟩

/-- Reading: the minimizing occurrences of a rearranged list are a rearrangement of the minimizing
    occurrences of the original list. -/
theorem minimizers_perm (score : α → Int) {l₁ l₂ : List α} (h : l₁.Perm l₂) :
    (minimizers score l₁).Perm (minimizers score l₂) := by
  unfold minimizers
  rw [List.filter_congr (fun a _ => isMin_perm score h a)]
  exact h.filter _

/-- Reading: under a transport that is exact up to order, the target list answers the count, all
    ties, one optimum, existence and bound questions about the source list. -/
theorem perm_transport_sound {score : α → Int} {score' : β → Int} {d : β → α}
    {xs : List α} {ys : List β} (h : UpToOrder score score' d xs ys) (q : QuestionKind)
    (hq : q ≠ .orderedMinimizers ∧ q ≠ .witnessIdentity) :
    PreservedAlong q score score' d xs ys := by
  obtain ⟨hperm, keeps⟩ := h
  have base := preserved_along_map score score' d ys keeps
  have mem : ∀ a, a ∈ ys.map d ↔ a ∈ xs := fun a => hperm.mem_iff
  have optIff : ∀ a, Optimal score (fun x => x ∈ ys.map d) a ↔
      Optimal score (fun x => x ∈ xs) a := by
    intro a
    exact ⟨fun ⟨hm, hmin⟩ => ⟨(mem a).mp hm, fun x hx => hmin x ((mem x).mpr hx)⟩,
      fun ⟨hm, hmin⟩ => ⟨(mem a).mpr hm, fun x hx => hmin x ((mem x).mp hx)⟩⟩
  have nil : ys.map d ≠ [] ↔ xs ≠ [] := by
    constructor
    · intro h hxs
      rw [hxs] at hperm
      exact h (List.eq_nil_of_length_eq_zero (by simpa using hperm.length_eq))
    · intro h hm
      rw [hm] at hperm
      exact h (List.eq_nil_of_length_eq_zero (by simpa using hperm.length_eq.symm))
  cases q
  case oneOptimum =>
    have b := base .oneOptimum
    exact ⟨fun y hy => (optIff _).mp (b.1 y hy), fun hne => b.2 (nil.mpr hne)⟩
  case allTies =>
    intro a
    rw [← optIff a]
    exact base .allTies a
  case orderedMinimizers => exact absurd rfl hq.1
  case count =>
    have b : (minimizers score' ys).length = (minimizers score (ys.map d)).length := base .count
    show (minimizers score' ys).length = (minimizers score xs).length
    rw [b]
    exact (minimizers_perm score hperm).length_eq
  case witnessIdentity => exact absurd rfl hq.2
  case existence =>
    have b : ys ≠ [] ↔ ys.map d ≠ [] := base .existence
    exact b.trans nil
  case bound =>
    have b := base .bound
    exact ⟨fun b0 hb x hx => b.1 b0 hb x ((mem x).mpr hx),
      fun b0 hy => let ⟨x, hx, hle⟩ := b.2 b0 hy; ⟨x, (mem x).mp hx, hle⟩⟩

/-- Reading: the order is needed for ordered minimizers and for witness identity: a score-keeping
    rearrangement can change both. -/
theorem order_is_needed :
    UpToOrder tiedScore tiedScore id [false, true] [true, false] ∧
      ¬ PreservedAlong .orderedMinimizers tiedScore tiedScore id [false, true] [true, false] ∧
      ¬ PreservedAlong .witnessIdentity tiedScore tiedScore id [false, true] [true, false] := by
  refine ⟨⟨List.Perm.swap false true [], fun _ _ => rfl⟩, ?_, ?_⟩
  · intro h
    exact absurd (show (minimizers tiedScore [true, false]).map id =
      minimizers tiedScore [false, true] from h) (by decide)
  · intro h
    exact absurd (show (minimizers tiedScore [true, false]).head?.map id =
      (minimizers tiedScore [false, true]).head? from h) (by decide)

/-- Reading: there are two scores on the same Boolean list for which decoding by identity
    fails to preserve one optimum. -/
theorem scores_are_needed :
    ∃ (score score' : Bool → Int),
      ¬ PreservedAlong .oneOptimum score score' id [false, true] [false, true] := by
  refine ⟨fun b => if b then 1 else 0, fun b => if b then 0 else 1, ?_⟩
  intro h
  have hopt : Optimal (fun b : Bool => if b then (0 : Int) else 1) (fun y => y ∈ [false, true])
      true := ⟨by simp, by intro x _; cases x <;> decide⟩
  have := (h.1 true hopt).2 false (by simp)
  exact absurd this (by decide)

/-- Reading: with the identity decoder and one score, `PreservedAlong` is `Preserved`. -/
theorem preservedAlong_id (q : QuestionKind) (score : α → Int) (xs ys : List α) :
    PreservedAlong q score score id xs ys ↔ Preserved q score xs ys := by
  cases q
  case oneOptimum => exact Iff.rfl
  case allTies =>
    constructor
    · intro h a
      exact ⟨fun ha => (h a).mpr ⟨a, ha, rfl⟩, fun ha => by
        obtain ⟨b, hb, e⟩ := (h a).mp ha
        have e' : b = a := e
        rw [← e']
        exact hb⟩
    · intro h a
      exact ⟨fun ha => ⟨a, (h a).mpr ha, rfl⟩, fun ⟨b, hb, e⟩ => by
        have e' : b = a := e
        rw [← e']
        exact (h b).mp hb⟩
  case orderedMinimizers =>
    show (minimizers score ys).map id = minimizers score xs ↔ _
    rw [List.map_id]
    exact Iff.rfl
  case count => exact Iff.rfl
  case witnessIdentity =>
    show (minimizers score ys).head?.map id = (minimizers score xs).head? ↔ _
    have e : (minimizers score ys).head?.map id = (minimizers score ys).head? := by
      cases (minimizers score ys).head? <;> rfl
    rw [e]
    exact Iff.rfl
  case existence => exact Iff.rfl
  case bound => exact Iff.rfl

/-- Reading: an exact-replay certificate is an exact transport with the identity decoder. -/
theorem exact_replay_is_exact (score : α → Int) (xs ys : List α)
    (h : Cert .exactReplay score xs ys) : Exact score score id xs ys := by
  have e : ys = xs := h
  exact ⟨by rw [List.map_id]; exact e, fun _ _ => rfl⟩

/-- Reading: the same list with scores recomputed by another function that agrees on every member
    answers every kind of question. -/
theorem recomputed_scores_sound (score score' : α → Int) (xs : List α)
    (agree : ∀ x, x ∈ xs → score' x = score x) (q : QuestionKind) :
    PreservedAlong q score score' id xs xs :=
  exact_transport_sound ⟨List.map_id xs, agree⟩ q

/-- Reading: the gate's table admits the exact-replay certificate for every question kind and
    either shape. Together with `exact_transport_sound` this is why an exact transport is declared
    as exact replay with no transport. -/
theorem exact_replay_admitted (q : QuestionKind) (s : Shape) : admits q .exactReplay s = true := by
  cases q <;> cases s <;> rfl

end General

/-! ## A state merge in a chart is an exact transport -/

section Charts
variable {S C A G : Type}

/-- A machine with a successor and a score change for each state and symbol. -/
structure Machine (S A : Type) where
  next : S → A → S
  gain : S → A → Int

/-- The score change of a word read from a state. -/
def Machine.run (m : Machine S A) : S → List A → Int
  | _, [] => 0
  | s, a :: rest => m.gain s a + m.run (m.next s a) rest

/-- The closure obligations of a class table: it reproduces the score change and the successor
    class of every state. -/
def Closed (m : Machine S A) (q : Machine C A) (f : S → C) : Prop :=
  ∀ s a, q.gain (f s) a = m.gain s a ∧ q.next (f s) a = f (m.next s a)

/-- Reading: a closed class table gives every word, from every state, the score change of the raw
    machine. -/
theorem closed_run (m : Machine S A) (q : Machine C A) (f : S → C) (h : Closed m q f) :
    ∀ word s, q.run (f s) word = m.run s word := by
  intro word
  induction word with
  | nil => intro s; rfl
  | cons a rest ih =>
    intro s
    simp only [Machine.run, (h s a).1, (h s a).2, ih]

/-- A geometry: the moves out of a cell, in order, and whether a word may finish at a cell. -/
structure Geometry (G A : Type) where
  moves : G → List (A × G)
  final : G → Bool

/-- The ordered list of words of the chart over (geometry cell, machine state), to a depth: the
    finishing rule first, then one rule for each move in the geometry's order. -/
def words (geo : Geometry G A) (m : Machine S A) : Nat → G → S → List (List A)
  | 0, _, _ => []
  | n + 1, g, s =>
    (if geo.final g then [[]] else []) ++
      (geo.moves g).flatMap (fun mv => (words geo m n mv.2 (m.next s mv.1)).map (mv.1 :: ·))

/-- Reading: two functions that agree on every member of a list give the same flattened list. -/
theorem flatMap_ext {X Y : Type} (l : List X) (f g : X → List Y)
    (h : ∀ a, a ∈ l → f a = g a) : l.flatMap f = l.flatMap g := by
  induction l with
  | nil => rfl
  | cons a rest ih =>
    simp only [List.flatMap_cons]
    rw [h a List.mem_cons_self, ih (fun b hb => h b (List.mem_cons_of_mem _ hb))]

/-- Reading: the ordered word list of such a chart does not depend on the machine or on the state:
    two charts over one geometry list the same words in the same order. -/
theorem words_independent (geo : Geometry G A) (m : Machine S A) (q : Machine C A) :
    ∀ n g s c, words geo m n g s = words geo q n g c := by
  intro n
  induction n with
  | zero => intro g s c; rfl
  | succ n ih =>
    intro g s c
    simp only [words]
    congr 1
    apply flatMap_ext
    intro mv _
    rw [ih mv.2 (m.next s mv.1) (q.next c mv.1)]

/-- Reading: for a closed class table, the chart over classes is an exact transport of the chart
    over raw states, with the identity decoder: the same words in the same order, each with the
    same score change. -/
theorem state_merge_is_exact (geo : Geometry G A) (m : Machine S A) (q : Machine C A)
    (f : S → C) (h : Closed m q f) (n : Nat) (g : G) (s : S) :
    Exact (fun word => m.run s word) (fun word => q.run (f s) word) id
      (words geo m n g s) (words geo q n g (f s)) :=
  ⟨by rw [List.map_id]; exact (words_independent geo m q n g s (f s)).symm,
    fun word _ => closed_run m q f h word s⟩

/-- Reading: for a closed class table, the chart over classes answers every kind of question about
    the chart over raw states. -/
theorem state_merge_serves_every_question (geo : Geometry G A) (m : Machine S A)
    (q : Machine C A) (f : S → C) (h : Closed m q f) (n : Nat) (g : G) (s : S)
    (kind : QuestionKind) :
    PreservedAlong kind (fun word => m.run s word) (fun word => q.run (f s) word) id
      (words geo m n g s) (words geo q n g (f s)) :=
  exact_transport_sound (state_merge_is_exact geo m q f h n g s) kind

/-- The closure obligations on a set of states that the machine never leaves, such as the states
    reachable from the start. A certificate checker that replays closure for every reachable state
    and symbol establishes this. -/
def ClosedOn (reach : S → Prop) (m : Machine S A) (q : Machine C A) (f : S → C) : Prop :=
  (∀ s a, reach s → reach (m.next s a)) ∧
  ∀ s a, reach s → q.gain (f s) a = m.gain s a ∧ q.next (f s) a = f (m.next s a)

/-- Reading: a class table closed on a set of states the machine never leaves gives every word,
    from every state of that set, the score change of the raw machine. -/
theorem closed_run_on (reach : S → Prop) (m : Machine S A) (q : Machine C A) (f : S → C)
    (h : ClosedOn reach m q f) : ∀ word s, reach s → q.run (f s) word = m.run s word := by
  intro word
  induction word with
  | nil => intro s _; rfl
  | cons a rest ih =>
    intro s hs
    simp only [Machine.run, (h.2 s a hs).1, (h.2 s a hs).2, ih (m.next s a) (h.1 s a hs)]

/-- Reading: for a class table closed on a set of states the machine never leaves, and a start
    state in that set, the chart over classes is an exact transport of the chart over raw states,
    with the identity decoder. -/
theorem state_merge_is_exact_on (reach : S → Prop) (geo : Geometry G A) (m : Machine S A)
    (q : Machine C A) (f : S → C) (h : ClosedOn reach m q f) (n : Nat) (g : G) (s : S)
    (hs : reach s) :
    Exact (fun word => m.run s word) (fun word => q.run (f s) word) id
      (words geo m n g s) (words geo q n g (f s)) :=
  ⟨by rw [List.map_id]; exact (words_independent geo m q n g s (f s)).symm,
    fun word _ => closed_run_on reach m q f h word s hs⟩

/-- Reading: under the same conditions the chart over classes answers every kind of question about
    the chart over raw states. -/
theorem state_merge_serves_every_question_on (reach : S → Prop) (geo : Geometry G A)
    (m : Machine S A) (q : Machine C A) (f : S → C) (h : ClosedOn reach m q f) (n : Nat) (g : G)
    (s : S) (hs : reach s) (kind : QuestionKind) :
    PreservedAlong kind (fun word => m.run s word) (fun word => q.run (f s) word) id
      (words geo m n g s) (words geo q n g (f s)) :=
  exact_transport_sound (state_merge_is_exact_on reach geo m q f h n g s hs) kind

end Charts

#print axioms exact_optimum_numeric_bound
#print axioms preservedAlong_prune
#print axioms minimizers_map
#print axioms preserved_along_map
#print axioms exact_transport_sound
#print axioms isMin_perm
#print axioms minimizers_perm
#print axioms perm_transport_sound
#print axioms order_is_needed
#print axioms scores_are_needed
#print axioms preservedAlong_id
#print axioms exact_replay_is_exact
#print axioms recomputed_scores_sound
#print axioms exact_replay_admitted
#print axioms closed_run
#print axioms flatMap_ext
#print axioms words_independent
#print axioms state_merge_is_exact
#print axioms state_merge_serves_every_question
#print axioms closed_run_on
#print axioms state_merge_is_exact_on
#print axioms state_merge_serves_every_question_on

end MetaKernel.ExactTransport
