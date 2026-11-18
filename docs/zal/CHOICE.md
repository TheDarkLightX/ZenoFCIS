# Finite any: declared choice in ZAL (`zal/finite-fsm-choice/1`)

Some intent allows more than one decision for one input: place a deposit in any vault with room, clear at any
price in the crossing interval, return any valid completion. Forcing one answer adds a tie-break the person never
stated. This opt-in profile states the freedom as a **declared choice move**: at a rule outcome, a named chooser
takes exactly one decision from the finite set a predicate allows, each time the site is reached.

A person who writes an auction says "the system may clear at any price between the ask and the bid". In this
profile that sentence becomes a site whose allowed set is checked to be nonempty, whose every member is checked
against every law, and whose tie-break is a separate, named policy that an application must pin.

The profile is experimental. Every verdict is finite checked on the declared domain, never proved.

## Selecting the profile

The header `zal 3 choice;` (controlled English: `ZAL version 3 with choice.`) selects it. Everything else is
profile 3. Statements without this header keep their exact bytes, identity and check output: the profile lives in
`integrations/zal/choice.py` and `choice_surfaces.py`, outside the hashed checker closure of `workflow.py`, and
`test_choice.LegacyBytesTests` pins the checker identity and seven legacy check outputs. The legacy parsers refuse
the choice header, so old tools fail closed.

## The construct

| Form | Symbolic | Controlled English |
|---|---|---|
| Catalog | `catalog quotes: quote;` | `Catalog quotes: each decision is one quote.` |
| Decision | `decision q1 in quotes: accept cleared, paid = 1;` | `Decision q1 in quotes: move to cleared with paid set to 1.` |
| Whole-decision site | `rule clear: open + settle [ask <= bid] -> any[system] d in quotes where ask <= paid' & paid' <= bid;` | `Rule clear: when the state is open and the event is settle, if ask is at most bid, the system chooses any one quote d such that (ask is at most paid after this event and paid after this event is at most bid).` |
| Single-field shorthand | `rule clear: ... -> any[system] price in 0..=2 where ask <= price & price <= bid: accept cleared, paid = price;` | `..., the system chooses any one price from 0 to 2 such that ...; then move to cleared with paid set to price.` |
| Run-fixed choice | `initially any[system] side in 0..=1 where true;` | `Initially, the system chooses any one side from 0 to 1 such that true, to keep for this run.` |
| Policy (not meaning) | `policy lowest for clear: first;` (`last`, `least`, `greatest`, `value TERM`) | `Policy lowest for clear: take the first allowed decision.` |
| Secret (two-run law) | `secret leak_free: hides h;` | `Secret leak_free: the input h is hidden from every observer.` |

- **Allowed set.** A(x) is the set of full decisions (class, reason, successor control state and variables, and
  the chosen value when the site says `returned`) of the candidates whose `where` predicate holds at x. In the
  whole-decision form the predicate reads the decision's fields as primed names (`paid'`, `state'`, `accepted`).
  The shorthand is the catalog `{OUTCOME[v] | v in L..=H}` with `G[v]`, and has the same relation key.
- **Chooser.** `system` (any allowed decision may occur; laws must hold for each), `caller` (the request carries
  the choice; every allowed one is honoured), or a declared game player. Chooser, site and lifetime are stored in
  the parsed model and are part of the relation key.
- **Lifetime from position.** At a rule outcome the choice is fresh on each activation; `initially any` fixes one
  value for the run.
- **Flags.** `, mixed` lets one input allow both an accept and a reject; `, returned` (shorthand) makes the chosen
  value part of the public decision.
- **Refused by name** (`ChoiceRefusal.code`): `choice-bare-any`, `choice-missing-chooser`,
  `choice-per-input-fixed` (same request, same answer has no check yet), `choice-without-site` (a choice in a
  law, guard or formula), `choice-unbounded` (⊛ / `any_unbounded`: unbounded choice needs a proof route),
  `choice-unknown-chooser`, `choice-policy-unknown-site`. The controlled-English ladder refuses the same two
  spellings by name (`unbounded-choice`), reads them from equal constants, and admits a declared choice clause
  ("{0} may choose any vault") only where it is asserted ([ladder guide](ladder/README.md#free-choice-and-lexicon-admission-28)).

## The checks

`python3 -B integrations/zal/choice.py check FILE [--policy NAME]` prints the report; exit 0 is pass-with-scope,
1 a counterexample, 2 a refusal. A missing or unreadable FILE is the refusal `choice-source-unreadable` with its path, on
every subcommand (`check`, `diff`, `lower`). Every report carries `obligations` (`zal/choice-obligations/1`).

| Check | Obligation | Witness |
|---|---|---|
| M1 determinacy | outside a declared choice at most one rule or site is enabled (RW2's rule; equal outputs still overlap) | the input and each competitor's decision |
| M2 existence | an enabled site has a nonempty allowed set; no allowed candidate leaves its range; the default never fills an empty choice | site, input, candidates tried |
| M3 class | one business class per allowed set unless `mixed` | one accept and one reject |
| M4 robustness | invariants, requirements, temporal properties and games hold on every run (fresh) or for every allowed initial value (`initially any`); a game choice belongs to the forcing player only when it is the chooser | the run with each choice marked, or the losing choice functions |
| M5 composition | `choice.compose(S, T, event=E)`: every accepted intermediate decision has a rule-decided continuation and T's requirements hold on it | the intermediate answer |
| M6 diff | `choice.py diff OLD NEW`: relation narrowed or widened (added and removed decisions per input), interface (site, chooser, lifetime), policy (changed selected rows), laws | each changed row |
| M7 lowering | the named selector is total on active admissible inputs, stays in A(x), and the lowered dispatcher returns exactly that decision | input, selected value, allowed set |
| M8 replay | `choice.replay(model, receipt, table)`: pins, historical membership, regeneration with the pinned selector, re-dispatch | stored and regenerated values |
| M9 two runs | for each secret input, equal public inputs give the same set of public decisions, on the statement and again on the selector (one step) | the two observation sets |

M4 reuses behavior2's temporal checker (`_check_property`) and both game solvers (fixed point and parity) on a
graph whose edges are exactly the allowed decisions. The fixtures in `examples/choice/` reproduce the hub deadline
(`hub_fresh.zal` fails on the run hub, left, hub, right; `hub_initially.zal` and each fixed policy pass) and the
recurrence game (`game_fresh.zal` wins; `game_initially.zal` loses for each value).

Cost: one enumeration of the declared domain with |X| guard evaluations and at most |X| · |D| candidate
evaluations (|D| ≤ the profile's integer range cap, reused), then the existing graph and game work on at most that
many edges; `initially any` repeats the run work once per allowed value.

## Surfaces

`choice_surfaces.render_surfaces(model, site, **x)` gives four surfaces of one site; `parse_surface` reads each
back through `ladder.earley` and the ladder's own formula grammar to the tagged relation (site, chooser, lifetime,
input, set of full decisions), evaluating the parsed predicate once per candidate with `ladder.evaluate`.

```text
clear → ⋔[system] d ∈ Quotes | ask(x) ≤ paid(d) ∧ paid(d) ≤ bid(x)
clear -> any[system] d in Quotes where ask(x) <= paid(d) and paid(d) <= bid(x)
At clear, the system chooses any one quote d such that ask of x is at most paid of d and paid of d is at most bid of x.
x → [clear | system | each activation]
  ├→ q1
  └→ q2
```

The fan is read with its machine-readable rows; a visible edge without a row, or a row without an edge, is refused
(`diagram-row-mismatch`). ⋔ (`CHOICE_GLYPH`) is one constant; ⋔ is finite any (owner, 2026-11-18). The verb follows
the chooser (lead default accepted by the owner, 2026-11-18): the caller "may choose any one" (`CALLER_PHRASE`, a
permission), the system and players "chooses any one" (`CHOICE_PHRASE`, a value is taken), in the source sentence and
in the choice surfaces; each parses back, and a sentence with the other verb is refused as `choice-verb`.
Legend: one allowed decision is taken each time the site is reached; at least one must be allowed; every law must
hold for each.

## Lowering, receipts and replay

`choice.lower(model, policy=NAME)` turns each site into a checked command field `choice_SITE` and ordinary rules:
one per candidate, guarded by the site guard, the field's value and the candidate's predicate read before the step,
and `SITE_not_allowed`, which rejects with `choice_not_allowed` and keeps the state. The result is an ordinary
profile 3 statement that passes RW2, and `factory.lower_machine` lowers it with the choice field bound to the
command root (`zal/factory-source-map/3`): `field 166 101 input_choice_clear`, `reason 200
refused_choice_not_allowed`. `zal-choice-policy.json` pins the statement revision, the lowered revision, each
selector's revision, its table and digest. A system site needs one named policy (`choice-policy-missing`), chosen
per site: `{site: name}` in the API, `--policy SITE=NAME` (once per site) on the command line. A site the caller
leaves out keeps its one declared policy; a site that declares several needs an explicit choice
(`choice-policy-ambiguous`); a name that is not one of the site's policies is refused (`choice-policy-mismatch`), as
is a site that is not a system site (`choice-policy-unknown-site`) and a mixed or repeated form (`choice-policy-form`).
The single-name form `--policy NAME` selects at the site that declares NAME (policy names are unique) and lowers
every statement with one system site byte-identically to before (`test-data/choice-policy-single-name-baseline.json`).
A caller site needs none; a player-owned site or `initially any` is refused for lowering. Lowering runs the source checks first (`check`,
M1 to M4 and M9 on the statement) and refuses a source whose check does not pass as `choice-lowering-unchecked`,
with the failed check, its kind and its witness: a policy is not meaning, so a statement whose laws fail for some
allowed decision has no contract, whichever selector would be pinned (`hub_fresh.zal` with `--policy go_left` is
refused although `check --policy go_left` passes). A source whose checks pass lowers byte-identically to before the
gate (`test-data/choice-lowering-baseline.json`).

How this fits the generated application (read from `crates/zeno-fcis-cli/contract-app/src/session.rs`): `submit`
takes the command and context numbers, the Authority publishes, the store commits the raw command and context, the
submission journal records `SEQUENCE CONTRACT_VERSION | COMMAND | CONTEXT`, and `replay_publication` recomputes the
decision from the stored raw input. The chosen value is a command number, so it is in every commit and journal
line, and exact replay is deterministic. Two gaps remain: the application has no selector hook (for a system site a
wrapper must fill the field from the pinned table before `submit`), and a selector change changes no contract byte,
so the application's lineage cannot see it; the selector is pinned only in `zal-choice-policy.json` and in
`zal/choice-receipt/1`, and M8 is run by `choice.replay` over the application's history.

## Not built

- Qualification of a lowered choice contract by the real generated application (`factory.qualify` needs a built
  `zeno-fcis` CLI and a cargo test of the generated application).
- Per-input fixed choice, unbounded any, mixed choosers across `initially any`, lowering of `initially any`.
- Deadline (`within`) games in which the forcing player owns a choice: refused by name (`choice-deadline-game`),
  because behavior2's two deadline solvers count a step through at most one context layer. Other game objectives
  use shape-general solvers and are checked.
- Multi-step two-run laws (M9 is one step).
- The controlled-English repairs of the ladder (they change `ladder.py`, which is in the hashed closure).
