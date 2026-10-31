# Machine-word idioms

Each file states one machine-word identity, or one deliberately false control, in the expression
vocabulary of the machine-code tool (`docs/MACHINE_CODE_SYNTHESIS_27.md`, problem format of profiles 1
and 2). Either side of an entry can seed a machine-code problem: the checker requires every side of
every instance to validate as a profile-2 problem output (at most 64 nodes, depth at most 16).

```sh
python3 -B tools/catalogue_workbench/idioms.py check --dir test-data/machine-code/idioms
python3 -B tools/catalogue_workbench/idioms.py dedup --dir test-data/machine-code/idioms --against test-data/machine-code/kernels
```

## Entry format

Canonical JSON (sorted keys, compact separators, one trailing newline), file name = `name` + `.json`,
exactly these fields:

| Field | Meaning |
| --- | --- |
| `schema` | `zeno-fcis/machine-idiom/1` |
| `name`, `family` | lowercase hyphenated slugs, at most 63 characters |
| `summary` | at most 200 printable ASCII characters, original wording |
| `kind`, `expected` | `identity` with `holds`, or `negative-control` with `refuted` |
| `inputs` | one to three distinct input names |
| `lhs`, `rhs`, `precondition` | expressions; `precondition` may be null |
| `parameters` | null, or `{"name": "k", "values": [...]}` for a parameter family |
| `syllabus` | sorted ids from `tools/catalogue_workbench/catalogue/syllabus_adm2.json`, often empty |
| `ontology_classes` | sorted subset of `BooleanResult`, `ExactIntegerArithmetic`, `MachineIdiom`, `NegativeControl`, `PureFunction`, `RequiresCarry`, `RequiresHighMultiply`, `SignedModular64`, `UnsignedModular64`; always `PureFunction` and the class of the kind |
| `sources` | one to eight `{"citation": ...}`; a book section, a named web reference, or "found by bounded rule discovery and rechecked here" |

The claim: for every assignment of 64-bit words to the inputs on which the precondition is nonzero
(every assignment when it is null), `lhs` and `rhs` are equal. Every input must occur somewhere.
Where a meaning is not directly expressible (a quotient, say), an extra input carries it and the
precondition pins it down: `q` with `3q <= x < 3q + 3` is floor(x / 3).

A parameter family is one file. In its expressions a shift count may be the string `"k"` (the value)
or `"64-k"` (64 minus the value); nothing else may use the parameter, and every listed value must give
counts in 0..63. Constants that depend on k are written with shifts, such as `["shl", ["const","1"], "k"]`
for 2^k. The checker instantiates every listed value; the family holds when every instance holds and is
refuted when any instance is, and its witness then names the value of `k`.

## What a check establishes

Each entry's result has `name`, `z3_64`, `witness`, `reason` (why a result is inconclusive),
`exhaustive` and `verdict_matches_expected`, which compares `z3_64` with `expected`.

- `z3_64`: Z3 on the machine-code checker's own 64-bit encoding (`verify2._ast_smt`). `holds` means the
  mismatch query is unsatisfiable and the precondition is satisfiable: solver-attested for 64-bit
  words, not a proof certificate and not a theorem for other widths. `refuted` carries a witness that
  was replayed on the checker's concrete semantics (`verify2._ast_concrete`). A timeout (60 s per query
  by default, `--timeout-ms`), an unknown answer, a replay mismatch or an unsatisfiable precondition is
  `inconclusive`, never `holds`.
- `exhaustive`: every assignment at width 8 (one or two inputs) or 6 (three inputs), with each literal
  read at that width: a constant modulo 2^w, a shift count k as k mod w when k < 32 and as (k - 64)
  mod w otherwise. Both readings are the identity at w = 64, and they keep small constants, all-ones,
  repeating byte patterns, small counts and counts written 64 - j faithful. Other literals (32-bit
  splits, magic multipliers) have no faithful small-width analogue. This is finite evidence about a
  related smaller statement, reported separately; it never decides `verdict_matches_expected`.
  `inputs_checked` counts the admitted assignments; family instances with the same reading run once.
- Duplicates: two entries are duplicates when, for some instances, a bijective renaming of inputs
  (and possibly swapped sides) makes the preconditions equivalent and both sides equivalent under
  them, decided by Z3 after fingerprints propose the pair. Entries of different arity never match.
  For valid identities this means one entry per function on a given domain.

`check` exits 0 only when every file validates, every 64-bit verdict matches `expected`, and no
duplicate or undecided pair remains; otherwise 1, and 65 for an unusable directory.

`dedup --against PATH` compares the catalogue with a file or directory of other entries and exits 0
when nothing is duplicated, undecided or unreadable. It accepts `zeno-fcis/machine-idiom/1` entries
(checked for duplicates as above), `zeno-fcis/machine-kernel/1` entries and bare
`zeno-fcis/machine-problem/1` or `/2` problems. For a kernel or problem it reports, as
`covered_by_kernel`, every idiom side that computes the same total function as one of its outputs
(idiom inputs mapped injectively onto the kernel's inputs, precondition ignored). Profile-3 memory
problems are listed as skipped. To deduplicate an external catalogue, convert it to this entry format
and pass its directory.

## Contents

133 entries: 115 identities and 18 negative controls in 25 families. 18 entries are parameter
families, 1,243 instances in all. HD is Warren, *Hacker's Delight*, 2nd edition (2013); TAOCP is
Knuth, *The Art of Computer Programming*, Vol. 4A. Entries cite sections only; no book text is
reproduced. The full check takes about a minute on two shared cores.

| Family | Identities | Controls | Sources |
| --- | ---: | ---: | --- |
| abs-sign | 7 | 1 | Bit Twiddling Hacks, HD 2-4, HD 2-8, HD 2-9, HD 2-10 |
| add-logic | 9 | 1 | HD 2-2, HD 2-21, HD 5-1 |
| alignment | 3 | 0 | HD 2-11, HD 3-1, HD 3-3 |
| average | 5 | 1 | HD 2-5 |
| bit-permutation | 3 | 0 | HD 2-20, HD 7-1 |
| boolean-algebra | 10 | 0 | Bit Twiddling Hacks, HD 2-1, HD 2-20, TAOCP 7.1.1, TAOCP 7.1.3 |
| byte-search | 5 | 3 | Bit Twiddling Hacks, HD 6-1 |
| carry-overflow | 5 | 1 | HD 2-13, HD 2-16 |
| comparison-predicates | 6 | 0 | Bit Twiddling Hacks, HD 2-12 |
| constant-construction | 2 | 0 | rule discovery |
| discovered-cancellation | 2 | 1 | rule discovery |
| division-by-constant | 6 | 2 | HD 10-1, HD 10-2, HD 10-8, HD 10-16, HD 10-17 |
| gray-code | 1 | 0 | HD 2-1, HD 13-1 |
| interval-membership | 5 | 3 | HD 4-1, LLVM InstCombine and ConstantRange |
| min-max | 7 | 2 | HD 2-19, TAOCP 7.1.1 |
| multiply-by-constant | 5 | 1 | Bit Twiddling Hacks, HD 8-4 |
| negation-complement | 3 | 0 | HD 2-2 |
| packed-lanes | 2 | 0 | HD 2-18 |
| population-count | 3 | 1 | HD 5-1, HD 5-2 |
| power-of-two | 3 | 0 | Bit Twiddling Hacks, HD 2-1, HD 5-4 |
| rightmost-bits | 10 | 0 | HD 2-1 |
| rotation | 1 | 1 | HD 2-15 |
| saturating | 4 | 0 | HD 2-13, HD 2-19 |
| sign-extension | 4 | 0 | HD 2-6, HD 2-7 |
| zero-tests | 4 | 0 | HD 2-12 |

Field exchanges such as adjacent bits, nibbles or 32-bit halves are instances of `delta-swap`
(k = 1, 4 or 32 with the matching mask). Two controls hold at width 8 by design and are refuted at
64 bits: `adding-256-is-not-identity` (256 reads as 0) and `zero-byte-test-is-not-a-location-mask`
(one byte has no borrow from a lower byte). They show that small-width agreement is not evidence.

## Left out

- Undecided, so not entries: floor(x / 3) as the high word of x * 0xaaaaaaaaaaaaaaab (built from
  32-bit halves) shifted right by 1, inconclusive after 600 s; its 32-bit-dividend form
  (x * 0xaaaaaaab) >> 33, inconclusive after 60 s; the remainders derived from either.
- Beyond the 64-node, depth-16 problem limits (expressions have no sharing): full 64-bit bit
  reversal, leading-zero count and bit length (a six-step smear), round up to a power of two, outer
  perfect shuffle and unshuffle, remainder modulo 255 by summing bytes, a second form of the full
  trailing-zero count, and eight-lane byte addition (the four-lane 16-bit form is included).
- Flag-guarded instruction rewrites, such as carry-chain cancellations with ADC and SBB or XOR -1
  followed by SBB -1 as NEG: their side conditions are flag liveness in the consuming program, which
  no precondition on input values can state. Their value content, such as -x = ~x + 1, is covered.
- Rearrangements and specializations of included entries, such as x | y = (x & ~y) + y,
  ~x = -x - 1, ~(x ^ y) = (x & y) - (x | y) - 1, the negative absolute value, and x = 0 as the
  equality test at y = 0.
