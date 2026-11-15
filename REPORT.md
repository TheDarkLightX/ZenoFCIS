# ZAL follow-up lane A2

Started 2026-11-15 05:08:02 UTC. Caller allocation 300 minutes; expiry 10:08:02 UTC.
Base 01b19b58. Offline, Python only, low priority, serial, no agents or pushes.
Finite verdicts are finite checked on the declared domain. No owner acceptance.

| Item | Status | Evidence |
|---|---|---|
| 1 | DONE | 36 affected tests; A2-01 decoder-skip control caught and restored. |
| 2 | NOT STARTED | |
| 3 | NOT STARTED | |
| 4 | NOT STARTED | |
| 5 | NOT STARTED | |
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
