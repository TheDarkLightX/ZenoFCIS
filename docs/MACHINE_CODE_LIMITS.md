# Machine-code numeric limits

This inventory is for `tools/machine_code/` on the caps sweep. Facts describe encodings and mathematical operation shapes. Identity bounds describe existing closed problem/admission or proof-record profiles: none is a claimed optimum. Operational bounds are positive caller costs, except those the ratchet's inventory (`tools/machine_code_limits.json`) marks arbitrary, which are still to be measured or made adjustable. The original audit report and hardcoded-limit checker were absent in the supplied tree; this change adds a machine-code ratchet.

## Facts and existing profile identity

| Canonical name or format | Value | Class and reason |
|---|---:|---|
| `WORD_BITS`, `WORD_SHIFT_MAX`, `WORD_DECIMAL_DIGITS` | 64, 63, 20 | Fact: modular machine word, shift mask, maximum unsigned decimal digits. Masks and sign bits derive from this width. |
| ISA field widths and immediate ranges in `targets`, `verify*` | x86 bytes 8, word 32/64, signed immediates 8/32; RV instruction 32, register 5, immediate 12, shift 6 | Facts: admitted ISA encodings. Opcode values, field offsets and fixed instruction arities are syntax, not resource ceilings. Independent decoders retain their own opcode tables. |
| ELF64 layout and SysV argument/result/register sets | ELF header 64, section header 64, symbol 24; x86 arguments 6, results 2; RV arguments and result sets as declared | Facts: ELF64 and registered calling conventions. Alignment/padding and fixed header counts derive from these layouts. |
| `MAX_INSTRUCTION_BYTES`, `MAX_RETURN_BYTES` | 10, 4 | Facts about the **admitted** encodings: MOVABS and uncompressed RV return, not the maximum of the whole x86 ISA. |
| `MAX_BODY_INSTRUCTIONS`, `MAX_CODE_BYTES` | 16, 256 | Profile identity: original bounded profiles 1–3. Their limits were not measured; replay depends on retaining them. |
| `MAX_EXPRESSION_NODES`, `MAX_EXPRESSION_DEPTH`, `MAX_GRAMMAR_FORMS` | 64, 16, 32 | Profile identity: original bounded expression and palette envelopes. |
| `MAX_JSON_BYTES` | 65,536 | Profile identity: profiles 1–3 and budget profile files; session, artifact and library per-file admission. |
| `BUDGET_MAX_BODY_INSTRUCTIONS`, `BUDGET_MAX_CODE_BYTES` | 1,024; 10×1,024+4 | Profile identity, historically measured: 1,024 ten-byte instructions yield a 36-KB receipt and 51-KB listing within the original file envelope. Query time, not this bound, stopped the hard solver ladders. |
| `BUDGET_MAX_EXPRESSION_NODES`, `BUDGET_MAX_EXPRESSION_DEPTH`, `BUDGET_MAX_GRAMMAR_FORMS` | 4,096; 256; body bound | Profile identity: 3,073 distinct subterms took 47 KB and at most 0.13 s preparation; depth 256 needed 530 Python frames. These are recorded 2.8 measurements, not rerun here. |
| `MAX_INSTRUCTION_ITEMS`, `MAX_GRAMMAR_TOKEN_CHARS` | 5, 32 | Existing closed grammar identity: opcode plus four operands, bounded tokens. |
| `MAX_SHORT_NAME_CHARS`, `MAX_V4_NAME_CHARS` | 16, 32 | Existing closed identifier profiles, unchanged for replay. |
| `profile2.MAX_INPUTS`, `profile2.MAX_OUTPUTS` | 6, 2 | Registered profile identity using SysV word arguments and result registers. Profile 1 is exactly x,y. |
| `profile3.MAX_WORDS`, `profile3.MAX_REGIONS` | 16, 4 | Existing finite region/address-admission profile; shared result bound is profile 2's. |
| `V4_MAX_BODY_INSTRUCTIONS`, `V4_MAX_CODE_BYTES` | 8,192; 10×8,192+4 | Profile identity, historical front-end ladder: ≤2.0 s at 8,192, 4.4 s at 16,384 (5.7 s under earlier load). |
| `V4_MAX_DAG_NODES`, `V4_MAX_EXPRESSION_DEPTH`, `V4_MAX_WIDTH` | 32,768; budget depth; 1,024 | Profile identity: historical DAG ladder 1.3/2.6 s at 32,768/65,536; width holds a 512×512 product. |
| `V4_MAX_REGION_WORDS`, `V4_MAX_SELECT_WORDS` | 4,096; 32,768 | Profile identity: historical mux preparation 0.36 s at 4,096 words, 1.5 s at 16,384; combined selection 2.4 s at 32,704, 5.6 s doubled. |
| `V4_MAX_TABLE_ENTRIES`, `V4_MAX_IMAGE_BYTES` | 65,536; 8×selection bound | Profile identity: full 16-bit table index, one lookup historically 0.53 s; image bytes derived from selectable words. |
| `V4_MAX_FILE_BYTES` | 1,048,576 | Profile identity: historical 32,768-node let-chain file 974,515 bytes. Total session storage is separately adjustable. |
| `V4_FRONT_END_SECONDS` | 5 | Historical planning reference used to choose v4 admission; not an enforced invocation deadline. |
| `profile4.WORD`, `TABLE_WIDTHS`, `MAX_OUTPUTS` | 64; 8/16/32/64; 2 | Word/image format and result ABI facts; width alternatives are the existing table representation. |
| `realize.MAX_COST_BOUND` | 65,536 | Existing machine-realize/1 proof-record precondition. Raising needs a distinct record/admission profile and independent replay/qualification; retained here. Encoding versions 1/2/3/4 identify record/model shapes. |
| `contracts.WIDTHS` | 64/128/256 | Existing contract-lowering profile, exact limb count derived by division by word width. |
| `WASM32_MAX_PAGES`, `WASM_MAX_LOCALS` | 65,536; 2^32−2 | Format facts: 32-bit memory in 64-KiB pages and two parameter indices before locals. Positive operational page/local counts are separate. |
| Benchmark C counter ceiling | host `c_ulong` maximum | Fact: generated harness ABI. All smaller positive iteration/repeat counts are accepted. |
| Framing, decimal and JSON shape bounds | e.g. u64 lock PID length, three event files plus four base files, two hex characters per byte | Derived format counts, not independently chosen costs; see exact expressions in the ratchet inventory. |

Raising an identity row requires a named new profile, compatible dispatch, measured admission/solver qualification, negative controls and receipt replay. No proof precondition or receipt format changes in this sweep. Exact expressions, classification and reasons, including ISA shape checks, are in [`tools/machine_code_limits.json`](../tools/machine_code_limits.json). The ratchet rejects unreviewed comparisons, uppercase numeric definitions, numeric budget arguments and function defaults, and profile-selecting defaults. It is an AST ratchet, not a proof that an unrecognized coding idiom cannot hide a cap.

## Caller costs

Set `ZENO_FCIS_MACHINE_<NAME>` before importing the API or invoking the CLI. Each value must be a positive integer; unknown names fail closed. Spawned workers inherit the same immutable snapshot. Existing explicit API arguments and command flags still select their own positive costs. Times below are milliseconds. No environment setting changes a profile identity bound.

| Name | Default | Reason |
|---|---:|---|
| `GROUPS` | 1 | One unsplit palette group by default; the API and CLI may select more. |
| `WORKERS` | 1 | One realization process by default; the host affinity is the structural ceiling. |
| `PENDING_PER_WORKER` | 2 | One running job plus one ready job per realization worker by default. |
| `SOLVER_MS` | 1,000 | Default time of one checker query; UNKNOWN remains inconclusive. |
| `SEARCH_SOLVER_MS` | 500 | Short per-candidate checks leave time for other candidates. |
| `REPLAY_SOLVER_MS` | 10,000 | Replay and secondary checks may spend longer on one query. |
| `REALIZE_SOLVER_MS` | 2,000 | CLI default for selector queries; the invocation deadline still applies. |
| `SEARCH_DEADLINE_MS` | 5,000 | Default total allowance of an enumerator invocation. |
| `REALIZE_DEADLINE_MS` | 60,000 | Default total allowance of realization and state exploration. |
| `CANDIDATES` | 10,000 | Default enumerated candidate allowance. |
| `CHECKS` | 64 | Default independent checker invocations per search. |
| `ROUNDS` | 64 | Default counterexample refinement rounds. |
| `DEPENDENCY_CACHE` | 200,000 | Cached prefix dependency states; clearing only costs recomputation. |
| `RULE_CACHE` | 64 | Cached pruning tables; eviction only costs recomputation. |
| `FINGERPRINT_SAMPLES` | 4 | Cheap inequality screen; equality always needs the solver. |
| `FINGERPRINT_BYTES` | 16 | SHA-256 prefix used to draw advisory fingerprint values, at most the digest width. |
| `DIAGNOSTIC_SAMPLES` | 64 | Advisory counterexample enrichment; never an acceptance check. |
| `INDEX_PROBES` | 64 | Advisory signature probes; every equal signature still needs checking. |
| `SESSION_EVENTS` | 256 | Refuse before appending when the invocation's event budget is spent. |
| `SESSION_BYTES` | 8,388,608 | Bound total session intake and refuse before writing. |
| `V4_SESSION_BYTES` | 268,435,456 | Larger v4 sessions hold larger files; total storage is a caller cost, independent of file/profile identity. |
| `LEDGER_BYTES` | 2,097,152 | Bound event ledger intake and append size. |
| `RECORD_BYTES` | 8,388,608 | Bound realization/state/proof JSON intake and output equally. |
| `RETAINED_COUNTEREXAMPLES` | 64 | Recent examples retained as advisory proposal filters. |
| `EXAMPLE_BYTES` | 262,144 | Bound the shared entry-state store; the oldest examples are dropped first. |
| `LIBRARY_ENTRIES` | 256 | Bound library traversal before creating a new entry. |
| `LIBRARY_NAME_CHARS` | 63 | Bound descriptive library identifiers, independent of code semantics. |
| `LIBRARY_SUMMARY_CHARS` | 200 | Bound descriptive library prose. |
| `PROVENANCE_NAME_CHARS` | 128 | Bound descriptive proposer names. |
| `PROVENANCE_NOTE_CHARS` | 1,024 | Bound descriptive proposer notes. |
| `NATIVE_EDGE_STATES` | 1,024 | Default memory-state edge sampling count. |
| `NATIVE_RANDOM_STATES` | 4,096 | Default native random sampling count; agreement is finite evidence. |
| `NATIVE_EDGE_VECTORS` | 4,096 | Exhaust small edge products; sample larger products to this count. |
| `NATIVE_TOPUP` | 64 | Additional satisfying sample states under profile-4 preconditions. |
| `NATIVE_TOPUP_MS` | 10,000 | Total solver time for advisory precondition sample generation. |
| `NATIVE_TOPUP_BITS` | 8 | Random bit constraints per proposed satisfying sample. |
| `NATIVE_PROCESS_MS` | 120,000 | Bound compilation or execution of a native sample harness. |
| `EXTENDED_PROCESS_MS` | 600,000 | Default compilation/execution allowance for larger harnesses. |
| `VERSION_PROCESS_MS` | 30,000 | Bound the secondary solver's version query. |
| `SOLVER_PROCESS_GRACE_MS` | 30,000 | Secondary solver startup and teardown allowance in addition to its query time. |
| `STATE_LIMIT` | 2,000,000 | States per search layer; reaching this allowance stays inconclusive (exhausting the quotient itself excludes). |
| `ORIGIN_LIMIT` | 8 | Origin planes admitted to the specialized state representation. |
| `POLL_MS` | 500 | Race responsiveness while waiting for reports or an incumbent. |
| `SOLVER_GROWTH` | 2 | Default geometric realization retries; 1 keeps a fixed allowance while the invocation deadline still ends retries. |
| `DRAIN_MS` | 200 | Drain reports after worker termination. |
| `REAP_MS` | 5,000 | Wait for killed workers; unreaped processes remain explicitly reported. |
| `REWRITE_MS` | 1,000 | Checked rewrites of the incumbent before the race; rewrites only propose, so less time proposes less. |
| `EXIT_POLL_MS` | 50 | Look for a stopped worker's exit: short against a worker's stop time, long enough not to spin. |
| `PIPE_READ_BYTES` | 65,536 | Read chunk size, independent of the u64 report framing format. |
| `BENCH_ITERATIONS` | 1,000,000 | Calls per timing repeat. |
| `BENCH_REPEATS` | 21 | Paired timing repeats; no fixed upper or lower statistical promise. |
| `BENCH_INPUTS` | 1,024 | Generated benchmark input ring size. |
| `BENCH_WARMUP_DIVISOR` | 10 | Fraction of the requested calls used for warmup. |
| `FEEDBACK_EVENTS` | 8 | Recent events included in advisory packets. |
| `STDERR_CHARS` | 1,500 | Tail of subprocess errors retained for diagnostics. |
| `STDOUT_CHARS` | 500 | Tail of subprocess output retained for diagnostics. |
| `ERROR_CHARS` | 2,000 | Length of advisory exception descriptions. |
| `REPORT_CHARS` | 300 | Length of a race worker error report. |
| `NOTE_CHARS` | 200 | Short race and secondary-solver notes. |
| `NAME_ERROR_CHARS` | 32 | Name prefix retained in profile-4 diagnostics; admission still checks the full name. |
| `WASM_LOCALS` | 64 | Default register allocation pool in generated WebAssembly. |
| `WASM_PAGES` | 4 | Default WebAssembly memory pages; the format's own maximum remains fixed. |

## Cost evidence

Fresh ladder: [`packet/MACHINE-CODE-MEASUREMENTS.json`](../../packet/MACHINE-CODE-MEASUREMENTS.json), generated by `tools/measure_machine_code_limits.py`, under the shared lock and an 8,000,000,000-byte address-space cap. Peak worker RSS was below 88 MiB. These are preparation, sampling and I/O costs on the stated fixture, not solver or statistical guarantees. Each knob is a work, storage or reporting allowance, not an optimum. Descriptive lengths consume the same bounded JSON/string I/O measured below; larger libraries multiply entry work. Cache limits exchange retained memory for repeated work. Poll, drain and reap costs are waiting/responsiveness allowances: their selected durations directly determine the potential wait. A deadline or timeout cannot establish acceptance.

| Family | Observed ladder | Where cost appears |
|---|---|---|
| Index probes; diagnostic states; footprint samples | 64/256/1,024; 64/256/1,024; 4/16/64 | Roughly 0.0002/0.0006/0.002 s; 0.001/0.0035/0.014 s; 0.001/0.002/0.008 s. Work increases already in the first fourfold step. SHA-256 draw prefixes are capped naturally by digest width. |
| Native register vectors | 8,192/32,768/131,072 total | About 0.021/0.078/0.322 s. Edge/random counts trade sample breadth for linear generation/execution cost. |
| Satisfying model topup | 64/256/1,024, within 10 s | 0.180/0.572/2.241 s. Random-bit constraints and the total timeout alter model-finding effort, never acceptance. |
| Record/storage and descriptive text | 1/4/16 MiB | Writes 0.068/0.112/0.261 s; reads 0.003/0.014/0.058 s. File profile checks still apply separately. |
| Session/ledger/retained feedback | 8/32/128 checked events, 1,024-instruction programs | 1.725/6.907/37.687 s; 0.397/1.577/6.296 MB stored. Readback cost is visible before the default event cap; raising total session storage does not raise per-file profiles. |
| Native/benchmark process allowance | 10/40/160 ms, tiny GCC compilation | 10 ms always timed out; 40 ms mixed; 160 ms completed around 0.04 s. Timeouts are recorded as timeouts. |
| Realize/search rounds, candidates, checks, grouping, worker queue | Historical palette ladders in `MACHINE_CODE_SYNTHESIS_27.md`, Caller-adjustable costs | Half-adder palettes 6/27/72/150: realize 0.5/3.5/19/48 s; search 0.3/2.4/13/55 s. Full-adder 18/54/120/225: 9.9/77/136 with unsettled lengths/736 s. These are historical recorded results. Queue depth and retries change scheduling, not problem admission. |
| State/origin representation and dependency/rule caches | Historical state-search case in that document | 1,302,967 states peaked at 721 MB. Larger origin sets grow the state universe; an exhausted state budget stays inconclusive. Cache clearing recomputes exact rules. |
| Benchmark iterations/repeats/input ring/warmup; WebAssembly pages/locals | Allocation/time costs scale with requested calls, repeats, ring entries, pages and locals | Positive values and structural counter/index overflow are tested. Larger values consume those exact requested resources; no statistical optimum or unmeasured throughput is claimed. |

The measurement source archive and hashes are recorded in `packet/MACHINE-CODE-MEASUREMENT-PROVENANCE.json`. Later changes to diagnostic names, pending-job depth, grace time, identifier constant factoring and replacing the finite next-use sentinel with infinity do not change the measured default sampling/session/record inputs. The archived source remains the evidence boundary. Optional RV64/QEMU lanes were skipped when unavailable. Node needs `NODE_OPTIONS=--disable-wasm-trap-handler` under the address-space cap; that uses explicit WebAssembly bounds checks and avoids its multi-GB virtual trap region.

## Limits added by the integrated 2.8 builds

The rewrite miner's `REWRITE_ITEMS`, `REWRITE_WINDOW`, `REWRITE_SOURCES` and
`REWRITE_BYTES` use the same positive `ZENO_FCIS_MACHINE_<NAME>` controls as the
other costs. They bound proposal work and storage. Stored rules still replay
through the independent sequence checker, and each proposal still uses its
problem's registered limits. The 256-character origin envelope belongs to the
existing `machine-rewrite/1` format and remains fixed. Query and invocation
times reuse `SOLVER_MS` and `SEARCH_DEADLINE_MS`.

Fresh, single-process measurements used the packet's solver lane, a 4 GB
address-space cap, and one lock acquisition per case. A 512-instruction RV64
fixture produced 64/256/1,024 independently checked rules in
1.102/4.248/18.867 seconds. With 64 queries held fixed, window widths 4/16/64
took 1.226/1.242/1.542 seconds. A no-improvement donor campaign visited all
16/64/256 donors in 0.409/1.293/5.153 seconds. Store writes at 1/4/16 MiB took
0.043/0.102/0.383 seconds; read/shape intake took 0.019/0.072/0.480 seconds.
The store fixture repeats a valid rule and raises the independent item count;
it measures full JSON I/O, not proof replay of every repeated rule. Growth is
visible on this ladder; none of the defaults is claimed optimal. Source
identities, exact observations and generated measurement scripts are retained
in the builder's `packet/` and `tmp/` evidence.

`RETAINED_COUNTEREXAMPLES` remains a positive advisory filter/cache count.
`EXAMPLE_BYTES` independently bounds its shared JSON store. The default cache
holds 64 full-width x86 states with four 16-word regions in 126,581 serialized
bytes, below its 256 KiB allowance. With independent count headroom, complete
write/read-and-validate at 256 KiB/1 MiB/4 MiB took
0.031/0.021, 0.035/0.093 and 0.093/0.378 seconds. These are I/O and entry-state
checks, not proof checks. Snapshots of 64/256/1,024 distinct states took
0.011/0.042/0.184 seconds; evaluating 256 candidate filters against them took
0.389/1.582/6.553 seconds, including snapshot intake. The count already costs
work at the default, and no measured optimum is claimed. Byte eviction keeps
the newest complete states. A positive allowance below the empty-store
encoding refuses without replacing an existing file.

`FRONTIER_BYTES` starts at the former 8 MiB record allowance but is a separate
positive environment/API cost: a frontier contains many progress records.
The same selected bound applies to intake and atomic output, and source/solver
binding and record-shape checks still run. At 8/32/128 MiB, writes took
0.277/0.773/2.845 seconds and full read/shape checks took
0.275/1.299/5.478 seconds. Peak process RSS was 729,876 KiB on the largest
case. The fixture repeats syntactically valid inconclusive records; it does
not claim exclusion proof replay. One-byte overruns refuse in every size case.
The separate record/receipt allowance and registered profile bounds stay in force.
