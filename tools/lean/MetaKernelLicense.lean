import Lean

/-! Extract the licensing statement and its local declaration closure from the compiled environment. -/
open Lean

private def node (tag : String) (fields : Array Json) : Json :=
  .arr (#[toJson tag] ++ fields)

private def nameValue : Name → Json
  | .anonymous => node "anonymous" #[]
  | .str parent text => node "str" #[nameValue parent, toJson text]
  | .num parent index => node "num" #[nameValue parent, toJson index]

private def nameKey (name : Name) : String :=
  (nameValue name).compress

private partial def levelValue : Level → Json
  | .zero => node "zero" #[]
  | .succ u => node "succ" #[levelValue u]
  | .max u v => node "max" #[levelValue u, levelValue v]
  | .imax u v => node "imax" #[levelValue u, levelValue v]
  | .param name => node "param" #[nameValue name]
  | .mvar id => node "mvar" #[nameValue id.name]

-- Retain kernel expression structure and universe arguments. Bound variables
-- already use de Bruijn indices, so discard binder names and source metadata.
private partial def normalizedValue : Expr → Json
  | .bvar index => node "bvar" #[toJson index]
  | .fvar id => node "fvar" #[nameValue id.name]
  | .mvar id => node "mvar" #[nameValue id.name]
  | .sort u => node "sort" #[levelValue u]
  | .const name us => node "const" #[nameValue name, .arr (us.toArray.map levelValue)]
  | .app f x => node "app" #[normalizedValue f, normalizedValue x]
  | .lam _ type body info =>
    node "lam" #[toJson (reprStr info), normalizedValue type, normalizedValue body]
  | .forallE _ type body info =>
    node "forall" #[toJson (reprStr info), normalizedValue type, normalizedValue body]
  | .letE _ type value body nondep =>
    node "let" #[normalizedValue type, normalizedValue value, normalizedValue body, toJson nondep]
  | .lit (.natVal n) => node "nat" #[toJson n]
  | .lit (.strVal s) => node "string" #[toJson s]
  | .mdata _ body => normalizedValue body
  | .proj name index body => node "proj" #[nameValue name, toJson index, normalizedValue body]

private def normalizedSignature (type : Expr) (levelParams : List Name) : Array Json :=
  #[normalizedValue type, toJson (levelParams.map nameValue)]

-- A projection also names its structure, even though it is not a const node.
private def expressionNames (expr : Expr) : List Name :=
  runST fun world => do
    let names ← ST.mkRef (σ := world) ({} : NameSet)
    let collect := expr.forEach (ω := world) (m := ST world) fun
      | .const name _ | .proj name _ _ => names.modify (·.insert name)
      | _ => pure ()
    collect
    return (← names.get).toList

private def owningModule (env : Environment) (name : Name) : Option Name := do
  let index ← env.getModuleIdxFor? name
  env.header.moduleNames[index.toNat]?

private partial def declarationClosure (env : Environment) (modules : NameSet) (pending : List Name)
    (seen : NameSet) (records : List (String × Json)) : List (String × Json) :=
  match pending with
  | [] => records
  | name :: rest =>
    if seen.contains name then
      declarationClosure env modules rest seen records
    else if let some info := env.find? name then
      let seen := seen.insert name
      if (owningModule env name).any modules.contains then
        let record (kind : String) (fields : Array Json) :=
          node kind (normalizedSignature info.type info.levelParams ++ fields)
        let signature := expressionNames info.type
        let (dependencies, data) := match info with
          | .defnInfo defn =>
            (expressionNames defn.value, record "definition" #[normalizedValue defn.value])
          | .inductInfo induct =>
            (induct.ctors, record "inductive"
              #[toJson induct.numParams, toJson induct.numIndices, toJson (induct.ctors.map nameValue)])
          | .ctorInfo ctor =>
            ([ctor.induct], record "constructor"
              #[nameValue ctor.induct, toJson ctor.cidx, toJson ctor.numParams, toJson ctor.numFields])
          | .recInfo recursor =>
            let rules := recursor.rules.map fun rule =>
              Json.arr #[nameValue rule.ctor, toJson rule.nfields, normalizedValue rule.rhs]
            (recursor.rules.flatMap (fun rule => rule.ctor :: expressionNames rule.rhs),
              record "recursor" #[toJson recursor.numParams, toJson recursor.numIndices,
                toJson recursor.numMotives, toJson recursor.numMinors, toJson recursor.k, toJson rules])
          -- Theorems reached through the statement contribute signatures, without proof terms.
          | .thmInfo _ => ([], record "theorem" #[])
          | .axiomInfo _ => ([], record "axiom" #[])
          | .opaqueInfo _ => ([], record "opaque" #[])
          | .quotInfo _ => ([], record "quotient" #[])
        declarationClosure env modules (signature ++ dependencies ++ rest) seen
          ((nameKey name, data) :: records)
      else
        declarationClosure env modules rest seen records
    else
      declarationClosure env modules rest seen records

def main (args : List String) : IO Unit := do
  let moduleName :: theoremName :: auditedModules := args
    | throw (IO.userError "usage: MetaKernelLicense.lean MODULE THEOREM AUDITED_MODULES...")
  let modules := NameSet.ofList (auditedModules.map String.toName)
  unless modules.contains moduleName.toName do
    throw (IO.userError s!"license module is outside the proof tree: {moduleName}")
  initSearchPath (← findSysroot)
  let env ← importModules #[{ module := moduleName.toName }] {} (trustLevel := 0)
    (loadExts := false) (level := .private)
  let some (.thmInfo info) := env.find? theoremName.toName
    | throw (IO.userError s!"missing theorem: {theoremName}")
  let statement := Json.arr (normalizedSignature info.type info.levelParams)
  let declarations := Json.mkObj (declarationClosure env modules (expressionNames info.type) {} [])
  IO.println (Json.mkObj [("statement", statement), ("declarations", declarations)]).compress
