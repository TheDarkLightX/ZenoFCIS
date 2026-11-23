import MetaKernel.Gate

/-!
Development tool, not a proof module: print the gate's decision tables as computed by the Lean
definitions that the exactness theorems are about. `tools/check_meta_kernel_proofs.py` runs it and
compares the output with `proofs/meta-kernel/gate-table.json`; the Python and Rust gates are tested
against that file. The enumeration order is the order of the lists below, last field fastest.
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
  [("none", .none), ("one-way", .oneWay), ("two-way", .twoWay)]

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
  IO.println "  \"schema\": \"zeno-fcis/meta-gate-table/1\","
  IO.println "  \"order\": \"question, certificate, shape, evidence, claim, bridge, scope, polarity, transport; last fastest\","
  IO.println s!"  \"questions\": {names questions},"
  IO.println s!"  \"certificates\": {names certificates},"
  IO.println s!"  \"shapes\": {names shapes},"
  IO.println s!"  \"labels\": {names labels},"
  IO.println s!"  \"bridges\": {names bridges},"
  IO.println s!"  \"scopes\": {names scopes},"
  IO.println s!"  \"polarities\": {names polarities},"
  IO.println s!"  \"transports\": {names transports},"
  IO.println ("  \"verdict_codes\": {" ++ ", ".intercalate (codes.map fun v =>
    "\"" ++ String.singleton (verdictCode v) ++ "\": \"" ++ verdictName v ++ "\"") ++ "},")
  IO.println s!"  \"kinds\": \"{kinds}\","
  IO.println s!"  \"label_rule\": \"{labelTable}\","
  IO.println s!"  \"scope_rule\": \"{scopeTable}\","
  IO.println s!"  \"transport_rule\": \"{transportTable}\","
  IO.println s!"  \"moves\": \"{moves}\""
  IO.println "}"
