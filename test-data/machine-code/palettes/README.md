# Instruction palettes

A palette is the list of at most 32 instruction forms that exact search and `realize` may use. Each file here is
a *family* palette: written once for an idiom family, then measured against every register problem of the
kernel library (`../kernels/`) with the same target and input/output shape. The problem-specific palettes that
produced each library kernel stay inside that entry's `problem.grammar`.

```sh
python3 -B tools/catalogue_workbench/palettes.py validate --dir test-data/machine-code/palettes
python3 -B tools/catalogue_workbench/palettes.py measure --palette FILE --out NEW_FILE [--problem NAME]... [--artifacts DIR]
```

## Format

`zeno-fcis/machine-palette/1`, canonical JSON (sorted keys, no spaces, one final newline) in `<name>.json`:
`name`, `target`, `family`, `summary`, `forms` (problem-grammar syntax, at most 32), `inputs` and `outputs` (the
shape the forms' registers assume), `rules` (short design notes) and `measured`: the `budget`, the `date`, the
SHA-256 of every `tools/machine_code/*.py` file at measurement, and one outcome per library problem.

`validate` checks the closed schema, and that each form and the whole list pass the machine-code tool's own
problem validator, proposal encoder (no duplicate encodings) and checker palette rule. Every outcome must name a
library entry of the same target and shape, carry its current cost, and have a status that follows from the costs.

## Measurement

Each library problem keeps its specification, `max_instructions` and objective; only its grammar is replaced by
the palette. Exact search then runs once at 100,000 candidates, 128 checks, 60 s and a 2,000 ms solver limit, one
process at a time under `nice -n 10`. The found cost is compared with the library cost by the problem's objective
first and then the other cost, as the search ranks candidates.

- `reached-library-cost`, `below-library-cost`, `above-library-cost`: a checked kernel at that cost.
- `none-within-budget`: no checked kernel. With `stop_reason` `grammar-exhausted`, the search enumerated the
  palette up to `max_instructions` with every checker verdict decided, so no program in this palette up to that
  length computes the function, under the registered model and the search's footprint rules (see below). With
  `budget-exhausted` the question stays open.
- `refused`: the tool refused the problem.

`seconds` is the wall time of the search command and `proposed` the candidates it proposed.

## Results

Each palette was first measured on 2026-10-31 against the 65-entry library: 110 searches, about 16 minutes of
search time. That measurement found the kernels below the library cost listed further down, and the library
adopted seven of them. The palettes whose library problems changed were then measured again, the same day, against
the 66-entry library (112 searches in all now); the two x86 palettes of shape 2-1 were measured once more after
`nlz-equal-x86` was replaced. The remeasured searches reproduced every earlier found
cost; only the library costs and therefore the statuses moved, and one new problem (`saturating-add-sbb-x86`) was
added to the two x86 palettes of its shape.

| Palette | Forms | Shape | Problems | Reached | Below | Above | None, exhausted | None, budget | Refused | Search s |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `rv64i-rightmost-bits` | 16 | 1-1 | 12 | 10 | 0 | 0 | 2 | 0 | 0 | 15 |
| `rv64i-sign-abs` | 13 | 1-1 | 12 | 2 | 0 | 0 | 10 | 0 | 0 | 13 |
| `rv64i-compare-select` | 14 | 2-1 | 12 | 4 | 0 | 0 | 6 | 2 | 0 | 81 |
| `rv64i-carry-saturation` | 14 | 2-1 | 12 | 4 | 0 | 0 | 6 | 2 | 0 | 69 |
| `rv64i-carry-chains` | 12 | 4-2 | 2 | 2 | 0 | 0 | 0 | 0 | 0 | 1 |
| `x86-rightmost-bits` | 16 | 1-1 | 13 | 9 | 0 | 0 | 1 | 3 | 0 | 76 |
| `x86-sign-abs` | 14 | 1-1 | 13 | 2 | 0 | 0 | 9 | 2 | 0 | 140 |
| `x86-compare-select` | 14 | 2-1 | 17 | 4 | 0 | 0 | 2 | 11 | 0 | 260 |
| `x86-carry-saturation` | 13 | 2-1 | 17 | 1 | 1 | 1 | 5 | 9 | 0 | 309 |
| `x86-carry-chains` | 10 | 4-2 | 2 | 2 | 0 | 0 | 0 | 0 | 0 | 2 |

Shape is inputs-outputs. "None, exhausted" means none in the palette up to the length bound; "None, budget" means
the budget ran out first. The search skips candidates by its footprint rules. They are argued exact in
`tools/machine_code/footprint.py` and tested only on small cases (every skip justified with Z3 on grammars of at
most eight forms and three instructions and on the six memory kernels of at most five, and agreement with `realize`
on problems of at most 20,000 sequences), so for palettes of this size the statement is the result of an exhaustive
search under those rules, not a proof of minimality. `realize`, which asks the solver directly without those rules,
is the route to a proof. No outcome had an undecided checker answer, a tool error or a timeout (those would read
`grammar-exhausted-undecided`, `tool-error` or `process-timeout`). A family palette reached or beat the library cost
on 22 of 50 RV64I and 19 of 62 x86 measurements. Every budget stop was on a problem whose library kernel has at
least 8 instructions (RV64I) or 5 (x86). A reached or lower cost says nothing about programs outside the palette.

Found below the library cost by the first measurement. Each kernel was checked, emitted and replayed during
measurement, and no cheaper program in its palette up to the problem's length bound was found by a search that
exhausted the palette under the footprint rules above. All passed the calling-convention gate A-01 to A-07. The x86
kernels agreed natively on 512 vectors each; the RV64I kernels were not run natively.

| Problem | Palette | Kernel | Cost | Library then | Library now |
| --- | --- | --- | --- | --- | --- |
| `is-power-of-two-rv64i` | `rv64i-rightmost-bits` | `addi t0,a0,-1; xor t1,a0,t0; sltu a0,t0,t1` | 16 B, 3 I | 24 B, 5 I | adopted |
| `sign-rv64i` | `rv64i-sign-abs` | `slt t1,zero,a0; srai t0,a0,63; add a0,t0,t1` | 16 B, 3 I | 20 B, 4 I | adopted |
| `isolate-lowest-clear-bit-x86` | `x86-rightmost-bits` | `mov rax,rdi; add rax,1; or rax,rdi; sub rax,rdi` | 14 B, 4 I | 18 B, 5 I | adopted |
| `trailing-zeros-mask-x86` | `x86-rightmost-bits` | `mov rax,rdi; sub rax,1; or rax,rdi; sub rax,rdi` | 14 B, 4 I | 18 B, 5 I | adopted |
| `sign-x86` | `x86-sign-abs` | `mov rax,rdi; sar rax,63; neg rdi; adc rax,rax` | 14 B, 4 I | 21 B, 6 I | adopted |
| `umax-x86` | `x86-compare-select` | `cmp rdi,rsi; mov rax,rsi; cmovae rax,rdi` | 11 B, 3 I | 27 B, 8 I | adopted |
| `umax-x86` | `x86-carry-saturation` | `sub rdi,rsi; sbb rax,rax; or rax,rdi; add rax,rsi; adc rax,0` | 17 B, 5 I | 27 B, 8 I | not adopted: the 11-byte form is smaller |
| `saturating-add-x86` | `x86-carry-saturation` | `add rdi,rsi; sbb rax,rax; or rax,rdi` | 10 B, 3 I | 13 B, 4 I | added as `saturating-add-sbb-x86`; the 2.7 entry stays |

Each adopted kernel is smaller, in bytes and in instructions, than the entry it replaced. The x86 kernels were also
timed against GCC's code before adoption, in diagnostic campaigns that were uncalibrated and are not committed, so
no speed ordering between a kernel and the entry it replaced is claimed (see `docs/CATALOGUE_WORKBENCH_28.md`,
paired timing against GCC). The remaining "below" outcome is `saturating-add-x86`, which keeps its 2.7 bytes beside
the cheaper variant.
