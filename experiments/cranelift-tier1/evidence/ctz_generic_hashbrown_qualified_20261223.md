# Generic x64 narrow CTZ: actual hashbrown frontend qualification, 2026-12-23

Status: passed archived-buffer audit; NOT a linked patched workload, complete compiler refinement, or upstream submission.

## Pins and evidence

- ZenoFCIS main d490124fd4bdff63bc2130d4129adfa181eff3f5; experimental workflow 75a6b614bd5b3c159d78c18929caf1b69a90e651, checkout bb8166feab7472d800d71aca673c5b6d7d9573f8.
- Wasmtime 02fda6edc6f58d9fbaeebe7f5711824af3da7781; lower.isle blob 751aabeec52cafed96c027a9db3aaf122d975b8d; existing patch blob 7a173d786b986b40954a028d6a03eb3add842ca8.
- Hashbrown f5c588ae047169f30474a541668cc1a57cab2650; bitmask blob 72283126cfd5df6f538e6fa379700507ecb457b4, SSE2 blob c502d780d80152cc9436b000089027d470e77c2c. Rust nightly 61893d56367670287cae0462cb6618d050a27b2f.
- [CI success](https://github.com/TheDarkLightX/ZenoFCIS/actions/runs/51296799216), job 158461465752, [artifact](https://github.com/TheDarkLightX/ZenoFCIS/actions/runs/51296799216/artifacts/17647487457), SHA256 4eea7abb30dab00583df3ee997f717494078233b02a32f65ac85f410b23c4990. Archive has 592 unique members; CRC and SHA256 independently checked.
- Baseline/candidate compiler SHA256 respectively 2ffb7913a560bc9f4041535c9c690b2f5a7d9a9d31b8bbb59e20f09a994c5bfb and 27c8704ca35e62c08ff048dc52e8c77ea43675101c2dc0829dd48c4b8c0a121e.

## Results

144 application optimized CLIF dumps, 6 direct CTZ extension patterns. Actual generic x64 buffers from pinned compiler A/B with verifier and regalloc checker enabled:

| Function | Baseline | Candidate |
|---|---:|---:|
| find_inner | 648 | 632 |
| fix_insert_index | 272 | 256 |
| find_insert_index_in_group | 328 | 312 |
| find_or_find_insert_index_inner | 912 | 896 |
| erase | 383 | 367 |
| FullBucketsIndices::next_impl | 304 | 296 |
| Selected affected total | 2847 | 2759 |

All 6 affected shrink, all 12 selected no-CTZ controls byte/relocation/trap identical. All 18 normalized inputs independently matched original hashes and allowed checker/symbol transformations; all 36 buffers matched logged byte lines and receipt hashes; 6/6 candidate raw buffers independently disassembled with adjacent OR 0x10000 and BSF using the marked source. 41 relocation records and 11 traps across affected functions retained ordered kind/symbol/addend or trap code when offsets removed; all recorded offsets in bounds. This is not semantic validation of relocations, traps or CFG; offsets differ in 5 affected functions. Raw buffers include padding/data, unresolved relocations; normalized global symbols cannot be linked back to the original Rust module. No whole-application size or throughput claim.

The *unpatched* nightly cg_clif executable passed 262144 mixed HashMap operations, 8192 final lookups, exhaustive 65536 leaf masks (3 checks per mask) and 256 positive-control values. These are frontend sanity tests, not execution of the candidate application.

## Independent result-only model

Local libz3 4.13.3.0 QF_BV UNSAT for a counterexample to nonzero marked source or incorrect zero-extended result for any 64-bit physical input; SAT with immediate replaced by 32768. Model describes generic x86-64 32-bit OR, BSF least-set-bit result, destination zero extension. The logical input is low 16 bits, total CTZ(0)=16, no signed interpretation/overflow/poison, no memory; flags and other registers not claimed preserved, compiler refinement unknown. This is not VeriISLE. Exact query (negative control changes 65536 to 32768):

```smt2
(set-logic QF_BV)
(declare-fun x () (_ BitVec 64))
(define-fun low () (_ BitVec 32) ((_ extract 31 0) x))
(define-fun marked () (_ BitVec 32) (bvor low (_ bv65536 32)))
(define-fun expected () (_ BitVec 32) (ite (= ((_ extract 0 0) low) #b1) (_ bv0 32) (ite (= ((_ extract 1 1) low) #b1) (_ bv1 32) (ite (= ((_ extract 2 2) low) #b1) (_ bv2 32) (ite (= ((_ extract 3 3) low) #b1) (_ bv3 32) (ite (= ((_ extract 4 4) low) #b1) (_ bv4 32) (ite (= ((_ extract 5 5) low) #b1) (_ bv5 32) (ite (= ((_ extract 6 6) low) #b1) (_ bv6 32) (ite (= ((_ extract 7 7) low) #b1) (_ bv7 32) (ite (= ((_ extract 8 8) low) #b1) (_ bv8 32) (ite (= ((_ extract 9 9) low) #b1) (_ bv9 32) (ite (= ((_ extract 10 10) low) #b1) (_ bv10 32) (ite (= ((_ extract 11 11) low) #b1) (_ bv11 32) (ite (= ((_ extract 12 12) low) #b1) (_ bv12 32) (ite (= ((_ extract 13 13) low) #b1) (_ bv13 32) (ite (= ((_ extract 14 14) low) #b1) (_ bv14 32) (ite (= ((_ extract 15 15) low) #b1) (_ bv15 32) (_ bv16 32))))))))))))))))))
(define-fun actual () (_ BitVec 32) (ite (= ((_ extract 0 0) marked) #b1) (_ bv0 32) (ite (= ((_ extract 1 1) marked) #b1) (_ bv1 32) (ite (= ((_ extract 2 2) marked) #b1) (_ bv2 32) (ite (= ((_ extract 3 3) marked) #b1) (_ bv3 32) (ite (= ((_ extract 4 4) marked) #b1) (_ bv4 32) (ite (= ((_ extract 5 5) marked) #b1) (_ bv5 32) (ite (= ((_ extract 6 6) marked) #b1) (_ bv6 32) (ite (= ((_ extract 7 7) marked) #b1) (_ bv7 32) (ite (= ((_ extract 8 8) marked) #b1) (_ bv8 32) (ite (= ((_ extract 9 9) marked) #b1) (_ bv9 32) (ite (= ((_ extract 10 10) marked) #b1) (_ bv10 32) (ite (= ((_ extract 11 11) marked) #b1) (_ bv11 32) (ite (= ((_ extract 12 12) marked) #b1) (_ bv12 32) (ite (= ((_ extract 13 13) marked) #b1) (_ bv13 32) (ite (= ((_ extract 14 14) marked) #b1) (_ bv14 32) (ite (= ((_ extract 15 15) marked) #b1) (_ bv15 32) (ite (= ((_ extract 16 16) marked) #b1) (_ bv16 32) (ite (= ((_ extract 17 17) marked) #b1) (_ bv17 32) (ite (= ((_ extract 18 18) marked) #b1) (_ bv18 32) (ite (= ((_ extract 19 19) marked) #b1) (_ bv19 32) (ite (= ((_ extract 20 20) marked) #b1) (_ bv20 32) (ite (= ((_ extract 21 21) marked) #b1) (_ bv21 32) (ite (= ((_ extract 22 22) marked) #b1) (_ bv22 32) (ite (= ((_ extract 23 23) marked) #b1) (_ bv23 32) (ite (= ((_ extract 24 24) marked) #b1) (_ bv24 32) (ite (= ((_ extract 25 25) marked) #b1) (_ bv25 32) (ite (= ((_ extract 26 26) marked) #b1) (_ bv26 32) (ite (= ((_ extract 27 27) marked) #b1) (_ bv27 32) (ite (= ((_ extract 28 28) marked) #b1) (_ bv28 32) (ite (= ((_ extract 29 29) marked) #b1) (_ bv29 32) (ite (= ((_ extract 30 30) marked) #b1) (_ bv30 32) (ite (= ((_ extract 31 31) marked) #b1) (_ bv31 32) (_ bv32 32))))))))))))))))))))))))))))))))))
(assert (or (= marked (_ bv0 32)) (distinct ((_ zero_extend 32) actual) ((_ zero_extend 32) expected))))
(check-sat)
```

## Resume

Do not rerun the same hashbrown buffer matrix without a material change. Next: targeted VeriISLE refinement of tier1_fused_ctz_extend_bsf (report unsupported specs/unknown explicitly); validate actual linked application if feasible by building a matching patched cg_clif, rather than pretending normalized buffers are linkable. Keep BMI1 unchanged. No fresh ZenoFCIS search in this audit; historical registered-isa-kernels, checker-controls and rv64i-execution jobs in run 47452086118 remain successful. PR #197 is the existing experimental draft, not an upstream PR. Human review, contributor approval and accessible Wasmtime fork remain required. Do not submit automatically before human review.
