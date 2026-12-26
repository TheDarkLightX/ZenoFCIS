# CTZ native replay on Intel — 2026-12-20

Continuation of a6d9587ae5af7143d841b98c69f158a8c5730a76 and d188fe065a543f9cceab26419468f90cddfac714. No new lowering or synthesis. Wasmtime pin 150776ea0b44aca413f97aa259968c9c7da83649; ZenoFCIS qualification harness bd2182490b3728940f583f261e720ef8ab5dd08b; ZenoFCIS main d490124fd4bdff63bc2130d4129adfa181eff3f5. CI run 50575154050, artifact 17344388989, archive SHA256 cf2035572637701e7e89ff4f1353b44daadbd2cea4481f85f3d83a17c38decf5.

## Fresh native results

Intel Xeon Platinum 8370C, KVM, Linux 6.18.64, GCC Debian 14.2.0-19, pinned logical CPU 0, BMI1 present. Four speed-mode objects, checked against previous audit hashes before linking and against the linked .text bytes at symbol addresses 0x1800, 0x1840, 0x1880, 0x18c0 respectively. All aligned to 64 bytes. No instruction bytes changed. Four functions × 65536 logical inputs × 64 high-bit patterns = 16,777,216 native calls, zero mismatches. This is exhaustive in logical i16 inputs at sampled upper register patterns, not exhaustive in physical registers or flags; no new SMT/VeriISLE proof.

Generic 35 -> 18 bytes; BMI1 26 -> 19 bytes. 24 randomized-order paired timing trials, 4,000,000 calls per function per trial; includes indirect calls, loads, accumulator, frame overhead, and shared VM noise. Median paired baseline/candidate ratios: generic 1.112668 (min 0.708667, max 1.983575; 16/24 faster); BMI1 1.096034 (min 0.702542, max 1.340897; 14/24 faster). The aligned AMD run previously gave 1.005 and 0.9523, respectively. Do not claim robust throughput improvement or elimination of BMI1 regression. No upstream submission; retain candidate for controlled benchmarking and personal contributor approval. Source main pins unchanged; upstream fork lookup still 404; issue search empty.

## Reproduction

Use the aligned replay harness from the Dec 19 native replay package, filter audit objects to mode=speed, and verify linked bytes: extract linked .text with objcopy, get its VMA with objdump -h, get symbol addresses with nm -n, require each address modulo 64 == 0, then compare SHA256 of each exact function-length slice to text_sha256 in the audit. Input archive and audit are available via the above CI and a6d9587 evidence checkpoint. Run with the same affinity and seed. For the original C harness and Python runner used in this replay, hashes are 8244832a9acb7b437d54ffc4e2ba3ab99e5833d9c87dd4b6088cd5ad0b55b6e7 and 9d0f2dcc5855934153eb8e498b3d1859bab10868f353963a4d740588116ef2c7. Raw CSV SHA256 0c663d0161db770e55c98d87a1ebb614a12ff80c3032dc2a8f65d3b557d13655.

Raw observations (elapsed ns; order encodes permutation of four functions, leading zero omitted):

```csv
checks,16777216,0
trial,order,baseline_generic,patched_generic,baseline_bmi1,patched_bmi1
0,2013,8895107,10320683,6968615,7592560
1,2310,8817418,6163364,6232443,8871276
2,3012,5900586,6597396,9057283,7002569
3,3201,6440352,8087786,5857147,5584098
4,213,6778443,5874558,7044511,8865624
5,3210,7728904,6540547,8145113,7173669
6,213,7488840,6650524,7488704,7744564
7,1230,7143267,7163951,6748523,6315795
8,1032,8900643,9460827,6756870,7125052
9,2310,6546439,8670146,6751575,8362606
10,3210,8944760,7328051,8408453,6833859
11,2301,7031512,9922164,9778990,8598280
12,3201,7876941,6995496,8553206,6884081
13,3201,9710478,7481455,9870052,12957211
14,1032,10265955,5175482,8017818,7136124
15,1230,7954342,5214214,8871304,6615946
16,231,7190031,6736464,8187221,6862117
17,2310,6502378,6334397,8949419,7517634
18,3021,5802740,6096927,6354514,6617515
19,312,6009249,5466261,6435778,5674446
20,3021,6591278,5563240,6124291,6360801
21,3102,6743600,6180636,7006324,6223436
22,123,7243554,5514004,5879998,6837952
23,1023,5865729,5105633,6047446,5222975
```
