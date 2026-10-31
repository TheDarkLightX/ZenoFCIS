# Paired timing against GCC -O2

- Status: **uncalibrated**. The recording machine, its load, compiler and call ABI only.
- CPU: Intel(R) Xeon(R) Processor @ 2.80GHz, 2 logical CPUs; sessions pinned to 1, the recorder to [0]; scheduling SCHED_FIFO priority 1; flags constant_tsc, hypervisor, nonstop_tsc, tsc_known_freq; governor not exposed.
- Kernel 6.18.44-fc-v185; gcc (Ubuntu 13.3.0-6ubuntu2~24.04.1) 13.3.0; Python 3.13.18.
- Load average 0.80, 0.94, 0.94 at the start and 1.55, 1.19, 1.03 at the end.
- 20 sessions of 6 pairs, 2,000,000 calls per arm, seed 20261102; m = 76 comparisons, family alpha 1/20, margin 1/50, interval ranks [3, 18].

| Mode | Null copy (want practically_equivalent) | Planted 8 imul (want regressed) | Calibrated |
| --- | --- | --- | --- |
| latency | inconclusive, 0.995018 [0.987161, 1.037157] | regressed, 4.978835 [4.134995, 5.031527] | no |
| throughput | inconclusive, 0.998893 [0.966169, 1.040840] | regressed, 1.331821 [1.238744, 1.374668] | no |

Ratio is kernel time over GCC time: below 1 is faster. Intervals are rounded outward.

In a mode whose controls did not pass, no kernel is classified: each ratio there is shown only as an uncalibrated observation, which is not a speed claim.

| Kernel | Bytes | Instructions | Latency | Throughput |
| --- | --- | --- | --- | --- |
| `abs-x86` | 11 | 3 | withheld; uncalibrated observation 1.003563 [0.981322, 1.013679] | withheld; uncalibrated observation 0.996267 [0.987241, 1.011089] |
| `add-carry-out-x86` | 13 | 4 | withheld; uncalibrated observation 0.978451 [0.669731, 1.010446] | withheld; uncalibrated observation 0.993507 [0.766033, 1.003420] |
| `add128-x86` | 13 | 4 | withheld; uncalibrated observation 0.838136 [0.821419, 0.873014] | withheld; uncalibrated observation 0.858911 [0.845666, 0.879600] |
| `add64-x86` | 5 | 1 | withheld; uncalibrated observation 1.001845 [0.973739, 1.015081] | withheld; uncalibrated observation 1.000278 [0.963919, 1.030965] |
| `average-ceiling-unsigned-x86` | 19 | 6 | withheld; uncalibrated observation 1.019716 [0.981202, 1.103631] | withheld; uncalibrated observation 0.998396 [0.961735, 1.016956] |
| `average-floor-unsigned-x86` | 19 | 6 | withheld; uncalibrated observation 1.009159 [0.993398, 1.091091] | withheld; uncalibrated observation 1.003197 [0.986469, 1.047557] |
| `clear-lowest-run-of-ones-x86` | 18 | 5 | withheld; uncalibrated observation 0.829580 [0.816921, 0.844983] | withheld; uncalibrated observation 0.829884 [0.819545, 0.859960] |
| `clear-lowest-set-bit-x86` | 11 | 3 | withheld; uncalibrated observation 0.993623 [0.981464, 1.011161] | withheld; uncalibrated observation 0.995609 [0.981537, 1.008030] |
| `clear-trailing-ones-x86` | 11 | 3 | withheld; uncalibrated observation 0.996593 [0.977147, 1.022012] | withheld; uncalibrated observation 0.998170 [0.970543, 1.015448] |
| `is-power-of-two-x86` | 28 | 8 | withheld; uncalibrated observation 0.910937 [0.890836, 0.937515] | withheld; uncalibrated observation 0.834883 [0.820875, 0.915935] |
| `isolate-lowest-clear-bit-x86` | 14 | 4 | withheld; uncalibrated observation 0.833953 [0.816677, 0.848698] | withheld; uncalibrated observation 0.830838 [0.819815, 0.840650] |
| `isolate-lowest-set-bit-x86` | 10 | 3 | withheld; uncalibrated observation 0.999289 [0.982891, 1.011927] | withheld; uncalibrated observation 0.997212 [0.970403, 1.020338] |
| `lowest-set-bit-trailing-mask-x86` | 11 | 3 | withheld; uncalibrated observation 0.998464 [0.981351, 1.013309] | withheld; uncalibrated observation 0.999209 [0.987107, 1.027731] |
| `minmax-x86` | 18 | 5 | withheld; uncalibrated observation 0.834188 [0.822688, 0.926985] | withheld; uncalibrated observation 0.874502 [0.848043, 0.964950] |
| `nlz-equal-x86` | 20 | 6 | withheld; uncalibrated observation 1.005096 [0.992002, 1.049704] | withheld; uncalibrated observation 1.005401 [0.994043, 1.026960] |
| `nlz-greater-or-equal-x86` | 21 | 6 | withheld; uncalibrated observation 1.007034 [0.989182, 1.042768] | withheld; uncalibrated observation 0.999529 [0.984751, 1.014564] |
| `nlz-less-x86` | 21 | 6 | withheld; uncalibrated observation 1.004869 [0.998563, 1.015721] | withheld; uncalibrated observation 1.013032 [0.991408, 1.034206] |
| `packed-u16x4-add-x86` | 42 | 9 | withheld; uncalibrated observation 0.596184 [0.570084, 0.603987] | withheld; uncalibrated observation 0.684727 [0.632352, 0.698780] |
| `propagate-lowest-set-bit-right-x86` | 11 | 3 | withheld; uncalibrated observation 1.001144 [0.989128, 1.015934] | withheld; uncalibrated observation 1.001177 [0.987716, 1.024274] |
| `saturating-add-sbb-x86` | 10 | 3 | withheld; uncalibrated observation 0.998240 [0.966636, 1.022517] | withheld; uncalibrated observation 0.996733 [0.966269, 1.012467] |
| `saturating-add-x86` | 13 | 4 | withheld; uncalibrated observation 1.004928 [0.987574, 1.014390] | withheld; uncalibrated observation 1.004888 [0.992842, 1.022599] |
| `set-lowest-clear-bit-x86` | 11 | 3 | withheld; uncalibrated observation 0.996339 [0.968524, 1.012105] | withheld; uncalibrated observation 1.002301 [0.979726, 1.025982] |
| `sign-x86` | 14 | 4 | withheld; uncalibrated observation 0.832488 [0.813646, 0.842121] | withheld; uncalibrated observation 0.833834 [0.814613, 0.862194] |
| `signed-saturating-add-adc-x86` | 22 | 6 | withheld; uncalibrated observation 0.825977 [0.783281, 0.862455] | withheld; uncalibrated observation 0.846504 [0.831994, 0.912542] |
| `signed-saturating-add-sbb-x86` | 25 | 5 | withheld; uncalibrated observation 0.825044 [0.747858, 0.838709] | withheld; uncalibrated observation 0.844811 [0.813991, 0.859791] |
| `signed-saturating-add-x86` | 31 | 7 | withheld; uncalibrated observation 0.829274 [0.813589, 0.849495] | withheld; uncalibrated observation 0.839494 [0.829603, 0.896252] |
| `signed-saturating-sub-adc-x86` | 22 | 6 | withheld; uncalibrated observation 0.832115 [0.789523, 0.841785] | withheld; uncalibrated observation 0.766279 [0.752606, 0.824363] |
| `signed-saturating-sub-sbb-x86` | 25 | 5 | withheld; uncalibrated observation 0.827466 [0.744535, 0.843587] | withheld; uncalibrated observation 0.759902 [0.733958, 0.840162] |
| `smax-x86` | 11 | 3 | withheld; uncalibrated observation 1.001152 [0.987022, 1.014061] | withheld; uncalibrated observation 1.001131 [0.968923, 1.017102] |
| `sub128-x86` | 13 | 4 | withheld; uncalibrated observation 0.838704 [0.804668, 0.864393] | withheld; uncalibrated observation 0.864529 [0.845210, 0.890355] |
| `trailing-zeros-mask-x86` | 14 | 4 | withheld; uncalibrated observation 0.994561 [0.983144, 1.017530] | withheld; uncalibrated observation 1.005732 [0.990443, 1.017361] |
| `triple64-x86` | 5 | 1 | withheld; uncalibrated observation 0.992764 [0.984158, 1.007470] | withheld; uncalibrated observation 0.994666 [0.966110, 1.016735] |
| `umax-x86` | 11 | 3 | withheld; uncalibrated observation 0.995845 [0.903807, 1.011295] | withheld; uncalibrated observation 0.859194 [0.832863, 0.890122] |
| `umin-x86` | 11 | 3 | withheld; uncalibrated observation 0.999967 [0.983254, 1.015791] | withheld; uncalibrated observation 1.002229 [0.983546, 1.013318] |
| `unsigned-difference-or-zero-x86` | 11 | 3 | withheld; uncalibrated observation 0.993023 [0.946691, 1.010444] | withheld; uncalibrated observation 0.859007 [0.836090, 0.865824] |
| `zero-byte-mask-x86` | 30 | 7 | withheld; uncalibrated observation 0.346061 [0.338852, 0.359784] | withheld; uncalibrated observation 0.355908 [0.343774, 0.368110] |

Not timed: `abs-rv64i` (not an x86 register kernel; not executed on this host); `add-carry-out-rv64i` (not an x86 register kernel; not executed on this host); `add128-rv64i` (not an x86 register kernel; not executed on this host); `add64-rv64i` (not an x86 register kernel; not executed on this host); `average-ceiling-unsigned-rv64i` (not an x86 register kernel; not executed on this host); `average-floor-unsigned-rv64i` (not an x86 register kernel; not executed on this host); `clear-lowest-run-of-ones-rv64i` (not an x86 register kernel; not executed on this host); `clear-lowest-set-bit-rv64i` (not an x86 register kernel; not executed on this host); `clear-trailing-ones-rv64i` (not an x86 register kernel; not executed on this host); `is-power-of-two-rv64i` (not an x86 register kernel; not executed on this host); `isolate-lowest-clear-bit-rv64i` (not an x86 register kernel; not executed on this host); `isolate-lowest-set-bit-rv64i` (not an x86 register kernel; not executed on this host); `lowest-set-bit-trailing-mask-rv64i` (not an x86 register kernel; not executed on this host); `minmax-rv64i` (not an x86 register kernel; not executed on this host); `nlz-equal-rv64i` (not an x86 register kernel; not executed on this host); `nlz-greater-or-equal-rv64i` (not an x86 register kernel; not executed on this host); `nlz-less-rv64i` (not an x86 register kernel; not executed on this host); `propagate-lowest-set-bit-right-rv64i` (not an x86 register kernel; not executed on this host); `saturating-add-rv64i` (not an x86 register kernel; not executed on this host); `set-lowest-clear-bit-rv64i` (not an x86 register kernel; not executed on this host); `sign-rv64i` (not an x86 register kernel; not executed on this host); `signed-saturating-add-rv64i` (not an x86 register kernel; not executed on this host); `signed-saturating-sub-rv64i` (not an x86 register kernel; not executed on this host); `smax-rv64i` (not an x86 register kernel; not executed on this host); `sub128-rv64i` (not an x86 register kernel; not executed on this host); `trailing-zeros-mask-rv64i` (not an x86 register kernel; not executed on this host); `triple64-rv64i` (not an x86 register kernel; not executed on this host); `umax-rv64i` (not an x86 register kernel; not executed on this host); `umin-rv64i` (not an x86 register kernel; not executed on this host); `unsigned-difference-or-zero-rv64i` (not an x86 register kernel; not executed on this host).
