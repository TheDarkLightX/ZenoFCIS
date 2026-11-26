# Legacy ZAL model-work bound

The reference dimensions come from the pre-budget baseline `99152ced`.
Unless a reference names another revision or links to a file, derivation
line numbers refer to round 4 at `80d5a01e`. The direct charge inventory
gives the current checker source pins and line numbers. All costs are calls
to the model-work meter. The separately versioned
native, relation, traversal, evidence, finite-expression and observation meters
have their own units and admission. The bound is for the old model dimensions
at the documented route entry points. A manifest route also needs its own
input size limit to bound how often it can process a model.

`python3 -B docs/zal/work_bound.py` from the repository root evaluates the
route table with exact integers. The largest row is the default.

**Bounded.** This is a source derivation for counted visits under the former
plain profile-2/3 dimensions and the route scopes below. It was finite
checked for width draws of one two-state template, plus the reviewer pair.
The template has two events and no context. The 24 draws (12 per profile,
seed 20261124) exercise widths 1 to 4 across safety, temporal, export and
deterministic range cases. The game and symmetry terms that set the default
rest on the source argument below (**Bounded**). The arithmetic is
**Exact**. Work counts are independent of elapsed time and memory.

## Reference dimensions

| Symbol | Old ceiling or definition |
| --- | --- |
| C | Configurations, at most 4,096 |
| T | Input tuples, at most 16,384 |
| E | Events, at most eight. Control states are also at most eight |
| K | Fresh context valuations, including integer inputs |
| D | E × K, outgoing slots per configuration, so C × D = T |
| K, C | K = 2^facts × product of input widths. C = states × product of variable widths |
| R | 32 rules |
| V | Four state variables. Profile 2 has at most two integer inputs and profile 3 at most three |
| Range | Each axis contains at most 64 values. Both endpoints lie in −32,767 through 32,767 |
| S | 96 statements. Source and each canonical rendering are at most 65,536 bytes under the legacy reader |
| F | 128 canonical nodes per guard, update term, invariant, requirement, assumption or temporal property. Each recurring game goal receives its own ceiling |
| I, H, A | Eight invariants, eight requirements and four fairness assumptions |
| P, J, G | Eight combined temporal and game properties, at most four games, at most four recurring goals per game |
| B, L | 64 steps per deadline and 64 user replay steps |
| Sym | Four symmetry generators |
| U | V × F, one full update sequence. Profile 2 atomic updates are cheaper |
| Q | At most eight unresolved obligations. They produce status and text, with no model-work visits |
| Native | 64 nodes for game table export. The two in-process game solvers during ordinary check have no such cap |

The caps occur in baseline `behavior2.py:29–37, 504–508, 915–1087,
1196–1197, 2535–2538`, `finite_resources.py` for the source reader and
control-state/event counts, and `symmetry2.py` for the generator count.
The legacy parser accepts narrower types and depth constraints than this
arithmetic uses. Because all axes are nonempty, K ≤ T and D ≤ T. The
product identities matter even when several axes are singletons.

## Primitive charges

| Charge site at 80d5a01e | Maximum visits |
| --- | --- |
| `behavior2.py:1287,1304,1007` parse, statement scan and validation | A successful parse spends S + 2. A partial parse spends at most this much on old-sized text. Direct IR validation spends one. |
| `behavior2.py:884–905` values, configurations, contexts, domain | One per configuration, one per context, one per input tuple for an outer enumeration. A complete domain visit is at most C + 2T, including the context pool. Rebuilding just pools costs at most C + T. |
| `behavior2.py:671,687` `value_of` and `holds` | One per visited AST node. Compound expressions visit each operand at most once per invocation. Comparisons hand each arithmetic subtree to `value_of`. |
| `behavior2.py:929–935,947–959` outcome and settlement | One outcome charge, at most R × F guard visits, and at most U update visits for an ordinary outcome. Define O = 1 + RF + U. Overlap itself performs no settlement. A caller that independently settles all enabled rules can spend up to Z = 1 + RF + RU in total. |
| `behavior2.py:719–741` truth tree | A tree calls the evaluator on each rooted subtree. Each AST node belongs to at most 24 such subtrees, from the IR depth ceiling. Each truth tree costs at most 24F. |
| `behavior2.py:1432–1446` graph pools and raw rows | At most C + T for pools, plus T slots charged by `items` and T outcomes. |
| `behavior2.py:1461,1472,1479` reachability, trace and reachable steps | A BFS examines each reachable row at most once, at most T charges. A BFS-parent trace has fewer than C links. A complete reachable-step scan costs at most T. |
| `table_export.py:75–95` raw rows | One full domain visit, one extra model-work spend per emitted row, and at most two outcomes per row. The second outcome comes from `decide`. Profile 1 charges at most once per emitted row. The optional row meter at lines 76 and 91 also charges but it retains its own legacy unit. |
| `model_work.py:110–131` meter helpers | `charge` and `spend` debit one. `items` debits once per yielded item. Entering a work scope, inheriting a meter and checking a budget add no units. |

## Ordinary checker and temporal objectives

`behavior2.py:2304–2346` evaluates I invariants on the C configurations.
The determinacy pass scans all T raw rows even after the first overlap.
Existence can settle all R enabled rules at each considered row. Rendering
the first overlap and first existence witness can each settle R rules
again. This path ends at line 2350 after at most
`C+T + (1+Z)T + CIF + 2RU`.

With no overlap, lines 2354–2399 do one reachability pass, I invariant
checks per reachable configuration and per admissible accept, and two
passes per requirement. The reachable pass charges an additional row
visit. Counting the initial admissibility pass, the laws cost
`(2C+T)IF + H T(1+2F)`. One witness trace and a truth tree cost at
most `C + 24F`. The final rule reachability report visits at most T
more steps. Add `C+T + T(1+O) + T` for pools, raw rows and BFS.

For deterministic range refusal, the [current checker](../../integrations/zal/behavior2.py#L2331) records the
first admissible trap as a one-rule existence witness. The raw outcome
already settled the rule. Rendering the witness settles it once more,
costing at most U. The overlap path already includes both of its possible
witness settlements in 2RU. Deterministic range refusal returns before
success advisories, so the calculator takes the larger of those addends.

The [final check result](../../integrations/zal/behavior2.py#L2511) calls `_advisories`. Its budget is
separate from ordinary claim checks and the final unreachable-rule scan.

| Advisory source in `behavior2.py` | Count bound | Units at reference caps |
| --- | --- | ---: |
| [Invariant tautology](../../integrations/zal/behavior2.py#L2536) | I × C × (1 + F), a configuration visit and predicate evaluation per row | 4,227,072 |
| [Implication premise](../../integrations/zal/behavior2.py#L2540) | H × T × F, up to T evaluations over the already-collected admitted steps | 16,777,216 |
| [Nontrivial temporal trigger](../../integrations/zal/behavior2.py#L2544) | P × T × (1 + F), a reachable step visit and trigger evaluation per row | 16,908,288 |
| [Absence of fair execution](../../integrations/zal/behavior2.py#L2550) | One additional `S_fair` when at least one liveness property and a fairness declaration exist | 16,838,656 |

The sum is 54,751,232 units. Export inherits the invariant and premise
terms (21,004,288 units) through `factory.py:339–361`. Its safety-only
properties have no temporal trigger, and factory lowering refuses fairness
and liveness before checking. The factory route envelope still selects
the larger overlap branch when taking the maximum.

Each ordinary property is checked once. `property_shape`
(`behavior2.py:583–616`) has a trigger and up to two step predicates.
A synthesized `never` negation replaces its temporal wrapper within F.
The following bounds apply per property, excluding the graph build.

| Property and lines at `80d5a01e` | Bound |
| --- | --- |
| Safety, 2163–2167 | T(1+F) + C for the reachable scan, predicate and possible trace |
| Next, 2168–2177 | T(1+F+TF) + C. At most T triggers and at most D ≤ T rows of the successor per trigger. An initial next can attain T² pairs when C = 1. |
| Bounded response, 2178–2192 | T(1+(B+2)F) + C + BTF. B avoidance passes each visit ≤T steps, as do trigger and failing witness searches. There is only one reconstructed witness with ≤B further searches. |
| Fair eventuality / until, 2193–2242 | Two fair-cycle scans, two predecessor passes, one trigger construction, at most two shortest-path queries and one parent trace per trigger, and one complete lasso reconstruction. Details below. |

For `_shortest_path` at lines 2065–2082, each configuration is queued
once and each of its slots is visited at most once, including labels of
up to 2F for `waiting`. Bound one query by `S_path = C + (1+2F)T`.
Lines 2088, 2097 and 2100 charge Tarjan roots, descent/finish iterations
and successor edges. Each configuration is discovered once, so these
visits cost at most 3C + T. Lines 2132 and 2135 scan slots for both
successor and component-member lists. The two allowed labels and A
fairness labels cost at most `(4+A)FT`. One fair-cycle call thus costs
`S_fair = 3C + (3+(4+A)F)T`. The predecessor construction and queue
at 2201 and 2204 charge at most 2T in total. The exit test at 2220 can
evaluate two labels per row. The remaining trigger, goal and hold
evaluations including the final exit step fit `T(1+5F)`. The trigger
path scans contribute `T(C+2S_path)`.
A lasso at 2146–2156 and 2209–2218 uses at most A + 2 shortest-path
queries. It scans at most T slots to find each fairness target and
another T to select the fairness step. These trigger/hold/goal/fairness
formula visits cost at most `2 A T 3 F`. A liveness property is
therefore bounded by
`2S_fair + 2T + T(1+5F+C+2S_path) + (A+2)S_path + 6ATF`.

Check stories narrate ordinary counterexamples. An ordinary
counterexample stops the check before game solving. In
`explain2.py:481,505–571,724–731` narration independently verifies
steps and predicates. A prefix/cycle has at most `(A+4)C+B` rows
from the trace and the shortest paths. For W rows, allow
`(W+R+2)O + (2W²+6W+I+A)F` for replay, prefixed trigger search,
the narrative verifier and overlap checks. An explicit trace story
uses at most three outcome visits for each of L inputs.

## Symmetry

For each generator `symmetry2.py:217–233,159–174` enumerates the full
domain and evaluates both outcomes, including all enabled rule updates
in each overlap. Cost per generator is at most `C+2T + 2ZT`.
At `symmetry2.py:185–205,245–263`, invariants, requirements and
fairness each yield one predicate, temporal properties at most three,
and a game up to G. The greatest combined predicate count is
`I+H+A+3(P-J)+GJ = 48`. Each predicate costs a domain enumeration
and at most `2T(O+F)` for an outcome and label on each side. Invariants
and game goals also check full configurations, at most
`(I+GJ)C(1+2F)`. Player ownership comparison has no model-work charge.
It can debit a separate legacy meter passed by another route.

At `symmetry2.py:300–334` an extra graph constructs its pools,
the outer loop visits C configurations, and BFS visits each of the
Sym generator actions once per configuration. Full and quotient
reachability, representative edge copies and the full diagnostic scan
cost at most three additional T passes beyond the ordinary graph
cost. Add `C+T + (Sym+1)C + 3T` beyond the ordinary checker.
Claims checked on the full graph still visit at most all T slots.

## Games

In `behavior2.py:1499–1526` the only direct graph-build charge is one
per reachable configuration. Fresh context can add one intermediate
node per event for each forcing-player configuration. This works
even for one declared context value. With N nodes and M edge slots,
use N ≤ C + ⌊7T/8⌋ = 18,432 and M ≤ 2T = 32,768 under the old caps.
Each player owns a nonempty disjoint set of control states, and ownership
covers all states. Each control state has the same variable product.
With at most eight states the forcing player therefore owns at most
7/8 of the declared configurations. Only those can add one context node
per event, and C×E ≤ T. Slots include repeated successors. `_configuration_holds` returns false without evaluation
on intermediate nodes. Lines 1529–1571 and 2420–2434 spend at most
`C[1 + (G+A+1)F]` in graph construction and labelling, including the
repeat label for an `always` game. Row replacement preserves the edge
upper bound.

**Fixed point.** At lines 1580–1590 a predecessor query costs N+M
and each outer iteration has an extra unit. For fixed enclosing
arguments, the inner greatest fixed point is descending and the middle
least fixed point is ascending. The predecessor operator and all set
combinations are monotone. Starting the outer greatest fixed point
at all nodes also gives a descending chain. A monotone chain of subsets
can have at most N strict changes and one final equal scan. Thus one
game at lines 1589–1627 costs at most
`(N+1)[1+(N+M)(1+G(N+1)(1+A(N+1)))]`.
The same subroutine is used by game table export after the native node-limit
check at lines 2020–2024 (round-4 lines). The exporter reads the stabilization dimensions.

**Parity.** At lines 1645–1656 product construction charges N original
nodes, Kp = A×G×N product nodes, and Mp = A×G×M successor slots.
Priorities are exactly from {0,1,2}. At lines 1662–1663 each attractor
visit tests at most j nodes and Mp edges in a j-node subgame. Both
attractors start from nonempty targets. There can be at most j−1 scans
over a nonempty unreached part, since each scan either adds a node or
ends the computation. Bound the local cost of a nonempty recursive
call by `L(j)=1+2(j-1)(j+Mp)` including the line 1672 charge.
An empty call charges one. A single priority case costs at most two
units because every node is already targeted and the first recursive
call is empty. For p=2 or 3 distinct priorities the first call removes
at least one node and all max-priority nodes. If the second call occurs,
its first attractor removes at least one node. The upper recurrence is
`D_p(j) = L(j) + D_(p-1)(j-1) + D_p(j-1)`, with
`D_p(0)=1`, `D_1(j)≤2` as an upper recurrence. Let
`V(j)=2(Mp+2) choose(j,2)+4 choose(j,3)`.
Summing `2(j-1)(j+Mp)` over the prefix gives V. Therefore
`D_3(j)≤1+2j+3 choose(j,2)+V(j)+2(Mp+2) choose(j,3)+4 choose(j,4)`.
Add N+Kp+Mp once for construction.

**Deadline.** At lines 1834–1843 each of B iterations spends at most
C+M on complete configurations and their two-layer successors.
Lines 1875–1888 build two copies using at most 2N+M charges per
iteration. Each attractor at 1858–1862 visits at most 2N nodes and
M+N edges per pass and takes at most 2N+1 passes. Add C(1+F)
for game-graph construction and predicate evaluation.

The maximum permits up to four games and at most eight claims total.
Replacing one ordinary property bound by the greatest game bound charges
the combined property allowance once. Games dominate the default. The geometry tightening more than covers
the advisory and witness omissions. The old default was large enough,
with 9,317,455,840,733,324,668,928 units of slack above the revised
envelope. The replacement selects the revised maximum
22,993,671,244,947,225,418,858. The caps and these allowances place a
bound on visits. Latency and memory have separate constraints.

## Routing and composition

`work_bound.py` sums these costs. The expressions below specify which
components are repeated in one invocation and which independent admission
limits are used. Counted calls made without a parent meter can only reduce
the greatest single-meter obligation.

| Route and call sites at `80d5a01e` | Account in one invocation |
| --- | --- |
| `run.py:259–284` render, legend, instantiate; `param_templates.py:96–103,110–172`; `loop_coverage.py:285–292,450–451` | One model parse for render/legend. Template parsing validates one lower-bound concrete instance and instantiate validates one requested instance. Coverage loads at most two copies for proposals and idioms. Other formula decoding and rendering has no meter charges. |
| Explain and what-if, `behavior2.py:2734–2788`, `explain2.py:246–262` | One outcome, up to R guard truth trees and R update sequences, requirement values and trees, and three invariant sets. What-if uses two explanations. |
| Why-not, `explain2.py:80–97,165–205` | One input plus a complete domain and a BFS with at most T outcomes each. The BFS fills one extra context pool. Witness admissibility costs at most TIF and the producing-rule list costs RF. |
| Trace suite, `behavior2.py:2645–2730`, `explain2.py:736–746` | Each explicit trace is bounded by L old steps. The trace judgment replays twice with two outcomes per step each time. A finite-word until can evaluate two predicates over pairs of suffix positions. All possible start positions, including the repeated never scan, cost at most 2PL³F. |
| Diff and conversion, `behavior2.py:2549–2637`, `run.py:294–307` | At most two whole-domain comparisons, with at most two outcomes per row and at most one additional parse of the profile-1 lift. |
| Lower, export, app-profile, qualify and ordinary refinement, `factory.py:105–109,339–358,473–513,568–592,613–651` | Check once and only safety properties. The lowering scans one domain and can evaluate invariants up to TIF. Safety replay, examples, accepted journey selection and rejected-action selection cost at most 4T outcomes plus T safety checks per property. The journey visits each configuration once, with at most 3C+1 further outcomes. Context pooling adds at most T. Native subprocesses have independent checks and meters. `app_profile.py:168–225` binds a single lowering. |
| Effect app, `app_effects.py:28–100,133–189` | App lowering plus one parse, a domain enumeration, invariant filtering and one additional interpreted outcome per row. All sent-term occurrences are bounded by the finite source bytes, so their per-row AST cost is at most 65,536. |
| Native lift or lift replay, `lift.py:135–155,194–211,214–260,272–291` | Parse and ordinary check of the generated model, whose generated claims are invariants and requirements. Then scan one law-correspondence domain. Each row accounts for one outcome, two invariant values per invariant, and H requirement values. Native checks use their own allowance. |
| Game export, `behavior2.py:1997–2024,1911–1912,1978` | One graph build and exploration, C game-label visits per formula, then either one native-sized (≤64 nodes) fixed point or another context pool and at most B table layers for the deadline form. |
| Table and provenance, `table_export.py:55–156,159–181` | Raw table as above, or one lowering for a factory export. Relation provenance can regenerate two tables. Table limits and semantic expression proof work are separate. Abstract problem-card statements use that finite-expression meter. |
| Finite-machine lenses and simulation, `finite_machine.py:73–111`, `machine_lenses.py:163–173,281–314,334–368`, `simulation.py:63–95,231–240,300–332`, `finite_routes.py:214–248` | Lens checks regenerate an application and build one more table for the audit. A symmetry lens can run symmetry obligations once on construction and once on audit. Simulation builds two tables. Tree paths and verification charges use legacy traversal meters. Four times the raw-table, symmetry/orbit and lowering envelope covers these compositions, including relation provenance and lens discovery/verification. Lens and simulation candidate lists can repeat the gate at most once per entry of a 2,000,000-byte exchange document. |
| Observations and observation diagrams, `observations.py:90–114,124–194`, `observation_game.py:183–193,346–375`, `observation_diagrams.py:225–385` | The ordinary observation adapter admits context-free, state-only machines, checks symmetry and precomputes one decision per state and event. Compiled arena closure uses an independent counter and the precomputed decisions. The diagrams and verification paths can rebuild this work. |
| Relational observation, `relational_observation.py:137–284` | Up to C roots and C² paired states. Each pair has at most D² coupled letters because secret contexts are paired and public inputs/events shared. Thus at most T² paired edges regardless of the caller's edge limit. Each takes two outcomes and two sets of invariant checks, plus CIF on roots. Allow a full regeneration when drawing diagrams. |
| Typed and program synthesis, `typed2.py:169–242,361–387`, `program_synthesis.py:197–229` | Typed elaboration builds one finite carrier for ordinary check and explanation. Synthesis refuses games, temporal properties, invariants and width beyond its single saved event shape before checking the reference. Then it interprets the fixed-event rows once. |
| Shift concrete, value, candidate and replay, `shift_check.py:95–121,240–336`, `shift_verdict.py:293–333,1024–1165,1331–1395`, `shift_value_cost.py:216–244` | A raw endpoint takes a raw table plus up to CIF invariant work. An export endpoint regenerates one lowering. Two endpoints per check, or four endpoint interpretations for a value job with a passing shift. A candidate manifest has at most one entry per exchange byte. A measured value child uses checked finite expressions and has no model interpretation. |
| Shift family and search, `shift_verdict.py:245–271,391–446,548–565,568–620`, `shift_search.py:485–625` | Family checks bind a fresh endpoint meter at `shift_check.statement`. Standalone admission and preflight can parse more than one concrete instance over the life of a command, each scoped to one parse. Search and legacy verification allowances stay separate. |
| Terminal, MCP and staged review, `terminal.py:118–123,202,534–546`, `mcp.py:199–200,257,301`, `extended_review.py:84–91,125–134` | Service handling may reparse one machine, check it, or narrate it. Staging binds an explicit document allowance when supplied. Each individual check/inspection has the same bound as the route it calls. |
| `zal 3 choice;`, ladder games, proof and native game/relational tools | Independent formats and admission. Carrier parsing and plain-machine adapters are covered above when they take a legacy profile-2/3 machine. The choice graph, its alternative count and its staged support do not follow from the two plain-profile caps. |

## Route table

Each number is an exact evaluation of the corresponding source
expression and its stated route envelope.

| Route | Round 5 units | Round 6 units |
| --- | ---: | ---: |
| check, typed check, staged machine review and check story | 32,311,127,085,680,550,087,786 | 22,993,671,244,947,225,418,858 |
| plain check without games | 1,139,105,795,170 | 1,139,160,546,402 |
| lower, export, ordinary qualify and refine-check | 33,327,612,515 | 33,327,612,515 |
| export-game | 144,901,092,835 | 144,901,092,835 |
| parse, render, legend, instantiate, coverage | 196 | 196 |
| explain and what-if | 296,134 | 296,134 |
| why-not | 167,866,979 | 167,866,979 |
| trace replay and finite trace properties | 538,050,914 | 538,050,914 |
| diff, convert, decisions, lift, app lowering, table, lens, simulation | 264,313,572,116 | 264,313,572,116 |
| delivery effect lowering | 34,493,682,373 | 34,493,682,373 |
| lens and simulation candidate lists | 528,627,144,232,000,000 | 528,627,144,232,000,000 |
| relational observation and diagrams | 6,048,396,083,396 | 6,048,396,083,396 |
| observation game, verification and diagrams | 621,183,368 | 621,183,368 |
| program synthesis | 33,090,605,252 | 33,090,605,252 |
| shift, value and candidate manifests | 266,620,900,120,000,000 | 266,620,900,120,000,000 |
| shift family (per endpoint meter) | 33,327,612,515 | 33,327,612,515 |
| nested fixed point, one game | 7,319,510,815,794,618,369 | 5,130,786,024,457,285,633 |
| parity recursion, one game | 8,070,462,260,457,858,715,649 | 5,743,287,025,065,851,193,345 |

## Direct charge inventory

The inventory comes from parsing the repository's production Python files
and collecting direct calls to `model_work.charge`,
`model_work.spend` and `model_work.items`. The repository test rejects
aliased imports of `model_work` and direct or wildcard imports of its meter
helpers. The three forwarding/debit calls inside
`model_work.py` are listed separately. Direct `work.charge()` in
`symmetry2.py:219,250,260,269` and `table_export.py:76,91,144` takes
independent row or adapter work. The direct model debit is
`model_work.py:125`.

| Source | Lines | Bounded component |
| --- | --- | --- |
| `behavior2.py` | 1023, 1305, 1325 | Direct admission, parse entry and statements (S + 2) |
| `behavior2.py` | 687, 703 | Arithmetic and Boolean AST visits (F per formula, U per update sequence, and 24F per truth tree) in laws, advisories, witnesses and adapters |
| `behavior2.py` | 900, 912, 920 | Configuration and context pools and raw tuple enumeration (C + K + T per full domain pass). Invariant advisories pay for their own configuration visits. |
| `behavior2.py` | 945 | Outcome entry (included in O and Z) |
| `behavior2.py` | 1465, 1482, 1493, 1500 | Graph raw slots, BFS slots, trace links and reachable steps (T, T, C and T per pass). Trigger advisories pay for their own reachable pass. |
| `behavior2.py` | 1530 | Game graph configurations (C) |
| `behavior2.py` | 1601, 1602, 1603, 1610 | Fixed-point predecessor node/slot visits and outer iteration |
| `behavior2.py` | 1666, 1668, 1677, 1683, 1684, 1693 | Parity construction, attractor nodes and slots, and recursive call |
| `behavior2.py` | 1855, 1859, 1860, 1862, 1864 | Fixed deadline recurrence configurations and two-layer slots |
| `behavior2.py` | 1879, 1882, 1883, 1896, 1901, 1906 | Deadline attractor scans and layered graph construction |
| `behavior2.py` | 1999 | Native deadline table layers (B), in addition to context enumeration |
| `behavior2.py` | 2091, 2099 | Path search nodes and slots (S_path) |
| `behavior2.py` | 2109, 2118, 2121, 2153, 2156 | Tarjan roots, iterations and children, and fair-component passes (S_fair). This includes the extra advisory invocation. |
| `behavior2.py` | 2222, 2225 | Liveness predecessor construction and traversal (2T) |
| `symmetry2.py` | 307, 322, 334 | Orbit roots, generator applications and edge copies |
| `table_export.py` | 77, 92 | Once per raw table row in either profile, independent of the optional row meter |
| `model_work.py` | 119, 125, 134 | `charge` and `items` forward to `spend`, which debits one unit |

Source SHA-256 pins for those line numbers:

- `behavior2.py` `f6e6de1cb93e0efb59758324179cdd5e2043a18c49f811756bf9720e2515331f`
- `symmetry2.py` `b4f5ff62960fc21ca4e9951930455a02d9c2ca24a1f8d39b2126947d9946c6c2`
- `table_export.py` `ee693691bb23a8438c1975b8682295e6dadde9e42df43fdbced314bbf145e958`
- `model_work.py` `bd28ed8e8862310fb6c8e19e9435199694586d934ec0738d7a94fc271bf9395a`

## Evidence

A structural lower bound follows from a single-state rejecting machine with one event and 16,384
contexts, eight initial `next` objectives and a true 127-node goal in
each. Two 64-value integer inputs times two Boolean facts give exactly
16,384 contexts within both profiles' input counts. Each of the 16,384
initial trigger slots scans all 16,384 successor slots. These goal visits
alone spend `8 × 127 × 16,384² = 272,730,423,296` work units.
This finite geometry is independent of the upper-bound slack in the game
solvers. The generated rejecting machine in the review spent 9 units without
an invariant and 16 with `invariant tautology: true;`. Ordinary invariant
evaluations account for three units, two declared and one reachable.
Advisories account for four units, two enumerations and two evaluations. The finite
differential observed all five additional classes and no overshoots
against their separate calculator terms.

### Memory floor for a recurring game

The generated game measured in round 5 has 4,096
declared configurations and 8,192 input tuples. Its reachable arena
has a chain of 2,048 configurations and one permanently winning
configuration. The initial player can take `leave` to the winning
configuration. Both events advance the noninitial chain, with a
self-loop at its final configuration. Its four recurring goals are true
in the winning configuration and at chain indices 1,024 through 2,046.

In `_fixed_point_strata`, fairness defaults to true and the inner
update computes the union of the current goal seeds and predecessors
of the current middle set. Each outer iteration removes the current
last chain element from the next outer set. For the first 512 outer
iterations, each middle fixed point begins with at least 512 goal
seeds. Each middle step then adds the next predecessor in the
length-1,023 lower chain. `_fixed_point_strata` retains an independent
`frozenset` of each middle step, per goal and per outer iteration.
At eight bytes for even a single pointer
per membership on this 64-bit interpreter, the retained prefixes
alone need

```
512 * 4 * sum(512 + i for i in range(1, 1024)) * 8
= 17,163,091,968 bytes
```

That exceeds the 15 GiB cgroup maximum before hash slots, spare
capacity, objects and other interpreter memory. The 64-configuration
version exhibits the same retained chain structure and completes
the byte comparison. Ordinary checks use the final winner set. The
native exporter uses stabilization dimensions and enforces the native node limit.

**Bounded measurement.** On 2026-11-24, CPU 26 of an AMD Ryzen
Threadripper 1950X with Python 3.12.3, the round-5 run used
`/usr/bin/time -v prlimit --as=12884901888 python3 -B integrations/zal/run.py check GAME.zal`.
It peaked at 12,570,724 KiB RSS and returned `UNKNOWN`,
`model-memory-exhausted`, exit 2, at 1,892,784,439 units. The same
retention behavior is present in this checker.
