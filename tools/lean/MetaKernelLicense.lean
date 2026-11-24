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

private partial def definitionClosure (env : Environment) (pending : List Name)
    (seen : NameSet) (values : List (String × Json)) : List (String × Json) :=
  match pending with
  | [] => values
  | name :: rest =>
    if seen.contains name || !(`MetaKernel).isPrefixOf (privateToUserName name) then
      definitionClosure env rest seen values
    else
      let seen := seen.insert name
      match env.find? name with
      | some (.defnInfo info) =>
        let dependencies := info.type.getUsedConstants.toList ++ info.value.getUsedConstants.toList
        definitionClosure env (dependencies ++ rest) seen
          ((name.toString, normalizedValue info.value) :: values)
      | _ => definitionClosure env rest seen values

def main (args : List String) : IO Unit := do
  let [moduleName, theoremName] := args
    | throw (IO.userError "usage: MetaKernelLicense.lean MODULE THEOREM")
  initSearchPath (← findSysroot)
  let env ← importModules #[{ module := moduleName.toName }] {} (trustLevel := 0)
    (loadExts := false) (level := .private)
  let some (.thmInfo info) := env.find? theoremName.toName
    | throw (IO.userError s!"missing theorem: {theoremName}")
  IO.println (Json.mkObj (definitionClosure env info.type.getUsedConstants.toList {} [])).compress
