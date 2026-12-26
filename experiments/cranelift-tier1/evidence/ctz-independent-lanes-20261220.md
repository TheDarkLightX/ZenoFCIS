# CTZ independent-register lanes — 2026-12-20

Continuation of 4f1e990fd0b7e233713821a147ed6b670375b5cb. Qualified compiler pin 150776ea0b44aca413f97aa259968c9c7da83649 (CI 50575154050, filetests job 156055763180 successful); observed upstream main 55577231da9fd3af128b3def10de515a8bdf9645, four intervening commits, no Cranelift backend source changes. Current lower.isle blob 751aabeec52cafed96c027a9db3aaf122d975b8d, inst.isle 8138d3b741ad089c842889745bd0b17e8f9e6582. ZenoFCIS main d490124fd4bdff63bc2130d4129adfa181eff3f5, machine-code WIPs and proof composition ancestors of main, contract research 25 ahead. No new lowering or synthesis.

## Experiment

AMD EPYC 9V74 KVM, CPU 0 affinity, GCC 14.2.0. Hand-transcribed the four qualified CTZ instruction sequences, preserving the instruction templates, using disjoint GPR roles for one or three independent feedback chains. Lane 0 input/temporary/count/output edi/esi/r10d/rax; lane 1 edx/r8d/r11d/rbx; lane 2 r9d/r12d/r13d/r14. Loop counter rcx and result pointer r15; preserve callee-saved regs. Each lane has common input copy from its previous result; generic baseline movzx/or/mov/bsf/cmove/movzx, BMI1 baseline movzx/or/tzcnt/movzx, candidate or/bsf or or/tzcnt. Flags dead between lanes; raw BSF input always nonzero due to bit 16; upper input bits cannot alter first set bit at or below bit 16; 32-bit result zero extends; no signed or poison assumptions beyond the admitted CLIF input and unused flags. No new formal refinement.

16 unrolled rounds, 60,000 outer iterations per sample (960,000 or 2,880,000 bodies), 24 randomized-order trials per configuration, seeded independent initial inputs. Thread CPU time:

| Target | Chains | Median paired baseline/candidate | Range | Faster pairs | Median ns/body baseline -> candidate |
|---|---:|---:|---:|---:|---:|
| Generic | 1 | 2.5479 | 2.3684–2.9908 | 24/24 | 1.3914 -> 0.5508 |
| BMI1 | 1 | 1.9900 | 1.7249–3.2709 | 24/24 | 1.1113 -> 0.5575 |
| Generic | 3 | 3.4799 | 0.7360–8.5387 | 23/24 | 0.6607 -> 0.1899 |
| BMI1 | 3 | 1.9983 | 0.6459–8.0556 | 23/24 | 0.3747 -> 0.1885 |

1,048,576 final lane checks of 16 chained CTZ applications, zero mismatches. Separate one-step native harness: 1,048,576 direct lane checks, zero mismatches; independently checked all 8 lane-zero instruction bodies in that harness match exact original compiler bytes after common input move. Each lane spans all 65,536 low16 inputs via odd affine permutation, with sampled high bits. Not exhaustive cross-lane combinations, physical register states, or proof of renamed instructions. Other lanes are hand register-renamed, not compiler-generated. No hardware-counter data, chain cycle effects and VM noise remain; some three-lane pairs lost. No general throughput or workload claim. Existing 35->18 and 26->19 compiler-emitted byte claims remain scoped to the original CLIF.

Reproduction attachment ctz-independent-lanes-20261220.zip SHA256 2bfc8d0373fb05608b82c573e1da73f2f7909e5be1df00040d920732e0e51435. Includes original pinned qualification archive (SHA256 cf2035572637701e7e89ff4f1353b44daadbd2cea4481f85f3d83a17c38decf5), replay.py, direct.py, generated assembly, ELF, disassemblies, raw CSV and receipt.json. Unpack in a new directory; run python replay.py followed by python direct.py. Timing will vary. Receipt SHA256 bd8cb055f6e7dbcb43e548c2a1fe5f3af557fcdf809717a9c8fd5baf267efc1d; replay.py ddc735d93303fda1245c8fbec5d2f5b0f94e42cc4cc24705f468c38ef4c05a81; direct.py e65fcdd77b9780552f0762f652e296da7c494a30c87537f300231a528c9e3c61; raw.csv f431d6bcb165061315c70733db950b0d0e4a31fdcd9caf760cad817c28cc94fa.

Next gate: real compiler-emitted multi-use and register-pressure CLIF, independent verifier coverage, representative workload reachability. Retain existing catalog entry rather than invent a new candidate. Fork lookup 404 and contributor introduction search empty. No upstream write; personal review and approval remain necessary per upstream policy.
