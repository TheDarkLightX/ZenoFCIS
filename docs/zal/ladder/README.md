# Experimental progression ladders

A ladder starts with one canonical formula and a legend explaining its symbols.
Read it as Formula, Formal reading, Precise English, Intuitive, Plain or Question.
Typed is the formula's ASCII spelling; the legend is a key, not another claim.
Every accepted view parses to the same expanded normalized meaning in its declared
theory. A question keeps that target and separately names a counterexample or
witness search. Repeated adjacent readings display “same as above”.
Formula and Legend display Greek letter names as Unicode letters (such as `sigma` → `σ` and `Sigma` → `Σ`); Typed and spoken readings keep the names, and both input spellings preserve the same canonical formula.

Ask: **No accepted swap should decrease the reserve product.** Select the
plain view of the [reserve-product example](../../../integrations/zal/examples/ladders/dex_k.json):
“No accepted swap decreases the reserve product.” Its attached definition is
`k(t) := x(t)*y(t)`; its formula compares the product after and before each
accepted step. The [refinement journey](../REFINEMENT.md) explains the separate
contract check. Choosing an easier reading never discharges that check.

The Python prototypes have **authority: none**. Their statements, renderings,
fixture results and native-source previews supply no runtime admission,
publication permission or proof certificate.

Two explicitly different profiles are available:

| Profile | Theory | Scope |
| --- | --- | --- |
| `zal/ladder/0` | `steps-over-integers` | Integer and Boolean step statements |
| `zal/ladder-temporal/1` | `ordered-events-over-integers/1` | Ordered event observations with explicit finite or unbounded scope |

Neither changes `zal/finite-fsm/1` or `zal/fcis-loop/1`.

From the repository root:

```sh
python3 -I integrations/zal/ladder.py render integrations/zal/examples/ladders/dex_k.json
python3 -I integrations/zal/ladder.py render integrations/zal/examples/temporal/vault_drain.json
python3 -I integrations/zal/ladder.py lower integrations/zal/examples/temporal/ui_discovery.json
```

Use `render FILE --rung plain` to select a view. Its scope, definitions and
assurance status remain attached. `parse --rung R TEXT --context FILE` shows
canonical meaning; `same A B` and `find A --corpus DIR` compare normalized
statements within one theory. Both file and tool comparisons bind the complete
declared context, excluding only the display ID, formula text and fixtures.
This includes the vocabulary, scope and statement kind; temporal comparisons
also bind observation versions, assumptions, order and horizon. Equal normal
forms with equal context establish the same meaning under those declarations.
A different normal form or context does not establish different meanings;
the comparison is conservative and does not decide every logical equivalence.

A primed Boolean definition is expanded on English rungs so that every state
term keeps its “after” meaning. For example, `Low(x) := level(x)<1` makes
`Low'(x)` read “level after x is less than 1.” Primitive state predicates with
no integer definition are refused by name; they cannot silently lose a prime.
No new operator is needed. These explicit refusals and the wider context
binding are intentional compatibility changes; existing example meanings stay
the same. Registered temporal readings are declared names for complete formulas,
including their scope. A parse-back check verifies that association, not the
accuracy of arbitrary natural-language prose.

Check every example and every view with:

```sh
python3 -m unittest discover -s integrations/zal -p test_ladder_preservation.py -v
```

The check compares each parsed rung with its canonical formula and evaluates
each finite-table fixture on every rung. Set `ZAL_TEMPORAL_CLI` to the built
`ladder_temporal_parity` diagnostic to include native temporal fixture checks.
Unbounded examples also receive finite illustrative replays, explicitly labeled
as restrictions; those replays do not prove their unbounded obligations.

The MCP bridge and review terminal expose the same statements with exact
revisions (`zal_ladder_read`, `zal_ladder_render`, `zal_ladder_parse`,
`zal_ladder_same`, `zal_ladder_lower`, `zal_ladder_explain`); see the
[ZAL guide](../README.md). A stale revision is refused, and nothing there
writes, accepts or evaluates a statement.

Read the [M0 contract](BUILD_SPEC_M0.md), [temporal contract](TEMPORAL.md),
[review checklist](REVIEW.md), [validation guide](VALIDATION.md), and
[generated temporal examples](EXAMPLES.md). The two withdrawal statements are
bound to the withdrawal-queue contract; the [withdrawal pilot](WITHDRAWAL_PILOT.md)
states their evidence. [Contract-derived patterns](PATTERNS.md) show two short
readings checked against four existing contracts. The vault and interface examples use
definitions the owner confirmed on 2026-10-24.

## Lineage and scope

**Background.** Tobias Kuhn, “A Survey and Classification of Controlled Natural
Languages,” *ACM Computing Surveys* 46(3), article 41, 2014, surveys constrained
natural-language systems. Matthew B. Dwyer, George S. Avrunin and James C.
Corbett, “Patterns in Property Specifications for Finite-State Verification,”
*ICSE*, 1999, organizes recurring temporal requirements as patterns. Niklaus
Wirth, “Program Development by Stepwise Refinement,” *Communications of the ACM*
14(4), 1971, describes successive program refinement.

**What is new here.** These examples combine canonical formulas, reversible
readings and finite reference checks. Prior-art search pending.

**Scope.** Parse-back establishes the declared symbolic meaning; finite fixture
checks establish only those valuations or words. Neither establishes the truth
of a requirement for every implementation or validates unrestricted English.


Generated binders reserve every declared symbol, definition, domain and
formal parameter name, including declarations unused by the current formula.
The exists-exactly-one expansion and implicit English/question binders also
reserve names already in the tree. For example, with declarations `w`, `w1`,
`w2` and `w3`, the extra uniqueness witness is `w4`. Reading that binder cannot
mistake a declared weight function for the witness variable. Capture-avoiding
substitution carries the same reserved set through definition expansion.

[Collections design proposal](COLLECTIONS_DESIGN.md): finite sums, lists and ordered folds, with no implementation in this lane.

## Controlled-English repairs (2.8)

Two independent searches of the ladder (S5 Problem 2, 2026-11-18) found texts that parse back to a different
meaning, texts shared by two meanings, a crash and an unreasoned budget. The ladder now keeps these rules; each
has a test in `integrations/zal/test_ladder_cnl_repairs.py` and a planted defect in
`tools/check_ladder_cnl_defects.py`.

1. **An idiom keeps the binder's domain.** "Every selected member is red." is used only when the bound variable
   ranges over the domain the noun "selected member" is declared on. Over another domain the explicit binder is
   rendered: `forall v0 in E: P(v0) => Q(v0)` reads "For every guest v0, if v0 is selected, then v0 is red." The
   same rule holds for "no ...", "for every ... v", "there exists a ... v", the owner's existential and the
   question's search task.
2. **A zero-argument state function keeps before and after.** `g()` reads "level before the step" and `g'()`
   "level after the step"; the formal rung reads "g prime of no arguments", as the temporal theory already did.
3. **Names and templates are admitted before use.** A bound variable spelled like the one-word noun of a
   zero-argument function (`forall total in N: total = 1` beside `total()` read "total") is refused by name. A
   clause with the words of a built-in operator ("{0} is at most {1}") is refused at context load, as is a clause
   whose slots are not `{0}` to `{k-1}` once each, or a template with a format spec or a literal brace. A word that
   is not all lower case keeps its case at the start of a sentence ("zUSD supply equals 1.").
4. **Templates are total and slot-safe.** Subject-eliding idioms ("every ... is", "no ...", "there exists ... that
   ...") apply only to a clause that starts with its subject slot and a space; "{0}'s balance is positive" falls
   back to the explicit binder. A template that cannot be filled is the named refusal `template-slot`, never an
   `IndexError`.
5. **Questions.** The frame follows the folded clause: a definition that folds a whole existential reads "Is it true
   that the puzzle is solvable?" with its witness task. `exists1` stays one node in the counterexample task ("not
   (there exists exactly one ...)"), so the question grows by a constant number of tokens per nesting level instead
   of doubling.
6. **Budgets.** `ladder.LIMITS` records the operation, unit, basis and reason of `MAX_TEXT`, `MAX_TOKENS`,
   `MAX_NODES`, `MAX_DEPTH` and `EARLEY_MAX_ITEMS`; `ladder.limits(...)` lets a caller set its own values behind a
   fail-closed check; a stop is `UNKNOWN` and names its limit and value. Measurements: [LIMITS.md](LIMITS.md).

Finite checked up to the stated sizes only. On a two-domain context with a noun predicate, a plain predicate and a
zero-argument state function, every closed tree up to 5 nodes (10,140 trees) renders on all seven rungs and parses
back to its own normal form (70,980 round trips); up to 6 nodes (101,848 trees) the same holds on the intuitive,
plain and question rungs (309,704 round trips), which covers the minimal drifting tree of 6 nodes. Up to 4 nodes,
2,468 of 7,280 round trips failed before the repair (2,420 ambiguous, 48 without an inverse). The 7-node drifting
idioms are pinned by tests. Every shipped statement keeps its rendering on every rung. In the existing exhaustive and random
enumerations, only question texts that contain `exists1` change (3,320 texts, repair 5).

