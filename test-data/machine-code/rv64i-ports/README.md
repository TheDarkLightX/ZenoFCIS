# RV64I ports of x86-only library problems

Each JSON file here is a `zeno-fcis/machine-problem/2` (or `/1` for `triple64-rv64i`) problem that restates an
x86-only entry of `../kernels/` for RV64I. The inputs, outputs and objective are copied unchanged from the x86
entry, so the mathematical function is the same. The grammar is an RV64I palette written for the port, and
`max_instructions` is the length of the intended RV64I program. RV64I has no flags: carries and comparisons use
`sltu`/`slt`, masks come from `sub` from `zero` or `addi -1`, and selects use xor-and-xor.

Rerun one port from the repository root:

```sh
work=$(mktemp -d)
python3 -B -m tools.machine_code.run open --problem test-data/machine-code/rv64i-ports/smax-rv64i.json --session "$work/s"
python3 -B -m tools.machine_code.run search --session "$work/s" \
  --max-candidates 100000 --max-checks 128 --deadline-ms 60000 --solver-ms 2000
```

## Attempts (2026-10-31)

Round 1 is one exact search per problem at 100,000 candidates, 128 checks, 60 s and a 2,000 ms solver limit. Costs
are bytes including the return, then body instructions. "Grammar exhausted" with every checker verdict decided means
that the search found no cheaper program in that palette up to `max_instructions`, under the registered RV64I model
and the search's footprint rules. The search skips candidates by its footprint rules. They are argued exact in
`tools/machine_code/footprint.py` and tested only on small cases (every skip justified with Z3 on grammars of at
most eight forms and three instructions and on the six memory kernels of at most five, and agreement with `realize`
on problems of at most 20,000 sequences), so for palettes of this size the statement is the result of an exhaustive
search under those rules, not a proof of minimality. `realize`, which asks the solver directly without those rules,
is the route to a proof. It says nothing about programs outside the palette. The RV64I kernels are not run natively
here.

| Port | x86 entry | Forms | Max | Result | Proposed | Search s | Stop |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `triple64-rv64i` (profile 1) | `triple64-x86` | 6 | 4 | 12 B, 2 I, admitted | 8 | 0.5 | grammar exhausted |
| `sub128-rv64i` | `sub128-x86` | 7 | 4 | 20 B, 4 I, admitted | 123 | 0.6 | grammar exhausted |
| `unsigned-difference-or-zero-rv64i` | `unsigned-difference-or-zero-x86` | 8 | 4 | 20 B, 4 I, admitted | 351 | 0.6 | grammar exhausted |
| `smax-rv64i` | `smax-x86` | 9 | 5 | 24 B, 5 I, admitted | 1,944 | 0.9 | grammar exhausted |
| `minmax-rv64i` | `minmax-x86` | 8 | 6 | 28 B, 6 I, admitted | 5,381 | 1.4 | grammar exhausted |
| `signed-saturating-add-rv64i` | `signed-saturating-add-x86`, also the `-adc` and `-sbb` variants (same specification) | 8 | 8 | 36 B, 8 I, admitted | 62,768 | 35.7 | grammar exhausted |
| `signed-saturating-sub-rv64i` | `signed-saturating-sub-adc-x86` and `-sbb-x86` (same specification) | 8 | 8 | 36 B, 8 I, admitted | 73,536 | 34.6 | grammar exhausted |
| `packed-u16x4-add-rv64i` | `packed-u16x4-add-x86` | 12 | 13 | none | 64,618 | 60.3 | budget (deadline) |
| `zero-byte-mask-rv64i` | `zero-byte-mask-x86` | 10 | 12 | none | 100,000 | 48.3 | budget (candidates) |

The two signed saturating kernels select with the register form of `sra`: a 0/-1 overflow mask `m` shifts the
sum by 63 or 0, and `xor` with `m << 63` turns the sign mask into INT64_MIN or INT64_MAX.

Admission: every admitted kernel passed the exact-contract duplicate check against the library (no RV64I entry
computes the same function), the calling-convention gate A-01 to A-07 (`qualified`), and `library add`, which
replays the artifact. Native runs: not run (RV64I).

Round 2 asked `realize --rules` for the two budget failures, below the intended program's cost plus one byte,
with 5 s per query and a 150 s deadline:

| Port | Bound | Lengths unsat | Lengths inconclusive (solver timeout) | Seconds |
| --- | --- | --- | --- | --- |
| `packed-u16x4-add-rv64i` | below 57 bytes | 0 to 5 | 6 to 13 | 52.5 |
| `zero-byte-mask-rv64i` | below 53 bytes | 0 to 5 | 6 to 12 | 44.9 |

So no kept program of length 0 to 5 exists in those palettes below those bounds, under the registered model. The
longer lengths are undecided; this is a budget limit, not evidence that no kernel exists. The intended programs
need 13 and 12 instructions: building a byte- or lane-periodic 64-bit mask without LUI or a multiply takes 6 or 7
instructions. Round 3 was not run: splitting these palettes or changing the idiom family does not shorten them,
and the 8-instruction signed saturating kernels already took 62,768 and 73,536 of the 100,000 candidates.
