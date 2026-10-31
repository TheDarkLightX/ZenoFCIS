# Paired timing campaigns

Each folder holds the summary of one campaign of `tools/machine_qualification/record.py`: every x86 register
kernel of the library timed against GCC's `-O2` code for the same expression, under the frozen paired-ratio protocol
of `tools/machine_qualification/performance.py`, with a null and a planted control in each mode.

- `summary.json`: the protocol, the environment (CPU, flags, kernel, compiler and its flags, pinning, scheduling,
  load average at the start and the end), the UTC date, the SHA-256 of the recorder sources, both controls and
  every kernel's readout per mode, with the SHA-256 of the kernel's bytes and of the observations behind each
  readout.
- `summary.md`: the same as a table.

The preregistration (`campaign.json`), plans, rows and per-comparison reports are not committed; the observation
digests in the summary identify them. Rerun a campaign with:

```sh
python3 -B -m tools.machine_qualification.record --library test-data/machine-code/kernels --out NEW_DIR \
    --cpu 1 --realtime --calls 2000000 --seed 20261102
```

A readout is a ratio of kernel time over GCC time (below 1 is faster) with its interval. It is classified only when
both controls of its mode pass: the null control (identical code against itself) must be practically equivalent
within 1/50 and the planted control (eight extra dependent multiplies) must be a regression. Otherwise its
classification is `withheld`, and its ratio and interval appear only under `uncalibrated_observation`, labelled as
an uncalibrated observation, which is not a speed claim. The recorder applies the same rule to the saved report of
every kernel comparison, and writes every report only after each mode's calibration is decided; a control's report
keeps its classification and ratios, because they are the calibration check. The catalogue shows each readout as a
recorded observation bound to the kernel's exact bytes; once a kernel's bytes change, its readout no longer applies.

Every readout holds for that machine, that load, that compiler and that call ABI only. None is a portable speedup,
an instruction latency or an application saving.

## Campaigns

| Folder | Host | Settings | Status |
| --- | --- | --- | --- |
| `2026-10-31-shared-cloud-vm` | Intel Xeon at 2.80 GHz, 2 vCPUs under KVM, Linux 6.18, GCC 13.3.0 | 2,000,000 calls per arm, sessions on CPU 1 under SCHED_FIFO, recorder on CPU 0, seed 20261102 | uncalibrated |

On that host the null control's interval reached beyond ±2% in both modes (latency [0.987, 1.038], throughput
[0.966, 1.041]) while the planted slowdown was detected, so every kernel classification is `withheld`. Earlier
diagnostic campaigns on the same host are not committed and support no claim.

That campaign predates the date, recorder-source and compiler-flag fields, and the gating of saved per-comparison
reports. The recorder committed with it did not yet pass `-fcf-protection=none`, and that compiler defaults to
`-fcf-protection=full`, so its baselines and controls each began with an `endbr64` that the kernels lack; the
recorder now passes `-fcf-protection=none`. Its summary was later rewritten into the recorder's current layout
(scope and nonclaims wording, heading, withheld ratios moved under `uncalibrated_observation`); no recorded value or
digest changed.
