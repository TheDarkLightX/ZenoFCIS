# Independent exact-fixture CTZ bitvector audit — 2026-12-17

Research checkpoint, not an upstream submission. Wasmtime pin b98ef24ad0e2b523b8d746362661b0e8ce5b1664; ZenoFCIS main d490124fd4bdff63bc2130d4129adfa181eff3f5; harness bd2182490b3728940f583f261e720ef8ab5dd08b. Existing workflow 49967046721, artifact 17075913989, archive SHA-256 8a71e777b3c8cb35640d12bf3ac2a7c1b84325599ffdfbe7434ec096464e5c8e. Independent local GNU objcopy extraction of all four ELF .text sections matched both their exact expected instruction encodings and corresponding .bin files. Z3 4.13.3.0 via libz3 C API; each query QF_BV with 10000 ms timeout. Replay under Python normal and -O produced byte-identical receipt.

| Fixture | Whole function bytes | .text SHA-256 | Invalid result | Zero scan source |
|---|---:|---|---|---|
| baseline generic | 35 | a0abd4b427b75bba04822e0d187d4b8d0491d3e3a7d04699861d7dc5168a729b | UNSAT | UNSAT |
| baseline BMI1 | 26 | 86ba46af6759a32e0ff0365127f07d70da0efbaf8771a9af4b0d523addbb69cd | UNSAT | UNSAT |
| patched generic | 18 | df09c6733527cb2349fcc0e43a647217e7a8e63c9d75cdde312d493d921e253d | UNSAT | UNSAT |
| patched BMI1 | 19 | 5f81210d7d5b069c4dd88d8ed95e078f256204ea079c7d6af5ac28830cc8b2b7 | UNSAT | UNSAT |

Both missing-stop-bit mutants SAT. All 64 physical RDI bits unconstrained, not merely the five high-register patterns of the earlier finite native replay. Undefined BSF zero destination modeled by arbitrary 32-bit bitvector. BMI1 enabled for TZCNT. No signed overflow/poison in logical CTZ/uextend semantics. Flags not observable at return, except baseline BSF ZF governs its CMOVE. Frame, ABI, other register effects, compiler matching, memory, instruction decoder generality, asynchronous effects, and full VeriISLE refinement are not proved.

## Reproducible proof recipe

Extract .text with objcopy -O binary --only-section=.text and verify the listed hashes and the exact frame prefix 554889e5 and suffix 4889ec5dc3. Admitted bodies only, in order:
- 0fb7f781ce00000100bf10000000440fbcd6440f44d7490fb7c2
- 0fb7f781ce00000100f30fbcfe480fb7c7
- 81cf000001000fbcc7
- 81cf00000100f30fbcc7

Declare rdi:BV64 and undef_bsf:BV32 unconstrained. Let low=zero_extend16(extract15:0(rdi)). Let src = (low for baseline, extract31:0(rdi) for patched) OR 0x10000:BV32. For scan expression, start with undef_bsf (BSF) or 32 (TZCNT), and for i from 31 down to 0 wrap it in ite(bit_i(src)==1, i:BV32, previous). For baseline generic CMOVE use ite(src==0,16,scan). Result r is zero_extend48(extract15:0(scan)) for baseline, zero_extend32(scan) for patched. Let n=extract31:0(r). Independent spec uses mask/shift rather than priority scan:
```smt2
(and (= ((_ extract 63 32) r) #x00000000)
     (bvule n (_ bv16 32))
     (= (bvand low (bvsub (bvshl (_ bv1 32) n) (_ bv1 32))) (_ bv0 32))
     (ite (= n (_ bv16 32)) (= low (_ bv0 32))
          (= (bvand low (bvshl (_ bv1 32) n)) (bvshl (_ bv1 32) n))))
```
For each fixture assert negation of spec and check-sat; separately assert src==0 and check-sat. For both patched rows rerun negated spec replacing src with extract31:0(rdi) (missing stop bit) and require SAT. Local script SHA-256 ad194fdab07c064eb3bb605049cd0eff298b735419e9d02d06d14b73336d99ed; full JSON receipt SHA-256 3da8df0cbe60c516e77a8f705bc9502b1219dc45b26020c5db9ea817c40422c1. Script and receipt supplied separately in run artifacts. This note preserves the exact proof recipe and result without claiming a proof certificate independent of Z3.

No fresh native execution, synthesis, compiler rebuild or throughput measurement. Same upstream/main pins and successful CI; existing draft PR #197. Wasmtime fork lookup still returned 404; personal human review and contributor engagement remain required. No upstream or main branch changes.
