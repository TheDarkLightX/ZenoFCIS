# ZAL follow-up lane A2

Started 2026-11-15 05:08:02 UTC. Caller allocation 300 minutes; expiry 10:08:02 UTC.
Base 01b19b58. Offline, Python only, low priority, serial, no agents or pushes.
Finite verdicts are finite checked on the declared domain. No owner acceptance.

| Item | Status | Evidence |
|---|---|---|
| 1 | DONE | 36 affected tests; A2-01 decoder-skip control caught and restored. |
| 2 | DONE | 40 affected tests; A2-02 acceptance omission caught and restored. |
| 3 | DONE | 55 affected tests; A2-03 target-admission defect caught/restored. |
| 4 | DONE | 58 affected tests; A2-04 runtime value-bound omission caught/restored. |
| 5 | DONE | 61 affected tests; A2-05 false completion control caught/restored. |
| 6 | NOT STARTED | |
| 7 | NOT STARTED | |
| 8 | NOT STARTED | |
| 9 | NOT STARTED | |
| 10 | NOT STARTED | |
| 11 | NOT STARTED | |
| 12 | NOT STARTED | |
| 13 | NOT STARTED | |
| 14 | NOT STARTED | |
| 15 | NOT STARTED | |
| 16 | NOT STARTED | |
| 17 | NOT STARTED | |
| 18 | NOT STARTED | |

Checks and production-defect controls are logged in logs/. Each control restores
production bytes in finally and checks the SHA-256 before a restored rerun.
The disk stop line is 6 GiB free. Initial free space: approximately 12 GiB.

## Item 1: decoder declarations

Decoder optional for C2-only cards; C1 requires one. Every declared decoder is
evaluated on every valid target answer at every strength. Semantic faults and
outputs outside the declared source universe are decoder failures; C1 separately
checks membership in the source relation. checked_parts records attempted inputs,
attempted answers and decoder declaration/completion. Existing T3 now correctly
names decoder. The independent oracle follows that intentional label change.
Before: 32 existing tests pass; four new regressions fail on the old code.
After: 36 tests pass (item01-after.log). A2-01 restores the old C2 skip; its named
regression fails, production bytes restore exactly, and the restored check passes.
No cost, optimum or unbounded claim. Outputs own their snapshots; counters are
invocation scratch and do not escape through mutable caller aliases.

## Item 2: functional answer relations

Functional existence claims require an explicit accepting_output program and
semantic bound on each functional endpoint. Filtered outcomes, not all function
returns, form the answer set. Faults/non-Booleans refuse; full records compare
canonically. Model and regenerated export endpoints are both exercised. Each
requested claim records its tested case count; a zero-case C1 or C2 is vacuous,
returning Unknown unless another obligation is refuted. Complete enumeration
is retained as completed even when the logical claim is vacuous. No change to
the meaning of nonvacuity or total transfer. Before regressions fail; after 40
checks pass. A2-02 ignores acceptance filtering; the directional test catches it,
then exact bytes restore and pass. Export predicates explicitly use their
existing lowercase outcome class, preserving existing export outputs.

## Item 3: unconditional statement admission

Both endpoint paths, headers and SHA-256 values are verified before the first
work charge. Paths are checked for symlinks before normalization. Exports pin
their model and all six artifacts of the existing factory format; interpretation
still independently regenerates and compares those artifacts. Every list entry
is admitted before evaluating any candidate; source kind, version and accepting
predicate must match. Only verified identities appear in stopped cards, and
source snapshots are rechecked before returning. Admission snapshots are local,
read-only in use and supply no passing verdict. Candidate files name refusals.
Regression copies preserve Gemini's bad digests while using local fixture paths.
Before the new tests reproduce failures; 55 checks pass after, including value
checks affected by the statement adapter. A2-03 substitutes source admission for
target admission; the zero-budget regression catches it and exact restoration
passes. The factory's export-file set is checked against its named format.

## Item 4: candidate faults and retained membership

Every intermediate expression result counts JSON occurrences (including aliases)
against named MAX_VALUE_NODES, imported from the finite relation-entry profile.
Depth reuses the notation nesting profile. Value-size faults are semantic Faults
at the current input, including values later compared down to a scalar. Runtime
canonicalization errors also become Faults. The blowup encoder is Refuted; its
list retains valid-incumbent Found. Following endpoint/scope admission, a refused
candidate is Unknown with its reason and consumed work, and cannot erase another
Found. Invalid endpoint/scope admission still refuses the list, as item 3 requires.
Three new regressions fail before; 58 affected checks pass after. A2-04 removes
the value guard; its named test catches the wrong fault and restoration passes.

## Item 5: list evidence and work

One Work meter owns the invocation total. Serial Allowance views delegate each
charge to it and bound a candidate by min(its allowance, remaining invocation
work). A zero remainder yields NotEvaluated, with verified endpoint identity and
zero work. A zero candidate allowance while invocation work remains yields
Unknown. List cards are constructed from the whole scope: completion is the
conjunction of child completion, work is the exact total, exclusions contain each
Refuted candidate with digest and witnesses, and every summary witness names its
candidate and digest. Found membership survives incomplete coverage; optimality
is unresolved when any candidate is unresolved. No cost ranking or emptiness
claim. Meter/views never escape; result snapshots are owned. Before regressions
fail; 61 affected tests pass after. Budget boundaries (0, exact incumbent cost,
one step into the next candidate, full scope) and all-Refuted lists are checked.
A2-05 copies first-candidate completion; the corrupted-evidence regression catches
it, then production bytes restore and the assertion passes.
