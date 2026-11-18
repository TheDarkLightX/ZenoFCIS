# Sol 6.1 (xhigh): opt-in witness modes for ZAL's shift judge, so the feedback form can be measured

**Why.**
- The owner's goal: search for the shift the way program synthesis searches for programs, with models proposing and
  the tools deciding. The feedback between them is the loop.
- **Today's measured result (S1, the main experiment).** On trap-class tables seen through 81 of 1,024 rows, a blind
  proposer's wrong first proposals were repaired by the judge's witnesses on 8 of 9 cards (H1c, PASS).
  - The proposers relied on a property of today's witness. `shift_check.check` keeps the **first** failure per
    obligation, in ascending input order (`failures.setdefault`, about line 203 of `integrations/zal/shift_check.py`),
    so a witness at w also certifies every input below w.
  - They also sent deliberate probes to draw low witnesses.
  - How much of the repair came from that prefix channel is unknown. Measuring it needs witness modes that carry less
    or more information.
- **This lane builds the tool change only.** The lead runs the experiment afterwards, with fresh frozen cards.

## Your folder and inputs
- `/home/trevormoc/zf-builds/sol-28-zal-witness-modes-1/` is your only writable place.
  - `repo/` is a local clone on branch `lead/2.8-zal-witness-modes-20261115` at `3f856596`: ZAL with the shift judge
    used by today's runs. There is no remote.
  - `logs/` and `tmp/` are yours.
- **Do not read** anything under `/home/trevormoc/zf-builds/lead-28-*-cards/`. Use only the repository's own
  examples and tests.

## What to build. Tests first; each part a commit with its tests.
**A `--witness-mode` option on `run.py shift-check`,** with matching keyword arguments on `shift_check.check`.
- **`first` (the default):** today's behaviour. Every output byte must be identical to `3f856596` when the option is
  absent or set to `first`. Check this with a differential run over every shift example and test fixture in the
  repository.
- **`random` with `--witness-seed S`:**
  - For each failed obligation, report one failing input chosen uniformly at random from all failing inputs of that
    obligation, by a stated deterministic PRNG and the seed.
  - The verdict must be the same as in `first` mode.
  - The judge must find every failing input to choose uniformly, so state what the extra work is, and charge it to
    the meter.
  - Report nothing else about the other failures: no count and no prefix.
- **`first-k` with `--witnesses K`:** the K smallest failing inputs per obligation, in ascending order, plus the exact
  count of failing inputs per obligation.
  - K is the caller's choice, a positive integer, with no hidden cap. A bound on output size is named and measured.
- **The evidence card records the mode,** with its seed or K, so a replay reproduces the same witnesses.
  - Replay must refuse a mode mismatch by name.
  - Store the mode in the evidence so that `first`-mode evidence stays byte-identical to today's.
- **Exactness:** the verdict (Found, Refuted, Unknown) is identical across modes on every case. Only the witness
  fields differ. Check this with a differential run over modes on every fixture, plus generated wrong shifts with
  known failure sets (planted counts).
- **Planted defects in production code.** Each must compile, then fail a named test. Restore each byte for byte.
  Plant at least:
  - a `random` mode that is not uniform: it always takes the first;
  - a `first-k` count that is off by one;
  - a `first` mode that changes one output byte;
  - a replay that accepts a mode mismatch.

## Report
`REPORT.md` starts with **DONE** or **INCOMPLETE**. Then give:
- the interface;
- the differential results;
- the extra work per mode, measured on the fixtures;
- the tests and planted defects;
- negative-memory records in `logs/negative-memory.jsonl` (format: `~/.claude/skills/negative-memory/SKILL.md`).

## Rules
- **The tools decide.** Verdicts come only from the judge itself.
- **Wording:** quality assurance on our own open-source tool, run offline.
- **Machine:** Python only, one CPU (14, inherited), nice 19, one process at a time, `python3 -B`, every script under
  `prlimit --as=12884901888`.
- **Disk:** stop below 6 GiB free (`df -B1G /`).
- **No magic numbers.** Every new constant is named, with its reason.
- **No network, no sub-agents, no pushes, no owner questions.** Commit locally.
- **Language:** model output is "generated" or "proposed", never "written".
- **Allocation:** 150 minutes, chosen by the caller. One judge function, three modes, a replay check and their tests;
  the trace option, a comparable change, took about 60 minutes in ME1. Expiry means incomplete; keep finished commits.
  - Final message: at most 15 lines.
