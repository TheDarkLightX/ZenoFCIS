# From ZAL to a checked contract

The file CLI lowers finite-FSM profiles 1, 2 and 3 through the existing factory
lowerer. Profile 3 adds source-level bounded arithmetic; native admission of
an explicit app-binding bundle still admits profile 2 only, as the
[app profile](../../integrations/zal/APP_PROFILE.md) describes. A destination
must be absent or empty:

```sh
python3 integrations/zal/run.py lower integrations/zal/examples/context_free2.zal --out counter-contract
python3 integrations/zal/run.py lower integrations/zal/examples/revoked_mail2.zal --out mail-contract
```

English input uses `--syntax english`. `export` retains the same declaration
route. A model with no context facts or integer inputs gets a context record
with a single integer field whose only value is zero. It introduces no new
observation or choice. Reference examples include that zero wire value.

## Determinacy and existence

Before any lowering, `run.py check` reports two named obligations in its
result, under `obligations` (schema `zal/decision-obligations/1`):

- **determinacy**: at most one rule is enabled at an input, so the statement
  admits at most one decision there;
- **existence**: at least one decision exists there, either the one enabled
  rule's outcome within every declared range or the explicit default.

Each obligation is `holds` or `refuted`, and it names the domain it covered
and the number of inputs. A refuted determinacy gives the witness input and
each enabled rule's own decision there. `distinct_outcomes` counts how many
of those decisions differ when the rule name is set aside; a rule that would
leave a declared range makes no decision and is not counted. A refuted
existence gives the witness input, an empty `decisions` list, and each
enabled rule with the range it would leave.

`export`, `lower` and every route built on them (`qualify`, `refine-check`,
workspace export, app bindings, table export) refuse such a statement by
name, before they write a file. For example:

```text
Lowering refused: determinacy refuted at state running, count=1, event tick:
rules tick_counter, tick_stop are all enabled; rule order gives no precedence
```

The command-line refusal JSON carries `obligation` and the full `obligations`
record. Its source diagnostic code is `obligation-refuted`.

**Background.** Henniger, Chong and Amin, *Djinnlang: Higher-Level
Programming by Unambiguous Specification with an LLM in the Compiler*,
arXiv 2609.23954 (2026-09-21), state the same pair for specifications, that a
specification admits at most one and at least one output, and prove it in
Dafny.

**What is new here.** Before this change ZAL already refused both failures,
under other names: rule overlap as a `determinism` counterexample, and a
range trap as a `range` counterexample. Both are still reported. The new
parts are these:

- the two obligations have names;
- the determinacy witness shows the competing decisions, not only the rule
  names;
- existence is a separate result, so a statement that fails both shows both;
- a lowering refusal says which obligation failed and where. Before, every
  refusal said "Lowering needs passing finite-profile checks".

The check is still the enumeration it was; no second checker was added.

**Scope.** Both obligations are finite checked on the declared domain, never
proved. Determinacy covers every declared configuration, event and context,
including configurations that break an invariant. That domain is wider than
the admissible one, and it is the domain the existing determinism check
used. In profiles 2 and 3, existence covers the admissible configurations,
those that satisfy every invariant: these are the states a lowered contract
can hold. In profile 1, existence holds by construction, because the default
is a required declaration and a profile 1 outcome cannot trap.

Three limits apply:

- ZAL's overlap rule is stricter than the Djinnlang obligation. Djinnlang
  asks for at most one output, so two rules with the same output would pass.
  ZAL refuses any overlap, even when both rules give the same decision,
  because rule order gives no precedence and a ZAL outcome names its rule.
  `distinct_outcomes` of 1 shows that case.
- `unknown` is not produced. Profiles 1 to 3 refuse a domain over their caps
  at admission, before an obligation is computed.
- ZAL has no construct that declares an input free to have several
  decisions, so no statement is exempt. Such a construct, Djinnlang's
  "principled relaxation of unambiguity", is an open question for the owner.

## Safety properties

Profile 2 lowers `always(P)` and `never(P)` when P is a step formula. Never
means that the negation of P holds at every step. Each goal uses the existing
requirement translation: one acceptance law and one rejection law, with
`accepted` folded to the outcome and rejection post-state reads replaced by
the unchanged pre-state. A side that folds to true needs no law.
`zal-source-map.json` retains the property IDs and their generated law IDs.

The example's `no_new_mail_after_revoke` says:

```text
never(state == revoked & accepted & event == read_mail)
```

The retained control state records revocation. Its acceptance law forbids a
new accepted read from that state. A second property keeps the read count
unchanged after revocation. These are finite control and counter properties;
the example supplies no external authentication or mail delivery semantics.

The model checker judges safety on reachable executions. Contract laws apply
to every admissible pre-state, including unreachable ones. The lowerer checks
the goal on every admissible step and refuses if that stronger scope would
change a reference decision. Next, within, eventuality, until, fairness and
unresolved obligations still refuse lowering by name. No temporal monitor or
hidden history variable is introduced.

## Refinement and generated execution

Build the pinned CLI using the repository's normal instructions, then run:

```sh
python3 integrations/zal/run.py refine-check integrations/zal/examples/revoked_mail2.zal mail-contract --cli target/debug/zeno-fcis
python3 integrations/zal/run.py qualify integrations/zal/examples/revoked_mail2.zal
```

`refine-check` generates the abstract contract with the same lowerer and calls
the existing native `contract refine-check`. It source-pins both contracts and
uses the identity state-ordinal abstraction. State and input layouts must
match. The native checker evaluates both through the library Authority over
the complete declared raw state/input product. A changed decision, rejection
reason, successor or delivery produces a counterexample. Its finite domain
and work limits still apply; incomplete checking is inconclusive.

This check compares a concrete contract with the lowering. The separate
`qualify` route checks the ZAL reference decisions against the actual generated
application's Authority, as well as generation, drift and scaffold checks.
Identity refinement alone does not establish the lowerer's correspondence to
ZAL. Neither operation grants application adoption, publication or deployment
authority, or establishes equality of resource usage.

The regression control adds a read from `revoked` and weakens the corresponding
contract laws. The contract still generates, but native refinement fails at
`revoked`, read count zero, event `read_mail`. Retaining the laws also rejects
that added behavior through the Authority.

## Source diagnostics

Finite-profile CLI refusals include `source_diagnostic`, with one reason, a
file, a physical one-based line and column, and a suggested fix. Comments and
blank lines count toward physical positions; semicolons inside a whole-line
comment have no meaning. Missing declarations point to the end of the file.
Spans are diagnostic metadata and do not enter the model revision. A refusal
without a parser span labels its position as `operation`, rather than claiming
an exact parser location. Suggestions never edit source or change admission.

The ten selected recurring mistake families come from the finite examples,
parser regression tests and identifier-boundary cases:

| Mistake | Suggested repair |
| --- | --- |
| Identifier longer than 32 characters | Shorten it and its references. |
| Missing statement terminator | Add `;` or the English period. |
| Repeated singleton declaration | Keep one declaration. |
| Missing explicit declaration | Add the named declaration. |
| Reserved word used as a name | Rename it and its references. |
| Undeclared reference | Declare it or correct its spelling. |
| Boolean used in integer arithmetic | Use a predicate or a bounded integer. |
| Formula reads outside its scope | Move step conditions into a requirement. |
| Invalid range or initial value | Respect the declared integer bounds. |
| Missing outcome/frame or repeated update | Give one explicit outcome and at most one update per variable. |

## Lineage and scope

The language approach follows Tobias Kuhn, *A Survey and Classification of
Controlled Natural Languages*, Computational Linguistics 40(1), 2014
([published article](https://doi.org/10.1162/COLI_a_00168)). Safety and temporal
checking follow Christel Baier and Joost-Pieter Katoen, *Principles of Model
Checking*, MIT Press, 2008. Refinement mappings follow Martín Abadi and Leslie
Lamport, *The Existence of Refinement Mappings*, Theoretical Computer Science
82(2), 1991. Source positions and repair diagnostics follow Alfred V. Aho,
Monica S. Lam, Ravi Sethi and Jeffrey D. Ullman, *Compilers: Principles,
Techniques, and Tools*, second edition, Pearson, 2006.

This is an integration of existing finite checking and translation methods;
prior-art search pending. Results are exhaustively checked over the declared
domains when the named checks complete. They are not a theorem about all
lowerings, external observations or a deployed application.
