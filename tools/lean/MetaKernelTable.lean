import MetaKernel.Gate

/-!
Development tool, not a proof module: print the gate's decision tables as computed by the Lean
definitions that the exactness theorems are about. `tools/check_meta_kernel_proofs.py` runs it and
compares the output with `proofs/meta-kernel/gate-table.json`. The Python differential
tests the Python gate against that file. The enumeration order is the order of the lists below,
last field fastest.
-/
open MetaKernel MetaKernel.Gate

def questions : List (String × QuestionKind) :=
  [("one-optimum", .oneOptimum), ("all-ties", .allTies),
   ("ordered-minimizers", .orderedMinimizers), ("count", .count),
   ("witness-identity", .witnessIdentity), ("existence", .existence), ("bound", .bound)]

def certificates : List (String × CertificateKind) :=
  [("weak", .weak), ("strict", .strict), ("exact-replay", .exactReplay),
   ("full-enumeration", .fullEnumeration)]

def shapes : List (String × Shape) := [("set-level", .setLevel), ("literal-filter", .literalFilter)]

def labels : List (String × Label) :=
  [("exact", .exact), ("bounded", .bounded), ("estimated", .estimated), ("unchecked", .unchecked)]

def bridges : List (String × Bool) := [("no-bridge", false), ("bridge", true)]

def scopes : List (String × ScopeRelation) :=
  [("same", .same), ("revalidated", .revalidated), ("changed", .changed)]

def polarities : List (String × Polarity) := [("positive", .positive), ("negative", .negative)]

def transports : List (String × TransportKind) :=
  [("none", .none), ("one-way", .oneWay), ("two-way", .twoWay), ("one-to-one", .oneToOne),
   ("two-way-keeps-scores", .twoWayKeepsScores), ("one-to-one-keeps-scores", .oneToOneKeepsScores)]

def families : List (String × FamilyKind) :=
  [("all-candidates", .allCandidates), ("optimal-in-every-model", .optimalInEveryModel),
   ("within-budget-in-every-world", .withinBudgetInEveryWorld)]

/-- The gate's vocabulary describes Lean rules and their intended interpretations (`Preserved`, `Family.CertIn`,
    `ShapeOK`, `ExactTransport.Exact`, `Gate.LabelSound`, `Gate.ReuseSound`, the transport
    structures, and the family tests). The family of a question is the candidates it is asked
    over; with the family of all candidates the sentences are those of `Cert`. -/
def meanings : List (String × List (String × String)) := [
  ("question", [
    ("one-optimum", "Every optimum of the retained family members is an optimum of the original family members, and the retained family is nonempty whenever the original family is."),
    ("all-ties", "The retained family members and the original family members have the same optima."),
    ("ordered-minimizers", "The minimizing occurrences of the retained family members are those of the original family members, in the same order and number."),
    ("count", "The retained family members and the original family members have the same number of minimizing occurrences."),
    ("witness-identity", "The optional first minimizing value returned by head? is equal for the retained and original family members."),
    ("existence", "The retained family is nonempty exactly when the original family is."),
    ("bound", "Every lower bound on the scores of the retained family members holds for the original family members, and whenever a retained family member scores at most some value, an original family member scores at most that value.")]),
  ("certificate", [
    ("weak", "Every retained candidate is an original candidate, and every dropped family member has a retained family member that scores no worse."),
    ("strict", "Every retained candidate is an original candidate, and every dropped family member has a retained family member that scores strictly better. When all family members score the same, this says that no family member is dropped."),
    ("exact-replay", "The retained list is the original list: the same candidates in the same order and number, each with the same score. Through a decoder: decoding the retained list gives the original list and keeps every score."),
    ("full-enumeration", "The retained list has exactly the members of the original list. Order and number of occurrences are not asserted.")]),
  ("shape", [
    ("set-level", "Nothing is asserted about how the retained list was made from the original list."),
    ("literal-filter", "The retained list is the original list filtered by a test on candidates.")]),
  ("label", [
    ("exact", "A checked answer of the question's own exact predicate."),
    ("bounded", "A checked bound has its own predicate or is a checked exact answer with gap zero. A bounded claim serves a bound question."),
    ("estimated", "The intended estimate contract states an error and a failure probability. The library leaves the Estimated score predicate abstract. Outside scored transports, the abstract rules allow an Estimated bound to carry to an Estimated bound with a bridge."),
    ("unchecked", "No evidence.")]),
  ("bridge", [
    ("no-bridge", "No separate proof carries a non-exact label across."),
    ("bridge", "A separate proof carries answers of the evidence's label back as answers of the same label.")]),
  ("scope", [
    ("same", "Everything the judge reads on this evidence is unchanged: the recorded scope equals the current scope, field by field."),
    ("revalidated", "The scope changed and the registered checker checked the evidence again in the new scope. Nothing is carried over."),
    ("changed", "The scope changed and nothing was checked again.")]),
  ("polarity", [
    ("positive", "For unscored existence transport, a witness is carried back. In scored transport this is declaration metadata, and an existence answer may be a witness or absence."),
    ("negative", "For unscored existence transport, absence is carried back. In scored transport this is declaration metadata, and an existence answer may be a witness or absence.")]),
  ("transport", [
    ("none", "The candidates are not changed. An exact transport is also declared this way, by its exact-replay certificate."),
    ("one-way", "A decoder with a proof from the target judge to the source judge. This transport serves existence only, carrying witnesses back."),
    ("two-way", "A one-way transport plus a map of witnesses the other way that the target judge accepts. This transport serves existence only, carrying witnesses and absences back."),
    ("one-to-one", "A two-way transport whose decoder is one-to-one on accepted target witnesses and onto the accepted source witnesses. This transport serves existence only."),
    ("two-way-keeps-scores", "A two-way transport with equal scores along the decoder on every accepted target witness and along the encoder on every accepted source witness."),
    ("one-to-one-keeps-scores", "A one-to-one transport with equal scores along the decoder on every accepted target witness.")]),
  ("family", [
    ("all-candidates", "Every candidate of the original list."),
    ("optimal-in-every-model", "The candidates that are optimal, among the original list, in every selected model."),
    ("within-budget-in-every-world", "The candidates whose regret is within the budget of every world. A zero budget selects optimal completions when regret is measured from the least eligible cost in each world.")])]

def meaningsJson : String :=
  "{" ++ ", ".intercalate (meanings.map fun group =>
    "\"" ++ group.1 ++ "\": {" ++ ", ".intercalate (group.2.map fun entry =>
      "\"" ++ entry.1 ++ "\": \"" ++ entry.2 ++ "\"") ++ "}") ++ "}"

def verdictName : Verdict → String
  | .admitted => "admitted"
  | .uncheckedEvidence => "unchecked-evidence"
  | .labelRefused => "label-refused"
  | .scopeChanged => "scope-changed"
  | .transportRefused => "transport-refused"
  | .claimIsNotAnAnswer => "claim-is-not-an-answer"
  | .certificateDoesNotServe => "certificate-does-not-serve-question"

def verdictCode : Verdict → Char
  | .admitted => 'A'
  | .uncheckedEvidence => 'U'
  | .labelRefused => 'L'
  | .scopeChanged => 'S'
  | .transportRefused => 'T'
  | .claimIsNotAnAnswer => 'N'
  | .certificateDoesNotServe => 'C'

def names {α : Type} (xs : List (String × α)) : String :=
  "[" ++ ", ".intercalate (xs.map (fun x => "\"" ++ x.1 ++ "\"")) ++ "]"

def bit (b : Bool) : Char := if b then '1' else '0'

def main : IO Unit := do
  let kinds := String.ofList (questions.flatMap fun q => certificates.flatMap fun c =>
    shapes.map fun s => bit (admits q.2 c.2 s.2))
  let labelTable := String.ofList (labels.flatMap fun e => labels.flatMap fun c =>
    bridges.map fun b => bit (labelAdmits e.2 c.2 b.2))
  let scopeTable := String.ofList (scopes.map fun r => bit (reuseAdmits r.2))
  let transportTable := String.ofList (questions.flatMap fun q => polarities.flatMap fun p =>
    transports.map fun t => bit (transportAdmits q.2 p.2 t.2))
  let moves := String.ofList (questions.flatMap fun q => certificates.flatMap fun c =>
    shapes.flatMap fun s => labels.flatMap fun e => labels.flatMap fun l =>
    bridges.flatMap fun b => scopes.flatMap fun r => polarities.flatMap fun p =>
    transports.map fun t =>
      verdictCode (gate ⟨q.2, c.2, s.2, e.2, l.2, b.2, r.2, p.2, t.2⟩))
  let codes := [Verdict.admitted, .uncheckedEvidence, .labelRefused, .scopeChanged,
    .transportRefused, .claimIsNotAnAnswer, .certificateDoesNotServe]
  IO.println "{"
  IO.println "  \"schema\": \"zeno-fcis/meta-gate-table/3\","
  IO.println "  \"order\": \"question, certificate, shape, evidence, claim, bridge, scope, polarity, transport; last fastest\","
  IO.println s!"  \"questions\": {names questions},"
  IO.println s!"  \"certificates\": {names certificates},"
  IO.println s!"  \"shapes\": {names shapes},"
  IO.println s!"  \"labels\": {names labels},"
  IO.println s!"  \"bridges\": {names bridges},"
  IO.println s!"  \"scopes\": {names scopes},"
  IO.println s!"  \"polarities\": {names polarities},"
  IO.println s!"  \"transports\": {names transports},"
  IO.println s!"  \"families\": {names families},"
  IO.println s!"  \"meanings\": {meaningsJson},"
  IO.println ("  \"verdict_codes\": {" ++ ", ".intercalate (codes.map fun v =>
    "\"" ++ String.singleton (verdictCode v) ++ "\": \"" ++ verdictName v ++ "\"") ++ "},")
  IO.println s!"  \"kinds\": \"{kinds}\","
  IO.println s!"  \"label_rule\": \"{labelTable}\","
  IO.println s!"  \"scope_rule\": \"{scopeTable}\","
  IO.println s!"  \"transport_rule\": \"{transportTable}\","
  IO.println s!"  \"moves\": \"{moves}\""
  IO.println "}"
