"""Caller-selected resource costs, independent of the fixed problem profiles.

Set ZENO_FCIS_MACHINE_<NAME> before importing the API or invoking the CLI.
Every setting is a positive integer; times are milliseconds. Spawned tool
workers inherit the same environment. These costs cannot admit another ISA,
change a problem profile, or turn an interrupted check into acceptance.
"""

import os
from types import MappingProxyType

# Each default appears once, with its purpose. The measurements describe costs,
# not optima; callers may choose any positive value within their host budget.
DEFAULTS = MappingProxyType({
    "GROUPS": (1, "One unsplit palette group by default; the API and CLI may select more."),
    "WORKERS": (1, "One realization process by default; the host affinity is the structural ceiling."),
    "PENDING_PER_WORKER": (2, "One running job plus one ready job per realization worker by default."),
    "SOLVER_MS": (1000, "Default time of one checker query; UNKNOWN remains inconclusive."),
    "SEARCH_SOLVER_MS": (500, "Short per-candidate checks leave time for other candidates."),
    "REPLAY_SOLVER_MS": (10_000, "Replay and secondary checks may spend longer on one query."),
    "REALIZE_SOLVER_MS": (2000, "CLI default for selector queries; the invocation deadline still applies."),
    "SEARCH_DEADLINE_MS": (5000, "Default total allowance of an enumerator invocation."),
    "REALIZE_DEADLINE_MS": (60_000, "Default total allowance of realization and state exploration."),
    "CANDIDATES": (10_000, "Default enumerated candidate allowance."),
    "CHECKS": (64, "Default independent checker invocations per search."),
    "ROUNDS": (64, "Default counterexample refinement rounds."),
    "DEPENDENCY_CACHE": (200_000, "Cached prefix dependency states; clearing only costs recomputation."),
    "RULE_CACHE": (64, "Cached pruning tables; eviction only costs recomputation."),
    "REWRITE_ITEMS": (64, "Rules, donor windows, equality queries and proposals per rewrite invocation; advisory work and storage, not a proof limit."),
    "REWRITE_WINDOW": (4, "Instructions per mined donor window; larger windows increase encoding and equality work, not checker admission."),
    "REWRITE_SOURCES": (16, "Donors independently checked before mining; bounded proposal work, not a corpus format."),
    "REWRITE_BYTES": (1 << 20, "Rewrite-store intake and atomic output bytes; replay still checks every stored rule."),
    "FINGERPRINT_SAMPLES": (4, "Cheap inequality screen; equality always needs the solver."),
    "FINGERPRINT_BYTES": (16, "SHA-256 prefix used to draw advisory fingerprint values, at most the digest width."),
    "DIAGNOSTIC_SAMPLES": (64, "Advisory counterexample enrichment; never an acceptance check."),
    "INDEX_PROBES": (64, "Advisory signature probes; every equal signature still needs checking."),
    "SESSION_EVENTS": (256, "Refuse before appending when the invocation's event budget is spent."),
    "SESSION_BYTES": (8 << 20, "Bound total session intake and refuse before writing."),
    "V4_SESSION_BYTES": (256 << 20, "Larger v4 sessions hold larger files; total storage is a caller cost, independent of file/profile identity."),
    "LEDGER_BYTES": (2 << 20, "Bound event ledger intake and append size."),
    "RECORD_BYTES": (8 << 20, "Bound realization/state/proof JSON intake and output equally."),
    "FRONTIER_BYTES": (8 << 20, "Local exclusion-store intake and atomic output; initially the record allowance, independently adjustable because a store holds many records."),
    "RETAINED_COUNTEREXAMPLES": (64, "Preserve the existing advisory filter breadth; per-candidate evaluation and shared-store traversal grow with retained states. No proof depends on keeping them."),
    "EXAMPLE_BYTES": (256 << 10, "Shared entry-state cache allowance, independent of the count budget; oldest states are dropped first. Positive values below the empty-store encoding refuse."),
    "LIBRARY_ENTRIES": (256, "Bound library traversal before creating a new entry."),
    "LIBRARY_NAME_CHARS": (63, "Bound descriptive library identifiers, independent of code semantics."),
    "LIBRARY_SUMMARY_CHARS": (200, "Bound descriptive library prose."),
    "PROVENANCE_NAME_CHARS": (128, "Bound descriptive proposer names."),
    "PROVENANCE_NOTE_CHARS": (1024, "Bound descriptive proposer notes."),
    "NATIVE_EDGE_STATES": (1024, "Default memory-state edge sampling count."),
    "NATIVE_RANDOM_STATES": (4096, "Default native random sampling count; agreement is finite evidence."),
    "NATIVE_EDGE_VECTORS": (4096, "Exhaust small edge products; sample larger products to this count."),
    "NATIVE_TOPUP": (64, "Additional satisfying sample states under profile-4 preconditions."),
    "NATIVE_TOPUP_MS": (10_000, "Total solver time for advisory precondition sample generation."),
    "NATIVE_TOPUP_BITS": (8, "Random bit constraints per proposed satisfying sample."),
    "NATIVE_PROCESS_MS": (120_000, "Bound compilation or execution of a native sample harness."),
    "EXTENDED_PROCESS_MS": (600_000, "Default compilation/execution allowance for larger harnesses."),
    "VERSION_PROCESS_MS": (30_000, "Bound the secondary solver's version query."),
    "SOLVER_PROCESS_GRACE_MS": (30_000, "Secondary solver startup and teardown allowance in addition to its query time."),
    "STATE_LIMIT": (2_000_000, "States per search layer; reaching this allowance stays inconclusive (exhausting the quotient itself excludes)."),
    "ORIGIN_LIMIT": (8, "Origin planes admitted to the specialized state representation."),
    "POLL_MS": (500, "Race responsiveness while waiting for reports or an incumbent."),
    "SOLVER_GROWTH": (2, "Default geometric realization retries; 1 keeps a fixed allowance while the invocation deadline still ends retries."),
    "DRAIN_MS": (200, "Drain reports after worker termination."),
    "REAP_MS": (5000, "Wait for killed workers; unreaped processes remain explicitly reported."),
    "REWRITE_MS": (1000, "Checked rewrites of the incumbent before the race; rewrites only propose, so less time proposes less."),
    "EXIT_POLL_MS": (50, "Look for a stopped worker's exit: short against a worker's stop time, long enough not to spin."),
    "PIPE_READ_BYTES": (1 << 16, "Read chunk size, independent of the u64 report framing format."),
    "BENCH_ITERATIONS": (1_000_000, "Calls per timing repeat."),
    "BENCH_REPEATS": (21, "Paired timing repeats; no fixed upper or lower statistical promise."),
    "BENCH_INPUTS": (1024, "Generated benchmark input ring size."),
    "BENCH_WARMUP_DIVISOR": (10, "Fraction of the requested calls used for warmup."),
    "FEEDBACK_EVENTS": (8, "Recent events included in advisory packets."),
    "STDERR_CHARS": (1500, "Tail of subprocess errors retained for diagnostics."),
    "STDOUT_CHARS": (500, "Tail of subprocess output retained for diagnostics."),
    "ERROR_CHARS": (2000, "Length of advisory exception descriptions."),
    "REPORT_CHARS": (300, "Length of a race worker error report."),
    "NOTE_CHARS": (200, "Short race and secondary-solver notes."),
    "NAME_ERROR_CHARS": (32, "Name prefix retained in profile-4 diagnostics; admission still checks the full name."),
    "WASM_LOCALS": (64, "Default register allocation pool in generated WebAssembly."),
    "WASM_PAGES": (4, "Default WebAssembly memory pages; the format's own maximum remains fixed."),
})


def positive(value, name):
    if type(value) is not int or value < 1:
        raise ValueError(f"{name} must be a positive integer")
    return value


def limit(name):
    default, _ = DEFAULTS[name]
    variable = "ZENO_FCIS_MACHINE_" + name
    raw = os.environ.get(variable)
    if raw is None:
        return default
    try:
        return positive(int(raw), variable)
    except (TypeError, ValueError) as error:
        raise ValueError(f"{variable} must be a positive integer") from error


# Snapshot command costs once so a running invocation sees one immutable set.
_PREFIX = "ZENO_FCIS_MACHINE_"
_unknown = sorted(name for name in os.environ if name.startswith(_PREFIX) and name[len(_PREFIX):] not in DEFAULTS)
if _unknown:
    raise ValueError("unknown machine-code cost setting: " + ", ".join(_unknown))
VALUES = MappingProxyType({name: limit(name) for name in DEFAULTS})
