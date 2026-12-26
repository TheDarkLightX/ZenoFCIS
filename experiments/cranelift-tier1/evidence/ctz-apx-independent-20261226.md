# CTZ APX interaction: independent qualification, 2026-12-26

Evidence only; no upstream submission or production rule changes. Resume the existing CTZ experiment in draft PR #197.

## Pins and provenance

- ZenoFCIS main checked: d490124fd4bdff63bc2130d4129adfa181eff3f5; machine WIP branches and proof-carrying composition branch remain ancestors (zero behind for main relative to each).
- Wasmtime main and build pin: 2984ebe33cde25d67ea118063785fd101690c13b.
- Experiment source: e5526dfbe51dbda5f4d0bfafb7de266cc21e1c94; patch blob 7a173d786b986b40954a028d6a03eb3add842ca8; upstream lower.isle blob 37d2e37dfb889bc606d1bd92d3e7e96f14c59a13.
- Workflow head: b4333986254ca8fa16c19f940c7d61a77119eea2; successful job 160428341130, run 51889809025, artifact 17888503607, archive SHA256 cd2ecf8c0f1cc04bdae35ba6940f457c6e23bdbacffe67132512bd7571adb452 (matched independently).
- Independent replay source delivered as audit_ctz_apx_20261226.py, SHA256 37732d2635356024d87224e744335eaa62ee690ec2497431208a183c60a25caa; full receipt ctz-apx-audit-20261226.json, SHA256 41a519ec78b54d2bb96575ba44387bd981c553c10cedfd8d65962fc4a3cd6076. These two files are conversation attachments, not claimed to be committed here.

## Independently reproduced

Downloaded the actual ZIP; checked CRC, source pins and all 48 object hashes; independently extracted each .text section using objcopy, matched bytes and hashes, checked relocations and decoded all instructions using GNU objdump 2.44. Recomputed the 24 paired results (has_apx=true, BMI1 toggled, speed and speed_and_size). All 14 BMI1/multiuse control pairs are byte-identical; 10 other pairs smaller; none regress. Aggregate synthetic emitted .text bytes 938 -> 774, not application size, native CLIF cost or throughput.

Per non-BMI1 configuration (both modes identical):

| Context | Baseline | Candidate |
|---|---:|---:|
| direct | 35 | 18 |
| load | 35 | 22 |
| multiuse | 52 | 52 |
| live input | 43 | 29 |
| unsigned overflow | 48 | 29 |
| signed overflow | 48 | 29 |

Only 24/48 buffers contain no APX instructions (direct, load and live-input cases, both stages, both modes and BMI1 settings). Checked these against an explicit reviewed exact-byte allowlist before executing on the x86_64 BMI1 host. 2,097,152 native calls, zero mismatches: every low i16 input, random upper bits for register inputs, both guard-page boundaries for 16-bit loads. Oracle counts the first set bit or 16 for zero; live-input oracle also adds the original unsigned i16. Remaining 24 buffers not executed. APX instructions decoded: 62 f4 fc 18 01 f2 (add rax,rdx,rsi), 62 f4 25 18 31 c7 (xor r11w,di,ax), 62 74 35 18 31 d7 (xor r9w,di,r10w). APX ADD occurs before overflow CMOV and after CTZ; multiuse XOR is unchanged. Notably all changed OR instructions are legacy encodings: this qualifies the tested APX-enabled compiler outputs, not all possible APX OR encodings or an APX-specific rule refinement.

## Remaining obligations

No APX native execution, no independent APX ISA semantic proof, no new SMT result, no new synthesis or timing. Prior generic model proofs and native evidence remain scoped. Full VeriISLE refinement remains unestablished (missing GprMem32 model). Do not invent axioms. Next: qualify APX-specific non-destructive OR under a context that actually emits it, or explicitly exclude APX from the proposed rule and requalify; use authoritative ISA semantics and an APX-capable simulator/hardware if available. Keep the upstream candidate isolated from unrelated bitselect work. Fork lookup returned 404; do not submit upstream without accessible authorized fork and personal review. No mutation to main.
