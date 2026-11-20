# Checker-decided shift reasons (fix round 1)

Reasons mode preserves the judge verdict, first witnesses and verification work.
Every emitted reason passes independent admission before release. A refused
certificate is withheld and identified by ID, kind and checker refusal; admission
uses the same reporting meter. Exhaustion withholds all partial hard reasons.
Replay and the existing report/notice/first fallback remain. The golden checks
byte equality after the repository path is normalized to `<REPO>`.

Reasons mode stays opt-in. Since 2.8 a judge call with no mode runs repair mode
with K = 4 ([SHIFT_WITNESSES.md](SHIFT_WITNESSES.md), "Default mode"); the
store, its checker and its drivers name the modes they use. That edit changed
the reasons-mode build, so reasons recorded under an earlier build are out of
scope (`judge_build`), as after any edit of the judge's sources.

K1 replays an exact-candidate witness. K2 independently checks every acceptable
answer set, empty-option flag, empty intersection and nonempty deletion
intersection. K3 exhausts singleton answers and the permitted empty option.
K4 checks every point and every extendible-face blocker; all fields use exact
types or canonical comparison. Boolean aliases for integers are refused.
K4 remains inclusion-maximal, with no maximum-volume claim and no real trace
coordinate card. Its finite coordinate controls do not establish real use.

All eight scope fields remain: card identity, SHA-256, source semantics, decoder
identity including interface, ordered answer universe, required obligations,
semantic bound and actual reasons-mode build. K1/K4 also bind the candidate
digest. Both consumers check every field. Old builds are inert on open, before
consumer comparisons. The judge and admission share `admit_candidate` and
`admit_reference`, including name checks, the problem-card accepting-output
prohibition and model/export C2 or nonvacuity restrictions.

The active view keeps one K3 per exact scope and no K2 under it. Equal minimal
core input sets are deduplicated. A strict-subset minimal core would contradict
a deletion check of the larger core; strict-superset bookkeeping is removed.
Other identical records are deduplicated. Historical file lines are complete
and append-only. The producer emits one K3 per scope and no one-member core
restating an obstructed input. These are semantic reductions, not arbitrary caps.

The independent checker never **calls** producer classification, dependency
analysis, minimisation or region growth. `witnesses_at`, `permits`, intersections
and deletion checks remain. Root-form shortcuts, fixed tables and decoder
execution memos are removed. Only immutable interpretations of frozen bytes
remain prepared; reason decisions are recomputed. Shared specification functions
include finite program compilation/evaluation and meters, problem-card/ADT
interpretation, candidate/header admission, endpoint verification, model/export
interpretation/provenance, source identities, canonical numeric/JSON helpers,
scope and declared coordinate geometry. Shared transport includes
`shift_repair.exchange_text` and framing. Interpreter/scope defects remain a
correlated-failure risk; this is an engineering independence boundary.

Sessions own immutable canonical strings. No checked flag or constructor
collection can install rows. Underscore insertion methods admit independently
too. Public admission accepts reason records only; internal ordering events
have their own path. Certificate/schema/serialization refusals precede file
and authoritative-index changes. Refused public admission also restores the
Session validator's preparation and work counter. Reporting's external meter
still charges work spent on withheld reasons. Outputs are owned copies. Monkeypatching,
mutation or assignment to private fields, and arbitrary code execution are
outside the trusted-caller boundary. This API is not a Python sandbox.

New stores and reports carry full records. Legacy split context/entry files
remain readable to preserve history; there is no new split-context output or
grouped lookup index. `MAX_JSON_STRING_CHARACTERS` is defined once in core and
imported for frozen chunks and framing tests. Its value and ABI are unchanged.
First mode projects only this exact neutral core refactor to its compatibility
identity; actual loaded bytes and the builds of the other modes remain checked. Other core
bytes do not receive that compatibility projection.

From the repository root, the add/retrieve/export/prefilter commands in the
superseded reference below keep their syntax. Additional commands are:

    python3 -B integrations/zal/shift_reason_store.py session --enable-prefilter --base BASE --store STORE.jsonl --budget-work B
    python3 -B integrations/zal/shift_reason_store.py readmit --store STORE.jsonl --budget-work B
    python3 -B integrations/zal/shift_reason_store.py recover --store OLD.jsonl --output NEW.jsonl --budget-work B

`session` reads one newline-framed candidate object per request, admits the
store once and answers many candidates. Parse its individual `Refuted`, `NoHit`
or `Refused` replies. API Sessions have the same lifetime. `readmit` checks old
certificates under the current build and appends new records; old lines are
never relabelled. Soft records remain proposed and never prune or appear as
retrieved reasons. Rechecked truth is not producer authentication.

Appends are flushed and fsynced. A torn final line is refused by name as
`reason-store-torn-last-line`. Recovery validates and copies the complete-line
prefix to a fresh file without editing the old file. Historical-build rows in
that prefix remain inert. Power-loss/directory-durability and concurrent-writer
qualification are not claimed. Unauthenticated ordering events affect order
only, under `ordering_weight` / `ordering_weights`; they are not refutation counts.

Every field and the field set of an exported object are reconstructed and
compared with the admitted embedded record. A mismatch is refused by name.
Success prints the normalized object, which consumers must use.
`verdict.certificate_status` names the finite-check assertion; it replaces
`quote`, which was not an actual quotation of the named command's output.
The exact gate delivered for `nm.py add` is:

    python3 -B integrations/zal/shift_reason_check.py --negative-memory --record - --budget-work B

Feed one object on stdin, require exit 0, and consume normalized stdout. An
impossibility without `zal_record` is refused as
`negative-memory-zal-record-required`. D1 leaves wiring into `nm.py` to the
owner; that skill and archive are unchanged. Without `--negative-memory`, the
checker also checks raw hard records and returns finite-check receipts.

Statuses are 0 for completed checking/NoHit/export, 1 **only** for a checked
pre-filter Refuted reply, 2 for a named refusal (including program Fault,
malformed values and admission allowance exhaustion), and 3 for an unexpected
exception. Streaming sessions exit 0 at clean EOF; each reply carries its
outcome. External timeout/termination is not a refutation.

Repository corpus commands (apply the brief's serial machine wrapper):

    python3 -B tools/measure_shift_reasons.py --out NEW --population selected --traces TRACES --baseline BASELINE --budget-work 10000000 --cards h9
    python3 -B tools/measure_shift_reasons.py --out NEW --population all --traces TRACES --budget-work 10000000 --cards h9 --stop-after-candidates 1
    python3 -B tools/measure_shift_reasons.py --resume NEW --population all --traces TRACES --budget-work 10000000 --cards h9

TRACES is retained ME1 `logs/traces`; BASELINE is the original reason lane's
`logs/corpus`. Selected means exactly its main-table ordinals after SHA-256
verification against retained manifests. All is for the lead's later per-card
population run (D2). Existing output paths are refused. Durable candidate rows
record store byte boundaries; explicit resume preserves completed rows and
copies an uncommitted store suffix's checked prefix to another file. Source or
population changes refuse resume. Exceptions retain command, cwd and traceback.
The corpus driver runs each measured candidate through the public judge with a fresh endpoint cache. On a prefilter miss, a separate first-mode call checks the reasons-mode verdict and verification work. Its elapsed time is recorded under `audit_first_mode`.

The original paragraphs below are **superseded wherever they describe partial
export binding, quoted verdicts, earlier-refutation counts, split-context
output, root shortcuts, batch memos or the grouped lookup index**. Their finite
reason definitions, exchange bounds and no-adoption limits remain reference
material. The old archived reproduction commands are superseded by the
repository commands above. No live proposer benefit, full-population result,
owner acceptance, release readiness or adoption follows from these checks.

<details><summary>Superseded original implementation reference</summary>

Ask the existing judge for --witness-mode reasons. It keeps first mode's
witnesses, verdict, checked parts and verification work, drops diagnostic rows,
and adds evidence.reason_report. Reporting uses one separate meter capped by
the caller's verification allowance; candidate lists share that reporting
allowance. Incomplete verification or reporting exhaustion gives a named
notice with no partial hard reasons. Replay recomputes the complete evidence.

The exchange rule is report, then named notice, then the exact first-mode
result of the same run. Both result and evidence files include the existing
newline framing in the unchanged MAX_BYTES allowance. A fallback is first
evidence and replays as first. The guarantee is one-way, as in SHIFT_WITNESSES.

K1 replays a judge witness for the exact candidate. K2 is an inclusion-minimal
empty intersection of the permitted target options for a merged set of source
inputs. Every member carries its complete singleton acceptable-answer set and
whether the empty option is allowed; every one-member deletion carries its
nonempty intersection. K3 exhausts all singleton answers and the empty option
at one input. K4 grows a box from the first witness of each failed obligation
in coordinate order, lower face then upper face, repeating until no face can
grow. Every point fails that obligation; each extendible face has a passing
blocker. It is inclusion-maximal, without a maximum-volume claim.

The K2/K3 options follow SHIFT_WITNESSES's repair rules. A singleton must decode
without fault into the source universe and satisfy C1 when required. Empty is
permitted only without nonvacuity and without a source-answer/C2 obligation.
SHIFT_FIBRES's diagnostic sets always demand a source-acceptable decoded
answer and ignore the empty option. A diagnostic conflicting fibre therefore
does not automatically authorize a hard K2. With C1 and nonvacuity required
the definitions agree. No larger answer set can rescue a failed singleton
constraint, since the judge checks every member; thus these options suffice.

K4 accepts rectangular finite coordinate tuples, represented as named record
fields or fixed-length JSON arrays. Each axis follows the interpreter's declared
enumeration order, including Boolean and negative integer coordinates.
coordinate_values records that order; box intervals name their actual endpoint
values. Scalars, variable-length lists and sparse coordinate domains are refused
by name in the K4 notice. The whole feedback mode retains the judge verdict.

Run the store tool directly (run.py is part of the historical interpreter
identity and remains byte-identical):

    python3 -B integrations/zal/shift_reason_store.py add --record RECORD.json --store STORE.jsonl --budget-work B
    python3 -B integrations/zal/shift_reason_store.py retrieve --card CARD --store STORE.jsonl --budget-work B
    python3 -B integrations/zal/shift_reason_store.py export --store STORE.jsonl --budget-work B
    python3 -B integrations/zal/shift_reason_store.py prefilter --enable-prefilter --card CARD --store STORE.jsonl --budget-work B

Admission accepts one record or an object with a records list. It checks the
entire batch before appending. Export is accepted by negative-memory's nm.py
add; that helper is an inert archive and has no authority in this store.
Opening a store rechecks every current-build hard certificate. Historical
builds are retained as inert out-of-scope entries and are excluded from reason
retrieval, export and pruning. No soft record is returned as a proposer reason.
Soft records are explicitly proposed; a later certified result is a new record.

The record contains frozen endpoint source bytes, the original candidate and
a certificate. The independent checker interprets these bytes, rather than
trusting supplied answer tables. It checks core intersections and every
one-member deletion directly, exhausts obstruction options, and evaluates
every region point plus one blocker per extendible face. It never calls the
producer's bitmask classification, minimisation or region growth. Its owned
cache contains only completed immutable interpreter results keyed by all
frozen semantic bytes; callers cannot inject cached relations.

Every scope pins the source card identity and raw SHA-256, source reference
semantics, decoder identity (including interface), target answer universe in
declared order, required obligations, candidate semantic bound and judge
replay build. K1/K4 additionally require the exact candidate digest. K2
application checks that the current encoder merges the entire core into one
valid target input. K3 applies for any encoder in the same scope. Mismatches
are reported as out of scope: FIELD; history is never removed.

The pre-filter is off by default and can only refute. It checks K2/K3 in order
of earlier successful refutations, stable append order breaking ties. Hit
events are appended; their counts change work order only. They cannot create
a reason or an acceptance. A source-bound corpus differential is required
before claiming saved judge work. No live proposer improvement follows.

All returned values are owned copies. Candidate data and compiled relations
are immutable at the decision boundary; store/session scratch is exclusive
to its caller and is not a decision API input.

The feedback report and JSONL transport factor frozen context once, without
changing a logical record or its digest. On opening a store, each entry is
expanded and independently checked. Context rows alone have no reason
authority. Frozen text is chunked at the unchanged core JSON string limit.
A full-record serialization refusal is preflighted before the append too.

Completed refuted reports break work into points, options_and_obstructions,
partition_and_cores, and regions. Their sum plus
len(FAILURE_OBLIGATIONS) * (visited_inputs + 1) is witness_work. The meter
charges every option slot, actual alternative decoder term visit, partition
row, obstruction test, intersection member, deletion trial, emitted
certificate and region point scan (including scans outside a trial box).
Region domain parsing, final size scans and face-blocker searches are charged
too. Charges are logical units, as in the existing witness modes.

There are at most 2 * (N + O) records: N source inputs bounds nonempty fibres
and obstructed inputs, and O possible obligations bounds points and regions.
There is no added core-size, region-size, search-iteration or record-count
cap. Geometry terminates because every successful expansion adds a value
from a declared finite coordinate interval. Minimum cardinality and maximum
volume are not claimed. The caller controls work; MAX_BYTES and the existing
JSON structure profile control exchange.

An exported hard negative includes its original ZAL record, frozen bytes and
actual recheck allowance. Feed that exported object on standard input to:

    python3 -B integrations/zal/shift_reason_check.py --record - --budget-work B

The checker binds the exported kind, scope, certificate and quoted verdict
to the independently rechecked original. This operation changes no store.

The real trace profile exposed repeated evaluation of unused decoder arguments.
The producer alone computes conservative syntactic input dependencies and uses
them to avoid repeating a declared program on irrelevant arguments. Every
option slot is still charged. This analysis is not shared with admission.

The validator has its own narrower reductions for the language's root variable
and constant forms, independently evaluated by finite_program.evaluate. Other
programs use their full declared environment. Its batch-owned memo stores
only exact program outputs/faults and fixed-argument output tables, never an
acceptable-answer set, a fibre class, an obstruction, a core or a region.
A(x), intersections, deletion checks and failures are recomputed by its own
code. Completed semantic tables and compiled immutable contexts may remain
prepared; decoder execution scratch is released between batches. Returned
values do not expose any cache or mutable alias.

Validation snapshots its complete certificate inputs before calling semantic
evaluators. An external caller cannot replace a certificate during a callback
and have the replacement returned as checked. A planted defect and a named
ownership test cover that boundary.

The pre-filter's lookup index keeps each scope once as a group key, with only
the checked record ID, kind and certificate per entry. It does not parse a
second full answer universe for every reason before ordering them. The file
and the public validated view retain the complete records. A named test
checks that scope copies are absent from the lookup path; the scope-forgery
and earlier-hit-order tests remain in force.

Finite canonical values use the already pinned zal_notation.core._number_hooks numeric policy; the reason semantic path has no dependency on the separate json_numbers helper. NumericClosureTests plants an untracked-helper fault and checks that replay is unaffected.

</details>
