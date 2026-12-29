# Narrow CTZ: alternative bit-set candidate — 2026-12-02

Pins: ZenoFCIS main 4160086fb9d19f3ebe25047e69b1caa467aa74fd, experimental parent 0c1c289aaa306d06dc116662d6ff6dec749d9b05; Wasmtime main d444c7d3268576bd9e0c98e0d420830ac587ce60. Existing qualification run 46571426352 rechecked: independent-profile, pinned-cranelift-baseline, isolated-isle-mid-end-patch all success. Machine-code WIP branch head 3267216ee68bed6eeb541ef5e20dc3fa1e599b98. Main verifier files tools/machine_code/verify.py and verify2.py blobs d621647fde35840b93460876f3bf74db158976d7 and a51c7facbb8ac11b7b851bf998aee4d2b0cc46fa do not expose BSF/BTS. This is a separate local bounded search, not a native ZenoFCIS search execution. Wasmtime lower.isle and ctz.clif blobs remain e9c6c6f27681b7d6489c66d1048dcf4c963f0f3f and 3a3b1e441eeb2064780f25d56fbd6ee1e5fd0d71. x64 assembler meta/src/instructions/bitmanip.rs blob d25cc65f967f7c1d354af21883922b4f0feffefe contains BT but not BTS; no generated helper identified and no ISLE adaptation built.

## Declared model and actual execution

Input: arbitrary RDI, logical width n=8 or 16. Return EAX (zero-extended RAX) equals least set bit index in low n bits, n for zero. RDI scratch and arithmetic flags dead; no data memory, valid SysV RET stack, x86-64 register form, no BMI1 requirement. Signedness irrelevant; ADD is modular; zero source for BSF explicitly fails. No poison/LLVM contract or whole ISA proof. Enumerate one immediate OR/BTS/XOR/ADD/AND on DI or EDI, all single-bit constants in operand width, then BSF EDI,EAX and RET. 2 widths * 5 operations * (16+32) = 480 candidates. For each, ask QF_BV existence of a zero BSF source or unequal result over arbitrary x:BV32. DI writes preserve bits 31:16, EDI writes clear high RDI (unobserved). Z3 via libz3.so.4 sha256 7accc397d4ac387468b09489bdaff9d82bfac4ca6a7e339b8fbb2167edf9c1c0: 474 SAT, 6 UNSAT, 0 unknown. SAT verdicts not saved witnesses. Proof conditional on the instruction semantics.

Deduplicated survivors, GNU as and objdump actual bytes (including RET, not CLIF costs):

| width | pre-op | exact bytes | bytes | native checks |
|---|---|---|---:|---:|
| 8 | OR16 | 6681cf00010fbcc7c3 | 9 | 4096 |
| 8 | BTS16 | 660fbaef080fbcc7c3 | 9 | 4096 |
| 8 | OR32 | 81cf000100000fbcc7c3 | 10 | 4096 |
| 8 | BTS32 | 0fbaef080fbcc7c3 | 8 | 4096 |
| 16 | OR32 | 81cf000001000fbcc7c3 | 10 | 1048576 |
| 16 | BTS32 | 0fbaef100fbcc7c3 | 8 | 1048576 |

All 2,113,536 actual native calls matched independent bit-loop reference; exhaustive logical inputs x 16 selected upper patterns, not exhaustive over all upper bits. No memory BTS forms admitted. BTS saves 2 bytes vs OR32 fixed ABI, not a compiler integration result or global optimum.

## Performance negative memory

AMD EPYC 9V74 virtualized CPU 1, GCC 14.2.0; hand-written aligned assembly loops, 16 OR/BTS+BSF recurrence operations per iteration, 32768 iterations; one or four recurrence chains; 40 randomized paired blocks and 4 warmups per each of 8 contexts. BTS padding adds a real 2-byte NOP per operation to equalize body byte lengths; no pure layout control. Aggregate outputs matched between variants in every pair, not a separate per-call timing oracle. Median elapsed time reduction (negative means slower):
| width | chains | BTS padded | median | descriptive 95% interval |
|---|---:|---|---:|---|
|8|1|no|-52.35%|[-55.88,-50.00]%|
|8|1|yes|-53.79%|[-54.32,-49.30]%|
|8|4|no|-77.77%|[-77.79,-77.75]%|
|8|4|yes|-77.75%|[-77.79,-77.73]%|
|16|1|no|-50.00%|[-54.45,-50.00]%|
|16|1|yes|-50.02%|[-54.43,-49.99]%|
|16|4|no|-77.73%|[-77.76,-77.72]%|
|16|4|yes|-77.76%|[-77.78,-77.75]%|

Intervals are descriptive bootstrap medians, not multiplicity-adjusted. No PMU, application or compiler-generated timing; no mechanism or general hardware claim. Reject BTS for speed, retain size and proof evidence. Do not add assembler BTS support solely for this candidate; original OR qualification and adverse findings unchanged. No upstream/main mutation. Next distinct research direction: fuse narrow ctz + uextend where legal, or select a different bit-manipulation idiom, with compiler-level guard and robust profitability. Human review and contributor approval remain prerequisites to any upstream submission.

## Replay

Conversation artifact ctz-alternative-20261202.zip SHA256 7616602a04f2cbf9e5227c35009668228a549a94ee902a501cd24c9e6f797cbe contains complete search.py, native.py, bench.py, generated assembly, object, disassembly, all 480 SMT queries/verdicts, six exact body hashes, native check receipts, 320 raw timing pairs, summary, host/toolchain and original compiler objects for provenance. Run sha256sum -c SHA256SUMS; python3 search.py; python3 native.py; python3 bench.py (adjust taskset CPU if necessary). Timing not expected bit-identical.

Independent minimal model-replay algorithm: define C_n(x) as nested ite testing each bit from lowest to highest, returning n if all zero. For each n in {8,16}, operand width k in {16,32}, op in {or,bts,xor,add,and}, i in [0,k), define y = op(x,1<<i) on low k bits (BTS equivalent to OR in register model), preserving bits 31:16 if k=16. Query (y=0) OR (C_32(y) != C_n(x)). Verify the six survivors via GNU as and native oracle above. Rejected families remain in the full query archive.
