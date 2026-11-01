# Catalogue workbench (2.8 development)

The catalogue workbench is an experimental 2.8 tool for three related jobs:

- **Check bounded compositions of known algorithms.** A ZAL statement is routed to a registered finite goal. A
  bounded search enumerates typed compositions from a closed grammar, and every candidate is compared with an
  independent reference on the goal's whole finite domain. The result exports as a receipt that replays by
  rerunning the check.
- **Index what is checked.** One catalogue lists goals, composition operators, recipe examples, algorithm families,
  machine-code kernels, idioms and palettes. It stores no verdict: every listing re-establishes each entry's
  evidence and says, item by item, whether it was rechecked now, read from a record whose binding to the current
  bytes was verified now, or is only a recorded observation.
- **Measure machine kernels against the compiler.** A recorder times each checked x86 kernel against GCC's `-O2`
  code for the same expression under the frozen paired-ratio protocol, with controls that decide whether the host
  is calibrated enough to read the results at all.

It is not a released API, a general synthesis engine, a proof system or an admission authority. Every result and
index entry carries `authority: none`. Python 3.11 or newer with the standard library runs the workbench; the
machine-code, idiom and palette checks also need the hash-pinned Z3 wheel in `tools/machine_code_requirements.txt`,
and timing needs a Linux x86-64 host with GCC.

## Run it

From the repository root:

```sh
python3 -B tools/catalogue_workbench/cli.py serve --port 8765        # local web workbench on 127.0.0.1
python3 -B tools/catalogue_workbench/cli.py catalogue --summary      # counts by kind, evidence state and basis
python3 -B tools/catalogue_workbench/cli.py coverage                 # the 75-problem syllabus, problem by problem
python3 -B tools/catalogue_workbench/cli.py query --class MachineKernel --class TargetRV64I
python3 -B tools/catalogue_workbench/cli.py show --id kernel:abs-x86        # one entry, every check rerun live
python3 -B tools/catalogue_workbench/cli.py recheck --id kernel:abs-x86     # also runs it natively on x86-64
python3 -B tools/catalogue_workbench/cli.py search --goal first-original-index --receipt-out receipt.json
python3 -B tools/catalogue_workbench/cli.py replay --receipt receipt.json
python3 -B tools/catalogue_workbench/cli.py record-checks --verify          # rerun every recorded slow check
```

`--receipt-out` and `record-checks --out` refuse to replace an existing file. Exit codes follow the shared
[exit contract](CLI_REFERENCE.md#exit-codes): 0 for a positive verdict or completed query, 1 for a refutation or
replay mismatch, 2 for an incomplete search or evidence that is not established, 3 for a tool or file failure, 64
for bad usage and 65 for a refused input or stale source. A tool failure is never reported as a verdict.

The web page binds only to `127.0.0.1`, requires a per-session token for every POST, checks Host and Origin, and
serves a strict content security policy with no external scripts or fonts. It has three views: **Workbench**
(contract, result, receipts and the search-guidance comparison), **Catalogue** (counts, the syllabus coverage
matrix, filters and the index) and **Evidence** (the workload report, fixed recipe examples and the primitives of
the loaded goal). Do not expose it beyond the local machine.

The same operations are available as read-only MCP tools in the ZenoFCIS MCP server
(`integrations/mcp/zeno_fcis_synthesis.py`): `catalogue_summary`, `catalogue_coverage`, `catalogue_entry`,
`catalogue_query`, `catalogue_recheck` and `workbench_search`. Each runs the CLI above in its own process group with
a time limit; at the limit the whole group is stopped, so no check keeps running after the tool has answered.

## Authority boundaries

Each layer establishes one thing and hands on nothing more:

1. **Intent and ontology frontend.** The repository's own ZAL package (`integrations/zal/zal_notation`) parses the
   controlled-English statement, classifies it and replays the classification. The adapter binds the SHA-256 of
   every ZAL module it loaded, refuses if one changes on disk, and refuses a `zal_notation` package imported from
   anywhere else. Routing establishes which goal was requested, not that a person's unstated intent matches it, and
   never establishes behaviour. Missing facts stay unknown.
2. **Contract registry.** Each goal fixes an independent reference observation, an exhaustive finite input domain
   and a closed grammar. Ontology classes cannot add executable code or replace the reference.
3. **Typed composition.** Search states carry the structural type plus advisory facts such as sortedness,
   original-position provenance, restored query order and vertex mapping. Facts guide search; they are not proofs.
4. **Bounded search.** Every comparison arm walks the same depth-filtered grammar.
5. **Finite exclusion.** A prefix is pruned only by a certificate that covers every allowed completion with a
   replayed concrete witness. One failing plan never excludes a sibling.
6. **Whole-candidate checking.** Each surviving plan is compared case by case with the reference. A pruning
   certificate establishes exclusion only, never a survivor's equivalence.
7. **Evidence transport.** Receipts bind the request, the result and the source identity. Replay checks the digest
   and the identity, then reruns the whole check and requires the same result. Writer and reader share one
   128 KiB envelope limit, so the tool never exports a receipt it cannot replay.
8. **Catalogue index.** Reads each library as data and re-establishes its evidence when listing it. It stores no
   verdicts, ranks nothing and grants nothing.
9. **User interface.** Displays structured facts, their basis and exact scope. It has no admission authority.

## Registered goals

| Goal | Finite cases | What a composition must preserve |
| --- | ---: | --- |
| `membership` | 120 | Membership despite value reordering |
| `first-original-index` | 120 | The first original index, not the index after sorting |
| `batch-lower-bounds` | 800 | One exact lower bound per query, in the original query order |
| `graph-reachability` | 5,980 | Reflexive reachability in the original vertex and query coordinates |

Finite success covers only the listed domain. The batch and graph grammars compose query indexing, sorting,
monotone cursor, galloping and finger search, scatter, strongly connected component condensation, query remapping
and condensation-DAG reachability, beside strong direct baselines. Negative controls deliberately lose required
information (positions, query order, vertex identity) and must fail with a witness.

The **search-guidance comparison** runs three arms on identical candidate sets: basic types, refinement-guided
certificate learning, and a run-local certificate cache built cold and replayed warm. All arms must keep the same
valid set. The comparison reports named work counters for each phase separately. Fewer prefix visits do not by
themselves mean less total work: certificate construction, completion coverage and witness replay are charged too.
No counter is a timing.

The **workload report** applies a fixed plan of larger tests to the batch and graph goals and records operation
vectors per case. It is bound to the current source identity and to the digests of its own plan, results and
scripts, and is refused when any of them changed. After an edit to the checked sources, regenerate it:

```sh
python3 -B tools/catalogue_workbench/evaluation/run_evaluation.py
python3 -B tools/catalogue_workbench/evaluation/summarize_findings.py
python3 -B tools/catalogue_workbench/evaluation/publish_summary.py
```

## HTTP routes

| Route | Purpose |
| --- | --- |
| `GET /api/bootstrap` | Goals, ZAL examples, candidates, domains, primitives, recipe inventory, limits, scope, session token |
| `POST /api/jobs` | Exactly `{example_id, zal_source, max_candidates, candidate_id}`; budget 1 to 32 |
| `GET /api/jobs/{id}`, `POST /api/jobs/{id}/cancel`, `GET /api/jobs/{id}/export` | Poll, cancel (fences late results), export a completed receipt |
| `POST /api/replay` | Exactly `{receipt}`; reruns the finite check |
| `POST /api/search-comparisons`, `POST /api/search-replay` | Three-arm comparison and its receipt replay |
| `POST /api/recipe-example` | Exactly `{id}`; runs one fixed recipe fixture |
| `GET /api/workload-report` | The source-bound workload report, refused when stale |
| `GET /api/catalogue` | The unified index with counts and syllabus coverage, re-established for this request |
| `POST /api/catalogue-query` | Exactly `{classes, kind}`; ZAL-derived class filtering |

One worker runs jobs, at most 16 are retained, and requests are strict JSON of at most 128 KiB (ZAL source at most
16 KiB). Replay, recipe examples and the catalogue view run in the request handler: the catalogue view takes a few
seconds because it rechecks every kernel, and it can briefly delay polling. An unknown job is a 404; a catalogue
or internal failure is a 500 that names the failure, never an unknown job.

## The catalogue

Every entry has a kind, a contract, its evidence, further checks it does not run in a listing, ontology classes,
syllabus tags, sources and its deduplication scope.

### Evidence and its basis

| Evidence state | Meaning |
| --- | --- |
| Finite check | Exhaustive agreement with a reference over the stated finite domain only; the scope names the reference |
| Example agreed | One fixed fixture agreed with the expected output stored with it; not exhaustive |
| Solver check | An SMT solver found no counterexample at the stated width; solver-attested, not a proof certificate |
| Machine check | Exact bytes decoded and checked equivalent under the registered ISA model for all inputs |
| ABI gate | Calling-convention obligations A-01 to A-07 hold for the exact bytes |
| Native run | Executed on this host for the stated vectors; host-scoped, not a proof |
| Measured | An observation at a stated budget, host or date; rerunning gives a new observation, not a proof |
| Refuted | A concrete counterexample exists: a negative control, or a recheck that found one |
| Not established | The check ran and did not establish the property (unknown, inconclusive or refused) |
| Stale | The evidence belongs to other bytes or another source revision |
| Component | An executable grammar component; only whole-plan checks decide |

Each item also names its **basis**:

- **Rechecked now**: the check ran during this request. Every listing reruns the decoded-machine check of every
  kernel (about two seconds for the whole library), every fixed recipe example and a bounded search for each
  built-in goal.
- **Bound record, verified now**: a recorded result whose binding was verified during this request. In a listing
  the plugin goals use the workload report, and a goal is a finite check only when the report records at least one
  plan qualified on the registered host domain and every qualified plan found equivalent; otherwise it is not
  established. The slow checks (recipe finite checks, about 2 s; family finite checks, about
  35 s; idiom solver and small-width checks, about 55 s) are kept in `tools/catalogue_workbench/catalogue/
  check_record.json`, which binds each result to the SHA-256 of every file that check read and, for idioms, to the
  Z3 version. One changed byte, checker file or solver version makes that item stale. The record is made in a
  fresh Python process that loads every checker module from its source file and notes the bytes it loaded, so a
  checker file that changes on disk after that process loaded it no longer matches what ran and refuses the
  record. A listing uses a recorded result only for files the check itself would admit: a symlinked file or source
  directory makes the item stale, as the live check refuses it.
- **Recorded observation**: a measurement (palette effectiveness, paired timing); it is never correctness evidence.
  A palette file must pass the palette tool's own reading and validation, including each outcome's status against
  its found and library costs, or the file is refused. When a library entry's cost has changed since the
  measurement, or the entry is gone, the reached and below counts compare with the old costs, so the item is stale,
  names those entries and shows no counts. Each such outcome must still pass the same outcome check against the
  library cost it records, or the file is refused; a gone entry's target, shape and objective are no longer known,
  so its outcome is checked without them and its status may follow either objective. A timing summary that is
  malformed, or whose stored classification, calibration flag or status contradicts its own controls or intervals,
  is refused; a mode is shown classified, with its ratio and interval, only when both of its controls passed, and
  otherwise as withheld. The index states each observation's date and the drift of the checker or recorder sources
  since, or "not recorded" for a timing summary that predates those fields.
- **Declared**: what a component is, not evidence that it is correct.

`show --id ID` reruns one entry's checks live (the recorded ones included, and a plugin goal's bounded search
instead of its workload report) and adds a kernel's calling-convention obligations; `recheck --id ID` also runs an
x86 kernel natively. `record-checks --verify` reruns every recorded
check and requires the committed record to match it exactly, input digests and results alike; the acceptance
scenario runs it. After reviewing a change to a recipe, family or idiom, or to their checkers, write a new record
with `record-checks --out NEW_FILE` and replace the committed one.

A source that cannot be read is reported in the source status, file by file where possible: a malformed or
symlinked kernel file, a palette its own validator refuses and a malformed or contradictory timing summary are each
refused alone, and a broken library never hides the others, with one exception. The palette tool validates every
palette against the whole kernel library, so a kernel file it cannot read refuses every palette as well, each with
a reason that names that kernel file.

**Syllabus coverage.** The 75 problems of Part II of Steven S. Skiena, *The Algorithm Design Manual*, 2nd edition
(Springer, 2008), serve as the declared denominator. Only problem names and section numbers are used. A problem is
*checked* when at least one tagged entry has finite, solver or machine evidence for its own stated scope that was
rechecked now or bound to the current bytes; *example only* when only a fixed example agreed; and *missing*
otherwise. Stale, refuted, measured and declared items never count, and an entry with any refuted, not established
or stale item that was rechecked now or bound to a record counts for nothing, even when another of its items passed:
an identity whose 64-bit check fails is not rescued by its small-width check, nor a recipe whose fixture fails by
its recorded finite check. A negative control's expected refutation is its passing result. A checked cell never
means the whole problem is solved in general.

**Filtering by meaning.** `query` builds a small ontology from the entries' asserted classes and a few vocabulary
axioms (for example, every `WeightedGraphInput` is a `GraphInput`), classifies it with the in-tree ZAL classifier,
and returns the entries whose derived classes include every requested class. Each match says whether a class was
asserted or derived. An entry that does not match lacks a derivable fact, which is not evidence of the opposite.
Kernels are classed `SignedModular64` or `UnsignedModular64` by the comparisons and shifts in their specification,
and both when it uses neither. A query reads only vocabulary and returns no evidence.

## Libraries

### Machine-code kernels

The register-kernel library in `test-data/machine-code/kernels/` keeps each checked kernel with the exact problem
and palette it was checked against. 2.7.0 held 20 entries; the 2.8 tree holds 121, 65 for x86-64 and 56 for RV64I
(the memory and 256-bit kernels keep their own directories). The additions are:

- the Hacker's Delight problems of the Brahma benchmark (Gulwani, Jha, Tiwari and Venkatesan, *Synthesis of
  Loop-free Programs*, PLDI 2011; programs from Warren, *Hacker's Delight*), restated for 64-bit words on x86-64 and
  RV64I: rightmost-bit manipulations, leading-zero comparisons, sign, overflow-free averages, unsigned maximum and
  the power-of-two test;
- RV64I versions of earlier x86-only problems, including 128-bit subtraction, minimum and maximum, and signed
  saturating addition and subtraction (see `test-data/machine-code/rv64i-ports/README.md`; the packed 16-bit add
  and the zero-byte mask ran out of search budget and stay x86-only);
- 26 checked 64-bit arithmetic kernels, 13 operations on both targets: checked signed add and subtract and checked
  unsigned subtract, signed minimum, unsigned and signed clamp, unsigned and signed absolute difference, signed floor
  and ceiling averages, unsigned and signed 128-bit less-than, and 128-bit negation
  (`tools/test_machine_code_library_arith.py` states each meaning again);
- 22 kernels that realize identities of the idiom catalogue below (`tools/catalogue_workbench/tests/
  test_idiom_kernels.py`); three more idiom kernels matched arithmetic entries at the same cost, and the library
  keeps the arithmetic entries;
- seven kernels for techniques from Sean Eron Anderson's
  [Bit Twiddling Hacks](https://graphics.stanford.edu/~seander/bithacks.html), listed
  [below](#bit-twiddling-hacks-entries);
- cheaper kernels for entries made earlier in this cycle, found by the family palettes below or, for
  `nlz-equal-x86`, by following GCC's instruction choice for the same expression:

| Entry | Before | Now | How |
| --- | --- | --- | --- |
| `umax-x86` | 27 bytes, 8 instructions | 11 bytes, 3 instructions | `cmp`, `mov`, `cmovae` |
| `sign-x86` | 21 bytes, 6 instructions | 14 bytes, 4 instructions | `sar`, `neg`, `adc` |
| `isolate-lowest-clear-bit-x86` | 18 bytes, 5 instructions | 14 bytes, 4 instructions | `(x \| (x + 1)) - x` |
| `trailing-zeros-mask-x86` | 18 bytes, 5 instructions | 14 bytes, 4 instructions | `(x \| (x - 1)) - x` |
| `is-power-of-two-rv64i` | 24 bytes, 5 instructions | 16 bytes, 3 instructions | `(x - 1) <u (x ^ (x - 1))` |
| `sign-rv64i` | 20 bytes, 4 instructions | 16 bytes, 3 instructions | `slt`, `srai`, `add` |
| `saturating-add-sbb-x86` (new) | | 10 bytes, 3 instructions | `add`, `sbb`, `or`; the 13-byte 2.7 entry stays |
| `nlz-equal-x86` | 23 bytes, 7 instructions | 20 bytes, 6 instructions | `setae` instead of `setbe`, as in GCC's code |

<a id="bit-twiddling-hacks-entries"></a>**Bit Twiddling Hacks entries.** The page's code snippets are in the public
domain, but the collection and its descriptions are not, so these entries cite section titles only. Each
specification states the function, not the technique, and each summary is our own text. All seven are generated
proposals, checked at their recorded cost:

| Entry | Function | Section | Cost |
| --- | --- | --- | --- |
| `reverse-byte-bits-x86` | the low byte of `x` in reverse bit order; bits 8 to 63 of the result are 0 | Reverse the bits in a byte with 4 operations (64-bit multiply, no division) | 54 bytes, 9 instructions |
| `reverse-byte-bits-rv64i` | the same, by swapping 1-, 2- and 4-bit fields (the RV64I profile has no multiply) | Reverse an N-bit quantity in parallel in 5 * lg(N) operations | 60 bytes, 14 instructions |
| `contains-byte-above-126-x86` | 1 when some byte of `x`, read unsigned, is greater than 126, otherwise 0 | Determine if a word has a byte greater than n | 31 bytes, 7 instructions |
| `contains-byte-above-126-rv64i` | the same | the same | 44 bytes, 10 instructions |
| `contains-byte-from-48-to-57-x86` | 1 when some byte of `x` is from 48 to 57, an ASCII digit, otherwise 0 | Determine if a word has a byte between m and n | 62 bytes, 13 instructions |
| `sign-extend-from-mask-bit-x86` | with `2^k` the lowest set bit of `m`, bits 0 to `k` of `x` with bit `k` copied into bits `k+1` to 63; `x` when `m = 0` | Sign extending from a variable bit-width | 30 bytes, 9 instructions |
| `sign-extend-from-mask-bit-rv64i` | the same | the same | 32 bytes, 7 instructions |

The sign extension takes a width `w` from 1 to 64 as the mask `m = 2^(w-1)`, because the specification language
shifts only by constants. Five other techniques from the page are not in the library, and two are there only in
part, because they did not fit the current limits:

- For rounding up to a power of two, the integer base-2 logarithm, reversing a whole 64-bit word and interleaving
  two bytes into a Morton number, the smallest statements found that state the function rather than the technique
  take 320, 251, 319 and 78 nodes, over the limit of 64.
- For the trailing-zero count (with `ctz(0) = 64`), the shortest constructions found take 23 instructions on
  x86-64, whose profile admits no `tzcnt` or `bsf`, and 25 on RV64I, over the limit of 16.
- Sign extension is there with the width as a mask only. The smallest statement with the width as a count found
  builds `2^(w-1)` as a product over the bits of `w - 1`, because there is no variable shift, and takes 117 nodes.
- The digit test is there for x86-64 only. The RV64I profile admits no `LUI` or multiply, so each byte-repeated
  constant is built from shifts, and the shortest RV64I construction found takes 17 instructions.

**How the bytes were found.** Each entry records its route, `search` or `proposal`. Of the first 46 entries added
in 2.8, 17 are recorded as `search`: exact search over a grammar wider than the program's own instructions found them.
The other 29 are recorded as `proposal`: the problem's grammar is exactly the program's own instructions, so search
over it can confirm the proposed instructions but cannot find others. For 28 of them that exact search confirmed
the proposed instructions; for 9 of those 28 the grammar lists them in a different order from the code, so the
search chose the order. `nlz-equal-x86` takes GCC's instruction choice and was admitted through the gate below. For
19 of the 28 the family palettes, measured against the library, reached the same cost. Of the 55 later additions,
the two signed minimums of the arithmetic set were found by exact search over the compare-and-select family
palettes, and the other 53 are proposals. Exact search over the own forms of each Bit Twiddling Hacks entry
confirmed two of them, and for `contains-byte-above-126-x86` it chose the order; for the other five it ran out of
budget. Three of those five use one instruction form more than once, so their grammars, which list each form once,
are not in program order. The whole library holds 96 proposals and 25 search results.

Every entry was admitted only after:

1. **exact-contract deduplication**: a Z3 query decides whether the new problem computes the same output tuple as
   any existing entry for every input; a duplicate is kept out unless it is strictly cheaper (two Hacker's Delight
   absolute-value statements were duplicates and were kept out);
2. the **calling-convention gate**, obligations A-01 to A-07;
3. **native vectors** on an x86-64 host, for x86 entries (512 per kernel);
4. `library add`, which replays the emitted artifact once more and never overwrites an entry.

Each replacement is smaller, in bytes and in instructions, than the entry it replaced. The palette-found x86
replacements were also timed against GCC's code before adoption, in diagnostic campaigns that were uncalibrated and
are not committed, so no speed ordering between a replacement and the entry it replaced is claimed; the current
`nlz-equal-x86` was timed only after adoption, in the committed campaign. `nlz-equal-x86` now follows the
instruction sequence that GCC 13.3 emits for the same expression with `-O2 -fcf-protection=none`: `setae` with the
comparison operands swapped instead of `setbe`, and one `mov` fewer. The only byte difference is the final
zero-extension: the kernel uses the 64-bit form (`48 0f b6 c0`) where GCC uses the 32-bit form (`0f b6 c0`), which
clears the upper half as well, so the kernel is one byte longer. That is 20 bytes and 6 instructions instead of the
23 and 7 it was first admitted with, after the same admission gate.

RV64I entries are checked under the registered RV64I model and are neither executed nor timed here. Recheck
everything with `python3 -B -m tools.machine_code.run library check --dir test-data/machine-code/kernels` (add
`--native` on an x86-64 host).

### Algorithm families

`tools/catalogue_workbench/algorithm_families/` holds 40 families covering all seven syllabus categories: sorting
and selection, data structures, numerical problems, combinatorial generation, polynomial-time and hard graph
problems, geometry, and sets and strings. Each has a typed contract and literature sources, is pinned by SHA-256,
and is compared exhaustively with a separately written reference on a declared finite domain: 1,055,250 cases in
all.
Every one of the 112 deliberately wrong mutants must be refuted on the same domain, so a domain that cannot tell
right from wrong fails the check. 110 of them are refuted by returning a wrong value. The other two raise an
exception on their first disagreeing case (quickselect admitting a rank equal to the length, and a priority queue
popping an empty heap); they are kept to show that an exception never counts as agreement, and each check result
lists them under `mutants_refuted_by_exception`. Both defects also have a mutant that returns a wrong value
instead. Two claims lean on more than the domain and say so: Miller-Rabin below 2^64
relies on published pseudoprime searches, and the lexicographically smallest Eulerian trail is checked only on its
domain. Run `python3 -B tools/catalogue_workbench/algorithm_families/check.py` (about 35 seconds).

The 24 earlier recipe examples remain unchanged: pinned sources with one fixed fixture each. Thirteen
of them, in 5 of the 15 pinned modules, also carry their family's own check definition: a reference function, a
case enumerator with its expected count, invalid inputs with their expected refusals, extra edge cases and a
deliberately wrong mutant. `python3 -B tools/catalogue_workbench/recipe_checks.py` runs those definitions through
the recipe adapter's verified loader, so only the pinned bytes execute: 76,497 cases. The reference sits in the same
pinned module as the implementation, so this is agreement with a reference written alongside the implementation,
on the stated finite domain, not an independent reference or an arbitrary-size proof.

### Idioms

`test-data/machine-code/idioms/` holds 133 machine-word identities in 25 families: 115 identities and 18
deliberately false negative controls. 18 entries are parameter families expanding to 1,128 instances, so the 133
entries stand for 1,243 instances in all. They are written in
the machine-code problem vocabulary, so either side of an idiom can seed a kernel problem directly. Each identity
holds under Z3 at 64 bits and agrees exhaustively at a small width, which is reported separately as evidence about
a smaller related statement; each control is refuted with a witness replayed on the checker's concrete semantics.
No two entries compute the same function on the same domain. Sources are section citations (Hacker's Delight,
Bit Twiddling Hacks, TAOCP 7.1.1 and 7.1.3, LLVM's range reasoning) or bounded rule discovery; no book text is
reproduced. Run `python3 -B tools/catalogue_workbench/idioms.py check --dir test-data/machine-code/idioms` (about a
minute). `dedup --against test-data/machine-code/kernels` reports which idiom sides a library kernel computes.

### Palettes

`test-data/machine-code/palettes/` holds ten family palettes, five per target (rightmost bits, sign and absolute
value, compare and select, carry and saturation, carry chains), each with at most 32 instruction forms. A palette is
measured against every library problem of its target and shape: the problem keeps its specification, length bound
and objective, its grammar becomes the palette, and exact search runs at a fixed budget (100,000 candidates, 128
solver checks, 60 seconds). The first measurement found the seven cheaper kernels above; after the library adopted
them, the affected palettes were measured again against the new library. "None within budget" with an exhausted
grammar means no program in that palette up to the length bound computes the function; with an exhausted budget the
question stays open. Run `python3 -B tools/catalogue_workbench/palettes.py validate --dir
test-data/machine-code/palettes`, and `measure` to remeasure one palette into a new file.

## Paired timing against GCC

Machine code is only worth its cost when it is faster or more assured than what the compiler already produces, and
a speed claim needs an instrument that has been calibrated on the host that makes it.
`tools/machine_qualification/record.py` times each checked x86 register kernel against GCC's `-O2` code for the same
expression and supplies the rows that the frozen paired-ratio analysis of 2.7 (`performance.py`) needs:

- **Preregistered plans.** Before anything runs, the recorder writes one plan per kernel and mode (latency, where
  each result feeds the next call; throughput, with independent calls): 20 sessions of 6 pairs, 3 AB and 3 BA in an
  order schedule derived from the seed. `m` counts every comparison in the campaign, controls included, so each
  interval is corrected for the whole family at alpha 1/20.
- **Separate sessions.** Each session is a fresh process, pinned to one CPU with `--cpu K`, and the sessions of all
  comparisons are interleaved, so drift is spread over every comparison. `--realtime` runs each session under
  `SCHED_FIFO` priority 1, ahead of ordinary tasks; higher-priority real-time threads, real-time throttling and the
  hypervisor can still take the CPU. Time is `CLOCK_MONOTONIC_RAW` around each arm's loop, through a function
  pointer for both sides.
- **Checked rows.** A session compares the bytes at the kernel's entry with the library bytes before and after its
  pairs, compares kernel and baseline outputs on 1,024 vectors before timing, and requires both arms of every pair
  to fold to the same value. A failing row makes its comparison invalid.
- **Matching entry code.** Baselines and controls are compiled with `-fcf-protection=none`, so they do not start
  with an `endbr64` that the library kernels lack; the build stops if an object still does.
- **Calibration controls.** A *null* control times GCC's code for `x + y` against a byte-identical copy at another
  address; it must be `practically_equivalent`, within 1/50. A *planted* control adds eight dependent
  value-preserving multiplies; it must be `regressed`. A mode whose controls do not both pass is *uncalibrated*:
  every kernel classification in it is withheld, in the summary and in every saved kernel report, and the kernels'
  ratios appear only under `uncalibrated_observation`, labelled as uncalibrated observations, which are not speed
  claims.
- **Provenance.** The summary records the environment, the compiler flags, the UTC date and the SHA-256 of the
  recorder sources (`record.py`, `performance.py`, `bench.py`, `targets.py`).

```sh
python3 -B -m tools.machine_qualification.record --library test-data/machine-code/kernels --out NEW_DIR \
    --cpu 1 [--realtime] [--calls 2000000] [--seed S]
```

The output directory holds the preregistration, every plan, every row, a report for every comparison and a summary
table. The reports (schema `zeno-fcis/machine-performance-campaign/1#report`) are written only after each mode's
calibration is decided, and each names its campaign and that decision. In an uncalibrated mode the report of a valid
kernel comparison is `withheld`: its ratios, interval and point estimate appear only under
`uncalibrated_observation`. A control's report keeps its classification and ratios, because they are the
calibration check. `performance.py` run alone on a plan and its rows prints an analysis-only report (schema
`zeno-fcis/machine-performance-report/1`), which carries no calibration decision and is not a campaign result.
`test-data/machine-code/performance/` keeps the summary of the campaign recorded for this tree, and the catalogue
shows each kernel's readout as a recorded observation bound to its exact bytes: classified only in a mode whose
controls passed, with the summary's date and recorder-source drift. A summary that contradicts its own controls or
intervals is refused.

### Results on the recording host

The committed campaign ran on a shared cloud virtual machine: an Intel Xeon at 2.80 GHz exposed as two vCPUs under
KVM, Linux 6.18, GCC 13.3.0, with 2,000,000 calls per arm, the sessions pinned to one vCPU under real-time
scheduling and the recorder on the other. It is **uncalibrated** in both modes. The planted slowdown was detected
(4.98 in latency, 1.33 in throughput), but the null control, identical code timed against itself, was
inconclusive: its interval was [0.987, 1.038] in latency and [0.966, 1.041] in throughput, not within ±2%. The
recorder therefore withheld every kernel classification, as designed. To obtain classifications, run it on a
dedicated, quiet x86-64 host.

That campaign predates three recorder changes. The recorder committed with it did not yet pass
`-fcf-protection=none`, and that compiler defaults to `-fcf-protection=full`, so its baselines and controls each
began with an `endbr64` that the kernels lack. Its summary carries no date, compiler flags or recorder source
digests. Its per-comparison analyses were saved before calibration was decided, so each carried a classification.
Its preregistration (`campaign.json`), plans, rows and analyses are not committed; the observation digests in the
summary identify them. Three earlier diagnostic campaigns on the same host are not committed either, and nothing
here relies on them.

**Uncalibrated observations, not classifications.** In that campaign the readouts below had intervals entirely
under 0.95, outside the null control's interval in either mode (kernel time over GCC time, point estimates):

- `zero-byte-mask-x86`: about 0.35 in both modes;
- `packed-u16x4-add-x86`: 0.60 in latency and 0.68 in throughput;
- the five signed saturating add and subtract kernels: 0.76 to 0.85;
- `add128-x86`, `sub128-x86`, `clear-lowest-run-of-ones-x86`, `isolate-lowest-clear-bit-x86` and `sign-x86`: 0.83
  to 0.86;
- `is-power-of-two-x86`: 0.91 in latency and 0.83 in throughput;
- `minmax-x86` in latency: 0.83;
- `umax-x86` and `unsigned-difference-or-zero-x86` in throughput: 0.86.

Twelve of the 14 kernels of one to three instructions read between 0.99 and 1.01 in both modes. These readouts hold
for that host, load, compiler and call ABI only, with the `endbr64` difference above. They classify no kernel and
are not speed claims. `test-data/machine-code/performance/` keeps the campaign's summary, which covers every x86
register kernel of `test-data/machine-code/kernels` as committed.

## Deduplicating against another catalogue

Entries record what they were deduplicated against. They were not compared with an external idiom catalogue that
was unavailable when they were added. To compare later:

```sh
python3 -B tools/catalogue_workbench/idioms.py dedup --dir test-data/machine-code/idioms --against PATH
```

`PATH` may be a directory of idiom entries or of machine-kernel entries. Duplicates are decided semantically with
Z3, up to swapping sides and renaming inputs. Other formats need a small adapter to the idiom entry format first.

## What is not established

Optimality beyond each stated finite or solver scope, correctness for inputs outside a finite domain, native RV64I
behaviour or speed, any timing beyond the host, load, compiler and call ABI of a recorded campaign, application
speedups, and admission of anything into the factory or a released library. Classification and appearance in the
index are never evidence of behaviour.

## Checks

```sh
python3 tools/atdd.py run --scenario catalogue-workbench
python3 -B tools/catalogue_workbench/web/browser_check.py --out NEW_REPORT.json    # needs Playwright and Chromium
python3 -B tools/test_machine_code_library.py
python3 -B tools/test_machine_qualification_abi.py
python3 -B tools/test_machine_code_library_native.py
python3 -B tools/test_machine_qualification_record.py
```

The browser check drives one engine (Chromium) at desktop width in light and dark schemes and at phone width: the
search flow, the catalogue, the coverage matrix, keyboard reach, focus visibility and horizontal overflow. It exits
2 and reports NOT RUN when no browser is available. It is not cross-browser or assistive-technology qualification.
