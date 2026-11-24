import Lean

/-! Extract the licensing statement's local definition dependencies from compiled declarations. -/
open Lean

private def node (tag : String) (fields : Array Json) : Json :=
  .arr (#[toJson tag] ++ fields)

private partial def levelValue : Level → Json
  | .zero => node "zero" #[]
  | .succ u => node "succ" #[levelValue u]
  | .max u v => node "max" #[levelValue u, levelValue v]
  | .imax u v => node "imax" #[levelValue u, levelValue v]
  | .param name => node "param" #[toJson name.toString]
  | .mvar id => node "mvar" #[toJson id.name.toString]

-- Retain kernel expression structure and universe arguments. Bound variables
-- already use de Bruijn indices, so discard binder names and source metadata.
private partial def normalizedValue : Expr → Json
  | .bvar index => node "bvar" #[toJson index]
  | .fvar id => node "fvar" #[toJson id.name.toString]
  | .mvar id => node "mvar" #[toJson id.name.toString]
  | .sort u => node "sort" #[levelValue u]
  | .const name us => node "const" #[toJson name.toString, .arr (us.toArray.map levelValue)]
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
  | .proj name index body => node "proj" #[toJson name.toString, toJson index, normalizedValue body]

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

private partial def definitionClosure (env : Environment) (modules : NameSet) (pending : List Name)
    (seen : NameSet) (values : List (String × Json)) : List (String × Json) :=
  match pending with
  | [] => values
  | name :: rest =>
    if seen.contains name then
      definitionClosure env modules rest seen values
    else if let some info := env.find? name then
      let seen := seen.insert name
      if (owningModule env name).any modules.contains then
        let signature := expressionNames info.type
        let (dependencies, values) := match info with
          | .defnInfo defn =>
            (expressionNames defn.value, (name.toString, normalizedValue defn.value) :: values)
          | .inductInfo type => (type.ctors, values)
          | .ctorInfo ctor => ([ctor.induct], values)
          | .recInfo recursor =>
            (recursor.rules.flatMap (fun rule => rule.ctor :: expressionNames rule.rhs), values)
          -- Theorems contribute their signatures when referenced, but never their proofs.
          | _ => ([], values)
        definitionClosure env modules (signature ++ dependencies ++ rest) seen values
      else
        definitionClosure env modules rest seen values
    else
      definitionClosure env modules rest seen values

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
  IO.println (Json.mkObj (definitionClosure env modules (expressionNames info.type) {} [])).compress
